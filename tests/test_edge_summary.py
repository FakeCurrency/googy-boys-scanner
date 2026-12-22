"""Edge summary artefact (scripts/edge_summary.py, batch-100 WS-J).

The headline aligned-vs-A+ numbers as a committed JSON. The rules worth
pinning: the math is IMPORTED from alert_edge_report (a re-typed formula
drifts in step with the bug it should catch), the baseline cohort is
DISJOINT from the aligned one, the payload is strictly finite, and the
engine never reads it back.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("edge_summary", ROOT / "scripts" / "edge_summary.py")
es = importlib.util.module_from_spec(spec)
spec.loader.exec_module(es)


def _entry(market="asx", day="2026-08-01", ticker="BHP", side="long", fwd=None):
    return {"market": market, "base_day": day, "ticker": ticker, "side": side,
            "fwd": fwd if fwd is not None else {"5": 2.0, "10": 3.0, "20": None}}


# ---------------------------------------------------------------- math source

def test_the_math_is_imported_not_retyped():
    src = (ROOT / "scripts" / "edge_summary.py").read_text(encoding="utf-8")
    assert "alert_edge_report" in src
    for fn in ("aer.dedup_first", "aer.signed", "aer.cohort_stats", "aer.HORIZONS"):
        assert fn in src, f"summary must call the report's own {fn}"
    # And no local reimplementation of the mean/SE math.
    assert "statistics" not in src and "stdev" not in src


def test_horizons_mirror_the_report():
    # The summary answers per-horizon exactly where the report does; a horizon
    # added to one and not the other silently splits the story.
    payload_keys = set(es.cohort_block([_entry()], es.aer.HORIZONS).keys())
    assert payload_keys == set(es.aer.HORIZONS)


# ---------------------------------------------------------------- cohort math

def test_signed_side_split_is_faithful():
    entries = [
        _entry(ticker="AAA", side="long", fwd={"5": 2.0}),
        _entry(ticker="BBB", side="short", fwd={"5": -3.0}),   # signed -> +3.0
    ]
    blk = es.cohort_block(entries, ("5",))
    assert blk["5"]["dedup"]["n"] == 2
    assert blk["5"]["long"]["n"] == 1 and blk["5"]["short"]["n"] == 1
    assert abs(blk["5"]["long"]["mean"] - 2.0) < 1e-9
    assert abs(blk["5"]["short"]["mean"] - 3.0) < 1e-9, \
        "a short that fell 3% is a +3% signed outcome"


def test_dedup_is_applied_before_the_split():
    # Two rows for the same name+side must count once, exactly as the report
    # counts them — pseudo-replication was the R1 lesson.
    entries = [
        _entry(ticker="AAA", day="2026-08-01", fwd={"5": 2.0}),
        _entry(ticker="AAA", day="2026-08-05", fwd={"5": 9.0}),
    ]
    blk = es.cohort_block(entries, ("5",))
    assert blk["5"]["dedup"]["n"] == len(es.aer.dedup_first(entries)), \
        "the summary must count exactly what dedup_first returns"


def test_unmatured_horizon_rows_are_excluded_not_zeroed():
    blk = es.cohort_block([_entry(fwd={"5": None})], ("5",))
    assert blk["5"]["dedup"]["n"] == 0


# ---------------------------------------------------------------- disjointness

def test_baseline_excludes_that_days_aligned_names(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.json"
    rosters = tmp_path / "rosters.json"
    ledger.write_text(json.dumps({"entries": [_entry(ticker="BHP")]}), encoding="utf-8")
    rosters.write_text(json.dumps({"entries": [
        _entry(ticker="BHP"),                       # same market+day+ticker -> excluded
        _entry(ticker="CBA"),                       # plain A+ -> stays
    ]}), encoding="utf-8")
    monkeypatch.setattr(es.aer, "LEDGER", str(ledger))
    monkeypatch.setattr(es.aer, "ROSTERS", str(rosters))
    out = es.build()
    assert out["baseline_aplus"]["5"]["dedup"]["n"] == 1, \
        "an aligned name must not sit in its own control group"
    assert out["aligned"]["5"]["dedup"]["n"] == 1


def test_a_missing_roster_file_degrades_to_an_empty_baseline(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"entries": [_entry()]}), encoding="utf-8")
    monkeypatch.setattr(es.aer, "LEDGER", str(ledger))
    monkeypatch.setattr(es.aer, "ROSTERS", str(tmp_path / "absent.json"))
    out = es.build()
    assert out["baseline_aplus"]["5"]["dedup"]["n"] == 0


# ---------------------------------------------------------------- payload hygiene

def test_payload_is_strictly_finite():
    # n=1 cohorts give the report a NaN SE; the summary must null it, never
    # ship it (a bare NaN token kills response.json() for the whole file).
    blk = es.cohort_block([_entry(fwd={"5": 2.0})], ("5",))
    flat = json.dumps(blk, allow_nan=False)      # raises on any NaN/Infinity
    assert "NaN" not in flat


def test_clean_nulls_nan_and_keeps_real_values():
    out = es._clean({"mean": 1.5, "se": float("nan"), "n": 3})
    assert out == {"mean": 1.5, "se": None, "n": 3}


def test_writes_atomically_via_output_write_json():
    src = (ROOT / "scripts" / "edge_summary.py").read_text(encoding="utf-8")
    assert "output.write_json" in src
    assert "json.dump(" not in src, "raw dumps bypass the atomic+finite gate"


def test_unchanged_content_is_a_stated_noop_not_a_redate():
    src = (ROOT / "scripts" / "edge_summary.py").read_text(encoding="utf-8")
    assert "EDGE_SUMMARY_UNCHANGED" in src
    assert 'k != "generated_at"' in src, "the comparison must ignore only the timestamp"


# ---------------------------------------------------------------- fences

def test_nothing_in_the_engine_reads_the_summary():
    for p in list((ROOT / "scanner").rglob("*.py")):
        assert "edge_summary" not in p.read_text(encoding="utf-8"), \
            f"the summary is research output only: {p}"


def test_the_summary_never_writes_the_ledgers_it_reads():
    src = (ROOT / "scripts" / "edge_summary.py").read_text(encoding="utf-8")
    for token in ("alert_forward_returns", "edge_rosters"):
        for line in src.splitlines():
            if token in line:
                assert "write" not in line and 'open(' not in line.replace(
                    'open(aer.', 'READ('), f"suspicious ledger line: {line}"
    # Structural version of the same claim: the only write target is OUT.
    assert src.count("output.write_json(") == 1
    assert "output.write_json(OUT" in src


# ---------------------------------------------------------------- workflow pins

def test_the_workflow_runs_and_stages_it():
    wf = (ROOT / ".github" / "workflows" / "alert_returns.yml").read_text(encoding="utf-8")
    assert "python scripts/edge_summary.py" in wf
    assert "git add -- public/data/edge_summary.json" in wf
    assert "EDGE_SUMMARY_UNCHANGED" in wf
    assert "public/data/edge_summary.json" in wf.split("assert_staged.sh")[1].splitlines()[0]


def test_the_retry_loop_carries_the_summary_through_the_rebase():
    wf = (ROOT / ".github" / "workflows" / "alert_returns.yml").read_text(encoding="utf-8")
    assert 'git checkout "$SHA" -- public/data/edge_summary.json' in wf, \
        "a push race must not silently drop the summary from the retried commit"


def test_the_digest_leg_is_gone_and_the_report_still_lands_in_the_summary():
    # The Sunday Discord digest was removed with the whole channel
    # (2026-08-27, owner ruling). The edge report's delivery is now the step
    # summary alone — which the daily run always wrote anyway — so the pin is
    # that the summary write survives and the removed channel stays removed.
    wf = (ROOT / ".github" / "workflows" / "alert_returns.yml").read_text(encoding="utf-8")
    assert "DISCORD_WEBHOOK_URL" not in wf, "the removed channel crept back in"
    assert "GITHUB_STEP_SUMMARY" in wf, "the report must still land somewhere readable"


# ---------------------------------------------------------------- REFINE200

def _write(tmp_path, monkeypatch, aligned, rosters, prices=None):
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"entries": aligned}), encoding="utf-8")
    roster = tmp_path / "rosters.json"
    roster.write_text(json.dumps({"entries": rosters}), encoding="utf-8")
    cp = tmp_path / "crypto_prices.json"
    cp.write_text(json.dumps({"prices": prices or {}}), encoding="utf-8")
    monkeypatch.setattr(es.aer, "LEDGER", str(ledger))
    monkeypatch.setattr(es.aer, "ROSTERS", str(roster))
    monkeypatch.setattr(es.aer, "CRYPTO_PRICES", str(cp))
    monkeypatch.setattr(es.aer, "load_sectors", lambda: {})


def test_every_market_gets_its_own_block_with_its_n(tmp_path, monkeypatch):
    """#29/#38: the pooled number hid that crypto is <2% of the rows; each
    market now publishes its own blocks, n beside every mean."""
    _write(tmp_path, monkeypatch,
           [_entry(market="asx", ticker="BHP"), _entry(market="crypto", ticker="ETH")],
           [_entry(market="nasdaq", ticker="AAPL")])
    out = es.build()
    assert set(out["by_market"]) == {"asx", "nasdaq", "crypto"}
    assert out["by_market"]["crypto"]["aligned"]["5"]["dedup"]["n"] == 1
    assert out["by_market"]["nasdaq"]["baseline_aplus"]["5"]["dedup"]["n"] == 1
    assert out["by_market"]["asx"]["baseline_aplus"]["5"]["dedup"]["n"] == 0
    assert out["aligned"]["5"]["dedup"]["n"] == 2, "the pooled block is still there"


def test_excess_is_published_beside_raw_with_how_many_rows_carry_a_benchmark(tmp_path, monkeypatch):
    benched = dict(_entry(ticker="BHP", fwd={"5": 0.05}), bench={"5": 0.02})
    plain = _entry(ticker="CBA", fwd={"5": 0.01})
    _write(tmp_path, monkeypatch, [benched, plain], [])
    blk = es.build()["aligned"]["5"]
    assert blk["dedup"]["n"] == 2 and blk["bench_n"] == 1
    assert abs(blk["excess"]["dedup"]["mean"] - 0.03) < 1e-9
    assert blk["excess"]["long"]["n"] == 1 and blk["excess"]["short"]["n"] == 0


def test_exclusions_are_applied_and_published(tmp_path, monkeypatch):
    sat = _entry(ticker="MSEX", day="2026-10-03")
    mon = _entry(ticker="MSEX", day="2026-10-05")
    jup = dict(_entry(market="crypto", ticker="JUP"), base_close=0.000327)
    _write(tmp_path, monkeypatch, [], [sat, mon, jup], prices={"JUP": 0.3354})
    out = es.build()
    assert out["exclusions"]["baseline_aplus"] == {"weekend_duplicates": 1, "crypto_wrong_token": 1}
    assert out["baseline_aplus"]["5"]["dedup"]["n"] == 1


def test_sector_splits_are_folded_to_gics(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch,
           [dict(_entry(ticker="A"), sector="Financial Services"), dict(_entry(ticker="B"), sector="Banks")],
           [])
    sec = es.build()["sectors"]["aligned"]
    assert list(sec) == ["Financials"] and sec["Financials"]["n"] == 2


def test_the_new_math_is_imported_too():
    src = (ROOT / "scripts" / "edge_summary.py").read_text(encoding="utf-8")
    for fn in ("aer.excess", "aer.clean", "aer.load_rosters", "aer.sector_of"):
        assert fn in src, f"summary must call the report's own {fn}"


def test_schema_1_keys_survive(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [_entry()], [_entry(ticker="CBA")])
    out = es.build()
    for k in ("schema_version", "generated_at", "note", "aligned", "baseline_aplus"):
        assert k in out
    assert set(out["aligned"]["5"]) >= {"dedup", "long", "short"}
    json.dumps(out, allow_nan=False)


# ---------------------------------------------------------------- 2026-12-22, schema 3

@pytest.fixture
def hc43(monkeypatch):
    """The bot's tables as cycle hc4-3 set them, held still for these fixtures
    (the report's bot_cell() reads config at call time; its own tests pin that)."""
    config = es.aer.config
    monkeypatch.setattr(config, "VIVEK_BOT_ENTRY_CELLS", {"1W": ("reclaim", "break"), "1D": ("break",)})
    monkeypatch.setattr(config, "VIVEK_BOT_LEVEL_TF_ALLOW", ("weekly", "3d"))
    monkeypatch.setattr(config, "VIVEK_BOT_CYCLE_TAG", "hc4-3")


def _setup(ticker, armed, level, day="2026-12-22", fwd=0.01, bench=None, **kw):
    row = dict(_entry(ticker=ticker, day=day, fwd={"5": fwd, "10": None, "20": None}),
               armed_plans=armed, level_tf=level, **kw)
    if bench is not None:
        row["bench"] = {"5": bench}
    return row


def test_schema_3_only_adds_blocks(tmp_path, monkeypatch):
    """The system page reads by_market[m].baseline_aplus["20"].excess.long:
    every schema-2 block must come out exactly as it did before the two new
    ones were added beside it."""
    aligned = [_entry(ticker="BHP")]
    rosters = [_entry(ticker="CBA"), dict(_entry(market="nasdaq", ticker="AAPL", fwd={"20": 0.03}),
                                          bench={"20": 0.01})]
    _write(tmp_path, monkeypatch, aligned, rosters)
    out = es.build()
    assert out["schema_version"] == 3
    assert list(out)[:8] == ["schema_version", "generated_at", "note", "exclusions", "aligned",
                             "baseline_aplus", "by_market", "sectors"], "schema 2, in its order"
    assert set(out) - set(list(out)[:8]) == {"bot_setups", "weekly"}
    ex = out["by_market"]["nasdaq"]["baseline_aplus"]["20"]["excess"]["long"]
    assert ex["n"] == 1 and abs(ex["mean"] - 0.02) < 1e-12, "the page's accessor"
    assert set(out["baseline_aplus"]["5"]) == {"dedup", "long", "short", "bench_n", "excess"}
    for block in (out["baseline_aplus"], out["by_market"]["asx"]["baseline_aplus"]):
        five = block["5"]
        for stat in (five["dedup"], five["long"], out["sectors"]["baseline_aplus"]["(no sector)"]):
            assert set(stat) == {"n", "mean", "se", "median", "win"}, "no key was slipped into an old stat"
        assert five["short"] == {"n": 0} and five["excess"] == {s: {"n": 0} for s in ("dedup", "long", "short")}
    assert set(ex) == {"n", "mean", "se", "median", "win"}
    json.dumps(out, allow_nan=False)


def test_the_weekly_block_recuts_the_headline_rows(tmp_path, monkeypatch):
    rosters = [_entry(ticker="A", day="2026-10-12", fwd={"5": 0.10}),
               _entry(ticker="B", day="2026-10-13", fwd={"5": 0.06}),
               _entry(ticker="A", day="2026-10-19", fwd={"5": 0.50}),          # a re-fire
               _entry(ticker="C", day="2026-10-20", fwd={"5": -0.02}),
               _entry(ticker="D", day="2026-10-27", fwd={"5": -0.06}),
               _entry(ticker="S", day="2026-10-27", side="short", fwd={"5": -0.09})]
    _write(tmp_path, monkeypatch, [], rosters)
    out = es.build()
    head = out["baseline_aplus"]["5"]["long"]
    wk = out["weekly"]["baseline_aplus_long"]["5"]
    assert {k: wk["long"][k] for k in head} == head, "the same rows as the headline block"
    assert wk["long"]["weeks"] == 3
    assert abs(wk["long"]["se_week"] - 0.0458258) < 1e-6, "sqrt(3/2 * (.12^2 + .04^2 + .08^2)) / 4"
    assert wk["long"]["se_week"] > head["se"], "three weeks are fewer draws than four rows"
    assert [(r["week"], r["n"]) for r in wk["by_week"]] == \
        [("2026-W42", 2), ("2026-W43", 1), ("2026-W44", 1)]
    assert sum(r["n"] for r in wk["by_week"]) == head["n"]
    assert wk["by_week"][0] == {"week": "2026-W42", "n": 2, "mean": 0.08, "win": 1.0,
                                "bench_n": 0, "excess": None}
    assert set(out["weekly"]) == {"aligned_long", "baseline_aplus_long", "bot_setups"}
    assert set(out["weekly"]["aligned_long"]) == set(es.aer.HORIZONS)
    assert out["weekly"]["baseline_aplus_long"]["20"] == \
        {"long": {"n": 0}, "bench_n": 0, "excess": {"long": {"n": 0}}, "by_week": []}


def test_a_weeks_figures_are_rounded_for_the_file(tmp_path, monkeypatch):
    assert es._r6(1 / 3) == 0.333333 and es._r6(None) is None and es._r6(0.5) == 0.5
    rosters = [_entry(ticker=t, day="2026-10-12", fwd={"5": v}) for t, v in
               (("A", 0.01), ("B", 0.01), ("C", -0.03))]
    _write(tmp_path, monkeypatch, [], rosters)
    wk = es.build()["weekly"]["baseline_aplus_long"]["5"]["by_week"]
    assert wk == [{"week": "2026-W42", "n": 3, "mean": -0.003333, "win": 0.666667,
                   "bench_n": 0, "excess": None}]


def test_the_bot_setups_block_says_how_many_rows_can_tell(hc43, tmp_path, monkeypatch):
    rosters = [_setup("INCELL", {"1W": "reclaim"}, "weekly", fwd=0.04, bench=0.01),
               _setup("DAILY", {"1W": "retest", "1D": "break"}, "3d", fwd=0.02, market="nasdaq"),
               _setup("RETEST", {"1W": "retest"}, "weekly", fwd=-0.02),
               _setup("FUND", {"1W": "reclaim"}, "weekly", fwd=0.30, is_product=True),
               _setup("H4", {"1W": "reclaim"}, "h4", fwd=-0.06),
               dict(_entry(ticker="OLD", day="2026-10-01", fwd={"5": 0.9}), hiconv=True)]
    _write(tmp_path, monkeypatch, [_entry(ticker="INCELL", day="2026-12-22")], rosters)
    out = es.build()
    bs = out["bot_setups"]
    assert out["weekly"]["bot_setups"]["5"]["long"] == bs["in_cell"]["5"]["long"], \
        "the weekly table recuts the pooled bot-setup line, the same rows"
    assert bs["cycle"] == "hc4-3" and bs["levels"] == ["weekly", "3d"]
    assert bs["cells"] == ["1W reclaim", "1W break", "1D break"]
    assert bs["rows"] == {"can_tell": 5, "cannot_tell": 1, "since": "2026-12-22"}
    cut = bs["in_cell"]["5"]
    assert cut["long"]["n"] == 2 and abs(cut["long"]["mean"] - 0.03) < 1e-12, \
        "INCELL and DAILY - an aligned name stays in (the bot takes it either way)"
    assert cut["bench_n"] == 1 and abs(cut["excess"]["long"]["mean"] - 0.03) < 1e-12
    assert bs["by_cell"]["1W reclaim"]["5"]["long"]["n"] == 1
    assert bs["by_cell"]["1D break"]["5"]["long"]["n"] == 1 and bs["by_cell"]["1W break"]["5"]["long"]["n"] == 0
    assert bs["by_market"]["nasdaq"]["5"]["long"]["n"] == 1 and bs["by_market"]["crypto"]["5"]["long"]["n"] == 0
    assert bs["other"]["5"]["long"]["n"] == 3, "the retest, the product and the h4-level row"
    assert set(bs["in_cell"]) == set(es.aer.HORIZONS) and "by_week" not in cut


def test_a_ledger_whose_rows_cannot_tell_publishes_an_empty_cut_not_a_guess(hc43, tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, [], [dict(_entry(ticker="OLD"), hiconv=True)])
    bs = es.build()["bot_setups"]
    assert bs["rows"] == {"can_tell": 0, "cannot_tell": 1, "since": None}
    assert bs["in_cell"]["5"] == {"long": {"n": 0}, "bench_n": 0, "excess": {"long": {"n": 0}}}


def test_the_new_blocks_are_strictly_finite(hc43, tmp_path, monkeypatch):
    # one row: no SE of either kind. Both must be null, never a NaN token.
    _write(tmp_path, monkeypatch, [_entry(ticker="BHP")], [_setup("INCELL", {"1W": "reclaim"}, "weekly")])
    out = es.build()
    stat = out["bot_setups"]["in_cell"]["5"]["long"]
    assert stat["n"] == 1 and stat["se"] is None and stat["se_week"] is None and stat["weeks"] == 1
    json.dumps({k: out[k] for k in ("bot_setups", "weekly")}, allow_nan=False)


def test_the_new_cuts_are_the_reports_own_too():
    src = (ROOT / "scripts" / "edge_summary.py").read_text(encoding="utf-8")
    for fn in ("aer.weekly(", "aer.bot_setups(", "aer.long_cohorts(", "aer.bot_cell_names(", "aer.bot_levels("):
        assert fn in src, f"summary must call the report's own {fn}"
    assert "sqrt" not in src and "import math" not in src and "isocalendar" not in src, \
        "the clustered SE and the week key have one home: the report"
    assert "VIVEK_BOT_ENTRY_CELLS" not in src and "VIVEK_BOT_LEVEL_TF_ALLOW" not in src, \
        "the bot's tables are read once, by the report's bot_cell()"
