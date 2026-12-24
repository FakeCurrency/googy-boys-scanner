"""scripts/decision_pack.py -- the numbers behind docs/DECISIONS_2026-10-14.md.

Three properties make the pack worth trusting later: it is READ-ONLY (it can
be run on any checkout, any day, and change nothing), it counts the same way
the journal does (a rules exit is a MECHANICAL_EXITS reason, everything else
is a hand close), and its pre-registered thresholds cannot drift from the
ones written in the doc. Each has a pin here; the arithmetic is checked on a
small fixture book so a wrong verdict fails here, not in front of the owner.
"""
from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import io
import json
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "decision_pack.py"
DOC = ROOT / "docs" / "DECISIONS_2026-10-14.md"

_spec = importlib.util.spec_from_file_location("decision_pack", SCRIPT)
dp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dp)


# -- fixtures ----------------------------------------------------------------

def _row(sym, r, reason, *, market="asx", tf="3D", et="reclaim", grade="A+",
         cycle="hc4-1", entry_date="2026-09-28", exit_date="2026-10-20", **kw):
    row = {"symbol": sym, "market": market, "timeframe": tf, "entry_type": et,
           "grade": grade, "cycle": cycle, "entry_date": entry_date,
           "exit_date": exit_date,
           "status": "closed", "realized_r": r, "exit_reason": reason,
           "level_tf": "3d", "mae_r": kw.pop("mae_r", min(r, 0.0)),
           "mfe_r": kw.pop("mfe_r", max(r, 0.0)), "risk_usd": 300.0}
    row.update(kw)
    return row


def _book(tmp_path, closed, opn=()):
    j = tmp_path / "journal"
    j.mkdir(exist_ok=True)
    for m in dp.MARKETS:
        (j / f"vivek_bot_book.{m}.json").write_text(json.dumps({
            "market": m,
            "closed": [r for r in closed if r["market"] == m],
            "open": [r for r in opn if r["market"] == m]}), encoding="utf-8")
    return tmp_path


# -- counting the way the journal counts -------------------------------------

def test_mechanical_exits_are_the_sites_own_list():
    # wherever the site declares it (journal/app/status today, maybe one
    # shared util later), every declaration must be this list
    found = []
    for f in sorted((ROOT / "public" / "js").rglob("*.js")):
        for m in re.finditer(r"MECHANICAL_EXITS\s*[=:]\s*(?:Object\.freeze\()?\[([^\]]*)\]",
                             f.read_text(encoding="utf-8")):
            found.append((f.name, tuple(re.findall(r'["\']([a-z]+)["\']', m.group(1)))))
    assert found, "no MECHANICAL_EXITS declaration left in public/js"
    for name, shipped in found:
        assert shipped == dp.MECHANICAL_EXITS, name


def test_the_frozen_hc41_definition_matches_config_while_the_cycle_runs():
    sys.path.insert(0, str(ROOT))
    from scanner import config
    if config.VIVEK_BOT_CYCLE_TAG != dp.HC41["tag"]:
        return  # hc4-1 has ended: the frozen definition is history now
    assert dict(config.VIVEK_BOT_ENTRY_CELLS) == dp.HC41["cells"]
    assert tuple(config.VIVEK_BOT_GRADES) == dp.HC41["grades"]
    assert tuple(config.VIVEK_BOT_LEVEL_TF_ALLOW) == dp.HC41["levels"]
    assert config.VIVEK_BOT_MAX_HOLD_DAYS == dp.HC41["max_hold_days"]


def test_the_frozen_hc42_definition_matches_config_while_the_cycle_runs():
    """hc4-2 (2026-11-02) is frozen in the pack beside its register (PR-9 ..
    PR-16) for the reason HC41 is: a later rule change must not silently
    redefine the cohort its checkpoints judge."""
    sys.path.insert(0, str(ROOT))
    from scanner import config
    if config.VIVEK_BOT_CYCLE_TAG != dp.HC42["tag"]:
        return  # hc4-2 has ended: the frozen definition is history now
    assert dict(config.VIVEK_BOT_ENTRY_CELLS) == dp.HC42["cells"]
    assert tuple(config.VIVEK_BOT_GRADES) == dp.HC42["grades"]
    assert tuple(config.VIVEK_BOT_LEVEL_TF_ALLOW) == dp.HC42["levels"]
    assert config.VIVEK_BOT_MAX_HOLD_DAYS == dp.HC42["max_hold_days"]
    assert config.VIVEK_BOT_D14_STAMP_DAYS == dp.HC42["d14_days"]
    shadow = next(p for p in dp.PREREG if p["kind"] == "shadow")
    assert (shadow["day"], shadow["floor"]) == (dp.HC42["d14_days"], dp.HC42["d14_mfe_floor"])


def test_every_hc42_checkpoint_judges_hc42_and_the_old_ones_stay_hc41():
    ids = {p["id"]: dp.cycle_of(p) for p in dp.PREREG}
    assert all(ids[f"PR-{i}"] == "hc4-1" for i in range(9))
    assert all(ids[f"PR-{i}"] == "hc4-2" for i in range(9, 17))
    # an hc4-1 close never reaches an hc4-2 checkpoint, and the reverse
    pr10 = next(p for p in dp.PREREG if p["id"] == "PR-10")
    old = [_row(f"S{i}", -1.0, "stop", tf="1W") for i in range(25)]
    assert dp.evaluate(pr10, old)["n"] == 0
    new = [_row(f"S{i}", -1.0, "stop", tf="3D", cycle="hc4-2") for i in range(25)]
    assert dp.evaluate(_pr("PR-1"), new)["n"] == 0


def test_the_day14_whatif_cuts_only_a_pre_tp1_row_still_under_the_floor():
    base = _row("A", -0.9, "time", cycle="hc4-2", cost_r=0.02,
                d14={"day": "2026-11-17", "held": 14, "mfe_r": 0.3, "r": 0.1, "tp1_hit": False})
    assert dp.whatif_d14(base, 0.5) == 0.08                      # the stamp's R less costs
    assert dp.whatif_d14(dict(base, d14=dict(base["d14"], tp1_hit=True)), 0.5) == -0.9
    assert dp.whatif_d14(dict(base, d14=dict(base["d14"], mfe_r=0.5)), 0.5) == -0.9
    assert dp.whatif_d14({k: v for k, v in base.items() if k != "d14"}, 0.5) == -0.9


def test_rules_vs_hand_split_and_a_missing_reason_is_a_hand_close(tmp_path):
    closed = [_row("A", -1.0, "stop"), _row("B", 0.5, "time"),
              _row("C", 0.3, "manual"), _row("D", 0.2, None),
              _row("E", 0.1, "TRAIL ")]
    root = _book(tmp_path, closed)
    h = dp.headline(dp.load_book(str(root))[0])
    assert (h["rules"]["n"], h["rules"]["total"]) == (3, -0.4)
    assert (h["hand"]["n"], h["hand"]["total"]) == (2, 0.5)


# -- the pre-registered checkpoints ------------------------------------------

def _pr(pid):
    return next(p for p in dp.PREREG if p["id"] == pid)


def _bare(pid):
    """A register entry without its 3 Nov veto read: the line logic itself."""
    return {k: v for k, v in _pr(pid).items() if k != "veto"}


def test_a_checkpoint_is_not_due_below_its_n_however_bad_the_average():
    closed = [_row(f"S{i}", -1.0, "stop") for i in range(19)]
    v = dp.evaluate(_pr("PR-1"), closed)
    assert (v["n"], v["verdict"]) == (19, "NOT DUE")


def test_the_3d_reclaim_line_trips_at_n20_and_holds_or_clears_otherwise():
    bad = [_row(f"S{i}", -1.0, "stop") for i in range(7)] + \
          [_row(f"T{i}", 0.0, "time") for i in range(13)]          # avg -0.35
    assert dp.evaluate(_bare("PR-1"), bad)["verdict"] == "TRIPPED"
    mid = [_row(f"S{i}", -1.0, "stop") for i in range(4)] + \
          [_row(f"T{i}", 0.0, "time") for i in range(16)]          # avg -0.20
    assert dp.evaluate(_bare("PR-1"), mid)["verdict"] == "HOLD"
    ok = [_row(f"T{i}", 0.05, "time") for i in range(20)]
    assert dp.evaluate(_bare("PR-1"), ok)["verdict"] == "CLEAR"
    # the second read: -0.20 at n=40 is past the -0.15 line
    later = dict(exit_date="2026-10-27")
    mid40 = mid + [_row(f"U{i}", -1.0, "stop", **later) for i in range(4)] + \
        [_row(f"V{i}", 0.0, "time", **later) for i in range(16)]
    v = dp.evaluate(_bare("PR-1"), mid40)
    assert (v["verdict"], v["read_on"], v["read_n"]) == ("TRIPPED", "2026-10-27", 40)


def test_a_read_is_pinned_to_the_day_its_n_arrived_not_rolled_forward():
    first = [_row(f"S{i}", -1.0, "stop") for i in range(7)] + \
            [_row(f"T{i}", 0.0, "time") for i in range(13)]        # -0.35 on 20 Oct
    later = [_row(f"W{i}", 1.0, "trail", exit_date="2026-10-27") for i in range(30)]
    v = dp.evaluate(_bare("PR-1"), first + later)
    # 50 closes now average +0.46R, but the read happened on 20 Oct at -0.35R
    assert v["avg"] > 0 and (v["verdict"], v["read_on"]) == ("TRIPPED", "2026-10-20")
    # and closes landing the same day as the 20th all belong to that read
    v = dp.evaluate(_bare("PR-1"), first + [_row("Z", 8.0, "trail")])
    assert v["read_n"] == 21 and v["verdict"] == "CLEAR"


def test_hand_closes_and_other_cells_and_cycles_never_enter_a_cohort():
    rows = [_row(f"S{i}", -1.0, "stop") for i in range(20)]
    noise = ([_row(f"M{i}", -1.0, "manual") for i in range(30)] +
             [_row(f"W{i}", -1.0, "stop", tf="1W") for i in range(30)] +
             [_row(f"X{i}", -1.0, "stop", cycle="w3-1") for i in range(30)])
    v = dp.evaluate(_pr("PR-1"), noise + [_row(f"T{i}", 0.1, "time") for i in range(20)])
    assert (v["n"], v["verdict"]) == (20, "CLEAR")
    assert dp.evaluate(_pr("PR-1"), rows)["n"] == 20


def test_the_asx_line_needs_the_gap_to_nasdaq_not_just_a_bad_asx():
    asx = [_row(f"A{i}", -0.5, "stop") for i in range(15)]
    nas_bad = [_row(f"N{i}", -0.4, "stop", market="nasdaq") for i in range(15)]
    nas_ok = [_row(f"N{i}", 0.1, "time", market="nasdaq") for i in range(15)]
    assert dp.evaluate(_pr("PR-2"), asx + nas_bad)["verdict"] != "TRIPPED"
    assert dp.evaluate(_pr("PR-2"), asx + nas_ok)["verdict"] == "TRIPPED"


def test_grade_cohorts_skip_rows_opened_before_the_grade_label_fix():
    early = [_row(f"E{i}", -1.0, "stop", grade="A", entry_date="2026-09-22") for i in range(20)]
    v = dp.evaluate(_pr("PR-3"), early)
    assert v["n"] == 0


def test_the_doc_register_carries_exactly_the_frozen_numbers():
    doc = DOC.read_text(encoding="utf-8")
    for pr in dp.PREREG:
        lines = [ln for ln in doc.splitlines() if ln.startswith(f"| {pr['id']} ")]
        assert len(lines) == 1, f"{pr['id']} must have exactly one register row"
        row = lines[0]
        if "min_n" in pr:
            assert f"n >= {pr['min_n']}" in row, (pr["id"], row)
        if "line" in pr:
            assert f"{pr['line']:+.2f}R" in row, (pr["id"], row)
        if "then" in pr:
            assert f"n >= {pr['then']['min_n']}" in row and f"{pr['then']['line']:+.2f}R" in row
        if "gap" in pr:
            assert f"{pr['gap']:.2f}R" in row, (pr["id"], row)
        if "min_gain" in pr:
            assert f"+{pr['min_gain']:.2f}R" in row, (pr["id"], row)
        if "gap_pp" in pr:
            assert f"{pr['gap_pp']:.1f}pp" in row, (pr["id"], row)
        if "veto" in pr:   # NEXT100 #5: the veto read is in the row, numbers and all
            v = pr["veto"]
            assert (f"{v['replay_avg']:+.3f}R" in row and f"over {v['replay_n']}" in row
                    and "final re-read" in row), (pr["id"], row)
        if pr["kind"] in ("live", "go"):
            assert ("entry cohort" in row) == (dp.read_mode(pr) == "entry"), (pr["id"], row)
        if "deadline" in pr:       # PR-19: the date and the floor under it
            day = dt.date.fromisoformat(pr["deadline"])
            assert f"{day.day} {day:%b %Y}" in row, (pr["id"], row)
            assert f"under {pr['deadline_min_n']} entries" in row and dp.NO_READ_REASON in row, (pr["id"], row)
        if pr.get("pair") == "week":
            assert "paired by entry week" in row and "same entry weeks" in row, (pr["id"], row)
        if pr["kind"] == "go":     # PR-21: every number of the GO line
            assert f"less {pr['se_mult']:g} standard errors" in row, (pr["id"], row)
            assert f"over {pr['min_weeks']} or more entry weeks" in row, (pr["id"], row)
            assert f"no market with {pr['market_min_n']} or more entries is under {pr['market_floor']:+.2f}R" in row
            assert f"n >= {pr['max_n']}" in row and pr["action"] in row, (pr["id"], row)
        if pr.get("se") == "week":
            assert pr["cycle"] == "hc4-4"


# -- the evidence helpers ----------------------------------------------------

def test_archive_after_rescales_the_adjusted_bars_and_finds_the_first_touch(tmp_path):
    hist = tmp_path / "data" / "history" / "asx"
    hist.mkdir(parents=True)
    # adjusted archive sits at half the traded price
    bars = [["2026-08-01", 5, 5, 5, 5, 0], ["2026-08-04", 5, 5.1, 4.9, 5, 0],
            ["2026-08-05", 5, 5.0, 4.4, 4.5, 0], ["2026-08-06", 4.5, 6.0, 4.5, 6, 0]]
    (hist / "XYZ.json").write_text(json.dumps({"bars": bars}), encoding="utf-8")
    row = {"market": "asx", "symbol": "XYZ", "exit_date": "2026-08-01",
           "exit_price": 10.0, "entry": 10.0, "risk": 1.0, "tp1": 11.5,
           "tp2": 13.0, "tp1_hit": False}
    a = dp.archive_after(str(tmp_path), row)
    assert a["first"] == ("orig_stop", "2026-08-05")      # 4.4 x 2 = 8.8 <= 9.0
    assert a["last_r"] == 2.0                              # 6 x 2 = 12 -> +2R


def test_the_backtest_replica_applies_cells_grades_and_the_level_gate(tmp_path):
    d = tmp_path / "public" / "data"
    d.mkdir(parents=True)
    base = {"direction": "long", "grade": "A+", "timeframe": "3D",
            "entry_type": "reclaim", "level_tf": "3d", "market": "asx",
            "realized_r": 1.0, "mae_r": -0.1,
            "entry_date": "2020-01-01", "exit_date": "2020-01-10"}
    trades = [base,
              dict(base, level_tf="h4"),            # level gate
              dict(base, grade="B+"),               # grade
              dict(base, entry_type="retest"),      # not a cell
              dict(base, direction="short"),
              dict(base, timeframe="1D", entry_type="break", realized_r=-1.0)]
    (d / "vivek_backtest_longonly.json").write_text(json.dumps({"trades": trades}),
                                                     encoding="utf-8")
    b = dp.backtest_replica(str(tmp_path))
    assert b["n"] == 2 and b["all"]["total"] == 0.0


# -- read-only by construction -----------------------------------------------

# The only scanner modules the pack may import: both standard library only
# (the time stop's one definition, and config's MARKET_HOLIDAYS).
STDLIB_SCANNER = {"scanner.time_stop", "scanner.config"}


def test_it_stays_stdlib_only_at_every_depth():
    """NEXT100 #4: the pack reads scanner.time_stop and scanner.config, so
    their whole import tree must stay standard library (the bare-runner walk
    of tests/test_bare_python_jobs.py)."""
    from tests.test_bare_python_jobs import third_party_imports
    assert third_party_imports(SCRIPT) == []

def test_it_is_read_only_and_imports_nothing_from_the_trade_path():
    # The scanner modules allowed are STDLIB_SCANNER: scanner.config (NEXT100
    # #9, the rules-exit list; #4, the holiday table) and scanner.time_stop
    # (#4, the one time-stop day). Both are stdlib-only (the walk above).
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif node.module == "scanner":
                mods = [f"scanner.{a.name}" for a in node.names]
            else:
                mods = [node.module or ""]
            for m in mods:
                if m in STDLIB_SCANNER:
                    continue
                assert not m.startswith(("scanner", "phasemap", "subprocess", "shutil")), m
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            assert name not in {"replace", "remove", "unlink", "rename", "makedirs",
                                "mkdir", "write_text", "write_bytes", "dump", "rmtree",
                                "urlopen", "system"}, name
            if name == "open":
                modes = [a.value for a in node.args[1:] if isinstance(a, ast.Constant)]
                modes += [k.value.value for k in node.keywords
                          if k.arg == "mode" and isinstance(k.value, ast.Constant)]
                assert all(set(m) <= {"r", "b", "t"} for m in modes), modes


def test_it_runs_against_the_real_checkout():
    p = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True,
                       text=True, cwd=ROOT, timeout=120)
    assert p.returncode == 0, p.stderr[-500:]
    out = p.stdout
    assert out.startswith("# Decision pack numbers")
    for token in ("rules closes", "hand closes", "Pre-registered checkpoints",
                  "PR-1", "#34 MAE", "#35 review flags", "#32 time-stop exits",
                  "#33 P12 readout"):
        assert token in out, token
    assert out.isascii(), "prints must stay ASCII (cp1252 consoles)"


def test_main_writes_only_to_the_stream_it_is_given(tmp_path):
    root = _book(tmp_path, [_row("A", -1.0, "stop")])
    before = sorted(p.name for p in tmp_path.rglob("*"))
    buf = io.StringIO()
    assert dp.main([], root=str(root), out=buf) == 0
    assert "rules closes" in buf.getvalue()
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def test_the_what_if_closes_only_pre_tp1_hc41_rows_on_their_time_stop_day():
    opn = [dict(_row("A", 0.0, None, entry_date="2026-09-22"), status="open", unreal_r=-0.4),
           dict(_row("B", 0.0, None, entry_date="2026-09-22"), status="open", unreal_r=0.9,
                tp1_hit=True),
           dict(_row("C", 0.0, None, cycle="w3-1"), status="open", unreal_r=0.1)]
    proj = dp.projected_closes(opn)
    # day 29 (scanner.time_stop.time_stop_due), not day 28: entered Tue 22 Sep
    assert [(r["symbol"], r["exit_date"], r["realized_r"], r["exit_reason"]) for r in proj] == \
        [("A", "2026-10-21", -0.4, "time")]


def test_the_roster_ledger_reads_the_same_single_file_or_sharded(tmp_path):
    rows = [{"key": "a", "market": "asx", "ticker": "A", "side": "long",
             "base_day": "2026-09-22", "hiconv": True, "fwd": {"20": 0.05}},
            {"key": "b", "market": "asx", "ticker": "B", "side": "long",
             "base_day": "2026-10-01", "hiconv": False, "fwd": {"20": -0.05}}]
    single = tmp_path / "single"
    (single / "data").mkdir(parents=True)
    (single / "data" / "edge_rosters.json").write_text(json.dumps({"entries": rows}), encoding="utf-8")
    sharded = tmp_path / "sharded"
    sd = sharded / "data" / "edge_rosters"
    sd.mkdir(parents=True)
    (sharded / "data" / "edge_rosters.json").write_text(json.dumps({"layout": "monthly"}), encoding="utf-8")
    (sd / "2026-09.json").write_text(json.dumps({"entries": rows[:1]}), encoding="utf-8")
    (sd / "2026-10.json").write_text(json.dumps({"entries": rows[1:] + rows[:1]}), encoding="utf-8")
    a, b = dp.hc_checkpoint(str(single)), dp.hc_checkpoint(str(sharded))
    assert repr(a) == repr(b)                 # compared as text: one row's SE is NaN, never == itself
    assert a["20"]["hc"]["n"] == 1 and a["20"]["other"]["n"] == 1


def test_the_hand_close_counterfactual_runs_the_ladder_on_traded_prices(tmp_path):
    hist = tmp_path / "data" / "history" / "asx"
    hist.mkdir(parents=True)
    # the archive sits at half the traded price (dividend-adjusted basis)
    bars = [["2026-08-03", 5, 5, 5, 5, 0],
            ["2026-08-04", 5, 5.8, 5.0, 5.5, 0],     # high 11.6 >= TP1 11.5
            ["2026-08-05", 5, 5.1, 4.9, 5.0, 0]]     # low 9.8 <= stop, now at entry
    (hist / "LAD.json").write_text(json.dumps({"bars": bars}), encoding="utf-8")
    quiet = [bars[0], ["2026-08-04", 5, 5.6, 5.0, 5.5, 0], bars[2]]   # never reaches TP1
    (hist / "OLD.json").write_text(json.dumps({"bars": quiet}), encoding="utf-8")
    base = dict(market="asx", exit_reason="manual", realized_r=-0.1, exit_date="2026-08-03",
                exit_price=10.0, entry=10.0, risk=1.0, stop=9.0, tp1=11.5, tp2=13.0,
                tp3=14.0, scale=[0.25, 0.5, 0.15], exits=[])
    rows = [dict(base, symbol="LAD", entry_date="2026-07-28"),
            dict(base, symbol="OLD", entry_date="2026-07-01"),        # past 28 days
            dict(base, symbol="RUL", entry_date="2026-07-28", exit_reason="stop")]
    got = {x["symbol"]: x for x in dp.hand_close_counterfactual(str(tmp_path), rows)}
    assert set(got) == {"LAD", "OLD"}                  # a rules close is not replayed
    # TP1 books 25% at +1.5R, the stop moves to entry, the rest exits at 0R
    assert (got["LAD"]["rules_r"], got["LAD"]["how"]) == (0.38, "stop")
    # already past 28 days and pre-TP1: out at the next close, 5.5 x 2 = 11 -> +1R
    assert (got["OLD"]["rules_r"], got["OLD"]["how"]) == (1.0, "time")


# -- NEXT100 #5 (set 3 Nov 2026): PR-1's replay veto -------------------------

def _first20():
    return ([_row(f"S{i:02d}", -1.0, "stop") for i in range(7)]
            + [_row(f"T{i:02d}", 0.0, "time") for i in range(13)])          # -0.35 on 20 Oct


def test_the_veto_holds_pr1s_trip_until_the_40th_close_then_reads_once_more():
    pr1 = _pr("PR-1")
    for k in (0, 10, 19):        # 20 .. 39 closes: HOLD, naming the veto and the re-read n
        more = [_row(f"U{i:02d}", 0.0, "time", exit_date="2026-10-27") for i in range(k)]
        v = dp.evaluate(pr1, _first20() + more)
        assert (v["verdict"], v["read_on"], v["read_n"], v["read_avg"]) == ("HOLD", "2026-10-20", 20, -0.35)
        assert "replay veto" in v["reason"] and "40 closes" in v["reason"], v["reason"]
    # without the veto the same book is a plain first-read trip
    assert dp.evaluate(_bare("PR-1"), _first20())["verdict"] == "TRIPPED"
    # the 40th close: the FINAL read, at the second line
    bad = [_row(f"U{i:02d}", 0.0, "time", exit_date="2026-10-27") for i in range(20)]   # -0.175
    good = [_row(f"U{i:02d}", 0.25, "trail", exit_date="2026-10-27") for i in range(20)]  # -0.05
    v = dp.evaluate(pr1, _first20() + bad)
    assert (v["verdict"], v["read_on"], v["read_n"], v["read_avg"]) == ("TRIPPED", "2026-10-27", 40, -0.175)
    assert "final re-read" in v["reason"]
    assert dp.evaluate(pr1, _first20() + good)["verdict"] == "CLEAR"


def test_the_veto_re_read_is_final_and_a_veto_needs_its_own_line():
    # a trip at the re-read stays a trip: no second veto, however good the replay
    pr = dict(_pr("PR-1"), veto=dict(_pr("PR-1")["veto"], replay_avg=0.9))
    worse = [_row(f"U{i:02d}", -1.0, "stop", exit_date="2026-10-27") for i in range(20)]
    v, reads = dp._evaluate(pr, _first20() + worse)
    assert v["verdict"] == "TRIPPED" and [r["at"] for r in reads] == [20, 40]
    # a replay under the veto's own line vetoes nothing
    weak = dict(_pr("PR-1"), veto=dict(_pr("PR-1")["veto"], replay_avg=0.049))
    assert not dp.vetoes(weak) and dp.evaluate(weak, _first20())["verdict"] == "TRIPPED"
    # a read between the lines is not the veto's: no reason, the usual second read
    mid = [_row(f"S{i}", -1.0, "stop") for i in range(4)] + [_row(f"T{i}", 0.0, "time") for i in range(16)]
    v = dp.evaluate(_pr("PR-1"), mid)
    assert v["verdict"] == "HOLD" and "reason" not in v


# -- NEXT100 #5: hc4-2's entry-cohort reads ----------------------------------

def _h2(sym, r, reason, entry, exit_, **kw):
    return _row(sym, r, reason, cycle="hc4-2", tf="1W", entry_date=entry, exit_date=exit_, **kw)


def _open(sym, entry, **kw):
    row = dict(_row(sym, 0.0, None, cycle="hc4-2", tf="1W", entry_date=entry, exit_date=None),
               status="open", unreal_r=kw.pop("unreal_r", 0.0))
    row.update(kw)
    return row


def test_an_entry_counts_its_horizon_value_and_a_hand_close_before_it_leaves():
    stamp = {"day": "2026-12-08", "held": 30, "r": 2.5, "booked": 0.4, "tp1_hit": True}
    assert dp.horizon_value(_open("R", "2026-11-04", horizon=stamp), True) == (2.5, "2026-12-08")
    assert dp.horizon_value(_open("W", "2026-11-04"), True) is None            # not there yet
    assert dp.horizon_value(_h2("C", -1.0, "stop", "2026-11-02", "2026-11-09"), False) == (-1.0, "2026-11-09")
    assert dp.horizon_value(_h2("M", 3.0, "manual", "2026-11-02", "2026-11-05"), False) == dp.HAND
    after = _h2("M", 0.2, "manual", "2026-11-02", "2026-12-10", horizon=dict(stamp, r=1.0))
    assert dp.horizon_value(after, False) == (1.0, "2026-12-08")              # hand close AFTER it
    bad = _open("N", "2026-11-04", horizon=dict(stamp, r=float("nan")))
    assert dp.horizon_value(bad, True) is None                                 # NaN-safe: still waiting


def test_entries_go_in_entry_order_then_opened_at_then_symbol():
    rows = [_h2("B", 0.0, "time", "2026-11-03", "2026-12-02", opened_at="2026-11-03T01:00:00+00:00"),
            _h2("A", 0.0, "time", "2026-11-03", "2026-12-02", opened_at="2026-11-03T02:00:00+00:00"),
            _h2("C", 0.0, "time", "2026-11-03", "2026-12-02", opened_at="2026-11-03T01:00:00+00:00"),
            _h2("Z", 0.0, "time", "2026-11-02", "2026-12-01")]
    assert [r["symbol"] for r, _ in dp.horizon_entries("hc4-2", rows)] == ["Z", "B", "C", "A"]


def test_an_entry_cohort_reads_the_first_entries_not_the_first_closes():
    early = [_h2(f"A{i:02d}", 0.1, "time", f"2026-11-0{2 + i // 5}", "2026-12-03") for i in range(20)]
    fast = [_h2(f"Q{i}", -1.0, "stop", "2026-11-09", "2026-11-10") for i in range(5)]
    v = dp.evaluate(_pr("PR-10"), early + fast)
    assert (v["verdict"], v["read_avg"], v["read_n"], v["entries"]) == ("CLEAR", 0.1, 20, 25)
    # read in close order, the five quick losers would have landed first
    close_order = dp.evaluate(dict(_pr("PR-10"), read="close"), early + fast)
    assert close_order["read_avg"] < 0


def test_an_entry_cohort_waits_for_every_entry_and_reads_on_the_last_horizon_day():
    rows = [_h2(f"N{i:02d}", -1.0, "stop", "2026-11-02", "2026-11-12") for i in range(19)]
    waiting = _open("WAIT", "2026-11-03", unreal_r=0.3)
    v = dp.evaluate(_pr("PR-10"), rows, [waiting])
    assert (v["verdict"], v["entries"], v["n"]) == ("NOT DUE", 20, 19)
    stamped = dict(waiting, horizon={"day": "2026-12-07", "held": 30, "r": 1.0, "booked": 0.4,
                                     "tp1_hit": True})
    v = dp.evaluate(_pr("PR-10"), rows, [stamped])
    assert (v["verdict"], v["read_on"], v["read_avg"]) == ("TRIPPED", "2026-12-07", -0.9)


def test_a_versus_entry_cohort_needs_the_versus_entries_up_to_its_last_entry():
    asx = [_row(f"X{i:02d}", -0.5, "stop", cycle="hc4-2", entry_date="2026-11-03",
                exit_date="2026-11-12") for i in range(15)]
    nas = [_row(f"Y{i:02d}", 0.0, "time", market="nasdaq", cycle="hc4-2", entry_date="2026-11-02",
                exit_date="2026-12-02") for i in range(5)]
    pend = dict(_open("YP", "2026-11-03"), market="nasdaq")
    late = dict(_open("YL", "2026-11-10"), market="nasdaq")          # after the cohort: never blocks
    assert dp.evaluate(_pr("PR-14"), asx + nas, [pend, late])["verdict"] == "NOT DUE"
    done = dict(pend, horizon={"day": "2026-12-04", "held": 30, "r": 0.0, "booked": 0.4, "tp1_hit": True})
    v = dp.evaluate(_pr("PR-14"), asx + nas, [done, late])
    assert (v["verdict"], v["read_avg"], v["versus_avg"], v["read_on"]) == ("TRIPPED", -0.5, 0.0, "2026-12-04")


# -- NEXT100 #4: the time stop, the holidays, booked R ------------------------

def test_every_time_stop_day_is_the_engines_day_29_weekend_rolled():
    def o(sym, entry, market="asx", **kw):
        return dict(_row(sym, 0.0, None, market=market, entry_date=entry), status="open", **kw)
    rows = [o("A", "2026-09-22"),                  # day 29 Wed 21 Oct
            o("B", "2026-10-02"),                  # day 29 Sat 31 Oct -> Mon 2 Nov
            o("C", "2026-10-02", market="crypto"),  # crypto has no weekend
            o("D", "2026-10-02", tp1_hit=True)]    # a runner is exempt
    assert dp.time_stop_schedule(rows) == [("2026-10-21", 1), ("2026-10-31", 1), ("2026-11-02", 1)]
    assert [dp.due_day(r) for r in rows] == ["2026-10-21", "2026-11-02", "2026-10-31", None]


def test_a_time_stop_moves_off_a_shut_market_and_the_pack_says_which_closure_moved_it():
    """Owner, 2026-12-22: the bot books nothing on a shut market, so a time
    stop whose day lands on a closure goes at the next session. The pack's
    schedule uses that day and names the closure that moved it."""
    def o(sym, market, entry, **kw):
        return dict(_row(sym, 0.0, None, market=market, entry_date=entry), status="open", **kw)
    # entered Wed 28 Oct: day 29 is Thu 26 Nov, Thanksgiving on NASDAQ, a trading day on the ASX
    rows = [o("US", "nasdaq", "2026-10-28"), o("AU", "asx", "2026-10-28"),
            o("RUN", "nasdaq", "2026-10-28", tp1_hit=True),
            # entered Thu 26 Nov: day 29 is Christmas Day; the ASX then has the weekend AND Boxing Day (observed)
            o("XM", "asx", "2026-11-26", cycle="hc4-2"), o("XU", "nasdaq", "2026-11-26", cycle="hc4-2"),
            o("SAT", "asx", "2026-10-02")]                 # a plain weekend roll moves, but off no closure
    assert [dp.due_day(r) for r in rows] == ["2026-11-27", "2026-11-26", None, "2026-12-29", "2026-12-28",
                                             "2026-11-02"]
    got = dp.holiday_stops(rows)
    assert [(x["day"], x["market"], x["symbol"], x["cycle"], x["holiday"]) for x in got] == [
        ("2026-11-27", "nasdaq", "US", "hc4-1", "Thanksgiving Day"),
        ("2026-12-28", "nasdaq", "XU", "hc4-2", "Christmas Day"),
        ("2026-12-29", "asx", "XM", "hc4-2", "Christmas Day")]
    assert [d for d, _ in got[2]["shut"]] == ["2026-12-25", "2026-12-28"]
    assert [d for d, _ in got[1]["shut"]] == ["2026-12-25"]
    # no time stop is ever scheduled ON a closure any more
    for r in rows:
        d = dp.due_day(r)
        assert d is None or d not in (dp.MARKET_HOLIDAYS.get(r["market"]) or {}), r["symbol"]


def test_what_the_book_booked_on_a_shut_market_is_audited_and_a_new_one_is_a_fault():
    leg = lambda day, reason: {"date": day, "reason": reason, "price": 1.0, "pct": 1.0}   # noqa: E731
    rows = [
        # Thanksgiving 2026, before the ruling: opened, and time-stopped, on a shut NASDAQ -- kept as taken
        dict(_row("OPENED", 0.0, None, market="nasdaq", entry_date="2026-11-26"), status="open"),
        dict(_row("TIMED", 0.1, "time", market="nasdaq", exit_date="2026-11-26"), exits=[leg("2026-11-26", "time")]),
        dict(_row("NOLEGS", -1.0, "stop", market="nasdaq", exit_date="2026-11-26")),   # an old row with no exits list
        # the ASX was open that day, and a NASDAQ row closed the day before is no booking on a closure
        dict(_row("ASXROW", 0.2, "time", market="asx", entry_date="2026-11-26", exit_date="2026-11-26")),
        dict(_row("DAYBEFORE", 0.2, "time", market="nasdaq", exit_date="2026-11-25")),
        # a hand close on Christmas Day is the owner's act, never a fault
        dict(_row("HAND", 0.3, None, market="nasdaq", exit_date="2026-12-25"), exits=[leg("2026-12-25", "")]),
    ]
    got = dp.shut_day_bookings(rows)
    assert got == {
        ("nasdaq", "2026-11-26"): {"opened": ["OPENED"], "exits": ["NOLEGS stop", "TIMED time"], "fault": False},
        ("nasdaq", "2026-12-25"): {"opened": [], "exits": ["HAND hand"], "fault": False}}
    assert dp.SHUT_DAY_RULING == "2026-12-22"
    # after the ruling the gate holds every rules booking, so any one of these is a fault to chase
    for late in (dict(_row("LATEFILL", 0.0, None, market="nasdaq", entry_date="2026-12-25"), status="open"),
                 dict(_row("LATESTOP", -1.0, "stop", market="asx", exit_date="2026-12-28"),
                      exits=[leg("2026-12-28", "stop")]),
                 dict(_row("LATETP", 0.5, None, market="asx", entry_date="2026-12-01"), status="open",
                      exits=[leg("2027-01-01", "tp1")])):
        (only,) = dp.shut_day_bookings([late]).values()
        assert only["fault"] is True, late["symbol"]


def _leg(day, reason):
    return {"date": day, "reason": reason, "price": 1.0, "pct": 1.0}


def test_a_hand_close_as_the_book_writes_it_is_never_a_fault():
    """The live book's hand closes carry exit_reason "manual" and a leg reason
    "manual" (72 of them on 21 Dec 2026), not a blank reason."""
    hand = dict(_row("HANDM", 0.3, "manual", market="nasdaq", exit_date="2026-12-25"),
                exits=[_leg("2026-12-25", "manual")])
    assert dp.shut_day_bookings([hand]) == {
        ("nasdaq", "2026-12-25"): {"opened": [], "exits": ["HANDM manual"], "fault": False}}


def test_a_fault_on_a_closure_is_not_cleared_by_a_hand_close_on_the_same_day():
    rows = [dict(_row("LATESTOP", -1.0, "stop", market="asx", exit_date="2026-12-28"),
                 exits=[_leg("2026-12-28", "stop")]),
            dict(_row("HAND", 0.3, "manual", market="asx", exit_date="2026-12-28"),
                 exits=[_leg("2026-12-28", "manual")])]
    for order in (rows, rows[::-1]):
        (only,) = dp.shut_day_bookings(order).values()
        assert only["fault"] is True, [r["symbol"] for r in order]


def test_a_closed_rows_target_leg_on_a_closure_is_listed_under_the_legs_day():
    row = dict(_row("TPTHEN", 0.5, "stop", market="nasdaq", entry_date="2026-11-02", exit_date="2026-12-01"),
               exits=[_leg("2026-11-26", "tp1"), _leg("2026-12-01", "stop")])
    assert dp.shut_day_bookings([row]) == {
        ("nasdaq", "2026-11-26"): {"opened": [], "exits": ["TPTHEN tp1"], "fault": False}}


def test_crypto_has_no_shut_day_to_book_on():
    coin = dict(_row("BTC", 0.0, None, market="crypto", entry_date="2026-12-25"), status="open")
    sold = dict(_row("ETH", -1.0, "stop", market="crypto", exit_date="2026-12-25"),
                exits=[_leg("2026-12-25", "stop")])
    assert dp.shut_day_bookings([coin, sold]) == {}


def test_a_closure_the_day_before_the_stop_moves_nothing():
    # entered Thu 29 Oct: day 28 is Thanksgiving, day 29 is Fri 27 Nov, a (half-day) session
    eve = dict(_row("EVE", 0.0, None, market="nasdaq", entry_date="2026-10-29"), status="open")
    assert dp.due_day(eve) == "2026-11-27"
    assert dp.holiday_stops([eve]) == []


def _pack(tmp_path, closed, opn):
    buf = io.StringIO()
    assert dp.main([], root=str(_book(tmp_path, closed, opn)), out=buf) == 0
    return buf.getvalue()


def test_the_pack_prints_the_fault_line_for_a_booking_after_the_ruling(tmp_path):
    """The one line the audit exists for: a rules booking on a closure dated
    after the ruling is printed as a FAULT, not as 'kept as taken'."""
    opn = [dict(_row("LATEFILL", 0.0, None, market="nasdaq", entry_date="2026-12-25", cycle="hc4-2"),
                status="open")]
    out = _pack(tmp_path, [], opn)
    assert ("!! FAULT, after the ruling: booked on a shut market, nasdaq 2026-12-25 Christmas Day: "
            "opened 1 (LATEFILL)") in out
    assert "kept as taken" not in out
    # the closure's short name, as on every other line of the section: never the table's note
    assert dp.MARKET_HOLIDAYS["asx"]["2026-12-28"].startswith("Boxing Day (observed")
    opn = [dict(_row("MONFILL", 0.0, None, market="asx", entry_date="2026-12-28", cycle="hc4-2"), status="open")]
    out = _pack(tmp_path, [], opn)             # _book rewrites every market's file
    assert "booked on a shut market, asx 2026-12-28 Boxing Day: opened 1 (MONFILL)" in out
    assert "(observed" not in out


@pytest.mark.parametrize("name", ["", None, 5], ids=["an empty name", "no name", "a number"])
def test_a_closure_with_no_usable_name_is_still_listed_and_never_ends_the_pack(tmp_path, monkeypatch, name):
    """The DATE being listed is what shuts the market. A closure whose name is
    empty, missing or not text (a table the engine and the check-in both read
    without complaint) used to print a blank label, or end the whole pack with
    an AttributeError before any checkpoint line."""
    monkeypatch.setitem(dp.MARKET_HOLIDAYS["nasdaq"], "2026-12-25", name)
    word = "unnamed" if not name else str(name)
    opn = [_held("XU", "nasdaq", "2026-11-26"),                                   # day 29 = Fri 25 Dec -> Mon 28 Dec
           dict(_row("LATEFILL", 0.0, None, market="nasdaq", entry_date="2026-12-25", cycle="hc4-2"), status="open")]
    out = _pack(tmp_path, [], opn)
    assert f"(1 moved here off the NASDAQ {word} closure)" in out
    assert f"time stop moved to the next session: 2026-12-28 nasdaq, off {word} 2026-12-25: 1 (XU)" in out
    assert f"booked on a shut market, nasdaq 2026-12-25 {word}: opened 1 (LATEFILL)" in out


def test_the_pack_names_every_closure_a_moved_stop_rolled_past(tmp_path):
    opn = [dict(_row("XM", 0.0, None, market="asx", entry_date="2026-11-26", cycle="hc4-2"), status="open")]
    out = _pack(tmp_path, [], opn)
    assert ("time stop moved to the next session: 2026-12-29 asx, off Christmas Day 2026-12-25 "
            "and Boxing Day 2026-12-28: 1 (XM)") in out


def test_a_cycles_schedule_counts_only_its_own_moved_rows(tmp_path):
    # both due Mon 28 Dec on NASDAQ: the hc4-2 row moved off Christmas Day; the hc4-1 row (entered Fri 27 Nov)
    # only rolled a weekend (its day 29 is Sat 26 Dec), so no closure moved it
    opn = [dict(_row("XU", 0.0, None, market="nasdaq", entry_date="2026-11-26", cycle="hc4-2"), status="open"),
           dict(_row("OLD", 0.0, None, market="nasdaq", entry_date="2026-11-27", cycle="hc4-1"), status="open")]
    assert [dp.due_day(r) for r in opn] == ["2026-12-28", "2026-12-28"]
    out = _pack(tmp_path, [], opn)
    (old,) = [ln for ln in out.splitlines() if "hc4-1 closes if nothing stops out first" in ln]
    (new,) = [ln for ln in out.splitlines() if "hc4-2 closes if nothing stops out first" in ln]
    assert "moved here" not in old, old
    assert "(1 moved here off the NASDAQ Christmas Day closure)" in new, new


def test_the_pack_prints_the_shut_day_section_from_a_book_on_disk(tmp_path):
    opn = [dict(_row("XU", 0.0, None, market="nasdaq", entry_date="2026-11-26", cycle="hc4-2"), status="open")]
    closed = [dict(_row("TIMED", 0.1, "time", market="nasdaq", exit_date="2026-11-26"),
                   exits=[{"date": "2026-11-26", "reason": "time"}])]
    buf = io.StringIO()
    assert dp.main([], root=str(_book(tmp_path, closed, opn)), out=buf) == 0
    out = buf.getvalue()
    assert "the bot books nothing on a shut market, owner ruling 2026-12-22" in out
    assert "time stop moved to the next session: 2026-12-28 nasdaq, off Christmas Day 2026-12-25: 1 (XU)" in out
    assert ("kept as taken: booked on a shut market, nasdaq 2026-11-26 Thanksgiving Day: "
            "opened 1 (XU); exits 1 (TIMED time)") in out
    # "would book at a stale close" is what this section printed before 22 Dec 2026 (the bot
    # then DID book on a shut day): the wording must not come back, e.g. through a lane merge
    assert "would book at a stale close" not in out and "FAULT" not in out
    assert "(1 moved here off the NASDAQ Christmas Day closure)" in out


def test_rows_that_reach_one_session_off_different_closures_are_labelled_with_all_of_them(tmp_path):
    """The ASX's back-to-back closures (Christmas 2026, Easter and Christmas
    2027): a Thursday entry's day 29 is Christmas Day and it rolls past Boxing
    Day too; the Friday entry beside it rolls off Boxing Day alone. Both land
    on Tue 29 Dec, and the line names both closures, not the first row's."""
    opn = [dict(_row("THU", 0.0, None, market="asx", entry_date="2026-11-26", cycle="hc4-2"), status="open"),
           dict(_row("FRI", 0.0, None, market="asx", entry_date="2026-11-27", cycle="hc4-2"), status="open")]
    moved = dp.holiday_stops(opn)
    assert [(x["symbol"], x["day"], [d for d, _ in x["shut"]]) for x in moved] == [
        ("FRI", "2026-12-29", ["2026-12-28"]), ("THU", "2026-12-29", ["2026-12-25", "2026-12-28"])]
    assert dp.closures_of(moved) == "Christmas Day and Boxing Day"
    assert dp.closures_of(moved[:1], dated=True) == "Boxing Day 2026-12-28"          # FRI alone: its own closure
    buf = io.StringIO()
    assert dp.main([], root=str(_book(tmp_path, [], opn)), out=buf) == 0
    out = buf.getvalue()
    assert ("time stop moved to the next session: 2026-12-29 asx, off Christmas Day 2026-12-25 "
            "and Boxing Day 2026-12-28: 2 (FRI, THU)") in out
    assert "(2 moved here off the ASX Christmas Day and Boxing Day closures)" in out
    assert "observed" not in out.split("## Market holidays")[1].split("\n## ")[0]


def _due_lines(out):
    """{day: its line} from the pack's hc4-2 time-stop schedule."""
    return {ln.split()[0]: ln for ln in out.splitlines() if "hc4-2 closes if nothing stops out first" in ln}


def _held(sym, market, entry_date):
    return dict(_row(sym, 0.0, None, market=market, entry_date=entry_date, cycle="hc4-2"), status="open")


def test_the_schedule_flag_counts_the_rows_that_moved_not_every_row_due_that_day(tmp_path):
    """Mon 28 Dec 2026 on NASDAQ: one row rolled there off Christmas Day and
    one whose day 29 is the Monday itself (the live book has this: 5 due, 3
    moved)."""
    opn = [_held("XU", "nasdaq", "2026-11-26"), _held("WK", "nasdaq", "2026-11-29")]
    assert [dp.due_day(r) for r in opn] == ["2026-12-28", "2026-12-28"]
    line = _due_lines(_pack(tmp_path, [], opn))["2026-12-28"]
    assert line.startswith("  2026-12-28  2  -> ") and line.endswith("  (1 moved here off the NASDAQ Christmas Day closure)"), line


def test_two_markets_moved_onto_one_day_are_listed_and_flagged_per_market(tmp_path):
    """Entered Thu 3 Dec 2026: day 29 is Fri 1 Jan 2027, New Year's Day on
    BOTH exchanges, so both roll to Mon 4 Jan - one line and one flag each."""
    opn = [_held("AX", "asx", "2026-12-03"), _held("NQ", "nasdaq", "2026-12-03")]
    assert [dp.due_day(r) for r in opn] == ["2027-01-04", "2027-01-04"]
    out = _pack(tmp_path, [], opn)
    assert "time stop moved to the next session: 2027-01-04 asx, off New Year's Day 2027-01-01: 1 (AX)" in out
    assert "time stop moved to the next session: 2027-01-04 nasdaq, off New Year's Day 2027-01-01: 1 (NQ)" in out
    line = _due_lines(out)["2027-01-04"]
    assert line.endswith("  (1 moved here off the ASX New Year's Day closure)"
                         "  (1 moved here off the NASDAQ New Year's Day closure)"), line


def test_closure_labels_count_the_closures_and_never_read_the_word_and(tmp_path, monkeypatch):
    """A one-off closure can carry any name. ONE closure whose name contains
    " and " is still one "closure"; three in a row read "A, B and C". (The
    table is edited in place: the pack and the engine read the same object.)"""
    monkeypatch.setitem(dp.MARKET_HOLIDAYS["asx"], "2026-12-01", "Day of Mourning and Remembrance")
    monkeypatch.setitem(dp.MARKET_HOLIDAYS["asx"], "2026-12-24", "Mourning Day")
    opn = [_held("ONE", "asx", "2026-11-02"),          # day 29 = Tue 1 Dec, the one-off closure -> Wed 2 Dec
           _held("TRI", "asx", "2026-11-25")]          # day 29 = Thu 24 Dec -> past 25 and 28 Dec -> Tue 29 Dec
    moved = {x["symbol"]: x for x in dp.holiday_stops(opn)}
    assert [d for d, _ in moved["TRI"]["shut"]] == ["2026-12-24", "2026-12-25", "2026-12-28"]
    assert (moved["ONE"]["day"], moved["TRI"]["day"]) == ("2026-12-02", "2026-12-29")
    assert dp.closures_of([moved["ONE"]]) == "Day of Mourning and Remembrance"
    assert dp.closures_of([moved["TRI"]]) == "Mourning Day, Christmas Day and Boxing Day"
    assert dp.closures_of([moved["TRI"]], dated=True) == ("Mourning Day 2026-12-24, Christmas Day 2026-12-25 "
                                                          "and Boxing Day 2026-12-28")
    lines = _due_lines(_pack(tmp_path, [], opn))
    assert lines["2026-12-02"].endswith("  (1 moved here off the ASX Day of Mourning and Remembrance closure)")
    assert lines["2026-12-29"].endswith("  (1 moved here off the ASX Mourning Day, Christmas Day and Boxing Day closures)")


def test_two_days_listed_under_one_name_are_named_once_and_still_counted_as_two(tmp_path, monkeypatch):
    """A two-day closure under one name: the label names it once, and the
    plural counts the DAYS (two closures), never the distinct names (one)."""
    monkeypatch.setitem(dp.MARKET_HOLIDAYS["asx"], "2026-12-01", "Mourning Day")
    monkeypatch.setitem(dp.MARKET_HOLIDAYS["asx"], "2026-12-02", "Mourning Day")
    opn = [_held("TWO", "asx", "2026-11-02")]          # day 29 = Tue 1 Dec -> past both -> Thu 3 Dec
    moved = dp.holiday_stops(opn)
    assert [d for d, _ in moved[0]["shut"]] == ["2026-12-01", "2026-12-02"] and moved[0]["day"] == "2026-12-03"
    assert dp.closures_of(moved) == "Mourning Day"
    assert dp.closures_of(moved, dated=True) == "Mourning Day 2026-12-01 and Mourning Day 2026-12-02"
    out = _pack(tmp_path, [], opn)
    assert _due_lines(out)["2026-12-03"].endswith("  (1 moved here off the ASX Mourning Day closures)")
    assert ("time stop moved to the next session: 2026-12-03 asx, off Mourning Day 2026-12-01 and "
            "Mourning Day 2026-12-02: 1 (TWO)") in out


def test_an_open_row_is_valued_at_booked_plus_open():
    runner = dict(_row("R", 0.0, None, entry_date="2026-10-01"), status="open", tp1_hit=True,
                  realized_r=0.375, unreal_r=0.9)
    plain = dict(_row("P", 0.0, None, entry_date="2026-10-01"), status="open", realized_r=-0.01,
                 unreal_r=-0.2)
    assert dp.open_r(runner) == 1.275 and round(dp.open_r(plain), 4) == -0.21
    rs = dp.r_per_slot_month([runner, plain], today="2026-10-31")      # 30 days each
    assert rs["r_per_slot_month"] == round((1.275 - 0.21) / (60 / 30.4375), 4)
    assert dp.mae_report([], [dict(runner, mae_r=-0.6, unreal_r=-0.1)])["open_now_positive"] == 1
    proj = dp.projected_closes([plain])
    assert proj[0]["realized_r"] == plain["realized_r"] + plain["unreal_r"]


# -- NEXT100 #6: how sure a read is -------------------------------------------

REPLAY_FIXTURE = ROOT / "tests" / "fixtures" / "decision_replay_summary.json"


def test_a_reads_spread_is_its_standard_error_and_its_iso_entry_weeks():
    rows = [_row("A", 1.0, "trail", entry_date="2026-09-22"), _row("B", -1.0, "stop", entry_date="2026-09-24"),
            _row("C", 0.0, "time", entry_date="2026-09-29")]
    sp = dp.read_spread(rows)
    assert sp == {"n": 3, "se": round(1.0 / 3 ** 0.5, 3), "weeks": ["2026-W39", "2026-W40"]}
    assert dp.read_spread(rows[:1])["se"] is None
    assert dp.iso_week("2027-01-01") == "2026-W53" and dp.iso_week("") is None


def test_the_replay_same_weeks_figure_matches_cohort_and_iso_week_and_year():
    summary = json.loads(REPLAY_FIXTURE.read_text(encoding="utf-8"))
    f = dp.replay_same_weeks(summary, "cell:3D reclaim", ["2026-W39", "2026-W40"])
    # IN1 (+1.0) and IN2 (-0.5) only: WK41 is another week, CELL another cell,
    # YEAR the same week number a year earlier, OPEN still open (counted apart)
    assert f == {"n": 2, "avg": 0.25, "se": 0.75, "open": 1}
    assert dp.replay_same_weeks(summary, "market:nasdaq", ["2026-W40"])["n"] == 1
    assert dp.replay_same_weeks(summary, "grade:A", ["2026-W39"])["n"] == 0


def test_the_pack_prints_the_spread_and_says_when_there_is_no_replay_summary(tmp_path):
    closed = [_row(f"S{i:02d}", -1.0, "stop", entry_date="2026-09-22") for i in range(7)] + \
             [_row(f"T{i:02d}", 0.0, "time", entry_date="2026-09-29") for i in range(13)]
    root = _book(tmp_path, closed)
    buf = io.StringIO()
    dp.main([], root=str(root), out=buf)
    text = buf.getvalue()
    assert "replay same weeks: no committed replay summary yet" in text
    assert ("first read 2026-10-20 at 20 closes (line -0.30R): n=20 avg -0.350R | se 0.109R, "
            "2 ISO entry weeks (2026-W39, 2026-W40)") in text, text
    rd = root / "data" / "research" / "decision_replay"
    rd.mkdir(parents=True)
    (rd / "summary.json").write_text(REPLAY_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    buf = io.StringIO()
    dp.main([], root=str(root), out=buf)
    assert ("replay same weeks: n=2 avg +0.250R (se 0.750R), 1 still open in the replay (left out)"
            in buf.getvalue()), buf.getvalue()
    (rd / "summary.json").write_text(json.dumps({"schema": 2, "trades": []}), encoding="utf-8")
    buf = io.StringIO()
    dp.main([], root=str(root), out=buf)
    assert "replay same weeks: unreadable (" in buf.getvalue()


# -- hc4-4's lines, frozen 24 Dec 2026 (PR-17 .. PR-21) -----------------------

D0 = dt.date(2026, 12, 28)          # a Monday, ISO week 2026-W53


def _h4(sym, r, day, *, reason="time", hold=29, **kw):
    """An hc4-4 rules close entered `day` days after D0, out `hold` days later."""
    entry = D0 + dt.timedelta(days=day)
    return _row(sym, r, reason, cycle="hc4-4", tf=kw.pop("tf", "1W"), entry_date=entry.isoformat(),
                exit_date=(entry + dt.timedelta(days=hold)).isoformat(), **kw)


def _brk(i, r, day, **kw):
    return _h4(f"C{i:02d}", r, day, tf="1W" if i % 2 else "1D", et="break", **kw)


def test_the_hc44_lines_are_the_five_frozen_on_24_dec_and_judge_only_hc44():
    mine = [p for p in dp.PREREG if p.get("cycle") == "hc4-4"]
    assert [(p["id"], p["kind"], p["cohort"], p["min_n"]) for p in mine] == [
        ("PR-17", "live", "all", 40), ("PR-18", "live", "cell:1W reclaim", 30),
        ("PR-19", "live", "cells:1W break|1D break", 15), ("PR-20", "live", "market:asx", 15),
        ("PR-21", "go", "all", 150)]
    assert all(dp.read_mode(p) == "entry" and p["se"] == "week" for p in mine)
    assert (_pr("PR-17")["line"], _pr("PR-17")["then"]) == (-0.25, {"min_n": 80, "line": -0.15})
    assert (_pr("PR-18")["line"], _pr("PR-18")["then"]) == (-0.30, {"min_n": 60, "line": -0.15})
    assert (_pr("PR-19")["line"], _pr("PR-19")["deadline"], _pr("PR-19")["deadline_min_n"]) == (-0.30, "2027-03-31", 10)
    assert "line" not in _pr("PR-20") and "then" not in _pr("PR-20") and _pr("PR-20")["gap"] == 0.30
    go = _pr("PR-21")
    assert go["se_mult"] == 2.5, "the tighter go line: 2.5 standard errors, not 1.645"
    assert (go["min_weeks"], go["market_min_n"], go["market_floor"], go["max_n"]) == (20, 40, -0.10, 300)
    assert not [p["id"] for p in dp.PREREG if p.get("cycle") == "hc4-3"], "nothing reads hc4-3"
    # another cycle's rows never reach them, and theirs never reach hc4-2's
    for tag in ("hc4-2", "hc4-3"):
        other = [dict(_h4(f"S{i:03d}", -1.0, i // 5), cycle=tag) for i in range(160)]
        assert all(dp.judge(p, other, (), "2027-06-01")["entries"] == 0 for p in mine), tag
    assert dp.evaluate(_pr("PR-9"), [_h4(f"S{i:02d}", -1.0, 0) for i in range(45)])["entries"] == 0


def test_the_hc44_lines_are_not_started_whatever_the_live_tag_says(monkeypatch):
    """Frozen while the tag was still hc4-3: with no hc4-4 row the lines read
    NOT DUE and are never called ended, under either tag."""
    for tag in ("hc4-3", "hc4-4"):
        monkeypatch.setattr(dp.config, "VIVEK_BOT_CYCLE_TAG", tag)
        for p in dp.PREREG:
            if p.get("cycle") == "hc4-4":
                v = dp.judge(p, [], (), "2026-12-24")
                assert v["verdict"] == "NOT DUE" and dp.out_of_reach(p, v["verdict"], [], ()) is None, (tag, p["id"])


def test_the_cycle_line_has_no_pass_and_a_second_read_at_a_tighter_line():
    good = [_h4(f"A{i:02d}", 0.4, i // 8) for i in range(40)]
    assert dp.evaluate(_pr("PR-17"), good)["verdict"] == "HOLD"          # no pass line, as drafted
    more = [_h4(f"B{i:02d}", -0.7, 7 + i // 8) for i in range(40)]      # 80 entries average -0.15
    v = dp.evaluate(_pr("PR-17"), good + more)
    assert (v["verdict"], v["read_n"], v["read_avg"]) == ("TRIPPED", 80, -0.15)
    bad = [_h4(f"A{i:02d}", -0.25, i // 8) for i in range(40)]
    assert dp.evaluate(_pr("PR-17"), bad)["verdict"] == "TRIPPED"


def test_the_break_line_pools_both_break_setups_and_nothing_else():
    rows = [_brk(i, -0.3, i) for i in range(15)] + [_h4(f"R{i}", 5.0, i) for i in range(9)]
    v = dp.evaluate(_pr("PR-19"), rows, (), "2027-02-20")
    assert (v["verdict"], v["read_n"], v["read_avg"], v["entries"]) == ("TRIPPED", 15, -0.3, 15)
    assert {dp.cell(r) for r in dp.select(rows, "cells:1W break|1D break")} == {"1W break", "1D break"}


@pytest.mark.parametrize("today, n_by, want", [
    ("2027-03-30", 9, "NOT DUE"),      # before the deadline nothing is decided
    ("2027-03-31", 9, "NOT DUE"),      # the deadline day itself has not passed
    ("2027-04-01", 9, "NO READ"),      # under 10 by then: decide from the replay
    ("2027-04-01", 10, "TRIPPED"),     # 10 is enough for the read
    ("2027-04-01", 14, "TRIPPED"),
    ("2028-01-01", 9, "NO READ"),      # and it stays that way
])
def test_the_break_lines_deadline_is_judged_on_the_date_it_is_handed(today, n_by, want):
    """The 31 Mar 2027 deadline with INJECTED dates only: 'n_by' break entries
    are in the book by the deadline, all long past their horizon."""
    rows = [_brk(i, -1.0, 20 + i, reason="stop", hold=3) for i in range(n_by)]
    assert all(r["entry_date"] <= "2027-03-31" for r in rows)
    v = dp.evaluate(_pr("PR-19"), rows, (), today)
    assert v["verdict"] == want
    if want == "NO READ":
        assert (v["by_deadline"], v["reason"]) == (n_by, "cannot be read live, decide from the replay")
    if want == "TRIPPED":
        assert v["read_n"] == n_by


def test_entries_after_the_deadline_never_join_a_deadline_read():
    by = [_brk(i, -1.0, 60 + i) for i in range(12)]                    # 26 Feb .. 9 Mar
    after = [_brk(20 + i, 9.0, 100 + i) for i in range(6)]             # from 7 Apr
    v = dp.evaluate(_pr("PR-19"), by + after, (), "2027-06-01")
    assert (v["verdict"], v["read_n"], v["read_avg"], v["entries"]) == ("TRIPPED", 12, -1.0, 18)
    # one of the 12 still open and short of its horizon: the read waits for it
    waiting = dict(by[0], status="open", exit_date=None, exit_reason=None)
    assert dp.evaluate(_pr("PR-19"), by[1:] + after, [waiting], "2027-04-02")["verdict"] == "NOT DUE"


def test_no_line_reads_the_clock_but_the_one_with_a_deadline(monkeypatch):
    def boom():
        raise AssertionError("the clock was read")
    monkeypatch.setattr(dp, "utc_today", boom)
    rows = [_h4(f"S{i:03d}", 0.1, i // 6) for i in range(60)]
    for p in dp.PREREG:
        if p["kind"] in ("live", "go", "shadow") and "deadline" not in p:
            dp.judge(p, rows)                                           # no date handed, none asked for
    dp.judge(_pr("PR-19"), rows, (), "2027-01-15")                      # a date handed is the date used
    with pytest.raises(AssertionError, match="the clock was read"):
        dp.judge(_pr("PR-19"), rows)


def test_the_asx_line_trips_on_the_gap_alone_against_nasdaq_of_the_same_entry_weeks():
    asx = [_h4(f"X{i:02d}", 0.1, i // 5) for i in range(15)]           # ASX is UP, and still 0.30R behind
    same = [_h4(f"Y{i}", 0.4, 2, market="nasdaq") for i in range(5)]
    v = dp.evaluate(_pr("PR-20"), asx + same)
    assert (v["verdict"], v["read_avg"], v["versus_avg"]) == ("TRIPPED", 0.1, 0.4)
    # NASDAQ entries of a later week are not the opponent, however they did
    later = [_h4(f"Z{i}", -5.0, 14, market="nasdaq") for i in range(5)]
    assert dp.evaluate(_pr("PR-20"), asx + same + later)["versus_avg"] == 0.4
    early = [_h4(f"W{i}", -5.0, 1, market="nasdaq") for i in range(5)]   # same week as the first ASX rows
    assert dp.evaluate(_pr("PR-20"), asx + same + early)["verdict"] == "CLEAR"
    # no second read: a first read that does not trip is the answer
    assert dp.evaluate(_pr("PR-20"), asx + [_h4("Y", 0.39, 2, market="nasdaq")])["verdict"] == "CLEAR"


def _go_book(n, rf, per_week=7):
    return [_h4(f"G{i:03d}", rf(i), 7 * (i // per_week) + i % 5, market=("asx", "nasdaq", "crypto")[i % 3])
            for i in range(n)]


def test_the_go_line_takes_its_error_from_entry_weeks_and_clears_2_5_of_them():
    """The SE is alert_edge_report.clustered_se over ISO entry weeks (its one
    home), not the row-count one: weeks that win and lose together widen it."""
    swing = _go_book(150, lambda i: 1.4 if (i // 7) % 2 == 0 else -1.1)
    v, reads = dp._evaluate_go(_pr("PR-21"), swing)
    vals = [r["realized_r"] for r in swing]
    by_rows = dp.statistics.stdev(vals) / len(vals) ** 0.5
    weeks = {}
    for r in swing:
        weeks.setdefault(dp.iso_week(r["entry_date"]), []).append(float(r["realized_r"]))
    by_week = dp.aer.clustered_se(weeks.values())
    assert v["read_se"] == round(by_week, 3) and by_week > 2 * by_rows
    assert v["lower"] == round(sum(vals) / len(vals) - 2.5 * by_week, 3)
    assert v["read_avg"] > 0 and v["verdict"] == "HOLD"                 # positive, and not shown
    # the drafted 1.645 would have passed a book that 2.5 holds
    steady = _go_book(150, lambda i: 0.105 + (0.25 if (i // 7) % 2 == 0 else -0.25))
    got = dp.evaluate_go(_pr("PR-21"), steady)
    assert got["verdict"] == "HOLD" and got["read_avg"] - 1.645 * got["read_se"] > 0 > got["lower"]
    assert dp.evaluate_go(dict(_pr("PR-21"), se_mult=1.645), steady)["verdict"] == "PASS"


def test_the_go_line_reads_twice_at_most_150_over_20_weeks_then_300():
    good = lambda i: 0.5 + 0.1 * (i % 3)                                # noqa: E731
    assert dp.evaluate_go(_pr("PR-21"), _go_book(149, good))["verdict"] == "NOT DUE"
    assert dp.evaluate_go(_pr("PR-21"), _go_book(150, good))["verdict"] == "PASS"
    crowded = _go_book(170, good, per_week=9)                           # 170 entries in 19 weeks
    assert dp.evaluate_go(_pr("PR-21"), crowded)["verdict"] == "NOT DUE"
    v = dp.evaluate_go(_pr("PR-21"), _go_book(180, good, per_week=9))
    assert (v["verdict"], v["read_n"], v["read_weeks"]) == ("PASS", 172, 20)   # the first entry of week 20
    swing = lambda i: 1.4 if (i // 7) % 2 == 0 else -1.1                # noqa: E731
    assert dp.evaluate_go(_pr("PR-21"), _go_book(299, swing))["verdict"] == "HOLD"
    v, reads = dp._evaluate_go(_pr("PR-21"), _go_book(300, swing))
    assert (v["verdict"], [r["at"] for r in reads]) == ("NOT PASSED", [150, 300])
    assert dp.evaluate_go(_pr("PR-21"), _go_book(400, swing))["read_n"] == 300    # never a third read
    # a pass at the first read is final: what comes after cannot take it back
    then_bad = _go_book(150, good) + [_h4(f"L{i:03d}", -3.0, 200 + i // 7) for i in range(150)]
    assert dp.evaluate_go(_pr("PR-21"), then_bad)["verdict"] == "PASS"
    # an open entry among the first 150 short of its horizon: not due
    rows = _go_book(150, good)
    waiting = dict(rows[3], status="open", exit_date=None, exit_reason=None)
    assert dp.evaluate_go(_pr("PR-21"), rows[:3] + rows[4:], [waiting])["verdict"] == "NOT DUE"


def test_the_go_line_needs_every_market_with_40_entries_at_minus_0_10_or_better():
    def book(n_asx):
        return [_h4(f"G{i:03d}", -0.2 if i < n_asx else 0.9, 7 * (i // 7) + i % 5,
                    market="asx" if i < n_asx else "nasdaq") for i in range(150)]
    assert dp.evaluate_go(_pr("PR-21"), book(39))["under"] == []
    v = dp.evaluate_go(_pr("PR-21"), book(40))
    assert (v["under"], v["by_market"]["asx"]) == (["asx"], {"n": 40, "avg": -0.2})
    assert v["verdict"] != "PASS"
    edge = [dict(r, realized_r=-0.1) if r["market"] == "asx" else r for r in book(40)]
    assert dp.evaluate_go(_pr("PR-21"), edge)["under"] == [], "-0.10R itself is not under -0.10R"


def test_the_pack_prints_the_five_hc44_lines_before_the_cycle_has_a_row(tmp_path):
    buf = io.StringIO()
    assert dp.main([], root=str(_book(tmp_path, [_row("A", -1.0, "stop")])), out=buf, today="2026-12-24") == 0
    out = buf.getvalue()
    lines = {pid: next(ln for ln in out.splitlines() if ln.startswith(f"  {pid} ")) for pid in
             ("PR-17", "PR-18", "PR-19", "PR-20", "PR-21")}
    assert all(ln.endswith("-> NOT DUE") and " hc4-4 " in ln for ln in lines.values()), lines
    assert "0 of the first 40 entries in" in lines["PR-17"] and "line -0.25R" in lines["PR-17"]
    assert "or the entries by 2027-03-31 if that comes sooner; under 10 by then" in lines["PR-19"]
    assert "gap only, no line" in lines["PR-20"]
    assert "entries 0/150" in lines["PR-21"] and "less 2.5 entry-week SE above 0" in lines["PR-21"]
    assert "hc4-4 frozen 2026-12-24" in out and out.isascii()


def test_the_pack_prints_a_read_of_each_new_shape_with_the_entry_week_error(tmp_path):
    good = lambda i: 0.5 + 0.1 * (i % 3)                                # noqa: E731
    rows = _go_book(150, good) + [_brk(i, -1.0, 3 + i, market="nasdaq") for i in range(9)]
    buf = io.StringIO()
    assert dp.main([], root=str(_book(tmp_path, rows)), out=buf, today="2027-04-02") == 0
    out = buf.getvalue()
    assert "by entry week " in out, "hc4-4's reads print the error taken from entry weeks"
    pr19 = next(ln for ln in out.splitlines() if ln.startswith("  PR-19 "))
    assert "9 entries by 2027-03-31, under the 10 a read needs" in pr19 and pr19.endswith("-> NO READ")
    assert "cannot be read live, decide from the replay" in out
    pr21 = out[out.index("  PR-21 "):]
    assert "-> PASS" in pr21.splitlines()[0] and "first read" in pr21.splitlines()[1]
    assert "entry-week se" in pr21.splitlines()[1] and "avg less 2.5 se +" in pr21.splitlines()[1]
