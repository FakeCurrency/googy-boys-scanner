"""The two halves of the list (scanner/replay_halves.py, 22 Dec 2026): the
second look at a replay that drew every name, so has no second sample."""

from __future__ import annotations

import numpy as np
import pytest

from scanner import config, replay_halves as rh, replay_replicate as rr
from scanner import vivek_parity as vp
from tests.test_decision_replay import W1R, _series

NAMES = [f"N{i:02d}" for i in range(36)]
CAPS = {"max_total": 60, "max_sector": 6}
PINNED = {("asx", "BHP"): "B", ("asx", "CBA"): "A", ("asx", "CSL"): "B", ("nasdaq", "AAPL"): "B",
          ("nasdaq", "MSFT"): "B", ("nasdaq", "CSL"): "A", ("crypto", "BTC"): "B"}
CHECKS = {"overall": {"delta": 0.2, "baseline": 0.1, "variant": 0.3}}


# -- the split ----------------------------------------------------------------

def test_a_name_never_changes_its_half():
    """Pinned by hand: moving one of these moves every name's half, and a later
    run could no longer be laid beside an earlier one."""
    got = {k: rh.half_of(*k) for k in (("asx", "BHP"), ("asx", "CBA"), ("asx", "CSL"), ("nasdaq", "AAPL"),
                                       ("nasdaq", "MSFT"), ("nasdaq", "CSL"), ("crypto", "BTC"))}
    assert got == PINNED
    assert rh.half_of("asx", "bhp") == rh.half_of("asx", "BHP")


def test_the_halves_share_no_name_miss_none_and_do_not_move_with_the_list():
    ss = [_series(f"T{i:03d}", mk, n=5) for mk in ("asx", "nasdaq") for i in range(200)]
    halves = rh.split_halves(ss)
    a, b = ({(s.market, s.symbol) for s in halves[h]} for h in rh.HALVES)
    assert not a & b and a | b == {(s.market, s.symbol) for s in ss} and len(halves["A"]) + len(halves["B"]) == 400
    assert 160 <= len(a) <= 240, "about even"
    fewer = rh.split_halves(ss[::3] + [_series("NEW", "asx", n=5)])
    for h, whole in (("A", a), ("B", b)):
        assert {(s.market, s.symbol) for s in fewer[h]} - {("asx", "NEW")} <= whole


@pytest.mark.parametrize("caps, want", [
    ((60, 6), (30, 3)), ((15, 1), (8, 1)), ((7, 5), (4, 3)), ((3, 1), (3, 1)), ((60, 0), (30, 0))])
def test_half_the_caps_in_whole_slots_never_under_the_floors(caps, want):
    assert config.VIVEK_PARITY_SLOT_SCALE_MIN == 3
    got = rh.half_caps({"max_total": caps[0], "max_sector": caps[1]})
    assert (got["max_total"], got["max_sector"]) == want
    assert all(isinstance(v, int) for v in got.values())


# -- the check ----------------------------------------------------------------

def _market(mk: str, late_gain) -> list:
    """Names that lie flat past the 28-day stop, then on day 35 run through all
    three targets (``late_gain``) or drop through the stop: holding 42 days
    helps exactly the names that run."""
    out = []
    for i, sym in enumerate(NAMES):
        j = 2 + 2 * i                                # one entry every second day
        s = _series(sym, mk, signals=[(j, W1R, "A+", "weekly")])
        k = j + 35
        if late_gain(rh.half_of(mk, sym)):
            s.h[k:], s.c[k:] = 140.0, 135.0
        else:
            s.l[k:], s.c[k:] = 90.0, 92.0
        out.append(s)
    return out


def _run(monkeypatch, late_gain):
    grid = {r.name: r for r in vp.variant_grid()}
    monkeypatch.setattr(vp, "variant_grid", lambda: [grid["V1_hold_42d"], grid["V4_break_only"]])
    series = _market("asx", late_gain) + _market("nasdaq", late_gain)
    base = vp.run_book(series, **CAPS)["taken"]
    results = {n: {"delta": n, "verdict": vp.variant_passes(base, vp.run_book(series, grid[n], **CAPS)["taken"])}
               for n in ("V1_hold_42d", "V4_break_only")}
    cov = {mk: {"symbols": len(NAMES), "universe": len(NAMES)} for mk in ("asx", "nasdaq")}
    return rh.check_halves(series, cov, CAPS, results), results


def test_a_gain_in_both_halves_reads_both_and_may_be_the_best(monkeypatch):
    block, res = _run(monkeypatch, lambda half: True)
    v = res["V1_hold_42d"]["verdict"]
    assert (v["pass"], v["halves_passed"], v["label"]) == (True, 2, "PASS (both halves)")
    assert block["variants"]["V1_hold_42d"]["label"] == v["label"]
    assert vp.best_variant(res)["name"] == "V1_hold_42d"
    # each half's variant is scored against that half's own live rules
    own = {h: block["baseline"][h]["r_per_slot_month"] for h in rh.HALVES}
    assert own["A"] != own["B"]
    assert {h: block["variants"]["V1_hold_42d"][h]["checks"]["overall"]["baseline"] for h in rh.HALVES} == own
    # only a variant that passed on the whole list is run again, and a fail stays a fail
    assert list(block["variants"]) == ["V1_hold_42d"] == block["passing"]
    assert "halves_passed" not in res["V4_break_only"]["verdict"]
    assert rr.verdict_label(res["V4_break_only"]["verdict"]) == "fail"


def test_a_gain_one_half_made_alone_reads_one_half_only_and_cannot_be_the_best(monkeypatch):
    block, res = _run(monkeypatch, lambda half: half == "A")
    v = res["V1_hold_42d"]["verdict"]
    assert (v["pass"], v["halves_passed"], v["label"]) == (True, 1, "PASS (one half only)")
    rec = block["variants"]["V1_hold_42d"]
    assert (rec["A"]["pass"], rec["B"]["pass"]) == (True, False)
    best = vp.best_variant(res)
    assert best["name"] is None and "both halves of the list" in best["reason"]


def test_each_half_is_its_own_book_at_half_the_caps(monkeypatch):
    calls, real = [], vp.run_book

    def spy(series, rules=None, **kw):
        calls.append(({s.symbol for s in series if s.market == "asx"}, rules.name if rules else None, kw))
        return real(series, rules, **kw)
    grid = {r.name: r for r in vp.variant_grid()}
    monkeypatch.setattr(vp, "variant_grid", lambda: [grid["V1_hold_42d"]])
    monkeypatch.setattr(vp, "run_book", spy)
    ss = _market("asx", lambda half: True) + _market("nasdaq", lambda half: True)
    res = {"V1_hold_42d": {"verdict": {"pass": True, "checks": CHECKS}}}
    block = rh.check_halves(ss, {"asx": {"symbols": 36, "universe": 36}}, CAPS, res)
    names = {h: {s.symbol for s in half if s.market == "asx"} for h, half in rh.split_halves(ss).items()}
    assert [c[0] for c in calls] == [names["A"], names["B"], names["A"], names["B"]]
    assert all(c[2] == {"max_total": 30, "max_sector": 3} for c in calls)
    assert block["caps"] == {"max_total": 30, "max_sector": 3} and block["whole_caps"] == CAPS
    # and the live rules' own figures are that half's trades, by market too
    for h in rh.HALVES:
        b = block["baseline"][h]
        taken = [t for t in real(rh.split_halves(ss)[h], max_total=30, max_sector=3)["taken"]]
        assert b["taken"] == len(taken) > 0 and b["names"] == len(rh.split_halves(ss)[h])
        assert b["expectancy_r_house"] == pytest.approx(np.mean([t["realized_r_house"] for t in taken]), abs=1e-3)
        assert b["r_per_slot_month_house"] == vp._slot_month_stats(taken, "realized_r_house")[1]
        assert 0.0 <= b["p_value"] <= 1.0 and b["random_mean_r"] is not None
        assert sum(m["taken"] for m in b["by_market"].values()) == b["taken"]


def test_a_run_that_only_drew_a_sample_is_left_to_its_second_sample(monkeypatch):
    monkeypatch.setattr(vp, "run_book", lambda *a, **k: pytest.fail("a sampled run needs no halves"))
    res = {"V7_no_asx": {"verdict": {"pass": True, "checks": CHECKS}}}
    for cov in ({"asx": {"symbols": 300, "universe": 1707}, "crypto": {"symbols": 200, "universe": 200}},
                {"asx": {"symbols": 0, "universe": 0}}, {}):
        block = rh.check_halves([], cov, CAPS, res)
        assert block["ran"] is False and "drew a sample" in block["reason"]
    assert "halves_passed" not in res["V7_no_asx"]["verdict"]
    assert rr.verdict_label(res["V7_no_asx"]["verdict"]) == "PASS", "the words a sampled run uses do not move"


def test_the_wording_and_who_may_be_best():
    say = {n: rr.verdict_label({"pass": True, "halves_passed": n}) for n in (2, 1, 0)}
    assert say == {2: "PASS (both halves)", 1: "PASS (one half only)", 0: "PASS (neither half)"}
    assert rr.verdict_label({"pass": False, "halves_passed": 2}) == "fail"
    assert [rr.verdict_label({"pass": True, "replicated": x}) for x in (None, True, False)] == [
        "PASS", "PASS (replicated)", "PASS (not replicated)"]
    for n, best in ((2, "V1_hold_off"), (1, None), (0, None)):
        got = vp.best_variant({"V1_hold_off": {"verdict": {"pass": True, "halves_passed": n, "checks": CHECKS}}})
        assert got["name"] == best


def test_the_report_leads_with_the_live_rules_on_the_whole_list_and_each_half(monkeypatch):
    ss = {mk: _market(mk, lambda half: True) for mk in ("asx", "nasdaq")}
    grid = {r.name: r for r in vp.variant_grid()}
    monkeypatch.setattr(vp, "variant_grid", lambda: [grid["V1_hold_42d"]])
    loaded = {mk: (s, {"symbols": 36, "universe": 36, "sampled_symbols": NAMES}) for mk, s in ss.items()}
    rep = vp.run_parity(["asx", "nasdaq"], None, "5y", loaded=loaded, halves=True)
    assert rep["best_variant"]["name"] == "V1_hold_42d" and rh.CAVEAT in rep["caveats"]
    md = vp.summary_markdown(rep)
    assert md.isascii()
    assert md.index("### Are the live rules any good?") < md.index("### Overall (book)")
    b, port = rep["halves"]["baseline"], rep["baseline"]["portfolio"]
    assert f"| whole list | 72 | {port['taken']} | " in md
    for h in rh.HALVES:
        want = vp._fmt_r(b[h]["expectancy_r"]), vp._fmt_r(b[h]["expectancy_r_house"])
        assert f"| half {h} | {b[h]['names']} | {b[h]['taken']} | {want[0]} ({want[1]}) | " in md
        assert f"| half {h}, asx | " in md and f"| half {h}, nasdaq | " in md
    assert "- make money (average R above zero)? Whole list: no. Halves: neither half." in md
    assert "- beat random days by more than luck (a better average, and both Ps at or under 0.10)? " in md
    assert " | P | P by month |" in md and "read the larger" in md
    assert "| V1_hold_42d | PASS (both halves) | " in md
    # not asked for: the report, and its text, are what they always were
    plain = vp.run_parity(["asx", "nasdaq"], None, "5y", loaded=loaded)
    assert "halves" not in plain and "Are the live rules any good" not in vp.summary_markdown(plain)
    assert plain["variants"]["V1_hold_42d"]["verdict"]["pass"] is True
    assert rr.verdict_label(plain["variants"]["V1_hold_42d"]["verdict"]) == "PASS"


# -- the plain words ----------------------------------------------------------

def _words(whole: tuple, a: tuple, b: tuple, markets=("asx", "nasdaq"), variants=None, band=None) -> str:
    """The printed section for (average R, random days' R, P, P by month) on the
    whole list and on each half; a row of three uses its P for both."""
    whole, a, b = (v if len(v) == 4 else (*v, v[2]) for v in (whole, a, b))

    def row(v):
        return {"names": 10, "taken": 5, "expectancy_r": v[0], "expectancy_r_house": v[0],
                "r_per_slot_month": v[0], "r_per_slot_month_house": v[0],
                "random_mean_r": v[1], "random_mean_r_house": v[1], "p_value": v[2],
                "p_by_month": v[3], "by_market": {}}
    return "\n".join(rh.halves_lines({
        "coverage": {mk: {} for mk in markets},
        "baseline": {"portfolio": {"taken": 10, "r_per_slot_month": 0.0, "r_per_slot_month_house": 0.0,
                                   "portfolio": {"expectancy_r": whole[0], "expectancy_r_house": whole[0]}},
                     **({"stats": {"bootstrap": {"r_per_slot_month": dict(zip(("p5", "p95"), band))}}} if band else {})},
        "versus": {"random_timing": {"draws_per_trade": 20, "overall": {
            "p_value": whole[2], "p_by_month": whole[3],
            "random": {"mean_r": whole[1], "mean_r_house": whole[1]}}}},
        "halves": {"ran": True, "whole_caps": CAPS, "caps": rh.half_caps(CAPS), "variants": variants or {},
                   "baseline": {"A": row(a), "B": row(b)}}}))


def test_money_made_that_could_be_none_says_so():
    """23 Dec 2026: +0.03R a trade read as a plain "yes" while its band ran under zero."""
    good, bad = (0.05, 0.01, 0.0), (-0.05, 0.01, 1.0)
    got = _words(good, good, good, band=(-0.01, 0.04))
    assert ("Whole list: yes (but it could be none: the 90% band of its R/slot-month is -0.010..+0.040). "
            "Halves: both halves.") in got
    assert "could be none" not in _words(good, good, good, band=(0.01, 0.04))
    assert "could be none" not in _words(bad, bad, bad, band=(-0.09, 0.04))
    assert "could be none" not in _words(good, good, good)


def test_a_better_average_alone_is_not_called_better_than_random():
    """Half B's average beats its random days, but 7 of the 20 random books did
    as well: that is a coin toss and the words may not call it an edge."""
    assert config.VIVEK_PARITY_HALVES_MAX_P == 0.10
    got = _words((0.05, 0.01, 0.10), (0.08, 0.01, 0.05), (0.02, 0.01, 0.35))
    assert "- make money (average R above zero)? Whole list: yes. Halves: both halves." in got
    assert "0.10)? Whole list: yes. Halves: half A only." in got
    assert "share of the 20 random books" in got
    # losing less than random days is not a win by luck either way: both must hold
    got = _words((-0.05, -0.20, 0.0), (-0.05, -0.20, 0.0), (0.01, 0.02, 0.0))
    assert "zero)? Whole list: no. Halves: half B only." in got
    assert "0.10)? Whole list: yes. Halves: half A only." in got
    got = _words((None, None, None), (None, None, None), (0.3, None, None))      # a half with no trade
    assert "zero)? Whole list: no. Halves: half B only." in got and "0.10)? Whole list: no. Halves: neither half." in got


def test_trades_that_only_won_together_are_not_called_better_than_random():
    """22 Dec 2026, the first run over every name: no random book did as well as
    the live rules (P 0.00), but with whole months moved together the gain was gone
    1 time in 5 (0.21). The words follow the larger figure, whichever it is."""
    got = _words((0.032, 0.006, 0.0, 0.21), (0.06, 0.01, 0.0, 0.10), (0.04, 0.0, 0.15, 0.0))
    assert "0.10)? Whole list: no. Halves: half A only." in got
    assert "| +0.006 (+0.006) | 0.00 | 0.21 |" in got
    # a run that cannot resample months (one month of trades) has not shown it either
    got = _words((0.3, 0.0, 0.0, None), (0.3, 0.0, 0.0, None), (0.3, 0.0, 0.0, 0.0))
    assert "0.10)? Whole list: no. Halves: half B only." in got and "| 0.00 | - |" in got


def test_a_half_that_took_no_trade_prints_no_average():
    row = rh._row([], None)
    assert row["taken"] == 0 and {v for k, v in row.items() if k != "taken"} == {None}


def test_a_run_of_one_market_says_no_variant_could_have_passed():
    """The pass gate needs ASX and NASDAQ, so a one-market run ends with no
    pass whatever the variants did; "none passed" alone would read as a verdict."""
    assert set(config.VIVEK_PARITY_PASS_MARKETS) == {"asx", "nasdaq"}
    row = (0.1, 0.0, 0.0)
    assert "None can on this run: a pass needs a gain on asx and nasdaq" in _words(row, row, row, markets=("asx",))
    assert "None can on this run" not in _words(row, row, row)
