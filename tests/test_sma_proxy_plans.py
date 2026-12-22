"""The scan row says which of its SHOWN plans stand on a short history
(finding #55, 2026-12-22).

`sma_proxy_plans` is a sparse row-level map, {timeframe: bars}, present only
when a 1W / 3D / 1D plan's "200 SMA" is an average of fewer than 200 bars. The
deck's "SMA proxy" chip reads it on the summary row (app.js proxyPlans), whose
per-timeframe plans are pruned to the five drift-pin fields. DISPLAY ONLY.
"""
from __future__ import annotations

import copy
import json
import pathlib
import re

from scanner import config, output, scan

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / "public" / "js" / "app.js").read_text(encoding="utf-8")


def _plan(window, proxy, **more):
    return {"armed": False, "entry_trigger": None, "structural_tps": 0, "direction": "long",
            "level": 1.0, "sma_window": window, "sma_proxy": proxy, **more}


def test_only_the_short_plans_are_listed_with_their_bars():
    plans = {"1W": _plan(102, True), "3D": _plan(200, False), "1D": _plan(200, False)}
    assert scan._short_history_plans(plans) == {"1W": 102}
    both = {"1D": _plan(200, False), "3D": _plan(181, True), "1W": _plan(78, True)}
    assert scan._short_history_plans(both) == {"1W": 78, "3D": 181}
    assert list(scan._short_history_plans(both)) == ["1W", "3D"], "the dots' order"


def test_a_row_of_true_200s_carries_no_map():
    plans = {tf: _plan(200, False) for tf in ("1W", "3D", "1D")}
    assert scan._short_history_plans(plans) == {}
    assert scan._short_history_plans({}) == {}
    assert scan._short_history_plans(None) == {}


def test_the_4h_plan_is_not_one_the_row_shows():
    assert scan._short_history_plans({"4H": _plan(71, True), "1D": _plan(200, False)}) == {}


def test_only_the_boolean_flag_counts_and_a_bad_window_is_null():
    plans = {"1W": _plan(60, 1), "3D": _plan(float("nan"), True), "1D": _plan(None, True)}
    assert scan._short_history_plans(plans) == {"3D": None, "1D": None}
    assert scan._short_history_plans({"1W": None, "3D": "x"}) == {}
    assert scan._short_history_plans({"1W": _plan(True, True)}) == {"1W": None}
    assert scan._short_history_plans({"1W": _plan(86.0, True)}) == {"1W": 86}


def test_the_helper_never_mutates_the_plans_the_bot_reads():
    plans = {"1W": _plan(102, True), "1D": _plan(200, False)}
    before = copy.deepcopy(plans)
    scan._short_history_plans(plans)
    assert plans == before


def test_the_row_carries_it_sparse_beside_the_headline_pair():
    src = (ROOT / "scanner" / "scan.py").read_text(encoding="utf-8")
    assert "short_plans = _short_history_plans(plans)" in src
    assert '**({"sma_proxy_plans": short_plans} if short_plans else {}),' in src


def test_the_map_rides_the_summary_row_and_the_lite_plans_stay_five_fields():
    vk = {"market": "asx", "schema_version": 5, "generated_at": "2026-12-22T16:44:43+11:00",
          "results": [{"symbol": "SX2", "grade": "A+", "headline_tf": "3D",
                       "sma_proxy": False, "sma_window": 200, "sma_proxy_plans": {"1W": 102},
                       "plans": {"1W": _plan(102, True), "3D": _plan(200, False)}}]}
    summary, detail = output.split_vivek(vk)
    row = summary["results"][0]
    assert row["sma_proxy_plans"] == {"1W": 102}
    for p in row["plans"].values():
        assert set(p) <= set(config.VIVEK_SUMMARY_PLAN_FIELDS)
    assert detail["rows"]["SX2"]["plans"]["1W"]["sma_window"] == 102


def test_the_deck_reads_this_key_over_these_timeframes():
    m = re.search(r"const TF_DOTS = (\[\[.*?\]\]);", APP)
    assert m, "app.js no longer declares TF_DOTS as a one-line literal"
    assert tuple(tf for tf, _ in json.loads(m.group(1))) == scan._SHOWN_PLAN_TFS
    assert "r.sma_proxy_plans" in APP


def test_nothing_in_the_trade_path_reads_it():
    for path in sorted((ROOT / "scanner" / "broker").glob("*.py")) + [
            ROOT / "scanner" / "vivek.py", ROOT / "scanner" / "conviction.py",
            ROOT / "scanner" / "vivek_journal.py"]:
        assert "sma_proxy_plans" not in path.read_text(encoding="utf-8"), path.name
