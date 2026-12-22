"""The off-site encrypted copy of the nightly snapshot (2026-12-22).

Every copy of the book sat on one GitHub account: the repository, backups/ in
that repository and a 90-day run artifact. `backup_journal.py offsite` sends
the newest snapshot, tarred and encrypted with openssl, to a Cloudflare R2
bucket with the runner's aws CLI; backup_book.yml runs it after the commit.

What these tests hold:
  * it is INERT until the owner sets the secrets (one notice, nothing run);
  * it can never fail the backup (every failure is a warning, exit 0);
  * the passphrase and the two keys never reach a command line;
  * the copy in the bucket opens with the command OPERATIONS.md prints, and
    what comes out is the snapshot, byte for byte.

The real openssl does the encrypting here. `aws` is a stand-in on PATH that
keeps the "bucket" in a temp folder, so nothing touches the network. The
upload to a real R2 bucket cannot be tested from a test run; the first night
with the secrets set is that test (OPERATIONS.md says how to read it).
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unicodedata

import pytest
import yaml

from scanner import config

ROOT = pathlib.Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "backup_journal_offsite", ROOT / "scripts" / "backup_journal.py")
bj = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bj)

OPS = (ROOT / "OPERATIONS.md").read_text(encoding="utf-8")
WF = yaml.safe_load(
    (ROOT / ".github" / "workflows" / "backup_book.yml").read_text(encoding="utf-8"))
JOB = WF["jobs"]["backup"]
STEPS = JOB["steps"]
STEP = next(s for s in STEPS if "backup_journal.py offsite" in (s.get("run") or ""))

REAL_OPENSSL = shutil.which("openssl")

ACCOUNT = "0123456789abcdef0123456789abcdef"
SECRETS = {
    "OFFSITE_BACKUP_PASSPHRASE": "plum-harbour-lantern-quiet-seven-kettle",
    "R2_ACCOUNT_ID": ACCOUNT,
    "R2_ACCESS_KEY_ID": "AKIDexampleexampleexample0000001",
    "R2_SECRET_ACCESS_KEY": "s3cr3tKEYexampleexampleexampleexampleexample00000000000000000001",
    "R2_BUCKET": "vivek5-book",
}
# The three that are credentials. The account id and the bucket name are
# addresses: they are in the endpoint and the s3:// path by design.
CREDENTIALS = ("OFFSITE_BACKUP_PASSPHRASE", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")

_FAKE_AWS = r'''#!/usr/bin/env python3
"""A stand-in for the aws CLI: the bucket is a folder, every call is logged."""
import json, os, shutil, sys, time
argv = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"tool": "aws", "argv": argv, "env": {
        k: v for k, v in os.environ.items()
        if k.startswith(("AWS_", "R2_", "OFFSITE_"))}}) + "\n")
mode = os.environ.get("FAKE_AWS_MODE", "ok")
if mode == "fail":
    sys.stderr.write("upload failed: An error occurred (AccessDenied) when "
                     "calling the PutObject operation: Access Denied\n")
    sys.exit(1)
if mode == "fail_loud":
    # What the real CLI prints when it cannot reach the endpoint.
    sys.stderr.write('Could not connect to the endpoint URL: "%s/%s"\n' % (
        argv[argv.index("--endpoint-url") + 1], argv[3][len("s3://"):]))
    sys.exit(1)
if mode == "hang":
    time.sleep(8)
    sys.exit(0)
bucket_dir = os.environ["FAKE_BUCKET_DIR"]
def opt(name):
    return argv[argv.index(name) + 1]
if argv[:2] == ["s3", "cp"]:
    src, dest = argv[2], argv[3]
    assert dest.startswith("s3://"), dest
    if mode == "no_readme" and dest.endswith(".txt"):
        # The CLI's own words when it cannot connect: the whole address.
        sys.stderr.write('Could not connect to the endpoint URL: "%s/%s"\n' % (
            opt("--endpoint-url"), dest[len("s3://"):]))
        sys.exit(1)
    path = os.path.join(bucket_dir, dest[len("s3://"):])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(src, path)
    sys.exit(0)
if argv[:2] == ["s3api", "head-object"]:
    path = os.path.join(bucket_dir, opt("--bucket"), opt("--key"))
    size = os.path.getsize(path)
    print(size + 1 if mode == "wrong_size" else size)
    sys.exit(0)
sys.stderr.write("fake aws: unexpected call %r\n" % (argv,))
sys.exit(2)
'''

_FAKE_OPENSSL = r'''#!/usr/bin/env python3
"""Logs the call, then runs the real openssl."""
import json, os, subprocess, sys
argv = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"tool": "openssl", "argv": argv, "env": {
        k: v for k, v in os.environ.items()
        if k.startswith(("AWS_", "R2_", "OFFSITE_"))}}) + "\n")
rc = subprocess.run([%(real)r, *argv]).returncode
if rc == 0 and "-d" in argv and os.environ.get("FAKE_OPENSSL_MODE") == "garble":
    with open(argv[argv.index("-out") + 1], "wb") as f:
        f.write(b"not what went in")
sys.exit(rc)
'''


def _tree(tmp_path: pathlib.Path) -> pathlib.Path:
    """A synthetic repo root carrying every BACKUP_FILES path."""
    root = tmp_path / "repo"
    for rel in bj.BACKUP_FILES:
        f = root / rel.replace("*", "shard1")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{"ok": "%s"}' % rel if rel.endswith(".json") else "# config\n")
    return root


@pytest.fixture
def rig(tmp_path, monkeypatch):
    """A repo with one snapshot taken, the stand-in tools on PATH, and an env
    holding all five secrets. rig.run(**changes) calls offsite()."""
    # Only the tests that drive the copy need these; the workflow and runbook
    # pins below run everywhere.
    if not REAL_OPENSSL:
        pytest.skip("needs openssl")
    if os.name == "nt":
        pytest.skip("the stand-in aws and openssl are POSIX scripts")
    root = _tree(tmp_path)
    monkeypatch.setattr(bj, "ROOT", root)
    monkeypatch.setattr(bj, "BACKUP_DIR", root / "backups")
    stamps = iter(f"2026-12-{d:02d}T22-25-00" for d in range(20, 31))
    monkeypatch.setattr(bj, "_ts", lambda: next(stamps))
    snap = bj.backup()

    shim = tmp_path / "shimbin"
    shim.mkdir()
    (shim / "aws").write_text(_FAKE_AWS)
    (shim / "openssl").write_text(_FAKE_OPENSSL % {"real": REAL_OPENSSL})
    for tool in ("aws", "openssl"):
        (shim / tool).chmod(0o755)
    log = tmp_path / "calls.jsonl"
    log.write_text("")
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    pydir = str(pathlib.Path(sys.executable).parent)

    class Rig:
        pass

    r = Rig()
    r.root, r.snap, r.shim, r.bucket, r.tmp = root, snap, shim, bucket, tmp_path
    r.env = {"PATH": os.pathsep.join([str(shim), pydir, os.environ["PATH"]]),
             "FAKE_LOG": str(log), "FAKE_BUCKET_DIR": str(bucket), **SECRETS}

    def run(drop=(), **changes):
        env = {**r.env, **{k: str(v) for k, v in changes.items()}}
        for k in drop:
            env.pop(k, None)
        return bj.offsite(env=env)

    r.run = run
    r.calls = lambda tool=None: [
        c for c in map(json.loads, log.read_text().splitlines())
        if tool in (None, c["tool"])]
    r.object = lambda: (bucket / SECRETS["R2_BUCKET"] / bj.OFFSITE_PREFIX
                        / f"{snap.name}.tar.gz.enc")
    return r


def _lines(capsys, level):
    return [ln for ln in capsys.readouterr().out.splitlines()
            if ln.startswith(f"::{level}::")]


def _documented_decrypt() -> str:
    """The decrypt command exactly as OPERATIONS.md prints it."""
    found = [ln.strip() for ln in OPS.splitlines()
             if ln.strip().startswith("openssl enc -d ")]
    assert found, "OPERATIONS.md lost the command that opens an off-site copy"
    assert len(set(found)) == 1, f"OPERATIONS.md gives two different commands: {found}"
    return found[0]


def _same_tree(a: pathlib.Path, b: pathlib.Path) -> None:
    fa = sorted(p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file())
    fb = sorted(p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file())
    assert fa == fb and fa, (fa, fb)
    for rel in fa:
        assert (a / rel).read_bytes() == (b / rel).read_bytes(), rel


# --------------------------------------------------------------------------
# inert until the owner sets the secrets
# --------------------------------------------------------------------------

def test_with_no_secret_set_it_says_so_once_and_runs_nothing(rig, capsys):
    """Tonight's state. One notice, no warning, no tool started, exit 0."""
    assert rig.run(drop=SECRETS) == 0
    out = capsys.readouterr().out
    assert len(re.findall(r"^::notice::", out, re.M)) == 1, out
    assert "::warning::" not in out
    assert "switched off" in out
    assert rig.calls() == [], "nothing may run while it is switched off"
    assert not any(rig.bucket.iterdir())
    # The notice sends him to a section of OPERATIONS.md: it has to exist.
    section = re.search(r'OPERATIONS\.md, "([^"]+)"', out)
    assert section, out
    assert re.search(rf"^#+ .*{re.escape(section.group(1))}", OPS, re.M), (
        f"OPERATIONS.md has no heading {section.group(1)!r}")


def test_blank_and_whitespace_secrets_count_as_not_set(rig, capsys):
    """GitHub hands an unset secret to the step as an empty string."""
    assert rig.run(**{k: " \n" if i % 2 else "" for i, k in enumerate(SECRETS)}) == 0
    assert len(_lines(capsys, "notice")) == 1
    assert rig.calls() == []


@pytest.mark.parametrize("gone", list(SECRETS))
def test_a_half_set_up_copy_is_a_warning_that_names_what_is_missing(rig, capsys, gone):
    """Four of five set means he thinks it is on. Say which one is missing -
    by name: no value may be printed."""
    assert rig.run(drop=[gone]) == 0
    out = capsys.readouterr().out
    warn = re.findall(r"^::warning::.*$", out, re.M)
    assert len(warn) == 1 and "NOT made" in warn[0], out
    assert gone in warn[0]
    assert not [k for k in SECRETS if k != gone and k in warn[0]], "only the missing one"
    for value in SECRETS.values():
        assert value not in out
    assert rig.calls() == []


# --------------------------------------------------------------------------
# the copy itself
# --------------------------------------------------------------------------

def test_the_copy_in_the_bucket_opens_with_the_command_operations_md_prints(rig, capsys):
    """The round trip, through the documented command. If the cipher settings
    in the script and the runbook ever part, the backup still uploads every
    night and nobody can open it: this is the test that says so."""
    assert rig.run() == 0
    out = capsys.readouterr().out
    assert "::warning::" not in out, out
    done = re.findall(r"^::notice::.*$", out, re.M)
    assert len(done) == 1 and "uploaded and read back" in done[0], out
    obj = rig.object()
    assert obj.is_file(), "nothing reached the bucket"
    assert f"{bj.OFFSITE_PREFIX}/{rig.snap.name}.tar.gz.enc" in done[0]
    blob = obj.read_bytes()
    assert blob.startswith(b"Salted__"), "openssl's salted format"
    assert b"vivek_bot_book" not in blob and b'{"ok"' not in blob, "it is not encrypted"

    cmd = _documented_decrypt()
    assert cmd == bj.OFFSITE_DECRYPT.format(stamp="<stamp>"), (
        "OPERATIONS.md and backup_journal.OFFSITE_DECRYPT disagree")
    work = rig.tmp / "restore"
    work.mkdir()
    shutil.copy(obj, work / obj.name)
    env = {"PATH": os.environ["PATH"], "P": SECRETS["OFFSITE_BACKUP_PASSPHRASE"]}
    # The runbook's command asks for the passphrase; a test cannot type.
    argv = cmd.replace("<stamp>", rig.snap.name).split() + ["-pass", "env:P"]
    argv[0] = REAL_OPENSSL
    subprocess.run(argv, cwd=work, env=env, check=True, capture_output=True)
    assert "tar -xzf <stamp>.tar.gz" in OPS
    subprocess.run(["tar", "-xzf", f"{rig.snap.name}.tar.gz"], cwd=work, check=True)
    _same_tree(work / rig.snap.name, rig.snap)
    assert (work / rig.snap.name / "manifest.json").is_file()


def test_a_wrong_passphrase_does_not_open_it(rig):
    assert rig.run() == 0
    out = rig.tmp / "out.tar.gz"
    argv = [REAL_OPENSSL, "enc", "-d", *bj.OFFSITE_CIPHER, "-in", str(rig.object()),
            "-out", str(out), "-pass", "env:P"]
    p = subprocess.run(argv, env={"PATH": os.environ["PATH"], "P": "not the passphrase"},
                       capture_output=True)
    opened = p.returncode == 0 and subprocess.run(
        ["tar", "-tzf", str(out)], capture_output=True).returncode == 0
    assert not opened


def test_the_cipher_is_aes_256_with_a_pbkdf2_key_spelled_out():
    """Never openssl's defaults: they moved between versions, and a restore
    years on must not depend on which openssl took the copy."""
    c = list(bj.OFFSITE_CIPHER)
    assert c[0] == "-aes-256-cbc" and "-pbkdf2" in c
    assert c[c.index("-md") + 1] == "sha256"
    assert int(c[c.index("-iter") + 1]) >= 600_000


def test_no_credential_ever_reaches_a_command_line(rig):
    """`ps` shows every argument of every process to every user of a machine.
    The passphrase goes to openssl, and the keys to aws, through the
    environment only."""
    assert rig.run() == 0
    calls = rig.calls()
    assert {c["tool"] for c in calls} == {"aws", "openssl"}
    for c in calls:
        joined = "\x00".join(c["argv"])
        for name in CREDENTIALS:
            assert SECRETS[name] not in joined, f"{name} is in {c['tool']}'s arguments"
    for c in rig.calls("openssl"):
        i = c["argv"].index("-pass")
        assert c["argv"][i + 1] == "env:OFFSITE_BACKUP_PASSPHRASE"
        assert c["env"].get("OFFSITE_BACKUP_PASSPHRASE") == SECRETS["OFFSITE_BACKUP_PASSPHRASE"]
        assert not [k for k in c["env"] if k.startswith(("R2_", "AWS_"))], (
            "openssl has no business holding the bucket's keys")
    for c in rig.calls("aws"):
        assert c["env"]["AWS_ACCESS_KEY_ID"] == SECRETS["R2_ACCESS_KEY_ID"]
        assert c["env"]["AWS_SECRET_ACCESS_KEY"] == SECRETS["R2_SECRET_ACCESS_KEY"]
        assert not [k for k in c["env"] if k.startswith(("R2_", "OFFSITE_"))], (
            "aws has no business holding the passphrase")


def test_the_upload_goes_to_r2s_s3_endpoint_and_is_read_back(rig):
    assert rig.run(AWS_PROFILE="someone-elses", AWS_SESSION_TOKEN="stale") == 0
    cp, head, readme = rig.calls("aws")
    key = f"{bj.OFFSITE_PREFIX}/{rig.snap.name}.tar.gz.enc"
    assert cp["argv"][:2] == ["s3", "cp"]
    assert cp["argv"][3] == f"s3://{SECRETS['R2_BUCKET']}/{key}"
    assert head["argv"][:2] == ["s3api", "head-object"], "the read-back"
    assert readme["argv"][3].endswith(f"/{bj.OFFSITE_PREFIX}/{bj.OFFSITE_README}")
    for c in (cp, head, readme):
        i = c["argv"].index("--endpoint-url")
        assert c["argv"][i + 1] == f"https://{ACCOUNT}.r2.cloudflarestorage.com"
        assert c["env"]["AWS_DEFAULT_REGION"] == "auto"
        assert c["env"]["AWS_REQUEST_CHECKSUM_CALCULATION"] == "when_required"
        assert c["env"]["AWS_RESPONSE_CHECKSUM_VALIDATION"] == "when_required"
        assert "AWS_PROFILE" not in c["env"] and "AWS_SESSION_TOKEN" not in c["env"], (
            "a stray AWS setting of the machine rode along")


def test_the_newest_snapshot_is_the_one_copied(rig):
    newer = bj.backup()
    assert newer.name > rig.snap.name
    assert rig.run() == 0
    held = sorted(p.name for p in (rig.bucket / SECRETS["R2_BUCKET"] / bj.OFFSITE_PREFIX).iterdir())
    assert held == sorted([bj.OFFSITE_README, f"{newer.name}.tar.gz.enc"])


def test_the_note_beside_the_copies_says_how_to_open_one(rig):
    """If GitHub is gone OPERATIONS.md went with it, so the recipe is in the
    bucket too - the same command, and no secret."""
    assert rig.run() == 0
    note = (rig.bucket / SECRETS["R2_BUCKET"] / bj.OFFSITE_PREFIX / bj.OFFSITE_README).read_text()
    assert note.isascii()
    assert _documented_decrypt() in note
    assert "Vivek 5.0" in note
    for value in SECRETS.values():
        assert value not in note


def test_a_pasted_passphrase_with_invisible_baggage_encrypts_like_the_clean_one(rig):
    """A byte-order mark in front or a newline behind is invisible in the
    GitHub secrets box. Left in, the copy would be encrypted with it and the
    passphrase he typed at restore time would not open it."""
    clean = SECRETS["OFFSITE_BACKUP_PASSPHRASE"]
    assert rig.run(OFFSITE_BACKUP_PASSPHRASE=f"\ufeff{clean} \r\n") == 0
    out = rig.tmp / "out.tar.gz"
    subprocess.run([REAL_OPENSSL, "enc", "-d", *bj.OFFSITE_CIPHER, "-in", str(rig.object()),
                    "-out", str(out), "-pass", "env:P"],
                   env={"PATH": os.environ["PATH"], "P": clean}, check=True, capture_output=True)
    subprocess.run(["tar", "-tzf", str(out)], check=True, capture_output=True)


def test_the_trim_set_is_config_clean_secrets():
    """backup_journal.py runs on a bare Python and imports nothing from
    scanner/, so it repeats config.clean_secret's trim set. Held equal here,
    over every space, control and format character there is below U+3000."""
    for cp in range(0x3000 + 1):
        ch = chr(cp)
        if not (ch.isspace() or unicodedata.category(ch) in ("Cf", "Cc", "Zs")):
            continue
        probe = f"{ch}a{ch}b{ch}"
        assert bj._clean_secret(probe) == config.clean_secret(probe), f"U+{cp:04X}"
    assert bj._clean_secret(None) == config.clean_secret(None) == ""


def test_a_short_or_exotic_passphrase_warns_and_still_copies(rig, capsys):
    for weak in ("short-one", "pässwörd-lång-nog-för-att-räknas"):
        assert rig.run(OFFSITE_BACKUP_PASSPHRASE=weak) == 0
        out = capsys.readouterr().out
        assert len(re.findall(r"^::warning::", out, re.M)) == 1, out
        assert "OFFSITE_BACKUP_PASSPHRASE" in out and weak not in out
        assert "uploaded and read back" in out, "a weak passphrase still beats no copy"


@pytest.mark.parametrize("given,want", [
    (ACCOUNT, f"https://{ACCOUNT}.r2.cloudflarestorage.com"),
    (ACCOUNT.upper(), f"https://{ACCOUNT}.r2.cloudflarestorage.com"),
    (f"https://{ACCOUNT}.r2.cloudflarestorage.com", f"https://{ACCOUNT}.r2.cloudflarestorage.com"),
    (f"https://{ACCOUNT}.r2.cloudflarestorage.com/vivek5-book",
     f"https://{ACCOUNT}.r2.cloudflarestorage.com"),
    (f"{ACCOUNT}.eu.r2.cloudflarestorage.com", f"https://{ACCOUNT}.eu.r2.cloudflarestorage.com"),
    ("my-account", None),
    (ACCOUNT[:-1], None),
    (f"https://{ACCOUNT}.example.com", None),
    (f"{ACCOUNT}.r2.cloudflarestorage.com.evil.example", None),
])
def test_the_account_id_may_be_pasted_as_the_whole_address(given, want):
    """The R2 page shows the S3 address, not the bare id, so that is the
    likelier paste. Anything that is neither is refused before a request is
    built from it."""
    assert bj._r2_endpoint(given) == want


# --------------------------------------------------------------------------
# it can never fail the backup
# --------------------------------------------------------------------------

def _refused(rig, capsys, **changes):
    assert rig.run(**changes) == 0, "the off-site copy must never fail the backup"
    out = capsys.readouterr().out
    warn = re.findall(r"^::warning::.*$", out, re.M)
    assert len(warn) == 1 and "NOT made" in warn[0], out
    assert "uploaded and read back" not in out
    for name in CREDENTIALS:
        assert SECRETS[name] not in out
    return warn[0]


def test_a_refused_upload_is_a_warning_with_what_r2_said(rig, capsys):
    said = _refused(rig, capsys, FAKE_AWS_MODE="fail")
    assert "uploading to the R2 bucket failed" in said and "AccessDenied" in said


@pytest.mark.parametrize("pasted", [
    ACCOUNT,
    f"https://{ACCOUNT}.r2.cloudflarestorage.com/",
    f"HTTPS://{ACCOUNT.upper()}.R2.CLOUDFLARESTORAGE.COM",
])
def test_an_address_aws_prints_back_never_shows_the_account_or_the_bucket(
        rig, capsys, pasted):
    """The run log of a public repository is public. GitHub masks a secret's
    exact text only, so an account id pasted as the whole address (with a
    slash, or in capitals) would show inside the address the CLI prints when
    it cannot connect."""
    said = _refused(rig, capsys, FAKE_AWS_MODE="fail_loud", R2_ACCOUNT_ID=pasted)
    assert "Could not connect to the endpoint URL" in said
    assert ACCOUNT not in said.lower() and SECRETS["R2_BUCKET"] not in said
    assert "***" in said and f"/{bj.OFFSITE_PREFIX}/{rig.snap.name}" in said


def test_a_long_error_is_shortened_only_after_its_values_are_hidden():
    """Cut first, and a value on the cut leaves half of itself in a public
    log, where neither this scrub nor GitHub's mask can match it. Every
    position of a value against the cut, at both ends of the kept text."""
    for name, value in SECRETS.items():
        for lead in range(0, 700, 7):
            text = "uploading failed: " + "x" * lead + value + "y" * (700 - lead)
            said = bj._scrub(text, SECRETS)
            assert len(said) < 500 and said.startswith("uploading failed: ")
            shown = [value[i:i + 8] for i in range(len(value) - 7) if value[i:i + 8] in said]
            assert not shown, (name, lead, shown)
    assert bj._scrub("short and clean", SECRETS) == "short and clean"


def test_a_hung_upload_is_cut_off_and_is_a_warning(rig, capsys, monkeypatch):
    monkeypatch.setattr(bj, "OFFSITE_UPLOAD_TIMEOUT_S", 1)
    assert "took longer than 1s" in _refused(rig, capsys, FAKE_AWS_MODE="hang")


def test_an_upload_the_bucket_does_not_hold_is_a_warning(rig, capsys):
    """`aws s3 cp` exiting 0 is not the bucket holding the object."""
    assert "the bucket reports" in _refused(rig, capsys, FAKE_AWS_MODE="wrong_size")


def test_a_copy_that_does_not_decrypt_back_is_never_uploaded(rig, capsys):
    """A copy nobody can open reads as safety and is not."""
    assert "did not decrypt back" in _refused(rig, capsys, FAKE_OPENSSL_MODE="garble")
    assert rig.calls("aws") == [], "nothing may be uploaded"


@pytest.mark.parametrize("tool", ["aws", "openssl"])
def test_a_missing_tool_is_a_warning(rig, capsys, tool):
    (rig.shim / tool).unlink()
    real = [d for d in os.environ["PATH"].split(os.pathsep)
            if not (pathlib.Path(d) / tool).exists()]
    said = _refused(rig, capsys, PATH=os.pathsep.join([str(rig.shim), *real]))
    assert f"`{tool}` is not on this machine" in said


def test_a_bad_account_id_or_bucket_name_is_refused_without_printing_it(rig, capsys):
    said = _refused(rig, capsys, R2_ACCOUNT_ID="definitely-not-an-id")
    assert "R2_ACCOUNT_ID" in said and "definitely-not-an-id" not in said
    said = _refused(rig, capsys, R2_BUCKET="My Bucket/../x")
    assert "R2_BUCKET" in said and "My Bucket" not in said
    assert rig.calls() == []


def test_no_snapshot_to_copy_is_a_warning(rig, capsys):
    shutil.rmtree(rig.snap)
    assert "no snapshot" in _refused(rig, capsys)


def test_a_crash_inside_is_still_exit_zero(rig, capsys, monkeypatch):
    """Whatever is wrong in here, the snapshot is already committed."""
    def boom():
        raise RuntimeError(f"kaboom {SECRETS['R2_SECRET_ACCESS_KEY']}")
    monkeypatch.setattr(bj, "_dated_dirs", boom)
    said = _refused(rig, capsys)
    assert "RuntimeError" in said and "kaboom ***" in said


def test_a_warning_is_one_plain_line_whatever_the_error_text_holds(rig, capsys, monkeypatch):
    """The warning repeats an exception's or a tool's own words. A line break
    in them would push the rest outside the annotation, and a line that
    starts `::` is a command to the runner; a character the console cannot
    encode would raise inside the handler that must not."""
    def boom():
        raise RuntimeError("first line\n::error::forged\r\n::add-mask::x \u2603 caf\u00e9")
    monkeypatch.setattr(bj, "_dated_dirs", boom)
    assert rig.run() == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert [ln for ln in lines if ln.startswith("::")] == [ln for ln in lines if "NOT made" in ln]
    assert len([ln for ln in lines if ln.startswith("::warning::")]) == 1, out
    assert not [ln for ln in lines if ln.startswith(("::error::", "::add-mask::"))], out
    assert out.isascii() and "first line ::error::forged" in out


def test_a_failed_note_does_not_undo_the_copy(rig, capsys):
    """And its reason, which repeats aws's own words, hides the account and
    the bucket like the failure warning does (the id pasted as the whole
    address, which GitHub's exact-text masking would miss)."""
    assert rig.run(FAKE_AWS_MODE="no_readme",
                   R2_ACCOUNT_ID=f"HTTPS://{ACCOUNT.upper()}.R2.CLOUDFLARESTORAGE.COM") == 0
    out = capsys.readouterr().out
    assert "uploaded and read back" in out and "::warning::" not in out
    assert "note beside it was not refreshed" in out
    assert "Could not connect to the endpoint URL" in out and "***" in out
    assert ACCOUNT not in out.lower() and SECRETS["R2_BUCKET"] not in out
    assert rig.object().is_file()


def test_the_command_line_entry_exits_zero_with_nothing_set(tmp_path):
    """The workflow's exact command, on a bare interpreter with no secrets:
    the state every run is in until the owner switches it on."""
    env = {k: v for k, v in os.environ.items()
           if k not in bj.OFFSITE_ENV and not k.startswith("AWS_")}
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "backup_journal.py"),
                        "offsite"], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert p.stdout.count("::notice::") == 1 and "::warning::" not in p.stdout


# --------------------------------------------------------------------------
# the workflow step
# --------------------------------------------------------------------------

def test_the_step_hands_over_exactly_the_five_secrets_through_env():
    assert STEP["run"].strip() == "python3 scripts/backup_journal.py offsite"
    assert STEP["env"] == {k: "${{ secrets.%s }}" % k for k in bj.OFFSITE_ENV}
    assert set(bj.OFFSITE_ENV) == set(SECRETS)
    for s in STEPS:
        assert "secrets." not in (s.get("run") or ""), (
            "a secret is read through env, never written into a run: block")


def test_the_step_can_never_fail_or_stall_the_backup_job():
    """Three layers: the script exits 0 (above); continue-on-error covers a
    crash of the script itself; and its time limit sits above everything the
    script may wait for and well below the job's."""
    assert STEP.get("continue-on-error") is True
    limit = STEP.get("timeout-minutes")
    assert isinstance(limit, int)
    waits = (2 * bj.OFFSITE_OPENSSL_TIMEOUT_S + bj.OFFSITE_UPLOAD_TIMEOUT_S
             + 2 * bj.OFFSITE_READBACK_TIMEOUT_S)
    assert waits < 180 < limit * 60, "the script must give up before the step is killed"
    assert limit <= JOB["timeout-minutes"] // 2, "it must leave the job time to verify"


def test_the_step_runs_after_the_push_and_before_the_verify():
    """After the commit and push, so it can never delay or lose the snapshot.
    Before verify, which stays the last step for its own reason, so the night
    verify fails still has its copy outside GitHub."""
    at = STEPS.index(STEP)
    commit = next(i for i, s in enumerate(STEPS) if "git push origin HEAD:main" in (s.get("run") or ""))
    verify = next(i for i, s in enumerate(STEPS) if "backup_journal.py verify" in (s.get("run") or ""))
    assert commit < at < verify
    assert verify == len(STEPS) - 1, "verify is deliberately the last step"
    assert STEP.get("if") == "steps.gate.outputs.run == 'true'", (
        "only the run that took the snapshot copies it")


def test_the_job_that_holds_the_keys_runs_only_mains_own_code():
    """workflow_run fires for any finished run of a workflow with a scan's
    name, a pull request's included. That is harmless only while this job
    checks out main and takes nothing from the run that woke it; with keys in
    the job, hold both."""
    checkout = next(s for s in STEPS if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["ref"] == "main"
    text = (ROOT / ".github" / "workflows" / "backup_book.yml").read_text(encoding="utf-8")
    code = "\n".join(ln.split(" #")[0] for ln in text.splitlines()
                     if not ln.lstrip().startswith("#"))
    for taken in ("github.event.workflow_run", "github.head_ref", "github.event.pull_request"):
        assert taken not in code, taken
    outside = [s["uses"] for s in STEPS if s.get("uses") and not s["uses"].startswith("actions/")]
    assert not outside, f"a third-party action in the job that holds the keys: {outside}"


def test_only_the_backup_workflow_holds_the_off_site_secrets():
    """A key in one job is a key in one job. Nothing else needs these."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        if path.name == "backup_book.yml":
            continue
        text = path.read_text(encoding="utf-8")
        for name in bj.OFFSITE_ENV:
            assert name not in text, f"{path.name} names {name}"


def test_operations_md_names_every_secret_and_where_the_copies_live():
    for name in bj.OFFSITE_ENV:
        assert f"`{name}`" in OPS, f"OPERATIONS.md does not explain {name}"
    assert bj.OFFSITE_README in OPS
    assert f"{bj.OFFSITE_PREFIX}/" in OPS
