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
