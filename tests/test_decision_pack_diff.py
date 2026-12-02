"""scripts/decision_pack_diff.py -- the main-equivalent vs pack diff tool
(audit 2026-12-02 item 7; hc4-3 candidate tooling, owner approval required).

The load-bearing pin: the MAIN arm (every audit-2026-12-02 flag False) IS
today's behaviour. GOLDEN_MAIN below is the arm digest (every recorded
signal + every taken trade, 6 dp) of three committed fixture series, computed
by this script's ``arm_digest`` against the PRE-PACK engine (the branch's
HEAD tree, git archive'd to a scratch dir, 2026-12-02) -- so a flag-off path
that drifts from the old code fails here. Replay-heavy: marked slow.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decision_pack_diff as dpd  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "history" / "asx"
GOLDEN_SYMBOLS = ["ACW", "AKN", "CBA"]
GOLDEN_CAPS = {"max_total": 3, "max_sector": 1}
GOLDEN_MAIN = "3d9707a7dfd20e7bd0f9f7e0ad2eb148c8a64c8e2c9a0fb2b522ad53f9919c60"


def _golden_items():
    paths = sorted(FIX.glob("*.json"), key=lambda p: hashlib.sha1(p.stem.encode()).hexdigest())[:3]
    return [{"symbol": p.stem, "path": str(p), "name": p.stem, "sector": ""} for p in paths]


# ── fast ──────────────────────────────────────────────────────────────────────

def test_the_audit_flags_are_discovered_from_config_source():
    flags = dpd.discover_flags()
    for f in dpd.KNOWN_FLAGS:
        assert f in flags, f
    from scanner import config
    for f in flags:
        assert isinstance(getattr(config, f), bool), f


def test_flags_set_restores_config():
    from scanner import config
    before = {f: getattr(config, f) for f in dpd.KNOWN_FLAGS}
    with dpd.flags_set(dpd.arm_flags(False, list(dpd.KNOWN_FLAGS))):
        assert not any(getattr(config, f) for f in dpd.KNOWN_FLAGS)
    assert {f: getattr(config, f) for f in dpd.KNOWN_FLAGS} == before


def test_the_sample_is_hash_sorted_and_skips_splice_suspects(tmp_path):
    bars = [["2024-01-02", 1, 1, 1, 1, 10]]
    for sym, splice in (("AAA", False), ("BBB", True), ("CCC", False), ("DDD", False)):
        (tmp_path / f"{sym}.json").write_text(json.dumps(
            {"symbol": sym, "splice_suspect": splice, "bars": bars}), encoding="utf-8")
    sample, cov = dpd.select_sample(tmp_path, 2, universe={})
    assert cov["splice_suspect_skipped"] == 1 and cov["eligible"] == 3 and cov["sampled"] == 2
    want = sorted(["AAA", "CCC", "DDD"], key=lambda s: hashlib.sha1(s.encode()).hexdigest())[:2]
    assert [s["symbol"] for s in sample] == want
    assert dpd.select_sample(tmp_path, 2, universe={})[0] == sample   # deterministic


def test_the_sample_skips_names_outside_the_live_universe(tmp_path):
    # An ETF absent from the universe file (A200, EX20, VAP...) is never scanned
    # live, and with only its ticker as a name the bot's fund matcher misses it.
    bars = [["2024-01-02", 1, 1, 1, 1, 10]]
    for sym in ("AAA", "A200", "CCC"):
        (tmp_path / f"{sym}.json").write_text(json.dumps(
            {"symbol": sym, "bars": bars}), encoding="utf-8")
    uni = {"AAA": {"name": "Aaa Limited", "sector": "Materials"},
           "CCC": {"name": "Ccc Limited", "sector": "Energy"}}
    sample, cov = dpd.select_sample(tmp_path, None, universe=uni)
    assert sorted(s["symbol"] for s in sample) == ["AAA", "CCC"]
    assert cov["off_universe_skipped"] == 1 and cov["eligible"] == 2


def test_signal_delta_matches_by_symbol_bar_and_timeframe():
    p = {"trigger": "reclaim", "entry": 1.0, "stop": 0.9, "tp1": 1.2, "grade": "A"}
    main = {("X", "2024-01-02", "1W"): p, ("X", "2024-01-03", "1D"): p,
            ("Y", "2024-01-02", "3D"): p}
    pack = {("X", "2024-01-02", "1W"): {**p, "entry": 1.1},
            ("Y", "2024-01-02", "3D"): {**p, "stop": 0.8},
            ("Z", "2024-01-02", "1D"): {**p, "trigger": "break"}}
    d = dpd.signal_delta(main, pack)
    assert (d["removed"], d["added"], d["matched"]) == (1, 1, 2)
    assert d["changed_entry"] == 1 and d["changed_stop_or_tp1_only"] == 1
    assert d["by_cell"] == {"added 1D break": 1, "removed 1D reclaim": 1}


def test_trade_stats_shape():
    t = [{"realized_r": 1.0, "exit_reason": "target", "entry_date": "2024-01-02",
          "exit_date": "2024-01-12"},
         {"realized_r": -1.0, "exit_reason": "stop", "entry_date": "2024-01-02",
          "exit_date": "2024-01-04"}]
    st = dpd.trade_stats(t)
    assert st == {"n": 2, "win_rate": 0.5, "mean_r": 0.0, "total_r": 0.0,
                  "exits": {"stop": 1, "target": 1}, "avg_hold_days": 6.0}


# ── slow: the engine on real fixture series ───────────────────────────────────

@pytest.mark.slow
def test_the_flag_off_arm_is_the_pre_pack_engine():
    """Flags False reproduces the pre-pack code's signals and book exactly."""
    items = _golden_items()
    assert [i["symbol"] for i in items] == GOLDEN_SYMBOLS
    series, book = dpd.arm_in_process(items, dpd.arm_flags(False), GOLDEN_CAPS)
    assert dpd.arm_digest(series, book["taken"]) == GOLDEN_MAIN
    assert book["taken"], "the golden sample must take trades to mean anything"


@pytest.fixture(scope="module")
def diff_run():
    return dpd.run_diff(FIX, 3, workers=2)


@pytest.mark.slow
def test_the_spawned_main_arm_equals_the_engine_with_flags_off(diff_run):
    """The spawned MAIN arm == the same sample run in-process with flags False
    (config otherwise untouched); the PACK arm differs."""
    r = diff_run
    sample, _cov = dpd.select_sample(FIX, 3)
    assert [s["symbol"] for s in sample] == r["sample_symbols"]
    series, book = dpd.arm_in_process(sample, dpd.arm_flags(False), r["caps"])
    assert r["digest"]["main"] == dpd.arm_digest(series, book["taken"])
    assert r["digest"]["pack"] != r["digest"]["main"]


@pytest.mark.slow
def test_the_report_structure(diff_run, tmp_path):
    r = diff_run
    assert r["coverage"]["sampled"] == 3 and r["coverage"]["replayed"] == 3
    for arm in ("main", "pack"):
        sc = r["signals"][arm]
        assert set(sc["cells"]) == {"1W reclaim", "1W break", "3D reclaim", "1D break", "other"}
        assert sum(sc["cells"].values()) == sc["armed_plans"] == sum(sc["triggers"].values())
        st = r["trades"][arm]["stats"]
        assert {"n", "win_rate", "mean_r", "total_r", "exits", "avg_hold_days"} <= set(st)
    d = r["signals"]["delta"]
    assert d["matched"] + d["removed"] == r["signals"]["main"]["armed_plans"]
    assert d["matched"] + d["added"] == r["signals"]["pack"]["armed_plans"]
    lm = r["live_model"]
    assert lm["close_only"]["n"] == lm["intrabar"]["n"] == lm["replay_ohlc"]["n"] \
        == r["trades"]["pack"]["stats"]["n"]
    for k in ("ATR14", "RSI14", "EMA20"):
        assert set(r["indicators"][k]) == {"warmup", "mature"}
    assert r["holidays"]["sample_bar_dates_on_market_holidays"] == 0
    md = dpd.render_markdown(r)
    for head in ("## 1. Signals", "## 2. Trades", "## 3. The live mark model",
                 "## 4. Indicator seeding", "## 5. Bar-final clock", "## What this says"):
        assert head in md
    assert md.isascii()
    out = tmp_path / "DIFF.md"
    raw = tmp_path / "raw.json"
    # the CLI end to end on the same fixtures (in-process arms keep it quick)
    assert dpd.main(["--limit", "1", "--workers", "1", "--archive", str(FIX),
                     "--out", str(out), "--json", str(raw)]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Decision-pack diff")
    assert "digest" in json.loads(raw.read_text(encoding="utf-8"))


def test_the_holiday_text_is_read_from_the_data():
    """Section 5 never types a date: 'after the archive ends' only when the
    first listed closure IS after the last sample bar, and the 'next' dates
    come from MARKET_HOLIDAYS after the run date (review repair 2026-12-02)."""
    hol = {"2026-12-25": "x", "2026-12-28": "x", "2027-01-01": "x", "2027-01-26": "x"}
    assert dpd.upcoming_holidays(hol, "2026-12-02") == ["2026-12-25", "2026-12-28", "2027-01-01"]
    assert dpd.upcoming_holidays(hol, "2026-12-26") == ["2026-12-28", "2027-01-01", "2027-01-26"]
    assert dpd.upcoming_holidays(hol, "2028-01-01") == []
    base = {"first_listed_asx_holiday": "2026-12-25", "sample_bar_dates_on_market_holidays": 0,
            "dates": [], "bars_in_holiday_table_window": 40, "table_from": "2026-09-01",
            "table_through": "2027-12-31", "bars_on_fixed_closures_any_year": 0,
            "upcoming_asx_holidays": ["2026-12-25", "2026-12-28", "2027-01-01"]}
    before = dpd.holiday_sentence(base, "2026-11-30")
    assert "after the archive ends" in before and "no bars on closed days" in before
    assert "next listed: 2026-12-25, 2026-12-28, 2027-01-01" in before
    later = dict(base, sample_bar_dates_on_market_holidays=1, dates=["2026-12-25"],
                 upcoming_asx_holidays=["2027-01-26"])
    after = dpd.holiday_sentence(later, "2027-01-05")
    assert "after the archive ends" not in after and "inside the archive's span" in after
    assert "2026-12-25" in after and "no bars on closed days" not in after
    assert "next listed: 2027-01-26" in after and "28 Dec 2026" not in after
    assert "no listed closure ahead" in dpd.holiday_sentence(
        dict(base, upcoming_asx_holidays=[]), "2026-11-30")
    assert before.isascii() and after.isascii()
