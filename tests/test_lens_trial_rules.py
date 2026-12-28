"""The rules of the four-way test (scanner/lens_trial_rules.py). Three questions:

* ARE THE SIGNALS THE SCREENS' OWN? Each is held to what that screen's own replay
  lists on the same prices, and to what its live page would have shown that day.
* IS A TRADE BOUGHT AND SOLD THE WAY THE PASS MARK SAYS? The ladder is held to
  scanner/rmodel.py and the trailing exit to Ignition's own walk, with every
  difference named; the rest is one small case at a time, with the answer typed in.
* DOES IT EVER LOOK AHEAD? Cut the prices off at a day, and nothing that was bought
  or sold by then may change.

All on made-up prices (tests/made_up_market.py) or bars typed in here: no real
price goes through the test before the run itself.
"""
from __future__ import annotations

import ast
import dataclasses
import json
import pathlib
from collections import Counter
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from phasemap.backtest import harness
from phasemap.engine import scanner as phasemap_page
from phasemap.tests import synth
from scanner import config, rmodel
from scanner import lens_trial_rules as R
from scanner.ignition import backtest as ignition_replay
from scanner.ignition import engine as ignition
from scanner.momentum import backtest as momentum_replay
from scanner.momentum import config as momentum_config
from scanner.momentum import gates as momentum_gates
from scanner.momentum import screen as momentum_page
from tests.made_up_market import market
from tests.test_ignition import build as coil
from tests.test_ignition_fences import _clock_reads, _closure, _imports

ROOT = pathlib.Path(__file__).resolve().parents[1]
# Ignition's real thresholds fire about once in four made-up shares of ten years.
# With these it fires often. Its code and ours both read them when called.
EASY = {"IGNITION_RIBBON_MAX": 0.60, "IGNITION_ATR_PCTL_MAX": 1.0, "IGNITION_VOL_PCTL_MAX": 1.0,
        "IGNITION_MIN_DRAWDOWN": 0.0, "IGNITION_RVOL_MIN": 1.0}


def _easy(patch) -> None:
    for name, value in EASY.items():
        patch.setattr(config, name, value)


def _bars(frames: dict, mk: str = "asx") -> list:
    return [R.bars_of(k, mk, f, "Made Up Ltd", "Materials") for k, f in frames.items()]


def _all_trades(bars: list) -> SimpleNamespace:
    sessions = R.sessions_of(bars)
    got = [R.trades_of(b, sessions) for b in bars]
    return SimpleNamespace(bars=bars, sessions=sessions, by=[(b, t, c) for b, (t, c) in zip(bars, got)],
                           trades=[t for ts, _ in got for t in ts])


@pytest.fixture
def easy(monkeypatch):
    _easy(monkeypatch)


@pytest.fixture
def alone(monkeypatch):
    """Only one screen, for a test that asks about no other: a third of the work."""
    screens = dict(R.SCREENS)
    return lambda who: monkeypatch.setattr(R, "SCREENS", {who: screens[who]})


def _halted(frames: dict, seed: int) -> dict:
    """Many short halts, the way Yahoo sends them: flat bars at the last close with no
    volume, and then the price is wherever it got to."""
    rng = np.random.default_rng(seed)
    out = {k: f.copy() for k, f in frames.items()}
    for f in out.values():
        for at in np.flatnonzero(rng.random(len(f) - 10) < 0.03) + 1:
            days = slice(at, at + int(rng.integers(1, 6)))
            f.iloc[days, :4], f.iloc[days, 4] = f["Close"].iloc[at - 1], 0.0
    return out


@pytest.fixture(scope="module")
def made():
    """A made-up ASX of 20 shares over five years, some listed late, all of them
    halted now and then, and every trade in it (Ignition eased)."""
    with pytest.MonkeyPatch.context() as patch:
        _easy(patch)
        frames, _ = market(20, 1300, seed=3, suffix=".AX", dollars=8e6)
        return _all_trades(_bars(_halted(frames, 3)))


@pytest.fixture(scope="module")
def calm():
    """Without a single halt: every bar can fill an order, which is what the other
    modules' ledgers take for granted."""
    return _bars(market(20, 1300, seed=8, suffix=".AX", dollars=8e6, halts=False)[0])


# ── the signals are the screens' own ─────────────────────────────────────────
# On both markets: price steps, turnover floors and price floors are not the same.

@pytest.mark.parametrize("mk", config.LENS_TRIAL_MARKETS)
def test_phasemap_signals_are_its_own_replays(made, mk):
    tiers = Counter()
    for b in (dataclasses.replace(b, market=mk) for b in made.bars):
        frame = R._frame(b)
        theirs = [s for s in harness.run_ticker(b.ticker, frame.reset_index(names="Date"), mk)
                  if s["direction"] == "bullish"]
        ours = list(R.phasemap_signals(b, frame))
        assert [(s.i, s.stop, s.row) for s in ours] == [
            (t["signal_index"], t["inv_low"], "judged" if t["card_tier"] in ("A+", "A") else "watch")
            for t in theirs]
        # out at the close where T1 is done, the floor is lost or the setup is dropped
        ends = [min((t[k] for k in ("t1_consumed_bar", "dead_bar", "end_index") if t[k] is not None),
                    default=None) for t in theirs]
        assert [None if s.over is None else int(np.argmax(s.over)) for s in ours] == ends
        # the level an open must be under to be bought at is the one a close past it calls T1 done
        for s, t in zip(ours, theirs):
            if t["t1_consumed_bar"] is not None:
                assert np.flatnonzero(b.c[s.i + 1:] > s.done)[0] + s.i + 1 == t["t1_consumed_bar"]
        tiers.update((t["tier"], t["card_tier"]) for t in theirs)
    assert sum(tiers.values()) > 60
    # the grade the replay publishes and the grade that day's card showed do differ
    assert tiers["A", "Watch"] > 0
    # one bar short of the history it asks for, it lists nothing
    for b in (_until(b, b.day[248]) for b in made.bars):
        assert list(R.phasemap_signals(b, R._frame(b))) == []


def test_phasemap_bars_keep_their_place_when_its_cleaning_drops_some(monkeypatch):
    """Its cleaning may drop a row. Every signal must still point at the right bar."""
    b = _bars(market(1, 900, seed=5, suffix=".AX", halts=False)[0])[0]
    plain = [(s.i, s.stop) for s in R.phasemap_signals(b, R._frame(b))]
    assert len(plain) > 3
    real, gone = R.clean_bars, plain[0][0] - 60      # a bar no signal hangs on
    monkeypatch.setattr(R, "clean_bars", lambda df: real(df.drop(df.index[gone])))
    after = {s.i for s in R.phasemap_signals(b, R._frame(b))}
    assert plain[-1][0] in after


@pytest.mark.parametrize("mk, dollars", [("asx", 4e5), ("nasdaq", 4e6)])       # many too thin for its gates
@pytest.mark.parametrize("rule, row", [("A", "judged"), ("B", "rule_b")])
def test_momentum_signals_are_its_own_replays(monkeypatch, rule, row, mk, dollars):
    """Its replay hides a signal while a trade is open and skips a stop too near the
    signal's close. Both are this test's own business, so both are switched off."""
    real = rmodel.simulate_both

    def over_at_once(*args, **kw):
        a, b = real(*args, **kw)
        a["bars"] = 0
        return a, b
    monkeypatch.setattr(rmodel, "simulate_both", over_at_once)
    monkeypatch.setattr(momentum_config, "BT_MIN_STOP_PCT", 0.0)
    found = removed = funds = 0
    frames, _ = market(14, 1300, seed=4, dollars=dollars)
    for b in _bars(frames, mk):
        theirs, gated = momentum_replay.replay_symbol(frames[b.ticker], mk, name=b.name, sector=b.sector)
        ours = [s for s in R.momentum_signals(b, R._frame(b)) if s.row == row and s.i < len(b.day) - 1]
        assert [(str(b.day[s.i].astype("datetime64[D]")), round(s.stop, 8),
                 [round(x, 8) for x in s.targets], s.done) for s in ours] == [
            (t["signal_date"], t["stop"], t["targets"], pytest.approx(t["targets"][0])) for t in theirs
            if (t["rule"], t["direction"]) == (rule, "long")]
        found, removed = found + len(ours), removed + sum(gated.values())
        if len(ours) > 3:                           # the same prices under a fund's name or sector: not listed
            for fund in (dataclasses.replace(b, name="Made Up Index ETF"), dataclasses.replace(b, sector="Not Applic")):
                assert list(R.momentum_signals(fund, R._frame(fund))) == []
                funds += 1
    assert found > 40 and removed > 40 and funds > 4


@pytest.mark.parametrize("mk", config.LENS_TRIAL_MARKETS)
def test_ignition_signals_are_its_own_replays(made, easy, mk):
    found = early = 0
    for b in (dataclasses.replace(b, market=mk) for b in made.bars):
        prepared = ignition_replay.prepare({b.ticker: R._frame(b)}, mk)
        ours = [s for s in R.ignition_signals(b, R._frame(b)) if s.i < len(b.day) - 1]
        assert [s.i for s in ours if s.row == "judged"] == [s.i for s in ours if s.row == "own_floors"]
        ours = [s for s in ours if s.row == "judged"]
        if not prepared:                            # its replay drops a share too short or too thin
            assert ours == []
            continue
        rules = ignition.apply_rules(prepared[0].bf, ignition.Params.from_config(mk))
        triggers = np.flatnonzero(rules["trigger"])
        theirs = ignition_replay.trades_for(prepared[0], rules, entries=list(triggers))
        assert [str(b.day[s.i].astype("datetime64[D]")) for s in ours] == [t["trigger_date"] for t in theirs]
        assert [s.stop for s, t in zip(ours, theirs) if "stop" in t] == [t["stop"] for t in theirs if "stop" in t]
        assert {s.hold for s in ours} <= {ignition.bars(mk, "IGNITION_BT_MAX_HOLD")}
        found, early = found + len(ours), early + (triggers < ignition.bars(mk, "IGNITION_MIN_BARS") - 1).sum()
    assert found > 60 and early > 0


def _on_the_page(b, i: int) -> set:
    """The new longs each live page would have shown at the close of bar ``i``, asked of
    the page's own function with the prices up to that day only: {(who, row)}."""
    frame, out = R._frame(b).iloc[:i + 1], set()
    for card, _ in phasemap_page.scan_ticker(b.ticker, frame.reset_index(names="Date"), b.market):
        if (card["direction"], card["state"]) == ("bullish", "DISPLACED"):
            out.add(("phasemap", "watch" if card["tier"] == "Watch" else "judged"))
    if momentum_gates.gate_frame(frame, b.market, name=b.name, sector=b.sector) is None:
        line = momentum_page.screen_symbol(frame)
        out |= {("momentum", row) for rule, row in (("rule_a", "judged"), ("rule_b", "rule_b"))
                if line[rule + "_direction"] == "bull"}
    line = ignition.screen_frame(frame, b.market)
    return out | ({("ignition", "judged")} if line and line.get("bars_since") == 0 else set())


def test_the_live_pages_would_have_listed_the_same(made, easy):
    """On days with a signal and on days without one."""
    rng, seen = np.random.default_rng(1), Counter()
    for b in made.bars[:4]:
        ours: dict = {}
        for who, (find, _) in R.SCREENS.items():
            for s in find(b, R._frame(b)):
                if s.row != "own_floors":               # the same triggers a second time
                    ours.setdefault(s.i, set()).add((who, s.row))
        late = [i for i in ours if i >= 300]            # past every screen's shortest history
        for i in {*rng.choice(late, 12, replace=False).tolist(), *rng.integers(300, len(b.day), 4).tolist()}:
            assert _on_the_page(b, i) == ours.get(i, set()), (b.ticker, i)
            seen.update(ours.get(i, {"nothing"}))
    assert len(seen) == 6 and min(seen.values()) > 2, seen


# ── the walk against the screens' own ledgers ────────────────────────────────

def test_the_ladder_is_the_shared_ledgers(made):
    """Every Momentum trade again through scanner/rmodel.py, on the days the share
    traded: the same sales on the same days, in the same shares, at the same prices,
    with a stop filled at its level and at the day's worst. One difference, on
    purpose: a day that opens past a target sells at that open, not at the target."""
    seen = Counter()
    for b, trades, _ in made.by:
        plans = {(s.row, int(b.day[s.i])): s for s in R.momentum_signals(b, R._frame(b))}
        for t in (t for t in trades if t["who"] == "momentum"):
            s = plans[t["row"], t["sig"]]
            days = [(int(b.day[j]), b.o[j], b.h[j], b.l[j], b.c[j])
                    for j in np.flatnonzero((b.day >= t["day"]) & (b.v > 0))]
            for fill, prices in ((rmodel.STOP_FILL_LEVEL, [leg[2] for leg in t["legs"]]),
                                 (rmodel.STOP_FILL_BAR, t["worst"])):
                ledger = rmodel.open_trade("long", t["px"], s.stop, s.targets, s.scale)
                exits = rmodel.simulate(days, ledger, stop_fill=fill)["exits"]
                assert [(x["date"], x["reason"].replace("eod", "end"), x["pct"]) for x in exits] == [
                    (day, why, share) for day, _, _, share, why in t["legs"]]
                for x, (_, kind, _, _, why), price in zip(exits, t["legs"], prices):
                    if why.startswith("tp") and kind == "open":
                        assert price > x["price"] == s.targets[int(why[2]) - 1]
                        seen["opened past a target"] += 1
                    else:
                        assert price == pytest.approx(x["price"], abs=1e-7)      # it rounds, we do not
            seen.update(why for *_, why in t["legs"])
            seen["stopped", len(t["legs"])] += t["legs"][-1][4] == "stop"
    # at the first stop, at the price paid, at the first target, and there with the last tenth
    assert min(seen["stopped", n] for n in (1, 2, 3, 4)) > 3, seen
    assert seen["tp3"] > 10 and seen["end"] > 0 and seen["opened past a target"] > 3, seen


def _ignition_trades(b, sessions):
    """(trade, its signal, the bar it was bought on) of every judged Ignition trade."""
    signals = {int(b.day[s.i]): s for s in R.ignition_signals(b, R._frame(b)) if s.row == "judged"}
    for t in R.trades_of(b, sessions)[0]:
        if (t["who"], t["row"]) == ("ignition", "judged"):
            yield t, signals[t["sig"]], int(np.searchsorted(b.day, t["day"]))


@pytest.mark.parametrize("longest, reason", [(None, "trail"), (12, "time")])
def test_the_trailing_exit_is_ignitions_own_walk(calm, easy, alone, monkeypatch, longest, reason):
    """Every Ignition trade again through its own engine.simulate, on bars that all
    trade: the same day and price for a stop and for a close under the trail. The one
    difference: at its longest hold the engine sells at that very close. This test can
    act on a close only at the next open, and sells there."""
    alone("ignition")
    if longest:
        monkeypatch.setattr(config, "IGNITION_BT_MAX_HOLD", longest)
    seen, sessions = Counter(), R.sessions_of(calm)
    for b in calm:
        trail = ignition.base_features(R._frame(b), "asx")["trail"].to_numpy()
        for t, s, first in _ignition_trades(b, sessions):
            own = ignition.simulate(b.o, b.h, b.l, b.c, trail, start=first, entry=t["px"], stop=s.stop,
                                    max_hold=s.hold)
            (day, kind, price, share, why), out = t["legs"][0], own["exit_bar"]
            assert share == 1.0
            if own["reason"] == "time":
                assert (day, kind, price, why) == (b.day[out + 1], "open", b.o[out + 1], "rule")
            else:
                assert (day, price) == (b.day[out], own["fills"][0][1])
                assert why == {"stop": "stop", "trail": "end" if own["pending"] else "rule",
                               "open": "end"}[own["reason"]]
            seen[own["reason"]] += 1
    assert seen["stop"] > 10 and seen[reason] > 10, seen


def test_a_halt_is_a_stretch_nobody_can_sell_in(made, easy, alone):
    """The other difference. Ignition's own walk sells on a halted day too. Hand it only
    the days the share traded, with a close under the trail during a halt read on the
    day before the halt, and it gives every trade here."""
    alone("ignition")
    halted = Counter()
    for b in made.bars:
        feats = ignition.base_features(R._frame(b), "asx")
        under, traded = (feats["close"] < feats["trail"]).to_numpy(), np.flatnonzero(b.v > 0)
        out = np.logical_or.reduceat(under, traded)     # any bar from this one to the next that trades
        for t, s, first in _ignition_trades(b, made.sessions):
            own = ignition.simulate(*(x[traded] for x in (b.o, b.h, b.l, b.c)), np.where(out, 1e9, 0.0),
                                    start=int(np.searchsorted(traded, first)), entry=t["px"], stop=s.stop)
            day, _, price, _, why = t["legs"][0]
            assert (day, price) == (b.day[traded[own["exit_bar"]]], own["fills"][0][1])
            plain = ignition.simulate(b.o, b.h, b.l, b.c, feats["trail"].to_numpy(), start=first,
                                      entry=t["px"], stop=s.stop)
            halted[why, b.day[plain["exit_bar"]] == day] += 1
    assert halted["rule", True] > 10 and halted["rule", False] > 3, halted     # it does make a difference


# ── no look-ahead ────────────────────────────────────────────────────────────

def _until(b, day: int, at_the_open: bool = False):
    """The bars as they stood after that day's close, or at its open: one price, and
    nobody knows yet where it will go or how much will trade."""
    keep = b.day <= day
    cut = dataclasses.replace(b, **{f: getattr(b, f)[keep] for f in ("day", "o", "h", "l", "c", "v")})
    if at_the_open and cut.day[-1] == day:
        cut.h[-1] = cut.l[-1] = cut.c[-1] = cut.o[-1]
        cut.v[-1] = min(cut.v[-1], 1.0)
    return cut


def _still_there(b, trades: list, sessions, day: int, at_the_open: bool, checked: Counter) -> None:
    """Cut the prices off on that day: every trade bought by then is still there with its
    price, its stop and every sale made by then; nothing else is."""
    cut, _ = R.trades_of(_until(b, day, at_the_open), sessions[sessions <= day])
    known = [t for t in trades if t["day"] <= day]
    assert [{**t, "legs": 0, "worst": 0} for t in cut] == [{**t, "legs": 0, "worst": 0} for t in known]
    for now, whole in zip(cut, known):
        done = [leg for leg in whole["legs"] if leg[4] != "end" and
                (leg[0] < day or leg[0] == day and (leg[1] == "open" or not at_the_open))]
        assert now["legs"][:len(done)] == done
        over = sum(leg[0] < day + (not at_the_open) for leg in done)    # the day's worst is known at its close
        assert now["worst"][:over] == whole["worst"][:over]
        rest = now["legs"][len(done):]          # what was still held is marked at the last price
        assert [leg[4] for leg in rest] == ["end"] * (len(done) < len(whole["legs"]))
        checked["held" if rest else "sold"] += 1
        checked["sold that very day"] += any(leg[0] == day for leg in done)


@pytest.mark.parametrize("at_the_open", [False, True])
@pytest.mark.parametrize("who", list(R.SCREENS))
def test_cutting_the_prices_off_changes_nothing_that_was_already_done(made, easy, alone, who, at_the_open):
    """Stop the prices on the days a trade is signalled, bought and sold: after the close,
    and at the open, where a buy or a sale made at that open may not know the rest of the
    day."""
    alone(who)
    checked = Counter()
    for b, trades, _ in made.by[:8]:
        trades = [t for t in trades if t["who"] == who]
        mine = [(t, sold) for t in trades
                if (sold := [leg[0] for leg in t["legs"] if leg[1] == "open" or not at_the_open])]
        for day in sorted({d for t, sold in mine[::len(mine) // 2 + 1] for d in (t["sig"], t["day"], sold[0], sold[-1])}):
            _still_there(b, trades, made.sessions, day, at_the_open, checked)
    assert min(checked[how] for how in ("held", "sold", "sold that very day")) > 7, checked


@pytest.mark.parametrize("at_the_open", [False, True])
def test_a_wrong_price_does_not_look_ahead_either(run, at_the_open):
    """The same for a signal on each day of a stretch full of them, cut off on each day: what
    an order does hangs on that day and the close before it, never on whether the price
    comes back."""
    b, checked, refused = _share(*WRONG_STRETCH), Counter(), 0
    for i in range(299, len(b.day) - 1):
        trades, counts = run(b, _signal(i=i, stop=8.0, targets=(12.0, 13.0), scale=(0.5, 0.5), over=_over(b, 303, 310)))
        refused += counts.get("wrong_price", 0)
        for day in b.day[i:]:
            _still_there(b, trades, b.day, int(day), at_the_open, checked)
    # days 301, 304, 305 (back from the day before), 315 (back from its close) and 319 open at a wrong price
    assert refused == 5 and min(checked[how] for how in ("held", "sold", "sold that very day")) > 7, (refused, checked)


def test_the_calendar_does_not_look_ahead_either():
    """On days when about a quarter of the shares trade every one of them counts, so one
    that is only listed later would show."""
    rng, shares = np.random.default_rng(5), []
    for _ in range(24):
        day = np.arange(int(rng.integers(0, 150)), 200)
        ones = np.ones(len(day))
        shares.append(R.Bars("X", "asx", "", "", day, ones, ones, ones, ones, (rng.random(len(day)) < 0.3) * 1.0))
    whole = R.sessions_of(shares)
    assert 60 < len(whole) < 180
    for day in range(20, 200, 10):
        assert np.array_equal(R.sessions_of([_until(b, day) for b in shares if b.day[0] <= day]), whole[whole <= day])


# ── what is true of every trade ──────────────────────────────────────────────

def _why_not(b, s, sessions, free: int) -> str:
    """Why a signal makes no trade, worked out a second time from the words of the pass
    mark and from nothing later than the next session's open. "" = it has to be bought."""
    price, dollars = config.VIVEK_BOT_MIN_PRICE[b.market], config.VIVEK_BOT_MIN_ADV[b.market]
    if s.row == "own_floors":
        price, dollars = 0.0, config.IGNITION_MIN_BASE_TURNOVER[b.market]
    if b.day[s.i] not in sessions:
        return "not_a_session"
    if s.i < 249 or b.v[s.i] == 0 or b.c[s.i] < price or np.mean((b.c * b.v)[s.i - 19:s.i + 1]) < dollars:
        return "not_buyable"
    if b.day[s.i] < free:
        return "trade_open"
    later = sessions[sessions > b.day[s.i]]
    if not len(later):
        return "no_next_session"
    there = np.flatnonzero((b.day == later[0]) & (b.v > 0))
    if not len(there):
        return "no_trade_next_session"
    px, before = b.o[there[0]], b.c[there[0] - 1]
    if px > 4 * before or 4 * px < before:
        return "wrong_price"
    below = 100 * (px - s.stop) / px
    return ("gap_below_stop" if px <= s.stop else "past_target" if px >= s.done else
            "stop_too_tight" if below < 1 else "wide_stop" if below > 25 else "")


def _left_for_a_reason(b, trades, counts, sessions) -> None:
    """Every signal became a trade or was left for the reason it should have been. A
    trade dropped for how its days turned out would be the worst thing in here."""
    for who, (find, rows) in R.SCREENS.items():
        signals = list(find(b, R._frame(b)))
        for row in rows:
            mine, seen, free = [t for t in trades if (t["who"], t["row"]) == (who, row)], Counter(), 0
            for s in (s for s in signals if s.row == row):
                why = _why_not(b, s, sessions, free)
                seen.update(["signals", why or "trades"])
                if not why:
                    assert mine and mine[0]["sig"] == b.day[s.i], (b.ticker, who, row, s.i)
                    free = mine.pop(0)["legs"][-1][0]
            assert not mine and seen == Counter(counts[who][row])


def _keeps_the_rules(b, trades, sessions) -> None:
    after, at = dict(zip(sessions, sessions[1:])), {int(d): k for k, d in enumerate(b.day)}
    closed: dict = {}
    for t in trades:
        assert list(t) == ["who", "row", "mk", "sym", "sig", "day", "px", "stop", "legs", "worst"]
        assert json.loads(json.dumps(t)) == t
        assert (t["mk"], t["sym"], t["day"]) == ("asx", b.ticker, after[t["sig"]])
        assert t["px"] == b.o[at[t["day"]]]
        assert 1.0 <= (t["px"] - t["stop"]) / t["px"] * 100 <= 25.0
        assert sum(leg[3] for leg in t["legs"]) == pytest.approx(1.0, abs=1e-12)
        assert all(leg[3] > 0 for leg in t["legs"])
        days = [leg[0] for leg in t["legs"]]
        assert days == sorted(days) and days[0] >= t["day"] and set(days) <= set(sessions.tolist())
        for (day, kind, price, _, why), worst in zip(t["legs"], t["worst"], strict=True):
            k = at[day]
            o, c, before = b.o[k], b.c[k], b.c[k - 1]
            low = b.l[k] if 4 * b.l[k] >= before else min(o, c)         # a wrong one: the open or the close
            high = b.h[k] if b.h[k] <= 4 * before else max(o, c)
            if kind == "open":
                assert price == o and b.v[k] > 0
            elif kind == "in":                      # a vendor's open or close may lie outside its own range
                assert min(low, o, c) <= price <= max(high, o, c) and b.v[k] > 0
            else:
                assert (kind, why, price) == ("close", "end", c) and not np.isin(b.day[k + 1:], sessions).any()
            assert worst == (min(price, low) if why == "stop" else price)
            assert kind == "close" or before / 4 <= o <= 4 * before     # nothing fills on a day that opens wrong
        # one open trade a share: the next signal comes on or after the day the last one was closed
        assert t["sig"] >= closed.get((t["who"], t["row"]), 0)
        closed[t["who"], t["row"]] = days[-1]


def test_every_trade_keeps_the_shape_and_the_rules(made):
    assert Counter((t["who"], t["row"]) for t in made.trades).keys() == {
        (who, row) for who, (_, rows) in R.SCREENS.items() for row in rows}
    for b, trades, _ in made.by:
        assert ((b.l <= np.minimum(b.o, b.c)) & (np.maximum(b.o, b.c) <= b.h)).all()    # proper bars, all of them
        _keeps_the_rules(b, trades, made.sessions)


def test_no_signal_is_left_for_what_happened_after_the_open(made, easy):
    for b, trades, counts in made.by:
        _left_for_a_reason(b, trades, counts, made.sessions)
    assert {why for _, _, c in made.by for rows in c.values() for tally in rows.values() for why in tally} >= {
        "trade_open", "not_buyable", "no_trade_next_session", "gap_below_stop", "past_target", "stop_too_tight",
        "wide_stop"}


def _odd(frames: dict, seed: int) -> dict:
    """What a vendor can send, a kind for each share in turn."""
    rng, out, ohlc = np.random.default_rng(seed), {}, ["Open", "High", "Low", "Close"]
    for n, (k, f) in enumerate(frames.items()):
        f = f.copy()
        kind = ("never moves", "under a cent", "wrong prices", "no volume", "holes", "days missing", "upside down",
                "opens outside its range", "days doubled", "whole dollars only")[n % 10]
        if kind == "never moves":
            f[ohlc] = 1.0
        elif kind == "under a cent":
            f[ohlc] *= 1e-4
        elif kind == "wrong prices":                # a hundredth, a hundred times and nothing at all
            f.iloc[rng.choice(np.arange(300, len(f)), 9, replace=False), :4] *= np.repeat([[0.01], [100.0], [0.0]], 3, 0)
        elif kind == "no volume":
            f["Volume"] = 0.0
        elif kind == "holes":
            f = f.mask(rng.random(f.shape) < 0.05)
        elif kind == "days missing":
            f = f[rng.random(len(f)) < 0.7]
        elif kind == "upside down":
            f[["High", "Low"]] = f[["Low", "High"]].to_numpy()
        elif kind == "opens outside its range":
            f["Open"] *= rng.choice([0.9, 1.0, 1.1], len(f))
        elif kind == "days doubled":
            f = pd.concat([f, f.iloc[-300:-200] * 1.5])
        else:
            f[ohlc] = f[ohlc].round(0).clip(lower=1.0)
        out[k] = (kind, f)
    return out


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_odd_prices_break_nothing(easy):
    """No kind of bad price stops the code or bends a rule."""
    frames, _ = market(20, 900, seed=61, suffix=".AX", dollars=8e6)
    odd = [(kind, _bars({k: f})[0]) for k, (kind, f) in _odd(frames, 61).items()]
    sessions, traded, refused = R.sessions_of([b for _, b in odd]), Counter(), Counter()
    for kind, b in odd:
        assert (np.diff(b.day) > 0).all() and min(b.o.min(), b.h.min(), b.l.min(), b.c.min()) > 0
        assert np.isfinite([b.o, b.h, b.l, b.c, b.v]).all()
        trades, counts = R.trades_of(b, sessions)
        _keeps_the_rules(b, trades, sessions)
        _left_for_a_reason(b, trades, counts, sessions)
        traded[kind] += len(trades)
        refused[kind] += sum(tally.get("wrong_price", 0) for rows in counts.values() for tally in rows.values())
    assert {kind for kind, n in traded.items() if not n} == {"never moves", "under a cent", "no volume"}, traded
    assert {kind for kind, n in refused.items() if n} == {"wrong prices"}, refused


# ── one case at a time ───────────────────────────────────────────────────────

DAY = 18262                     # 1 January 2020: the day of a typed share's first bar
LADDER = {"targets": (11.0, 12.0, 13.0), "scale": (0.25, 0.50, 0.15), "done": 11.0}


def _share(*after, before=300, price=10.0, volume=1e6, ticker="TST.AX", mk="asx", first=DAY):
    """``before`` quiet bars at one price, then the bars of the case, each (open,
    high, low, close) or with a volume of its own."""
    rows = [(price,) * 4 + (volume,)] * before + [(*bar, volume)[:5] for bar in after]
    return R.Bars(ticker, mk, "Test Ltd", "Materials", first + np.arange(len(rows)),
                  *np.array(rows, dtype=float).T)


def _signal(i=299, stop=9.0, **kw):
    return R.Signal("judged", i, stop, **kw)


@pytest.fixture
def run(monkeypatch):
    """(trades, what became of the signals) when a screen says exactly this."""
    def go(b, *signals, sessions=None):
        monkeypatch.setattr(R, "SCREENS", {"screen": (lambda b, frame: list(signals), ("judged",))})
        trades, counts = R.trades_of(b, b.day if sessions is None else sessions)
        return trades, counts["screen"]["judged"]
    return go


def _over(b, *bars):
    """The screen is out at the close of these bars."""
    return np.isin(np.arange(len(b.day)), bars)


QUIET = (10.0, 10.2, 9.9, 10.1)
# One wrong open; a day that is wrong from its open on, and back; a wrong high; a wrong low; a
# wrong close, so that the next open looks wrong; a level that jumps ten times and stays
WRONG_STRETCH = (QUIET, (50.0, 50.1, 9.9, 10.1), QUIET, QUIET, (0.1, 0.1, 0.1, 0.1), QUIET, QUIET,
                 (10.0, 90.0, 9.9, 12.5), QUIET, (10.0, 10.1, 0.1, 9.9), QUIET, QUIET, (10.0, 10.1, 7.9, 8.1), QUIET,
                 (10.1, 10.2, 1.0, 1.1), QUIET, QUIET, (10.1, 13.1, 10.0, 13.0), QUIET,
                 (101.0, 102.0, 100.0, 101.0), (101.0, 102.0, 100.0, 101.0), (101.0, 102.0, 100.0, 101.0))


@pytest.mark.parametrize("bar, stop, done, why", [
    ((9.0, 9.5, 8.9, 9.2), 9.0, np.inf, "gap_below_stop"),          # opens at the stop
    ((8.5, 9.5, 8.4, 9.2), 9.0, np.inf, "gap_below_stop"),          # ... and under it
    ((11.0, 11.5, 10.9, 11.2), 9.0, 11.0, "past_target"),           # at the first target
    ((11.3, 11.5, 11.2, 11.4), 9.0, 11.0, "past_target"),           # ... and past it
    ((12.5, 12.6, 12.4, 12.5), 12.40, np.inf, "stop_too_tight"),    # 0.8% away
    ((16.0, 16.1, 15.9, 16.0), 11.9, np.inf, "wide_stop"),          # 25.6% away
    ((10.0, 10.1, 9.9, 10.0), np.nan, np.inf, "wide_stop"),         # no stop at all is no trade
    ((10.0, 10.0, 10.0, 10.0, 0), 9.0, np.inf, "no_trade_next_session"),
    ((40.1, 41.0, 40.0, 40.5), 35.0, np.inf, "wrong_price"),        # over four times the close before
    ((2.49, 2.6, 2.4, 2.5), 2.2, np.inf, "wrong_price"),            # ... and under a quarter of it
    ((2.49, 2.6, 2.4, 2.5), 9.0, np.inf, "wrong_price"),            # said before the stop is looked at
    ((40.1, 41.0, 40.0, 40.5, 0), 35.0, np.inf, "no_trade_next_session"),
])
def test_a_buy_that_is_refused(run, bar, stop, done, why):
    assert run(_share(bar, QUIET), _signal(stop=stop, done=done)) == ([], {"signals": 1, "trades": 0, why: 1})


@pytest.mark.parametrize("price, stop", [(12.5, 12.375), (16.0, 12.0)])
def test_a_stop_exactly_1_or_25_percent_away_is_allowed(run, price, stop):
    assert (price - stop) / price in (0.01, 0.25)
    trades, _ = run(_share((price, price, price, price)), _signal(stop=stop))
    assert len(trades) == 1


@pytest.mark.parametrize("price, stop", [(40.0, 35.0), (2.5, 2.2)])
def test_an_open_exactly_four_times_away_is_a_price(run, price, stop):
    trades, _ = run(_share((price,) * 4), _signal(stop=stop))
    assert [t["px"] for t in trades] == [price]


def test_the_distance_to_the_stop_is_measured_from_the_price_paid(run):
    """11.5% under the signal's close, but the share opened at 13."""
    assert run(_share((13.0, 13.2, 12.9, 13.0)), _signal(stop=8.85))[1]["wide_stop"] == 1


def test_no_bar_at_all_on_the_next_session(run):
    b = _share(QUIET, QUIET, QUIET)
    keep = np.arange(len(b.day)) != 300
    gap = dataclasses.replace(b, **{f: getattr(b, f)[keep] for f in ("day", "o", "h", "l", "c", "v")})
    assert run(gap, _signal(), sessions=b.day)[1] == {"signals": 1, "trades": 0, "no_trade_next_session": 1}
    # the market was shut that day: the session after it is the next one
    assert run(gap, _signal())[0][0]["day"] == DAY + 301


def test_a_signal_on_the_newest_session_waits_for_the_next(run):
    b = _share(QUIET)
    assert run(b, _signal(i=300)) == ([], {"signals": 1, "trades": 0, "no_next_session": 1})


def test_a_signal_on_a_day_the_market_was_shut(run):
    b = _share(QUIET, QUIET)
    assert run(b, _signal(), sessions=b.day[b.day != DAY + 299])[1] == {
        "signals": 1, "trades": 0, "not_a_session": 1}


@pytest.mark.parametrize("after, legs, worst", [
    # still held when the bars end: marked at the last close
    ([QUIET, (10.1, 10.6, 10.0, 10.5)], [[301, "close", 10.5, 1.0, "end"]], [10.5]),
    # the buy day's own range counts
    ([(10.0, 10.2, 8.8, 9.1)], [[300, "in", 9.0, 1.0, "stop"]], [8.8]),
    # the stop and a target in one bar: the stop
    ([QUIET, (10.0, 11.5, 8.7, 11.0)], [[301, "in", 9.0, 1.0, "stop"]], [8.7]),
    # the price jumps through the stop: at the open
    ([QUIET, (8.5, 8.7, 8.2, 8.6)], [[301, "open", 8.5, 1.0, "stop"]], [8.2]),
    # a low exactly on the stop fills it, and a high exactly on a target fills that
    ([QUIET, (9.8, 9.9, 9.0, 9.7)], [[301, "in", 9.0, 1.0, "stop"]], [9.0]),
    ([QUIET, (10.1, 11.0, 10.0, 10.6)], [[301, "in", 11.0, 0.25, "tp1"], [301, "close", 10.6, 0.75, "end"]],
     [11.0, 10.6]),
    # ... or opens on it
    ([QUIET, (9.0, 9.7, 8.9, 9.6)], [[301, "open", 9.0, 1.0, "stop"]], [8.9]),
    # the whole ladder; the second day opens past the first target: at the open
    ([QUIET, (11.4, 11.6, 11.2, 11.5), (11.5, 12.3, 11.4, 12.2), (12.2, 13.5, 12.1, 13.4),
      (13.0, 13.1, 10.8, 10.9)],
     [[301, "open", 11.4, 0.25, "tp1"], [302, "in", 12.0, 0.5, "tp2"], [303, "in", 13.0, 0.15, "tp3"],
      [304, "in", 11.0, 0.1, "stop"]], [11.4, 12.0, 13.0, 10.8]),
    # two targets in one bar, then the rest is out at the first of them
    ([(10.0, 12.4, 9.9, 12.3), (12.0, 12.1, 10.5, 10.6)],
     [[300, "in", 11.0, 0.25, "tp1"], [300, "in", 12.0, 0.5, "tp2"], [301, "in", 11.0, 0.25, "stop"]],
     [11.0, 12.0, 10.5]),
    # after the first target the stop is the price paid, from the next bar on
    ([(10.0, 11.2, 9.6, 10.8), (10.8, 10.9, 9.7, 9.9)],
     [[300, "in", 11.0, 0.25, "tp1"], [301, "in", 10.0, 0.75, "stop"]], [11.0, 9.7]),
    # a vendor's bar that opens above its own high: the open is a price too
    ([QUIET, (11.2, 10.9, 10.8, 10.9)], [[301, "open", 11.2, 0.25, "tp1"], [301, "close", 10.9, 0.75, "end"]],
     [11.2, 10.9]),
    # a bar with no volume fills nothing, whatever its prices say
    ([QUIET, (8.5, 11.5, 8.5, 8.5, 0), (9.6, 9.8, 9.5, 9.7)], [[302, "close", 9.7, 1.0, "end"]], [9.7]),
])
def test_how_a_trade_is_sold(run, after, legs, worst):
    trades, counts = run(_share(*after), _signal(**LADDER))
    assert counts == {"signals": 1, "trades": 1}
    assert [(t["sig"], t["day"], t["px"], t["stop"]) for t in trades] == [(DAY + 299, DAY + 300, 10.0, 9.0)]
    assert trades[0]["legs"] == [[DAY + day, *rest] for day, *rest in legs]
    assert trades[0]["worst"] == worst


@pytest.mark.parametrize("after, legs, worst", [
    # a stop: one day opens at a fifth of the price and comes back, so the next open is five
    # times the wrong close: neither fills. The day after that does
    ([QUIET, (2.0, 2.1, 1.9, 2.0), QUIET, (9.8, 9.9, 8.8, 9.2)], [[303, "in", 9.0, 1.0, "stop"]], [8.8]),
    # only the open is wrong: the low of that day touches the stop and fills nothing either
    ([QUIET, (2.0, 10.2, 8.5, 10.0), (9.8, 9.9, 8.9, 9.5)], [[302, "in", 9.0, 1.0, "stop"]], [8.9]),
    # a target: not on the day that opens at 45, but on the next
    ([QUIET, (45.0, 46.0, 10.0, 10.2), (10.3, 11.5, 10.2, 11.2)],
     [[302, "in", 11.0, 0.25, "tp1"], [302, "close", 11.2, 0.75, "end"]], [11.0, 11.2]),
    # a wrong high alone: the close stands in for it, under the first target and over it; then the open
    ([QUIET, (10.0, 45.0, 9.9, 10.3)], [[301, "close", 10.3, 1.0, "end"]], [10.3]),
    ([QUIET, (10.0, 45.0, 9.9, 11.2)], [[301, "in", 11.0, 0.25, "tp1"], [301, "close", 11.2, 0.75, "end"]], [11.0, 11.2]),
    ([QUIET, (11.4, 45.0, 9.9, 10.3)], [[301, "open", 11.4, 0.25, "tp1"], [301, "close", 10.3, 0.75, "end"]],
     [11.4, 10.3]),
    # a wrong low alone: the close stands in for it, over the stop and under it, where it is the worst price too
    ([QUIET, (10.0, 10.2, 2.0, 9.8)], [[301, "close", 9.8, 1.0, "end"]], [9.8]),
    ([QUIET, (10.0, 10.2, 2.0, 8.9)], [[301, "in", 9.0, 1.0, "stop"]], [8.9]),
    ([QUIET, (8.6, 9.2, 2.0, 9.1)], [[301, "open", 8.6, 1.0, "stop"]], [8.6]),
    # wrong the other way round, a high that is far too low and a low that is far too high: the close stands in too
    ([QUIET, (10.0, 1.0, 9.9, 11.2)], [[301, "in", 11.0, 0.25, "tp1"], [301, "close", 11.2, 0.75, "end"]], [11.0, 11.2]),
    ([QUIET, (10.0, 10.2, 45.0, 8.9)], [[301, "in", 9.0, 1.0, "stop"]], [8.9]),
    # the buy day's own high and low, against the close of the day before it (10)
    ([(10.0, 40.1, 2.4, 10.3)], [[300, "close", 10.3, 1.0, "end"]], [10.3]),
    # exactly four times is a price: the low fills the stop, the high all three targets
    ([(10.0, 10.2, 2.5, 10.3)], [[300, "in", 9.0, 1.0, "stop"]], [2.5]),
    ([(10.0, 40.0, 9.9, 10.3)], [[300, "in", 11.0, 0.25, "tp1"], [300, "in", 12.0, 0.5, "tp2"],
                                 [300, "in", 13.0, 0.15, "tp3"], [300, "close", 10.3, 0.1, "end"]],
     [11.0, 12.0, 13.0, 10.3]),
    # a level that jumps ten times and stays: nothing on the day of the jump, then it is the price
    ([QUIET, (101.0, 102.0, 100.0, 101.0), (101.5, 103.0, 100.0, 102.0)],
     [[302, "open", 101.5, 0.25, "tp1"], [302, "open", 101.5, 0.5, "tp2"], [302, "open", 101.5, 0.15, "tp3"],
      [302, "close", 102.0, 0.1, "end"]], [101.5, 101.5, 101.5, 102.0]),
    # a real crash that opens normal: the stop is filled at its level, and the close is the worst of the day
    ([QUIET, (10.0, 10.1, 1.9, 2.0), (2.1, 2.2, 2.0, 2.1)], [[301, "in", 9.0, 1.0, "stop"]], [2.0]),
    # a real crash overnight, three times down: that is a price, and the stop goes at it
    ([QUIET, (3.4, 3.5, 3.0, 3.1)], [[301, "open", 3.4, 1.0, "stop"]], [3.0]),
])
def test_a_wrong_price_fills_nothing(run, after, legs, worst):
    trades, _ = run(_share(*after), _signal(**LADDER))
    assert [(t["px"], t["worst"]) for t in trades] == [(10.0, worst)]
    assert trades[0]["legs"] == [[DAY + day, *rest] for day, *rest in legs]


def test_a_rule_waits_for_the_first_open_that_is_a_price(run):
    """Out at the close of day 301. Day 302 opens at a tenth, day 303 back at ten times
    that: neither is a price anybody sells at."""
    b = _share(QUIET, QUIET, (1.0, 1.1, 0.9, 1.0), QUIET, (9.7, 9.8, 9.6, 9.7))
    assert run(b, _signal(over=_over(b, 301)))[0][0]["legs"] == [[DAY + 304, "open", 9.7, 1.0, "rule"]]


def test_the_screens_see_the_bars_as_they_are(monkeypatch):
    """The stand-ins are for orders alone."""
    seen, b = [], _share((10.0, 45.0, 2.0, 10.3), (10.4, 45.0, 2.0, 10.1))
    monkeypatch.setattr(R, "SCREENS", {"screen": (lambda b, frame: seen.append((b, frame)) or [], ("judged",))})
    R.trades_of(b, b.day)
    assert seen[0][0] is b and seen[0][1].iloc[300, :4].tolist() == [10.0, 45.0, 2.0, 10.3]
    wrong_open, orders = R.wrong_prices(b)
    assert not wrong_open.any() and (b.h[300], b.l[300]) == (45.0, 2.0)
    assert orders.h[300:].tolist() == [10.3, 10.4] and orders.l[300:].tolist() == [10.0, 10.1]


def test_no_dust_is_left_of_a_trade_that_sold_everything(run):
    """1 - 0.1 - 0.3 - 0.6 is not quite 0 to a computer."""
    assert 1 - 0.1 - 0.3 - 0.6 > 0
    trades, _ = run(_share((10.0, 13.5, 9.9, 13.4), QUIET), _signal(**{**LADDER, "scale": (0.1, 0.3, 0.6)}))
    assert [leg[3:] for leg in trades[0]["legs"]] == [[0.1, "tp1"], [0.3, "tp2"], [0.6, "tp3"]]


def test_a_rule_waits_for_the_halt_to_end(run):
    """Out at the close of the second day; the share is halted for two sessions and
    comes back lower. The sale is at the open it comes back at."""
    b = _share(QUIET, QUIET, (10.1,) * 4 + (0,), (10.1,) * 4 + (0,), (9.4, 9.9, 9.3, 9.8), QUIET)
    trades, _ = run(b, _signal(over=_over(b, 301)))
    assert trades[0]["legs"] == [[DAY + 304, "open", 9.4, 1.0, "rule"]]
    # Ignition's own walk would have sold on the halt's first day, when nobody could
    own = ignition.simulate(b.o, b.h, b.l, b.c, np.where(_over(b, 301), 99.0, 0.0), start=300, entry=10.0, stop=9.0)
    assert (own["exit_bar"], b.v[302]) == (302, 0)


def test_a_rule_is_never_acted_on_at_its_own_close(run):
    b = _share(QUIET, (10.1, 10.9, 10.0, 10.8), (10.3, 10.4, 10.2, 10.3))
    assert run(b, _signal(over=_over(b, 301)))[0][0]["legs"] == [[DAY + 302, "open", 10.3, 1.0, "rule"]]
    # decided on the last bar there is: no open left to sell at
    assert run(b, _signal(over=_over(b, 302)))[0][0]["legs"] == [[DAY + 302, "close", 10.3, 1.0, "end"]]


def test_a_rule_and_a_stop_on_one_day(run):
    """The stop still rests in the market on the day a rule decides. The morning after,
    the rule's order goes at the open, before any stop: also when that is under it."""
    b = _share(QUIET, (10.1, 10.2, 8.8, 9.2), QUIET)
    assert run(b, _signal(over=_over(b, 301)))[0][0]["legs"] == [[DAY + 301, "in", 9.0, 1.0, "stop"]]
    b = _share(QUIET, QUIET, (8.5, 8.6, 8.1, 8.2))
    trade = run(b, _signal(over=_over(b, 301)))[0][0]
    assert (trade["legs"], trade["worst"]) == ([[DAY + 302, "open", 8.5, 1.0, "rule"]], [8.5])


def test_the_longest_hold(run):
    """Three bars, the buy day's included, then the next open."""
    b = _share(QUIET, QUIET, QUIET, (10.4, 10.5, 10.3, 10.4))
    assert run(b, _signal(hold=3))[0][0]["legs"] == [[DAY + 303, "open", 10.4, 1.0, "rule"]]


def test_a_day_off_the_calendar_fills_nothing(run):
    """A stray bar on a holiday, volume and all: the stop under it is not filled
    there, and it cannot be the last day either."""
    b = _share(QUIET, (10.0, 10.1, 8.0, 8.1), (9.7, 9.8, 9.6, 9.7), (3.0, 3.0, 3.0, 3.0))
    trades, _ = run(b, _signal(), sessions=b.day[[k not in (301, 303) for k in range(304)]])
    assert trades[0]["legs"] == [[DAY + 302, "close", 9.7, 1.0, "end"]]


def test_one_open_trade_a_share(run):
    """Sold on day 302. The signals of days 300 and 301 come while it is open; the one
    of day 302 may be bought on day 303."""
    b = _share(QUIET, QUIET, (10.0, 10.0, 8.9, 9.5), QUIET, QUIET)
    trades, counts = run(b, _signal(), _signal(i=300), _signal(i=301), _signal(i=302))
    assert [(t["sig"] - DAY, t["day"] - DAY) for t in trades] == [(299, 300), (302, 303)]
    assert counts == {"signals": 4, "trades": 2, "trade_open": 2}


def test_a_signal_that_made_no_trade_blocks_nothing(run):
    b = _share((8.9, 9.2, 8.8, 9.1), (9.5, 9.6, 9.4, 9.5))
    trades, counts = run(b, _signal(), _signal(i=300, stop=8.0))
    assert [t["day"] - DAY for t in trades] == [301] and counts["gap_below_stop"] == 1


@pytest.mark.parametrize("shut, bought", [(True, 1), (False, 0)])
def test_the_first_day_a_buy_counts(run, shut, bought):
    """31 December 2018 is the first signal that counts, because it is bought on 2
    January 2019 (or on the 1st, were that a session). The signal of the 30th is
    bought in December and not even counted."""
    new_year = int(np.datetime64("2019-01-01").astype(int))
    b = _share(QUIET, QUIET, QUIET, first=new_year - 301)
    assert str(b.day[300].astype("datetime64[D]")) == "2018-12-31"
    trades, counts = run(b, _signal(), _signal(i=300), sessions=b.day[b.day != new_year] if shut else b.day)
    assert [(t["sig"] - new_year, t["day"] - new_year) for t in trades] == [(-1, bought)]
    assert counts == {"signals": 1, "trades": 1}


# ── who may be bought ────────────────────────────────────────────────────────

@pytest.mark.parametrize("mk, kw, ok", [
    ("asx", {"before": 249}, False), ("asx", {"before": 250}, True),                    # lists late
    ("asx", {"price": 0.0499}, False), ("asx", {"price": 0.05}, True),
    ("nasdaq", {"price": 0.99}, False), ("nasdaq", {"price": 1.0}, True),
    ("asx", {"volume": 24_999}, False), ("asx", {"volume": 25_000}, True),              # A$250,000 a day
    ("nasdaq", {"volume": 199_999}, False), ("nasdaq", {"volume": 200_000}, True),      # US$2m a day
])
def test_the_bots_floors(run, mk, kw, ok):
    kw = {"before": 300, "volume": 1e9 if "price" in kw else 1e6, **kw}
    p = kw.get("price", 10.0)
    b = _share((p, p, p * 0.95, p), mk=mk, **kw)
    assert R.buyable(b)[kw["before"] - 1] == ok
    trades, counts = run(b, _signal(i=kw["before"] - 1, stop=p * 0.9))
    assert (len(trades), counts.get("not_buyable", 0)) == ((1, 0) if ok else (0, 1))


def test_the_average_the_floor_reads_ends_on_the_signal_bar():
    """20 bars, that day included and the next one not."""
    b = _share(*[(10.0,) * 4 + (2e6,)] * 3, volume=0.0, before=300)
    b.v[:300] = 1.0
    dollars = pd.Series(b.c * b.v).rolling(20).mean()
    assert dollars[300] == pytest.approx(1e6, rel=1e-3)
    config_floor = config.VIVEK_BOT_MIN_ADV["asx"]
    assert dollars[299] < config_floor < dollars[300]
    assert R.buyable(b).tolist() == [False] * 300 + [True] * 3


def test_a_share_that_did_not_trade_that_day_or_has_no_average_yet(monkeypatch):
    b = _share((10.0,) * 4 + (0,), QUIET)
    assert R.buyable(b)[299:].tolist() == [True, False, True]
    monkeypatch.setattr(config, "LENS_TRIAL_MIN_SESSIONS", 1)
    assert R.buyable(b)[:21].tolist() == [False] * 19 + [True] * 2


def test_a_position_is_at_most_2_percent_of_a_days_turnover(monkeypatch):
    """The bot's third floor. The turnover floor covers it today; it must still hold
    if that one is ever lowered. Another screen's own floors replace all of them."""
    monkeypatch.setitem(config.VIVEK_BOT_MIN_ADV, "asx", 0.0)
    assert not R.buyable(_share(volume=12_499))[-1] and R.buyable(_share(volume=12_500))[-1]    # 125,000
    thin = _share(volume=500, price=0.01)
    assert not R.buyable(thin)[-1] and R.buyable(thin, (0.0, 5.0))[-1] and not R.buyable(thin, (0.0, 5.01))[-1]
    assert not R.buyable(thin, (0.02, 5.0))[-1]


@pytest.mark.parametrize("mk", config.LENS_TRIAL_MARKETS)
def test_the_printed_ignition_row_stands_on_ignitions_own_average(monkeypatch, mk):
    """The marking compares that row with shares on this very floor, so it must hold here
    too, though a real trigger all but always clears it."""
    signal = R.Signal("own_floors", 299, 9.0)
    monkeypatch.setattr(R, "SCREENS", {"ignition": (lambda b, frame: [signal], ("own_floors",))})
    enough = config.IGNITION_MIN_BASE_TURNOVER[mk] / 10.0               # shares a day at a price of 10
    for volume, bought in ((enough, 1), (0.999 * enough, 0)):
        b = _share(QUIET, mk=mk, volume=volume)
        assert len(R.trades_of(b, b.day)[0]) == bought


# ── the same cases through the screens themselves ────────────────────────────

def _phasemap_case(*after):
    """PhaseMap's own typed setup: a sweep, a displacement bar that closes at 1.032, a
    first target whose far edge is 1.071, a hard floor at 0.930."""
    df = synth.bars_df(synth.base_to_box() + [synth.SWEEP_BAR, synth.DISPLACEMENT_BAR,
                                              *((*bar, synth.VOL) for bar in after)])
    b = R.bars_of("TST.AX", "asx", df.set_index(pd.to_datetime(df["Date"])), "Test Ltd", "Materials")
    trades, counts = R.trades_of(b, b.day)
    return b, trades, counts["phasemap"]["judged"]


def test_phasemaps_first_target_done_on_the_buy_day():
    b, trades, _ = _phasemap_case((1.033, 1.090, 1.030, 1.085), (1.081, 1.090, 1.060, 1.070))
    assert [(t["who"], t["row"], t["px"]) for t in trades] == [("phasemap", "judged", 1.033)]
    # the close past the far edge decides, so the order goes in for the next open
    assert trades[0]["legs"] == [[int(b.day[-1]), "open", 1.081, 1.0, "rule"]]


def test_phasemaps_first_target_is_no_resting_order():
    """The price trades far past it and closes back under: PhaseMap calls that a touch."""
    b, trades, _ = _phasemap_case((1.033, 1.200, 1.030, 1.040), (1.041, 1.045, 1.035, 1.040))
    assert trades[0]["legs"] == [[int(b.day[-1]), "close", 1.040, 1.0, "end"]]


def test_phasemaps_first_target_already_passed_at_the_open():
    _, trades, counts = _phasemap_case((1.090, 1.095, 1.085, 1.090))
    assert trades == [] and counts["past_target"] == 1
    # inside the target's band is not past it: only its far edge says done
    assert len(_phasemap_case((1.060, 1.065, 1.055, 1.060))[1]) == 1


def test_phasemaps_floor_is_a_resting_stop():
    """A wick through the floor that closes back over it is only a test to the engine.
    To the pass mark it is a stop."""
    b, trades, _ = _phasemap_case((0.980, 0.985, 0.920, 0.975), (0.970, 0.980, 0.965, 0.975))
    assert trades[0]["stop"] == pytest.approx(0.929875)
    assert trades[0]["legs"] == [[int(b.day[-2]), "in", trades[0]["stop"], 1.0, "stop"]]
    assert trades[0]["worst"] == [0.920]
    assert next(R.phasemap_signals(b, R._frame(b))).over is None    # the engine itself has not let go


def _coil_case(trigger_day: str, ticker: str = "TST.AX", **kw):
    """Ignition's own made-up coil (tests/test_ignition.py) through its real thresholds,
    dated so that it triggers on ``trigger_day``."""
    f = coil(**kw)
    at = int(np.flatnonzero(ignition.compute(f, "asx")["trigger"])[0])
    f.index = pd.date_range(end=pd.Timestamp(trigger_day), periods=at + 1).union(
        pd.date_range(pd.Timestamp(trigger_day), periods=len(f) - at))
    b = R.bars_of(ticker, "asx", f, "Test Ltd", "Materials")
    trades, counts = R.trades_of(b, b.day)
    return [t for t in trades if t["who"] == "ignition"], counts["ignition"]


def test_ignition_through_its_real_thresholds():
    trades, counts = _coil_case("2024-03-05")
    assert [t["row"] for t in trades] == ["judged", "own_floors"]
    assert {str(np.datetime64(t["sig"], "D")) for t in trades} == {"2024-03-05"}
    assert [t["legs"][0][4] for t in trades] == ["rule"] * 2        # out on the close under its trail


def test_a_close_exactly_on_ignitions_average_is_not_under_it():
    """Real prices move in cents, so a close can be the average itself, and the computer's average of nine cents
    can end in ...003. By hand: the last nine closes add up to 34.92, and 34.92 / 9 is 3.88, the last close."""
    closes = [3.10] * 280 + [3.85, 3.83, 3.84, 3.85, 3.86, 3.92, 3.94, 3.95, 3.88, 3.87]
    assert round(sum(closes[280:289]), 10) == 34.92 and round(sum(closes[281:290]), 10) == 34.94
    f = pd.DataFrame({k: closes for k in ("Open", "High", "Low", "Close")} | {"Volume": 1e6},
                     index=pd.bdate_range("2024-01-01", periods=290))
    b = R.bars_of("TST.AX", "asx", f, "Test Ltd", "Materials")
    trail = ignition.base_features(R._frame(b), "asx")["trail"].to_numpy()
    assert trail[288] > b.c[288], "the page's own average ends a hair above"
    assert R._under(b.c, trail)[287:].tolist() == [False, False, True]


def test_dtr_stays_out_from_the_day_its_chart_drew_the_rule():
    out = {"signals": 1, "trades": 0, "design_case": 1}
    assert _coil_case("2026-09-01", "DTR.AX") == ([], {"judged": out, "own_floors": out})
    assert len(_coil_case("2026-08-31", "DTR.AX")[0]) == 2          # its older triggers count
    assert len(_coil_case("2026-09-01", "DTX.AX")[0]) == 2          # and so does everybody else's


def test_ignition_on_its_own_floors():
    """A share trading enough for Ignition and too little for the bot is printed, not judged."""
    f = coil()
    turnover = (f["Close"] * f["Volume"]).rolling(20).mean()[ignition.compute(f, "asx")["trigger"]].iloc[0]
    scale = 0.9 * config.VIVEK_BOT_MIN_ADV["asx"] / turnover
    trades, counts = _coil_case("2024-03-05", vol_scale=scale)
    assert [t["row"] for t in trades] == ["own_floors"]
    assert counts["judged"] == {"signals": 1, "trades": 0, "not_buyable": 1}


# ── bars and sessions ────────────────────────────────────────────────────────

def test_clean():
    nan, inf = np.nan, np.inf
    when = pd.to_datetime(["2024-01-04 10:00", "2024-01-02 10:00", "2024-01-03 10:00", "2024-01-03 16:00",
                           "2024-01-05 10:00", "2024-01-08 10:00", "2024-01-09 10:00", "2024-01-10 10:00"])
    frame = pd.DataFrame({"Open": [nan, 1.0, 9.0, 2.0, 5.0, 6.0, 7.0, 0.0],
                          "High": [4.0, 1.2, 9.0, 2.2, 5.0, 6.0, 7.0, 8.5],
                          "Low": [0.0, 0.9, 9.0, 1.9, 5.0, 6.0, 7.0, inf],
                          "Close": [3.0, 1.1, 9.0, 2.1, nan, 0.0, inf, 8.0],
                          "Volume": [nan, 10.0, 9.0, 20.0, 50.0, 60.0, 70.0, -5.0], "Other": 1.0},
                         index=when.tz_localize("Australia/Sydney"))
    before = frame.copy()
    out = R.clean(frame)
    pd.testing.assert_frame_equal(frame, before)
    assert [str(d)[:10] for d in out.index] == ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-10"]
    assert out.to_numpy().tolist() == [[1.0, 1.2, 0.9, 1.1, 10.0], [2.0, 2.2, 1.9, 2.1, 20.0],
                                       [3.0, 4.0, 3.0, 3.0, 0.0], [8.0, 8.5, 8.0, 8.0, 0.0]]
    pd.testing.assert_frame_equal(R.clean(out), out)
    b = R.bars_of("X.AX", "asx", frame, "X", "Y")
    assert b.day.tolist() == [19724, 19725, 19726, 19732] and b.day.dtype == np.int64
    assert (b.ticker, b.market, b.name, b.sector) == ("X.AX", "asx", "X", "Y")
    assert b.l.tolist() == [0.9, 1.9, 3.0, 8.0] and b.v.dtype == np.float64
    assert R.bars_of("X.AX", "asx", None, "", "") is R.bars_of("X.AX", "asx", frame.iloc[4:7], "", "") is None


def test_sessions_need_a_quarter_of_the_shares_listed_that_day():
    def share(days, volumes):
        ones = np.ones(len(days))
        return R.Bars("X", "asx", "", "", np.array(days), ones, ones, ones, ones, np.array(volumes, dtype=float))
    old = [share([1, 2, 3, 4, 5], [9, 0, 0, 9, 9]) for _ in range(3)]
    one = share([1, 2, 3, 5], [9, 9, 0, 9])
    # day 2: one of four traded. Day 3: a flat holiday bar for all. Day 4: ``one`` has no bar
    assert R.sessions_of([*old, one]).tolist() == [1, 2, 4, 5]
    # with a fifth share listed, one of five is not enough; a share not listed yet does not count
    assert R.sessions_of([*old, one, share([2, 5], [0, 9])]).tolist() == [1, 4, 5]
    assert R.sessions_of([*old, one, share([3, 5], [0, 9])]).tolist() == [1, 2, 4, 5]
    assert R.sessions_of([*old, one, share([0, 1], [0, 9])]).tolist() == [1, 2, 4, 5]
    assert R.sessions_of([]).tolist() == []


def test_a_share_nobody_could_have_bought_costs_nothing_and_breaks_nothing():
    b = _share(QUIET, before=30)
    nothing = {"signals": 0, "trades": 0}
    empty = {who: dict.fromkeys(rows, nothing) for who, (_, rows) in R.SCREENS.items()}
    assert R.trades_of(b, b.day) == ([], empty)
    assert R.trades_of(_share(QUIET), np.empty(0, dtype=np.int64)) == ([], empty)


# ── the fence ────────────────────────────────────────────────────────────────

SCANNER = ROOT / "scanner"
FENCED = [SCANNER / "run.py", SCANNER / "scan.py", SCANNER / "vivek.py", SCANNER / "conviction.py",
          SCANNER / "confluence_alert.py", ROOT / "scripts" / "morning_plays.py",
          *(p for folder in (SCANNER / "broker", SCANNER / "momentum", SCANNER / "ignition", ROOT / "phasemap")
            for p in sorted(folder.rglob("*.py")))]


def _ours(modules) -> list[str]:
    return sorted(m for m in modules if m.split(".")[:1] == ["scanner"]
                  and m.split(".")[1:] and m.split(".")[1].startswith("lens_trial"))


def test_nothing_that_trades_or_publishes_can_reach_the_test():
    """Not the bot, not the scan and its publishers, not the plays digest, not the
    three screens: by its own imports or through anything it imports."""
    assert len(FENCED) > 40 and all(p.is_file() for p in FENCED)
    assert {str(p.relative_to(ROOT)): _ours(_imports(p)) for p in FENCED if _ours(_imports(p))} == {}
    assert _ours(_closure(FENCED)) == []


def test_no_other_file_of_the_repo_starts_or_imports_it():
    """The list above names what trades. This is everybody else: the other publishers, every script, every workflow. The
    insider rule's exam borrows this one's code and has the same fence (tests/test_insider_trial.py)."""
    ours = [p for folder in ("scanner", "phasemap", "scripts") for p in sorted((ROOT / folder).rglob("*.py"))
            if not (p.parent == SCANNER and p.name.startswith(("lens_trial", "insider_")))]
    assert len(ours) > 100 and set(FENCED) <= set(ours)
    assert [p.name for p in ours if _ours(_imports(p))] == []
    said = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / ".github" / "workflows").glob("*.yml"))}
    assert [name for name, text in said.items() if "scanner.lens_trial" in text or "scanner/lens_trial" in text] == [
        "lens_trial.yml"], "one workflow starts it"
    # The second copy of the small-shares exam (28 Dec 2026) is laid beside a finished run: its workflow names
    # that run and the files it left behind, and starts nothing of the exam itself.
    assert {name for name, text in said.items() if "lens_trial" in text} - {"small_trial_copy2.yml"} == {"lens_trial.yml"}


@pytest.mark.parametrize("line", [
    "from scanner import lens_trial_rules", "import scanner.lens_trial", "from .. import lens_trial_score as s",
    "from ..lens_trial_rules import Bars", "def later():\n    from scanner.lens_trial import main"])
def test_the_fence_can_see_a_way_in(tmp_path, line):
    p = tmp_path / "planted.py"
    p.write_text(line, encoding="utf-8")
    assert _ours(_imports(p, pkg="scanner.broker"))


def test_the_rules_need_no_network_no_clock_no_file_and_no_bot():
    """What a trade is may hang on nothing but the bars handed in."""
    path = SCANNER / "lens_trial_rules.py"
    assert {m.split(".")[0] for m in _imports(path)} == {
        "__future__", "collections", "dataclasses", "numpy", "pandas", "phasemap", "scanner"}
    fetch_write_or_trade = {"broker", "data", "exchange_data", "universe", "output", "run", "scan", "vivek",
                            "vivek_journal", "vivek_backtest", "vivek_parity"}
    assert [m for m in _closure([path]) if m.startswith("scanner.")
            and m.split(".")[1] in fetch_write_or_trade] == []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert _clock_reads(tree) == []
    assert not {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                } & {"open", "print"}
