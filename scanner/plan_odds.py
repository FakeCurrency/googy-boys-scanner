"""HOW OFTEN A PLAN LIKE THIS WINS: the chance the deck prints on an armed A+ or A long (owner, 25 Dec 2026).

Viv: "really highlight statistically which trades pay best or have the best probability". Both were tested. Which
kind of setup PAYS best: nothing earned a colour, so nothing here picks or marks a row. How OFTEN a plan wins: this
formula was right on 18,812 setups it had never seen (said 45, was 46; said 60, was 61; said 65, was 64). The study,
its pass mark and both answers are in docs/DECISIONS_2026-10-14.md, "25 Dec 2026: which setups pay best?". Coins, and
plans with a stop more than 25% away, sat their own tests the same day ("the win number on coins"): on coins it said
49 and was 45, so a coin's number is a rougher one. A chance that failed on a market is not given there
(config.ODDS_SHOWN).

``chances`` is the exact answer for a price that wanders with no skill in it: how far away the stop and target 1 are,
and how much the share moves in a day, say how often a plan makes money, reaches target 1 before its stop, or is
stopped first, inside the bot's 28 days. Nothing in it was fitted to trade results. A HIGH CHANCE IS NOT A BETTER
TRADE: it means a near target, which is hit more often and pays less. On those setups the plans it put at 60 or more
won 63 in 100 and made no more money than the rest. Never word it, colour it or rank by it as if it did.

DISPLAY ONLY (tests/test_plan_odds.py): run.py keeps the answer BESIDE the rows and scan.published() stamps it on the
published copy, so the rows the bot is handed never carry it, and nothing in the trade path may import this file or
read its field. It reads no rule of the bot's. A row the test never judged (config.ODDS_*) gets no odds rather than a
guess, one share's odd bars cost only its own, and nothing here can cost the scan.
"""

from __future__ import annotations

import datetime as dt
import math

import numpy as np

from . import config
from .indicators import atr

# ── the coin flip of a plan's shape ──────────────────────────────────────────
# Constants measured on prices, never on trade results: a share's usual daily move is about two thirds of its
# 14-day average true range; it spends about half its time 1.4 times as fast and half 1.4 times as slow; a liquid
# share gained 0.03% a day.
MOVE_PER_ATR, SPEED, DRIFT = 0.68, 1.4, 0.0003
# What a coin changes, and nothing else: 28 calendar days hold 21 sessions of a share, and a coin trades on every one
# of them; its round trip (the replay's) costs more.
DAYS_HELD = {"asx": 21.0, "nasdaq": 21.0, "crypto": 28.0}
FEES = {"asx": 0.0014, "nasdaq": 0.0010, "crypto": 0.0028}
# A target 1 at the door banks less than the round trip costs: the share of such hits that still lose, and how fast
# it fades as target 1 moves away.
GIVE_BACK, FADE = 0.30, 3.6
_TERMS = range(-6, 7)


def _cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _exp(x: float) -> float:
    return math.exp(min(50.0, max(-50.0, x)))


def _first(near: float, far: float, sigma: float, mu: float, days: float) -> float:
    """The chance that a wandering log price meets the line +near before the line -far within ``days`` days."""
    s, width, m, p = sigma * math.sqrt(days), near + far, mu / sigma ** 2, 0.0
    for k in _TERMS:
        x = near + 2 * k * width
        ax = abs(x)
        p += math.copysign(1.0, x) * (_exp(m * (near - ax)) * _cdf((mu * days - ax) / s)
                                      + _exp(m * (near + ax)) * _cdf((-ax - mu * days) / s))
    return p


def _neither_above(up: float, down: float, sigma: float, mu: float, floor: float, days: float) -> float:
    """The chance that neither line is met and the last log price stands above ``floor``."""
    s, width, m, gone, p = sigma * math.sqrt(days), up + down, mu / sigma ** 2, mu * days, 0.0
    for k in _TERMS:
        for c, sign in ((2 * k * width, 1.0), (2 * up + 2 * k * width, -1.0)):
            p += sign * _exp(m * c) * (_cdf((up - c - gone) / s) - _cdf((floor - c - gone) / s))
    return p


def _number(*values) -> bool:
    return all(isinstance(v, (int, float, np.floating, np.integer)) and not isinstance(v, bool) and math.isfinite(v)
               for v in values)


def chances(stop_pct, t1_pct, atr_pct, market: str) -> dict | None:
    """{"win", "t1", "stop"}: the three chances (0 to 1) of a LONG plan, or None for a plan that has no shape.

    ``stop_pct`` and ``t1_pct`` are the distances of the stop and of target 1 from the signal's close, in %;
    ``atr_pct`` the 14-day average true range as a share of that close (0.03 = 3%)."""
    if market not in FEES or not _number(stop_pct, t1_pct, atr_pct):
        return None
    if not (stop_pct > 0 and t1_pct > 0 and atr_pct > 0):
        return None
    up, down = math.log1p(t1_pct / 100), -math.log1p(-min(float(stop_pct), 95.0) / 100)
    fee, days, move = FEES[market], DAYS_HELD[market], MOVE_PER_ATR * max(float(atr_pct), 2e-3)
    win = hit = stop = 0.0
    for speed in (SPEED, 1 / SPEED):
        sigma = move * speed
        mu = DRIFT - sigma ** 2 / 2
        t1 = _first(up, down, sigma, mu, days)
        room = max(0.0, (t1_pct / 400 - fee) / (0.75 * sigma))
        win += (t1 * (1 - GIVE_BACK * math.exp(-FADE * room))
                + _neither_above(up, down, sigma, mu, min(fee, up * 0.999), days)) / 2
        hit += t1 / 2
        stop += _first(down, up, sigma, -mu, days) / 2
    return {"win": min(0.99, max(0.01, win)), "t1": min(0.99, max(0.002, hit)), "stop": min(0.99, max(0.002, stop))}


def for_row(row: dict, frame, market_key: str) -> dict | None:
    """{"day", "win", "t1", "stop"} for one scan row, less a chance that failed its test there (config.ODDS_SHOWN), or
    None for a row the tests never judged.

    ``frame`` is the daily history up to the close the row was graded on (scan._completed)."""
    if (row.get("dir") != "LONG" or row.get("grade_raw") not in config.TRADEABLE_GRADES or not row.get("armed")
            or row.get("headline_tf") not in config.ODDS_PLAN_TFS or row.get("is_product")):
        return None
    before = config.ODDS_MIN_SESSIONS_BEFORE
    if frame is None or len(frame) <= before:
        return None
    close, volume = (frame[k].to_numpy(dtype=float) for k in ("Close", "Volume"))
    price, stop, t1, graded = float(close[-1]), row.get("stop"), row.get("tp1"), row.get("price")
    if not _number(price, stop, t1, graded) or not price > 0 or not volume[-1] > 0:
        return None
    # These bars must end on the close the row was graded on. A row's price is rounded to 8 places, which moves a coin
    # worth a fraction of a cent by more than the first allowance.
    if not math.isclose(price, graded, rel_tol=1e-5, abs_tol=5.1e-9):
        return None
    stop_pct, t1_pct = 100 * (1 - stop / price), 100 * (t1 / price - 1)
    lo, hi = config.ODDS_STOP_PCT
    if not (lo <= stop_pct <= config.ODDS_FAR_STOP_PCT and t1_pct >= config.ODDS_T1_MIN_PCT
            and t1_pct >= config.ODDS_T1_MIN_R * stop_pct):
        return None
    dollars = volume if config.MARKETS[market_key].volume_is_usd else close * volume     # a coin's volume is in US$
    turnover = float(np.mean(dollars[-20:]))
    if not (price >= config.ODDS_MIN_PRICE[market_key] and turnover >= config.ODDS_MIN_TURNOVER[market_key]):
        return None
    year = close[-before - 1:]
    if not (year > 0).all() or not np.abs(np.diff(np.log(year))).max() <= math.log(config.ODDS_MAX_DAY_FACTOR):
        return None
    move = float(atr(frame, 14).iloc[-1]) / price
    if not move >= config.ODDS_MIN_DAY_RANGE:
        return None
    said = chances(stop_pct, t1_pct, move, market_key)
    passed = config.ODDS_SHOWN[market_key]["near" if stop_pct <= hi else "far"]
    return None if said is None else {"day": str(frame.index[-1])[:10], **{k: said[k] for k in passed}}


def for_scan(vk: dict, frames: dict, universe: list, market_key: str) -> dict:
    """{symbol: {"w", "t", "s"}} for one market's scan: how many in 100 plans of this shape make money, reach target 1
    and hit the stop first (less one that failed its test there). {} for a market the tests had none of. Reads ``vk``
    and changes nothing in it."""
    if market_key not in config.ODDS_SHOWN:
        return {}
    from .scan import _completed
    clock = dt.datetime.fromisoformat(vk["generated_at"])        # the clock the scan dropped a forming bar by
    ticker = {u.get("symbol"): u.get("yf") for u in universe}
    got: dict = {}
    for row in vk.get("results") or []:
        try:
            frame = frames.get(ticker.get(row.get("symbol")))
            said = None if frame is None else for_row(row, _completed(market_key, frame, clock), market_key)
        except (KeyError, IndexError, AttributeError, TypeError, ValueError, ArithmeticError):
            said = None                               # one share's odd bars: no odds for it
        if said:
            got[row["symbol"]] = said
    # A share whose bars end sooner than the rest of its list is left out. A coin is held to the clock instead: Yahoo
    # serves a coin's closed UTC day about 7 hours late, so beside an exchange coin it is a day behind all morning.
    since = max((x["day"] for x in got.values()), default=None)
    if market_key == "crypto":
        since = str(clock.date() - dt.timedelta(days=2))
    return {sym: {k: round(100 * x[name]) for k, name in (("w", "win"), ("t", "t1"), ("s", "stop")) if name in x}
            for sym, x in got.items() if x["day"] >= since}
