"""NEXT100 Stage 1 -- the book is the only track record, so its integrity
gate and its writer must be able to catch what would otherwise reach main.

  #7  `vivek_run --verify` proves the book APPEND-ONLY against git HEAD (a
      closed row never rewritten or dropped, an open row never vanishing,
      the closed count never falling -- bar the MAX_CLOSED trim, exactly) and
      checks every open row's money (entry/risk/units/notional finite > 0,
      a long's stop never below its original, booked_pct = its exits).
  #8  the book writes can never publish a bare NaN (JSON.parse rejects it and
      the deck, journal and status lamp all go blank), and a non-finite fill
      is refused instead of skipping the stop-cap check.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from scanner import config
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import (_aest, _enable, _frame, _mfile, _row, _vpos,
                                  _write_market_book)

pytestmark = pytest.mark.risk


def _strict(text: str):
    """json.loads that refuses NaN / Infinity, as JSON.parse does."""
    def _no(tok):
        raise ValueError(f"non-JSON constant {tok}")
    return json.loads(text, parse_constant=_no)


def _closed(rid, r=1.25, **kw):
    row = _vpos(rid.split("-")[0], id=rid, status="closed", realized_r=r,
                exit_reason="stop", exit_date="2024-01-05", booked_pct=1.0,
                exits=[{"reason": "stop", "price": 95.0, "pct": 1.0, "date": "2024-01-05"}])
    row.update(kw)
    return row


# ── #7 (b): open-row money checks (no git needed) ────────────────────────────

def _probs_for(tmp_path, monkeypatch, row):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[row])
    vr._write_combined()
    return vr.verify_books()


def test_a_healthy_runner_passes(tmp_path, monkeypatch):
    row = _vpos(id="BHP-1", stop=100.0, booked_pct=0.25, realized_r=0.375,
                exits=[{"reason": "tp1", "price": 106.0, "pct": 0.25, "date": "2024-01-03"}])
    assert _probs_for(tmp_path, monkeypatch, row) == []


@pytest.mark.parametrize("over,needle", [
    ({"stop": 95.0}, "'stop' 95 is BELOW the original stop 96"),
    ({"units": float("nan")}, "'units' is not a finite number > 0"),
    ({"notional": 0.0}, "'notional' is not a finite number > 0"),
    ({"entry": None}, "'entry' is not a finite number > 0"),
    ({"risk": float("inf")}, "'risk' is not a finite number > 0"),
    ({"booked_pct": 0.25}, "'booked_pct' 0.25 does not match its exits' pct sum 0"),
    ({"booked_pct": 1.5}, "'booked_pct' is not in [0, 1]"),
    ({"realized_r": float("nan")}, "'realized_r' is not finite"),
    ({"stop": None}, "'stop' is not a finite number"),
])
def test_a_bad_open_row_fails_naming_market_id_and_field(tmp_path, monkeypatch, over, needle):
    probs = _probs_for(tmp_path, monkeypatch, _vpos(id="BHP-1", **over))
    assert any(p.startswith("asx: open BHP-1 ") and needle in p for p in probs), probs


def test_the_stop_check_has_float_slack_not_room(tmp_path, monkeypatch):
    """8-dp rounding puts entry - risk a hair off the stop it came from."""
    ok = _vpos(id="BHP-1", entry=12.23999977, risk=2.563042, stop=9.67695777)
    assert _probs_for(tmp_path, monkeypatch, ok) == []
    bad = _vpos(id="BHP-1", entry=12.23999977, risk=2.563042, stop=9.6769)
    assert any("BELOW the original" in p for p in _probs_for(tmp_path, monkeypatch, bad))


# ── the entry date and the dollars of 1R (2026-12-22) ────────────────────────

# The gate fails on a row main holds and on one this very run made: only the first
# is mended by a restore, and a needless restore drops every trade since the backup.
RESTORE = ("What to do: OPERATIONS.md, Runbook 2. If main's own copy of the book fails this too, "
           "put the last good copy back; if it passes, this run made the fault and nothing was "
           "saved. Never type a value in")


@pytest.mark.parametrize("bad", [None, "", "soon", "2024-13-01", 20240101, ["2024-01-01"],
                                 # The time stop does not cut the time off, so nor may the gate.
                                 "2024-01-01T10:00:00+11:00", "missing"])
def test_an_entry_date_the_time_stop_cannot_read_fails(tmp_path, monkeypatch, bad):
    """The row was managed to its stop and targets for ever and nothing said
    that its 28-day time stop could not fire."""
    row = _vpos(id="BHP-1", entry_date=bad)
    if bad == "missing":
        del row["entry_date"]
    assert vr._held_days(row, "2024-03-01") is None, "the premise: no time stop"
    (prob,) = _probs_for(tmp_path, monkeypatch, row)
    assert prob.startswith("asx: open BHP-1 'entry_date' does not read as a date (")
    assert f"its {config.VIVEK_BOT_MAX_HOLD_DAYS}-day time stop would never fire. {RESTORE}" in prob
    assert prob.isascii()


@pytest.mark.parametrize("market,saved,entry_date,ok", [
    # 23:15 UTC on the 1st is 10:15 on the 2nd in Sydney: a fill of that run.
    ("asx", "2024-01-01T23:15:00+00:00", "2024-01-02", True),
    ("asx", "2024-01-01T23:15:00+00:00", "2024-01-03", False),
    # 00:30 UTC on the 3rd is still the 2nd in New York.
    ("nasdaq", "2024-01-03T00:30:00+00:00", "2024-01-02", True),
    ("nasdaq", "2024-01-03T00:30:00+00:00", "2024-01-03", False),
    ("crypto", "2024-01-02T00:05:00+00:00", "2024-01-02", True),
    ("crypto", "2024-01-02T00:05:00+00:00", "2025-01-02", False),
    # No save stamp that reads: nothing to hold a date against.
    ("asx", None, "2099-01-01", True),
    ("asx", "not a time", "2099-01-01", True),
    ("nasdaq", "0001-01-01T00:00:00+00:00", "2024-01-02", True),
])
def test_an_entry_date_after_the_book_was_saved_fails_on_the_markets_own_date(
        tmp_path, monkeypatch, market, saved, entry_date, ok):
    _enable(monkeypatch, tmp_path)
    book = {"version": 2, "mode": "paper", "market": market, "closed": [],
            "open": [_vpos("AAA", market, id="AAA-1", entry_date=entry_date)]}
    if saved is not None:
        book["updated_at"] = saved
    _mfile(tmp_path, market).write_text(json.dumps(book), encoding="utf-8")
    vr._write_combined()
    probs = vr.verify_books()
    if ok:
        assert probs == []
        return
    (prob,) = probs
    day = "2024-01-02"
    assert prob.startswith(f"{market}: open AAA-1 'entry_date' {entry_date} is after the day "
                           f"the book was saved ({day}) - its ")
    assert f"time stop would fire late. {RESTORE}" in prob and prob.isascii()


@pytest.mark.parametrize("bad", [None, 0, 0.0, -100.0, float("nan"), float("inf"), "lots"])
def test_a_risk_in_dollars_that_is_no_amount_fails(tmp_path, monkeypatch, bad):
    probs = _probs_for(tmp_path, monkeypatch, _vpos(id="BHP-1", risk_usd=bad))
    (prob,) = [p for p in probs if "BHP-1" in p]      # a bare NaN also fails the derived view
    assert prob.startswith("asx: open BHP-1 'risk_usd' is not a finite number > 0 (")
    assert f"this position's loss would not count. {RESTORE}" in prob and prob.isascii()


def test_a_row_with_no_risk_in_dollars_at_all_is_not_one(tmp_path, monkeypatch):
    row = _vpos(id="BHP-1")
    del row["risk_usd"]
    assert _probs_for(tmp_path, monkeypatch, row) == []


def test_a_book_a_real_run_filled_and_saved_passes(tmp_path, monkeypatch):
    """The gate runs behind the bot's own writer in every scan: what that
    writes has to pass it, on the wall clock it stamps the save with."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni, now=_aest(2024, 1, 2, 11, 0))
    (row,) = bk["open"]
    assert row["entry_date"] == "2024-01-02" and row["risk_usd"] > 0
    assert vr._saved_day("asx", json.loads(_mfile(tmp_path, "asx").read_text(encoding="utf-8")))
    assert vr.verify_books() == []


def test_the_committed_book_verifies_clean():
    """The real book, as committed: zero false alarms (resized rows included)."""
    for m in config.MARKETS:
        f = vr.ROOT / "journal" / f"vivek_bot_book.{m}.json"
        if f.exists():
            book = json.loads(f.read_text(encoding="utf-8"))
            assert vr._open_row_money_problems(m, book.get("open") or [], vr._saved_day(m, book)) == []


# ── #7 (a): append-only against git HEAD ─────────────────────────────────────

def _git(repo, *args):
    # Like vivek_run._head_books: an exported GIT_DIR / GIT_WORK_TREE (a hook)
    # must never send this scratch repo's add + commit to the outer one.
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args],
                   cwd=repo, check=True, capture_output=True, env=env)


@pytest.fixture
def committed(tmp_path, monkeypatch):
    """A git repo whose HEAD holds an ASX book with two open and two closed
    rows; returns (edit, verify): edit(fn) rewrites the working-tree book
    through fn(book) and re-derives the combined view, verify() runs the gate."""
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    jdir = repo / "journal"
    jdir.mkdir(parents=True)
    _enable(monkeypatch, jdir)
    _write_market_book(jdir, "asx",
                       open_=[_vpos("BHP", id="BHP-1"), _vpos("CBA", id="CBA-1")],
                       closed=[_closed("OLD-1"), _closed("MID-1", r=-1.0)])
    vr._write_combined()
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "seed")

    def edit(fn):
        book = json.loads(_mfile(jdir, "asx").read_text(encoding="utf-8"))
        fn(book)
        _mfile(jdir, "asx").write_text(json.dumps(book), encoding="utf-8")
        vr._write_combined()

    return edit, vr.verify_books


def test_an_untouched_book_is_clean(committed):
    _, verify = committed
    assert verify() == []


def test_closing_an_open_row_and_appending_is_legal(committed):
    edit, verify = committed

    def close(b):
        row = b["open"].pop(0)
        row.update(status="closed", realized_r=-1.0)
        b["closed"].append(row)
    edit(close)
    assert verify() == []


def test_a_rewritten_closed_r_fails(committed):
    edit, verify = committed
    edit(lambda b: b["closed"][1].update(realized_r=2.0))
    probs = verify()
    assert any("asx: closed MID-1 was REWRITTEN (realized_r)" in p for p in probs), probs


def test_a_dropped_open_row_fails(committed):
    edit, verify = committed
    edit(lambda b: b["open"].pop(1))
    probs = verify()
    assert any("asx: open CBA-1 VANISHED" in p for p in probs), probs


def test_a_removed_closed_row_fails_and_the_count_may_not_fall(committed):
    edit, verify = committed
    edit(lambda b: b["closed"].pop(1))
    probs = verify()
    assert any("asx: closed MID-1 is GONE" in p for p in probs), probs
    assert any("closed count fell from 2 to 1" in p for p in probs), probs


def test_the_max_closed_trim_drops_exactly_the_oldest(committed, monkeypatch):
    edit, verify = committed
    monkeypatch.setattr(vr, "MAX_CLOSED", 2)

    def trim_oldest(b):
        b["closed"] = b["closed"][1:] + [_closed("NEW-1")]
    edit(trim_oldest)
    assert verify() == []

    def trim_middle(b):                       # HEAD held [OLD-1, MID-1]
        b["closed"] = [_closed("OLD-1"), _closed("NEW-2")]     # dropped MID-1, kept OLD-1
    edit(trim_middle)
    assert any("MID-1 is GONE" in p for p in verify())


@pytest.mark.parametrize("closed_now,needle", [
    # At the cap with NOTHING new closed: a rewrite of the oldest row is a
    # rewrite, not a trim (the old allowance accepted any front run once full).
    ([_closed("OLD-1", r=9.9), _closed("MID-1", r=-1.0)], "closed OLD-1 was REWRITTEN"),
    # Both rows rewritten, still nothing new.
    ([_closed("OLD-1", r=9.9), _closed("MID-1", r=9.9)], "closed MID-1 was REWRITTEN"),
    # A rewrite moved to the END, posing as trim + append: a closed id never
    # closes twice.
    ([_closed("MID-1", r=-1.0), _closed("OLD-1", r=9.9)], "closed OLD-1 was REWRITTEN"),
    # One new close drops exactly ONE row; dropping two is a loss.
    ([_closed("NEW-1")], "closed MID-1 is GONE"),
])
def test_the_trim_allowance_is_exactly_the_overflow(committed, monkeypatch, closed_now, needle):
    edit, verify = committed
    monkeypatch.setattr(vr, "MAX_CLOSED", 2)              # HEAD's file is AT the cap
    edit(lambda b: b.update(closed=[copy.deepcopy(r) for r in closed_now]))
    probs = verify()
    assert any(needle in p for p in probs), probs


def test_the_trim_keeps_the_survivors_in_order(monkeypatch):
    """The trim slices the FRONT off an ordered list: survivors shuffled
    while a row went missing is not that trim."""
    monkeypatch.setattr(vr, "MAX_CLOSED", 3)
    a, b, c, n = (_closed(x) for x in ("A-1", "B-1", "C-1", "N-1"))
    head = {"open": [], "closed": [a, b, c]}
    assert vr._append_only_problems("asx", head, {"open": [], "closed": [b, c, n]}) == []
    probs = vr._append_only_problems("asx", head, {"open": [], "closed": [c, b, n]})
    assert any("closed A-1 is GONE" in p for p in probs), probs


def test_a_real_trim_at_the_cap_still_passes(committed, monkeypatch):
    """Two new closes into a full file drop exactly the two oldest."""
    edit, verify = committed
    monkeypatch.setattr(vr, "MAX_CLOSED", 2)
    edit(lambda b: b.update(closed=[_closed("NEW-1"), _closed("NEW-2", r=0.5)]))
    assert verify() == []


# ── --verify --no-head: the restore check ────────────────────────────────────

def test_no_head_skips_only_the_append_only_leg_and_says_so(committed, caplog):
    edit, verify = committed

    def restore_older(b):                     # what restoring an older snapshot looks like
        b["closed"].pop(1)
        b["open"].pop(1)
    edit(restore_older)
    assert any("VANISHED" in p for p in verify())             # vs HEAD: the rows it drops
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        assert verify(head=False) == []
    notes = [r.getMessage() for r in caplog.records if "--no-head" in r.getMessage()]
    assert len(notes) == 1 and "APPEND-ONLY check vs git HEAD is OFF" in notes[0]
    assert not any("append-only check vs HEAD over" in r.getMessage() for r in caplog.records)
    edit(lambda b: b["open"][0].update(stop=90.0))           # every other leg still runs
    assert any("'stop' 90 is BELOW" in p for p in verify(head=False))


def test_the_no_head_cli_says_what_it_did_not_check(committed, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["vivek_run", "--verify", "--no-head"])
    vr.main()
    out = capsys.readouterr().out
    assert "book verify OK" in out and "--no-head: append-only vs HEAD NOT checked" in out
    monkeypatch.setattr(sys, "argv", ["vivek_run", "--no-head"])
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", False)  # a fall-through is a no-op
    with pytest.raises(SystemExit) as e:
        vr.main()
    assert e.value.code == 2                                  # only with --verify


def test_no_workflow_skips_the_append_only_leg():
    """--no-head is for a human checking a restore. A workflow passing it
    would switch the track record's append-only gate off."""
    wf = pathlib.Path(vr.ROOT) / ".github" / "workflows"
    users = [f.name for f in sorted(wf.glob("*.y*ml"))
             if "--no-head" in f.read_text(encoding="utf-8")]
    assert users == []


def test_a_tampered_stop_and_nan_units_fail_the_same_gate(committed):
    edit, verify = committed

    def tamper(b):
        b["open"][0]["stop"] = 90.0
        b["open"][1]["units"] = float("nan")
    edit(tamper)
    probs = verify()
    assert any("open BHP-1 'stop' 90 is BELOW" in p for p in probs), probs
    assert any("open CBA-1 'units'" in p for p in probs), probs


def test_no_git_is_a_notice_not_a_failure(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)                    # tmp_path is no git checkout
    _write_market_book(tmp_path, "asx", open_=[_vpos(id="BHP-1")])
    vr._write_combined()
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        assert vr.verify_books() == []
    notes = [r.getMessage() for r in caplog.records if "NOTICE" in r.getMessage()]
    assert len(notes) == 1 and "append-only check vs git HEAD skipped" in notes[0]


def test_a_git_show_that_hangs_is_a_notice_not_a_crash(committed, monkeypatch, caplog):
    edit, verify = committed
    edit(lambda b: b["closed"].pop(1))        # would fail -- if HEAD could be read
    real = subprocess.run

    def hung(cmd, *a, **k):
        if "show" in cmd:
            raise subprocess.TimeoutExpired(cmd, 60)
        return real(cmd, *a, **k)
    monkeypatch.setattr(vr.subprocess, "run", hung)
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        assert verify() == []
    assert any("git show HEAD:" in r.getMessage() and "append-only check is skipped"
               in r.getMessage() for r in caplog.records)


def test_verify_passes_on_the_committed_book(monkeypatch, caplog):
    """verify_books on the real checkout: green, and the append-only leg
    really ran against HEAD. The public twin is pointed at the journal's
    combined file, so this gate reads journal/ only -- never public/data/
    (outside test.yml's path filter: a delayed fuse on the next code push)."""
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    monkeypatch.setattr(vr, "PUBLIC_FILE", vr.BOOK_FILE)
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        assert vr.verify_books() == []
    said = " ".join(r.getMessage() for r in caplog.records)
    assert "append-only check vs HEAD over" in said or "NOTICE" in said


# ── #8: NaN-proof writes and fills ───────────────────────────────────────────

def test_a_nan_in_a_row_is_written_as_null_and_named_once(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    book = {"open": [_vpos(id="BHP-1", mae_r=float("nan"), unreal_usd=float("inf"))],
            "closed": [_closed("OLD-1")]}
    with caplog.at_level(logging.WARNING, logger="vivek_run"):
        vr._save_market_book("asx", copy.deepcopy(book))
    for path in (_mfile(tmp_path, "asx"), vr.BOOK_FILE, vr.PUBLIC_FILE):
        saved = _strict(path.read_text(encoding="utf-8"))   # parses as JSON.parse would
        (row,) = [r for r in saved["open"] if r.get("id") == "BHP-1"]
        assert row["mae_r"] is None and row["unreal_usd"] is None
    warns = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warns) == 1
    assert "open:BHP-1 mae_r" in warns[0] and "open:BHP-1 unreal_usd" in warns[0]
    assert warns[0].isascii()


def test_the_combined_view_scrubs_what_it_folds_in_too(tmp_path, monkeypatch):
    """The combined view also folds in the preserved unassigned entries, read
    with a NaN-tolerant json.loads: its own writer must scrub as well."""
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_vpos(id="BHP-1")])
    vr.UNASSIGNED_FILE.write_text(json.dumps(
        {"entries": [_vpos("ODD", market="lse", id="ODD-1", mae_r=float("nan"))]}),
        encoding="utf-8")
    vr._write_combined()
    for path in (vr.BOOK_FILE, vr.PUBLIC_FILE):
        saved = _strict(path.read_text(encoding="utf-8"))
        (odd,) = [r for r in saved["open"] if r.get("id") == "ODD-1"]
        assert odd["mae_r"] is None


def test_a_finite_book_writes_byte_for_byte_as_before(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    book = {"open": [_vpos(id="BHP-1")], "closed": [_closed("OLD-1")]}
    vr._save_market_book("asx", book)
    assert _mfile(tmp_path, "asx").read_text(encoding="utf-8") == json.dumps(book, indent=2)


def _ticket(**kw):
    p = {"symbol": "BHP", "name": "BHP", "sector": "", "direction": "long",
         "grade": "A+", "entry_type": "reclaim", "entry_type_label": "Reclaim",
         "timeframe": "1D", "entry": 100.0, "stop": 96.0,
         "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "scale": [0.25, 0.50, 0.15],
         "units": 25.0, "notional": 2500.0, "rr": 3.0, "leverage": 1.0,
         "leverage_target": 5, "risk_pct": 0.25, "risk_usd": 100.0}
    p.update(kw)
    return {"plan": p}


@pytest.mark.parametrize("fill", [float("nan"), float("inf"), 0.0, -101.0, None, "x"])
def test_a_non_finite_or_non_positive_fill_is_refused(fill, caplog):
    with caplog.at_level(logging.INFO, logger="vivek_run"):
        assert vr._ticket_to_position(_ticket(), fill, "asx", "2024-01-02") is None
    assert any("[bad_fill]" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("stop", [float("nan"), 0.0, -5.0])
def test_a_non_finite_or_non_positive_stop_is_refused(stop):
    assert vr._ticket_to_position(_ticket(stop=stop), 101.0, "asx", "2024-01-02") is None


def test_a_sound_fill_still_fills():
    pos = vr._ticket_to_position(_ticket(), 101.0, "asx", "2024-01-02")
    assert pos is not None and pos["entry"] == 101.0 and pos["risk"] == 5.0


def test_a_nan_quote_never_reaches_the_book(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(float("nan"))},
                       [{"symbol": "BHP", "yf": "BHP.AX"}], now=_aest(2024, 1, 2, 11, 0))
    assert bk["open"] == []
    assert vr.LAST_SKIPS["asx"]["reasons"] == {"BHP": "refused_at_fill"}
