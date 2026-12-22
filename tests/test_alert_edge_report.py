"""Sanity tests for scripts/alert_edge_report.py (edge-research batch, 2026-08-20).

A research script whose math is wrong produces confident nonsense, so every
number-producing function is verified against a small fixture computed by
hand. The report's prose is not tested; the arithmetic is.
"""
from __future__ import annotations

import importlib.util
import math
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "alert_edge_report", ROOT / "scripts" / "alert_edge_report.py")
aer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aer)


def test_signed_returns_flip_for_shorts_only():
    # A short alert followed by a -3% move WENT THE ALERT'S WAY: +3% edge.
    assert aer.signed(0.03, "long") == 0.03
    assert aer.signed(-0.03, "short") == 0.03
    assert aer.signed(0.03, "short") == -0.03
    assert aer.signed(None, "long") is None


def test_cohort_stats_by_hand():
    s = aer.cohort_stats([0.10, -0.05, 0.05, None])
    assert s["n"] == 3, "None never counts as an observation"
    assert abs(s["mean"] - (0.10 - 0.05 + 0.05) / 3) < 1e-12
    assert abs(s["median"] - 0.05) < 1e-12
    assert abs(s["win"] - 2 / 3) < 1e-12
    # population sd of [.1,-.05,.05] = sqrt(mean((x-mean)^2)); SE = sd/sqrt(3)
    m = s["mean"]
    sd = math.sqrt(sum((x - m) ** 2 for x in (0.10, -0.05, 0.05)) / 3)
    assert abs(s["se"] - sd / math.sqrt(3)) < 1e-12
    assert aer.cohort_stats([])["n"] == 0


def test_dedup_keeps_the_FIRST_alignment_only():
    rows = [
        {"market": "asx", "ticker": "BHP", "side": "long", "base_day": "2026-08-10", "v": 2},
        {"market": "asx", "ticker": "BHP", "side": "long", "base_day": "2026-08-08", "v": 1},
        {"market": "asx", "ticker": "BHP", "side": "short", "base_day": "2026-08-09", "v": 3},
        {"market": "nasdaq", "ticker": "BHP", "side": "long", "base_day": "2026-08-11", "v": 4},
    ]
    out = aer.dedup_first(rows)
    assert [x["v"] for x in out] == [1, 3, 4], \
        "earliest base_day wins per (market,ticker,side); other identities survive"


def test_forward_return_is_h_sessions_not_h_days():
    days = ["d1", "d2", "d3", "d4", "d5", "d6", "d7"]
    snaps = {d: {"prices": {"XYZ": 100.0 + i}} for i, d in enumerate(days)}
    r = aer.forward_return(days, snaps, "d1", "XYZ", 5)
    assert abs(r - (105.0 / 100.0 - 1)) < 1e-12, "5 sessions forward = index +5"
    assert aer.forward_return(days, snaps, "d3", "XYZ", 5) is None, \
        "right-censored: no session d3+5 yet"
    assert aer.forward_return(days, snaps, "d1", "MISSING", 5) is None
    snaps["d1"]["prices"]["ZERO"] = 0.0
    assert aer.forward_return(days, snaps, "d1", "ZERO", 5) is None, "a zero base is not a return"


def test_too_thin_buckets_are_labelled_not_reported_as_findings():
    line = aer.fmt(aer.cohort_stats([0.01] * (aer.MIN_N - 1)), "x")
    assert "TOO THIN" in line
    line = aer.fmt(aer.cohort_stats([0.01] * aer.MIN_N), "x")
    assert "TOO THIN" not in line


def test_roster_baseline_keeps_the_cohorts_disjoint(capsys):
    # A name that aligned on a day must not also count as that day's plain-A+
    # baseline — double-counting one bet on both sides of the comparison.
    entries = [{"market": "asx", "base_day": "2026-08-01", "ticker": "BHP",
                "side": "long", "fwd": {"5": 0.05}}]
    rosters = [{"market": "asx", "base_day": "2026-08-01", "ticker": "BHP",
                "side": "long", "fwd": {"5": 0.99}},
               {"market": "asx", "base_day": "2026-08-01", "ticker": "CBA",
                "side": "long", "fwd": {"5": 0.02}}]
    aer.roster_report(entries, rosters)
    out = capsys.readouterr().out
    roster_line = next(l for l in out.splitlines() if "roster A+ dedup" in l)
    assert "n=   1" in roster_line, f"BHP must be excluded from the baseline: {roster_line}"
    assert "+2.00%" in roster_line, "only CBA's return may enter"


def test_day_clustered_view_prints_in_the_ledger_report(capsys, monkeypatch):
    entries = []
    for day in ("2026-08-01", "2026-08-02"):
        for i in range(3):
            entries.append({"market": "asx", "base_day": day, "ticker": f"T{day}{i}",
                            "side": "long", "count": 2, "lenses": ["PHASEMAP", "VIVEK"],
                            "fwd": {"5": 0.01 * (i + 1), "10": None, "20": None, "1": None}})
    monkeypatch.setattr(aer, "load_sectors", lambda: {})
    aer.ledger_report(entries)
    out = capsys.readouterr().out
    assert "day-clustered means" in out
    line = next(l for l in out.splitlines() if "day-clustered means" in l and "n=" in l)
    assert "n=   2" in line, f"two base days -> two clustered observations: {line}"


def test_the_script_is_read_only_research():
    src = (ROOT / "scripts" / "alert_edge_report.py").read_text(encoding="utf-8")
    for verb in ("write_json", "os.replace", 'open(', ):
        pass  # open() is used read-only; assert no write modes instead
    assert '"w"' not in src and "'w'" not in src, "the report must never write a file"
    for p in (ROOT / "scanner").rglob("*.py"):
        assert "alert_edge_report" not in p.read_text(encoding="utf-8"), \
            f"the engine must not import the research script: {p}"


# ── REFINE200 (2026-10-14): exclusions, excess, sectors, the hc rule ─────────

def _r(day, market="asx", ticker="NGI", side="long", **kw):
    return {"market": market, "base_day": day, "ticker": ticker, "side": side,
            "fwd": {"5": 0.01}, **kw}


def test_weekend_copies_of_one_base_bar_are_excluded_and_counted():
    """#140: Sat/Sun stock rows were measured from Monday's close - the same
    bar as Monday's own row. One observation, counted once."""
    sat, sun, mon = _r("2026-10-10"), _r("2026-10-11"), _r("2026-10-12")
    kept, n = aer.clean([sat, sun, mon], prices={})
    assert kept == [mon] and n["weekend_duplicates"] == 2
    kept, n = aer.clean([sat, sun], prices={})
    assert kept == [sat] and n["weekend_duplicates"] == 1, "a weekend-only name keeps its first copy"
    other = _r("2026-10-11", ticker="XYZ")
    assert aer.clean([other, mon], prices={})[0] == [other, mon], "different names are never collapsed"
    crypto = [_r("2026-10-10", market="crypto"), _r("2026-10-11", market="crypto")]
    assert aer.clean(crypto, prices={})[0] == crypto, "crypto trades at the weekend"


def test_a_legacy_wrong_token_crypto_row_is_excluded_and_counted():
    jup = _r("2026-09-29", market="crypto", ticker="JUP", base_close=0.000327)
    ok = _r("2026-09-29", market="crypto", ticker="ETH", base_close=2400.0)
    new = _r("2026-10-13", market="crypto", ticker="JUP", base_close=0.000327, price_source="binance_vision")
    kept, n = aer.clean([jup, ok, new], prices={"JUP": 0.3354, "ETH": 2505.5})
    assert kept == [ok, new] and n["crypto_wrong_token"] == 1
    from scanner import config
    f = config.EDGE_CRYPTO_WRONG_TOKEN_FACTOR
    near = _r("2026-09-29", market="crypto", ticker="QNT", base_close=70.0)
    assert aer.clean([near], prices={"QNT": 70.0 * (f - 1)})[0] == [near], "a big real move is not a stranger"


def test_excess_is_the_move_beyond_the_market_in_the_called_direction():
    long_ = {"side": "long", "fwd": {"5": 0.05}, "bench": {"5": 0.02}}
    short = {"side": "short", "fwd": {"5": -0.05}, "bench": {"5": -0.01}}
    assert abs(aer.excess(long_, "5") - 0.03) < 1e-12
    assert abs(aer.excess(short, "5") - 0.04) < 1e-12, "a short that fell 4pp more than the index"
    assert aer.excess({"side": "long", "fwd": {"5": 0.05}}, "5") is None, "no benchmark -> no excess"


def test_sector_labels_fold_to_gics_for_analysis_only():
    assert aer.norm_sector("Financial Services") == "Financials"
    assert aer.norm_sector("Banks") == aer.norm_sector("Insurance") == "Financials"
    assert aer.norm_sector("Healthcare") == "Health Care"
    assert aer.norm_sector("Equity Real Estate Investment Trusts (REITs)") == "Real Estate"
    assert aer.norm_sector("Energy") == "Energy" and aer.norm_sector("") == "(no sector)"
    assert aer.sector_of({"market": "nasdaq", "ticker": "X", "sector": "Technology"}, {}) == \
        "Information Technology", "the row's own frozen sector wins"


def test_the_alias_table_never_reaches_the_bot():
    """#40 is analysis-only: the bot's per-sector cap keeps its own labels
    (overwriting a sector there is a trade change - REFINEMENTS #112)."""
    for p in (ROOT / "scanner").rglob("*.py"):
        if p.name == "config.py":
            continue
        text = p.read_text(encoding="utf-8")
        assert "EDGE_SECTOR_ALIASES" not in text and "EDGE_CRYPTO_WRONG_TOKEN_FACTOR" not in text, p


def test_legacy_roster_rows_are_split_by_the_rule_in_force_when_filed():
    assert aer.hc_rule_of({"base_day": "2026-09-10"}) == aer.HC_RULE_RETIRED
    assert aer.hc_rule_of({"base_day": "2026-09-19"}) == aer.HC_RULE_UNKNOWN
    assert aer.hc_rule_of({"base_day": "2026-10-01"}) == aer.HC_RULE_FOUR_CELL
    assert aer.hc_rule_of({"base_day": "2026-09-10", "hc_rule": "x"}) == "x", "a stamp always wins"


def test_a_name_counts_once_under_each_high_conviction_rule_it_was_filed_under(capsys):
    """Deduped across the rules, a name first filed under the old rule never
    reached the live rule's table: 344 of its 783 names were missing on
    2026-12-21, and at 5 and 10 sessions the comparison came out reversed."""
    rosters = [_r("2026-09-10", hiconv=False, fwd={"5": -0.04}),       # the retired rule's sighting
               _r("2026-10-01", hiconv=True, fwd={"5": 0.02}),         # its first under the live rule
               _r("2026-10-08", hiconv=False, fwd={"5": 0.50})]        # a re-fire under it
    aer.roster_report([], rosters)
    out = capsys.readouterr().out.splitlines()

    def block(rule):
        i = next(i for i, ln in enumerate(out) if ln.endswith(f"rule: {rule}"))
        return out[i + 1], out[i + 2]                                  # hiconv, not hiconv

    hc, other = block(aer.HC_RULE_FOUR_CELL)
    assert "n=   1" in hc and "+2.00%" in hc and other.endswith("n=0"), (hc, other)
    hc, other = block(aer.HC_RULE_RETIRED)
    assert hc.endswith("n=0") and "n=   1" in other and "-4.00%" in other, (hc, other)
    head = next(ln for ln in out if "roster A+ dedup" in ln)
    assert "n=   1" in head and "-4.00%" in head, "one name is still one row in the pooled line"


def test_the_legacy_four_cell_label_is_frozen_and_the_roster_stamps_the_live_rule():
    """hc4-3 (2026-12-22) dropped the 3D reclaim. Rows filed before a row
    carried its own rule keep the frozen four-cell label; new rows stamp the
    rule that judged them, so the report prints the two apart."""
    spec2 = importlib.util.spec_from_file_location("edge_rosters", ROOT / "scripts" / "edge_rosters.py")
    er = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(er)
    assert aer.HC_RULE_FOUR_CELL == "cells=1W:reclaim/break;3D:reclaim;1D:break grades=A+/A"
    assert er.hc_rule() == "cells=1W:reclaim/break;1D:break grades=A+/A"
    assert aer.hc_rule_of({"hc_rule": er.hc_rule(), "base_day": "2026-12-23"}) == er.hc_rule()
    assert aer.hc_rule_of({"base_day": "2026-10-01"}) == aer.HC_RULE_FOUR_CELL


def test_the_roster_reader_sees_shards_and_the_unmigrated_file_alike(tmp_path):
    import json
    spec2 = importlib.util.spec_from_file_location("edge_rosters", ROOT / "scripts" / "edge_rosters.py")
    er = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(er)
    path = tmp_path / "edge_rosters.json"
    rows = [dict(_r("2026-08-20"), key="a"), dict(_r("2026-09-02"), key="b")]
    path.write_text(json.dumps({"entries": rows}), encoding="utf-8")
    assert aer.load_rosters(str(path)) == rows
    led = er.load_ledger(str(path))
    er.write_ledger(led, str(path))
    assert aer.load_rosters(str(path)) == rows == er.load_ledger(str(path))["entries"]


def test_a_ledger_that_cannot_be_read_is_named_and_one_not_there_yet_is_not(tmp_path, capsys):
    """decision_pack.py reads both ledgers through this loader: a damaged file
    passed over in silence reads as a ledger with nothing in it."""
    import json
    path, shards = tmp_path / "edge_rosters.json", tmp_path / "edge_rosters"
    assert aer.load_rosters(str(path)) == []
    assert capsys.readouterr().out == "", "no file yet is not a fault"
    shards.mkdir()
    row = dict(_r("2026-10-12"), key="a")
    (shards / "2026-10.json").write_text(json.dumps({"entries": [row]}), encoding="utf-8")
    (shards / "2026-11.json").write_text('{"entries": [', encoding="utf-8")
    path.write_text('{"entries": [', encoding="utf-8")
    assert aer.load_rosters(str(path)) == [row], "the month that can be read still counts"
    named = capsys.readouterr().out.splitlines()
    assert len(named) == 2 and "2026-11.json" in named[0] and "edge_rosters.json" in named[1], named


def test_the_report_prints_its_exclusions_and_excess(tmp_path, monkeypatch, capsys):
    import json
    led = tmp_path / "ledger.json"
    led.write_text(json.dumps({"entries": [
        dict(_r("2026-10-12"), count=2, lenses=["PHASEMAP", "VIVEK"], fwd={"5": 0.05}, bench={"5": 0.01}),
        dict(_r("2026-10-11"), count=2, lenses=["PHASEMAP", "VIVEK"])]}), encoding="utf-8")
    monkeypatch.setattr(aer, "LEDGER", str(led))
    monkeypatch.setattr(aer, "ROSTERS", str(tmp_path / "none.json"))
    monkeypatch.setattr(aer, "load_sectors", lambda: {})
    assert aer.main([]) == 0
    out = capsys.readouterr().out
    assert "'weekend_duplicates': 1" in out
    line = next(l for l in out.splitlines() if "EXCESS vs index" in l)
    assert "n=   1" in line and "+4.00%" in line


# ── 2026-12-22: one row per ISO week, and the week-clustered SE ──────────────

def test_a_row_is_filed_under_the_iso_week_of_the_session_it_was_measured_from():
    assert aer.iso_week("2026-10-12") == "2026-W42"                    # a Monday
    assert aer.iso_week("2027-01-01") == "2026-W53", "the ISO year, not the calendar year"
    assert aer.iso_week("2027-01-04") == "2027-W01"
    assert aer.iso_week("garbage") is None and aer.iso_week(None) is None
    sat_stock = {"market": "asx", "base_day": "2026-10-10"}
    sat_coin = {"market": "crypto", "base_day": "2026-10-10"}
    assert aer.week_of(sat_stock) == "2026-W42", "a weekend stock row was measured from Monday's close"
    assert aer.week_of(sat_coin) == "2026-W41", "crypto trades at the weekend"


def test_the_week_clustered_se_by_hand():
    """Clusters [+10%, +6%], [-2%], [-6%]: n 4, mean +2%. Each cluster's summed
    deviations from the mean: +0.12, -0.04, -0.08. SE = sqrt(3/2 * (0.12^2 +
    0.04^2 + 0.08^2)) / 4 = 4.58pp, against 3.16pp counting the four rows as
    independent draws."""
    groups = [[0.10, 0.06], [-0.02], [-0.06]]
    want = math.sqrt(3 / 2 * (0.12 ** 2 + 0.04 ** 2 + 0.08 ** 2)) / 4
    assert abs(want - 0.0458258) < 1e-6
    assert abs(aer.clustered_se(groups) - want) < 1e-12
    by_rows = aer.cohort_stats([v for g in groups for v in g])["se"]
    assert abs(by_rows - 0.0316228) < 1e-6 and aer.clustered_se(groups) > by_rows
    # None is not an observation and an empty cluster is not a cluster
    assert abs(aer.clustered_se([[0.10, None, 0.06], [], [-0.02], [None], [-0.06]]) - want) < 1e-12


def test_one_row_per_week_gives_the_textbook_se_and_one_week_gives_none():
    vals = [0.10, -0.05, 0.05]
    m = sum(vals) / 3
    textbook = math.sqrt(sum((v - m) ** 2 for v in vals) / 2) / math.sqrt(3)     # sample SD / sqrt(n)
    assert abs(aer.clustered_se([[v] for v in vals]) - textbook) < 1e-12
    assert math.isnan(aer.clustered_se([[0.10, 0.06, -0.02]])), "one week is one draw: no SE"
    assert math.isnan(aer.clustered_se([]))


def _w(day, ticker, fwd5, bench5=None, market="asx", **kw):
    row = {"market": market, "base_day": day, "ticker": ticker, "side": "long", "fwd": {"5": fwd5}, **kw}
    if bench5 is not None:
        row["bench"] = {"5": bench5}
    return row


# W42: A +10% (index +2%), B +6% (no index). W43: A again (a re-fire), C -2%
# (index +1%). W44: D -6% (index -1%), E not matured yet.
WEEK_ROWS = [_w("2026-10-12", "A", 0.10, 0.02), _w("2026-10-13", "B", 0.06),
             _w("2026-10-19", "A", 0.50, 0.00), _w("2026-10-20", "C", -0.02, 0.01),
             _w("2026-10-27", "D", -0.06, -0.01), _w("2026-10-28", "E", None)]


def test_the_weekly_cut_is_the_headline_rows_filed_by_week():
    cut = aer.weekly(WEEK_ROWS, "5")
    head = aer.cohort_stats([e["fwd"]["5"] for e in aer.dedup_first(
        [e for e in WEEK_ROWS if e["fwd"]["5"] is not None])])
    assert cut["all"]["n"] == head["n"] == 4, "A's re-fire and the unmatured E are not rows"
    assert abs(cut["all"]["mean"] - head["mean"]) < 1e-12 and abs(cut["all"]["se"] - head["se"]) < 1e-12
    assert [wk for wk, _, _ in cut["by_week"]] == ["2026-W42", "2026-W43", "2026-W44"]
    assert [s["n"] for _, s, _ in cut["by_week"]] == [2, 1, 1]
    assert sum(s["n"] for _, s, _ in cut["by_week"]) == head["n"], "the weeks sum to the headline"
    assert abs(cut["by_week"][0][1]["mean"] - 0.08) < 1e-12
    # the same clusters as the by-hand test above
    assert cut["all"]["weeks"] == 3
    assert abs(cut["all"]["se_week"] - math.sqrt(3 / 2 * (0.12 ** 2 + 0.04 ** 2 + 0.08 ** 2)) / 4) < 1e-12


def test_the_weekly_cut_carries_the_move_beyond_the_index_with_its_own_n():
    cut = aer.weekly(WEEK_ROWS, "5")
    ex = [(x["n"], round(x["mean"], 6)) for _, _, x in cut["by_week"]]
    assert ex == [(1, 0.08), (1, -0.03), (1, -0.05)], "B carries no benchmark: W42's excess is A alone"
    assert cut["excess"]["n"] == 3 and abs(cut["excess"]["mean"]) < 1e-12 and cut["excess"]["weeks"] == 3
    textbook = math.sqrt((0.08 ** 2 + 0.03 ** 2 + 0.05 ** 2) / 2) / math.sqrt(3)
    assert abs(cut["excess"]["se_week"] - textbook) < 1e-12


def test_week_stats_of_nothing_is_an_empty_cohort():
    assert aer.week_stats([], lambda e: 1.0) == {"n": 0}
    assert aer.weekly([], "5") == {"all": {"n": 0}, "excess": {"n": 0}, "by_week": []}


def test_the_weekly_table_prints_one_row_per_week_and_both_ses(capsys):
    aer.weekly_report([], WEEK_ROWS)
    out = capsys.readouterr().out.splitlines()
    i = next(i for i, ln in enumerate(out) if ln.startswith("-- roster A+ longs"))
    block = out[i:next(j for j in range(i + 1, len(out)) if out[j].startswith("-- "))]
    row = {ln.split()[0]: ln.split() for ln in block if ln.startswith("  2026-W")}
    assert list(row) == ["2026-W42", "2026-W43", "2026-W44"], "one row per ISO week, in order"
    assert row["2026-W42"][1:4] == ["2*", "+8.00%", "+8.00%*"], \
        "n, mean, vs idx - each starred while it stands on under MIN_N rows"
    assert row["2026-W43"][1:4] == ["1*", "-2.00%", "-3.00%*"]
    foot = {ln[2:15].strip(): ln.split() for ln in block}
    assert foot["all weeks"][2:5] == ["4*", "+2.00%", "+0.00%*"]
    assert foot["SE, by rows"][3:5] == ["3.16pp", "3.30pp"]
    assert foot["SE, by weeks"][3:5] == ["4.58pp", "4.04pp"]
    assert foot["weeks"][1:3] == ["3", "3"] and foot["rows vs idx"][3] == "3"
    assert any(ln.startswith("-- aligned longs: nothing matured yet") for ln in out)
    assert any(ln.startswith("-- bot setups: nothing matured yet") for ln in out), \
        "no row here carries its plans, so the bot-setup table has nothing to show"


# ── 2026-12-22: the bot's own setups ─────────────────────────────────────────

@pytest.fixture
def hc43(monkeypatch):
    """The bot's tables as cycle hc4-3 set them, held still for these fixtures
    so the next cycle's config edit does not move them. The cut itself reads
    config at call time (test_the_cut_follows_the_bots_tables_when_they_move)."""
    from scanner import config
    monkeypatch.setattr(config, "VIVEK_BOT_ENTRY_CELLS", {"1W": ("reclaim", "break"), "1D": ("break",)})
    monkeypatch.setattr(config, "VIVEK_BOT_LEVEL_TF_ALLOW", ("weekly", "3d"))
    monkeypatch.setattr(config, "VIVEK_BOT_CYCLE_TAG", "hc4-3")


def _setup(armed, level, day="2026-12-22", ticker="BHP", fwd5=0.01, **kw):
    return dict(_w(day, ticker, fwd5), armed_plans=armed, level_tf=level, **kw)


def test_the_bot_cell_is_read_off_the_frozen_facts_in_the_bots_own_walk(hc43):
    assert aer.bot_cell_names() == ["1W reclaim", "1W break", "1D break"]
    assert aer.bot_cell(_setup({"1W": "reclaim"}, "weekly")) == "1W reclaim"
    assert aer.bot_cell(_setup({"1W": "break", "1D": "break"}, "3d")) == "1W break", "1W is walked first"
    assert aer.bot_cell(_setup({"1W": "retest", "1D": "break"}, "weekly")) == "1D break", \
        "a weekly retest is in no cell: the walk falls through to the daily plan"
    assert aer.bot_cell(_setup({"3D": "reclaim"}, "3d")) == "", "hc4-3 dropped the 3D reclaim"
    assert aer.bot_cell(_setup({"1D": "reclaim"}, "weekly")) == ""
    assert aer.bot_cell(_setup({}, "weekly")) == "", "nothing armed is a known no, not a cannot-tell"
    assert aer.bot_cell(_setup({"1W": "reclaim"}, "h4")) == "", "the level gate: weekly and 3d only"
    assert aer.bot_cell(_setup({"1W": "reclaim"}, " Weekly ")) == "1W reclaim", "normalised as the gate does"


def test_a_row_without_its_facts_cannot_tell_and_is_never_guessed(hc43):
    assert aer.bot_cell({"market": "asx", "hiconv": True}) is None, "the tag alone names no cell"
    assert aer.bot_cell(_setup(None, "weekly")) is None, "the scan row carried no plans"
    assert aer.bot_cell(_setup({"1W": "reclaim"}, None)) is None, "no level: the gate cannot be read"
    assert aer.bot_cell(_setup({"1W": "reclaim"}, "")) is None


def test_the_cut_follows_the_bots_tables_when_they_move(hc43, monkeypatch):
    """Read from config at call time: a cell added or a gate lifted next cycle
    moves the cut without an edit here."""
    from scanner import config
    row3d, rowh4 = _setup({"3D": "reclaim"}, "3d"), _setup({"1W": "reclaim"}, "h4")
    monkeypatch.setattr(config, "VIVEK_BOT_ENTRY_CELLS",
                        {"1W": ("reclaim", "break"), "3D": ("reclaim",), "1D": ("break",)})
    assert aer.bot_cell(row3d) == "3D reclaim"
    assert aer.bot_cell_names() == ["1W reclaim", "1W break", "3D reclaim", "1D break"]
    monkeypatch.setattr(config, "VIVEK_BOT_LEVEL_TF_ALLOW", ())
    assert aer.bot_levels() == () and aer.bot_cell(rowh4) == "1W reclaim", "an empty gate allows every level"
    assert aer.bot_cell(_setup({"1W": "reclaim"}, None)) == "1W reclaim", "and then no level is needed"


SETUP_ROWS = [
    _setup({"1W": "reclaim"}, "weekly", ticker="INCELL", fwd5=0.04, bench={"5": 0.01}),
    _setup({"1W": "retest"}, "weekly", ticker="RETEST", fwd5=-0.02),
    _setup({"1W": "reclaim"}, "weekly", ticker="FUND", fwd5=0.30, is_product=True),
    _setup({"1D": "break"}, "h4", ticker="H4", fwd5=-0.06),
    dict(_w("2026-10-01", "OLD", 0.90), hiconv=True),                      # filed before the facts
    dict(_setup({"1W": "reclaim"}, "weekly", ticker="SHORT", fwd5=-0.50), side="short"),
]


def test_the_setups_split_leaves_products_out_and_counts_the_rows_that_cannot_tell(hc43):
    s = aer.bot_setups(SETUP_ROWS)
    assert [e["ticker"] for e in s["in"]["1W reclaim"]] == ["INCELL"]
    assert s["in"]["1W break"] == [] and s["in"]["1D break"] == []
    assert sorted(e["ticker"] for e in s["other"]) == ["FUND", "H4", "RETEST"], \
        "a product in a cell is not a bot setup; nor is a cell on a level the gate refuses"
    assert [e["ticker"] for e in s["blind"]] == ["OLD"]
    assert not any(e["ticker"] == "SHORT" for g in (*s["in"].values(), s["other"], s["blind"]) for e in g), \
        "long only"


def test_the_setup_report_says_what_a_row_can_tell_before_any_number(hc43, capsys):
    aer.setup_report(SETUP_ROWS)
    out = capsys.readouterr().out
    assert "BOT SETUPS (hc4-3)" in out and "cells: 1W reclaim, 1W break, 1D break; level: weekly/3d" in out
    assert "the alignment ledger carries no timeframe, entry" in out
    assert "4 of 5 long rows do" in out and "(from 2026-12-22), 1 do not and are left out" in out
    assert "A+ only (the bot also takes A)" in out and "closing scan" in out
    assert "is a BACKLOG" in out, "the first week that can tell is not a week of fresh setups"
    flat = " ".join(out.split())
    assert "is never a bot setup: it counts with the other A+ longs" in flat, \
        "a product is not dropped: it sits in the line the setups are compared with"
    assert "every row is cut by these, whatever cells were live on the day it was filed" in flat, \
        "an older row is judged by the current cells, not the ones in force that day"
    assert "Weeks from before these cells were chosen are a look back at them, not a forward test" in flat
    lines = out.splitlines()
    i = lines.index("-- 5-session --")
    cut, cell = lines[i + 1], lines[i + 2]
    assert cut.startswith("  in a bot cell ") and "n=   1" in cut and "+4.00%" in cut
    assert cell.strip().startswith("1W reclaim") and "n=   1" in cell
    other = next(ln for ln in lines[i:] if ln.startswith("  other A+ longs  "))
    assert "n=   3" in other and "+7.33%" in other, "(-2% + 30% - 6%) / 3: the product and the h4 row sit here"
    j = next(k for k in range(i, len(lines)) if lines[k].startswith("  in a bot cell vs index"))
    assert "n=   1" in lines[j] and "+3.00%" in lines[j]
    assert lines[j + 1].strip().startswith("1W reclaim") and "+3.00%" in lines[j + 1], \
        "each cell beyond the index too: the weekly reclaim is the line the replay is checked against"
    assert lines[j + 2].strip() == "1W break               : n=0"
    assert sum(ln.startswith("  other A+ longs") for ln in lines[i:]) == 2, "raw, then beyond the index"
    assert out.isascii()


def test_a_ledger_whose_rows_cannot_tell_says_so_instead_of_printing_a_cut(hc43, capsys):
    """The committed ledger on 22 Dec 2026: not one row carried its plans."""
    aer.setup_report([dict(_w("2026-10-01", "OLD", 0.90), hiconv=True)])
    out = capsys.readouterr().out
    assert "none of the 1 long rows does yet" in out and "nothing to cut" in out
    assert "High-conviction tag by rule" in out, "the nearest cut is named"
    assert "-session --" not in out, "no numbers are printed for a cut that has no rows"


def test_a_setup_line_carries_the_week_clustered_se_beside_the_row_count_one(hc43, capsys):
    rows = [_setup({"1W": "reclaim"}, "weekly", day=d, ticker=t, fwd5=v)
            for d, t, v in (("2026-10-12", "A", 0.10), ("2026-10-13", "B", 0.06),
                            ("2026-10-20", "C", -0.02), ("2026-10-27", "D", -0.06))]
    aer.setup_report(rows)
    line = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("  in a bot cell  "))
    assert "(SE 3.16pp)" in line and "[SE by week 4.58pp, 3 weeks]" in line


def test_the_three_long_cohorts_keep_the_baseline_disjoint_and_the_setups_whole(hc43):
    aligned = [_w("2026-12-22", "INCELL", 0.04), dict(_w("2026-12-22", "X", 0.01), side="short")]
    c = aer.long_cohorts(aligned, SETUP_ROWS)
    assert [e["ticker"] for e in c["aligned_long"]] == ["INCELL"]
    assert "INCELL" not in [e["ticker"] for e in c["baseline_aplus_long"]], \
        "the baseline drops that day's aligned names, as the roster report does"
    assert [e["ticker"] for e in c["bot_setups"]] == ["INCELL"], \
        "the bot takes a setup aligned or not: the cut keeps it"
    assert all(e["side"] == "long" for rows in c.values() for e in rows)


def test_main_prints_both_new_cuts(hc43, tmp_path, monkeypatch, capsys):
    import json
    led = tmp_path / "ledger.json"
    led.write_text(json.dumps({"entries": [dict(_w("2026-10-12", "A", 0.05), count=2,
                                                lenses=["PHASEMAP", "VIVEK"])]}), encoding="utf-8")
    ros = tmp_path / "rosters.json"
    ros.write_text(json.dumps({"entries": [dict(r, key=r["ticker"]) for r in SETUP_ROWS]}), encoding="utf-8")
    monkeypatch.setattr(aer, "LEDGER", str(led))
    monkeypatch.setattr(aer, "ROSTERS", str(ros))
    monkeypatch.setattr(aer, "load_sectors", lambda: {})
    assert aer.main([]) == 0
    out = capsys.readouterr().out
    assert out.index("ROSTER BASELINE") < out.index("BOT SETUPS (") < out.index("BY ISO WEEK ("), \
        "the setup cut says 'above' of the High-conviction split: it must follow it"
    assert "-- bot setups --" in out and out.isascii()


def test_the_report_stays_standard_library_only_at_every_depth():
    """decision_pack.py imports this module on a runner with no packages."""
    from tests.test_bare_python_jobs import third_party_imports
    assert third_party_imports(ROOT / "scripts" / "alert_edge_report.py") == []


def test_a_single_row_prints_no_se_rather_than_a_nan():
    """The per-cell lines start life with one or two rows each."""
    line = aer.fmt(aer.cohort_stats([0.04]), "x")
    assert "(SE n/a)" in line and "nan" not in line
    # two rows read as before: population SD 1pp, over sqrt(2)
    assert "(SE 0.71pp)" in aer.fmt(aer.cohort_stats([0.04, 0.02]), "x")
