"""M4 backtest & proof harness (spec Section 10).

Replays history bar-by-bar with ZERO lookahead: signals come from the SAME
SetupEngine the nightly scan uses, driven forward one bar at a time via its
recorder hook — nothing here feeds the engine any future data. Forward
returns / MAE / time-to-target are measured after the fact from bars that
were strictly in the signal's future.

A signal = a displacement confirmation (the state machine entering
DISPLACED). Its forward story is read off the engine's own zone objects as
they update, so a signal's OUTCOME is the product's rules.

Its LABEL needs one caveat (REFINE200 #200). `tier` is the tier the card
wears from its first RUNNING session: anchor context (the A+ condition) is
first evaluated on the bar AFTER displacement, so the displacement-day card
itself shows A (or Watch on a SLOW_FLIP) — in 21 live snapshots, 115
DISPLACED records and not one A+. `card_tier` is what that day's card showed,
computed by the scanner's own _tier on the same engine, so the two can be
compared and never silently pooled.
"""

import math
import random
from types import SimpleNamespace

from phasemap.config import CONFIG, RANDOM_DAYS_PER_SIGNAL, RANDOM_DAYS_WITHIN
from phasemap.engine.indicators import compute_indicators
from phasemap.engine.scanner import _tier as card_tier_of
from phasemap.engine.scanner import clean_bars, drop_forming_bar
from phasemap.engine.setup_engine import SetupEngine


class SignalRecorder:
    """Watches one engine run and logs every displacement signal + outcome."""

    def __init__(self, ticker: str, ind, market: str):
        self.ticker = ticker
        self.ind = ind
        self.market = market
        self.signals = []
        self._active = None

    def __call__(self, i: int, eng: SetupEngine) -> None:
        # A fresh displacement confirmation = a new signal.
        if (eng.displacement_index == i and eng.state == "DISPLACED" and
                (self._active is None or self._active["sweep_index"] != eng.sweep_index)):
            if self._active is not None:
                self._active["end_index"] = i - 1
            self._active = self._capture(i, eng)
            self.signals.append(self._active)
        a = self._active
        if a is None:
            return
        # The engine reset (expiry/terminal re-entry) → stop tracking.
        if eng.sweep_index != a["sweep_index"]:
            a["end_index"] = a.get("end_index") or i
            self._active = None
            return
        # Zone outcomes, read straight off the live zone objects.
        if eng.targets:
            t1 = eng.targets[0]
            if a["t1_consumed_bar"] is None and t1.status == "CONSUMED":
                a["t1_consumed_bar"] = i
        if a["stalled_bar"] is None and eng.state == "STALLED":
            a["stalled_bar"] = i
        if a["dead_bar"] is None and eng.state == "DEAD":
            a["dead_bar"] = i

    def _capture(self, i: int, eng: SetupEngine) -> dict:
        ind = self.ind
        close = float(ind.close[i])
        entry_mid = (eng.entry.low + eng.entry.high) / 2 if eng.entry else close
        anchor_ctx = any(eng.swept_below_anchor.get(k)
                         for k in ("yearly_open", "quarterly_open"))
        tier = "A+" if anchor_ctx else "A"
        if eng.flip_tag == "SLOW_FLIP":
            tier = {"A+": "A", "A": "Watch"}[tier]
        turnover = ind.turnover20[i]
        return {
            "ticker": self.ticker,
            "market": self.market,
            "direction": "bullish" if eng.bull else "bearish",
            "sweep_index": eng.sweep_index,
            "signal_index": i,
            "signal_date": ind.dates[i].isoformat(),
            "tier": tier,
            "card_tier": card_tier_of(eng),   # what the displacement-day card showed
            # 12 dp — 6 dp rounds micro-priced coins (sub-cent crypto) to 0.0
            # and a zero entry_mid poisons every forward-return division
            "close": round(close, 12),
            "entry_mid": round(entry_mid, 12),
            "illiquid": bool(math.isnan(turnover) or turnover < CONFIG.turnover_floor),
            "cents": close < 1.0,
            # the hard invalidation band at the signal, for the R model
            # (rmodel.py): the floor a close must break to kill the setup
            "inv_low": round(float(eng.inv_hard.low), 12) if eng.inv_hard else None,
            "inv_high": round(float(eng.inv_hard.high), 12) if eng.inv_hard else None,
            "t1_consumed_bar": None, "stalled_bar": None, "dead_bar": None,
            "end_index": None,
        }


def _entry(ind, i: int, level: float, bull: bool) -> dict:
    """What an order resting at `level` got after the close of bar i. The ONE
    way a purchase is counted, for the signals and for the random days beside
    them (a short is the mirror: sold at the level).

    `fill` "entry_mid": price came back and traded at the level inside
           stats_window_bars sessions: that level is the price paid;
           "open": the bar opened through the level: that open is the price;
           "none": it never came back. No purchase, so no price, no fwd_*, no
           mae: nobody can know on the day that it never will, and the ones
           that never do are the ones that ran away;
           "waiting": not back yet, and the data end before the sessions do.
    fwd_* count from the bar it filled on (REFINE200 #200): a position earns
    nothing in sessions before it existed. mae is the worst print against the
    price paid, from that bar to the end of the signal's own window."""
    n, w = len(ind.close), CONFIG.stats_window_bars
    end = min(n, i + w + 1)
    out = {"fill": "none" if i + w < n else "waiting", "fill_price": None, "fill_bar": None,
           "mae": None, **{f"fwd_{h}": None for h in CONFIG.fwd_return_bars}}
    if not level > 0:
        return out
    for k in range(i + 1, end):
        if (float(ind.low[k]) <= level) if bull else (float(ind.high[k]) >= level):
            break
    else:
        return out
    opened = float(ind.open[k])
    through = opened <= level if bull else opened >= level
    paid = opened if through else level
    sign = 1.0 if bull else -1.0
    out.update(fill="open" if through else "entry_mid", fill_price=round(paid, 12), fill_bar=k)
    for h in CONFIG.fwd_return_bars:
        if k + h < n:
            out[f"fwd_{h}"] = round(sign * (float(ind.close[k + h]) / paid - 1), 4)
    worst = min(ind.low[k:end]) if bull else max(ind.high[k:end])
    out["mae"] = round(sign * (float(worst) / paid - 1), 4)
    return out


def _finalize(sig: dict, ind) -> None:
    """Post-hoc measurement from strictly-future bars.

    THE PURCHASE (corrected 2026-12-23): a signal whose entry level never
    traded used to be booked at the signal bar's close. Those are the signals
    that ran away (one in eight on ASX prices), and made-up prices with nothing
    in them printed about +2% at 20 sessions that way (test_fill_realism.py).
    It is still a signal: its T1, its stall and its count are the setup's own
    and do not ask whether anyone got in."""
    i = sig["signal_index"]
    sig.update(_entry(ind, i, sig["entry_mid"], sig["direction"] == "bullish"))
    w = CONFIG.stats_window_bars
    t1b, db = sig["t1_consumed_bar"], sig["dead_bar"]
    sig["time_to_t1"] = (t1b - i) if t1b is not None else None
    sig["t1_hit"] = bool(t1b is not None and t1b - i <= w and (db is None or db > t1b))
    # The 50% rule, measured (spec: "how often STALLED saved capital vs cut a
    # winner"): after a stall, did T1 still get consumed first (cut a winner)
    # or did the hard floor break first (saved capital)? A T1 already consumed
    # when the stall printed was banked, so that stall cut nothing.
    sb = sig["stalled_bar"]
    if sb is not None:
        if t1b is not None and t1b > sb and (db is None or t1b < db):
            sig["stall_class"] = "cut_winner"
        elif db is not None:
            sig["stall_class"] = "saved_capital"
        else:
            sig["stall_class"] = "neither"
    else:
        sig["stall_class"] = None


def run_ticker(ticker: str, df, market: str, volume_is_usd: bool = False) -> list:
    """All signals for one ticker, both directions, fully measured."""
    df = clean_bars(drop_forming_bar(df, market))      # 24/7: closed bars only (H3 parity)
    if len(df) < CONFIG.min_history_bars:
        return []
    ind = compute_indicators(df, volume_is_usd=volume_is_usd)
    # Lazy, like phasemap/run.py's universe import: the R model reads the house
    # cost table from `scanner`, and the engine package stays importable alone.
    from phasemap.backtest.rmodel import score as r_score
    out = []
    for bull in (True, False):
        rec = SignalRecorder(ticker, ind, market)
        eng = SetupEngine(ind=ind, bull=bull, market=market, recorder=rec)
        eng.process()
        for sig in rec.signals:
            _finalize(sig, ind)
            sig.update(r_score(sig, ind, market))
            out.append(sig)
    return out


def _mean_fwd(rets: dict) -> dict:
    return {f"fwd_{h}": round(sum(v) / len(v), 4) if v else None for h, v in rets.items()}


def random_baseline(frames: dict, signals: list) -> dict:
    """The two lines the signals are read against. Seeded: the same data prints
    the same.

    Top-level fwd_*: LONG at the close of a random day, one draw a signal, any
    share. What these shares did by themselves.

    `matched` is the one to hold the signals against: every signal's OWN order
    put down again on RANDOM_DAYS_PER_SIGNAL random days out of the
    RANDOM_DAYS_WITHIN after it. Same share, side, distance from the close, wait
    and _entry: only the day differs. `long` and `short` are its two sides, for
    those two cohorts.

    - Later days only. The days before a signal are the ones price spent on its
      way to it, and nobody knew that until it came. With them in, the line read
      0.05% too low at 20 sessions on made-up prices: an easy opponent.
    - Its own order, not a purchase at the close, which is what `matched` was
      until 2026-12-23. The print that touches a resting order is often on the
      kind side of the spread: on 166,880 random days of 838 ASX shares
      (data/history/asx, no signal among them) an order 0.6 ATR away came out
      0.2% ahead of that day's close at 5, 10 and 20 sessions alike (error 0.04
      to 0.07). Against close entries, that 0.2% would pass for the pattern's."""
    horizons = CONFIG.fwd_return_bars
    rng = random.Random(CONFIG.backtest_seed)
    tickers = sorted(frames)
    rets = {h: [] for h in horizons}
    for _ in signals:
        closes = frames[tickers[rng.randrange(len(tickers))]]["Close"].to_numpy()
        hi = len(closes) - max(horizons) - 1
        lo = CONFIG.min_history_bars
        if hi <= lo:
            continue
        i = rng.randrange(lo, hi)
        for h in horizons:
            if closes[i] > 0:
                rets[h].append(float(closes[i + h]) / float(closes[i]) - 1)

    bars = {}
    sides = {bull: {"filled": 0, "never_filled": 0, "rets": {h: [] for h in horizons}}
             for bull in (True, False)}
    for s in signals:
        t, bull = s["ticker"], s["direction"] == "bullish"
        if t not in bars:
            df = clean_bars(drop_forming_bar(frames[t], s["market"]))     # the bars run_ticker read
            bars[t] = SimpleNamespace(**{c.lower(): df[c].to_numpy(dtype=float)
                                         for c in ("Open", "High", "Low", "Close")})
        side, closes = sides[bull], bars[t].close
        away = s["entry_mid"] / s["close"] if s["close"] > 0 else 0.0    # 0 = a coin 12 dp cannot price
        first = s["signal_index"] + 1
        later = range(first, min(first + RANDOM_DAYS_WITHIN, len(closes)))
        for _ in range(RANDOM_DAYS_PER_SIGNAL if later else 0):          # none after the last bar
            i = rng.choice(later)
            got = _entry(bars[t], i, float(closes[i]) * away, bull)
            side["filled"] += got["fill_price"] is not None
            side["never_filled"] += got["fill"] == "none"
            for h in horizons:
                if got[f"fwd_{h}"] is not None:
                    side["rets"][h].append(got[f"fwd_{h}"])

    def line(*which):
        return {**{k: sum(w[k] for w in which) for k in ("filled", "never_filled")},
                **_mean_fwd({h: [v for w in which for v in w["rets"][h]] for h in horizons})}
    return {"n": len(rets[horizons[0]]), **_mean_fwd(rets),
            "matched": {**line(*sides.values()), "long": line(sides[True]), "short": line(sides[False])}}


def buy_hold_baseline(frames: dict) -> dict:
    """Mean per-ticker buy-and-hold return over the same replay window."""
    rets = []
    for df in frames.values():
        closes = df["Close"].dropna().to_numpy()
        start = CONFIG.min_history_bars - 1
        if len(closes) > start and closes[start] > 0:
            rets.append(float(closes[-1]) / float(closes[start]) - 1)
    return {"n": len(rets),
            "total_return": round(sum(rets) / len(rets), 4) if rets else None}
