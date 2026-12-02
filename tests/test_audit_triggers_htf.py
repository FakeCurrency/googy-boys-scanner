"""Audit 2026-12-02 items 4 (B3) and 5 (B1 = PR-5) -- hc4-3 candidates.

Each behaviour change sits behind its own config flag; with the flag False the
engine must reproduce the old output, with it True the new one:

  * VIVEK_BREAK_FRESH_PIVOT  -- a "break" arms only on the FIRST close beyond
    the most recent confirmed pivot; a consumed pivot cannot re-arm.
  * VIVEK_HTF_COMPLETED_BINS -- the 1W / 3D plan frames drop a still-forming
    final bin, decided from the data alone (no wall clock).
"""
import numpy as np
import pandas as pd
import pytest

from scanner import config, vivek
from scanner.broker import vivek_run


# ── item 4: stale-pivot break ───────────────────────────────────────────────

def _frame(highs, closes, vols):
    n = len(highs)
    idx = pd.bdate_range("2026-01-05", periods=n)
    highs = np.asarray(highs, float)
    closes = np.asarray(closes, float)
    return pd.DataFrame({"Open": closes, "High": highs,
                         "Low": np.minimum(closes, highs) - 0.05,
                         "Close": closes, "Volume": np.asarray(vols, float)},
                        index=idx)


def _base():
    """30 quiet bars with ONE confirmed pivot high at 11.0 (bar 20)."""
    pw = config.VIVEK_PIVOT_WINDOW
    highs = [10.0 + 0.001 * i for i in range(30)]          # rising: no pivots
    closes = [h - 0.1 for h in highs]
    highs[20] = 11.0                                        # the pivot
    for k in range(1, pw + 1):                              # confirmed after it
        highs[20 + k] = 10.2
        closes[20 + k] = 10.1
    highs = highs[: 20 + pw + 1]
    closes = closes[: 20 + pw + 1]
    return highs, closes, [1000.0] * len(highs)


def _with_breaks():
    """The first break (bar b1) on volume, three weeks of bars above the pivot
    with rising highs (no newer pivot), then a second volume bar."""
    highs, closes, vols = _base()
    highs.append(11.6); closes.append(11.5); vols.append(5000.0)        # break 1
    first = len(highs)
    for i in range(15):                                                  # 3 weeks
        highs.append(11.7 + 0.01 * i); closes.append(11.6 + 0.01 * i); vols.append(1000.0)
    highs.append(12.0); closes.append(11.95); vols.append(5000.0)       # break 2?
    return highs, closes, vols, first


LEVEL_FAR = 5.0    # keeps reclaim / retest out of the picture


@pytest.mark.parametrize("flag", [False, True])
def test_a_fresh_break_arms_either_way(monkeypatch, flag):
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", flag)
    h, c, v, first = _with_breaks()
    f = _frame(h[:first], c[:first], v[:first])
    t = vivek.detect_trigger(f, "long", LEVEL_FAR)
    assert t == {"type": "break", "entry": 11.0, "bar": first - 1}


def test_flag_off_rearms_the_stale_pivot_as_before(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", False)
    h, c, v, _ = _with_breaks()
    f = _frame(h, c, v)
    t = vivek.detect_trigger(f, "long", LEVEL_FAR)
    assert t == {"type": "break", "entry": 11.0, "bar": len(h) - 1}


def test_flag_on_a_consumed_pivot_does_not_rearm(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", True)
    h, c, v, _ = _with_breaks()
    assert vivek.detect_trigger(_frame(h, c, v), "long", LEVEL_FAR) is None


@pytest.mark.parametrize("flag", [False, True])
def test_a_newer_pivot_then_breaking_arms(monkeypatch, flag):
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", flag)
    pw = config.VIVEK_PIVOT_WINDOW
    h, c, v, _ = _with_breaks()
    h.append(12.5); c.append(12.3); v.append(1000.0)                    # new pivot
    for _ in range(pw):
        h.append(12.1); c.append(12.0); v.append(1000.0)
    h.append(12.8); c.append(12.7); v.append(5000.0)                    # breaks it
    t = vivek.detect_trigger(_frame(h, c, v), "long", LEVEL_FAR)
    assert t == {"type": "break", "entry": 12.5, "bar": len(h) - 1}


# ── item 5: 1W / 3D completed bins ──────────────────────────────────────────

def _daily(end: str, n: int = 420, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=end, periods=n)
    close = 10 + np.cumsum(rng.normal(0, 0.08, n))
    return pd.DataFrame({"Open": close, "High": close + 0.1, "Low": close - 0.1,
                         "Close": close, "Volume": rng.uniform(800, 1200, n)},
                        index=idx)


SIG = {"direction": "long"}


def _bars(end: str, start: str = "2025-06-02", drop=(), tz=None) -> pd.DataFrame:
    """Flat weekday bars from `start` to `end`, minus the `drop` dates."""
    idx = pd.bdate_range(start, end)
    idx = idx[~idx.isin(pd.to_datetime(list(drop)))]
    if tz:
        idx = idx.tz_localize(tz)
    return pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0,
                         "Volume": 1.0}, index=idx)


def _done(df, tf):
    htf = (vivek._resample_weekly_ohlc if tf == "1W" else vivek._resample_3day_ohlc)(df)
    return vivek._final_bin_complete(df, htf, tf)


# Hand-computed. The epoch-anchored 72h bins around these dates start on
# Thu 12 Nov (covers Thu-Sat), Sun 15 Nov, Wed 18, Sat 21, Tue 24, Fri 27.
@pytest.mark.parametrize("end,tf,want", [
    ("2026-11-27", "1W", True),     # Friday: the W-FRI week is done
    ("2026-11-25", "1W", False),    # Wednesday: forming
    ("2026-11-26", "1W", False),    # Thursday: forming
    ("2026-11-26", "3D", True),     # Thu = last day of the Tue-Thu bin
    ("2026-11-25", "3D", False),    # Wed, mid Tue-Thu bin
    ("2026-11-24", "3D", False),    # Tue, first day of the Tue-Thu bin
    ("2026-11-23", "3D", True),     # Mon = last day of the Sat-Mon bin
    ("2026-11-12", "3D", False),    # Thu-Sat bin on a stock frame: Thursday ...
    ("2026-11-13", "3D", False),    # ... and Friday still forming (Sat is in it)
    ("2026-11-17", "3D", True),     # Tue = last day of the Sun-Tue bin
])
def test_completion_is_read_from_the_data(end, tf, want):
    assert _done(_bars(end), tf) is want


def test_a_friday_holiday_week_completes_on_the_next_bar():
    gf = ("2027-03-26",)                                    # Good Friday 2027
    thu = _bars("2027-03-25", drop=gf)
    assert _done(thu, "1W") is False                        # Thu: not yet known
    assert vivek._completion_is_new(thu, "1W") is False
    mon = _bars("2027-03-29", drop=gf)
    assert _done(mon, "1W") is False                        # Mon's week forms ...
    assert vivek._completion_is_new(mon, "1W") is True      # ... the last one is done
    tue = _bars("2027-03-30", drop=gf)
    assert vivek._completion_is_new(tue, "1W") is False     # seen once only
    fri = _bars("2027-04-02")                               # an ordinary Friday
    assert _done(fri, "1W") is True
    assert vivek._completion_is_new(_bars("2027-04-05"), "1W") is False


def test_a_weekend_ending_3d_bin_completes_on_monday():
    # Thu 12 - Sat 14 Nov 2026: forming on Thu and Fri; Monday's bar (bin Sun
    # 15 - Tue 17) is the first to show it complete.
    assert vivek._completion_is_new(_bars("2026-11-13"), "3D") is False
    assert vivek._completion_is_new(_bars("2026-11-16"), "3D") is True
    assert vivek._completion_is_new(_bars("2026-11-17"), "3D") is False


@pytest.mark.parametrize("end,tf,want", [
    # Sydney midnight bars: the 72h epoch bins land at 01:00 local, so Fri
    # 27 Nov 00:00 still belongs to the bin [24 Nov 01:00, 27 Nov 01:00).
    ("2026-11-26", "3D", False),    # label arithmetic said True (early)
    ("2026-11-27", "3D", True),
    ("2026-11-24", "3D", True),     # bin [21 01:00, 24 01:00) holds Tue 00:00;
                                    # label arithmetic said False
    ("2026-11-25", "3D", False),
    ("2026-11-27", "1W", True),
    ("2026-11-26", "1W", False),
])
def test_a_tz_aware_index_is_judged_as_it_is_binned(end, tf, want):
    assert _done(_bars(end, tz="Australia/Sydney"), tf) is want


def test_naive_index_agrees_with_the_fill_stamp_label_table():
    # vivek_run._trigger_bar_forming dates a trigger bar's end by label +
    # _BAR_END_OFFSET_DAYS; on the naive indices production uses, the
    # resample-based rule must say the same thing on every day.
    for end in pd.bdate_range("2026-10-01", "2026-12-31"):
        df = _bars(end.strftime("%Y-%m-%d"))
        for tf, fn in (("1W", vivek._resample_weekly_ohlc), ("3D", vivek._resample_3day_ohlc)):
            lab = fn(df).index[-1]
            old = (lab + pd.Timedelta(days=vivek_run._BAR_END_OFFSET_DAYS[tf])).date() == end.date()
            assert _done(df, tf) is old, (end, tf)


def _strip(p):
    return {k: v for k, v in p.items() if k != "bar_complete"}


@pytest.mark.parametrize("end", ["2026-11-25", "2026-11-24", "2026-11-26"])
def test_flag_off_plans_are_the_old_plans(monkeypatch, end):
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", False)
    df = _daily(end)
    plans = vivek.build_plans(df, SIG)
    wk = vivek._resample_weekly_ohlc(df)
    d3 = vivek._resample_3day_ohlc(df)
    assert _strip(plans["1W"]) == vivek.build_tf_plan(wk, "long")
    assert _strip(plans["3D"]) == vivek.build_tf_plan(d3, "long")
    assert _strip(plans["1D"]) == vivek.build_tf_plan(df, "long")
    assert plans["1W"]["bar_complete"] is False           # Wed/Tue/Thu: forming
    assert plans["3D"]["bar_complete"] is vivek._final_bin_complete(df, d3, "3D")
    assert "bar_complete" not in plans["1D"]


@pytest.mark.parametrize("end", ["2026-11-25", "2026-11-24", "2026-11-26"])
def test_flag_on_plans_read_completed_bins_only(monkeypatch, end):
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", True)
    df = _daily(end)
    plans = vivek.build_plans(df, SIG)
    wk = vivek._resample_weekly_ohlc(df)
    d3 = vivek._resample_3day_ohlc(df)
    # Hand-computed: none of these days is the first to see a completed
    # week, so the 1W plan is WATCHING; the 3D Tue-Thu bin is done on Thu.
    assert _strip(plans["1W"]) == vivek.build_tf_plan(wk.iloc[:-1], "long", arm=False)
    if end == "2026-11-26":
        assert _strip(plans["3D"]) == vivek.build_tf_plan(d3, "long")
    else:
        assert _strip(plans["3D"]) == vivek.build_tf_plan(d3.iloc[:-1], "long", arm=False)
    assert plans["1W"]["bar_complete"] is True and plans["3D"]["bar_complete"] is True
    assert _strip(plans["1D"]) == vivek.build_tf_plan(df, "long")      # 1D untouched


@pytest.mark.parametrize("flag", [False, True])
def test_a_complete_final_week_is_kept(monkeypatch, flag):
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", flag)
    df = _daily("2026-11-27")                                          # Friday
    plans = vivek.build_plans(df, SIG)
    assert _strip(plans["1W"]) == vivek.build_tf_plan(vivek._resample_weekly_ohlc(df), "long")
    assert plans["1W"]["bar_complete"] is True


def _partial_week_reclaim() -> pd.DataFrame:
    """A weekly 200 (proxy) near 10, last week closing under it, and the
    forming week's Mon-Tue closing back above: a 1W reclaim on a partial
    candle."""
    n = 300
    idx = pd.bdate_range(end="2026-11-24", periods=n)                # ends Tue
    close = np.full(n, 10.0) + np.sin(np.arange(n) / 3.0) * 0.05
    close[-7:-2] = 9.7                                                 # last week below
    close[-2:] = 10.6                                                  # Mon, Tue above
    return pd.DataFrame({"Open": close, "High": close + 0.05, "Low": close - 0.05,
                         "Close": close, "Volume": np.full(n, 1000.0)}, index=idx)


def test_a_forming_week_reclaim_arms_only_with_the_flag_off(monkeypatch):
    df = _partial_week_reclaim()
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", False)
    off = vivek.build_plans(df, SIG)["1W"]
    assert off["armed"] and off["entry_trigger"] == "reclaim"
    assert off["bar_complete"] is False
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", True)
    on = vivek.build_plans(df, SIG)["1W"]
    assert on["entry_trigger"] != "reclaim"
    assert on["bar_complete"] is True
    assert on["trigger_bar"] is None or on["trigger_bar"] <= "2026-11-20"


def test_scoring_levels_are_untouched_by_the_flag(monkeypatch):
    df = _daily("2026-11-25")
    out = {}
    for flag in (False, True):
        monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", flag)
        out[flag] = (vivek._weekly_sma200(df), vivek.evaluate(df))
    assert out[False] == out[True]


def test_the_misleading_strictly_causal_comment_is_gone():
    import inspect
    assert "Strictly\n    # causal" not in inspect.getsource(vivek.detect_trigger)
    assert "Strictly causal" not in inspect.getsource(vivek.detect_trigger)


# ── repair 2026-12-02: a completed-bin trigger is offered on ONE daily bar ──

def _completed_week_reclaim(end: str, drop=()) -> pd.DataFrame:
    """Weekly 200 (proxy) near 10; the week of 9-13 Nov 2026 closes under it,
    the week of 16-20 Nov reclaims at 10.3, then price drifts up to 11.4."""
    idx = pd.bdate_range("2025-09-01", end)
    idx = idx[~idx.isin(pd.to_datetime(list(drop)))]
    n = len(idx)
    close = np.full(n, 10.0) + np.sin(np.arange(n) / 3.0) * 0.05
    s = pd.Series(close, index=idx)
    s[(s.index >= "2026-11-09") & (s.index <= "2026-11-13")] = 9.7
    s[(s.index >= "2026-11-16") & (s.index <= "2026-11-20")] = 10.3
    for d, px in (("2026-11-23", 10.6), ("2026-11-24", 10.9),
                  ("2026-11-25", 11.2), ("2026-11-26", 11.4), ("2026-11-27", 11.4)):
        s[s.index == d] = px
    c = s.to_numpy()
    return pd.DataFrame({"Open": c, "High": c + 0.05, "Low": c - 0.05,
                         "Close": c, "Volume": np.full(n, 1000.0)}, index=idx)


def test_completed_week_reclaim_arms_on_its_friday_either_way(monkeypatch):
    for flag in (False, True):
        monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", flag)
        p = vivek.build_plans(_completed_week_reclaim("2026-11-20"), SIG)["1W"]
        assert p["armed"] and p["entry_trigger"] == "reclaim", flag
        assert p["entry"] == pytest.approx(10.3)
        assert p["trigger_bar"] == "2026-11-20"


@pytest.mark.parametrize("end", ["2026-11-23", "2026-11-25", "2026-11-26"])
def test_a_completed_week_does_not_stay_armed_into_the_next_week(monkeypatch, end):
    # The reviewer's case: flag on used to keep "armed reclaim, entry 10.3"
    # all next week while the close ran 10.6 -> 11.4.
    df = _completed_week_reclaim(end)
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", False)
    off = vivek.build_plans(df, SIG)["1W"]
    assert off["entry_trigger"] != "reclaim"
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", True)
    on = vivek.build_plans(df, SIG)["1W"]
    assert on["armed"] is False and on["entry_trigger"] is None
    assert on["trigger_bar"] is None and on["bar_complete"] is True


def test_a_holiday_friday_week_arms_on_monday_only(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_HTF_COMPLETED_BINS", True)
    hol = ("2026-11-20",)                         # say Friday 20 Nov is shut
    thu = vivek.build_plans(_completed_week_reclaim("2026-11-19", hol), SIG)["1W"]
    assert thu["entry_trigger"] != "reclaim"      # its week is not known done
    mon = vivek.build_plans(_completed_week_reclaim("2026-11-23", hol), SIG)["1W"]
    assert mon["armed"] and mon["entry_trigger"] == "reclaim"
    assert mon["trigger_bar"] == "2026-11-20"     # the W-FRI label
    tue = vivek.build_plans(_completed_week_reclaim("2026-11-24", hol), SIG)["1W"]
    assert tue["armed"] is False


# ── repair 2026-12-02: the consumed-pivot rule, pinned harder ───────────────

def test_a_re_break_after_falling_back_is_consumed(monkeypatch):
    """Break on volume, closes back UNDER the pivot (upper wicks keep highs
    rising: no newer pivot), then a second volume close above it."""
    highs, closes, vols = _base()
    highs.append(11.6); closes.append(11.5); vols.append(5000.0)       # break 1
    for i in range(6):                                                  # back under
        highs.append(11.7 + 0.01 * i); closes.append(10.8); vols.append(1000.0)
    highs.append(12.0); closes.append(11.9); vols.append(5000.0)       # re-break
    f = _frame(highs, closes, vols)
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", False)
    assert vivek.detect_trigger(f, "long", LEVEL_FAR) == \
        {"type": "break", "entry": 11.0, "bar": len(highs) - 1}
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", True)
    assert vivek.detect_trigger(f, "long", LEVEL_FAR) is None


@pytest.mark.parametrize("flag", [False, True])
def test_a_close_exactly_at_the_pivot_does_not_consume_it(monkeypatch, flag):
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", flag)
    highs, closes, vols = _base()
    highs.append(11.05); closes.append(11.0); vols.append(1000.0)      # AT the pivot
    highs.append(11.6); closes.append(11.5); vols.append(5000.0)       # the break
    t = vivek.detect_trigger(_frame(highs, closes, vols), "long", LEVEL_FAR)
    assert t == {"type": "break", "entry": 11.0, "bar": len(highs) - 1}


def _short_frame(lows, closes, vols):
    n = len(lows)
    idx = pd.bdate_range("2026-01-05", periods=n)
    lows = np.asarray(lows, float)
    closes = np.asarray(closes, float)
    return pd.DataFrame({"Open": closes, "High": np.maximum(closes, lows) + 0.05,
                         "Low": lows, "Close": closes,
                         "Volume": np.asarray(vols, float)}, index=idx)


def _short_breaks():
    """The mirror of _with_breaks: ONE confirmed pivot low at 9.0, a volume
    close under it, three weeks of falling lows (no newer pivot), then a
    second volume bar."""
    pw = config.VIVEK_PIVOT_WINDOW
    lows = [10.0 - 0.001 * i for i in range(30)]
    closes = [x + 0.1 for x in lows]
    lows[20] = 9.0
    for k in range(1, pw + 1):
        lows[20 + k] = 9.8
        closes[20 + k] = 9.9
    lows, closes = lows[: 20 + pw + 1], closes[: 20 + pw + 1]
    vols = [1000.0] * len(lows)
    lows.append(8.4); closes.append(8.5); vols.append(5000.0)          # break 1
    first = len(lows)
    for i in range(15):
        lows.append(8.3 - 0.01 * i); closes.append(8.4 - 0.01 * i); vols.append(1000.0)
    lows.append(8.0); closes.append(8.05); vols.append(5000.0)         # break 2?
    return lows, closes, vols, first


@pytest.mark.parametrize("flag", [False, True])
def test_short_a_fresh_break_arms_either_way(monkeypatch, flag):
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", flag)
    lo, c, v, first = _short_breaks()
    t = vivek.detect_trigger(_short_frame(lo[:first], c[:first], v[:first]), "short", LEVEL_FAR)
    assert t == {"type": "break", "entry": 9.0, "bar": first - 1}


def test_short_a_consumed_pivot_rearms_only_with_the_flag_off(monkeypatch):
    lo, c, v, _ = _short_breaks()
    f = _short_frame(lo, c, v)
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", False)
    assert vivek.detect_trigger(f, "short", LEVEL_FAR) == \
        {"type": "break", "entry": 9.0, "bar": len(lo) - 1}
    monkeypatch.setattr(config, "VIVEK_BREAK_FRESH_PIVOT", True)
    assert vivek.detect_trigger(f, "short", LEVEL_FAR) is None


def test_the_next_day_is_a_calendar_day_across_a_dst_change():
    # Sydney DST ends Sun 4 Apr 2027: a fixed 24h from Sun 00:00 lands on Sun
    # 23:00, still inside the bin, but Mon 5 Apr 00:00 AEST (= 14:00 UTC, a
    # 72h epoch boundary) starts the next bin -- so Sunday's bin is complete.
    idx = pd.date_range("2025-06-01", "2027-04-04", tz="Australia/Sydney")
    df = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0,
                       "Volume": 1.0}, index=idx)
    assert _done(df, "3D") is True
