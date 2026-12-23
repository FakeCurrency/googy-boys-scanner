"""M4 harness: fixture signals must be captured and measured correctly, and
the whole pipeline must stay deterministic."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from phasemap.backtest.harness import (_finalize, buy_hold_baseline,
                                       random_baseline, run_ticker)
from phasemap.backtest.report import cohorts, stall_summary, summarise
from phasemap.tests import synth
from tests.made_up_market import market


def bullish(signals):
    return [s for s in signals if s["direction"] == "bullish"]


def test_fixture1_signal_hits_t1():
    sigs = bullish(run_ticker("TST", synth.fixture1(), "asx"))
    # the clean setup fires exactly one bullish displacement signal
    assert len(sigs) == 1
    s = sigs[0]
    assert s["tier"] in ("A", "A+")
    assert s["t1_consumed_bar"] is not None
    assert s["t1_hit"] is True
    assert s["time_to_t1"] is not None and s["time_to_t1"] <= 10
    assert s["stalled_bar"] is None and s["dead_bar"] is None
    # a clean winner nobody has got into: price ran from the signal's close and
    # has not been back to the entry level, so there is no gain to print
    assert (s["fill"], s["fill_price"], s["fwd_5"]) == ("waiting", None, None)


def test_fixture5_stall_recorded():
    sigs = bullish(run_ticker("TST", synth.fixture5(), "asx"))
    assert len(sigs) == 1
    s = sigs[0]
    assert s["stalled_bar"] is not None
    assert s["stall_class"] in ("saved_capital", "cut_winner", "neither")


@pytest.mark.parametrize("t1,dead,want", [
    (12, None, "neither"),              # T1 was already banked when it stalled
    (12, 30, "saved_capital"),
    (20, None, "neither"),              # ... or on the stall's own bar
    (25, None, "cut_winner"),
    (25, 30, "cut_winner"),
    (None, 30, "saved_capital"),
    (None, None, "neither"),
])
def test_a_stall_only_cuts_a_winner_that_came_after_it(t1, dead, want):
    """The Insights page's count (21 Dec 2026): a T1 reached before the stall
    was filed as a winner the stall cut, which turned the verdict around."""
    flat = np.ones(60)
    sig = {"signal_index": 5, "direction": "bullish", "entry_mid": 1.0,
           "t1_consumed_bar": t1, "stalled_bar": 20, "dead_bar": dead}
    _finalize(sig, SimpleNamespace(open=flat, high=flat, low=flat, close=flat))
    assert sig["stall_class"] == want


def test_fixture6_death_recorded():
    sigs = bullish(run_ticker("TST", synth.fixture6(), "asx"))
    assert len(sigs) == 1
    s = sigs[0]
    assert s["dead_bar"] is not None
    assert s["t1_hit"] is False


def test_summaries_and_cohorts():
    sigs = (run_ticker("AAA", synth.fixture1(), "asx")
            + run_ticker("BBB", synth.fixture5(), "asx")
            + run_ticker("CCC", synth.fixture6(), "asx"))
    top = summarise(sigs)
    assert top["n"] == len(sigs) >= 3
    assert top["t1_hit_pct"] is not None
    split = cohorts(sigs)
    assert any(k.startswith("tier") for k in split)
    st = stall_summary(sigs)
    assert st["stalled"] >= 1
    assert st["saved_capital"] + st["cut_winner"] + st["neither"] == st["stalled"]


def test_baselines_deterministic():
    frames = {t: f.reset_index(names="Date") for t, f in market(2, 500, seed=1, young=0)[0].items()}
    signals = [s for t, df in frames.items() for s in run_ticker(t, df, "asx")]
    a = random_baseline(frames, signals)
    b = random_baseline(frames, signals)
    assert a == b and a["n"] and a["matched"]["filled"]     # seeded: byte-identical reruns
    bh = buy_hold_baseline(frames)
    assert bh["n"] == 2


def test_signals_json_serialisable_and_deterministic():
    a = json.dumps(run_ticker("TST", synth.fixture1(), "asx"), sort_keys=True)
    b = json.dumps(run_ticker("TST", synth.fixture1(), "asx"), sort_keys=True)
    assert a == b
