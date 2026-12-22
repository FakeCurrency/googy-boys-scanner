"""Daily Evidence Brief (owner-ruled fast-track, 2026-08-01) — the pins.

The brief is a READ-ONLY reporter over committed artifacts. These tests keep
the three properties that make it safe to run anywhere, any time: it writes
nothing, it imports nothing from the scanner or the bot, and it stays inside
its 15-line budget against the real checkout.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "evidence_brief.py").read_text(encoding="utf-8")


def _run():
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "evidence_brief.py")],
                          capture_output=True, text=True, cwd=ROOT, timeout=120)


def test_it_runs_against_the_real_checkout_and_stays_in_budget():
    p = _run()
    out = p.stdout.strip().splitlines()
    assert out and out[0].startswith("# Evidence brief"), p.stderr[:300]
    assert len(out) <= 15, f"brief overflowed: {len(out)} lines"
    # every ruled section is present, every run
    text = p.stdout
    for token in ("funnel asx", "funnel nasdaq", "funnel crypto",
                  "arriving:", "graduation:", "book:", "cycle w3-1:",
                  "human eyes today:"):
        assert token in text, f"brief lost its '{token}' section"


def test_the_exit_code_is_the_issue_flag_not_a_crash_signal():
    # rc 0 = quiet, rc 1 = something named in 'human eyes'. Either is a
    # VALID run; a traceback is neither.
    p = _run()
    assert p.returncode in (0, 1), p.stderr[:400]
    assert "Traceback" not in p.stderr


def test_it_writes_nothing_source_level():
    # No write-mode opens, no json.dump, no Path.write_*, no os.remove/replace.
    assert not re.search(r"open\([^)]*,\s*['\"][wax]", SRC), "write-mode open found"
    for banned in ("json.dump(", ".write_text(", ".write_bytes(",
                   "os.remove", "os.replace", "os.rename", "shutil"):
        assert banned not in SRC, f"{banned} in a read-only reporter"


def test_it_writes_nothing_behaviourally():
    before = subprocess.run(["git", "status", "--porcelain"],
                            capture_output=True, text=True, cwd=ROOT).stdout
    _run()
    after = subprocess.run(["git", "status", "--porcelain"],
                           capture_output=True, text=True, cwd=ROOT).stdout
    assert before == after, "running the brief changed the working tree"


def test_it_never_touches_scanner_or_broker_code():
    # Report-only means no engine imports at all — not even read-only ones.
    # The brief reads ARTIFACTS, so a scanner import here is scope creep.
    assert not re.search(r"^\s*(from|import)\s+scanner", SRC, re.M), \
        "the brief must read artifacts, never engine modules"
    assert not re.search(r"^\s*(from|import)\s+\S*broker", SRC, re.M), \
        "the brief must never import broker code (prose may name it)"


def test_the_line_budget_is_enforced_in_the_script_itself():
    # The budget is a contract, not a habit — the script must hard-fail on
    # overflow rather than quietly growing past the owner's 15 lines.
    assert re.search(r"assert len\(lines\) <= 15", SRC)


def test_the_cycle_clock_carries_the_frozen_protocol_numbers():
    # The w3-1 read is pre-registered (owner-signed 2026-08-02): 30 closes,
    # judged against the w3 cohort's own sim band. The reporter carries those
    # numbers as FROZEN constants — it may not import scanner.config, and
    # changing any of them mid-cycle is the retuning the protocol forbids,
    # so this pin makes a quiet edit fail a push instead.
    assert 'CYCLE = "w3-1"' in SRC
    assert "CYCLE_TARGET = 30" in SRC
    assert "+0.056" in SRC and "+0.10" in SRC, "the sim band is part of the protocol"
    # ... and so are the n=30 verdict lines (pass >= 0, kill <= -0.05).
    assert "CYCLE_PASS_RT = 0.0" in SRC and "CYCLE_KILL_RT = -0.05" in SRC
    # Counted on the entry-time stamp, never inferred from dates — the one
    # rule that keeps pre-gate history out of the cycle read.
    assert 't.get("cycle") == CYCLE' in SRC


def test_the_book_line_reads_the_published_cap_not_a_literal():
    # The book line said "/30 open" as a typed literal and would have kept
    # saying it after the owner's 2026-09-27 resize to 60 slots. The brief may
    # not import scanner.config, so it reads the cap the scan PUBLISHES from
    # config (public/data/bot_rules.json max_open_total).
    import json
    assert not re.search(r"\}/\d+ open", SRC), "a hard-coded book cap is back"
    assert '"bot_rules.json"' in SRC and '"max_open_total"' in SRC
    cap = json.loads((ROOT / "public" / "data" / "bot_rules.json")
                     .read_text(encoding="utf-8"))["max_open_total"]
    book = next(ln for ln in _run().stdout.splitlines() if ln.startswith("book:"))
    assert f"/{cap} open" in book, book


# ── REFINE200 (2026-10-14): the verdict, the live cycle, the engine's stalls ──

def _mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location("evidence_brief", ROOT / "scripts" / "evidence_brief.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _closes(rs, day="2026-09-0{}", hold=10):
    return [{"cycle": "w3-1", "realized_r": r, "hold_days": hold,
             "exit_date": day.format(i % 9 + 1)} for i, r in enumerate(rs)]


def test_the_verdict_waits_for_n_30_and_reads_only_the_first_30():
    eb = _mod()
    assert eb.cycle_verdict(_closes([1.0] * 29)) is None, "no verdict before n=30"
    # 30 losers first, then 30 big winners: the verdict is frozen at the 30th.
    rows = _closes([-0.2] * 30, day="2026-09-0{}") + _closes([5.0] * 30, day="2026-09-2{}")
    verdict, rt, rsm, nth = eb.cycle_verdict(rows)
    assert verdict == "KILL" and abs(rt + 0.2) < 1e-9 and nth.startswith("2026-09-0")


@pytest.mark.parametrize("rs,expect", [
    ([-0.05] * 30, "KILL"),                       # the kill line is inclusive
    ([-0.049] * 30, "INCONCLUSIVE"),
    ([0.0] * 30, "PASS"),                         # >= 0 R/t and >= 0 R/sm
    ([0.3] * 30, "PASS"),
])
def test_the_verdict_uses_the_frozen_protocol_lines(rs, expect):
    assert _mod().cycle_verdict(_closes(rs))[0] == expect


def test_a_pass_needs_the_slot_month_leg_too():
    eb = _mod()
    rows = [dict(r, hold_days=0) for r in _closes([0.1] * 30)]
    assert eb.cycle_verdict(rows)[0] == "INCONCLUSIVE", "no hold_days -> no R/sm -> not a PASS"


def test_new_stalls_are_the_engines_stamps_not_a_private_rule():
    """The brief recomputed 'age >= 14 and no TP1' (45 names) while the engine
    stamps stale_pinged (35, incl. TP1-takers like EVT/INTR/ZS)."""
    eb = _mod()
    assert "_stall_syms" not in SRC and "tp1_hit" not in SRC, "the private stall rule is back"
    book = {"open": [{"symbol": "EVT", "tp1_hit": True, "stale_pinged": "2026-10-10"},
                     {"symbol": "NIC", "tp1_hit": False},
                     {"symbol": "ZS", "stale_pinged": "2026-10-01"}]}
    prev = {"open": [{"symbol": "ZS", "stale_pinged": "2026-10-01"}]}
    assert eb._stalled(book) - eb._stalled(prev) == {"EVT"}


def test_the_live_cycle_gets_its_own_line_and_the_ended_kill_is_not_an_issue():
    p = _run()
    import json
    tag = json.loads((ROOT / "public" / "data" / "bot_rules.json").read_text(encoding="utf-8")).get("cycle_tag")
    if tag and tag != "w3-1":
        assert f"cycle {tag} (live):" in p.stdout, p.stdout
        eyes = next(l for l in p.stdout.splitlines() if l.startswith("human eyes today:"))
        assert "w3-1" not in eyes, "an ENDED cycle's verdict is history, not a daily alarm"


# ── 2026-12-08: the book delta's baseline is the snapshot BEFORE the slot ────

def _bk(stamp):
    return str(ROOT / "backups" / stamp / "journal" / "vivek_bot_book.json")


def test_the_book_delta_reads_the_snapshot_before_the_briefs_own_slot():
    """The nightly snapshot now lands within about an hour of 21:35Z (the
    backup's wake-ups) while this 21:00Z cron fires 2 to 24h late. "The newest
    backup" was then usually a few hours old, and the 8 Dec 06:55Z brief would
    have printed "closes since: none | new stalls: none" over REYN's close and
    HON's stall. The baseline is the snapshot an ON-TIME brief reads."""
    import datetime as dt
    eb = _mod()
    U = dt.timezone.utc
    paths = [_bk("2026-12-05T22-25-10"), _bk("2026-12-06T22-25-05"),
             _bk("2026-12-07T22-26-15"), _bk("README"), _bk("2026-12-07T23-00-00-hand")]
    for now in (dt.datetime(2026, 12, 7, 21, 0, tzinfo=U),      # on time
                dt.datetime(2026, 12, 7, 23, 40, tzinfo=U),     # late, after tonight's snapshot
                dt.datetime(2026, 12, 8, 6, 55, tzinfo=U),      # the real 8 Dec brief
                dt.datetime(2026, 12, 8, 20, 59, 59, tzinfo=U)):
        assert eb._baseline(paths, now) == _bk("2026-12-06T22-25-05"), now
    assert eb._baseline(paths, dt.datetime(2026, 12, 8, 21, 0, tzinfo=U)) == \
        _bk("2026-12-07T22-26-15"), "the next slot reads the next snapshot"
    assert eb._baseline(paths, dt.datetime(2026, 12, 5, 21, 30, tzinfo=U)) is None
    assert eb._baseline([], dt.datetime(2026, 12, 8, 6, 55, tzinfo=U)) is None
    assert "backups[-1]" not in SRC, "the newest-snapshot baseline is back"


def test_an_extra_daytime_snapshot_does_not_hide_the_closes_before_it():
    """A manual dispatch or a re-run (both always snapshot) at 09:00Z on 7 Dec,
    after the 6 Dec-slot brief went out: "the newest before the slot" would
    be that one, and a close between the last brief and 09:00Z (an ASX time
    stop at ~00:16Z) would reach no brief. The baseline is the FIRST snapshot
    in the day before the slot - the night's own; with none in that day, the
    newest before it."""
    import datetime as dt
    eb = _mod()
    U = dt.timezone.utc
    late = dt.datetime(2026, 12, 8, 6, 55, tzinfo=U)           # the 7 Dec slot's brief
    nightly = [_bk("2026-12-05T22-25-10"), _bk("2026-12-06T22-25-05")]
    for extra in ("2026-12-07T09-00-00", "2026-12-07T20-59-59", "2026-12-06T21-10-00"):
        got = eb._baseline(nightly + [_bk(extra)], late)
        want = _bk(min("2026-12-06T22-25-05", extra))
        assert got == want, (extra, got)
    # no snapshot in the day before the slot (the night was missed): the newest before it
    assert eb._baseline(nightly[:1], late) == _bk("2026-12-05T22-25-10")
    assert eb._baseline(nightly[:1] + [_bk("2026-12-06T20-59-59")], late) == \
        _bk("2026-12-06T20-59-59")


def test_the_briefs_slot_hour_is_its_crons():
    import yaml
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "evidence_brief.yml")
                         .read_text(encoding="utf-8"))
    crons = [c["cron"] for c in (doc.get("on") or doc[True])["schedule"]]
    assert crons == ["0 21 * * *"], "the brief moved: re-check BRIEF_SLOT_H"
    assert _mod().BRIEF_SLOT_H == int(crons[0].split()[1])


def test_a_late_brief_still_reports_the_days_closes_and_stalls(tmp_path, capsys):
    """End to end through main(): the 8 Dec 06:55Z brief, with the snapshot
    the wake-ups would have taken at 7 Dec 22:26Z (after REYN's close and
    HON's stall) in the tree. Against that snapshot the line reads "none";
    against the one before the 7 Dec 21:00Z slot it names both."""
    import datetime as dt
    import json
    eb = _mod()

    def book(closed, opn):
        return {"open": opn, "closed": closed}

    old = [{"symbol": "OLD", "exit_date": "2026-12-05", "realized_r": -1.0}]
    reyn = [{"symbol": "REYN", "exit_date": "2026-12-07", "realized_r": 0.41}]
    hon = [{"symbol": "HON", "stale_pinged": "2026-12-07", "unreal_r": 0.1}]
    (tmp_path / "journal").mkdir()
    (tmp_path / "public" / "data").mkdir(parents=True)
    (tmp_path / "journal" / "vivek_bot_book.json").write_text(json.dumps(book(old + reyn, hon)))
    for stamp, b in (("2026-12-06T22-25-05", book(old, [{"symbol": "HON", "unreal_r": 0.2}])),
                     ("2026-12-07T22-26-15", book(old + reyn, hon))):
        d = tmp_path / "backups" / stamp / "journal"
        d.mkdir(parents=True)
        (d / "vivek_bot_book.json").write_text(json.dumps(b))
    eb.ROOT, eb.DATA = str(tmp_path), str(tmp_path / "public" / "data")
    eb.NOW = dt.datetime(2026, 12, 8, 6, 55, tzinfo=dt.timezone.utc)
    eb.main()
    line = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("book:"))
    assert "vs 2026-12-06 backup" in line, line
    assert "closes since: REYN +0.41R" in line and "new stalls: HON" in line, line


# ── 2026-12-21: the book in full, the newest graduate, a scan that is not there ──

def _brief(tmp_path, capsys, book, backup, **published):
    """main()'s lines on a scratch root: the book, one backup of it from the
    night before the slot, and any public/data files given by name."""
    import datetime as dt
    import json
    eb = _mod()
    files = {"journal/vivek_bot_book.json": book,
             "backups/2026-12-06T22-25-05/journal/vivek_bot_book.json": backup,
             **{f"public/data/{k}.json": v for k, v in published.items()}}
    for name, doc in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc), encoding="utf-8")
    eb.ROOT, eb.DATA = str(tmp_path), str(tmp_path / "public" / "data")
    eb.NOW = dt.datetime(2026, 12, 8, 6, 55, tzinfo=dt.timezone.utc)
    eb.main()
    return capsys.readouterr().out.splitlines()


def test_a_closed_loser_makes_the_books_change_worse_not_better(tmp_path, capsys):
    """The change was the open rows' unrealised R alone: a loser that closed
    dropped out of the sum and read as a gain (23 Nov: +0.85 printed while the
    book lost 1.06R), and a runner's booked legs were never counted."""
    runner = {"symbol": "RUN", "realized_r": 0.4, "unreal_r": 0.5}
    before = {"closed": [], "open": [runner, {"symbol": "BAD", "realized_r": -0.02, "unreal_r": -0.6}]}
    after = {"closed": [{"symbol": "BAD", "exit_date": "2026-12-07", "realized_r": -1.1}], "open": [runner]}
    line = next(ln for ln in _brief(tmp_path, capsys, after, before) if ln.startswith("book:"))
    assert "book: 1 open, +0.90R (booked +0.40, open +0.50)" in line, line
    assert "whole book -0.48R vs 2026-12-06 backup" in line and "closes since: BAD -1.10R" in line, line


def test_the_graduation_line_names_the_newest_graduates(tmp_path, capsys):
    """It said "zero new is the default read" every day, EL8's day included."""
    def g(sym, day):
        return {"symbol": sym, "graduated": day}
    book = {"open": [], "closed": []}
    spec = {"markets": {"asx": {"seen": {"AAA": {}}, "graduated_total": 9,
                                "graduates": [g("OLD", "2026-11-30"), g("EL8", "2026-12-07")]},
                        "nasdaq": {"seen": {}, "graduated_total": 1, "graduates": [g("ZZZ", "2026-12-07")]}}}
    lines = _brief(tmp_path / "some", capsys, book, book, spec_graduation=spec)
    assert "graduation: 10 lifetime, newest 2026-12-07: EL8, ZZZ | watching asx 1, nasdaq 0" in lines
    none = {"markets": {"asx": {"seen": {}, "graduated_total": 0, "graduates": []}}}
    lines = _brief(tmp_path / "none", capsys, book, book, spec_graduation=none)
    assert "graduation: 0 lifetime | watching asx 0" in lines


def test_a_missing_scan_is_named_not_aged(tmp_path, capsys):
    """It read "crypto scan stale (Noneh)"."""
    book = {"open": [], "closed": []}
    lines = _brief(tmp_path, capsys, book, book,
                   asx_vivek={"generated_at": "2026-12-08T05:50:00+00:00"},
                   nasdaq_vivek={"generated_at": "2026-12-04T21:40:00+00:00"})
    assert "crypto scan missing or unreadable; nasdaq scan stale (81.2h)" in lines[0], lines[0]
    assert "asx scan" not in lines[0] and "None" not in lines[0]


# ── 2026-12-22: closes plus open rows on the live cycle's line ───────────────

def _live_book():
    """hc4-3: one rules close (-1.00R), one hand close, two open rows at
    booked + open +0.90R and +0.40R; hc4-2 rows that must stay out."""
    return {"closed": [{"symbol": "A", "cycle": "hc4-3", "exit_date": "2026-12-07", "exit_reason": "stop",
                        "realized_r": -1.0, "hold_days": 5},
                       {"symbol": "H", "cycle": "hc4-3", "exit_date": "2026-12-07", "exit_reason": "manual",
                        "realized_r": 3.0, "hold_days": 5},
                       {"symbol": "OLD", "cycle": "hc4-2", "exit_date": "2026-12-01", "exit_reason": "stop",
                        "realized_r": -9.0, "hold_days": 5}],
            "open": [{"symbol": "RUN", "cycle": "hc4-3", "realized_r": 0.4, "unreal_r": 0.5},
                     {"symbol": "NEW", "cycle": "hc4-3", "realized_r": -0.01, "unreal_r": 0.41},
                     {"symbol": "ELSE", "cycle": "hc4-2", "realized_r": 0.0, "unreal_r": 5.0}]}


RULES = {"cycle_tag": "hc4-3", "max_open_total": 60, "rules_exits": ["stop", "time", "trail", "target"]}


def test_the_live_cycle_line_ends_with_closes_plus_open(tmp_path, capsys):
    """Closes alone leave the runners out (22 Dec: hc4-2's 29 rules closes
    read -0.418R a trade, its 79 rows with the open ones -0.119R). The figure
    is the decision pack's: rules closes + open rows at booked + open R."""
    book = _live_book()
    line = next(ln for ln in _brief(tmp_path, capsys, book, book, bot_rules=RULES)
                if ln.startswith("cycle hc4-3 (live):"))
    # -1.00, +0.90, +0.40: mean +0.100; sample sd sqrt(1.94 / 2) = 0.985; se 0.985 / sqrt 3 = 0.569
    assert line.endswith("| 2 open | closes + open: n=3 avg +0.100R (se 0.569R)"), line
    assert line.startswith("cycle hc4-3 (live): 2 closed (exp +1.000R/t"), "the closes figure is unchanged"


def test_closes_plus_open_counts_rules_closes_and_open_rows_only():
    eb = _mod()
    book = _live_book()
    live = lambda rows: [r for r in rows if r["cycle"] == "hc4-3"]   # noqa: E731
    n, mean, se = eb.closes_plus_open(live(book["closed"]), live(book["open"]), RULES["rules_exits"])
    assert n == 3 and mean == pytest.approx(0.1) and se == pytest.approx((1.94 / 2 / 3) ** 0.5)
    # one row has no standard error; no rows is no figure
    assert eb.closes_plus_open(live(book["closed"]), [], ["stop"]) == (1, -1.0, None)
    assert eb.closes_plus_open([], [], ["stop"]) is None
    # a missing, null or NaN R counts 0, never poisons the mean
    odd = [{"realized_r": None, "unreal_r": float("nan")}, {"unreal_r": 0.5}]
    assert eb.closes_plus_open([], odd, ["stop"])[:2] == (2, 0.25)


def test_the_live_cycle_line_says_none_yet_and_stays_quiet_without_the_exit_list(tmp_path, capsys):
    empty = {"closed": [], "open": []}
    line = next(ln for ln in _brief(tmp_path / "a", capsys, empty, empty, bot_rules=RULES)
                if ln.startswith("cycle hc4-3 (live):"))
    assert line == "cycle hc4-3 (live): 0 closed (no closes yet) | 0 open | closes + open: none yet"
    # the rules-exit list is the published one: without it the brief does not guess what a rules close is
    book = _live_book()
    for rules in ({"cycle_tag": "hc4-3"}, {"cycle_tag": "hc4-3", "rules_exits": []},
                  {"cycle_tag": "hc4-3", "rules_exits": "stop"}):
        line = next(ln for ln in _brief(tmp_path / "b", capsys, book, book, bot_rules=rules)
                    if ln.startswith("cycle hc4-3 (live):"))
        assert line.endswith("| 2 open") and "closes + open" not in line, line
    assert 'rules.get("rules_exits")' in SRC, "read from bot_rules.json, never typed (no scanner import)"
