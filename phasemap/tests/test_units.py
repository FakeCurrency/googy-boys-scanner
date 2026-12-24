"""Unit tests: buffer function, clustering, zone merging, zone state ladder."""

import pytest

from phasemap.engine.buffers import asx_tick, buffer, pct_floor
from phasemap.engine.zones import Zone, cluster_levels, merge_targets


def test_asx_tick_bands():
    assert asx_tick(0.05) == 0.001
    assert asx_tick(0.10) == 0.005
    assert asx_tick(1.50) == 0.005
    assert asx_tick(2.00) == 0.01
    assert asx_tick(25.0) == 0.01


def test_pct_floor_bands():
    assert pct_floor(0.05) == 0.020
    assert pct_floor(0.50) == 0.010
    assert pct_floor(5.00) == 0.005


def test_buffer_takes_the_max_component():
    # cents stock, tiny ATR: tick component dominates (2 * 0.001)
    assert buffer(0.05, 0.001) == pytest.approx(0.002)
    # dollar stock, large ATR: half-ATR dominates
    assert buffer(1.50, 0.10) == pytest.approx(0.05)
    # big price, small ATR: percentage floor dominates (0.005 * 20)
    assert buffer(20.0, 0.01) == pytest.approx(0.10)


def test_cluster_levels_chains_within_tolerance():
    levels = [1.00, 1.005, 1.009, 1.05, 1.052]
    out = cluster_levels(levels, 0.006)
    assert out == [(1.00, 1.009, 3), (1.05, 1.052, 2)]


def test_cluster_levels_empty():
    assert cluster_levels([], 0.01) == []


def test_merge_targets_unions_overlaps_and_counts_confluence():
    z = lambda lo, hi, src: Zone(id="t", type="TARGET", low=lo, high=hi,
                                 side="above", sources=[src])
    merged = merge_targets([z(1.00, 1.05, "a"), z(1.04, 1.10, "b"),
                            z(1.20, 1.25, "c")])
    assert len(merged) == 2
    assert merged[0].low == 1.00 and merged[0].high == 1.10
    assert merged[0].confluence == 2
    assert sorted(merged[0].sources) == ["a", "b"]
    assert merged[1].confluence == 1


def test_zone_ladder_target_above():
    z = Zone(id="t1", type="TARGET", low=1.10, high=1.15, side="above")
    z.update(1.05, 0.98, 1.04)                # no touch
    assert z.status == "UNTESTED"
    # wick into band + close back away on the same bar = touch AND respect
    z.update(1.12, 1.03, 1.08)
    assert z.status == "RESPECTED"
    # a touch where price CLOSES inside the band is a plain test
    z2 = Zone(id="t1b", type="TARGET", low=1.10, high=1.15, side="above")
    z2.update(1.13, 1.03, 1.12)
    assert z2.status == "TESTED"
    z.update(1.20, 1.05, 1.18)                # daily close beyond far edge
    assert z.status == "CONSUMED"
    z.update(1.19, 1.00, 1.01)                # terminal — never resurrects
    assert z.status == "CONSUMED"


def test_zone_ladder_demand_below():
    z = Zone(id="demand", type="DEMAND", low=0.945, high=0.960, side="below")
    z.update(0.99, 0.955, 0.975)              # wick in, close back above
    assert z.status == "RESPECTED"


# ── ruleset 1.4.0 (owner, 2026-12-22) ────────────────────────────────────────

def test_a_band_never_starts_at_or_under_zero_and_is_never_one_price():
    from phasemap.engine.zones import Zone, round_price
    z = Zone(id="t1", type="TARGET", low=-0.0004, high=0.0011, side="above")
    assert z.low > 0 and z.high > z.low
    z = Zone(id="s", type="DEMAND", low=0.004, high=0.004, side="below")
    assert round_price(z.high) > round_price(z.low) == 0.004
    # an ordinary band is left exactly as given
    z = Zone(id="t1", type="TARGET", low=272.33, high=304.26, side="above")
    assert (z.low, z.high) == (272.33, 304.26)


def test_a_target_price_gaps_over_is_consumed_by_the_close_beyond_it():
    from phasemap.engine.zones import Zone
    z = Zone(id="t1", type="TARGET", low=10.0, high=11.0, side="above")
    z.update(bar_high=13.0, bar_low=12.0, bar_close=12.5)       # never touched the band
    assert z.status == "CONSUMED"
    z = Zone(id="t1", type="TARGET", low=10.0, high=11.0, side="above")
    z.update(bar_high=9.5, bar_low=9.0, bar_close=9.2)          # still short of it
    assert z.status == "UNTESTED"
    d = Zone(id="d", type="DEMAND", low=10.0, high=11.0, side="below")
    d.update(bar_high=9.5, bar_low=9.0, bar_close=9.2)          # only targets are consumed
    assert d.status == "UNTESTED"


def test_halt_risk_also_tags_a_name_with_no_trade_on_its_newest_bars():
    import datetime as dt
    from types import SimpleNamespace
    from phasemap.config import CONFIG
    from phasemap.engine.scanner import module0_tags
    n = CONFIG.halt_gap_days + 1
    days = [dt.date(2026, 6, 1) + dt.timedelta(days=i) for i in range(60)]     # no gap in the dates
    def tags(vol):
        return module0_tags(SimpleNamespace(turnover20=[1e12], dates=days, volume=vol))
    assert "HALT_RISK" in tags([1000.0] * (60 - n) + [0.0] * n)
    assert "HALT_RISK" in tags([1000.0] * (60 - n) + [float("nan")] * n)
    assert "HALT_RISK" not in tags([1000.0] * (60 - n + 1) + [0.0] * (n - 1))
    assert "HALT_RISK" not in tags([1000.0] * 60)


def test_the_range_ends_with_the_setup():
    import math
    from phasemap.engine import setup_engine
    src = open(setup_engine.__file__, encoding="utf-8").read()
    reset = src[src.index("    def _reset(self, i: int) -> None:"):]
    reset = reset[:reset.index("\n    def ", 10)]
    assert "self.box_low = math.nan" in reset and "self.box_high = math.nan" in reset
    assert math.isnan(setup_engine.SetupEngine.__dataclass_fields__["box_low"].default)


# ── ruleset 1.4.1 (owner, 2026-12-24) ────────────────────────────────────────

def _quiet_then_wild(ending):
    """200 trend bars, a 60-bar quiet range nothing sweeps, then 50 wide bars
    well above it (the quiet range ends on bar 265 with no setup)."""
    from phasemap.tests import synth
    vol = synth.VOL
    return synth.bars_df(synth.trend(200, 0.70, 0.0015, 0.020, vol)
                         + synth.trend(60, 1.00, 0.0002, 0.004, vol)
                         + synth.trend(50, 1.10, 0.012, 0.050, vol) + ending)


def _bull_engine(df):
    from phasemap.engine.indicators import compute_indicators
    from phasemap.engine.setup_engine import SetupEngine
    ind = compute_indicators(df)
    eng = SetupEngine(ind=ind, bull=True)
    eng.process()
    return eng, ind


def test_a_quiet_range_that_ends_without_a_setup_is_dropped():
    import math
    from phasemap.tests import synth
    # no sweep after the range: nothing of it is left
    eng, ind = _bull_engine(_quiet_then_wild([]))
    assert [s for _, s in eng.state_log] == ["TRAP_SET", "NEUTRAL"]
    assert math.isnan(eng.box_low) and math.isnan(eng.box_high)
    # a sweep 45 bars later takes the 40 bars before it, not the range that
    # ended (1.0008 to 1.198 before 1.4.1)
    key = 1.10 + 0.012 * 10 - 0.050            # the 40-bar low at the sweep bar
    last = 1.10 + 0.012 * 50
    sweep = (last, last + 0.005, key - 0.03, last - 0.02, synth.VOL)
    eng, ind = _bull_engine(_quiet_then_wild([sweep]))
    assert eng.state_log[-2:] == [(265, "NEUTRAL"), (310, "SWEPT")]
    assert (eng.box_low, eng.box_high) == (float(ind.box_low[310]), float(ind.box_high[310]))
    assert eng.box_low > 1.15


def test_a_quiet_range_that_ends_on_its_sweep_bar_is_kept():
    from phasemap.tests import synth
    vol = synth.VOL
    up = synth.trend(60, 0.98, 0.004, 0.020, vol)
    key = 0.98 + 0.004 * 20 - 0.020
    sweep = (1.20, 1.205, key - 0.03, 1.19, vol)
    eng, ind = _bull_engine(synth.bars_df(synth.base_to_box() + up + [sweep]))
    assert eng.state_log[-3:] == [(276, "TRAP_SET"), (320, "NEUTRAL"), (320, "SWEPT")]
    # the range as it stood on its last quiet bar, as before 1.4.1
    assert (eng.box_low, eng.box_high) == (float(ind.box_low[319]), float(ind.box_high[319]))


def test_no_halt_tag_on_a_name_the_feed_has_no_volume_for():
    import datetime as dt
    from types import SimpleNamespace
    from phasemap.config import CONFIG
    from phasemap.engine.scanner import module0_tags
    n = CONFIG.halt_gap_days + 1
    days = [dt.date(2026, 6, 1) + dt.timedelta(days=i) for i in range(300)]
    def tags(vol, dates=days):
        return module0_tags(SimpleNamespace(turnover20=[1e12], dates=dates, volume=vol))
    assert "HALT_RISK" not in tags([0.0] * 300)                 # no volume on any bar
    assert "HALT_RISK" not in tags([float("nan")] * 300)
    assert "HALT_RISK" in tags([1000.0] + [0.0] * 299)          # it traded once, then stopped
    assert "HALT_RISK" in tags([1000.0] * (300 - n) + [0.0] * n)
    # a gap in the dates is still a halt, volume or none
    gapped = days[:-1] + [days[-1] + dt.timedelta(days=CONFIG.halt_gap_days + 1)]
    assert "HALT_RISK" in tags([0.0] * 300, gapped)


def _band_cases():
    import json
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    return json.loads((root / "tests" / "fixtures" / "phasemap_band_cases.json")
                      .read_text(encoding="utf-8"))["cases"]


def test_a_band_prints_one_price_when_it_is_one_price_wide_and_the_floor_plainly():
    from phasemap.narrate.renderer import fmt_band, fmt_edges
    for c in _band_cases():
        assert fmt_band(c["low"], c["high"]) == c["py"], c["what"]
    assert fmt_edges(1e-08, 0.0015) == ("0.00000001", "0.00150")
    assert fmt_edges(None, 1.0) == ("?", "1.000")


def test_the_page_prints_bands_with_the_engines_two_numbers():
    import pathlib
    import re
    from phasemap.config import CONFIG, PRICE_SIG_FIGS
    root = pathlib.Path(__file__).resolve().parents[2]
    js = (root / "public" / "js" / "phasemap-shared.js").read_text(encoding="utf-8")
    assert int(re.search(r"const PUBLISH_DP = (\d+);", js).group(1)) == CONFIG.price_decimals
    assert int(re.search(r"const PUBLISH_SIG = (\d+);", js).group(1)) == PRICE_SIG_FIGS
    # the ladder and the chart's zone tip print through it
    assert "${fmtBand(z.low, z.high)}" in js
    chart = (root / "public" / "js" / "chart.js").read_text(encoding="utf-8")
    assert "${pb(z.low, z.high)}" in chart and "${pf(z.low)}–${pf(z.high)}" not in chart


def test_a_card_never_says_a_range_of_two_equal_prices():
    from phasemap.narrate.renderer import render, render_next
    from phasemap.narrate.templates import NEXT_EVIDENCE, TEMPLATES
    # zone bands go through fmt_band. The one pair left is the trap card's
    # resting orders, which are not a zone and keep their 1.4.0 wording.
    for tpl in list(TEMPLATES.values()) + list(NEXT_EVIDENCE.values()):
        rest = tpl.replace("{cluster_low}–{cluster_high}", "")
        assert "_low}" not in rest and "_high}" not in rest
    zones = [
        {"id": "demand", "type": "DEMAND", "low": 0.11, "high": 0.110001, "status": "TESTED"},
        {"id": "inv_hard", "type": "INVALIDATION_HARD", "low": 1e-06, "high": 0.11,
         "status": "UNTESTED"},
        {"id": "inv_soft", "type": "INVALIDATION_MOMENTUM", "low": 0.118, "high": 0.118001,
         "status": "UNTESTED"},
        {"id": "t1", "type": "TARGET", "low": 0.14, "high": 0.15, "status": "UNTESTED",
         "sources": ["prior_high"]},
    ]
    rec = {"ticker": "TST", "direction": "bullish", "state": "RUNNING", "zones": zones,
           "metrics": {"close": 0.125, "sweep_date": "2026-12-01",
                       "displacement_date": "2026-12-02"}}
    text = render(rec)
    assert "pullbacks hold above the 0.118 area" in text
    assert "daily close below 0.000001." in text
    assert "0.118–0.118" not in text and "0.00000100" not in text
    assert render_next(rec).startswith("pullbacks staying above 0.118; next objective the "
                                       "0.140–0.150 zone (T1)")
    trap = {"ticker": "TST", "direction": "bullish", "state": "TRAP_SET", "zones": [],
            "metrics": {"bars_in_box": 12, "box_height_pct": 0.05,
                        "cluster_low": 0.11, "cluster_high": 0.11}}
    assert "Equal lows are resting at 0.110–0.110 " in render(trap)      # unchanged
    assert render_next(trap).startswith("a run of the 0.110–0.110 lows that closes back above")
