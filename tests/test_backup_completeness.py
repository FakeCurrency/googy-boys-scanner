"""Backup completeness (TOP100 #50, 2026-07-28).

`backup_book.yml`'s only gate was `assert_staged.sh "book backup" backups`,
which proves a DIRECTORY appeared. It could not see what was in it, so the
three files this item found missing from `BACKUP_FILES` — sector_history
(gone with HORIZON on 2026-09-20), sector_map, confluence_state — had never
been snapshotted and the nightly run had been green about it every night
regardless.

The tests below are mostly about the two ways that stays fixed: the required
list cannot drift away from the backed-up list, and `verify()` actually bites
on each of the three ways a file in a finished backup can be useless.
"""

import datetime as _dt
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile

import pytest
import yaml

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "backup_journal", _ROOT / "scripts" / "backup_journal.py")
bj = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bj)


# --------------------------------------------------------------------------
# the two lists
# --------------------------------------------------------------------------

def test_every_required_file_is_actually_backed_up():
    """The half-edit this catches: a path removed from BACKUP_FILES but left in
    REQUIRED_FILES. backup() would then never copy it, and verify() would fail
    every night on a file nothing was even trying to save."""
    missing = [r for r in bj.REQUIRED_FILES if r not in bj.BACKUP_FILES]
    assert not missing, (
        f"REQUIRED_FILES entries absent from BACKUP_FILES: {missing} — "
        "nothing copies them, so the nightly verify can only ever fail"
    )


def test_the_accumulated_state_files_are_in_the_backup_list():
    """The #50 additions, pinned by name.

    Each is here because losing it loses something no run recomputes:
    sector_map is a SIGNAL PATH since REFINEMENTS #38, so a wipe
    changes which trades get taken until it refills; confluence_state is alert
    dedupe, whose 'regeneration' is re-firing every ping it had already sent;
    alert_history is the permanent ALERTS log. REFINE200 #81 (2026-10-14)
    added the ledgers whose rows are frozen at first stamp and fed by rolling
    windows (the edge ledgers) or appended by every publish (funnel_history).
    """
    for rel in (
        "data/sector_map.json",
        "public/data/sector_map.json",
        "journal/confluence_state.json",
        "public/data/phasemap/alert_history.json",
        "data/alert_forward_returns.json",
        "data/edge_rosters.json",
        "data/edge_rosters/*.json",
        "public/data/funnel_history.json",
    ):
        assert rel in bj.BACKUP_FILES, f"{rel} dropped out of BACKUP_FILES"


def test_refetchable_and_orphaned_files_are_not_snapshotted():
    """REFINE200 #67/#81: the ticker rosters re-fetch on every scan (the ASX
    directory fetch they were kept for is alive again), and events.json has
    had no reader or writer since the AI BOT went."""
    assert not [r for r in bj.BACKUP_FILES if r.startswith("data/universe_cache/")]
    assert "public/data/events.json" not in bj.BACKUP_FILES


def test_no_required_file_is_a_glob():
    assert not [r for r in bj.REQUIRED_FILES if "*" in r]


def test_the_unassigned_book_is_backed_up_but_never_required():
    """It is written only when a row has no market, so it is normally ABSENT.

    Promoting it to REQUIRED_FILES looks like tidying and would turn the
    nightly job into a permanent failure email about a file that is missing
    precisely because nothing has gone wrong.
    """
    rel = "journal/vivek_bot_book.unassigned.json"
    assert rel in bj.BACKUP_FILES
    assert rel not in bj.REQUIRED_FILES


def test_the_track_record_itself_is_required():
    """The per-market book files ARE the track record (layout v2). If this list
    ever stops naming them, #50 has been undone."""
    for m in ("asx", "nasdaq", "crypto"):
        assert f"journal/vivek_bot_book.{m}.json" in bj.REQUIRED_FILES


@pytest.mark.parametrize("rel", bj.REQUIRED_FILES)
def test_every_required_file_exists_in_the_tree(rel):
    """The other failure mode, and the one backup() is silent about: a source
    file gone from the tree. It prints 'skip (not found)' and carries on, so a
    deleted book reads as a successful backup. Every one of these is committed,
    so this fails in CI the moment one is removed — 24 hours before the backup
    would have noticed, and without needing the backup to run at all."""
    assert (_ROOT / rel).exists(), f"required state file missing from the tree: {rel}"


# --------------------------------------------------------------------------
# verify()
# --------------------------------------------------------------------------

def _tree(tmp_path):
    """A synthetic ROOT carrying every BACKUP_FILES path, plus a backups/ dir."""
    root = tmp_path / "repo"
    for rel in bj.BACKUP_FILES:
        f = root / rel.replace("*", "shard1")     # a glob entry gets one match
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{"ok": 1}' if rel.endswith(".json") else "# config\n")
    return root


@pytest.fixture
def live(tmp_path, monkeypatch):
    root = _tree(tmp_path)
    monkeypatch.setattr(bj, "ROOT", root)
    monkeypatch.setattr(bj, "BACKUP_DIR", root / "backups")
    return root


def test_a_real_backup_of_a_complete_tree_verifies(live, capsys):
    """The round-trip, and the strongest of these tests: it proves BACKUP_FILES
    actually COPIES everything REQUIRED_FILES demands, rather than merely
    listing it. The subset assertion above can be satisfied by two lists that
    agree with each other and disagree with backup()."""
    bj.backup()
    assert bj.verify() == 0


def test_verify_fails_when_a_required_file_is_missing(live):
    """The exact bug #50 found, reproduced: a required path never reaches the
    snapshot. Before this gate the run was green and the loss surfaced at
    restore time."""
    dest = bj.backup()
    (dest / "data" / "sector_map.json").unlink()
    assert bj.verify() == 1


def test_verify_fails_on_a_zero_byte_file(live):
    """Worse than missing: restore() would copy it over the live file, so an
    empty snapshot is an active hazard rather than a gap."""
    dest = bj.backup()
    (dest / "journal" / "vivek_bot_book.asx.json").write_text("")
    assert bj.verify() == 1


def test_verify_fails_on_unparseable_json(live):
    """The copy is byte-identical to the source, so this reaches back past the
    backup and reports a corrupt LIVE file. The nightly run is the only job
    that opens all of this state every day."""
    dest = bj.backup()
    (dest / "journal" / "vivek_bot_book.json").write_text("{not json")
    assert bj.verify() == 1


def test_a_non_json_required_file_is_not_json_checked(live):
    """scanner/config.py is required and is Python. The parse check must be
    scoped by extension or the gate fails every night on a valid file."""
    dest = bj.backup()
    (dest / "scanner" / "config.py").write_text("VIVEK_BOT_MAX_OPEN_TOTAL = 30\n")
    assert bj.verify() == 0


def test_verify_reports_failure_when_there_are_no_backups_at_all(live):
    assert bj.verify() == 1


def test_verify_defaults_to_the_newest_snapshot_not_a_stray_directory(live):
    """`backups/` can hold hand-made dirs. Picking one as 'the newest backup'
    would verify a directory nothing wrote and pass or fail meaninglessly."""
    good = bj.backup()
    stray = bj.BACKUP_DIR / "zzz-notes"          # sorts AFTER any timestamp
    stray.mkdir()
    assert bj.verify() == 0                       # ignored the stray
    (good / "journal" / "journal.json").unlink()
    assert bj.verify() == 1                       # and really read `good`


def test_verify_accepts_an_explicit_path(live):
    dest = bj.backup()
    assert bj.verify(str(dest)) == 0
    assert bj.verify(dest.name) == 0               # resolved under backups/


def test_verify_rejects_a_path_that_is_not_a_backup(live, tmp_path):
    assert bj.verify(str(tmp_path / "nowhere")) == 1


def test_a_backup_of_a_tree_missing_a_required_source_is_caught(live):
    """backup() only prints 'skip (not found)' for a file gone from the tree.
    verify() is what makes that visible in the same run."""
    (live / "journal" / "confluence_state.json").unlink()
    bj.backup()
    assert bj.verify() == 1


def test_the_manifest_is_not_what_verify_trusts(live):
    """A manifest records what backup() BELIEVES it copied. Checking the files
    on disk is strictly stronger, and the difference matters exactly when the
    two disagree."""
    dest = bj.backup()
    manifest = json.loads((dest / "manifest.json").read_text())
    assert "data/sector_map.json" in manifest["files"]
    (dest / "data" / "sector_map.json").unlink()   # manifest still claims it
    assert bj.verify() == 1


def test_a_glob_entry_backs_up_every_file_it_matches(live):
    (live / "data" / "edge_rosters" / "shard2.json").write_text('{"ok": 2}')
    dest = bj.backup()
    got = sorted(p.name for p in (dest / "data" / "edge_rosters").iterdir())
    assert got == ["shard1.json", "shard2.json"]
    manifest = json.loads((dest / "manifest.json").read_text())
    assert "data/edge_rosters/shard2.json" in manifest["files"]


def test_the_ledgers_ride_only_the_newest_week_of_snapshots(live, monkeypatch):
    """30 full copies of ~5.4 MB of ledgers would add ~160 MB to every
    checkout; the newest LEDGER_KEEP keep them, older ones are thinned, the
    manifest says so, and verify() does not call a thinned file missing."""
    assert set(bj.LEDGER_FILES) <= set(bj.BACKUP_FILES)
    stamps = iter(f"2026-10-{d:02d}T21-35-00" for d in range(1, 31))
    monkeypatch.setattr(bj, "_ts", lambda: next(stamps))
    for _ in range(bj.LEDGER_KEEP + 2):
        bj.backup()
    dated = bj._dated_dirs()
    for d in dated[-bj.LEDGER_KEEP:]:
        assert (d / "data" / "alert_forward_returns.json").exists(), d.name
    old = dated[0]
    assert not (old / "data" / "alert_forward_returns.json").exists()
    assert not (old / "data" / "edge_rosters" / "shard1.json").exists()
    assert (old / "journal" / "vivek_bot_book.asx.json").exists(), "only ledgers thin"
    manifest = json.loads((old / "manifest.json").read_text())
    assert "data/alert_forward_returns.json" in manifest["thinned"]
    assert "data/alert_forward_returns.json" not in manifest["files"]
    assert bj.verify(str(old)) == 0
    assert bj.thin_ledgers() == 0, "idempotent"


# --------------------------------------------------------------------------
# restore() -- data only, verified, atomic (REFINE200, 2026-10-14)
# --------------------------------------------------------------------------

def _yes(_prompt):
    return "yes"


def test_restore_never_writes_code_or_config_back(live):
    """Restoring a month-old scanner/config.py would roll back every rule
    change since (SIZING 2 among them) and could drop constants newer modules
    import. The snapshot keeps it for reference; restore leaves it alone."""
    dest = bj.backup()
    (live / "scanner" / "config.py").write_text("# today's rules\n")
    (live / "data" / "sector_map.json").write_text('{"ok": "edited"}')
    restored = bj.restore(str(dest), confirm=_yes)
    assert (live / "scanner" / "config.py").read_text() == "# today's rules\n"
    assert json.loads((live / "data" / "sector_map.json").read_text()) == {"ok": 1}
    assert "scanner/config.py" not in restored
    assert "data/sector_map.json" in restored
    assert "scanner/config.py" in bj.BACKUP_FILES and "scanner/config.py" in bj.RESTORE_NEVER
    assert not [r for r in bj.RESTORE_NEVER if not r.endswith(".py")], "code only"


def test_restore_refuses_an_incomplete_snapshot_unless_asked(live):
    dest = bj.backup()
    (dest / "journal" / "confluence_state.json").unlink()
    (live / "data" / "sector_map.json").write_text('{"ok": "live"}')
    assert bj.restore(str(dest), confirm=_yes) == []
    assert json.loads((live / "data" / "sector_map.json").read_text()) == {"ok": "live"}
    got = bj.restore(str(dest), allow_incomplete=True, confirm=_yes)
    assert "data/sector_map.json" in got and "journal/confluence_state.json" not in got


def test_restore_is_atomic_and_leaves_no_temp_files(live, monkeypatch):
    dest = bj.backup()
    replaced = []
    real = os.replace
    monkeypatch.setattr(bj.os, "replace", lambda a, b: (replaced.append(b), real(a, b)))
    bj.restore(str(dest), confirm=_yes)
    assert replaced, "every file lands through os.replace"
    assert not list(live.rglob("*.restore-tmp"))


def test_a_declined_restore_writes_nothing(live):
    dest = bj.backup()
    (live / "data" / "sector_map.json").write_text('{"ok": "live"}')
    assert bj.restore(str(dest), confirm=lambda _p: "no") == []
    assert json.loads((live / "data" / "sector_map.json").read_text()) == {"ok": "live"}


# --------------------------------------------------------------------------
# the backstop cron's freshness gate (backup_book.yml), EXECUTED
# --------------------------------------------------------------------------
# The gate is shell inside the workflow, so these tests slice the SHIPPED
# `run:` block out of the YAML and run it in bash against a temp backups/ dir,
# with the clock faked by a `date` shim on PATH: a call without -d/--date gets
# `-d @$FAKE_NOW` prepended, so every reading of "now" is the test's.
#
# Why (2026-10-05 audit): the gate used to match the UTC CALENDAR date
# (`grep "^$(date -u +%Y-%m-%d)T"`). Both crons fire hours late, so the 21:35
# primary now lands after 00:00Z, and that match read the previous cycle's
# snapshot as tonight's: a dropped primary with an on-time backstop would have
# skipped and left a ~48h hole (watchdog backup_stale is 26h). And a primary
# landing BEFORE midnight was invisible to a backstop after it, so every night
# 09-05..09-28 took two snapshots.
#
# 2026-12-08: the gate now answers for EVERY automated trigger - both crons and
# the workflow_run wake-ups on each completed scan - with one rule: the slot
# OPENS at 21:35Z (the primary's minute) and is TAKEN once a snapshot stamped
# at/after that opening exists. Only a manual dispatch or a re-run bypasses it.
# Why: GitHub fired the 21:35 cron 5 to 23.5h late every night of 30 Nov -
# 7 Dec, three of the week's seven snapshot gaps passed the watchdog's 26h,
# and the kill-switch run went red twice (2 and 8 Dec) about a late scheduler.

_WF_DOC = yaml.safe_load(
    (_ROOT / ".github" / "workflows" / "backup_book.yml").read_text(encoding="utf-8"))
_ON = _WF_DOC.get("on") or _WF_DOC[True]
_STEPS = _WF_DOC["jobs"]["backup"]["steps"]
_GATE = next(s for s in _STEPS if s.get("name") == "Backstop freshness gate")
_CRONS = [c["cron"] for c in _ON["schedule"]]
PRIMARY, BACKSTOP = "35 21 * * *", "35 23 * * *"
_SHELLS = [("bash", "-e"), ("bash", "-eo", "pipefail")]   # GitHub's default; and stricter


def _epoch(when: _dt.datetime) -> int:
    return int(when.replace(tzinfo=_dt.timezone.utc).timestamp())


def _utc(stamp: str) -> _dt.datetime:
    return _dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")


def _shim(tmp_path) -> pathlib.Path:
    d = tmp_path / "shimbin"
    if not d.exists():
        d.mkdir()
        real = shutil.which("date")
        (d / "date").write_text(
            "#!/bin/bash\n"
            'for a in "$@"; do case "$a" in -d|-d*|--date|--date=*) '
            f'exec {real} "$@";; esac; done\n'
            f'exec {real} -d "@$FAKE_NOW" "$@"\n')
        (d / "date").chmod(0o755)
    return d


def _env(tmp_path, now: _dt.datetime, **extra) -> dict:
    return {**os.environ, **extra,
            "PATH": f"{_shim(tmp_path)}{os.pathsep}{os.environ['PATH']}",
            "FAKE_NOW": str(_epoch(now))}


def _run_gate(tmp_path, now: str, snapshots=(), schedule=BACKSTOP,
              shell=_SHELLS[0], make_dir=True, event="schedule",
              attempt="1") -> str:
    """Run the shipped gate in a fresh checkout dir; return its `run` value.
    `event` is github.event_name; `schedule` is github.event.schedule, which
    GitHub leaves empty for every event but a cron's; `attempt` is
    github.run_attempt (1, then 2, 3... for each re-run). Always passed, so a
    re-run of CI itself (GITHUB_RUN_ATTEMPT=2 in os.environ) changes nothing."""
    if event != "schedule":
        schedule = ""
    work = pathlib.Path(tempfile.mkdtemp(dir=tmp_path))
    if make_dir:
        (work / "backups").mkdir()
        for name in snapshots:
            (work / "backups" / name).mkdir()
    (work / "gate.sh").write_text(_GATE["run"])
    out = work / "github_output"
    out.write_text("")
    p = subprocess.run(
        [*shell, "gate.sh"], cwd=work, capture_output=True, text=True,
        env=_env(tmp_path, _utc(now), EVENT=event, SCHEDULE=schedule,
                 ATTEMPT=attempt, GITHUB_OUTPUT=str(out)))
    assert p.returncode == 0, f"the gate must never fail the job:\n{p.stderr}"
    runs = re.findall(r"^run=(\w+)$", out.read_text(), re.M)
    assert len(runs) == 1, f"exactly one run= line expected, got {runs}"
    # The log says which, in the words OPERATIONS.md and the upload step's
    # comment send a restorer looking for: "Running." on every run that
    # snapshots (a manual run and a re-run too), "Skipping." on the rest.
    assert ("Running." in p.stdout) == (runs[0] == "true"), p.stdout
    assert ("Skipping." in p.stdout) == (runs[0] == "false"), p.stdout
    return runs[0]


def test_the_shim_really_fakes_the_clock(tmp_path):
    """Every verdict below depends on this; without it they test today."""
    p = subprocess.run(["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True,
                       text=True, check=True,
                       env=_env(tmp_path, _utc("2020-01-02T03:04:05Z")))
    assert p.stdout.strip() == "2020-01-02T03:04:05Z"


def test_the_gate_keys_on_the_event_not_on_one_cron():
    """It used to gate the 23:35 backstop alone (`"$SCHEDULE" = "35 23 * * *"`).
    Every automated event goes through it now - both crons and the wake-ups -
    read off github.event_name through env (never `${{ }}` inside run:)."""
    assert _GATE["env"]["EVENT"] == "${{ github.event_name }}"
    assert _GATE["env"]["SCHEDULE"] == "${{ github.event.schedule }}"
    assert _GATE["env"]["ATTEMPT"] == "${{ github.run_attempt }}", (
        "a re-run must be told apart from its first attempt")
    assert PRIMARY in _CRONS and BACKSTOP in _CRONS
    assert re.search(r"^\s*schedule\|workflow_run\)", _GATE["run"], re.M), (
        "both crons and the wake-ups must take the slot check")
    assert "${{" not in _GATE["run"]


def test_the_slot_opens_at_the_primary_crons_hour_and_minute():
    """SLOT_H/SLOT_M tie the gate to the 21:35 cron. Move the cron without them
    and the gate measures a slot nothing fires in."""
    h = re.search(r"^SLOT_H=(\d+)", _GATE["run"], re.M)
    m = re.search(r"^SLOT_M=(\d+)", _GATE["run"], re.M)
    assert h and m, "the gate lost its SLOT_H/SLOT_M"
    minute, hour = PRIMARY.split()[:2]
    assert (h.group(1), m.group(1)) == (hour, minute)


@pytest.mark.parametrize("shell", _SHELLS)
def test_a_primary_that_landed_after_utc_midnight_satisfies_the_backstop(tmp_path, shell):
    """The live pattern since 09-29: Oct 4's 21:35 ran at 00:07Z on Oct 5 and
    the backstop at 02:20Z. One snapshot for the cycle, not two."""
    assert _run_gate(tmp_path, "2026-10-05T02:20:08Z",
                     ["2026-10-04T00-00-10", "2026-10-05T00-07-02"],
                     shell=shell) == "false"


@pytest.mark.parametrize("shell", _SHELLS)
def test_a_primary_before_midnight_satisfies_a_backstop_after_it(tmp_path, shell):
    """09-05..09-28: primary 23:47Z, backstop 01:39Z the next UTC day. The
    calendar match missed it and took a second snapshot every night."""
    assert _run_gate(tmp_path, "2026-09-17T01:39:36Z",
                     ["2026-09-16T01-36-34", "2026-09-16T23-47-15"],
                     shell=shell) == "false"


@pytest.mark.parametrize("shell", _SHELLS)
def test_only_the_previous_cycles_snapshot_means_the_backstop_runs(tmp_path, shell):
    """The hole: Oct 5's 21:35 dropped, the backstop on time at 23:35Z. The
    newest snapshot (00:07Z the same UTC day) is Oct 4's slot, so tonight has
    none - run. The calendar match skipped here."""
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z",
                     ["2026-10-04T00-00-10", "2026-10-05T00-07-02"],
                     shell=shell) == "true"


def test_a_late_backstop_after_a_dropped_primary_runs(tmp_path):
    """Same drop, the backstop landing after midnight (its usual lateness)."""
    assert _run_gate(tmp_path, "2026-10-06T02:20:00Z",
                     ["2026-10-04T00-00-10", "2026-10-05T00-07-02"]) == "true"


def test_the_slot_boundary_is_inclusive(tmp_path):
    """Taken from the opening itself (21:35:00), not from 21:00 (until the
    2026-12-08 review) - see the catch-up test below for why."""
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z",
                     ["2026-10-05T21-35-00"]) == "false"
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z",
                     ["2026-10-05T21-34-59"]) == "true"


@pytest.mark.parametrize("shell", _SHELLS)
def test_fail_open_without_a_backups_dir(tmp_path, shell):
    """An absent/unreadable dir reads as no snapshot and must not abort the
    step, even under pipefail (ls exits 2, grep exits 1)."""
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z", make_dir=False,
                     shell=shell) == "true"
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z", shell=shell) == "true"


def test_stray_entries_are_not_snapshots(tmp_path):
    """Only fixed-width stamp dirs count - the rule _dated_dirs() applies."""
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z",
                     ["README", "2026-10-05T23-00-00-hand-made",
                      "2026-10-04T00-00-10"]) == "true"


def test_a_manual_run_always_snapshots(tmp_path):
    """A person who dispatches "Backup bot book" wants a snapshot NOW (before a
    restore drill, say), whether or not tonight's exists."""
    assert _run_gate(tmp_path, "2026-10-05T23:35:00Z", ["2026-10-05T22-00-00"],
                     event="workflow_dispatch") == "true"


@pytest.mark.parametrize("shell", _SHELLS)
def test_a_re_run_always_snapshots(tmp_path, shell):
    """A re-run keeps its first attempt's event, and the checkout reads main's
    tip. So re-running a run that took tonight's snapshot and then went red
    (verify) would find its own snapshot, skip every step - verify included -
    and turn green having checked nothing. github.run_attempt > 1 is a person
    asking for it again: snapshot main now and verify that, like a dispatch."""
    taken = ["2026-12-07T22-25-40", "2026-12-08T22-25-55"]
    for event, sched in (("workflow_run", ""), ("schedule", PRIMARY),
                         ("schedule", BACKSTOP)):
        assert _run_gate(tmp_path, "2026-12-08T23:10:00Z", taken, event=event,
                         schedule=sched, shell=shell) == "false", event
        for attempt in ("2", "3"):
            assert _run_gate(tmp_path, "2026-12-08T23:10:00Z", taken,
                             event=event, schedule=sched, shell=shell,
                             attempt=attempt) == "true", (event, attempt)
        for odd in ("", "0", "x"):   # never a re-run: the first attempt's verdict
            assert _run_gate(tmp_path, "2026-12-08T23:10:00Z", taken,
                             event=event, schedule=sched, shell=shell,
                             attempt=odd) == "false", (event, odd)


def test_the_primary_cron_is_gated_like_every_automated_trigger(tmp_path):
    """It used to always run. With a wake-up taking tonight's snapshot first,
    an ungated 21:35 landing hours late (07:14Z on 8 Dec) would take a second
    one every night - halving BACKUP_KEEP's depth, the 09-05..09-28 bug."""
    taken = ["2026-12-07T02-50-23", "2026-12-07T22-25-40"]
    assert _run_gate(tmp_path, "2026-12-08T07:14:34Z", taken,
                     schedule=PRIMARY) == "false"
    assert _run_gate(tmp_path, "2026-12-08T09:02:00Z", taken,
                     schedule=BACKSTOP) == "false"
    assert _run_gate(tmp_path, "2026-12-08T07:14:34Z", taken[:1],
                     schedule=PRIMARY) == "true", (
        "no wake-up took 7 Dec's slot: the late primary still heals it")


def test_the_gate_recognises_what_backup_journal_actually_writes(live, tmp_path):
    """The names come from backup_journal._ts(). With the clock set to the
    snapshot's own instant it is at/after the latest slot by definition, so a
    format drift between the writer and the gate's filter fails here instead
    of making every backstop run."""
    dest = bj.backup()
    taken = _dt.datetime.strptime(dest.name, "%Y-%m-%dT%H-%M-%S")
    assert _run_gate(tmp_path, taken.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     [dest.name]) == "false"


# --------------------------------------------------------------------------
# the wake-ups (2026-12-08): the snapshot rides cron-job.org's clock
# --------------------------------------------------------------------------
# GitHub fired the 21:35 cron 5 to 23.5h late every night of 30 Nov - 7 Dec,
# while scan.yml - dispatched by /api/heartbeat, which cron-job.org pings -
# finished a run at least every 1.64h (402 completions, 28 Nov - 8 Dec), the
# first after 21:35 landing 1 to 51 minutes after it every night. So every
# completed scan wakes the backup, and the gate decides.

def _workflow_names() -> dict:
    out = {}
    for path in (_ROOT / ".github" / "workflows").glob("*.yml"):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        out[doc.get("name")] = path.name
    return out


def test_the_wake_ups_ride_the_scans_which_run_on_cron_job_orgs_clock():
    """workflow_run matches the other workflow's `name:`: a typo or a rename
    there is a wake-up that silently never fires, and the backup falls back to
    GitHub's late crons without a word. scan.yml is the one that matters:
    /api/heartbeat dispatches it, so its runs arrive when GitHub's scheduler's
    do not. crypto_bot.yml is the other clock, hourly whenever GitHub's own
    cron works (and the heartbeat then has no crypto heal to send)."""
    wr = _ON["workflow_run"]
    assert wr["types"] == ["completed"], "a failed scan is still a clock tick"
    assert "if" not in _WF_DOC["jobs"]["backup"], (
        "a job-level if (say, only successful scans) leaves runs that skip the "
        "job but still take the concurrency group's PENDING place - a wake-up "
        "off a failed scan would cancel a pending one that runs the gate")
    assert wr["branches"] == ["main"], "a branch's scan says nothing about main's backups"
    names = _workflow_names()
    assert sorted(names.get(w) for w in wr["workflows"]) == ["crypto_bot.yml", "scan.yml"]
    scan = yaml.safe_load((_ROOT / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8"))
    assert "workflow_dispatch" in (scan.get("on") or scan[True])
    hb = (_ROOT / "functions" / "api" / "heartbeat.js").read_text(encoding="utf-8")
    assert 'env.GH_WORKFLOW || "scan.yml"' in hb, (
        "the heartbeat no longer dispatches scan.yml: the wake-ups lost the real clock")
    assert set(_CRONS) == {PRIMARY, BACKSTOP}, "GitHub's crons stay, as the fallback"
    assert "workflow_dispatch" in _ON


def test_the_backup_checks_out_mains_tip():
    """Without a branch ref, checkout reads github.sha - the commit the run was
    CREATED on. A wake-up queued behind the run that just took tonight's
    snapshot would not see it, and the gate would take a second one. `main`,
    not github.ref: the snapshot is of main and is pushed to main."""
    cos = [s for s in _STEPS if str(s.get("uses", "")).startswith("actions/checkout")]
    assert len(cos) == 1
    assert (cos[0].get("with") or {}).get("ref") == "main"
    assert _STEPS.index(cos[0]) < _STEPS.index(_GATE), "the gate reads the checkout"


def test_a_re_run_can_replace_its_first_attempts_artifact():
    """A re-run keeps its run id, so book-backups-<run_id> already exists from
    the first attempt (artifact names are unique per run since v4). Without
    overwrite the upload fails BEFORE the commit: the re-run that is meant
    to snapshot and verify could never get there."""
    up = next(s for s in _STEPS if str(s.get("uses", "")).startswith("actions/upload-artifact"))
    assert up["with"]["name"] == "book-backups-${{ github.run_id }}"
    assert up["with"].get("overwrite") is True


def test_after_the_gate_every_step_waits_for_a_due_slot():
    """~40 wake-ups a day find tonight's snapshot taken. None of them may
    snapshot, upload or commit - or VERIFY: re-verifying one incomplete
    snapshot on every wake-up would be a red run, and an email, an hour."""
    at = _STEPS.index(_GATE)
    after = _STEPS[at + 1:]
    assert after, "nothing after the gate?"
    for s in after:
        assert s.get("if") == "steps.gate.outputs.run == 'true'", (
            f"{s.get('name') or s.get('uses')} runs on a wake-up that found the slot taken")
    assert any("backup_journal.py verify" in (s.get("run") or "") for s in after)
    assert any(str(s.get("uses", "")).startswith("actions/setup-python") for s in after)
    assert not any(re.search(r"\bpython3?\b", s.get("run") or "") for s in _STEPS[:at + 1]), (
        "the gate runs before setup-python: keep it shell")


@pytest.mark.parametrize("shell", _SHELLS)
def test_the_first_wake_after_2135_takes_tonights_snapshot(tmp_path, shell):
    """The everyday path: last night's snapshot at 22:25Z; a scan finishes at
    22:25Z tonight."""
    assert _run_gate(tmp_path, "2026-12-08T22:25:40Z", ["2026-12-07T22-25-40"],
                     event="workflow_run", shell=shell) == "true"


@pytest.mark.parametrize("shell", _SHELLS)
def test_every_later_wake_finds_the_slot_taken(tmp_path, shell):
    snaps = ["2026-12-07T22-25-40", "2026-12-08T22-25-55"]
    for now in ("2026-12-08T23:25:00Z", "2026-12-09T05:40:00Z", "2026-12-09T21:34:59Z"):
        assert _run_gate(tmp_path, now, snaps, event="workflow_run",
                         shell=shell) == "false", now


def test_the_slot_opens_at_2135_not_2100(tmp_path):
    """A wake-up between 21:00 and 21:35 still belongs to LAST night's slot:
    tonight's waits for the 21:35 opening (after the NASDAQ closing scan, which
    lands about 21:20Z under EST), then the first wake-up takes it."""
    last_night = ["2026-12-07T22-25-40"]
    for now, want in (("2026-12-08T21:06:00Z", "false"),
                      ("2026-12-08T21:34:59Z", "false"),
                      ("2026-12-08T21:35:00Z", "true")):
        assert _run_gate(tmp_path, now, last_night, event="workflow_run") == want, now


@pytest.mark.parametrize("shell", _SHELLS)
def test_a_snapshot_before_the_opening_is_last_nights_not_tonights(tmp_path, shell):
    """2026-12-08 review. 8 Dec's slot missed (both clocks dead overnight); a
    scan finishing at 21:06Z on 9 Dec wakes a catch-up for it. Tonight's slot
    is still due from 21:35 - when the gate read "taken" from 21:00Z, that
    21:06 snapshot filled both slots, the NASDAQ post-close book (~21:14Z)
    went unsnapshotted, and the next snapshot was ~25h on. Same for a manual
    run at 08:10 Melbourne (21:10Z)."""
    stale = ["2026-12-07T22-25-40"]
    assert _run_gate(tmp_path, "2026-12-09T21:06:00Z", stale,
                     event="workflow_run", shell=shell) == "true", "the catch-up"
    for early in ("2026-12-09T21-06-30", "2026-12-09T21-10-25", "2026-12-09T21-34-59"):
        snaps = stale + [early]
        assert _run_gate(tmp_path, "2026-12-09T21:20:00Z", snaps,
                         event="workflow_run", shell=shell) == "false", (
            f"{early}: the 8 Dec slot is taken now")
        assert _run_gate(tmp_path, "2026-12-09T21:36:10Z", snaps,
                         event="workflow_run", shell=shell) == "true", (
            f"{early} filled 9 Dec's slot too")
        assert _run_gate(tmp_path, "2026-12-10T00:00:00Z", snaps,
                         schedule=BACKSTOP, shell=shell) == "true", early
    done = stale + ["2026-12-09T21-06-30", "2026-12-09T21-36-40"]
    assert _run_gate(tmp_path, "2026-12-09T22:25:00Z", done,
                     event="workflow_run", shell=shell) == "false"


def test_a_missed_night_is_caught_up_by_the_next_wake(tmp_path):
    """Nothing since the night before last (both clocks dead overnight): the
    first wake-up takes the overdue slot at once; it does not wait for 21:35."""
    for now in ("2026-12-09T03:25:00Z", "2026-12-09T21:20:00Z"):
        assert _run_gate(tmp_path, now, ["2026-12-07T22-25-40"],
                         event="workflow_run") == "true", now


def test_a_week_of_hourly_wake_ups_takes_one_snapshot_a_night_inside_the_limit(tmp_path):
    """A week as it now runs: a scan finishing at :25 every hour (the crypto
    heal), an early NASDAQ close-scan at 21:06, and GitHub's crons landing 9-12h
    late. One snapshot per slot, each at the first wake-up after 21:35, and no
    gap the watchdog's backup_stale limit would call stale."""
    from scanner import config
    start = _dt.datetime(2026, 12, 1, 0, 0)
    events = []
    for h in range(24 * 7):
        t = start + _dt.timedelta(hours=h)
        events.append((t + _dt.timedelta(minutes=25), "workflow_run", ""))
        if t.hour == 21:
            events.append((t + _dt.timedelta(minutes=6), "workflow_run", ""))
        if t.hour == 7:
            events.append((t + _dt.timedelta(minutes=14), "schedule", PRIMARY))
        if t.hour == 9:
            events.append((t + _dt.timedelta(minutes=2), "schedule", BACKSTOP))
    snaps = ["2026-11-30T22-25-00"]
    for when, event, sched in sorted(events):
        if _run_gate(tmp_path, when.strftime("%Y-%m-%dT%H:%M:%SZ"), snaps,
                     event=event, schedule=sched) == "true":
            snaps.append(when.strftime("%Y-%m-%dT%H-%M-%S"))
    taken = [_dt.datetime.strptime(s, "%Y-%m-%dT%H-%M-%S") for s in snaps]
    assert [t.strftime("%m-%d %H:%M") for t in taken[1:]] == [
        f"12-{d:02d} 22:25" for d in range(1, 8)]
    gaps = [(b - a).total_seconds() / 3600 for a, b in zip(taken, taken[1:])]
    assert max(gaps) <= config.WATCHDOG_BACKUP_MAX_AGE_H
