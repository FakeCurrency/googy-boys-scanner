"""VIVEK (5.0-style) engine + autonomous-bot decision logic.

Covers the 200-SMA reaction engine (grading + level construction) and the bot's
take/skip rules, sizing (0.25–0.5% risk, ≤5× leverage) and the TP1/TP2/TP3
scale-out + SL-movement management.
"""

import pathlib
import re

import numpy as np
import pandas as pd
import pytest

from scanner import config, vivek
from scanner.broker import vivek_bot

pytestmark = pytest.mark.risk


def _frame(kind="long_bounce", seed=7):
    rs = np.random.RandomState(seed)
    close = 100 + np.cumsum(rs.normal(0, 0.2, 340))
    close = close - (close.mean() - 100)                       # 200 SMA region ~100
    if kind == "long_bounce":
        close[-14:-4] = np.linspace(close[-15], 99.0, 10)       # dip to the level
        close[-4:] = np.linspace(99.0, 101.5, 4)                # bounce up
    elif kind == "short_reject":
        close[-14:-4] = np.linspace(close[-15], 101.0, 10)
        close[-4:] = np.linspace(101.0, 98.3, 4)                # reject down
    return pd.DataFrame({"Open": close * 0.999, "High": close * 1.01,
                         "Low": close * 0.99, "Close": close, "Volume": 2e6},
                        index=pd.date_range("2021-01-01", periods=340, freq="D"))


# ── engine ────────────────────────────────────────────────────────────────────

def test_long_bounce_is_graded_and_levels_ordered():
    df = _frame("long_bounce")
    sig = vivek.evaluate(df)
    assert sig is not None and sig["direction"] == "long"
    pts, grade, fired = vivek.score_and_grade(sig)
    assert grade in ("A+", "A", "B+", "WATCH")
    lv = vivek.compute_levels(df, sig)
    assert lv["stop"] < lv["entry"] < lv["tp1"] < lv["tp2"] < lv["tp3"]
    assert lv["scale"] == config.VIVEK_TP_SCALE_LONG


def test_short_reject_levels_mirror():
    sig = vivek.evaluate(_frame("short_reject"))
    assert sig is not None and sig["direction"] == "short"
    lv = vivek.compute_levels(_frame("short_reject"), sig)
    assert lv["stop"] > lv["entry"] > lv["tp1"] > lv["tp2"] > lv["tp3"]
    assert lv["scale"] == config.VIVEK_TP_SCALE_SHORT


def test_far_from_sma_is_no_setup():
    rs = np.random.RandomState(1)
    close = np.linspace(50, 200, 340) + rs.normal(0, 1, 340)   # price way above its SMA200
    df = pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99,
                       "Close": close, "Volume": 1e6},
                      index=pd.date_range("2021-01-01", periods=340, freq="D"))
    assert vivek.evaluate(df) is None


def test_vivek_reuses_caller_frames_no_second_download(monkeypatch):
    """When the runner passes deep frames, VIVEK must NOT re-download them.

    NARROWED 2026-09-19, deliberately. This used to ban EVERY call to download(),
    which was the same thing as the real invariant right up until the 4H pass
    existed: that pass fetches HOURLY bars, which the caller never provides and
    which the daily frames cannot supply, so banning it outright would forbid a
    different dataset rather than the duplicate work this test is about. The
    property that matters is unchanged and still enforced below -- the DAILY
    frames the caller handed in must not be fetched a second time.
    """
    from scanner import scan
    calls = []

    def guard(tickers, *a, **k):
        interval = k.get("interval", "1d")
        if interval == "1d":
            pytest.fail("VIVEK re-downloaded the daily frames despite being given them")
        calls.append(interval)
        return {}                                    # hourly pass degrades to no 4H plans

    monkeypatch.setattr(scan, "download", guard)
    uni = [{"yf": "BHP.AX", "symbol": "BHP", "name": "BHP Group", "sector": "Materials"}]
    frames = {"BHP.AX": _frame("long_bounce")}
    out = scan.scan_vivek_market("asx", universe=uni, frames=frames,
                                 progress=False)
    assert out["scanned"] == 1                      # used the provided frame
    assert out["setup_type"] == "vivek"
    assert all(i != "1d" for i in calls), "only non-daily (4H) pulls may be added"


def test_vivek_payload_carries_freshness_and_schema_stamp():
    """Output must stamp schema_version, code_sha and coverage so the UI can
    show data age / coverage and detect an old-build dataset. The empty PULSE
    key is gone (REFINE200 #72: nothing read it)."""
    from scanner import scan
    uni = [{"yf": "BHP.AX", "symbol": "BHP", "name": "BHP Group", "sector": "Materials"},
           {"yf": "CBA.AX", "symbol": "CBA", "name": "Commonwealth Bank", "sector": "Financials"}]
    frames = {"BHP.AX": _frame("long_bounce")}        # only 1 of 2 names "downloaded"
    out = scan.scan_vivek_market("asx", universe=uni, frames=frames,
                                 progress=False)
    assert out["schema_version"] == config.VIVEK_SCHEMA_VERSION
    assert "code_sha" in out                          # may be "" off a git checkout
    assert out["downloaded"] == 1 and out["universe_size"] == 2
    assert out["coverage_pct"] == 50
    assert "pulse" not in out and "sector_counts" not in out


def test_grade_ladder_reaches_each_tier():
    from scanner.grading import grade_from_points
    assert grade_from_points(9, config.VIVEK_GRADE_CUTOFFS) == "A+"
    assert grade_from_points(6, config.VIVEK_GRADE_CUTOFFS) == "A"
    assert grade_from_points(4, config.VIVEK_GRADE_CUTOFFS) == "B+"
    assert grade_from_points(3, config.VIVEK_GRADE_CUTOFFS) == "WATCH"
    assert grade_from_points(1, config.VIVEK_GRADE_CUTOFFS) is None


# ── #1 structural take-profits (real R:R, not a constant) ───────────────────────

def _spiked_frame(highs):
    """60 daily bars flat at 100, with isolated High spikes at given (idx, value)."""
    n = 60
    o = np.full(n, 100.0); hi = np.full(n, 100.0); lo = np.full(n, 99.9); cl = np.full(n, 100.0)
    for idx, val in highs:
        hi[idx] = val
    return pd.DataFrame({"Open": o, "High": hi, "Low": lo, "Close": cl, "Volume": 1e6},
                        index=pd.date_range("2021-01-01", periods=n, freq="D"))


def test_structural_targets_land_on_prior_resistance():
    df = _spiked_frame([(20, 103.0), (40, 107.0)])     # two clean resistances above entry
    tgts = vivek._structural_targets(df, "long", entry=100.0, risk=1.0)
    assert tgts == [103.0, 107.0]                      # ordered away from entry, real pivots


def test_compute_levels_uses_structure_and_rr_varies():
    df = _spiked_frame([(20, 103.0), (40, 107.0)])
    sig = {"direction": "long", "close": 100.0, "atr": 0.1,
           "swing_low": 99.1, "swing_high": 100.0, "level": 99.2}
    lv = vivek.compute_levels(df, sig)
    assert lv["stop"] == pytest.approx(99.0)           # min(swing_low, level) − ATR buffer
    assert lv["tp1"] == pytest.approx(103.0)           # TP1/TP2 sit on the real pivots
    assert lv["tp2"] == pytest.approx(107.0)
    assert lv["tp3"] > lv["tp2"]                       # fallback placed beyond the last
    assert lv["rr"] == pytest.approx(7.0)              # (107−100)/1 — NOT the old constant 3.0
    assert lv["structural_tps"] == 2


def test_targets_fall_back_to_r_multiples_without_structure():
    df = _spiked_frame([])                              # nothing above entry
    sig = {"direction": "long", "close": 100.0, "atr": 0.1,
           "swing_low": 99.1, "swing_high": 100.0, "level": 99.2}
    lv = vivek.compute_levels(df, sig)
    assert lv["structural_tps"] == 0
    assert lv["stop"] < lv["entry"] < lv["tp1"] < lv["tp2"] < lv["tp3"]


def test_short_targets_never_go_negative():
    # A penny-stock short with a wide stop would push an R-multiple TP below zero.
    df = _spiked_frame([])                              # no structure → R-multiple fallback
    sig = {"direction": "short", "close": 0.12, "atr": 0.04,
           "swing_low": 0.10, "swing_high": 0.121, "level": 0.121}
    lv = vivek.compute_levels(df, sig)
    assert lv["tp1"] > 0 and lv["tp2"] > 0 and lv["tp3"] > 0          # no negative prices
    assert lv["stop"] > lv["entry"] > lv["tp1"] > lv["tp2"] > lv["tp3"]   # still ordered


# ── #2 selectivity gate ─────────────────────────────────────────────────────────

def test_gate_keeps_armed_high_rr_setup():
    grade, notes = vivek.gate_grade("A+", rr=3.0, armed=True)
    assert grade == "A+" and notes == []


def test_gate_demotes_when_not_armed():
    grade, notes = vivek.gate_grade("A", rr=3.0, armed=False)
    assert grade == "B+" and any("WATCHING" in n for n in notes)


def test_gate_demotes_low_rr():
    grade, notes = vivek.gate_grade("A+", rr=1.0, armed=True)
    assert grade == "B+" and any("R:R" in n for n in notes)


def test_the_low_rr_chip_shows_the_number_that_missed():
    """1.49 printed as 1.5 reads as meeting the 1.5 it was marked down for."""
    assert vivek.gate_grade("A+", rr=1.49) == ("B+", ["LOW R:R (1.49)"])


def test_gate_leaves_lower_grades_untouched():
    assert vivek.gate_grade("B+", rr=1.0, armed=False) == ("B+", [])
    assert vivek.gate_grade("WATCH", rr=0.5, armed=False) == ("WATCH", [])


# ── grade hysteresis (reduce A+↔A churn from tiny scan-to-scan data wobble) ──────

def test_hysteresis_holds_prior_grade_within_margin():
    # was A+ (cutoff 8); score wobbled to 7 (one below) → held at A+
    assert vivek.apply_grade_hysteresis(7, "A", "A+") == ("A+", 1)


def test_hysteresis_demotes_once_clearly_below():
    # score 6 is more than the 1-point margin below the A+ cutoff → demote
    assert vivek.apply_grade_hysteresis(6, "A", "A+") == ("A", 0)
    # and a two-tier drop is never held by a one-point margin
    assert vivek.apply_grade_hysteresis(5, "B+", "A+") == ("B+", 0)


def test_hysteresis_never_holds_back_a_promotion():
    assert vivek.apply_grade_hysteresis(9, "A+", "A") == ("A+", 0)


def test_hysteresis_noop_without_prior_or_when_unchanged():
    assert vivek.apply_grade_hysteresis(7, "A", None) == ("A", 0)
    assert vivek.apply_grade_hysteresis(8, "A+", "A+") == ("A+", 0)
    assert vivek.apply_grade_hysteresis(7, "A", "A+", margin=0) == ("A", 0)   # disabled


# ── forming-bar gate (pin scans to COMPLETED daily bars) ────────────────────────

def test_bar_is_forming_intraday_vs_after_close_and_prior_day():
    from scanner import scan
    from zoneinfo import ZoneInfo
    import datetime as _dt
    tz = ZoneInfo("Australia/Sydney")
    today = _dt.date(2026, 6, 26)
    # today's bar is forming intraday (before the 16:00 close), complete after it
    assert scan._bar_is_forming("asx", today, _dt.datetime(2026, 6, 26, 11, 0, tzinfo=tz)) is True
    assert scan._bar_is_forming("asx", today, _dt.datetime(2026, 6, 26, 16, 30, tzinfo=tz)) is False
    # a prior day's bar is always complete
    assert scan._bar_is_forming("asx", _dt.date(2026, 6, 25), _dt.datetime(2026, 6, 26, 11, 0, tzinfo=tz)) is False


def test_bar_is_forming_crypto_until_utc_midnight():
    from scanner import scan
    from zoneinfo import ZoneInfo
    import datetime as _dt
    tz = ZoneInfo("UTC")
    assert scan._bar_is_forming("crypto", _dt.date(2026, 6, 26), _dt.datetime(2026, 6, 26, 23, 0, tzinfo=tz)) is True
    assert scan._bar_is_forming("crypto", _dt.date(2026, 6, 25), _dt.datetime(2026, 6, 26, 1, 0, tzinfo=tz)) is False


# ── trigger model + per-timeframe plans ─────────────────────────────────────────

def test_long_reclaim_trigger_fires_and_arms():
    """Price pierced the level then closed back above it on the last bar → reclaim."""
    df = _frame("long_bounce")
    sig = vivek.evaluate(df)
    # The signal itself: a long reacting AT its level (the reclaim's premise).
    assert sig is not None
    assert sig["direction"] == "long" and sig["at_level"] is True
    assert sig["reaction"] == "bounce"
    plan = vivek.build_tf_plan(df, "long")
    assert plan is not None
    # The dip-then-bounce fixture closes back above its ~100 level → an armed reclaim.
    assert plan["armed"] is True
    assert plan["entry_trigger"] in ("reclaim", "retest", "break")
    assert plan["trigger_bar"] is not None
    assert plan["stop"] < plan["entry"] < plan["tp1"] < plan["tp2"] < plan["tp3"]


def test_break_trigger_requires_volume():
    """A close beyond the prior pivot only triggers `break` with volume support."""
    n = 60
    # Gently declining highs so there is exactly one clean prior pivot (the 103
    # spike) — a flat plateau would make every bar a pivot under the >= rule.
    hi = np.linspace(102.0, 100.2, n); hi[40] = 103.0
    lo = hi - 0.6; o = hi - 0.3; cl = hi - 0.3
    # Last bar trades well ABOVE the level (low 102) so it neither pierces nor
    # retests it — only a structure break is eligible.
    o[-1] = 102.5; lo[-1] = 102.0; cl[-1] = 104.0; hi[-1] = 104.5
    vol = np.full(n, 1e6)
    df = pd.DataFrame({"Open": o, "High": hi, "Low": lo, "Close": cl, "Volume": vol},
                      index=pd.date_range("2021-01-01", periods=n, freq="D"))
    assert vivek.detect_trigger(df, "long", level=99.0) is None    # volume == average → no break
    df.iloc[-1, df.columns.get_loc("Volume")] = 2e6                # 2x average
    trig = vivek.detect_trigger(df, "long", level=99.0)
    assert trig is not None and trig["type"] == "break" and trig["entry"] == pytest.approx(103.0)


def test_watching_setup_not_armed():
    """Price sitting above the level with no pierce/retest/break → WATCHING."""
    n = 60
    cl = np.full(n, 105.0); o = cl.copy(); hi = cl * 1.001; lo = cl * 0.999
    df = pd.DataFrame({"Open": o, "High": hi, "Low": lo, "Close": cl, "Volume": np.full(n, 1e6)},
                      index=pd.date_range("2021-01-01", periods=n, freq="D"))
    assert vivek.detect_trigger(df, "long", level=99.0) is None
    plan = vivek.build_tf_plan(df, "long")
    assert plan is not None and plan["armed"] is False and plan["entry_trigger"] is None


def test_build_plans_emits_daily_3day_and_weekly():
    df = _frame("long_bounce")
    sig = vivek.evaluate(df)
    plans = vivek.build_plans(df, sig)
    assert "1D" in plans                                   # daily always present
    assert "3D" in plans                                   # 3-Day plan (its own 200-SMA reaction)
    assert "1W" in plans                                   # 340 daily bars → enough weeks
    for p in plans.values():
        assert p["stop"] < p["entry"] < p["tp1"] < p["tp2"] < p["tp3"]
        assert "armed" in p and "level" in p
    # the 3-Day plan is its OWN timeframe (coarser than daily, finer than weekly).
    assert plans["1W"]["sma_window"] < plans["3D"]["sma_window"] < plans["1D"]["sma_window"]
    markers = vivek.build_markers(plans)
    assert set(markers) == set(plans)                      # one marker list per plan TF


def test_a_plan_and_its_detail_carry_what_is_read_and_no_dead_weight():
    """Both are published for every setup, in a file each scan commits. A quarter
    of it was fields nothing read (2026-12-21)."""
    def reads(page, fn, var):
        src = (pathlib.Path(__file__).resolve().parents[1] / "public" / "js" / page).read_text(encoding="utf-8")
        body = re.search(rf"  function {fn}\(.*?\n  }}\n", src, re.S).group(0)
        return set(re.findall(rf"\b{var}\.(\w+)", body))

    df = _frame("long_bounce")
    sig = vivek.evaluate(df)
    plan = vivek.build_plans(df, sig)["1D"]
    # In Python: the summary's plan (direction), the markers and the bot's book
    # row (reaction_bar, trigger_bar), the deck row's short-history note.
    in_python = {"direction", "reaction_bar", "trigger_bar", "sma_window", "sma_proxy"}
    assert set(plan) == reads("chart.js", "normalizePlan", "p") | in_python
    assert set(vivek.build_detail(sig, plan)) == (
        reads("app.js", "detailHtmlVivek", "d") | {"setup_type"})


def test_3day_bins_are_epoch_anchored():
    # Epoch anchoring keeps the Python 3-Day plan aligned with the chart's
    # bucketBars(daily, 3·86400): every bin start is a whole multiple of 3 days.
    df = _frame("long_bounce")
    d3 = vivek._resample_3day_ohlc(df)
    assert d3 is not None and len(d3)
    days = [ts.normalize().value // 86_400_000_000_000 for ts in d3.index]
    assert all(x % 3 == 0 for x in days)


# ── entry-type categories (filter chips) ────────────────────────────────────────

def test_entry_types_classify_each_interaction():
    assert "reclaim" in vivek.entry_types({"reaction": "bounce", "at_level": True, "structure": 0.4})
    assert "reclaim" in vivek.entry_types({"reaction": "reject", "at_level": False, "structure": 0.2})
    assert "retest" in vivek.entry_types({"reaction": "hold", "at_level": True, "structure": 0.6})
    assert "break" in vivek.entry_types({"reaction": "hold", "at_level": False, "structure": 0.9})


def test_entry_types_always_returns_at_least_one():
    assert vivek.entry_types({"reaction": "fade", "at_level": False, "structure": 0.1}) == ["retest"]


# ── the explanation in the expanded row ─────────────────────────────────────────

def _story(entry, stop, tp1, tp2, tp3, **sig):
    sig = {"direction": "long", "reaction": "bounce", "level_tf": "weekly", "level": entry,
           "dist_pct": 0.5, "confluence": False, "structure": 0.8, **sig}
    lv = {"entry": entry, "stop": stop, "tp1": tp1, "tp2": tp2, "tp3": tp3,
          "scale": config.VIVEK_TP_SCALE_LONG, "structural_tps": 3,
          "rr": round(abs(tp2 - entry) / abs(entry - stop), 2)}
    return vivek.narrative("X", sig, lv)


def test_the_explanation_moves_the_stop_where_the_engine_moves_it():
    pos = _pos()
    vivek_bot.manage_position(pos, price=112.5)               # as the journal calls it
    assert pos["tp2_hit"] is True and pos["stop"] == pos["tp1"]
    for direction in ("long", "short"):
        text = _story(100.0, 96.0, 106.0, 112.0, 120.0, direction=direction)
        assert "break-even at TP1, then to TP1 at TP2." in text
        assert "support" not in text.split("Scale")[1]


def test_the_explanation_prints_each_price_at_its_own_size():
    """Four decimals on everything read $0.0000 for a sub-cent coin and
    $381.2000 for a stock."""
    text = _story(381.2, 360.1234, 402.0, 423.3, 440.0)
    assert "enter $381.20, stop $360.12 " in text and "TP2 $423.30 /" in text
    text = _story(3.45e-06, 3.2e-06, 3.7e-06, 3.95e-06, 4.2e-06)
    assert "$0.0000 " not in text and "$0.0000," not in text
    assert "enter $0.00000345" in text and "stop $0.00000320" in text


# ── bot: take / skip (A+ only, plan-based, entry-type labelled) ─────────────────

def _bplan(**kw):
    # 1D BREAK by default — one of the four entry cells (2026-09-21); a 1D
    # reclaim is not a cell and the bot would skip it with no_cell_plan.
    p = {"armed": True, "entry_trigger": "break", "entry": 100.0, "stop": 96.0,
         "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "rr": 3.0, "scale": config.VIVEK_TP_SCALE_LONG}
    p.update(kw)
    return p


def _row(**kw):
    plans = kw.pop("plans", None) or {"1D": _bplan()}
    r = {"symbol": "BHP", "dir": "LONG", "grade": "A+", "entry_types": ["break"], "plans": plans}
    r.update(kw)
    return r


def test_bot_takes_a_plus_and_labels_entry_type():
    d = vivek_bot.evaluate_setup(_row())
    assert d["take"] is True and d["direction"] == "long" and d["timeframe"] == "1D"
    assert d["entry_type"] == "break"
    assert d["entry_type_label"] == vivek_bot.ENTRY_TYPE_LABEL["break"]


def test_bot_takes_A_and_A_plus_and_nothing_below():
    """Owner ruling 2026-09-21: the bot takes what the HIGH CONVICTION list
    takes — A and A+. B+ / WATCH never."""
    assert vivek_bot.evaluate_setup(_row(grade="A"))["take"] is True
    for g in ("B+", "WATCH"):
        d = vivek_bot.evaluate_setup(_row(grade=g))
        assert d["take"] is False and d["code"] == "grade_excluded"


def test_bot_walks_the_cells_weekly_first_and_falls_through():
    # Weekly armed on a cell trigger → trade the Weekly plan.
    d = vivek_bot.evaluate_setup(_row(plans={"1D": _bplan(entry_trigger="break"),
                                             "1W": _bplan(entry_trigger="break")}))
    assert d["timeframe"] == "1W" and d["entry_type"] == "break"
    # Weekly NOT armed → fall through to the Daily plan.
    d = vivek_bot.evaluate_setup(_row(plans={"1D": _bplan(entry_trigger="break"), "1W": _bplan(armed=False)}))
    assert d["timeframe"] == "1D"
    # Weekly armed on a RETEST (no cell) does not block the row: the 1D break is taken.
    d = vivek_bot.evaluate_setup(_row(plans={"1W": _bplan(entry_trigger="retest"),
                                             "1D": _bplan(entry_trigger="break")}))
    assert d["take"] is True and d["timeframe"] == "1D" and d["entry_type"] == "break"
    # hc4-3 (owner, 2026-12-22): the 3D reclaim is no longer a cell.
    d = vivek_bot.evaluate_setup(_row(plans={"1W": _bplan(entry_trigger="retest"),
                                             "3D": _bplan(entry_trigger="reclaim")}))
    assert d["take"] is False
    # 1D reclaim / 3D break are NOT cells.
    for plans in ({"1D": _bplan(entry_trigger="reclaim")}, {"3D": _bplan(entry_trigger="break")}):
        d = vivek_bot.evaluate_setup(_row(plans=plans))
        assert d["take"] is False and d["code"] == "no_cell_plan", plans


def test_bot_skips_when_no_armed_plan():
    d = vivek_bot.evaluate_setup(_row(plans={"1D": _bplan(entry_trigger="break", armed=False)}))
    assert d["take"] is False and d["code"] == "no_cell_plan"


def test_bot_skips_low_rr_and_bad_order():
    assert vivek_bot.evaluate_setup(_row(plans={"1D": _bplan(rr=1.0)}))["code"] == "low_rr"
    assert vivek_bot.evaluate_setup(_row(plans={"1D": _bplan(tp1=95.0)}))["code"] == "bad_level_order"


def test_entry_type_label_flows_into_the_ticket():
    out = vivek_bot.plan_trade(_row(), equity=10_000, market="asx")
    assert out["plan"]["entry_type"] == "break"
    assert out["plan"]["entry_type_label"] == vivek_bot.ENTRY_TYPE_LABEL["break"]
    assert out["plan"]["timeframe"] == "1D" and out["plan"]["grade"] == "A+"


# ── bot: sizing + per-market leverage ─────────────────────────────────────────

# notional_target=0 forces the RISK-% path regardless of config. Since
# 2026-07-28 the config default is fixed-notional sizing, so these three tests
# would otherwise be silently re-testing the other mode. Fixed mode has its own
# file: tests/test_fixed_notional.py.

def test_sizing_risks_configured_pct():
    s = vivek_bot.size_position(10_000, entry=100, stop=96, risk_pct=0.25,
                                notional_target=0)
    assert s["risk_usd"] == pytest.approx(25.0) and s["units"] == pytest.approx(6.25)
    assert s["sizing_mode"] == "risk_pct"


def test_sizing_risk_clamped_to_quarter_to_half_band():
    assert vivek_bot.size_position(10_000, 100, 90, risk_pct=2.0,
                                   notional_target=0)["risk_pct"] == 0.5    # clamp high
    assert vivek_bot.size_position(10_000, 100, 90, risk_pct=0.1,
                                   notional_target=0)["risk_pct"] == 0.25   # clamp low


def test_leverage_is_5x_stocks_and_3x_crypto():
    # A tiny stop implies huge notional → leverage caps at the per-market max.
    # (Tested at the sizing layer: plan_trade now rejects sub-1% stops outright
    # via the stop_too_tight volatility floor — see test_vivek_bot_gates.py.)
    asx = vivek_bot.size_position(10_000, 100, 99.99, max_leverage=5, notional_target=0)
    cry = vivek_bot.size_position(10_000, 100, 99.99, max_leverage=3, notional_target=0)
    assert asx["leverage"] <= 5 + 1e-9 and asx["leverage_capped"]
    assert cry["leverage"] <= 3 + 1e-9 and cry["leverage_capped"]
    # plan_trade stamps the per-market leverage target on a normal-width plan
    plan = vivek_bot.plan_trade(_row(), 10_000, market="crypto")["plan"]
    assert plan["leverage_target"] == 3
    # ...and refuses the pathological stop that used to force the cap
    tight = {"1D": _bplan(stop=99.99, tp1=101, tp2=102, tp3=103)}
    out = vivek_bot.plan_trade(_row(plans=tight), 10_000, market="asx")
    assert out["plan"] is None and out["code"] == "stop_too_tight"


# ── bot: live management (scale-outs + SL movement) ──────────────────────────

def _pos():
    return {"symbol": "BHP", "direction": "long", "entry": 100.0, "stop": 96.0,
            "tp1": 106.0, "tp2": 112.0, "tp3": 120.0,
            "scale": config.VIVEK_TP_SCALE_LONG}


def test_tp1_books_and_moves_sl_to_breakeven():
    pos = _pos()
    acts = vivek_bot.manage_position(pos, price=106.5)
    assert pos["tp1_hit"] is True and pos["stop"] == 100.0     # SL → break-even
    assert any(a["action"] == "scale" and a["tp"] == "TP1" for a in acts)
    assert any(a["action"] == "sl" and a["to"] == "breakeven" for a in acts)


def test_tp2_moves_sl_below_support():
    pos = _pos()
    pos["tp1_hit"] = True
    pos["stop"] = 100.0
    acts = vivek_bot.manage_position(pos, price=112.5, support=108.0)
    assert pos["tp2_hit"] is True and pos["stop"] == 108.0     # SL → new support
    assert any(a["action"] == "scale" and a["tp"] == "TP2" for a in acts)


def test_sl_never_moves_against_the_trade():
    pos = _pos()
    pos["tp1_hit"] = True
    pos["stop"] = 105.0                                        # already trailed up past entry
    vivek_bot.manage_position(pos, price=112.5, support=103.0) # support is BELOW current SL
    assert pos["stop"] == 105.0, "SL must not move down on a long"


def test_short_management_mirrors():
    pos = {"symbol": "X", "direction": "short", "entry": 100.0, "stop": 104.0,
           "tp1": 94.0, "tp2": 88.0, "tp3": 80.0, "scale": config.VIVEK_TP_SCALE_SHORT}
    vivek_bot.manage_position(pos, price=93.0)                 # TP1 hit (price fell)
    assert pos["tp1_hit"] is True and pos["stop"] == 100.0     # SL → break-even (down)


def _short_plan(**kw):
    p = {"armed": True, "entry_trigger": "break", "entry": 100.0, "stop": 104.0,
         "tp1": 94.0, "tp2": 88.0, "tp3": 80.0, "rr": 3.0, "scale": config.VIVEK_TP_SCALE_SHORT}
    p.update(kw)
    return p


def _long(sym):
    return _row(symbol=sym)


def _short(sym):
    return _row(symbol=sym, dir="SHORT", plans={"1D": _short_plan()})


# ── bot: book rules (A+ only, per-market cap, short-slot reserve) ───────────────

@pytest.fixture
def shorts_on(monkeypatch):
    """Enable the (default-off) short machinery so the reservation tests still
    exercise it — the bot ships long-only, but the logic is retained."""
    monkeypatch.setattr(config, "VIVEK_BOT_ALLOW_SHORTS", True)
    monkeypatch.setattr(config, "VIVEK_BOT_MIN_SHORTS", 4)


@pytest.fixture
def small_book(monkeypatch):
    """Pin a 10-position per-market cap for the book-size tests.

    These tests are about the MECHANISM — a full book refuses, existing
    positions seed the counters, the short slots stay reserved — not about
    whatever number config happens to carry. Hardcoding that number is exactly
    what went stale when the owner raised the book to 30 total on 2026-07-28,
    so they now set their own small cap and read it back from this fixture.
    The live shape is pinned once, deliberately, in
    tests/test_vivek_bot_global_cap.py.
    """
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_POSITIONS", 10)
    return 10


def test_decide_is_long_only_by_default():
    out = vivek_bot.decide([_short("S1"), _short("S2"), _long("L1")], equity=10_000, market="asx")
    assert out["summary"]["taken"] == 1 and out["plans"][0]["plan"]["direction"] == "long"
    assert out["summary"]["skip_reasons"].get("shorts_disabled") == 2


def test_decide_takes_A_and_A_plus_only():
    rows = [_long("A1"), _row(symbol="A2", grade="A"), _row(symbol="A3", grade="WATCH"),
            _row(symbol="A4", grade="B+")]
    out = vivek_bot.decide(rows, equity=10_000, market="asx")
    assert out["summary"]["taken"] == 2
    assert [p["plan"]["symbol"] for p in out["plans"]] == ["A1", "A2"]
    assert out["summary"]["skip_reasons"].get("grade_excluded") == 2


def test_decide_stops_at_the_per_market_cap(shorts_on, small_book):
    cap = small_book
    rows = [_short(f"S{i}") for i in range(cap + 4)]       # shorts only: no long cap in play
    out = vivek_bot.decide(rows, equity=10_000, market="asx")
    assert out["summary"]["taken"] == cap
    assert out["summary"]["skip_reasons"].get("book_full") == 4


def test_decide_reserves_the_short_slots_by_capping_longs(shorts_on, small_book):
    long_cap = small_book - config.VIVEK_BOT_MIN_SHORTS   # 10 − 4 = 6
    rows = [_long(f"L{i}") for i in range(long_cap + 4)]   # only longs on offer
    out = vivek_bot.decide(rows, equity=10_000, market="asx")
    assert out["summary"]["longs"] == long_cap and out["summary"]["shorts"] == 0
    assert out["summary"]["short_bias_met"] is False       # the slots stay empty, not filled by longs
    assert out["summary"]["skip_reasons"].get("long_cap") == 4


def test_decide_fills_the_book_keeping_the_short_minimum(shorts_on, small_book):
    cap, min_shorts = small_book, config.VIVEK_BOT_MIN_SHORTS
    rows = [_long(f"L{i}") for i in range(8)] + [_short(f"S{i}") for i in range(8)]
    out = vivek_bot.decide(rows, equity=10_000, market="asx")
    assert out["summary"]["taken"] == cap
    assert out["summary"]["longs"] == cap - min_shorts and out["summary"]["shorts"] == min_shorts
    assert out["summary"]["short_bias_met"] is True


def test_decide_dedups_symbol():
    out = vivek_bot.decide([_long("BHP"), _long("BHP")], equity=10_000, market="asx")
    assert out["summary"]["taken"] == 1
    assert out["summary"]["skip_reasons"].get("dup_symbol") == 1


def test_decide_passes_market_leverage_through(shorts_on):
    out = vivek_bot.decide([_short("BTC")], equity=10_000, market="crypto")
    assert out["plans"][0]["plan"]["leverage_target"] == 3 and out["plans"][0]["plan"]["market"] == "crypto"


# ── bot: book awareness (caps/short-bias hold ACROSS runs via open_book) ────────

def test_decide_seeds_counts_from_the_existing_book(shorts_on, small_book):
    """An existing book pre-loads the counters so a new run only fills the gap."""
    cap, min_shorts = small_book, config.VIVEK_BOT_MIN_SHORTS
    book = [{"symbol": f"S{i}", "direction": "short"} for i in range(min_shorts)]
    out = vivek_bot.decide([_long(f"L{i}") for i in range(8)],
                           equity=10_000, market="asx", open_book=book)
    # 4 shorts already held → 6 long slots remain; the run adds 6 new longs only.
    assert out["summary"]["existing"] == min_shorts
    assert out["summary"]["taken"] == cap - min_shorts
    assert out["summary"]["total_open"] == cap
    assert out["summary"]["shorts"] == min_shorts and out["summary"]["short_bias_met"] is True


def test_decide_takes_nothing_when_the_book_is_already_full(small_book):
    """A full book means no new entries regardless of incoming setups."""
    book = ([{"symbol": f"S{i}", "direction": "short"} for i in range(4)] +
            [{"symbol": f"L{i}", "direction": "long"} for i in range(small_book - 4)])
    out = vivek_bot.decide([_long("NEW")], equity=10_000, market="asx", open_book=book)
    assert out["summary"]["taken"] == 0
    assert out["summary"]["skip_reasons"].get("book_full") == 1


def test_decide_does_not_re_add_a_held_symbol():
    """One position per symbol holds across runs — a held name is skipped."""
    book = [{"symbol": "BHP", "direction": "long"}]
    out = vivek_bot.decide([_long("BHP")], equity=10_000, market="asx", open_book=book)
    assert out["summary"]["taken"] == 0
    assert out["summary"]["skip_reasons"].get("dup_symbol") == 1


def test_decide_long_cap_counts_existing_longs(shorts_on, small_book):
    """One short of the long cap already open → exactly one more gets in."""
    long_cap = small_book - config.VIVEK_BOT_MIN_SHORTS   # 6
    book = [{"symbol": f"L{i}", "direction": "long"} for i in range(long_cap - 1)]
    out = vivek_bot.decide([_long("L5"), _long("L6")],
                           equity=10_000, market="asx", open_book=book)
    assert out["summary"]["longs"] == long_cap
    assert out["summary"]["taken"] == 1
    assert out["summary"]["skip_reasons"].get("long_cap") == 1


def test_hysteresis_hold_is_bounded_and_direction_aware():
    """The ratchet fix: a hold can't renew itself forever off its own published
    output, and a LONG badge never survives onto a SHORT read."""
    # renews while under the max...
    g, held = vivek.apply_grade_hysteresis(7, "A", "A+", held_runs=0)
    assert (g, held) == ("A+", 1)
    g, held = vivek.apply_grade_hysteresis(7, "A", "A+", held_runs=held)
    assert (g, held) == ("A+", 2)
    g, held = vivek.apply_grade_hysteresis(7, "A", "A+", held_runs=held)
    assert (g, held) == ("A+", 3)
    # ...then the raw grade publishes
    g, held = vivek.apply_grade_hysteresis(7, "A", "A+", held_runs=held)
    assert (g, held) == ("A", 0)
    # direction flip -> fresh grade immediately, no hold
    g, held = vivek.apply_grade_hysteresis(7, "A", "A+",
                                           prev_dir="LONG", cur_dir="SHORT")
    assert (g, held) == ("A", 0)


def test_reclaim_fires_only_on_first_close_back_through():
    """One pierce must arm ONE reclaim — not ~6 consecutive scans with the
    entry drifting to each new close."""
    import pandas as pd
    level = 100.0
    # bars: pierce (close below), first close back above, then drift higher
    lows  = [101, 98,  99.5, 101, 102, 103]
    highs = [103, 102, 103, 104, 105, 106]
    closes = [102, 99,  101, 102, 103, 104]
    vols = [1e6] * 6

    def frame(upto):
        idx = pd.date_range(end="2026-01-10", periods=upto, freq="D")
        return pd.DataFrame({"Open": closes[:upto], "High": highs[:upto],
                             "Low": lows[:upto], "Close": closes[:upto],
                             "Volume": vols[:upto]}, index=idx)

    # bar 2 (close 101, prev close 99 <= level): the FIRST re-close -> fires
    t = vivek.detect_trigger(frame(3), "long", level)
    assert t is not None and t["type"] == "reclaim" and t["entry"] == 101
    # bars 3..5: still above the level with the pierce in lookback -> must NOT
    # re-arm as a fresh reclaim at ever-higher entries
    for upto in (4, 5, 6):
        t = vivek.detect_trigger(frame(upto), "long", level)
        assert t is None or t["type"] != "reclaim", f"re-fired at bar {upto - 1}"
