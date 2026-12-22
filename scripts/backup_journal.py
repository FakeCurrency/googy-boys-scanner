#!/usr/bin/env python3
"""Backup and restore journal state, config, and public data (Phase 5 — 5.4).

Usage:
  python scripts/backup_journal.py backup           # create timestamped backup
  python scripts/backup_journal.py verify [<path>]  # check the newest is complete
  python scripts/backup_journal.py restore <path>   # restore DATA from a backup dir
  python scripts/backup_journal.py list             # list available backups
  python scripts/backup_journal.py offsite          # encrypted copy of the newest
                                                    # snapshot to the R2 bucket; does
                                                    # nothing until its secrets are set
                                                    # (see OFFSITE_ENV below)

Backup directory: backups/YYYY-MM-DDTHH-MM-SS/
Files backed up (2026-07-21 — trimmed to the LIVE state set; the scalp-era
public/data files were retired and deleted, see git history):
  journal/vivek_bot_book*.json  (canonical per-market books = THE track record)
  journal/journal.json + journal/scalp_journal.json  (frozen legacy history)
  public/data/vivek_bot_book.json
  scanner/config.py  (REFERENCE ONLY: the rules in force that night; restore
                      never writes it back -- see RESTORE_NEVER)
  (2026-07-28, TOP100 #50) accumulated state:
  data/sector_map.json + its public twin, journal/confluence_state.json,
  public/data/phasemap/alert_history.json
  (2026-10-14, REFINE200 #81) the edge ledgers + the scan-publish ledger:
  data/alert_forward_returns.json, data/edge_rosters.json (+ shards under
  data/edge_rosters/), public/data/funnel_history.json
  -- see the comment on BACKUP_FILES for why each one cannot be recomputed.

REQUIRED_FILES is the subset `verify` insists on. It is what turns "a backup
directory appeared" into "the backup contains the track record", which is the
only version of the question worth asking.

Restore:
  Overwrites the live DATA files from the backup directory after confirmation,
  each one atomically (temp + os.replace, rule 7). It verifies the snapshot
  first and refuses an incomplete one unless --allow-incomplete. It NEVER
  writes code or config back (RESTORE_NEVER): restoring a month-old
  scanner/config.py would roll back every rule change since (SIZING 2 among
  them) and could drop constants newer modules import.
"""

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

ROOT       = pathlib.Path(__file__).resolve().parents[1]
BACKUP_DIR = ROOT / "backups"

BACKUP_FILES = [
    # THE track record (2026-07-20, review C2 + Phase 3 layout v2): the
    # CANONICAL per-market book files come first — they are the record.
    # The combined file + public twin are derived views (kept for
    # convenience; regenerable via vivek_run --rebuild-combined).
    "journal/vivek_bot_book.asx.json",
    "journal/vivek_bot_book.nasdaq.json",
    "journal/vivek_bot_book.crypto.json",
    "journal/vivek_bot_book.unassigned.json",
    "journal/vivek_bot_book.json",
    "public/data/vivek_bot_book.json",
    "journal/journal.json",
    "journal/scalp_journal.json",
    # (2026-07-21: the retired scalp-era public/data files — asx/nasdaq
    #  pullback/reversal/short scans, scalp*.json, health.json,
    #  performance.json — were deleted from public/data; entries dropped.
    #  _copy() skips missing files, so old backups still restore cleanly.)
    # (2026-10-14: public/data/events.json dropped -- nothing has read or
    #  written it since the AI BOT's event calendar went, 2026-09-17.)
    # REFERENCE ONLY: the rules that were in force on the night. Backed up so
    # a snapshot can be READ against them; never restored (RESTORE_NEVER).
    "scanner/config.py",
    # TOP100 #50 (2026-07-28) - state that ACCUMULATES and was never snapshotted.
    # The inclusion rule: back a file up when losing it loses information that
    # cannot be recomputed from what remains. Every entry below fails that test
    # in a different way.
    #
    #   data/sector_map.json          a SIGNAL PATH since REFINEMENTS #38 - it
    #   public/data/sector_map.json   decides which rows the per-sector cap
    #                                 can see, so a wipe changes which trades
    #                                 get taken until it refills. It accretes
    #                                 across scans (seeded from the open book)
    #                                 and no single run rebuilds it. The public
    #                                 twin travels with it for the same reason
    #                                 the book's twin does: a restore that puts
    #                                 back only the canonical file leaves the
    #                                 dashboard disagreeing with the engine.
    #   journal/confluence_state.json alert dedupe. Regenerable in the sense
    #                                 that the next scan writes one - by
    #                                 re-firing every ping it had already sent.
    #   public/data/phasemap/alert_history.json
    #                                 the ALERTS-page log, a rolling 800-row
    #                                 window. Nothing reconstructs it.
    #   (data/universe_cache/*.json left this list 2026-10-14, REFINE200
    #   #67: the ASX directory fetch it was kept for is alive again -- every
    #   scan re-saves the roster -- so all three re-fetch on the next scan,
    #   and git history holds every committed copy anyway.)
    #
    "data/sector_map.json",
    "public/data/sector_map.json",
    "journal/confluence_state.json",
    "public/data/phasemap/alert_history.json",
    # REFINE200 #81 (2026-10-14) - the ledgers no run can rebuild:
    #   data/alert_forward_returns.json  the confluence edge ledger. Returns
    #                                 are FROZEN at first stamp and the alert
    #                                 history it ingests is a rolling 800-cap
    #                                 window, so lost rows can never come back.
    #   data/edge_rosters.json        the daily A+ baseline cohort, same
    #   data/edge_rosters/*.json      plumbing and the same freeze; the glob
    #                                 covers its shards if it is split.
    #   public/data/funnel_history.json  the scan-publish ledger the status
    #                                 lamp's uptime is measured from; appended
    #                                 by every publish, rebuilt by nothing.
    #   All four ride only the newest LEDGER_KEEP snapshots (see there).
    "data/alert_forward_returns.json",
    "data/edge_rosters.json",
    "data/edge_rosters/*.json",
    "public/data/funnel_history.json",
]

# Backed up, NEVER restored: code and config. A snapshot's config.py is the
# record of the rules in force that night, not a state file.
RESTORE_NEVER = frozenset({"scanner/config.py"})

# The subset whose ABSENCE means the backup failed, checked by verify() after
# the snapshot is written (TOP100 #50). Two different bugs land here:
#   (a) a path quietly dropped from BACKUP_FILES - backup() then never copies
#       it, the run stays green, and the loss surfaces at restore time, which
#       is the one moment you cannot do anything about it;
#   (b) a source file that vanished from the TREE - backup() prints "skip (not
#       found)" and carries on, so a deleted book reads as a successful backup.
# `backup_book.yml` could see neither: its gate is
# `assert_staged.sh "book backup" backups`, which proves a DIRECTORY appeared.
# An empty directory would have passed it.
#
# Kept deliberately shorter than BACKUP_FILES. A required file that can
# legitimately be absent turns the nightly job into a recurring failure email
# about nothing, and a muted channel is how the original blackout happened:
#   - vivek_bot_book.unassigned.json is written only when a row has no market,
#     so it is normally absent and is NOT required (it is still backed up);
#   - data/edge_rosters.json may be split into data/edge_rosters/ shards, so
#     neither form is required (both are backed up).
# No glob is ever required: a pattern has no single file to check.
REQUIRED_FILES = [
    "journal/vivek_bot_book.asx.json",
    "journal/vivek_bot_book.nasdaq.json",
    "journal/vivek_bot_book.crypto.json",
    "journal/vivek_bot_book.json",
    "public/data/vivek_bot_book.json",
    "journal/journal.json",
    "journal/scalp_journal.json",
    "scanner/config.py",
    "data/sector_map.json",
    "public/data/sector_map.json",
    "journal/confluence_state.json",
    "public/data/phasemap/alert_history.json",
    "data/alert_forward_returns.json",
    "public/data/funnel_history.json",
]

# Retention (2026-07-20): nightly snapshots were unbounded.
# Keep the newest N; backup() prunes older ones (the workflow stages deletions
# with `git add -A backups`). 30 dailies ≈ a month of restore points.
BACKUP_KEEP = 30

# The big ledgers (~15 MB together by 2026-12-20, against ~2.7 MB for the rest
# of a snapshot) ride only the newest LEDGER_KEEP snapshots (REFINE200 #81).
# Thirty full copies would add ~450 MB to every checkout of the repo, every CI
# job's included, for copies that buy little: the ledgers are append-mostly (a
# stamped return is frozen), so the newest good copy carries what the older
# ones did, and git history holds every committed version besides. A week of
# copies covers a bad write that lands unnoticed. prune() thins the older
# snapshots and records what it took in their manifest ("thinned"), and
# verify() does not count a thinned file as missing.
LEDGER_FILES = (
    "data/alert_forward_returns.json",
    "data/edge_rosters.json",
    "data/edge_rosters/*.json",
    "public/data/funnel_history.json",
)
LEDGER_KEEP = 7


def _dated_dirs() -> list[pathlib.Path]:
    """Timestamped backup dirs, oldest first. Anything else under backups/ is
    ignored — prune() must never delete a hand-made directory, and verify()
    must never pick one as 'the newest backup'."""
    if not BACKUP_DIR.exists():
        return []
    return sorted(d for d in BACKUP_DIR.iterdir()
                  if d.is_dir() and len(d.name) == 19 and d.name[4] == "-")


def prune(keep: int = BACKUP_KEEP) -> int:
    """Delete all but the newest `keep` timestamped backup dirs. Returns count
    removed. Timestamp-format dirs only — anything else is left untouched."""
    if not BACKUP_DIR.exists() or keep <= 0:
        return 0
    dated = _dated_dirs()
    removed = 0
    for d in dated[:-keep] if len(dated) > keep else []:
        shutil.rmtree(d, ignore_errors=True)
        removed += 1
        print(f"  prune {d.name}")
    thin_ledgers()
    return removed


def thin_ledgers(keep: int = LEDGER_KEEP) -> int:
    """Drop the LEDGER_FILES copies from every snapshot older than the newest
    `keep`, recording them in that snapshot's manifest as "thinned". Returns
    the number of files removed. Idempotent."""
    if keep <= 0:
        return 0
    removed = 0
    for d in _dated_dirs()[:-keep]:
        gone = [rel for rel in _expand(d, LEDGER_FILES) if (d / rel).is_file()]
        if not gone:
            continue
        for rel in gone:
            (d / rel).unlink()
        mf = d / "manifest.json"
        try:
            manifest = json.loads(mf.read_text())
        except Exception:                                  # noqa: BLE001
            manifest = {}
        manifest["files"] = [f for f in manifest.get("files", []) if f not in gone]
        manifest["thinned"] = sorted(set(manifest.get("thinned", [])) | set(gone))
        mf.write_text(json.dumps(manifest, indent=2))
        removed += len(gone)
        print(f"  thin  {d.name} ({len(gone)} ledger file(s))")
    return removed


def _expand(base: pathlib.Path, entries) -> list[str]:
    """BACKUP_FILES with each glob entry ('*' in it) replaced by the files it
    matches under `base` (sorted, POSIX-relative); literal entries pass
    through whether or not they exist (the callers say "skip")."""
    out: list[str] = []
    for rel in entries:
        if "*" in rel:
            out += sorted(p.relative_to(base).as_posix()
                          for p in base.glob(rel) if p.is_file())
        else:
            out.append(rel)
    return out


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")


def backup() -> pathlib.Path:
    ts      = _ts()
    dest    = BACKUP_DIR / ts
    dest.mkdir(parents=True, exist_ok=True)

    copied = []
    for rel in _expand(ROOT, BACKUP_FILES):
        src = ROOT / rel
        if not src.exists():
            print(f"  skip  {rel}  (not found)")
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        copied.append(rel)
        print(f"  copy  {rel}")

    # Write a manifest
    manifest = {
        "created_at": ts,
        "files":      copied,
        "root":       str(ROOT),
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))

    pruned = prune()
    if pruned:
        print(f"  pruned {pruned} old backup(s) (keep {BACKUP_KEEP})")
    print(f"\nBackup complete -> {dest}")
    return dest


def verify(backup_path: str | None = None) -> int:
    """Check a finished backup actually CONTAINS every REQUIRED_FILES entry.

    Returns 0 if the snapshot is complete, 1 otherwise (the caller exits with
    it). Defaults to the newest timestamped dir, which is the one the run that
    just finished wrote.

    Three questions, because a file can be useless in three ways:
      present?    - covers a path dropped from BACKUP_FILES and a source file
                    that vanished from the tree (backup() only prints "skip").
      non-empty?  - a 0-byte snapshot is WORSE than a missing one, because
                    restore() would happily copy it over the live file.
      parses?     - .json only. This is the half that reaches back past the
                    backup and checks the LIVE state set, since the copy is
                    byte-identical to the source: the nightly run is the only
                    job that touches all of these files every day, so it is the
                    only place a corrupt book gets noticed within 24 hours
                    rather than at restore time.
    """
    if backup_path:
        dest = pathlib.Path(backup_path)
        if not dest.exists():
            dest = BACKUP_DIR / backup_path
    else:
        dated = _dated_dirs()
        if not dated:
            print("VERIFY FAILED: no backups found under backups/", file=sys.stderr)
            return 1
        dest = dated[-1]

    if not dest.is_dir():
        print(f"VERIFY FAILED: not a backup directory: {dest}", file=sys.stderr)
        return 1

    # A ledger prune() thinned out of an older snapshot is not missing.
    try:
        thinned = set(json.loads((dest / "manifest.json").read_text()).get("thinned", []))
    except Exception:                                      # noqa: BLE001
        thinned = set()
    problems = []
    for rel in REQUIRED_FILES:
        if rel in thinned:
            continue
        f = dest / rel
        if not f.exists():
            problems.append(f"{rel}  MISSING from the backup")
            continue
        if f.stat().st_size == 0:
            problems.append(f"{rel}  EMPTY (0 bytes)")
            continue
        if rel.endswith(".json"):
            try:
                json.loads(f.read_text(encoding="utf-8"))
            except Exception as e:
                problems.append(f"{rel}  UNPARSEABLE ({type(e).__name__}: {e})")

    print(f"Verifying {dest.name}: {len(REQUIRED_FILES)} required file(s)")
    if problems:
        print(f"\nVERIFY FAILED - {len(problems)} problem(s):", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        print(
            "\nA required file is one whose absence means the snapshot is not a\n"
            "restore point. Either it was dropped from BACKUP_FILES in\n"
            "scripts/backup_journal.py, or it is gone from the working tree.",
            file=sys.stderr,
        )
        return 1
    print("  all present, non-empty, and parseable.")
    return 0


def _atomic_copy(src: pathlib.Path, dest: pathlib.Path) -> None:
    """Copy src over dest via a temp file + os.replace (project rule 7): a
    crash mid-restore leaves the old file or the new one, never half of one."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".restore-tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, dest)


def restore(backup_path: str, allow_incomplete: bool = False,
            confirm=input) -> list[str]:
    """Put a snapshot's DATA files back over the live tree. Returns what was
    restored ([] when refused or aborted).

    Verifies the snapshot first (the same check the nightly job runs) and
    refuses an incomplete one unless `allow_incomplete`. Never restores
    RESTORE_NEVER (code/config). Each file lands atomically."""
    src_dir = pathlib.Path(backup_path)
    if not src_dir.exists():
        # Try relative to BACKUP_DIR
        src_dir = BACKUP_DIR / backup_path
    if not src_dir.exists():
        print(f"ERROR: backup directory not found: {backup_path}", file=sys.stderr)
        sys.exit(1)

    manifest_file = src_dir / "manifest.json"
    if not manifest_file.exists():
        print("ERROR: not a valid backup (no manifest.json)", file=sys.stderr)
        sys.exit(1)

    if verify(str(src_dir)) != 0 and not allow_incomplete:
        print("Refusing to restore an incomplete snapshot (see above). A "
              "snapshot taken before a file joined REQUIRED_FILES fails this "
              "too; pass --allow-incomplete to restore what it does hold.",
              file=sys.stderr)
        return []

    manifest = json.loads(manifest_file.read_text())
    wanted = [rel for rel in _expand(src_dir, BACKUP_FILES)
              if rel not in RESTORE_NEVER and (src_dir / rel).exists()]
    print(f"Restoring backup from {manifest.get('created_at', '?')}")
    print(f"Files: {', '.join(wanted)}")
    print(f"Never restored (reference only): {', '.join(sorted(RESTORE_NEVER))}")
    print()
    answer = confirm("Type 'yes' to confirm restore (this overwrites live files): ").strip()
    if answer.lower() != "yes":
        print("Aborted.")
        return []

    restored = []
    for rel in wanted:
        _atomic_copy(src_dir / rel, ROOT / rel)
        restored.append(rel)
        print(f"  restored  {rel}")

    print(f"\nRestored {len(restored)} files.")
    return restored


# ---------------------------------------------------------------------------
# Off-site encrypted copy (2026-12-22)
# ---------------------------------------------------------------------------
# Until now every copy of the book sat on one GitHub account: the repository,
# backups/ inside that repository, and a 90-day run artifact. A force-push, an
# account lockout or a bad history rewrite takes all three together.
# `offsite` tars the newest snapshot, encrypts it with openssl and uploads it
# to a Cloudflare R2 bucket through R2's S3 endpoint with the runner's aws
# CLI. backup_book.yml runs it once the snapshot is committed.
#
# INERT until the owner sets all five secrets (OFFSITE_ENV): with none set it
# prints one ::notice:: and does nothing; with only some set it prints one
# ::warning:: naming the missing ones (names, never values).
#
# IT NEVER FAILS THE BACKUP: offsite() returns 0 whatever happens and says why
# in a ::warning::. The snapshot is committed by then, and an extra copy must
# not turn that night's run red or cost it the verify step.
#
# What stays off every command line: the passphrase (openssl reads it from the
# environment, `-pass env:`) and both R2 keys (the aws CLI reads them from the
# environment). The bucket name and the account id are addresses, not keys,
# and do appear in the aws arguments.
OFFSITE_ENV = ("OFFSITE_BACKUP_PASSPHRASE", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID",
               "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
OFFSITE_PREFIX = "book-backups"          # objects are <prefix>/<stamp>.tar.gz.enc
OFFSITE_README = "README-RESTORE.txt"    # how to open one, kept beside them
# AES-256, the key made from the passphrase by PBKDF2 (SHA-256, 600,000
# rounds). Spelled out, never left to openssl's defaults: those have moved
# between versions (the digest did, 1.0 to 1.1), and a restore years from now
# must not depend on which openssl took the copy. OPERATIONS.md and the README
# object repeat OFFSITE_DECRYPT; tests/test_backup_offsite.py holds the three
# together and runs the documented command against a real copy.
OFFSITE_CIPHER = ("-aes-256-cbc", "-pbkdf2", "-iter", "600000", "-md", "sha256")
OFFSITE_DECRYPT = ("openssl enc -d " + " ".join(OFFSITE_CIPHER)
                   + " -in {stamp}.tar.gz.enc -out {stamp}.tar.gz")
# The whole step is held well inside backup_book.yml's 4-minute step limit:
# two openssl calls, the upload, its read-back and the README.
OFFSITE_OPENSSL_TIMEOUT_S = 30
OFFSITE_UPLOAD_TIMEOUT_S = 75
OFFSITE_READBACK_TIMEOUT_S = 20
# A shorter passphrase earns a warning; the copy is still made.
OFFSITE_PASSPHRASE_MIN = 20
# config.clean_secret's trim set, character for character (a pasted secret can
# carry a byte-order mark or a trailing newline nobody can see: the 2026-08-01
# incident). This script runs on a bare Python and imports nothing from
# scanner/, so the set is repeated here and pinned equal by test. It matters
# most for the passphrase: a stored copy with a stray newline would encrypt
# with it, and the passphrase typed at restore time would not open the copy.
_SECRET_TRIM = " \t\r\n\ufeff\u200b\u200c\u200d\u200e\u200f"


class OffsiteProblem(Exception):
    """Why the off-site copy was not made, worded for the run page."""


def _clean_secret(value) -> str:
    return str(value or "").strip(_SECRET_TRIM)


def _annotate(level: str, msg: str) -> None:
    """One GitHub annotation (notice / warning) on the run page. Always ONE
    line of plain ASCII: the text can carry a tool's own error message or an
    exception's, and a second line would fall outside the annotation (one
    starting `::` would be read by the runner as a command of its own), while
    a character the console cannot encode would raise inside the handler
    that promises never to."""
    text = " ".join(str(msg).split()).encode("ascii", "replace").decode("ascii")
    print(f"::{level}::{text}", flush=True)


def _scrub(text: str, env: dict) -> str:
    """`text` (a tool's or an exception's own words), shortened, with every
    off-site secret's value replaced by ***. GitHub masks a secret in the log
    as well, but only its exact text: an account id pasted as the whole
    address would still show inside the address aws prints back, and this
    repository's run logs are public. So the bare id is hidden too."""
    hide = {_clean_secret(env.get(k)) for k in OFFSITE_ENV}
    hide.update(re.findall(r"[0-9a-f]{32}",
                           _clean_secret(env.get("R2_ACCOUNT_ID")).lower()))
    for value in sorted(hide, key=len, reverse=True):
        if len(value) >= 4:
            text = text.replace(value, "***")
    # Shortened only AFTER the scrub: a cut through the middle of a value
    # leaves half of it, which no mask can match. The start says what was
    # being done, the end is where a tool prints its reason.
    return text if len(text) <= 480 else f"{text[:160]} ... {text[-300:]}"


def _r2_endpoint(account: str) -> str | None:
    """R2's S3 endpoint for an account. Takes the bare 32-character account
    id, or the whole S3 address pasted from the R2 page (the likelier slip:
    that page shows the address), with its jurisdiction part if it has one."""
    v = account.strip().lower()
    m = re.fullmatch(r"(?:https://)?([0-9a-f]{32})((?:\.[a-z0-9-]+)?)"
                     r"\.r2\.cloudflarestorage\.com(?:/.*)?", v)
    if m:
        return f"https://{m.group(1)}{m.group(2)}.r2.cloudflarestorage.com"
    if re.fullmatch(r"[0-9a-f]{32}", v):
        return f"https://{v}.r2.cloudflarestorage.com"
    return None


def _offsite_readme() -> str:
    """The note uploaded beside the copies: how to open one. If GitHub is
    gone, OPERATIONS.md went with it, so the recipe lives in the bucket too.
    No secret in it."""
    return (
        "Vivek 5.0 - off-site copies of the paper bot book\n"
        "\n"
        "Each <stamp>.tar.gz.enc here is one nightly snapshot: the folder the\n"
        "repository keeps as backups/<stamp>/ (the stamp is UTC), tarred,\n"
        "gzipped and encrypted with OpenSSL - AES-256-CBC, the key made from\n"
        f"the passphrase by PBKDF2 (SHA-256, {OFFSITE_CIPHER[3]} rounds).\n"
        "\n"
        "To open one (OpenSSL 1.1.1 or newer; it asks for the passphrase):\n"
        "\n"
        f"  {OFFSITE_DECRYPT.format(stamp='<stamp>')}\n"
        "  tar -xzf <stamp>.tar.gz\n"
        "\n"
        "The passphrase is not stored in this bucket. It is the\n"
        "OFFSITE_BACKUP_PASSPHRASE secret of the GitHub repository, and the\n"
        "copy its owner kept when setting it. The full restore steps are in\n"
        "the repository's OPERATIONS.md, \"Backup and restore\".\n"
    )


def _sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _tool(argv: list[str], env: dict, timeout: int, doing: str) -> str:
    """Run openssl or aws; return its stdout. Any failure becomes an
    OffsiteProblem that says what was being done. `from None` on purpose: the
    original exception's text carries the argument list."""
    try:
        p = subprocess.run(argv, env=env, timeout=timeout,
                           capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        raise OffsiteProblem(f"{doing} took longer than {timeout}s") from None
    except OSError as e:
        raise OffsiteProblem(
            f"{doing} could not start ({e.strerror or type(e).__name__})") from None
    if p.returncode != 0:
        said = " ".join((p.stderr or p.stdout or "").split())
        raise OffsiteProblem(f"{doing} failed (exit {p.returncode}): {said}")
    return p.stdout


def _offsite(env: dict) -> None:
    vals = {k: _clean_secret(env.get(k)) for k in OFFSITE_ENV}
    missing = [k for k in OFFSITE_ENV if not vals[k]]
    if len(missing) == len(OFFSITE_ENV):
        _annotate("notice",
                  "Off-site copy is switched off: none of its secrets is set, "
                  "so this snapshot is kept on GitHub only. OPERATIONS.md, "
                  "\"Off-site copy\", has the steps to switch it on.")
        return
    if missing:
        raise OffsiteProblem("these secrets are not set: " + ", ".join(missing))

    dated = _dated_dirs()
    if not dated:
        raise OffsiteProblem("there is no snapshot under backups/ to copy")
    snap = dated[-1]            # the one this run took: the step follows it
    endpoint = _r2_endpoint(vals["R2_ACCOUNT_ID"])
    if not endpoint:
        raise OffsiteProblem("R2_ACCOUNT_ID is not a Cloudflare account id "
                             "(32 letters and digits)")
    bucket = vals["R2_BUCKET"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
        raise OffsiteProblem("R2_BUCKET is not a bucket name (3 to 63 "
                             "lower-case letters, digits and dashes)")
    for tool in ("openssl", "aws"):
        if not shutil.which(tool, path=env.get("PATH")):
            raise OffsiteProblem(f"`{tool}` is not on this machine")
    phrase = vals["OFFSITE_BACKUP_PASSPHRASE"]
    if len(phrase) < OFFSITE_PASSPHRASE_MIN or not phrase.isascii():
        _annotate("warning",
                  "OFFSITE_BACKUP_PASSPHRASE is shorter than "
                  f"{OFFSITE_PASSPHRASE_MIN} characters, or has characters "
                  "outside plain English letters, digits and punctuation. The "
                  "copy is still made. A longer plain passphrase is harder to "
                  "guess and types the same on every keyboard.")

    # Neither tool sees the other's secrets, and no stray AWS_* setting of the
    # machine (a profile, a session token) rides along.
    base = {k: v for k, v in env.items()
            if k not in OFFSITE_ENV and not k.startswith("AWS_")}
    ssl_env = {**base, "OFFSITE_BACKUP_PASSPHRASE": phrase}
    aws_env = {**base,
               "AWS_ACCESS_KEY_ID": vals["R2_ACCESS_KEY_ID"],
               "AWS_SECRET_ACCESS_KEY": vals["R2_SECRET_ACCESS_KEY"],
               "AWS_DEFAULT_REGION": "auto",          # R2's one region name
               "AWS_EC2_METADATA_DISABLED": "true",
               # aws CLI 2.23+ adds a checksum header by default that S3
               # look-alikes have refused; "when required" is right for both.
               "AWS_REQUEST_CHECKSUM_CALCULATION": "when_required",
               "AWS_RESPONSE_CHECKSUM_VALIDATION": "when_required",
               "AWS_PAGER": ""}
    key = f"{OFFSITE_PREFIX}/{snap.name}.tar.gz.enc"
    with tempfile.TemporaryDirectory(prefix="offsite-") as tmp:
        work = pathlib.Path(tmp)
        tgz = work / f"{snap.name}.tar.gz"
        enc = work / f"{snap.name}.tar.gz.enc"
        back = work / "roundtrip.tar.gz"
        with tarfile.open(tgz, "w:gz") as tar:
            tar.add(snap, arcname=snap.name)
        pass_arg = ["-pass", "env:OFFSITE_BACKUP_PASSPHRASE"]
        _tool(["openssl", "enc", *OFFSITE_CIPHER, "-salt",
               "-in", str(tgz), "-out", str(enc), *pass_arg],
              ssl_env, OFFSITE_OPENSSL_TIMEOUT_S, "encrypting the snapshot")
        # A copy nobody can open is worse than none: it reads as safety.
        # Decrypt it here, before it leaves, and compare.
        _tool(["openssl", "enc", "-d", *OFFSITE_CIPHER,
               "-in", str(enc), "-out", str(back), *pass_arg],
              ssl_env, OFFSITE_OPENSSL_TIMEOUT_S, "decrypting the copy to check it")
        digest = _sha256(tgz)
        if _sha256(back) != digest:
            raise OffsiteProblem("the encrypted copy did not decrypt back to "
                                 "the snapshot; nothing was uploaded")
        size = enc.stat().st_size
        where = ["--endpoint-url", endpoint]
        _tool(["aws", "s3", "cp", str(enc), f"s3://{bucket}/{key}", *where,
               "--only-show-errors"],
              aws_env, OFFSITE_UPLOAD_TIMEOUT_S, "uploading to the R2 bucket")
        # "aws said OK" is not "the bucket holds it": read the size back.
        got = _tool(["aws", "s3api", "head-object", "--bucket", bucket,
                     "--key", key, *where,
                     "--query", "ContentLength", "--output", "text"],
                    aws_env, OFFSITE_READBACK_TIMEOUT_S,
                    "reading the upload back").strip()
        if got != str(size):
            raise OffsiteProblem(f"the bucket reports {got[:20] or 'no size'} "
                                 f"for {key}; the upload was {size} bytes")
        note = ""
        readme = work / OFFSITE_README
        readme.write_text(_offsite_readme(), encoding="ascii")
        try:
            _tool(["aws", "s3", "cp", str(readme),
                   f"s3://{bucket}/{OFFSITE_PREFIX}/{OFFSITE_README}", *where,
                   "--only-show-errors"],
                  aws_env, OFFSITE_READBACK_TIMEOUT_S, "uploading the README")
        except OffsiteProblem as e:
            note = (" The how-to-open note beside it was not refreshed "
                    f"({_scrub(str(e), env)}).")
    _annotate("notice",
              f"Off-site copy uploaded and read back: {key} ({size:,} bytes; "
              f"the snapshot's tar has sha256 {digest[:16]}).{note}")


def offsite(env=None) -> int:
    """Encrypted copy of the newest snapshot to the R2 bucket. ALWAYS returns
    0: every failure is a ::warning:: on the run page, never a failed step
    (see the block comment above). `env` is for tests; default os.environ."""
    env = dict(os.environ if env is None else env)
    try:
        _offsite(env)
    except Exception as e:                                 # noqa: BLE001
        why = str(e) if isinstance(e, OffsiteProblem) else f"{type(e).__name__}: {e}"
        _annotate("warning",
                  f"Off-site copy NOT made: {_scrub(why, env)}. The snapshot itself is "
                  "committed; only the extra copy outside GitHub is missing.")
    return 0


def list_backups() -> None:
    if not BACKUP_DIR.exists():
        print("No backups directory found.")
        return
    backups = sorted(BACKUP_DIR.iterdir(), reverse=True)
    if not backups:
        print("No backups found.")
        return
    print(f"{'Backup':<26}  {'Files':>5}  {'Size':>8}")
    print("-" * 45)
    for b in backups:
        mf = b / "manifest.json"
        n_files = "?"
        if mf.exists():
            try:
                m      = json.loads(mf.read_text())
                n_files = len(m.get("files", []))
            except Exception:
                pass
        size = sum(f.stat().st_size for f in b.rglob("*") if f.is_file())
        print(f"{b.name:<26}  {str(n_files):>5}  {size/1024:>7.0f}K")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Backup/restore journal and scan data")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("backup",  help="Create a timestamped backup")
    rp = sub.add_parser("restore", help="Restore DATA from a backup")
    rp.add_argument("path", help="Backup directory name or path")
    rp.add_argument("--allow-incomplete", action="store_true",
                    help="restore what a snapshot that fails verify does hold")
    sub.add_parser("list", help="List available backups")
    vp = sub.add_parser("verify", help="Check a backup contains every required file")
    vp.add_argument("path", nargs="?", default=None,
                    help="Backup dir (default: the newest)")
    sub.add_parser("offsite", help="Encrypted copy of the newest backup to the "
                                   "R2 bucket (does nothing without its secrets)")
    args = ap.parse_args()

    if args.cmd == "backup":
        backup()
    elif args.cmd == "restore":
        restore(args.path, allow_incomplete=args.allow_incomplete)
    elif args.cmd == "list":
        list_backups()
    elif args.cmd == "verify":
        sys.exit(verify(args.path))
    elif args.cmd == "offsite":
        sys.exit(offsite())
    else:
        ap.print_help()
