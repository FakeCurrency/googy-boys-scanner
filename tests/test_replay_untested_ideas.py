"""V13 to V17 of the decision replay: the ideas on the owner's decision list
that had never been replayed (22 Dec 2026). SIMULATION ONLY; no live rule moves.

* V13 the whole position is sold on day 14, before or after its first target
* V14 the reward-to-risk check at the fill asked of every setup, not only breaks
* V15 no plan whose level stands on fewer than 200 of its own bars
* V16 half the position banked at the first target instead of a quarter
* V17 the entry stop stands until the second target, not break-even at the first

Every path below is hand-made and its answer is worked out in the comments.
Entry 100, stop 95 (so 1R = 5), targets 110 / 120 / 130 = +2R / +4R / +6R,
banked 25% / 50% / 15%, 10% left to run. Costs are off, so an R is the price
arithmetic and nothing else. "Worst print" is the headline: a stop fills at the
bar's low; "house" fills it at the stop, or at the open when the bar opened
through it.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math

import numpy as np
import pandas as pd
import pytest

from scanner import config, vivek
from scanner import vivek_parity as vp
from scanner.replay_summary import exit_of

pytestmark = pytest.mark.risk

D0 = dt.date(2024, 1, 1)
FLAT = (100, 101, 99, 100)                       # open, high, low, close
SHARES = [0.25, 0.50, 0.15]


@pytest.fixture(autouse=True)
def _costs_off(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_COSTS_ENABLED", False)


def _plan(trigger: str = "reclaim", short: bool = False) -> dict:
    return {"stop": 95.0, "tp1": 110.0, "tp2": 120.0, "tp3": 130.0, "scale": list(SHARES),
            "entry": 100.0, "rr": 4.0, "entry_trigger": trigger, "trigger_bar": None,
            "structural_tps": 0, "sma_proxy": short}


def _name(sym: str, bars: list, *, days: list[int] | None = None, signals=None,
          market: str = "nasdaq") -> vp.SymbolSeries:
    """One name. bars[0] is the signal bar, bars[1] the fill bar (day 1), and so
    on, one a day unless `days` says otherwise. `signals` = [(bar, plans)]."""
    days = list(range(len(bars))) if days is None else days
    o, h, l, c = (np.array([float(b[i]) for b in bars]) for i in range(4))
    s = vp.SymbolSeries(market=market, symbol=sym, name=sym, sector=f"sec-{sym}",
                        days=np.array([(D0 - vp._EPOCH).days + d for d in days], dtype=np.int64),
                        o=o, h=h, l=l, c=c, adv=np.full(len(bars), 1e8))
    for j, plans in (signals if signals is not None else [(0, {"1W": _plan()})]):
        s.signals.append((j, {"grade": "A+", "dir": "LONG", "level_tf": "weekly",
                              "entry_types": ["reclaim"], "score": 8, "rr": 4.0, "plans": plans}))
    return s


def _variant(name: str) -> vp.ParityRules:
    return next(r for r in vp.variant_grid() if r.name == name)


def _day(k: int) -> str:
    return (D0 + dt.timedelta(days=k)).isoformat()


def _one(s: vp.SymbolSeries, rules: vp.ParityRules | None = None) -> dict:
    taken = vp.run_book([s], rules)["taken"]
    assert len(taken) == 1
    return taken[0]


def _bare(t: dict) -> dict:
    """A trade without the two wall-clock stamps."""
    return {k: v for k, v in t.items() if k not in ("opened_at", "closed_at")}


def _reads(t: dict, day: int, why: str, worst: float, house: float) -> None:
    assert (t["exit_date"], t["exit_reason"]) == (_day(day), why)
    assert t["realized_r"] == pytest.approx(worst, abs=1e-6)
    assert t["realized_r_house"] == pytest.approx(house, abs=1e-6)


# ------------------------------------------------------ V13: all out on day 14

V13 = "V13_exit_all_day14"
# TP1 on day 5, then a quiet runner, TP2 on day 20 and the trail on day 21.
RUNNER = ([FLAT] * 5 + [(100, 111, 100, 110)] + [(112, 113, 111, 112)] * 9
          + [(112, 115, 111, 114)] + [(114, 115, 113, 114)] * 4
          + [(118, 121, 117, 120), (112, 113, 109, 110)] + [FLAT] * 20)


def test_v13_sells_a_runner_on_day_14_and_live_keeps_it():
    """Filled on day 1, so day 14 of the trade is calendar day 15, close 114.
    V13: 25% at +2R, then 75% at 114 (+2.8R) = 0.5 + 2.1 = 2.6R.
    Live: 0.5, then 50% at +4R = 2.0, then the last 25% stopped at the TP1 level
    on day 21: at the low 109 (+1.8R) 0.45 = 2.95R, at the stop 110 0.5 = 3.0R."""
    s = _name("RUN", RUNNER)
    _reads(_one(s, _variant(V13)), 15, "time", 2.6, 2.6)
    _reads(_one(s), 21, "trail", 2.95, 3.0)


def test_v13_sells_a_flat_trade_on_day_14_and_live_holds_it_to_day_29():
    s = _name("FLATTY", [FLAT] * 15 + [(100, 102, 99, 101)] + [FLAT] * 30)
    _reads(_one(s, _variant(V13)), 15, "time", 0.2, 0.2)           # close 101 = +0.2R
    _reads(_one(s), 30, "time", 0.0, 0.0)                          # held 29 > 28


def test_v13_changes_nothing_that_ended_before_day_14():
    """Stopped on day 4; and a full ladder done by day 9. Both are the live
    trade, field for field."""
    stopped = _name("STOP", [FLAT] * 4 + [(97, 98, 94, 96)] + [FLAT] * 40)
    _reads(_one(stopped, _variant(V13)), 4, "stop", -1.2, -1.0)
    done = _name("DONE", [FLAT] * 3 + [(100, 111, 100, 110), (118, 121, 117, 120), (128, 131, 127, 130)]
                 + [(125, 126, 124, 125)] * 3 + [(112, 113, 108, 109)] + [FLAT] * 40)
    # 0.5 + 2.0 + 0.9, and the last 10% at the low 108 (+1.6R) or the stop 110 (+2R)
    _reads(_one(done, _variant(V13)), 9, "target", 3.56, 3.6)
    for s in (stopped, done):
        assert _bare(_one(s, _variant(V13))) == _bare(_one(s))


def test_v13_on_the_day_itself_the_stop_and_the_targets_come_first():
    """A stop inside the day-14 bar fills as a stop, never at the close 103; a
    target inside it is banked, then the rest goes at the close."""
    hit = _name("HIT", [FLAT] * 15 + [(100, 104, 94, 103)] + [FLAT] * 20)
    _reads(_one(hit, _variant(V13)), 15, "stop", -1.2, -1.0)
    tgt = _name("TGT", [FLAT] * 15 + [(100, 111, 100, 108)] + [FLAT] * 20)
    # 25% at +2R + 75% at 108 (+1.6R) = 0.5 + 1.2
    _reads(_one(tgt, _variant(V13)), 15, "time", 1.7, 1.7)


def test_v13_counts_calendar_days_like_the_28_day_stop_and_waits_for_a_close():
    """A weekday tape from Monday 1 January: filled Tuesday the 2nd, so day 14
    is Tuesday the 16th, only ten bars later. With that Tuesday shut it goes at
    the next close, Wednesday's 103. The live stop on the same tape waits for
    MORE than 28 days: Wednesday the 31st, not Tuesday the 30th."""
    assert D0.strftime("%a") == "Mon"
    week = [d for d in range(80) if d % 7 < 5]
    t = _one(_name("WEEK", [FLAT] * len(week), days=week), _variant(V13))
    assert (t["exit_date"], t["hold_days"]) == (_day(15), 14)
    shut = [d for d in week if d != 15]
    s = _name("SHUT", [(103, 104, 102, 103) if d == 16 else FLAT for d in shut], days=shut)
    _reads(_one(s, _variant(V13)), 16, "time", 0.6, 0.6)
    _reads(_one(s), 30, "time", 0.0, 0.0)
    assert _one(s)["hold_days"] == 29


def test_v13_hands_its_slot_on_the_day_after_the_sale():
    """One slot. A is sold at the close of calendar day 15. B's signal of day
    14 would fill on day 15 while A is still held: refused. Its signal of day
    15 fills on day 16: taken. Live still holds the runner A at both."""
    a = _name("A", RUNNER)
    b = _name("B", [FLAT] * 60, signals=[(14, {"1W": _plan()}), (15, {"1W": _plan()})])
    got = vp.run_book([a, b], _variant(V13), max_total=1)
    assert [(t["symbol"], t["entry_date"]) for t in got["taken"]] == [("A", _day(1)), ("B", _day(16))]
    assert got["skipped"] == {"book_full": 1}
    live = vp.run_book([a, b], max_total=1)
    assert [t["symbol"] for t in live["taken"]] == ["A"] and live["skipped"] == {"book_full": 2}


# ------------------------------------------- V14: the R:R check at every fill

V14 = "V14_min_rr_every_fill"


def _filled_at(price: float, trigger: str) -> vp.SymbolSeries:
    return _name("X", [FLAT, (price, price + 1, price - 1, price)] + [FLAT] * 40,
                 signals=[(0, {"1W": _plan(trigger)})])


@pytest.mark.parametrize("price, trigger, live, v14", [
    (108.0, "reclaim", True, False),    # (120-108)/(108-95) = 0.92: hc4-3 never asked a reclaim
    (108.0, "break", False, False),     # a break is refused by both
    (100.0, "reclaim", True, True),     # 20/5 = 4.0
    (105.0, "reclaim", True, True),     # 15/10 = 1.50, the floor itself, is enough
    (105.1, "reclaim", True, False),    # 14.9/10.1 = 1.48
])
def test_v14_asks_every_setup_what_live_asks_a_break(price, trigger, live, v14, monkeypatch):
    """Against the rules V14 was written for (hc4-3: breaks only). hc4-4 took
    V14's check live for reclaims (the test below)."""
    assert config.VIVEK_BOT_MIN_RR == 1.5
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_RECHECK_TRIGGERS", ("break",))
    s = _filled_at(price, trigger)
    a, b = vp.run_book([s]), vp.run_book([s], _variant(V14))
    assert (len(a["taken"]), len(b["taken"])) == (int(live), int(v14))
    assert b["gated"] == ({} if v14 else {"fill_rr": 1})
    if live and v14:
        assert _bare(a["taken"][0]) == _bare(b["taken"][0])


def test_since_hc4_4_live_asks_a_reclaim_too_so_v14_changes_nothing_in_the_live_cells():
    assert config.VIVEK_BOT_FILL_RECHECK_TRIGGERS == ("break", "reclaim")
    for price, taken in ((108.0, 0), (105.0, 1), (105.1, 0)):
        s = _filled_at(price, "reclaim")
        a, b = vp.run_book([s]), vp.run_book([s], _variant(V14))
        assert (len(a["taken"]), len(b["taken"])) == (taken, taken), price
        assert a["gated"] == b["gated"] == ({} if taken else {"fill_rr": 1})


def test_v14_a_refused_fill_leaves_its_slot_to_the_next_name(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_RECHECK_TRIGGERS", ("break",))      # as hc4-3 ran
    a, b = _filled_at(108.0, "reclaim"), _name("Y", [FLAT] * 42)
    a.signals[0][1]["score"] = 9                      # X is ranked first
    assert [t["symbol"] for t in vp.run_book([a, b], max_total=1)["taken"]] == ["X"]
    assert [t["symbol"] for t in vp.run_book([a, b], _variant(V14), max_total=1)["taken"]] == ["Y"]


# ------------------------------------------------ V15: a full 200 bars or none

V15 = "V15_full_history_level"


def test_v15_passes_over_a_short_level_and_walks_on():
    """SHORT has only a weekly plan on a short average: gone. BOTH also has a
    1D break on a full 200 days: the walk goes on to it, as it does past a plan
    no cell lists. FULL has a true weekly average: the live trade, unchanged."""
    short = _name("SHORT", [FLAT] * 40, signals=[(0, {"1W": _plan(short=True)})])
    both = _name("BOTH", [FLAT] * 40, signals=[(0, {"1W": _plan(short=True), "1D": _plan("break")})])
    full = _name("FULL", [FLAT] * 40)
    live = {t["symbol"]: t for t in vp.run_book([short, both, full])["taken"]}
    assert {k: t["timeframe"] for k, t in live.items()} == {"SHORT": "1W", "BOTH": "1W", "FULL": "1W"}
    v15 = {t["symbol"]: t for t in vp.run_book([short, both, full], _variant(V15))["taken"]}
    assert {k: t["timeframe"] for k, t in v15.items()} == {"BOTH": "1D", "FULL": "1W"}
    assert _bare(v15["FULL"]) == _bare(live["FULL"])


def test_v15_refuses_a_plan_that_does_not_say():
    """No record of the window is not a full window: a renamed plan key must
    empty this variant, not turn it into a quiet copy of the live rules."""
    p = _plan()
    del p["sma_proxy"]
    s = _name("ODD", [FLAT] * 40, signals=[(0, {"1W": p})])
    assert len(vp.run_book([s])["taken"]) == 1
    assert vp.run_book([s], _variant(V15))["taken"] == []


def test_the_signal_pass_records_what_the_engine_said_of_each_level():
    """270 daily bars are about 54 weeks: the weekly average is short, the daily
    one is not. The recorded flag is the engine's own, plan by plan."""
    rng = np.random.default_rng(5)
    px = 40 * np.cumprod(1 + rng.normal(0, 0.012, 270))
    df = pd.DataFrame({"Open": px, "High": px * 1.012, "Low": px * 0.988, "Close": px, "Volume": 5e6},
                      index=pd.date_range("2019-01-01", periods=270, freq="B"))
    s = vp.symbol_signals(df, "nasdaq", "AAA", "AAA", "s")
    seen = {}
    for j, rec in s.signals:
        plans = vivek.build_plans(df.iloc[: j + 1], {"direction": "long" if rec["dir"] == "LONG" else "short"})
        for tf, p in rec["plans"].items():
            assert p["sma_proxy"] is plans[tf]["sma_proxy"], (j, tf)
            seen.setdefault(tf, set()).add(p["sma_proxy"])
    assert seen.get("1D") == {False} and seen.get("1W", {True}) == {True} and len(seen) > 1


# ------------------------------------------- the same question on live's trades

def _row(mk: str, entry: str, exit_: str, r: float, short, first: str = "2020-01-02") -> dict:
    return {"market": mk, "symbol": "S", "entry_date": entry, "exit_date": exit_, "realized_r": r,
            "realized_r_house": r, "timeframe": "1W", "entry_type": "reclaim", "entry": 100.0,
            "stop": 95.0, "risk": 5.0, "direction": "long", "exit_reason": "time",
            "sma_proxy": short, "first_bar": first}


def test_the_history_table_splits_the_live_trades_by_hand():
    """ASX: full +1.0R and +0.5R over 30 + 30 days; short -0.4R (listed when the
    download begins) and +0.2R (first bar 14 months in, a young name). NASDAQ:
    one short trade. One row says nothing and is counted apart."""
    rows = [_row("asx", "2024-01-01", "2024-01-31", 1.0, False),
            _row("asx", "2024-03-01", "2024-03-31", 0.5, False),
            _row("asx", "2021-01-01", "2021-01-31", -0.4, True, "2020-01-31"),      # 29 days in: old
            _row("asx", "2022-05-01", "2022-05-31", 0.2, True, "2021-03-01"),
            _row("nasdaq", "2021-06-01", "2021-07-01", -1.0, True),
            _row("nasdaq", "2021-06-01", "2021-07-01", 9.0, None)]
    starts = {"asx": "2020-01-02", "nasdaq": "2020-01-02"}
    h = vp.history_block(rows, starts)
    asx = h["by_market"]["asx"]
    assert [asx[k]["n"] for k in ("full", "short", "cut_by_download", "young")] == [2, 2, 1, 1]
    assert asx["full"]["expectancy_r"] == 0.75 and asx["short"]["expectancy_r"] == -0.1
    assert (asx["cut_by_download"]["expectancy_r"], asx["young"]["expectancy_r"]) == (-0.4, 0.2)
    # 60 slot-days = 1.9713 slot-months: +1.5R over them, and -0.2R over them
    assert asx["full"]["r_per_slot_month"] == pytest.approx(1.5 / 1.9713, abs=1e-3)
    assert asx["short"]["r_per_slot_month"] == pytest.approx(-0.2 / 1.9713, abs=1e-3)
    assert (asx["short"]["first_entry"], asx["short"]["last_entry"]) == ("2021-01-01", "2022-05-01")
    every = h["overall"]
    assert (every["full"]["n"], every["short"]["n"], every["not_recorded"]) == (2, 3, 1)
    assert every["short"]["expectancy_r"] == -0.4                  # (-0.4 + 0.2 - 1.0) / 3
    # a daily plan always has its 200 bars: the weekly cut leaves it out
    daily = {**rows[0], "timeframe": "1D", "realized_r": 6.0}
    both = vp.history_block(rows + [daily], starts)
    assert (both["overall"]["full"]["n"], both["weekly_setups"]["full"]["n"]) == (3, 2)
    assert both["weekly_setups"]["full"]["expectancy_r"] == 0.75
    # the margin is the config's: on its last day a name is old, a day later it is young
    for late, cut in ((0, 1), (1, 0)):
        rows[2]["first_bar"] = (dt.date(2020, 1, 2) + dt.timedelta(
            days=config.VIVEK_PARITY_DOWNLOAD_START_DAYS + late)).isoformat()
        assert vp.history_block(rows, starts)["by_market"]["asx"]["cut_by_download"]["n"] == cut


def test_the_download_begins_the_period_before_its_newest_bar():
    """The newest bar is day 400 (IDLE's, which never trades) and the run asked
    for 400 days, so the download begins on day 0. OLD has bars from day 4 and
    was listed before it; NEW's begin on day 250."""
    late = [(0, {"1W": _plan(short=True)})]
    old = _name("OLD", [FLAT] * 60, days=list(range(4, 64)), signals=late)
    new = _name("NEW", [FLAT] * 60, days=list(range(250, 310)), signals=late)
    idle = _name("IDLE", [FLAT] * 60, days=list(range(341, 401)), signals=[])
    coin = _name("COIN", [FLAT] * 40, days=list(range(70, 110)), market="crypto", signals=[])
    book = vp.run_book([new, old, idle, coin])
    assert book["newest_bars"] == {"nasdaq": _day(400), "crypto": _day(109)}
    starts = vp.download_starts(book["newest_bars"], "400d")
    assert starts == {"nasdaq": _day(0), "crypto": _day(-291)}
    got = {t["symbol"]: vp.history_block([t], starts)["overall"] for t in book["taken"]}
    assert {k: (v["cut_by_download"]["n"], v["young"]["n"]) for k, v in got.items()} == {"OLD": (1, 0), "NEW": (0, 1)}
    # five and ten years, a few days early; "max" and no period cut nobody
    day = {"asx": "2026-12-22"}
    assert vp.download_starts(day, "5y") == {"asx": "2021-12-18"}
    assert vp.download_starts(day, "10y") == {"asx": "2016-12-14"}
    assert vp.download_starts(day, "max") == vp.download_starts(day, None) == {}
    assert vp.history_block(book["taken"], {})["overall"]["cut_by_download"]["n"] == 0


def test_coins_that_share_a_listing_day_are_young_not_cut_off():
    """Ten years reaches back before nearly every coin was listed, so the first
    day most of them share is only a busy listing day: on 22 Dec 2026 five coins
    of 151 began on 1 July 2025. Read as the download's start it would call
    these five, and every coin listed before them, old names cut short."""
    late = [(0, {"1W": _plan(short=True)})]
    coins = [_name(f"C{i}", [FLAT] * 60, days=list(range(d, d + 60)), market="crypto", signals=late)
             for i, d in enumerate((900, 1500, 3000, 3000, 3000, 3000, 3000))]
    book = vp.run_book(coins, max_sector=0)
    h = vp.history_block(book["taken"], vp.download_starts(book["newest_bars"], "10y"))
    assert (h["overall"]["cut_by_download"]["n"], h["overall"]["young"]["n"]) == (0, 7)


# ------------------------------------------------ V16: half at the first target

V16 = "V16_half_at_tp1"


def test_v16_moves_a_quarter_from_the_second_target_to_the_first():
    live, half = config.VIVEK_TP_SCALE_LONG, config.VIVEK_PARITY_HALF_AT_TP1_SCALE
    assert half[0] == 0.5 and live[0] == 0.25
    assert sum(half) == pytest.approx(sum(live)) and half[2] == live[2]     # the runner and TP3 as live


def test_v16_pays_when_the_trade_comes_back_and_costs_when_it_runs():
    """BACK: TP1, then back through the entry on day 6 (low 99 = -0.2R).
      Live 25% at +2R + 75% at -0.2R = 0.5 - 0.15 = 0.35R (house 0.5);
      V16  50% at +2R + 50% at -0.2R = 1.0 - 0.1  = 0.9R  (house 1.0).
    RAN: all three targets, the last 10% stopped at the low 108 (+1.6R).
      Live 0.5 + 2.0 + 0.9 + 0.16 = 3.56R (house 3.6);
      V16  1.0 + 1.0 + 0.9 + 0.16 = 3.06R (house 3.1)."""
    back = _name("BACK", [FLAT] * 3 + [(100, 111, 100, 110)] + [(105, 106, 104, 105)] * 2
                 + [(101, 102, 99, 100)] + [FLAT] * 40)
    _reads(_one(back), 6, "trail", 0.35, 0.5)
    _reads(_one(back, _variant(V16)), 6, "trail", 0.9, 1.0)
    ran = _name("RAN", [FLAT] * 3 + [(100, 111, 100, 110), (118, 121, 117, 120), (128, 131, 127, 130),
                                     (112, 113, 108, 109)] + [FLAT] * 40)
    _reads(_one(ran), 6, "target", 3.56, 3.6)
    _reads(_one(ran, _variant(V16)), 6, "target", 3.06, 3.1)
    assert [e["pct"] for e in _one(ran, _variant(V16))["exits"]] == pytest.approx([0.5, 0.25, 0.15, 0.1])


def test_v16_changes_nothing_before_the_first_target():
    for s in (_name("STOP", [FLAT] * 4 + [(97, 98, 94, 96)] + [FLAT] * 40), _name("TIME", [FLAT] * 40)):
        a, b = _bare(_one(s)), _bare(_one(s, _variant(V16)))
        assert b.pop("scale") == [0.5, 0.25, 0.15] and a.pop("scale") == SHARES
        assert a == b


# --------------------------------------- V17: the entry stop stands until TP2

V17 = "V17_stop_holds_to_tp2"
UP = [FLAT] * 3 + [(100, 111, 100, 110)]                    # TP1 on day 3


def test_v17_rides_out_a_dip_below_the_entry_that_ends_the_live_trade():
    """Day 6 dips to 98: under the entry, over the 95 stop.
    Live is out there at break-even: 0.5 + 75% at 98 (-0.4R) = 0.2R (house 0.5).
    V17 holds, banks 50% at 120 on day 10 (+2.0R), and from then on trails at
    the TP1 level as live does: 25% at the low 109 (+1.8R) = 2.95R (house 3.0)."""
    s = _name("DIP", UP + [(105, 106, 104, 105)] * 2 + [(100, 101, 98, 100)] + [(105, 106, 104, 105)] * 3
              + [(118, 121, 117, 120)] + [(118, 119, 117, 118)] * 3 + [(112, 113, 109, 110)] + [FLAT] * 40)
    _reads(_one(s), 6, "trail", 0.2, 0.5)
    v = _one(s, _variant(V17))
    _reads(v, 14, "trail", 2.95, 3.0)
    assert v["stop"] == 110.0 and v["initial_stop"] == 95.0


@pytest.mark.parametrize("bar, worst, house", [
    ((100, 121, 94, 118), -0.4, -0.25),     # spans the stop AND TP2: 0.5 + 75% at 94 (-1.2R), house at 95 (-1R)
    ((93, 121, 92, 118), -0.7, -0.55),      # opened through it: 0.5 + 75% at 92 (-1.6R), house at the open 93 (-1.4R)
])
def test_v17_a_bar_that_spans_the_stop_and_tp2_is_a_stop(bar, worst, house):
    """Inside one bar the stop side is read first, against the stop the trade
    carried INTO the bar: 95, never break-even and never the 110 that TP2 in
    the same bar would have set."""
    s = _name("SPAN", UP + [(105, 106, 104, 105)] * 2 + [bar] + [FLAT] * 40)
    v = _one(s, _variant(V17))
    _reads(v, 6, "trail", worst, house)
    assert v["tp2_hit"] is False and v["stop"] == 95.0
    assert v["stop_slip_r"] == pytest.approx((95 - bar[2]) / 5)


def test_v17_a_bar_that_dips_and_then_reaches_tp2_banks_tp2():
    """Low 96, high 121: over the entry stop, so TP2 is banked; live, whose stop
    is 100, is out at 96 (-0.8R): 0.5 - 0.6 = -0.1R (house 0.5)."""
    s = _name("BOTH", UP + [(105, 106, 104, 105)] * 2 + [(100, 121, 96, 118), (112, 113, 109, 110)] + [FLAT] * 40)
    _reads(_one(s), 6, "trail", -0.1, 0.5)
    _reads(_one(s, _variant(V17)), 7, "trail", 2.95, 3.0)


def test_v17_changes_nothing_before_tp1_or_once_tp2_is_reached():
    """The TP1 bar itself reaches the stop: stopped, no target, both rules.
    TP1 and TP2 in one bar: the stop goes to the TP1 level, both rules. And a
    trade that never sees a target."""
    first = _name("SAMEBAR", [FLAT] * 3 + [(100, 111, 95, 110)] + [FLAT] * 40)
    _reads(_one(first, _variant(V17)), 3, "stop", -1.0, -1.0)
    two = _name("TWO", [FLAT] * 3 + [(100, 121, 100, 118), (112, 113, 108, 109)] + [FLAT] * 40)
    # 0.5 + 2.0 + 25% at the low 108 (+1.6R), house at 110 (+2R)
    _reads(_one(two, _variant(V17)), 4, "trail", 2.9, 3.0)
    for s in (first, two, _name("TIME", [FLAT] * 40)):
        assert _bare(_one(s, _variant(V17))) == _bare(_one(s))


def test_v17_keeps_its_slot_as_long_as_it_keeps_the_trade():
    """One slot. Live is out of A on day 6, so B's fill of day 8 is taken; V17
    still holds A."""
    a = _name("A", UP + [(105, 106, 104, 105)] * 2 + [(100, 101, 98, 100)] + [(105, 106, 104, 105)] * 40)
    b = _name("B", [FLAT] * 47, signals=[(7, {"1W": _plan()})])
    assert [t["symbol"] for t in vp.run_book([a, b], max_total=1)["taken"]] == ["A", "B"]
    v = vp.run_book([a, b], _variant(V17), max_total=1)
    assert [t["symbol"] for t in v["taken"]] == ["A"] and v["skipped"] == {"book_full": 1}


# ------------------------------- the exit rules, written out a second time

def _by_the_rules(bars, days, shares, *, out_on=None, keep_stop=False):
    """The exit rules again, from the words above and not from the engine:
    (bar, why, R at the worst print, R at the house fill)."""
    entry, stop, targets = bars[1][0], 95.0, (110.0, 120.0, 130.0)
    one_r, left, banked, rungs = entry - stop, 1.0, 0.0, 0
    for k in range(1, len(bars)):
        o, h, l, c = bars[k]
        held = days[k] - days[1]
        if l <= stop:
            fill = min(o, stop)
            return (k, ("stop", "trail", "trail", "target")[rungs],
                    banked + left * (l - entry) / one_r, banked + left * (fill - entry) / one_r)
        while rungs < 3 and h >= targets[rungs]:
            banked += shares[rungs] * (targets[rungs] - entry) / one_r
            left -= shares[rungs]
            rungs += 1
        if rungs >= 2:
            stop = targets[0]
        elif rungs == 1 and not keep_stop:
            stop = entry
        by_clock = held >= out_on if out_on is not None else rungs == 0 and held > 28
        if by_clock or k == len(bars) - 1:
            r = banked + left * (c - entry) / one_r
            return k, "time" if by_clock else "eod", r, r
    raise AssertionError("no exit")


def _random_walks(count: int, seed: int = 20261222):
    rng = np.random.default_rng(seed)
    for _ in range(count):
        c = 100 * np.cumprod(1 + rng.normal(0.004, 0.022, 70))
        o = np.concatenate([[100.0], c[:-1] * (1 + rng.normal(0, 0.008, 69))])
        o[1] = float(rng.uniform(98, 104))                         # the fill, between stop and TP1
        h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.008, 70)))
        l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.008, 70)))
        # weekdays only, with the odd holiday: the clock is calendar days
        days = [d for d in range(110) if d % 7 < 5 and (d < 2 or rng.random() > 0.04)][:70]
        yield [tuple(float(x) for x in b) for b in zip(o, h, l, c)], days


def test_the_exit_rules_agree_with_a_second_writing_of_them_on_random_paths():
    """400 random paths under the live exits, V13, V16 and V17: same day, same
    reason, same R at both fills. And no exit reads a bar after its own: the
    trade is unchanged when every later bar is replaced."""
    ways = {"baseline": (SHARES, {}), V13: (SHARES, {"out_on": 14}),
            V16: ([0.5, 0.25, 0.15], {}), V17: (SHARES, {"keep_stop": True})}
    seen = {name: set() for name in ways}
    moved = {name: 0 for name in ways}
    for bars, days in _random_walks(400):
        live = None
        for name, (shares, kw) in ways.items():
            rules = vp.baseline_rules() if name == "baseline" else _variant(name)
            t = _one(_name("R", bars, days=days), rules)
            k, why, worst, house = _by_the_rules(bars, days, shares, **kw)
            assert (t["exit_date"], exit_of(t)) == (_day(days[k]), why), name
            assert t["realized_r"] == pytest.approx(worst, abs=5e-4), name
            assert t["realized_r_house"] == pytest.approx(house, abs=5e-4), name
            seen[name].add(why)
            live = live or t
            moved[name] += t["realized_r"] != live["realized_r"]
            if why != "eod" and k < len(bars) - 2:
                other = bars[: k + 1] + [(5.0, 500.0, 1.0, 5.0)] * (len(bars) - k - 1)
                assert _bare(_one(_name("R", other, days=days), rules)) == _bare(t), name
    # the paths reach every ending, and each variant really does something on them
    assert seen["baseline"] == {"stop", "trail", "target", "time", "eod"}
    assert {"stop", "time"} <= seen[V13] and "eod" not in seen[V13]
    assert moved["baseline"] == 0 and min(moved[n] for n in (V13, V16, V17)) > 40


# ----------------------------------------------- when the replay buys (item 6)

def test_a_signal_is_filled_at_the_open_of_the_names_own_next_bar():
    """Read at the close of day 0 (100), filled on the name's next bar, which
    comes on day 6: at its open 102, not at the 100 close and not at its 104
    close. There is no fill on a day the name has no bar."""
    s = _name("GAPPY", [FLAT, (102, 105, 101, 104)] + [(104, 105, 103, 104)] * 40, days=[0] + list(range(6, 47)))
    t = _one(s)
    assert (t["signal_date"], t["entry_date"], t["entry"]) == (_day(0), _day(6), 102.0)


# ------------------------------------------------- the grid and what it prints

NEW = [V13, V14, V15, V16, V17]
KIND = {V13: "exit_rule", V14: "entry_rule", V15: "entry_rule", V16: "exit_rule", V17: "exit_rule"}


def test_the_grids_names_are_stable_keys():
    assert [r.name for r in vp.variant_grid()] == [
        "V1_hold_42d", "V1_hold_56d", "V1_hold_off",
        "V2_cut_d10_mfe0.25", "V2_cut_d10_mfe0.5", "V2_cut_d14_mfe0.25", "V2_cut_d14_mfe0.5",
        "V3_weekly_level", "V4_break_only", "V4_reclaim_break", "V5_aplus_only", "V6_with_3d_reclaim",
        "V7_no_asx", "V8_3d_reclaim_off_asx_only", "V9_no_1w_break", "V10_1d_break_crypto_only",
        "V11_cut_mae0.5", "V12_wait_after_time_stop", *NEW]


def test_each_new_variant_turns_one_knob_and_no_other_rule_set_turns_it():
    live = vp.baseline_rules()

    def turned(r):
        return [f.name for f in dataclasses.fields(r) if f.name != "name" and getattr(r, f.name) != getattr(live, f.name)]

    knobs = {r.name: turned(r) for r in vp.variant_grid()}
    want = {V13: "exit_all_day", V14: "fill_rr_every_setup", V15: "full_history_only",
            V16: "tp_scale", V17: "hold_stop_to_tp2"}
    assert {n: knobs[n] for n in NEW} == {n: [k] for n, k in want.items()}
    assert not {k for n, ks in knobs.items() if n not in NEW for k in ks} & set(want.values())
    assert _variant(V13).exit_all_day == 14 and config.VIVEK_PARITY_EXIT_ALL_DAYS == (14,)


def test_every_variant_is_the_right_kind_and_says_in_words_what_it_does():
    kinds = {r.name: r.kind() for r in vp.variant_grid()}
    assert {n: kinds[n] for n in NEW} == KIND
    assert {n for n, k in kinds.items() if k == "exit_rule" and n not in NEW} == {
        n for n in kinds if n.startswith(("V1_", "V2_", "V11_"))}
    words = {r.name: vp._delta_desc(r) for r in vp.variant_grid()}
    for name, text in words.items():
        assert text != name and text.isascii() and "|" not in text, name
    assert words[V13] == "all sold at the first close on or after day 14, before or after TP1"
    assert words[V14] == "R:R under 1.5 at the fill refused on every setup (live: break, reclaim only)"
    assert words[V15] == "no plan whose level stands on fewer than 200 of its own bars"
    assert words[V16] == "bank 50/25/15% at TP1/TP2/TP3 (live 25/50/15%), 10% runs on"
    assert words[V17] == "after TP1 the entry stop stands until TP2 (live: break-even at TP1)"


def _small_run(monkeypatch, **kw) -> dict:
    for knob, n in (("BOOTSTRAP_N", 20), ("PLACEBO_N", 5), ("RANDOM_DRAWS", 2)):
        monkeypatch.setattr(config, f"VIVEK_PARITY_{knob}", n)
    monkeypatch.setattr(config, "VIVEK_PARITY_REPLICATE", False)

    def fake_load(mk, limit, period, exclude_symbols=None, workers=1):
        # 0 and 3 stand on a short average; 3 is also a name listed 100 days late
        bars = {i: [FLAT] * (i + 1) + RUNNER + [FLAT] * 30 for i in range(6)}
        ss = [_name(f"{mk[:1].upper()}{i}", bars[i], market=mk,
                    days=[d + (100 if i == 3 else 0) for d in range(len(bars[i]))],
                    signals=[(i + 1, {"1W": _plan(short=i % 3 == 0)})]) for i in range(6)]
        return ss, {"symbols": 6, "universe": 6, "sampled_pct": 100.0, "replayed": 6, "signals": 6,
                    "sampled_symbols": [s.symbol for s in ss]}

    monkeypatch.setattr(vp, "load_market_series", fake_load)
    monkeypatch.setattr(vp, "fx_rates", lambda: {"audusd": 0.66, "source": "fallback"})
    # the newest bar is day 175 (name 3's), so 175 days back is day 0
    return vp.run_parity(["asx", "nasdaq"], 6, "175d", workers=1, **kw)


def test_the_tables_and_the_log_carry_the_new_variants_and_the_history_table(monkeypatch, capsys):
    rep = _small_run(monkeypatch)
    for name in NEW:
        assert rep["variants"][name]["kind"] == KIND[name]
    # 12 trades, 4 of them on a short average; V15 takes the other 8
    assert rep["baseline"]["portfolio"]["taken"] == 12
    assert rep["variants"][V15]["portfolio"]["taken"] == 8
    vp.print_parity(rep)
    log, md = capsys.readouterr().out, vp.summary_markdown(rep)
    assert md in log and md.isascii()
    for r in vp.variant_grid():
        assert f"| {r.name} | {vp._delta_desc(r)} | " in md, r.name
    assert "### Did the level stand on a full 200 bars? (live rules)" in md
    # every trade: 25% at +2R, 50% at +4R, 25% at +1.8R (house +2R) = 2.95 (3.0)
    assert "| all | a full 200 | 8 / +2.950 (+3.000) | " in md
    assert "| all | a short history | 4 / +2.950 (+3.000) | " in md
    assert "| asx | short: the download starts too late | 1 / +2.950 (+3.000) | " in md
    assert "| all | short: the name is young | 2 / +2.950 (+3.000) | " in md
    assert "| 1W setups only | short: the download starts too late | 2 / +2.950 (+3.000) | " in md
    assert f"(the download begins about: asx {_day(0)}, nasdaq {_day(0)})" in md
    slim = next(t for t in rep["trades"] if t["symbol"] == "A0")
    assert slim["sma_proxy"] is True and slim["first_bar"] == _day(0)


def test_the_history_table_is_there_whether_or_not_a_variant_ran(monkeypatch):
    """Four slots: 0 and 1 of each market fill them, 2, 4 and 5 are refused, and
    3, a hundred days later, finds room. So the book holds 6 of the 12 signals,
    and only the every-signal half of the table still counts all 12."""
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 4)
    rep = _small_run(monkeypatch, run_variants=False)
    assert rep["variants"] == {}
    h = rep["baseline"]["history"]
    for block, want in ((h["book"], [2, 4, 2, 2]), (h["all_signals"], [8, 4, 2, 2])):
        assert [block["overall"][k]["n"] for k in ("full", "short", "cut_by_download", "young")] == want
        assert set(block["by_market"]) == {"asx", "nasdaq"} and block["overall"]["not_recorded"] == 0
    assert "a short history" in vp.summary_markdown(rep)
    assert vp.history_lines({}) == []                 # a report written before the table


def test_the_caveats_say_what_the_replay_cannot_answer():
    text = "\n".join(vp._caveats())
    assert text.isascii()
    for want in ("filled at the OPEN of that name's next bar", "15 minutes after the bell",
                 "a day the name has not traded", f"this grid tries {len(vp.variant_grid())}",
                 "for the variants that sell differently (" + ", ".join(
                     r.name for r in vp.variant_grid() if r.kind() == "exit_rule") + ")"):
        assert want in text, want
    assert math.isfinite(config.VIVEK_PARITY_DOWNLOAD_START_DAYS)
