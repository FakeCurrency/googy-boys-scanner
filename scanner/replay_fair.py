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
* THE DAY -- the SAME book bought LATER (``later``): every trade moved the same
  number of its own bars on, once for each of 60 distances
  (``VIVEK_PARITY_FAIR_LATER_FROM`` / ``_STEP``, out to the random days' window).
  Each moved book keeps its months together by itself, so P is simply the share
  of them that did as well: nothing is resampled, and nothing is drawn. On 132
  made-up histories it caught a true +0.05R nine times in ten and called no edge
  an edge (P at or under 0.10) 17 times in 100, so 0.10 there is a little kind.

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
             ("later", "the day", "the same book, bought later"))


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


def _later_steps() -> range:
    """How many bars later each moved book is bought."""
    return range(int(config.VIVEK_PARITY_FAIR_LATER_FROM), int(config.VIVEK_PARITY_RANDOM_WINDOW_BARS) + 1,
                 int(config.VIVEK_PARITY_FAIR_LATER_STEP))


def _draws(series: list, market: _Market, me: int, j0: int, rng) -> dict[str, tuple[list, tuple | None]]:
    """{opponent: ([(series index, signal bar)], (the pick's jumpiness, theirs))} for one trade.
    ``later`` holds one entry per moved book, None where the name has no such bar to fill at."""
    s, n = series[me], int(config.VIVEK_PARITY_RANDOM_DRAWS)
    least, share = int(config.VIVEK_PARITY_FAIR_MIN_NAMES), float(config.VIVEK_PARITY_FAIR_ALIKE_SHARE)
    out: dict[str, tuple[list, tuple | None]] = {}
    who, bar, jump = market.on(int(s.days[j0]), me)
    mine = float(_jumpiness(s.c[max(0, j0 - 20): j0 + 1])[-1])
    if len(who) >= least and mine > 0:
        near = np.argsort(np.abs(np.log(jump / mine)), kind="stable")[: max(least, int(len(who) * share))]
        for key, k in (("any", rng.integers(0, len(who), n)), ("alike", near[rng.integers(0, len(near), n)])):
            out[key] = (list(zip(who[k], bar[k])), (mine, float(jump[k].mean())))
    out["later"] = ([(me, j0 + k) if j0 + k + 1 < len(s.days) else None for k in _later_steps()], None)
    return out


def _block(rows: list[dict], moved: bool, seed: int) -> dict:
    """One table row from trades of (real R, theirs[draw]) pairs (worst print, house).

    Same day: each trade against the average of its own draws; the band and P
    resample whole entry months. ``moved``: each distance is one whole book against
    the real one, on the trades that have that later day; the band is how far the
    real one led the moved ones and P the share that did as well. Neither is given
    on under ``VIVEK_PARITY_MIN_MONTHS`` entry months."""
    keys = ("real_r", "real_r_house", "other_r", "other_r_house", "edge", "edge_house")
    if not rows:
        return {"n": 0, **dict.fromkeys(keys), "band": None, "p": None, "jumpiness_pct": None}
    real, other = np.array([r["real"] for r in rows]), np.array([r["other"] for r in rows])
    months = [r["month"] for r in rows]
    if moved:                                             # one line per moved book, over the trades it holds
        has = np.isfinite(other[:, :, 0]).astype(float)
        held = has.sum(axis=0)
        mine, theirs = ((x[held > 0] / held[held > 0, None]) for x in (has.T @ real, np.nansum(other, axis=0)))
    else:                                                 # one line per trade
        mine, theirs = real, np.nanmean(other, axis=1)
    lead = mine - theirs
    if not moved:
        leads = replay_noise._month_means(lead[:, 0], months, seed)
    else:
        leads = lead[:, 0] if len(set(months)) >= int(config.VIVEK_PARITY_MIN_MONTHS) else None
    jump = [r["jump"] for r in rows if r["jump"]]
    return {"n": len(rows),
            **{k: round(float(v), 4) for k, v in zip(keys, np.concatenate([x.mean(axis=0) for x in (mine, theirs, lead)]))},
            "band": None if leads is None else [round(float(np.percentile(leads, q)), 4) for q in (5, 95)],
            "p": None if leads is None else round(float(np.mean(leads <= 0)), 4),
            "jumpiness_pct": [round(100 * float(np.median(x)), 2) for x in zip(*jump)] if jump else None}


def fair_opponents(series: list, taken: list[dict], rules=None, seed: int | None = None) -> dict:
    """``{opponent: {"overall": block, "full_history": block, "by_market": {...},
    "left_out": n}}`` for the trades of one book. ``full_history`` = the trades whose
    level stands on a full 200 bars, the ones most like the live scan's (it reads
    far enough back; the first years of a replay do not). A trade with fewer than ``VIVEK_PARITY_FAIR_MIN_NAMES``
    other names that day, or no later day at all, is left out of that opponent's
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
            got = [replay_noise._draw_trade(tr, series[int(d[0])], int(d[1]), rules) if d else None for d in draws]
            if not any(got):
                left_out[name] += 1
                continue
            rows[name].setdefault(mk, []).append({
                "real": real, "other": [_r_pair(d) if d else (np.nan, np.nan) for d in got],
                "month": str(tr.get("entry_date"))[:7], "jump": jump, "full": tr.get("sma_proxy") is False})
    out = {}
    for k, by_market in rows.items():
        every, moved = [r for mk in sorted(by_market) for r in by_market[mk]], k == "later"
        out[k] = {"draws_per_trade": len(_later_steps()) if moved else int(config.VIVEK_PARITY_RANDOM_DRAWS),
                  "left_out": left_out[k],
                  "overall": _block(every, moved, seed),
                  "full_history": _block([r for r in every if r["full"]], moved, seed),
                  "by_market": {mk: _block(by_market[mk], moved, seed) for mk in sorted(by_market)}}
    return out


def fair_lines(report: dict) -> list[str]:
    """The section for the step summary and the log."""
    fair = (report.get("versus") or {}).get("fair") or {}
    if not fair:
        return []
    fmt, most, steps = replay_noise._fmt, float(config.VIVEK_PARITY_HALVES_MAX_P), _later_steps()
    out = ["", "### The pick and the day, each against a fair opponent", "",
           "Same stop and target distances, same exits. Same day = each real trade beside "
           f"{config.VIVEK_PARITY_RANDOM_DRAWS} other shares of that market the bot could have bought, so both sides "
           "had the same weather; the band and P keep each entry month's trades together. Read the first row for the "
           "pick: a calm share seldom reaches its stop, so only a share about as jumpy is a fair match. Later = the "
           f"whole book bought again, every trade the same number of bars on, at {len(steps)} distances from "
           f"{steps[0]} to {steps[-1]} bars; P is the share of those books that did as well, the band how far the real "
           "one led them.", "",
           "| question | opponent | trades | n | real average R (house) | opponent average R (house) | difference "
           "(house) | 90% band | P | jumpiness a day, pick / opponent |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for key, question, what in OPPONENTS:
        full = fair[key]["full_history"]
        for label, b in [("overall", fair[key]["overall"]), *([("level on a full 200 bars", full)] if full["n"] else []),
                         *sorted(fair[key]["by_market"].items())]:
            band = "-" if not b["band"] else f"{fmt(b['band'][0])}..{fmt(b['band'][1])}"
            jump = "-" if not b["jumpiness_pct"] else "{:.1f}% / {:.1f}%".format(*b["jumpiness_pct"])
            out.append(f"| {question} | {what} | {label} | {b['n']} | {fmt(b['real_r'])} ({fmt(b['real_r_house'])}) | "
                       f"{fmt(b['other_r'])} ({fmt(b['other_r_house'])}) | {fmt(b['edge'])} ({fmt(b['edge_house'])}) | "
                       f"{band} | {fmt(b['p'], 2, sign=False)} | {jump} |")
    said = []
    for key, what in (("alike", "a share about as jumpy, bought the same day"), ("later", "the same book, bought later")):
        every, full = ("cannot tell" if b["p"] is None else "yes" if b["edge"] > 0 and b["p"] <= most else "no"
                       for b in (fair[key]["overall"], fair[key]["full_history"]))
        like = f" On the trades most like the live ones (a level on a full 200 bars): {full}."
        said.append(f"- {what}? {every}." + (like if fair[key]["full_history"]["n"] else ""))
    out += ["", f"In plain words, did the live rules do better, by more than luck (P at or under {most:.2f}), than:", "",
            *said]
    left = ", ".join(f"{what} {fair[key]['left_out']}" for key, _q, what in OPPONENTS if fair[key]["left_out"])
    return out + (["", f"Trades left out for want of other shares or later days: {left}."] if left else [])
