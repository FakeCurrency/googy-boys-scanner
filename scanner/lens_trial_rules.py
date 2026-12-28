"""The four-way test, the rules: one share's bars in, the trades PhaseMap, Momentum
and Ignition would have made in it out. SIMULATION ONLY: nothing that trades or
publishes may import it, and it needs no network, no clock and no file.

The law is the pass mark in docs/DECISIONS_2026-10-14.md, "the other three
screens take the same exam". The SIGNALS are the screens' own: this file calls
their code and never writes a rule of theirs out again. What is here is only
what the pass mark puts around them, the same for all three:

* WHICH shares may be bought: the bot's own price and turnover floors, a year of
  bars, one open trade a share, and a stop 1% to 25% under the price paid.
* THE BUY: decided at one close, done at the open of the market's next session.
* THE SALE: a stop is an order resting in the market, filled at its level, or at
  the open when the price jumped past it, and inside one bar it comes before a
  target. What a rule decides at a close is done at the next open the share
  trades. A bar with no volume fills nothing, and neither does a day that opens at
  a wrong price.

The plain rule that sits the test beside them needs every share at once, so it
lives with the marking (lens_trial_score.py).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from phasemap.backtest.harness import SignalRecorder
from phasemap.config import CONFIG as PHASEMAP
from phasemap.engine.indicators import compute_indicators
from phasemap.engine.scanner import clean_bars
from phasemap.engine.setup_engine import SetupEngine

from . import config, spec
from .ignition import backtest as ignition_replay
from .ignition import engine as ignition
from .momentum import backtest as momentum
from .momentum import config as momentum_config
from .momentum import gates as momentum_gates
from .momentum import screen as momentum_screen

COLUMNS = ("Open", "High", "Low", "Close", "Volume")


@dataclass
class Bars:
    """One share's daily bars, oldest first. The run saves these and marks every
    trade with them, so a price in a trade is always a price in here, or a stop
    or a target inside one of these bars."""
    ticker: str
    market: str
    name: str
    sector: str
    day: np.ndarray     # int64, whole days since 1 January 1970
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray


@dataclass
class Signal:
    """What a screen says at the close of bar ``i``, and how it wants out."""
    row: str
    i: int
    stop: float | None                  # None = no stop at all (the plain rule, back from the halt)
    targets: tuple[float, ...] = ()     # orders resting in the market ...
    scale: tuple[float, ...] = ()       # ... and the share of the trade sold at each
    done: float = np.inf                # an open at or past this has nothing left to buy
    over: np.ndarray | None = None      # per bar: the screen is out at that close
    hold: int = 0                       # out at the close of this many bars held; 0 = no limit
    left_out: str = ""                  # why the pass mark does not count it


# ── bars ─────────────────────────────────────────────────────────────────────

def clean(frame: pd.DataFrame) -> pd.DataFrame:
    """One row a day, oldest first, each with a usable close. An open, high or low
    the vendor left out reads as the close, a volume as 0. A price of zero is left
    out too: kept, a zero low would fill every stop."""
    out = frame[list(COLUMNS)].astype(float).sort_index(kind="stable")
    when = pd.DatetimeIndex(out.index)
    out.index = (when if when.tz is None else when.tz_localize(None)).normalize()
    out = out.where(np.isfinite(out) & (out > 0))
    out = out[out["Close"].notna()]
    out = out[~out.index.duplicated(keep="last")]
    for k in ("Open", "High", "Low"):
        out[k] = out[k].fillna(out["Close"])
    return out.fillna({"Volume": 0.0})


def bars_of(ticker: str, market: str, frame: pd.DataFrame | None, name: str = "",
            sector: str = "") -> Bars | None:
    """A share's Bars, or None when the vendor sent nothing that can be used."""
    if frame is None or not len(frame):
        return None
    f = clean(frame)
    if not len(f):
        return None
    day = f.index.to_numpy().astype("datetime64[D]").astype(np.int64)
    return Bars(ticker, market, name, sector, day, *(np.array(f[k], dtype=float) for k in COLUMNS))


def _frame(b: Bars) -> pd.DataFrame:
    """The bars the way the screens' own code takes them."""
    return pd.DataFrame(dict(zip(COLUMNS, (b.o, b.h, b.l, b.c, b.v))),
                        index=pd.DatetimeIndex(b.day.astype("datetime64[D]")))


def sessions_of(shares: list[Bars]) -> np.ndarray:
    """The days the market traded: at least LENS_TRIAL_SESSION_SHARE of the shares
    listed that day (from a share's first bar to its last) had volume. Vendors
    send flat bars for holidays and a stray bar for a weekend."""
    if not shares:
        return np.empty(0, dtype=np.int64)
    days = np.unique(np.concatenate([b.day for b in shares]))
    change = np.zeros(len(days) + 1, dtype=np.int64)
    traded = np.zeros(len(days), dtype=np.int64)
    for b in shares:
        change[np.searchsorted(days, b.day[0])] += 1
        change[np.searchsorted(days, b.day[-1]) + 1] -= 1
        traded[np.searchsorted(days, b.day[b.v > 0])] += 1
    listed = np.cumsum(change)[:-1]
    return days[traded >= config.LENS_TRIAL_SESSION_SHARE * listed]


def wrong_prices(b: Bars) -> tuple[np.ndarray, Bars]:
    """(per bar: is its open a wrong price, the bars an order in the market sees). A
    price more than LENS_TRIAL_DAY_LIMIT times away from the close before it is taken
    as wrong. A wrong high or low gives way to the higher or the lower of that day's
    open and close. The screens' own code keeps seeing the bars as they are."""
    limit = float(config.LENS_TRIAL_DAY_LIMIT)
    before = np.r_[np.nan, b.c[:-1]]                        # the first bar has none: nothing in it is wrong
    wrong = lambda x: (x / before > limit) | (x / before < 1 / limit)
    seen = replace(b, h=np.where(wrong(b.h), np.maximum(b.o, b.c), b.h),
                   l=np.where(wrong(b.l), np.minimum(b.o, b.c), b.l))
    return wrong(b.o), seen


def buyable(b: Bars, floors: tuple[float, float] | None = None, under: float | None = None) -> np.ndarray:
    """Per bar: could the bot have bought this share on what was known at that
    close? Its price floor on the close; its turnover floor, and its ceiling on a
    position's part of a day's turnover, on the average of the last 20 bars; a year
    of bars; and a share that traded that day. ``floors`` = (lowest price, lowest
    dollars a day) puts another screen's own two numbers in place of the bot's."""
    if floors is None:
        most = config.VIVEK_BOT_MAX_NOTIONAL_PCT_ADV / 100.0
        floors = (config.VIVEK_BOT_MIN_PRICE[b.market],
                  max(config.VIVEK_BOT_MIN_ADV[b.market], config.VIVEK_BOT_POSITION_NOTIONAL / most))
    dollars = pd.Series(b.c * b.v).rolling(config.LENS_TRIAL_DOLLAR_SESSIONS).mean().to_numpy()
    seasoned = np.arange(1, len(b.day) + 1) >= config.LENS_TRIAL_MIN_SESSIONS
    # an average nobody can work out yet is NaN, and NaN >= x is False: not buyable
    ok = (b.c >= floors[0]) & (dollars >= floors[1]) & seasoned & (b.v > 0)
    # ``under`` = a ceiling on the same average: only shares that trade LESS than this
    return ok if under is None else ok & (dollars < under)


def kind_of(exam: str) -> str:
    """Who sits an exam: "four" (23 December), or for a word of the small-shares family
    (config.LENS_TRIAL_SMALL_EXAMS) "small", "bands" or "halt". Any other word is no
    exam at all."""
    if exam == "four":
        return "four"
    if exam not in config.LENS_TRIAL_SMALL_EXAMS:
        raise ValueError(f"there is no exam called {exam!r}")
    return config.LENS_TRIAL_SMALL_EXAMS[exam][0]


def window_of(exam: str) -> dict | None:
    """The years a small-shares exam reads (config.LENS_TRIAL_SMALL_WINDOWS); None for
    the exam of 23 December, which has only config's own two dates."""
    return None if kind_of(exam) == "four" else config.LENS_TRIAL_SMALL_WINDOWS[config.LENS_TRIAL_SMALL_EXAMS[exam][1]]


def in_force(exam: str) -> bool:
    """Do the two dates every part of the test reads (config.LENS_TRIAL_FROM and
    LENS_TRIAL_LATE_FROM) stand where this exam's years put them? They are put there
    once a process (lens_trial.put_in_force); a part that ran without it would mark
    the years before 2019 by the dates of the years after."""
    window = window_of(exam)
    return window is None or (config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM) == (window["from"], window["late_from"])


def can_buy_of(market: str, exam: str = "four") -> dict:
    """{row: the rule that says at each bar whether a share could be bought}. The exam
    of 23 December goes by the bot's floors (Ignition's printed row by its own); the
    small-shares exams of 28 December by a band of turnover, with no price floor.

    "bands" cuts the band in two: "low" and "high" are its halves (a share is in one
    of them exactly when it is in the band), and "judged" stays the whole band, which
    is what decides whether a trade is made at all. "halt" is one rule in the band,
    with its printed rows beside it."""
    kind = kind_of(exam)
    if kind == "four":
        own = (0.0, float(config.IGNITION_MIN_BASE_TURNOVER[market]))
        return {"judged": buyable, "own_floors": lambda b: buyable(b, own)}
    least, most = (float(x) for x in config.LENS_TRIAL_SMALL_DOLLARS)
    band = lambda b: buyable(b, (0.0, least), under=most)
    if kind == "small":
        return {"judged": band, "grade_b": band, "any_turnover": lambda b: buyable(b, (0.0, least))}
    if kind == "bands":
        split = float(config.LENS_TRIAL_SMALL_SPLIT)
        return {"judged": band, "low": lambda b: buyable(b, (0.0, least), under=split),
                "high": lambda b: buyable(b, (0.0, split), under=most), "over_split": lambda b: buyable(b, (0.0, split))}
    return {"judged": band, "down": band, "one_session": band, "no_specs": band,
            "any_turnover": lambda b: buyable(b, (0.0, least))}


# ── the three screens' own signals ───────────────────────────────────────────

class _Recorder(SignalRecorder):
    """PhaseMap's own recorder, and the one level it does not write down: the far
    edge of the first target as it stood on the day of the signal."""

    def _capture(self, i, eng):
        sig = super()._capture(i, eng)
        sig["t1_far"] = float(eng.targets[0].high) if eng.targets else np.inf
        return sig


def phasemap_signals(b: Bars, frame: pd.DataFrame) -> Iterator[Signal]:
    """Every bullish card on the day of its displacement bar. The stop rests at the
    hard floor. The first target is no resting order: PhaseMap calls it done on a
    close past its far edge, so the trade goes at the next open, as it does when
    the engine loses the floor or drops the setup."""
    # the bar numbers go through PhaseMap's own cleaning with the prices: if it ever
    # drops a row, every signal still points at the right bar
    df = clean_bars(frame.assign(Date=frame.index, bar=np.arange(len(frame))))
    if len(df) < PHASEMAP.min_history_bars:
        return
    ind = compute_indicators(df)
    rec = _Recorder(b.ticker, ind, b.market)
    SetupEngine(ind=ind, bull=True, market=b.market, recorder=rec).process()
    bar = df["bar"].to_numpy()
    for sig in rec.signals:
        # Each is known at its own bar's close, so the first of them decides. (The
        # engine clears a dead or finished setup a bar later and writes THAT bar in
        # end_index; by then one of the other two has spoken.)
        ends = [sig[k] for k in ("t1_consumed_bar", "dead_bar", "end_index") if sig[k] is not None]
        yield Signal(row={"A+": "judged", "A": "judged", "Watch": "watch"}[sig["card_tier"]],
                     i=int(bar[sig["signal_index"]]), stop=sig["inv_low"], done=sig["t1_far"],
                     over=np.arange(len(b.day)) >= bar[min(ends)] if ends else None)


def momentum_signals(b: Bars, frame: pd.DataFrame) -> Iterator[Signal]:
    """Every long the page would have listed, rule A and rule B, with the page's own
    box. Stop and targets hang on the signal's close, as the page draws them."""
    cfg = momentum_config.DEFAULTS
    ev = momentum_screen.evaluate(frame, cfg)
    masks = momentum.signal_masks(ev, cfg)
    seen = ev[["open", "high", "low", "close", "volume"]]
    for rule, row in (("A", "judged"), ("B", "rule_b")):
        for i in np.flatnonzero(masks[rule, "long"]):
            i = int(i)
            if momentum_gates.gate_frame(seen.iloc[:i + 1], b.market, cfg=cfg, name=b.name,
                                         sector=b.sector) is not None:
                continue
            box = momentum.box(ev, i, "long")
            if box is not None:
                yield Signal(row=row, i=i, stop=box["stop"], targets=tuple(box["targets"]),
                             scale=tuple(momentum_config.BT_SCALE["long"]), done=box["targets"][0])


def _under(close: np.ndarray, average: np.ndarray) -> np.ndarray:
    """Per bar: did it close under the average? Prices move in cents, so a close can
    sit exactly on it, and 3.88 is not under 3.8800000000000003."""
    return (close < average) & ~np.isclose(close, average, rtol=1e-9, atol=0)


def ignition_signals(b: Bars, frame: pd.DataFrame) -> Iterator[Signal]:
    """Every trigger the page could have shown. Out on a close under its trail, or
    after the longest hold its own replay allows. Each comes twice: judged under
    the bot's floors, printed under the screen's own."""
    feats = ignition.base_features(ignition.clean(frame), b.market)
    rules = ignition.apply_rules(feats, ignition.Params.from_config(b.market))
    shown_from = ignition.bars(b.market, "IGNITION_MIN_BARS") - 1
    over = _under(feats["close"].to_numpy(), feats["trail"].to_numpy())
    symbol = b.ticker.removesuffix(config.MARKETS[b.market].suffix)
    for i in np.flatnonzero(rules["trigger"]):
        if i < shown_from:
            continue
        drawn_from = ignition_replay.is_design_case(
            {"symbol": symbol, "_mkt": b.market, "trigger_date": str(b.day[i].astype("datetime64[D]"))})
        for row in ("judged", "own_floors"):
            yield Signal(row=row, i=int(i), stop=float(rules["stop"].iat[i]), over=over,
                         hold=ignition.bars(b.market, "IGNITION_BT_MAX_HOLD"),
                         left_out="design_case" if drawn_from else "")


def ignition_small_signals(b: Bars, frame: pd.DataFrame) -> Iterator[Signal]:
    """Ignition's triggers once each: the small-shares exam has one row for it."""
    return (s for s in ignition_signals(b, frame) if s.row == "judged")


def _specs_cards(b: Bars, frame: pd.DataFrame, every_day: bool = False) -> Iterator[tuple[int, str, dict]]:
    """(bar, the grade the page shows, the card's levels) for every card the Specs page
    could have listed: on the first day of a run of days it fires on, or, with
    ``every_day``, on each day of the run (a later day of a run is graded for itself,
    as the page grades it that night)."""
    df = frame.rename_axis("Date").reset_index()
    volume = pd.Series(b.v)
    usual = volume.rolling(config.SPEC_VOL_LOOKBACK).mean().shift(1).to_numpy()
    lately = volume.rolling(config.SPEC_VOL_RECENT).max().to_numpy()
    last = -(10 ** 9)
    for i in range(config.SPEC_MIN_HISTORY, len(b.day)):
        # the replay's own two cheap gates, so the screen itself only runs where it could fire
        if not 0 < b.c[i] <= config.SPEC_MAX_PRICE or not (usual[i] > 0 and lately[i] / usual[i] >= config.SPEC_VOL_SPIKE):
            continue
        seen = df.iloc[:i + 1]
        sig = spec.evaluate(seen, max_price=config.SPEC_MAX_PRICE)
        if not sig:
            continue
        fresh, last = i - last > config.LENS_TRIAL_SMALL_SPECS_STREAK, i
        if not fresh and not every_day:
            continue
        grade = spec.score_and_grade(sig)[1]
        levels = spec.compute_levels(seen, sig) if grade else None
        if not levels or levels.get("rr", 0) <= 0:
            continue
        yield i, spec.published_grade(grade, levels["rr"]), levels


def specs_signals(b: Bars, frame: pd.DataFrame) -> Iterator[Signal]:
    """Every card the Specs page could have listed: the screen's own gates, its grade as
    the page shows it, its stop and its one target (scanner/spec.py), on the first day
    of a run of days it fires on, counted as its own replay counts them
    (scanner/spec_backtest.py, whose loop this follows). All of it is sold at the
    target; with none hit it is out after LENS_TRIAL_SMALL_SPECS_HOLD daily prices. An
    A+ or A comes twice: judged among the small shares, printed among every share over
    the lower turnover floor. A B is printed only."""
    for i, shown, levels in _specs_cards(b, frame):
        for row in ("judged", "any_turnover") if shown in ("A+", "A") else ("grade_b",) if shown == "B" else ():
            yield Signal(row=row, i=i, stop=float(levels["stop"]), targets=(float(levels["target"]),),
                         scale=(1.0,), done=float(levels["target"]), hold=int(config.LENS_TRIAL_SMALL_SPECS_HOLD))


def specs_bands_signals(b: Bars, frame: pd.DataFrame) -> Iterator[Signal]:
    """Specs for the lower bar (28 Dec 2026): its A+ and A cards twice, judged in the
    band exactly as the small-shares exam judges them (``trades_of`` then says which
    half of the band each one fell in), and printed among every share that trades
    LENS_TRIAL_SMALL_SPLIT a day or more. No B cards."""
    for s in specs_signals(b, frame):
        if s.row == "judged":
            yield s
            yield replace(s, row="over_split")


def specs_days(b: Bars, frame: pd.DataFrame) -> set[int]:
    """The bars on which the Specs page would have shown this share as an A+ or an A:
    every day of a run, not only its first."""
    return {i for i, shown, _levels in _specs_cards(b, frame, every_day=True) if shown in ("A+", "A")}


def halt_signals(b: Bars, frame: pd.DataFrame, sessions: np.ndarray) -> Iterator[Signal]:
    """Back from the halt (28 Dec 2026; the nine lines of the decision doc, "The
    left-field rule: back from the halt"). ``sessions`` = the market's own.

    A day without a trade is a market session between the share's first and its last
    bar on which it has no bar, or a bar with no volume. A halt is
    LENS_TRIAL_SMALL_HALT_MIN to _MAX such sessions in a row, in a share that traded on
    each of the LENS_TRIAL_SMALL_HALT_CLEAN sessions ending with its last trade before
    them, and with every bar inside flat (high = low: a bar with no volume and a range
    is a missing volume, not a halt). The signal is the first session it trades again.

    Judged: it closed above its last close before the halt, by no more than
    LENS_TRIAL_DAY_LIMIT times (more is a wrong price). That signal comes twice: in the
    band, and printed among every share over the lower turnover floor. Printed only:
    the ones that closed down or flat (the control), and gaps of one session that
    closed up. No stop and no target: out after INSIDER_TRIAL_HOLD daily prices held.

    Nothing after the signal's own bar is read: not a price, not a session."""
    least, most = int(config.LENS_TRIAL_SMALL_HALT_MIN), int(config.LENS_TRIAL_SMALL_HALT_MAX)
    clean, limit = int(config.LENS_TRIAL_SMALL_HALT_CLEAN), float(config.LENS_TRIAL_DAY_LIMIT)
    span = sessions[(sessions >= b.day[0]) & (sessions <= b.day[-1])] if len(b.day) else sessions[:0]
    if len(span) < 2:
        return
    bar = np.searchsorted(b.day, span)                      # every session in the span has a bar at or after it
    traded = (b.day[bar] == span) & (b.v[bar] > 0)
    on = np.flatnonzero(traded)                             # the sessions it traded on, by their place in the span
    for k in np.flatnonzero(np.diff(on) > 1):
        before, back = int(on[k]), int(on[k + 1])
        length = back - before - 1                          # sessions in a row without a trade
        if not (length == 1 or least <= length <= most):
            continue
        if before + 1 < clean or not traded[before + 1 - clean: before + 1].all():
            continue                                        # not unusual for this share
        i0, i = int(bar[before]), int(bar[back])
        if not (b.h[i0 + 1: i] == b.l[i0 + 1: i]).all():
            continue                                        # a hole in the data, not a halt
        up, move = b.c[i] > b.c[i0], b.c[i] / b.c[i0]
        if not 1 / limit <= move <= limit:
            continue                                        # a wrong price
        rows = ("one_session",) * bool(up) if length == 1 else ("judged", "any_turnover") if up else ("down",)
        for row in rows:
            yield Signal(row=row, i=i, stop=None, hold=int(config.INSIDER_TRIAL_HOLD))


# who -> (its signals, its rows). Only "judged" is marked; the others are printed.
SCREENS = {
    "phasemap": (phasemap_signals, ("judged", "watch")),
    "momentum": (momentum_signals, ("judged", "rule_b")),
    "ignition": (ignition_signals, ("judged", "own_floors")),
}


SMALL_SCREENS = {
    "specs": (specs_signals, ("judged", "grade_b", "any_turnover")),
    "ignition": (ignition_small_signals, ("judged",)),
}

# The lower bar: a judged Specs trade is counted in the half of the band its share was
# in at the signal ("low", "high"); "outside" only counts the cards outside the band.
BANDS_SCREENS = {
    "specs": (specs_bands_signals, ("low", "high", "outside", "over_split")),
}

# Back from the halt. "no_specs" is no signal of its own: it is the judged row again
# without the days the Specs page also showed the share as an A+ or an A.
HALT_SCREENS = {
    "halt": (halt_signals, ("judged", "down", "one_session", "any_turnover", "no_specs")),
}

_SCREENS_OF = {"four": "SCREENS", "small": "SMALL_SCREENS", "bands": "BANDS_SCREENS", "halt": "HALT_SCREENS"}
_WITH_SESSIONS = (halt_signals,)        # the signals that read the market's sessions beside the share's bars
BY_YEAR = "_by_year"                    # in the counts: {who: {row: {year: {"signals": n, "trades": n}}}}


# ── a trade ──────────────────────────────────────────────────────────────────

def _refused(px: float, s: Signal) -> str:
    """Why nobody buys at this open, or "" when the trade is on."""
    if px <= s.stop:
        return "gap_below_stop"
    if px >= s.done:
        return "past_target"
    away = (px - s.stop) / px * 100.0
    if away < config.VIVEK_BOT_MIN_STOP_PCT:
        return "stop_too_tight"
    # written so that a stop that is not a number is refused as well
    return "" if away <= config.VIVEK_BOT_MAX_STOP_PCT else "wide_stop"


def _sales(b: Bars, fills: np.ndarray, first: int, last: int, s: Signal) -> tuple[list[list], list[float]]:
    """(the legs, each leg's price with a stop filled at the day's worst) of a trade
    bought at the open of bar ``first``, whose own range counts from there on.
    ``b`` = the bars as an order sees them (``wrong_prices``), ``fills`` = the ones it
    can fill on; what the screen decides at a close is read on every bar. The stop goes
    to the price paid after the first target and to the first target after the second,
    as in scanner/rmodel.py."""
    legs, worst = [], []
    stop, held, hit, due = -np.inf if s.stop is None else s.stop, 1.0, 0, False

    def sell(j: int, kind: str, price: float, share: float, why: str) -> None:
        nonlocal held
        legs.append([int(b.day[j]), kind, float(price), share, why])
        worst.append(float(min(price, b.l[j]) if why == "stop" else price))
        held = round(held - share, 6)       # no dust left over: 1 - 0.1 - 0.3 - 0.6 is not quite 0

    for j in range(first, last + 1):
        if fills[j]:
            if due:
                sell(j, "open", b.o[j], held, "rule")
            elif b.o[j] <= stop:
                sell(j, "open", b.o[j], held, "stop")
            elif b.l[j] <= stop:
                sell(j, "in", stop, held, "stop")
            while held and hit < len(s.targets) and max(b.o[j], b.h[j]) >= s.targets[hit]:
                level = s.targets[hit]
                hit += 1
                sell(j, "open" if b.o[j] > level else "in", max(b.o[j], level), s.scale[hit - 1], f"tp{hit}")
                stop = b.o[first] if hit == 1 else s.targets[0]
            if not held:
                return legs, worst
        due = due or (s.over is not None and bool(s.over[j])) or 0 < s.hold <= j - first + 1
    sell(last, "close", b.c[last], held, "end")
    return legs, worst


def trades_of(b: Bars, sessions: np.ndarray, exam: str = "four") -> tuple[list[dict], dict]:
    """(every trade the three screens made in this share, what became of each row's
    signals: {who: {row: {"signals": n, "trades": n, and n for each reason why not}}}).
    ``sessions`` = ``sessions_of`` the market.

    The exams of the lower bar and of the halt (28 Dec 2026) also count their signals
    and trades by calendar year, under ``BY_YEAR``: the year of the session after the
    signal, which is the day of the buy (the signal's own year when no session follows)."""
    trades: list[dict] = []
    kind = kind_of(exam)
    if not in_force(exam):
        raise RuntimeError(f"the exam {exam!r} is asked for, but its years were not put in force in this process")
    screens = globals()[_SCREENS_OF[kind]]                  # read here: a test may put its own in
    counts = {who: {row: {"signals": 0, "trades": 0} for row in rows} for who, (_, rows) in screens.items()}
    by_year: dict = {}
    if kind in ("bands", "halt"):
        counts[BY_YEAR] = by_year
    on = np.isin(b.day, sessions)
    if not on.any() or len(b.day) < config.LENS_TRIAL_MIN_SESSIONS:
        return trades, counts                               # nothing in it could be bought on any day
    last = int(np.flatnonzero(on)[-1])
    traded = on & (b.v > 0)
    wrong_open, seen = wrong_prices(b)
    after = np.searchsorted(sessions, b.day, side="right")  # the session after each bar: its place ...
    next_day = np.append(sessions, -1)[after]               # ... its day, -1 when there is none yet ...
    buy = np.searchsorted(b.day, next_day).clip(max=last)   # ... and its bar in this share, if the
    trades_then = (b.day[buy] == next_day) & traded[buy]    # share trades that day
    counted = after >= np.searchsorted(sessions, np.datetime64(config.LENS_TRIAL_FROM, "D").astype(np.int64))
    rules = can_buy_of(b.market, exam)
    can_buy = {row: rules.get(row, rules["judged"])(b)
               for row in dict.fromkeys([*rules, *(row for _, rows in screens.values() for row in rows)])}
    frame = _frame(b)
    specs_too: set[int] | None = None                       # the halt: the days Specs showed an A+ or A as well
    for who, (find, rows) in screens.items():
        free: dict = {}                                     # the day each row's last trade was closed
        found = find(b, frame, sessions) if find in _WITH_SESSIONS else find(b, frame)
        for s in sorted(found, key=lambda s: s.i):
            i = s.i
            if not counted[i]:
                continue                                    # bought before the first day a buy counts
            # the row a signal is counted and marked in. The lower bar: the half of the band
            # its share was in at that close; it is still made, or not, by the whole band
            row = s.row if kind != "bands" or s.row != "judged" else (
                "low" if can_buy["low"][i] else "high" if can_buy["high"][i] else "outside")
            also = [row]
            if kind == "halt" and s.row == "judged":
                if specs_too is None:
                    specs_too = specs_days(b, frame)
                if i not in specs_too:
                    also.append("no_specs")
            why = ("not_a_session" if not on[i] else
                   s.left_out if s.left_out else
                   "not_buyable" if not can_buy[s.row][i] else
                   "trade_open" if b.day[i] < free.get(s.row, 0) else
                   "no_next_session" if next_day[i] < 0 else
                   "no_trade_next_session" if not trades_then[i] else
                   "wrong_price" if wrong_open[buy[i]] else
                   "" if s.stop is None else _refused(b.o[buy[i]], s))
            year = str((next_day[i] if next_day[i] >= 0 else b.day[i]).astype("datetime64[D]").astype("datetime64[Y]"))
            for name in also:
                tally = counts[who][name]
                tally["signals"] += 1
                tally[why or "trades"] = tally.get(why or "trades", 0) + 1
                if kind in ("bands", "halt"):
                    there = by_year.setdefault(who, {}).setdefault(name, {}).setdefault(year, {"signals": 0, "trades": 0})
                    there["signals"] += 1
                    there["trades"] += not why
            if why:
                continue
            legs, worst = _sales(seen, traded & ~wrong_open, int(buy[i]), last, s)
            free[s.row] = legs[-1][0]
            for name in also:
                trades.append({"who": who, "row": name, "mk": b.market, "sym": b.ticker,
                               "sig": int(b.day[i]), "day": int(b.day[buy[i]]), "px": float(b.o[buy[i]]),
                               "stop": None if s.stop is None else float(s.stop),
                               "legs": [list(leg) for leg in legs], "worst": list(worst)})
    return trades, counts
