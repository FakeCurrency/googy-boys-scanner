"""scripts/decision_pack_diff.py -- the decision-pack ABLATION tool
(audit 2026-12-02 item 7; hc4-3 candidate tooling, owner approval required).

The load-bearing pin: Row 0's signal pass + the replay's own book (every
audit-2026-12-02 flag False) IS today's behaviour. GOLDEN_MAIN below is the
arm digest (every recorded signal + every taken trade, 6 dp) of three
committed fixture series, computed by this script's ``arm_digest`` against the
PRE-PACK engine (the branch's HEAD tree, git archive'd to a scratch dir,
2026-12-02) -- so a flag-off path that drifts from the old code fails here,
and so does a ``run_book`` whose new ``trade_runner`` hook moves the default.

The ablation's yardstick is the LIVE bot's own mark functions at daily
resolution (``manage_live``): the hand-built series below pin it -- a gap
through the stop, a same-bar stop + target tie, an entry-bar reversal under
both fill-bar settings, a stop moved by a target applying from the next date,
and the 28-day time stop. Replay-heavy tests are marked slow.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import sys
from collections import Counter

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decision_pack_diff as dpd  # noqa: E402
from scanner import config  # noqa: E402
from scanner import vivek_parity as vp  # noqa: E402
from scanner.vivek_journal import _snapshot  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "history" / "asx"
GOLDEN_SYMBOLS = ["ACW", "AKN", "CBA"]
GOLDEN_CAPS = {"max_total": 3, "max_sector": 1}
GOLDEN_MAIN = "3d9707a7dfd20e7bd0f9f7e0ad2eb148c8a64c8e2c9a0fb2b522ad53f9919c60"
WF = ROOT / ".github" / "workflows" / "decision_pack_diff.yml"
KICK = ".github/pack-diff-kick"


def _golden_items():
    paths = sorted(FIX.glob("*.json"), key=lambda p: hashlib.sha1(p.stem.encode()).hexdigest())[:3]
    return [{"symbol": p.stem, "path": str(p), "name": p.stem, "sector": ""} for p in paths]


# ── hand-built series for the live mark model ─────────────────────────────────

_PLAN = {"armed": True, "entry_trigger": "break", "trigger_bar": "2024-01-01",
         "entry": 100.0, "stop": 96.0, "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "rr": 3.0}


def _series(bars, symbol="TST", sector=""):
    base = dt.date(2024, 1, 1)
    n = len(bars)
    days = np.array([(base + dt.timedelta(days=i) - dt.date(1970, 1, 1)).days
                     for i in range(n)], dtype=np.int64)
    a = np.asarray(bars, dtype=float)
    return vp.SymbolSeries("asx", symbol, f"{symbol} Limited", sector, days,
                           a[:, 0], a[:, 1], a[:, 2], a[:, 3], np.full(n, 1e9))


def _trade(s):
    """The fill the replay makes: bar 1's open (100), stop 96, TP1 106."""
    row = {"symbol": s.symbol, "name": s.name, "sector": "", "dir": "LONG", "grade": "A+",
           "entry_types": ["break"]}
    tr = _snapshot(row, "1D", {**_PLAN, "scale": config.VIVEK_TP_SCALE_LONG}, "asx",
                   float(s.o[1]), s.iso(1))
    assert tr["entry"] == 100.0 and tr["stop"] == 96.0
    return tr


def _run(bars, model, entry_bar=None):
    s = _series(bars)
    tr = _trade(s)
    ev = Counter()
    dpd.manage_live(tr, s, 1, model=model, entry_bar=entry_bar, events=ev)
    return tr, ev


def _px(tr):
    return tr.get("exit_price", tr.get("exit"))


FILL = (100, 101, 99, 100)          # the fill bar: open 100 = entry, quiet


# ── fast: flags and rows ──────────────────────────────────────────────────────

def test_the_audit_flags_are_discovered_from_config_source():
    flags = dpd.discover_flags()
    for f in dpd.KNOWN_FLAGS:
        assert f in flags, f
    for f in flags:
        assert isinstance(getattr(config, f), bool), f


def test_flags_set_restores_config():
    before = {f: getattr(config, f) for f in dpd.KNOWN_FLAGS}
    with dpd.flags_set(dpd.arm_flags(False, list(dpd.KNOWN_FLAGS))):
        assert not any(getattr(config, f) for f in dpd.KNOWN_FLAGS)
    assert {f: getattr(config, f) for f in dpd.KNOWN_FLAGS} == before


def test_the_row_flag_sets_are_the_owners_ablation():
    on = {r: {k for k, v in dpd.row_flags(r, list(dpd.KNOWN_FLAGS)).items() if v}
          for r in dpd.ALL_ROWS}
    base = {"VIVEK_BOT_INTRABAR_MARKS", "INDICATOR_TV_SEED",
            "VIVEK_FORMING_UNTIL_BAR_FINAL", "VIVEK_BOT_HOLIDAY_GATE"}
    assert on[0] == set()
    assert on[1] == base
    assert on[2] == base | {"VIVEK_BREAK_FRESH_PIVOT"}
    assert on[3] == base | {"VIVEK_HTF_COMPLETED_BINS"}
    assert on[4] == base | {"VIVEK_BREAK_FRESH_PIVOT", "VIVEK_HTF_COMPLETED_BINS"}
    # Row 0 is every flag OFF: the GOLDEN_MAIN arm
    assert dpd.row_flags(0, list(dpd.KNOWN_FLAGS)) == dpd.arm_flags(False, list(dpd.KNOWN_FLAGS))
    assert dpd.ROW_DEFS[0]["ruler"] == "close_only"
    assert all(dpd.ROW_DEFS[r]["ruler"] == "intrabar" for r in (1, 2, 3, 4))


def test_a_later_audit_flag_is_held_on_in_rows_1_to_4_and_off_in_row_0():
    flags = list(dpd.KNOWN_FLAGS) + ["VIVEK_SOMETHING_NEW"]
    assert dpd.row_flags(0, flags)["VIVEK_SOMETHING_NEW"] is False
    for r in (1, 2, 3, 4):
        assert dpd.row_flags(r, flags)["VIVEK_SOMETHING_NEW"] is True


def test_each_row_is_its_own_signal_config_and_the_mark_flag_is_book_only():
    keys = {r: dpd.signal_key(dpd.row_flags(r, list(dpd.KNOWN_FLAGS))) for r in dpd.ALL_ROWS}
    assert len(set(keys.values())) == 5          # 5 phase-1 passes, one per row
    f = dpd.row_flags(1, list(dpd.KNOWN_FLAGS))
    assert dpd.signal_key(f) == dpd.signal_key({**f, "VIVEK_BOT_INTRABAR_MARKS": False})


def test_rows_parse_and_reject_unknowns():
    assert dpd.parse_rows("0,1,2,3,4") == (0, 1, 2, 3, 4)
    assert dpd.parse_rows("4, 1,1") == (1, 4)
    assert dpd.parse_rows("") == dpd.ALL_ROWS
    with pytest.raises(ValueError):
        dpd.parse_rows("1,5")


def test_book_variants_run_both_fill_bar_settings_on_rows_1_and_4_only():
    def keys(r):
        return [(v["key"], v["model"], v.get("entry_bar")) for v in dpd.book_variants(r)]
    dflt = dpd.default_entry_bar()
    other = [e for e in dpd.ENTRY_BARS if e != dflt][0]
    assert keys(0) == [("replay", "replay", None), ("live", "close_only", None)]
    for r in (1, 4):
        assert keys(r) == [("replay", "replay", None), ("live", "intrabar", dflt),
                           (f"live_{other}", "intrabar", other)]
    for r in (2, 3):
        assert keys(r) == [("replay", "replay", None), ("live", "intrabar", dflt)]
    assert [v["key"] for v in dpd.book_variants(1, entry_bars=False)] == ["replay", "live"]


# ── fast: metrics ─────────────────────────────────────────────────────────────

def _t(r, exit_date, entry_date="2024-01-01", sym="X", reason="stop"):
    return {"realized_r": r, "exit_date": exit_date, "entry_date": entry_date,
            "symbol": sym, "exit_reason": reason}


def test_max_drawdown_is_peak_to_trough_in_exit_then_entry_order_from_zero():
    assert dpd.max_drawdown([]) == 0.0
    # from 0: an opening loss is a drawdown
    assert dpd.max_drawdown([_t(-1.0, "2024-01-05")]) == 1.0
    # ordered by EXIT date, not list order: +2, -1, -1.5, +3 -> peak 2, trough -0.5
    trades = [_t(3.0, "2024-01-09"), _t(-1.5, "2024-01-07"), _t(2.0, "2024-01-02"),
              _t(-1.0, "2024-01-04")]
    assert dpd.max_drawdown(trades) == 2.5
    # a same-exit-date tie goes by entry date
    tie = [_t(-2.0, "2024-01-05", "2024-01-03"), _t(1.0, "2024-01-05", "2024-01-02")]
    assert dpd.max_drawdown(tie) == 2.0        # +1 first (earlier entry), then -2
    assert dpd.max_drawdown([_t(1.0, "2024-01-02"), _t(1.0, "2024-01-03")]) == 0.0


def test_the_bootstrap_bands_are_deterministic_and_sane():
    rs = [1.0, -1.0, 0.5, -0.25, 2.0, -1.0, 0.0, 0.75]
    a = dpd.bootstrap_mean_ci(rs, draws=500)
    assert a == dpd.bootstrap_mean_ci(rs, draws=500)              # fixed seed
    assert a[0] < sum(rs) / len(rs) < a[1]
    assert dpd.bootstrap_mean_ci(rs, draws=500, seed=1) != a      # the seed is what fixes it
    assert dpd.bootstrap_mean_ci([1.0]) is None
    d = dpd.bootstrap_diff_ci(rs, [x + 1.0 for x in rs], draws=500)
    assert d == dpd.bootstrap_diff_ci(rs, [x + 1.0 for x in rs], draws=500)
    assert d[0] < 1.0 < d[1]
    assert dpd.bootstrap_diff_ci(rs, [1.0]) is None


def test_trade_stats_shape():
    t = [{"realized_r": 1.0, "exit_reason": "target", "entry_date": "2024-01-02",
          "exit_date": "2024-01-12"},
         {"realized_r": -1.0, "exit_reason": "stop", "entry_date": "2024-01-02",
          "exit_date": "2024-01-04"}]
    st = dpd.trade_stats(t)
    assert st == {"n": 2, "closed": {"n": 2, "win_rate": 0.5, "mean_r": 0.0, "total_r": 0.0},
                  "win_rate": 0.5, "mean_r": 0.0, "total_r": 0.0,
                  "exits": {"stop": 1, "target": 1}, "eod_forced": 0, "eod_forced_r": 0.0,
                  "avg_hold_days": 6.0}
    bs = dpd.book_stats(t, draws=200)
    assert bs["max_dd_r"] == 1.0 and len(bs["ci90_mean_r"]) == 2


def test_closed_only_stats_leave_the_open_marks_out():
    """A trade still open at the end of data is a MARK. The headline figures
    count it; the `closed` block must not, so both can print side by side."""
    t = [{"realized_r": -1.0, "exit_reason": "stop", "entry_date": "2024-01-02",
          "exit_date": "2024-01-04"},
         {"realized_r": 0.5, "exit_reason": "target", "entry_date": "2024-01-02",
          "exit_date": "2024-01-09"},
         {"realized_r": 3.0, "exit_reason": "trail", "entry_date": "2024-01-02",
          "exit_date": "2024-02-01", "exits": [{"reason": "eod"}]}]
    st = dpd.trade_stats(t)
    assert (st["n"], st["total_r"], st["eod_forced"], st["eod_forced_r"]) == (3, 2.5, 1, 3.0)
    assert st["closed"] == {"n": 2, "win_rate": 0.5, "mean_r": -0.25, "total_r": -0.5}
    assert dpd._closed_txt(st) == "2 / -0.250 / -0.50"
    assert dpd.trade_stats([])["closed"] == {"n": 0, "win_rate": None, "mean_r": None,
                                             "total_r": 0.0}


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


# ── fast: the sample ──────────────────────────────────────────────────────────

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
    assert {s["market"] for s in sample} == {"asx"}
    s2, _ = dpd.select_sample(tmp_path, 2, universe={}, market="nasdaq")
    assert {s["market"] for s in s2} == {"nasdaq"}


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


def test_the_fetch_path_prices_through_load_market_series_without_phase_1(tmp_path, monkeypatch):
    """--source fetch calls vivek_parity.load_market_series (data.fetch inside;
    stubbed here -- no network) with collect_series intercepted, so the frames
    come back UNEVALUATED and are pickled for the row pools; collect_series is
    restored afterwards."""
    import pandas as pd
    idx = pd.date_range("2024-01-01", periods=5, freq="D")
    frame = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": 1.5,
                          "Volume": 1e6}, index=idx)
    calls = {}
    orig = vp.collect_series

    def fake_load(mk, limit, period, exclude_symbols=None, workers=1):
        calls["args"] = (mk, limit, period)
        meta = {"AAPL": {"symbol": "AAPL", "yf": "AAPL", "name": "Apple Inc", "sector": "Tech"},
                "BRK-B": {"symbol": "BRK-B", "yf": "BRK-B", "name": "Berkshire", "sector": ""}}
        frames = {"AAPL": frame, "BRK-B": frame * 2}
        series = vp.collect_series(mk, frames, meta, workers)
        calls["series"] = series
        return series, {"symbols": 2, "universe": 40, "priced": 2,
                        "data_sources": {"mode": "stub"}, "sectors": {"named": 1, "total": 2}}

    monkeypatch.setattr(vp, "load_market_series", fake_load)
    items, cov = dpd.fetch_sample("nasdaq", 2, "5y", tmp_path / "w")
    assert calls["args"] == ("nasdaq", 2, "5y")
    assert calls["series"] == []                         # phase 1 never ran here
    assert vp.collect_series is orig                     # restored
    assert sorted(i["symbol"] for i in items) == ["AAPL", "BRK-B"]
    assert all(i["market"] == "nasdaq" for i in items)
    a = next(i for i in items if i["symbol"] == "AAPL")
    assert a["name"] == "Apple Inc" and a["sector"] == "Tech"
    back = dpd.load_frame(a["path"])
    assert list(back.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert back["Close"].tolist() == [1.5] * 5
    assert cov["source"] == "fetch" and cov["live_universe"] == 40 and cov["sampled"] == 2
    assert [i["symbol"] for i in items] == sorted(
        ["AAPL", "BRK-B"], key=lambda s: hashlib.sha1(s.encode()).hexdigest())


def test_the_cli_routes_nasdaq_to_the_fetch_path(tmp_path, monkeypatch):
    seen = {}

    def fake_fetch(market, limit, period, workdir):
        seen["fetch"] = (market, limit, period)
        return [], {}

    monkeypatch.setattr(dpd, "fetch_sample", fake_fetch)
    assert dpd.main(["--market", "nasdaq", "--period", "2y", "--limit", "5",
                     "--out", str(tmp_path / "x.md")]) == 2        # empty sample -> 2
    assert seen["fetch"] == ("nasdaq", 5, "2y")
    assert dpd.main(["--market", "asx", "--archive", str(tmp_path / "none"),
                     "--out", str(tmp_path / "y.md")]) == 2        # no archive -> 2


# ── fast: the live mark model (the yardstick) ─────────────────────────────────

def test_a_gap_down_open_fills_the_stop_at_the_open_intrabar_but_not_close_only():
    bars = [(100, 100, 100, 100), FILL, (94, 97, 93, 97)] + [(98, 98, 98, 98)] * 4
    co, _ = _run(bars, "close_only")
    assert co["exit_reason"] == "eod"                    # every close stayed above 96
    ib, ev = _run(bars, "intrabar")
    assert (ib["exit_reason"], _px(ib), ib["exit_date"]) == ("stop", 94.0, "2024-01-03")
    assert ib["stop_slip_r"] == 0.5 and ev == {"gap_stop": 1}


def test_a_same_bar_stop_and_target_tie_is_stop_first():
    bars = [(100, 100, 100, 100), FILL, (100, 107, 95, 101)] + [(101, 101, 101, 101)] * 4
    ib, ev = _run(bars, "intrabar")
    assert (ib["exit_reason"], _px(ib), ib["exit_date"]) == ("stop", 96.0, "2024-01-03")
    assert not ib["tp1_hit"] and ev["stop"] == 1
    co, _ = _run(bars, "close_only")
    assert co["exit_reason"] == "eod" and not co["tp1_hit"]


@pytest.mark.parametrize("entry_bar,want", [("whole_bar", ("stop", 96.0, "2024-01-02")),
                                            ("post_fill", ("eod", 99.0, "2024-01-07"))])
def test_an_entry_bar_reversal_under_both_fill_bar_settings(entry_bar, want):
    # filled at the 100 open; the fill bar then trades 95 and closes 99
    bars = [(100, 100, 100, 100), (100, 101, 95, 99)] + [(99, 99, 99, 99)] * 5
    ib, _ = _run(bars, "intrabar", entry_bar)
    assert (ib["exit_reason"], _px(ib), ib["exit_date"]) == want
    co, _ = _run(bars, "close_only", entry_bar)          # close-only never reads the low
    assert co["exit_reason"] == "eod"


def test_the_entry_bar_setting_comes_from_config_when_not_given(monkeypatch):
    bars = [(100, 100, 100, 100), (100, 101, 95, 99)] + [(99, 99, 99, 99)] * 5
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", "post_fill")
    assert _run(bars, "intrabar")[0]["exit_reason"] == "eod"
    monkeypatch.setattr(config, "VIVEK_BOT_INTRABAR_ENTRY_BAR", "whole_bar")
    assert _run(bars, "intrabar")[0]["exit_reason"] == "stop"
    # and an explicit setting is restored afterwards
    _run(bars, "intrabar", "post_fill")
    assert config.VIVEK_BOT_INTRABAR_ENTRY_BAR == "whole_bar"


def test_a_stop_moved_by_a_target_applies_from_the_next_date():
    # day 3 books TP1 at 106 (the high) and moves the stop to 100; that day's
    # low of 100 is NOT tested against it; day 4's low of 99 is -> trail @ 100
    bars = [(100, 100, 100, 100), FILL, (100, 107, 100, 104), (103, 104, 99, 100)] + \
        [(100, 100, 100, 100)] * 4
    ib, _ = _run(bars, "intrabar")
    assert ib["tp1_hit"] and ib["stop"] == 100.0
    assert (ib["exit_reason"], _px(ib), ib["exit_date"]) == ("trail", 100.0, "2024-01-04")
    co, _ = _run(bars, "close_only")                     # closes never reached TP1
    assert not co["tp1_hit"] and co["exit_reason"] == "eod"


def test_the_close_on_the_tp1_day_is_tested_against_the_stop_the_bar_started_with():
    # ruling (b), the close leg: day 3 books TP1 (high 107) and moves the stop
    # 96 -> 100, then CLOSES at 99.5, between the two. The close is marked
    # against bar_start_stop (96), so the trade survives day 3; day 4 opens at
    # 99.5, a gap through the moved 100 stop -> trail at the 99.5 open.
    bars = [(100, 100, 100, 100), FILL, (100, 107, 99, 99.5)] + [(99.5, 99.5, 99.5, 99.5)] * 4
    ib, ev = _run(bars, "intrabar")
    assert ib["tp1_hit"] and ib["stop"] == 100.0
    assert (ib["exit_reason"], _px(ib), ib["exit_date"]) == ("trail", 99.5, "2024-01-04")
    assert [e["reason"] for e in ib["exits"]] == ["tp1", "stop"]
    assert ev == {"target": 1, "gap_stop": 1}
    assert not ib.get("eod_forced")


@pytest.mark.parametrize("model", ["close_only", "intrabar"])
def test_a_runner_open_at_the_end_of_data_is_flagged_as_a_mark(model):
    # TP1 books on day 3 (close 106 under close-only, high 107 intrabar); the
    # trail never fires; the data ends. _force_close labels it "trail", so the
    # reason alone would count a mark as a trailing-stop exit.
    bars = [(100, 100, 100, 100), FILL, (100, 107, 101, 106)] + [(106, 106, 105, 106)] * 3
    tr, _ = _run(bars, model)
    assert tr["exit_reason"] == "trail" and [e["reason"] for e in tr["exits"]] == ["tp1", "eod"]
    assert tr["eod_forced"] is True and dpd.eod_forced(tr)
    slim = dpd._slim(tr)
    assert slim["eod_forced"] is True
    st = dpd.trade_stats([slim, {"realized_r": -1.0, "exit_reason": "stop",
                                 "eod_forced": False}])
    assert st["exits"] == {"stop": 1, "trail": 1}
    assert st["eod_forced"] == 1 and st["eod_forced_r"] == round(tr["realized_r"], 3)
    assert dpd._eod_txt(st).startswith("1 (+")


def test_a_replay_book_eod_close_is_recognised_from_its_exit_leg():
    # vivek_parity's own book has no flag: the eod exit leg is the tell
    runner = {"exit_reason": "trail", "exits": [{"reason": "tp1"}, {"reason": "eod"}]}
    closed = {"exit_reason": "trail", "exits": [{"reason": "tp1"}, {"reason": "stop"}]}
    assert dpd.eod_forced(runner) and not dpd.eod_forced(closed)
    assert dpd._slim(runner)["eod_forced"] and not dpd._slim(closed)["eod_forced"]


def test_a_stopped_trade_is_not_flagged_eod():
    bars = [(100, 100, 100, 100), FILL, (94, 97, 93, 97)] + [(98, 98, 98, 98)] * 4
    ib, _ = _run(bars, "intrabar")
    assert ib["exit_reason"] == "stop" and not ib.get("eod_forced")
    assert not dpd._slim(ib)["eod_forced"]


def test_the_live_time_stop_fires_after_28_calendar_days_pre_tp1():
    bars = [(100, 100, 100, 100)] * 40
    for model in ("close_only", "intrabar"):
        tr, _ = _run(bars, model)
        assert tr["exit_reason"] == "time", model
        held = (dt.date.fromisoformat(tr["exit_date"]) - dt.date.fromisoformat(tr["entry_date"])).days
        assert held == config.VIVEK_BOT_MAX_HOLD_DAYS + 1


def test_run_book_takes_its_exits_from_the_hook_and_none_is_the_replay():
    """The trade_runner hook replaces only the per-trade management: the
    default (None) is the replay's _run_trade, and a hook's exits are what
    the book records (selection and caps untouched)."""
    bars = [(100, 100, 100, 100)] * 3 + [FILL] + [(100, 107, 95, 101)] + [(101, 101, 101, 101)] * 4
    s = _series(bars)
    rec = {"grade": "A+", "dir": "LONG", "level_tf": "weekly", "entry_types": ["break"],
           "score": 1.0, "rr": 3.0,
           "plans": {"1D": {**_PLAN, "scale": config.VIVEK_TP_SCALE_LONG,
                            "structural_tps": None}}}
    s.signals = [(2, rec)]
    caps = {"max_total": 5, "max_sector": 0}
    default = vp.run_book([s], vp.baseline_rules(), **caps)
    explicit = vp.run_book([s], vp.baseline_rules(), **caps, trade_runner=vp._run_trade)
    assert len(default["taken"]) == 1, "the hand-built signal must be taken to mean anything"
    assert default["taken"] == explicit["taken"]
    # the replay fills the tie bar's stop at its worst print (the 95 low)
    assert default["taken"][0]["exit_reason"] == "stop"
    live = vp.run_book([s], vp.baseline_rules(), **caps,
                       trade_runner=dpd.live_trade_runner("intrabar", "whole_bar"))
    t = live["taken"][0]
    assert (t["exit_reason"], t["exit_price"], t["exit_date"]) == ("stop", 96.0, "2024-01-05")
    co = vp.run_book([s], vp.baseline_rules(), **caps,
                     trade_runner=dpd.live_trade_runner("close_only"))
    assert co["taken"][0]["exit_reason"] == "eod"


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
def ablation_run():
    sample, cov = dpd.select_sample(FIX, 3)
    return dpd.run_ablation(sample, cov, "asx", workers=2, draws=200)


@pytest.mark.slow
def test_row_0_spawned_equals_the_engine_with_flags_off(ablation_run):
    """Row 0's spawned signal pass + replay book == the same sample in-process
    with every flag False; Row 4's differs."""
    r = ablation_run
    sample, _cov = dpd.select_sample(FIX, 3)
    assert [s["symbol"] for s in sample] == r["sample_symbols"]
    series, book = dpd.arm_in_process(sample, dpd.row_flags(0), r["caps"])
    assert r["rows"]["0"]["digest"] == dpd.arm_digest(series, book["taken"])
    assert r["rows"]["4"]["digest"] != r["rows"]["0"]["digest"]


@pytest.mark.slow
def test_the_report_structure(ablation_run, tmp_path):
    r = ablation_run
    assert r["coverage"]["sampled"] == 3 and r["coverage"]["replayed"] == 3
    assert r["rows_run"] == [0, 1, 2, 3, 4]
    assert len(r["configs"]) == 5                       # one phase-1 pass per row config
    for x in ("0", "1", "2", "3", "4"):
        row = r["rows"][x]
        sc = row["signals"]
        assert set(sc["cells"]) == {"1W reclaim", "1W break", "3D reclaim", "1D break", "other"}
        assert sum(sc["cells"].values()) == sc["armed_plans"] == sum(sc["triggers"].values())
        for key in ("replay", "live"):
            st = row["books"][key]["stats"]
            assert {"n", "win_rate", "mean_r", "total_r", "exits", "avg_hold_days",
                    "max_dd_r", "ci90_mean_r"} <= set(st)
    assert set(r["entry_bar"]) == {"1", "4"}
    for c in r["entry_bar"].values():
        assert {"whole_bar", "post_fill", "diff_mean_r", "material"} <= set(c)
    assert set(r["signal_deltas_vs_row1"]) == {"0", "2", "3", "4"}
    d = r["signal_deltas_vs_row1"]["4"]
    assert d["matched"] + d["removed"] == r["rows"]["1"]["signals"]["armed_plans"]
    assert d["matched"] + d["added"] == r["rows"]["4"]["signals"]["armed_plans"]
    lm = r["same_trades"]
    assert lm["close_only"]["n"] == lm["intrabar"]["n"] == lm["replay_ohlc"]["n"] \
        == r["rows"]["1"]["books"]["replay"]["stats"]["n"]
    for k in ("ATR14", "RSI14", "EMA20"):
        assert set(r["indicators"][k]) == {"warmup", "mature"}
    assert r["holidays"]["sample_bar_dates_on_market_holidays"] == 0
    md = dpd.render_markdown(r)
    heads = ("## 1. The ablation", "### Reference: the replay's own OHLC book",
             "## 2. The fill bar", "## 3. Signals", "## 4. Same trades",
             "## 5. Indicator seeding", "## 6. Bar-final clock", "## What this says")
    pos = [md.index(h) for h in heads]
    assert pos == sorted(pos), "the 4-row table comes first"
    for must in ("Correction to the first diff report", "SURVIVOR-BIASED", "NEXT OPEN",
                 "max drawdown (R)", "rough 90% band"):
        assert must in md, must
    assert md.isascii()
    out = tmp_path / "DIFF.md"
    raw = tmp_path / "raw.json"
    # the CLI end to end on the same fixtures, a row subset, in-process
    assert dpd.main(["--limit", "1", "--workers", "1", "--archive", str(FIX), "--rows", "1,4",
                     "--draws", "100", "--out", str(out), "--json", str(raw)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Decision-pack ablation, ASX")
    got = json.loads(raw.read_text(encoding="utf-8"))
    assert got["rows_run"] == [1, 4] and set(got["rows"]) == {"1", "4"}


def test_the_holiday_text_is_read_from_the_data():
    """Section 6 never types a date: 'after the archive ends' only when the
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
    nq = dpd.holiday_sentence(base, "2026-11-30", "nasdaq")
    assert "NASDAQ closure" in nq and "Sydney" not in nq and "New York" in nq


# ── the read-only CI workflow ─────────────────────────────────────────────────

def _yaml(path):
    import yaml
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))


def _wf():
    doc = _yaml(WF)
    return doc, (doc.get("on") or doc[True])


def test_the_ci_path_filter_lists_the_kick_this_suite_reads():
    # CLAUDE.md: the path filter lists every path a suite reads
    tdoc = _yaml(ROOT / ".github" / "workflows" / "test.yml")
    paths = (tdoc.get("on") or tdoc[True])["push"]["paths"]
    assert KICK in paths


def test_the_workflow_is_read_only_and_triggered_by_its_own_kick_or_a_dispatch():
    doc, on = _wf()
    assert on["push"]["paths"] == [KICK]
    assert "branches" not in on["push"], "the kick must work from a work branch too"
    assert "schedule" not in on
    inputs = on["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"market", "limit", "period", "rows"}
    assert (ROOT / KICK).is_file()
    assert doc["permissions"] == {"contents": "read"}
    group = str(doc["concurrency"]["group"])
    assert group.startswith("decision-pack-diff") and "scan" not in group
    for name, job in doc["jobs"].items():
        assert job.get("timeout-minutes"), name
        assert job.get("permissions", {"contents": "read"}) == {"contents": "read"}, name
    ds = _yaml(ROOT / ".github/workflows/dispatch_scan.yml")
    assert KICK not in str(ds.get("on") or ds[True]), "a pack-diff kick must never fire a scan"
    runs = "\n".join(s.get("run", "") for j in doc["jobs"].values() for s in j.get("steps", []))
    assert "git push" not in runs and "git commit" not in runs and "git add" not in runs
    assert "assert_staged" not in runs
    cfg = (ROOT / "scanner" / "config.py").read_text(encoding="utf-8")
    assert '"decision_pack_diff.yml"' not in cfg        # no WATCHDOG_RUNS entry


def test_the_workflow_runs_the_script_and_prints_the_report_into_the_log():
    doc, _on = _wf()
    runs = [s.get("run", "") for j in doc["jobs"].values() for s in j.get("steps", [])]
    joined = "\n".join(runs)
    assert "python scripts/decision_pack_diff.py" in joined
    for want in ('--market "$MKT"', '--limit "$LIM"', '--period "$PER"', '--rows "$ROWS"',
                 '--out "$OUT/', '--json "$OUT/'):
        assert want in joined, want
    assert 'cat "$OUT/' in joined and "GITHUB_STEP_SUMMARY" in joined
    for r in runs:
        if "| tee" in r:
            assert "set -o pipefail" in r
        assert "${{" not in r, "free-text inputs reach the shell through env only"
    uploads = [s for j in doc["jobs"].values() for s in j.get("steps", [])
               if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert uploads and all(int(u["with"]["retention-days"]) == 90 for u in uploads)
