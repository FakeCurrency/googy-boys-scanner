"""Is it the pick, the day, or neither? (23 Dec 2026.) SIMULATION ONLY.

``replay_noise.random_timing`` buys the SAME name on random days up to 182 bars
either side of the signal. The first run over every name showed that to be an
easy opponent: the days BEFORE a signal are days the price was on its way down
to the level (known only because the signal then came), and entries there lose.
So the question is asked here in two parts, each against an opponent that is
handed nothing it could not have known:

* THE PICK -- OTHER names of the same market bought on the SAME day, with the
  same plan hung on their fill (stop and targets at the same share of the price)
  and sold by the same rules. ``any`` draws from every name the bot could have
  bought that day, ``alike`` from the ``VIVEK_PARITY_FAIR_ALIKE_SHARE`` of them
  nearest the pick in daily jumpiness. ``alike`` is the one to read: a calm share
  seldom reaches a stop 16% away, so against any share at all a rule that picks
  calm ones looks clever for a reason that needs no rule.
* THE DAY -- the SAME name bought on random days AFTER the signal (``later``),
  from ``VIVEK_PARITY_FAIR_LATER_FROM`` bars on.

On the same day both sides have the same weather, so ``alike`` is also the
sharpest test the replay has: over 2,865 trades its error is about 0.014R, where
the random days' is about 0.03R. The other names are chosen on what was known at
the signal bar's close (turnover, price, jumpiness) and nothing later. Each
trade's draws are keyed by its own market, symbol and entry date, so they do not
move with the rest of the list. Nothing here is a trade path. ASCII only.
"""

from __future__ import annotations

import zlib

import numpy as np
import pandas as pd

from . import config, replay_noise
from . import vivek_parity as vp

#: (key, the question it answers, who the opponent is), in printed order.
OPPONENTS = (("alike", "the pick", "another share about as jumpy, same day"),
             ("any", "the pick", "any other share, same day"),
             ("later", "the day", "the same share, bought later"))


def _jumpiness(c: np.ndarray) -> np.ndarray:
    """The spread of the last 20 daily moves at each bar (NaN in warm-up)."""
    s = pd.Series(np.asarray(c, dtype=float))
    return np.log(s.where(s > 0)).diff().rolling(20).std().to_numpy()


def _r_pair(t: dict) -> tuple[float, float]:
    """(R at the worst print, R at the house stop fill) of one finished trade."""
    r = float(t.get("realized_r") or 0.0)
    return r, (r if t.get("realized_r_house") is None else float(t["realized_r_house"]))


def _floors(market: str) -> tuple[float, float]:
    """(daily turnover, price) under which the bot could not have bought a name:
    the stricter of the scan's turnover floor and the bot's own, the bot's price floor."""
    adv, px = config.VIVEK_BOT_MIN_ADV, config.VIVEK_BOT_MIN_PRICE
    return (max(float(adv.get(market, adv.get("default", 0)) or 0),
                float(config.MARKETS[market].liquidity_min)),
            float(px.get(market, px.get("default", 0)) or 0))


class _Market:
    """Every (name, signal bar) of one market the bot could have bought at the
    next open, sorted by day, with the name's jumpiness at that bar."""

    def __init__(self, series: list, market: str):
        min_adv, min_price = _floors(market)
        warm = int(config.VIVEK_MIN_HISTORY)
        parts = []
        for i in sorted((i for i, s in enumerate(series) if s.market == market),
                        key=lambda i: series[i].symbol):      # not the order they were handed in
            s = series[i]
            jump = _jumpiness(s.c)
            ok = ((np.nan_to_num(s.adv) >= min_adv) & (np.nan_to_num(s.c) >= min_price)
                  & (np.nan_to_num(jump) > 0))
            ok[:warm] = False
            ok[:-1] &= np.nan_to_num(s.o[1:]) > 0
            ok[-1:] = False                                   # no next open to fill at
            j = np.flatnonzero(ok)
            parts.append((s.days[j], np.full(len(j), i), j, jump[j]))
        day, who, bar, jump = (np.concatenate(x) for x in zip(*parts)) if parts else [np.zeros(0)] * 4
        order = np.argsort(day, kind="stable")
        self.day, self.who, self.bar, self.jump = (x[order] for x in (day, who, bar, jump))

    def on(self, day: int, but: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(who, bar, jumpiness) of every name on ``day`` except ``but``."""
        a, b = np.searchsorted(self.day, day), np.searchsorted(self.day, day, side="right")
        keep = np.flatnonzero(self.who[a:b] != but) + a
        return self.who[keep], self.bar[keep], self.jump[keep]


def _draws(series: list, market: _Market, me: int, j0: int, rng) -> dict[str, tuple[list, tuple | None]]:
    """{opponent: ([(series index, signal bar)], (the pick's jumpiness, theirs))} for one trade."""
    s, n = series[me], int(config.VIVEK_PARITY_RANDOM_DRAWS)
    least, share = int(config.VIVEK_PARITY_FAIR_MIN_NAMES), float(config.VIVEK_PARITY_FAIR_ALIKE_SHARE)
    out: dict[str, tuple[list, tuple | None]] = {}
    who, bar, jump = market.on(int(s.days[j0]), me)
    mine = float(_jumpiness(s.c[max(0, j0 - 20): j0 + 1])[-1])
    if len(who) >= least and mine > 0:
        near = np.argsort(np.abs(np.log(jump / mine)), kind="stable")[: max(least, int(len(who) * share))]
        for key, k in (("any", rng.integers(0, len(who), n)), ("alike", near[rng.integers(0, len(near), n)])):
            out[key] = (list(zip(who[k], bar[k])), (mine, float(jump[k].mean())))
    last = min(len(s.days) - 2, j0 + int(config.VIVEK_PARITY_RANDOM_WINDOW_BARS))
    later = np.arange(j0 + int(config.VIVEK_PARITY_FAIR_LATER_FROM), last + 1)
    later = later[np.nan_to_num(s.o[later + 1]) > 0]
    if len(later) >= n:
        out["later"] = ([(me, j) for j in rng.choice(later, n)], None)
    return out


def _block(rows: list[dict], seed: int) -> dict:
    """One table row. The band and P resample whole entry months."""
    avg = (lambda k: round(float(np.mean([r[k] for r in rows])), 4) if rows else None)
    means = replay_noise._month_means(np.array([r["edge"] for r in rows]), [r["month"] for r in rows],
                                      seed) if rows else None
    jump = [r["jump"] for r in rows if r["jump"]]
    return {"n": len(rows), **{k: avg(k) for k in ("real_r", "real_r_house", "other_r", "other_r_house",
                                                   "edge", "edge_house")},
            "band": None if means is None else [round(float(np.percentile(means, q)), 4) for q in (5, 95)],
            "p_by_month": None if means is None else round(float(np.mean(means <= 0)), 4),
            "jumpiness_pct": [round(100 * float(np.median(x)), 2) for x in zip(*jump)] if jump else None}


def fair_opponents(series: list, taken: list[dict], rules=None, seed: int | None = None) -> dict:
    """``{opponent: {"overall": block, "by_market": {...}, "left_out": n}}`` for
    the trades of one book. A trade with fewer than ``VIVEK_PARITY_FAIR_MIN_NAMES``
    other names that day, or too few later bars, is left out of that opponent's
    block on both sides and counted."""
    rules, seed = rules or vp.baseline_rules(), replay_noise._seed(seed)
    index = {(s.market, s.symbol): i for i, s in enumerate(series)}
    markets: dict[str, _Market] = {}
    rows: dict[str, dict[str, list]] = {k: {} for k, _q, _w in OPPONENTS}
    left_out = dict.fromkeys(rows, 0)
    for tr in taken:
        mk, me = tr.get("market"), index.get((tr.get("market"), tr.get("symbol")))
        j0 = None if me is None else replay_noise._bar_of(series[me], tr.get("signal_date"))
        picks: dict = {}
        if j0 is not None:
            if mk not in markets:
                markets[mk] = _Market(series, mk)
            key = f"fair|{mk}|{tr.get('symbol')}|{tr.get('entry_date')}"
            picks = _draws(series, markets[mk], me, j0, np.random.default_rng(seed + zlib.crc32(key.encode())))
        real = _r_pair(tr)
        for name in rows:
            draws, jump = picks.get(name) or ([], None)
            got = [d for d in (replay_noise._draw_trade(tr, series[int(i)], int(j), rules) for i, j in draws) if d]
            if not got:
                left_out[name] += 1
                continue
            other = np.mean([_r_pair(d) for d in got], axis=0)
            rows[name].setdefault(mk, []).append({
                "real_r": real[0], "real_r_house": real[1], "other_r": other[0], "other_r_house": other[1],
                "edge": real[0] - other[0], "edge_house": real[1] - other[1],
                "month": str(tr.get("entry_date"))[:7], "jump": jump})
    return {k: {"draws_per_trade": int(config.VIVEK_PARITY_RANDOM_DRAWS), "left_out": left_out[k],
                "overall": _block([r for mk in sorted(rows[k]) for r in rows[k][mk]], seed),
                "by_market": {mk: _block(rows[k][mk], seed) for mk in sorted(rows[k])}} for k in rows}


def fair_lines(report: dict) -> list[str]:
    """The section for the step summary and the log."""
    fair = (report.get("versus") or {}).get("fair") or {}
    if not fair:
        return []
    fmt, most = replay_noise._fmt, float(config.VIVEK_PARITY_HALVES_MAX_P)
    out = ["", "### The pick and the day, each against a fair opponent", "",
           f"Each real trade beside its opponent's average over {config.VIVEK_PARITY_RANDOM_DRAWS} draws, with the "
           "same stop and target distances and the same exits. Same day = other shares of that market the bot could "
           "have bought, so both sides had the same weather. Later = the same share bought on random days after the "
           "signal. Read the first row for the pick: a calm share seldom reaches its stop, so only a share about as "
           "jumpy is a fair match. The band and P keep each entry month's trades together.", "",
           "| question | opponent | market | n | real average R (house) | opponent average R (house) | difference "
           "(house) | 90% band | P by month | jumpiness a day, pick / opponent |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for key, question, what in OPPONENTS:
        for label, b in [("overall", fair[key]["overall"])] + sorted(fair[key]["by_market"].items()):
            band = "-" if not b["band"] else f"{fmt(b['band'][0])}..{fmt(b['band'][1])}"
            jump = "-" if not b["jumpiness_pct"] else "{:.1f}% / {:.1f}%".format(*b["jumpiness_pct"])
            out.append(f"| {question} | {what} | {label} | {b['n']} | {fmt(b['real_r'])} ({fmt(b['real_r_house'])}) | "
                       f"{fmt(b['other_r'])} ({fmt(b['other_r_house'])}) | {fmt(b['edge'])} ({fmt(b['edge_house'])}) | "
                       f"{band} | {fmt(b['p_by_month'], 2, sign=False)} | {jump} |")
    said = []
    for key, what in (("alike", "a share about as jumpy, bought the same day"), ("later", "the same share, bought later")):
        b = fair[key]["overall"]
        won = b["p_by_month"] is not None and b["edge"] > 0 and b["p_by_month"] <= most
        said.append(f"- {what}? {'cannot tell' if b['p_by_month'] is None else 'yes' if won else 'no'}.")
    out += ["", f"In plain words, did the live rules do better, by more than luck (P at or under {most:.2f}), than:", "",
            *said]
    left = ", ".join(f"{what} {fair[key]['left_out']}" for key, _q, what in OPPONENTS if fair[key]["left_out"])
    return out + (["", f"Trades left out for want of other shares or later days: {left}."] if left else [])
