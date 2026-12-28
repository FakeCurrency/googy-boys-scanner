"""The four-way test, the marking half (23 Dec 2026). SIMULATION ONLY: nothing here is a trade path.

PhaseMap, Momentum, Ignition and one plain rule (hold the strongest shares) each against two opponents:
the average of the shares most like the one bought, bought the same day, and an index fund held the same
days. The pass mark is the law and was written first: docs/DECISIONS_2026-10-14.md, "the other three
screens take the same exam". Its numbers are ``config.LENS_TRIAL_*``. Bars and trades come in, plain
numbers go out: no file, no clock, no network.

    m = build(market, shares, fund, sessions, buyable_of)   one market as day x share tables
    strongest_trades(m)                                     the trades of the plain rule
    exam = prepare({"asx": m, ...}, trades)                 every trade beside the shares it is compared with
    mark(exam)                                              the twelve verdicts and what is printed beside them
    blind_run(exam, k) / blind_verdict(runs)                contestants that pick names blindly, marked first
    per_trade(exam)                                         one line a trade, for a recount

HOW A TRADE IS FOLLOWED. K is a share's price walked forward one move at a time, where a move beyond four
times up or down (a wrong price) counts as four times. Money put in at the open of day e is worth
K[t] / Ko[e] at the close of day t. The gain of a day is the change in that, and it is booked to the day's
calendar month. The days of a month add up to its last close less the last close of the month before, so
only month ends and selling days are looked up; the tests walk every single day and get the same sums.

UNITS. A gain, a lead or a fee is a share of the money put in: 0.01 is 1%, 25 dollars of a 2,500 trade.
Days are whole days since 1970-01-01, as in the bars.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import config

WHO = ("phasemap", "momentum", "ignition", "strongest")
PLAIN = "strongest"                       # sits no check 4: rising over the past year is how it picks
#: Who, and which of their rows. The first four are judged, the other three only printed. Another exam can hand
#: ``prepare`` its own groups and say how many of them are judged (scanner/insider_trial.py does).
GROUPS = (*((who, "judged") for who in WHO),
          ("phasemap", "watch"), ("momentum", "rule_b"), ("ignition", "own_floors"))
JUDGED = len(WHO)
KINDS = ("open", "in", "close")

_SAME = 1e-6            # two prices this close (as a share of either) are the same price: float noise, no more
_ALL_ALIKE = 1e-12      # months that differ by less than this (as a share of their size) do not differ at all
_DAY_SPAN = 1_000_000   # more than any day number, so share number x this + day is one sorted key
_LOOK_UPS = 40_000      # lines looked up at once: 20 shares each, about 6 MB


# ── days and months ──────────────────────────────────────────────────────────

def _day(text) -> int:
    return int(np.datetime64(text, "D").astype(np.int64))


def _iso(day) -> str:
    return str(np.datetime64(int(day), "D"))


def _month(days) -> np.ndarray:
    """The calendar month of each day, counted from the test's first one (0 = January 2019)."""
    first = np.datetime64(config.LENS_TRIAL_FROM, "M").astype(np.int64)
    return np.asarray(days, dtype=np.int64).astype("datetime64[D]").astype("datetime64[M]").astype(np.int64) - first


def _runs(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """n[0] lines of run 0, then n[1] of run 1, ...: (the run each line is in, its place in the run)."""
    which = np.repeat(np.arange(len(n)), n)
    return which, np.arange(len(which)) - np.repeat(np.cumsum(n) - n, n)


# ── one market as tables ─────────────────────────────────────────────────────

@dataclass
class Market:
    """One market: a line per session, a column per share (sorted by ticker, so the order they were handed
    in changes nothing). ``K`` and ``Ko`` carry one spare column of ones at the end: a trade with fewer than
    20 similar shares points its empty places there."""
    key: str
    tickers: list
    sessions: np.ndarray
    month: np.ndarray           # calendar month of each session
    first: int                  # the first session a buy may fall on
    K: np.ndarray               # worth at the close; between a share's bars the close is carried
    Ko: np.ndarray              # worth at the open
    traded: np.ndarray          # a bar with volume above 0 on that very session
    wrong_open: np.ndarray      # that session opened at a wrong price: nothing fills
    n_bars: np.ndarray          # how many bars so far
    odd: np.ndarray             # how many days with a wrong price so far
    wrong: np.ndarray           # one of them in the last 250 sessions
    jumpy: np.ndarray           # how much it moves in a day
    dollars: np.ndarray         # dollars traded a day
    year: np.ndarray            # its change over the past year
    could_buy: dict             # row -> could be bought at that close, by that row's floors
    fund: np.ndarray            # the index fund's worth at the close ...
    fund_open: np.ndarray       # ... and at the open
    bar_key: np.ndarray         # every bar of every share end to end: share number and day in one key
    bar_o: np.ndarray
    bar_low: np.ndarray         # the day's range, which its open and its close always lie in
    bar_high: np.ndarray
    bar_c: np.ndarray
    bar_k: np.ndarray           # its worth at the close ...
    bar_ko: np.ndarray          # ... and at the open
    bar_odd_o: np.ndarray       # this open was a wrong price
    bar_times: np.ndarray       # how many times the close before that day's wrong price was; 0 = it had none
    _lists: dict = field(default_factory=dict)

    def compared(self, row: str, d: int, by_year: bool = False) -> tuple[np.ndarray, list]:
        """The shares a trade signalled on session ``d`` is compared with, itself among them if it is one:
        bought by that row's floors, no wrong price lately, trading the next session and not opening it at a
        wrong price, everything they are ranked by known. (share numbers, their places in each ranking.) Kept,
        for the blind runs ask again."""
        if (row, d) in self._lists and not by_year:
            return self._lists[row, d]
        tables = self.ranked_by(by_year)
        ok = self.could_buy[row][d] & ~self.wrong[d] & self.traded[d + 1] & ~self.wrong_open[d + 1]
        for table in tables:
            ok &= np.isfinite(table[d])
        names = np.flatnonzero(ok)
        out = names, [_places(table[d, names]) for table in tables]
        if not by_year:
            self._lists[row, d] = out
        return out

    def ranked_by(self, by_year: bool) -> tuple:
        return (self.jumpy, self.dollars, self.year) if by_year else (self.jumpy, self.dollars)


def _places(x: np.ndarray) -> np.ndarray:
    """Twice each value's place in the list, 0 for the lowest. Equal values share their average place, so
    the order they came in does not matter; twice, so that a half place is still a whole number."""
    s = np.sort(x)
    return np.searchsorted(s, x, "left") + np.searchsorted(s, x, "right") - 1


def _held_back(x: np.ndarray) -> np.ndarray:
    """A one-day move, counted as four times when it is more than that (up or down)."""
    limit = float(config.LENS_TRIAL_DAY_LIMIT)
    return np.clip(x, 1 / limit, limit)


def _times(x: np.ndarray, c: np.ndarray) -> np.ndarray:
    """How many times the close before it each bar's price is, where that is more than four times away (up or
    down): a wrong price. 0 everywhere else, and on the first bar, which has no close before it."""
    move = np.r_[1.0, x[1:] / c[:-1]]
    return np.where(_held_back(move) != move, move, 0.0)


def _walk(o: np.ndarray, c: np.ndarray) -> tuple:
    """One share's bars as worths: (K at each close, K at each open).

    K is the close times a correction that changes only on a wrong price. So between two days with none the
    ratio of two Ks is the ratio of the two prices to the last digit."""
    move, gap = np.ones(len(c)), np.ones(len(c))
    move[1:], gap[1:] = c[1:] / c[:-1], o[1:] / c[:-1]
    fix = np.cumprod(_held_back(move) / move)
    k = c * fix
    ko = o * np.r_[1.0, fix[:-1]] * (_held_back(gap) / gap)
    return k, ko


def _last_bar(day: np.ndarray, sessions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each session: the number of a share's last bar up to it (-1 = none yet), and is it that day's own."""
    at = np.searchsorted(day, sessions, side="right") - 1
    return at, (at >= 0) & (day[np.maximum(at, 0)] == sessions)


def _over_last(x: np.ndarray, n: int) -> np.ndarray:
    """The sum of the last ``n`` lines, down each column (fewer at the top)."""
    s = np.cumsum(x, axis=0)
    s[n:] -= s[:-n].copy()
    return s


def _moves(k: np.ndarray, at: np.ndarray) -> np.ndarray:
    """One share's daily moves, one for each of its bars on a session (``at`` = their places among all its bars): from its
    bar on the session before that, NaN for its first price of all. A price from a day the market was shut stays one of
    its prices, so what it moved by is part of the next move, also when the share has no bar on the very next session."""
    before = np.r_[0, at[:-1]]
    return np.where(at > 0, k[at] / k[before[: len(at)]] - 1, np.nan)


def _jumpiness(move: np.ndarray) -> np.ndarray:
    """The standard deviation of the daily moves (``_moves``, a line per session) of the last 250 sessions. A session
    without one is NaN and no move; under 200 moves nobody can say (NaN)."""
    known = np.isfinite(move)
    move = np.where(known, move, 0.0)
    window = int(config.LENS_TRIAL_JUMPY_SESSIONS)
    n = _over_last(known.astype(np.float64), window)
    total, squares = _over_last(move, window), _over_last(move * move, window)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.sqrt(np.maximum((squares - total * total / n) / (n - 1), 0.0))
    out[n < max(2, int(config.LENS_TRIAL_JUMPY_MIN))] = np.nan
    return out


def build(market: str, shares: list, fund, sessions, buyable_of) -> Market:
    """One market's bars as tables on the days the market traded.

    ``shares`` and ``fund`` are Bars (ticker, day, o, h, l, c, v). ``buyable_of(bars)`` says at each bar of
    one share whether it could be bought at that close. A row with floors of its own gets its own answer:
    ``{"judged": f, "own_floors": g}``; a row that is not named there goes by "judged"."""
    sessions = np.asarray(sessions, dtype=np.int64)
    if len(sessions) < 2 or not (np.diff(sessions) > 0).all():
        raise ValueError(f"{market}: the sessions must be days in order, each once")
    shares = sorted((b for b in shares if b is not None and len(b.day)), key=lambda b: b.ticker)
    tickers = [b.ticker for b in shares]
    if len(set(tickers)) != len(tickers):
        raise ValueError(f"{market}: {next(a for a, b in zip(tickers, tickers[1:]) if a == b)} is listed twice")
    rules = buyable_of if isinstance(buyable_of, dict) else {"judged": buyable_of}
    shape = T, N = len(sessions), len(shares)
    K, Ko = np.ones((T, N + 1)), np.ones((T, N + 1))
    traded, wrong_open = (np.zeros(shape, dtype=bool) for _ in range(2))
    n_bars, odd = np.zeros(shape, dtype=np.int32), np.zeros(shape, dtype=np.int32)
    dollars, move = np.full(shape, np.nan), np.full(shape, np.nan)
    could_buy = {row: np.zeros(shape, dtype=bool) for row in rules}
    over, bars = int(config.LENS_TRIAL_DOLLAR_SESSIONS), []
    for j, b in enumerate(shares):
        o = np.where(b.o > 0, b.o, b.c)                       # a missing open is the close, as the bars have it
        k, ko = _walk(o, b.c)
        close_x, open_x, low_x, high_x = (_times(x, b.c) for x in (b.c, o, b.l, b.h))
        times = np.select([close_x > 0, open_x > 0, high_x > 0], [close_x, open_x, high_x], low_x)   # any of the four
        # the day's range: its open and its close lie in it, and they stand in for a wrong low or high
        low, high = np.minimum(o, b.c), np.maximum(o, b.c)
        low, high = np.where(low_x > 0, low, np.fmin(b.l, low)), np.where(high_x > 0, high, np.fmax(b.h, high))
        at, on = _last_bar(b.day, sessions)
        K[:, j] = np.where(at >= 0, k[at], np.nan)
        Ko[:, j] = np.where(on, ko[at], K[:, j])
        move[on, j] = _moves(k, at[on])
        traded[:, j], n_bars[:, j] = on & (b.v[at] > 0), at + 1
        wrong_open[:, j] = on & (open_x[at] > 0)
        odd[:, j] = np.where(at >= 0, np.cumsum(times > 0)[at], 0)
        if len(b.day) >= over:
            average = np.r_[np.full(over - 1, np.nan), np.convolve(b.c * b.v, np.ones(over), "valid") / over]
            dollars[on, j] = average[at[on]]
        for row, rule in rules.items():
            ok = np.asarray(rule(b), dtype=bool)
            if ok.shape != b.day.shape:
                raise ValueError(f"{market}: {b.ticker} has {len(b.day)} bars and {ok.size} answers to "
                                 "'could it be bought'")
            could_buy[row][:, j] = on & ok[at]
        bars.append((j * _DAY_SPAN + b.day, o, low, high, b.c, k, ko, open_x > 0, times))
    before = np.zeros_like(odd)
    lately, past = int(config.LENS_TRIAL_WRONG_SESSIONS), int(config.LENS_TRIAL_YEAR_SESSIONS)
    before[lately:] = odd[:-lately]
    year = np.full(shape, np.nan)
    year[past:] = K[past:, :N] / K[:-past, :N] - 1
    year[n_bars <= past] = np.nan                             # check 4 asks for that many sessions of its own prices
    fk, fko = _walk(np.where(fund.o > 0, fund.o, fund.c), fund.c)
    at, on = _last_bar(fund.day, sessions)
    fund_close = np.where(at >= 0, fk[at], np.nan)
    first = int(np.searchsorted(sessions, _day(config.LENS_TRIAL_FROM)))
    if first < T and not np.isfinite(fund_close[max(first - 1, 0)]):
        raise ValueError(f"{market}: the index fund has no price before {_iso(sessions[first])}")
    names = ("bar_key", "bar_o", "bar_low", "bar_high", "bar_c", "bar_k", "bar_ko", "bar_odd_o", "bar_times")
    flat = [np.concatenate(x) for x in zip(*bars)] if bars else [np.zeros(0)] * len(names)
    return Market(key=market, tickers=tickers, sessions=sessions, month=_month(sessions), first=first, K=K, Ko=Ko,
                  traded=traded, wrong_open=wrong_open, n_bars=n_bars, odd=odd, wrong=odd > before,
                  jumpy=_jumpiness(move), dollars=dollars, year=year, could_buy=could_buy, fund=fund_close,
                  fund_open=np.where(on, fko[at], fund_close), **dict(zip(names, flat)))


# ── the plain rule ───────────────────────────────────────────────────────────

def strongest_trades(m: Market) -> list[dict]:
    """The plain rule's trades. On the last session of each month rank every share that could be bought by its
    change from 252 to 21 sessions ago and hold the top 30: a new name is bought at the next open if it trades
    that day (else not this month), one that dropped off the list is sold at the first open it trades after.
    An open at a wrong price is neither: no buy this month, and the sale waits for the next one.

    The month the prices end in makes no list: it is not over, and nothing could be bought after it."""
    far, near = int(config.LENS_TRIAL_STRONGEST_FROM), int(config.LENS_TRIAL_STRONGEST_TO)
    fills = m.traded & ~m.wrong_open
    out, held = [], {}                                        # share number -> the session of its signal

    def sold(j: int, d: int, after: int | None) -> dict:
        own = np.searchsorted(m.bar_key, j * _DAY_SPAN + m.sessions[d + 1])
        opens = () if after is None else np.flatnonzero(fills[after + 1:, j])
        if len(opens):
            i = np.searchsorted(m.bar_key, j * _DAY_SPAN + m.sessions[after + 1 + opens[0]])
            kind, price, why = "open", m.bar_o[i], "rule"
        else:                                                 # still held, or it never trades again
            i = np.searchsorted(m.bar_key, (j + 1) * _DAY_SPAN) - 1
            kind, price, why = "close", m.bar_c[i], "end"
        return {"who": PLAIN, "row": "judged", "mk": m.key, "sym": m.tickers[j], "sig": int(m.sessions[d]),
                "day": int(m.sessions[d + 1]), "px": float(m.bar_o[own]), "stop": None,
                "legs": [[int(m.bar_key[i] % _DAY_SPAN), kind, float(price), 1.0, why]], "worst": [float(price)]}

    for d in np.flatnonzero(m.month[1:] != m.month[:-1]):
        if d + 1 < m.first or d < far:
            continue
        with np.errstate(invalid="ignore"):
            change = m.K[d - near, :-1] / m.K[d - far, :-1] - 1
        ok = m.could_buy["judged"][d] & ~m.wrong[d] & (m.n_bars[d] > far) & np.isfinite(change)
        names = np.flatnonzero(ok)
        top = names[np.argsort(-change[names], kind="stable")[: int(config.LENS_TRIAL_STRONGEST_N)]].tolist()
        for j in [j for j in held if j not in top]:
            out.append(sold(j, held.pop(j), int(d)))
        for j in top:
            if j not in held and fills[d + 1, j]:
                held[j] = int(d)
    return out + [sold(j, d, None) for j, d in held.items()]


# ── the trades of one market as columns ──────────────────────────────────────

@dataclass
class _Alike:
    """The similar shares of each trade: 1 put in on day e buys an equal part of each at its open."""
    names: np.ndarray           # trade x 20 share numbers; an empty place points at the spare column
    n: np.ndarray               # how many there are (0 = the trade has none)
    each: np.ndarray            # 1 / n / Ko[e]: what K is multiplied by to get that part's worth

    def worth(self, m: Market, trade: np.ndarray, t: np.ndarray, at_open: np.ndarray | None = None) -> np.ndarray:
        """Their average worth for these trades on these sessions: at the open where ``at_open``, else at the close."""
        out = np.empty(len(trade))
        for a in range(0, len(trade), _LOOK_UPS):
            i, day = trade[a: a + _LOOK_UPS], t[a: a + _LOOK_UPS, None]
            now = m.K[day, self.names[i]]
            if at_open is not None:
                opens = np.flatnonzero(at_open[a: a + _LOOK_UPS])
                now[opens] = m.Ko[day[opens], self.names[i[opens]]]
            out[a: a + _LOOK_UPS] = (now * self.each[i]).sum(axis=1)
        return out

    def mean(self, table: np.ndarray, d: np.ndarray) -> np.ndarray:
        """The average of ``table`` over each trade's similar shares on its signal day (blanks left out)."""
        x = np.column_stack([table, np.full(len(table), np.nan)])[d[:, None], self.names]
        n = np.isfinite(x).sum(axis=1)
        return np.where(n > 0, np.nansum(x, axis=1) / np.maximum(n, 1), np.nan)


@dataclass
class _Sheet:
    """The trades of one market: a line per trade, and a line per sale (a trade is sold in up to four parts)."""
    m: Market
    trades: list                # the dicts they came from
    group: np.ndarray           # place in ``groups``
    rows: np.ndarray            # which floors its similar shares are bought by: place in m.could_buy
    own: np.ndarray             # share number
    d: np.ndarray               # session of the signal; bought at the open of d + 1
    of: np.ndarray              # per sale: the trade it belongs to
    x: np.ndarray               # per sale: its session
    part: np.ndarray            # per sale: how much of the trade
    at_open: np.ndarray         # per sale: at that day's open (else inside the day or at its close)
    worth: np.ndarray           # per sale: what 1 put in was sold for
    worst: np.ndarray           # per sale: the same with a stop filled at the day's low
    alike: _Alike
    alike_year: _Alike | None = None
    ends: tuple | None = None   # the month ends it is held over (_month_ends)
    groups: tuple = GROUPS      # who can be in it: ``group`` counts them

    def keep(self, which: np.ndarray) -> "_Sheet":
        """Only these trades (True / False for each)."""
        new, sale = np.cumsum(which) - 1, which[self.of]
        only = lambda a: a if a is None else _Alike(a.names[which], a.n[which], a.each[which])
        out = replace(self, trades=[t for t, k in zip(self.trades, which) if k], group=self.group[which],
                      rows=self.rows[which], own=self.own[which], d=self.d[which], of=new[self.of[sale]],
                      x=self.x[sale], part=self.part[sale], at_open=self.at_open[sale], worth=self.worth[sale],
                      worst=self.worst[sale], alike=only(self.alike),
                      alike_year=only(self.alike_year))
        out.ends = _month_ends(out)
        return out


def _month_ends(s: _Sheet) -> tuple:
    """Where to look up a trade between its buy and its sales: the last session of every calendar month it was
    still held over. (a line per month end: its trade, its session; then a line per sale and month end before
    it: the sale, its month end's line, the month)."""
    start, stop = s.m.month[s.d + 1], s.m.month[s.x]
    last = np.zeros(len(s.d), dtype=np.int64)
    np.maximum.at(last, s.of, stop)
    trade, step = _runs(last - start)
    session = np.searchsorted(s.m.month, start[trade] + step, side="right") - 1
    line = np.cumsum(last - start) - (last - start)
    sale, step = _runs(stop - start[s.of])
    return trade, session, sale, line[s.of[sale]] + step, start[s.of[sale]] + step


def _by_month(s: _Sheet, at_ends: np.ndarray, at_sale: np.ndarray, n_months: int, bought: float = 1.0,
              weight: np.ndarray | None = None) -> np.ndarray:
    """Gains booked to calendar months, group x month. ``at_ends`` = the worth of 1 put in at each month end,
    ``at_sale`` = at each sale, ``bought`` = on the way in. ``weight`` = how much of each trade counts (all of it
    without one)."""
    _trade, _session, sale, line, month = s.ends
    part = s.part if weight is None else s.part * weight[s.of]
    size, first = len(s.groups) * n_months, s.group[s.of] * n_months
    held = at_ends[line] * part[sale]
    out = np.zeros(size)
    out += np.bincount(first[sale] + month, held, size)
    out -= np.bincount(first[sale] + month + 1, held, size + 1)[:size]
    out += np.bincount(first + s.m.month[s.x], part * at_sale, size)
    out -= np.bincount(first + s.m.month[s.d + 1][s.of], part * bought, size)
    return out.reshape(len(s.groups), n_months)


# ── who a trade is compared with ─────────────────────────────────────────────

def _how_many(others: int) -> int:
    """How many similar shares out of ``others``: 20, never more than a third; 0 when that is under 10."""
    n = min(int(config.LENS_TRIAL_ALIKE_N), int(others * config.LENS_TRIAL_ALIKE_MAX_SHARE + _SAME))
    return n if n >= int(config.LENS_TRIAL_ALIKE_MIN) else 0


def _same_day(rows: np.ndarray, d: np.ndarray) -> list[np.ndarray]:
    """The trades sorted into those that share their floors and their signal day."""
    if not len(d):
        return []
    order = np.lexsort((d, rows))
    return np.split(order, np.flatnonzero(np.diff(rows[order]) | np.diff(d[order])) + 1)


def _similar(m: Market, rows: np.ndarray, d: np.ndarray, own: np.ndarray, by_year: bool = False,
             never: np.ndarray | None = None) -> _Alike:
    """The nearest shares to each trade's own on its signal day. Everything known at that close and nothing
    later, but for one thing: they trade the next session, as the trade itself must.

    Each share has a place in the list by jumpiness and one by dollars traded (and, for check 4, one by its past
    year), as a share of the list from 0 to 1; the distance is the root of the sum of the squared differences.
    The list is the same length for all, so whole places are compared instead, and ties go to the first ticker."""
    most, names_of = int(config.LENS_TRIAL_ALIKE_N), list(m.could_buy)
    who, n = np.full((len(own), most), len(m.tickers), dtype=np.int64), np.zeros(len(own), dtype=np.int64)

    def nearest(lines: np.ndarray, far: np.ndarray, names: np.ndarray, k: int) -> None:
        if k and len(lines):
            order = far * len(names) + np.arange(len(names))
            who[lines, :k] = names[np.sort(np.argpartition(order, k - 1, axis=1)[:, :k], axis=1)]
            n[lines] = k

    for lines in _same_day(rows, d):
        day = int(d[lines[0]])
        names, places = m.compared(names_of[rows[lines[0]]], day, by_year)
        if not len(names):
            continue
        at = np.minimum(np.searchsorted(names, own[lines]), len(names) - 1)
        listed = names[at] == own[lines]
        far = sum((p[None, :] - p[at[listed], None]) ** 2 for p in places)
        out = np.iinfo(np.int64).max // (len(names) + 1)
        far[np.arange(len(far)), at[listed]] = out                                            # never itself
        if never is not None:                                                                 # nor the share it stands in for
            j = np.minimum(np.searchsorted(names, never[lines[listed]]), len(names) - 1)
            far[np.arange(len(far)), j] = np.where(names[j] == never[lines[listed]], out, far[np.arange(len(far)), j])
        nearest(lines[listed], far, names, _how_many(len(names) - 1 - (never is not None)))
        for i in lines[~listed]:                  # not on the list (a wrong price lately): put in where it belongs
            mine = [table[day, own[i]] for table in m.ranked_by(by_year)]
            if np.isfinite(mine).all():
                theirs = [table[day, names] for table in m.ranked_by(by_year)]
                far = sum((p + 2 * (v > x) + (v == x) - (v < x).sum() - (v <= x).sum()) ** 2
                          for p, v, x in zip(places, theirs, mine))
                nearest(np.array([i]), far[None, :], names, _how_many(len(names)))
    with np.errstate(invalid="ignore", divide="ignore"):
        each = 1.0 / (m.Ko[(d + 1)[:, None], who] * n[:, None])
    each[np.arange(most)[None, :] >= n[:, None]] = 0.0
    return _Alike(who, n, each)


# ── every trade beside its opponents ─────────────────────────────────────────

def _bars_at(m: Market, own: np.ndarray, day: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(the line of each share's bar on that day, is there one)."""
    key = own * _DAY_SPAN + day
    i = np.minimum(np.searchsorted(m.bar_key, key), len(m.bar_key) - 1)
    return i, m.bar_key[i] == key


def _read(m: Market, trades: list[dict], groups: tuple = GROUPS) -> _Sheet:
    """The trades of one market as columns, each price checked against the bars. A trade that does not fit them
    was made from other prices or by other rules, and then no figure here would mean anything: ValueError."""
    def need(ok: np.ndarray, what: str, trade: np.ndarray | None = None) -> None:
        bad = np.flatnonzero(~np.asarray(ok))
        if len(bad):
            t = trades[int(bad[0] if trade is None else trade[bad[0]])]
            raise ValueError(f"{m.key}: {len(bad)} trades or sales {what}; the first is {t['who']} {t['row']} "
                             f"{t['sym']} signalled {_iso(t['sig'])}")

    number = {name: j for j, name in enumerate(m.tickers)}
    names_of = list(m.could_buy)
    own = np.array([number.get(t["sym"], -1) for t in trades], dtype=np.int64)
    need(own >= 0, "are in a share this market has no bars for")
    group = np.array([groups.index((t["who"], t["row"])) for t in trades], dtype=np.int64)
    rows = np.array([names_of.index(t["row"] if t["row"] in m.could_buy else "judged") for t in trades],
                    dtype=np.int64)
    sig, day = (np.array([t[k] for t in trades], dtype=np.int64) for k in ("sig", "day"))
    d = np.searchsorted(m.sessions, sig)
    need((d < len(m.sessions) - 1) & (m.sessions[np.minimum(d, len(m.sessions) - 1)] == sig),
         "have no such signal session")
    need(m.sessions[d + 1] == day, "were not bought on the session after the signal")
    need(d + 1 >= m.first, f"were bought before {config.LENS_TRIAL_FROM}")
    b0, there = _bars_at(m, own, day)
    need(there, "have no bar on the day of the buy")
    px = np.array([t["px"] for t in trades], dtype=float)
    need(np.abs(px / m.bar_o[b0] - 1) <= _SAME, "were not bought at that day's open")
    need(~m.bar_odd_o[b0], "were bought at a wrong price")
    need(np.array([m.could_buy[names_of[r]][i, j] for r, i, j in zip(rows, d, own)], dtype=bool),
         "are in a share that could not be bought at that close")

    legs = [leg for t in trades for leg in t["legs"]]
    of = np.repeat(np.arange(len(trades)), [len(t["legs"]) for t in trades])
    when, price, part = np.array([(leg[0], leg[2], leg[3]) for leg in legs], dtype=float).reshape(-1, 3).T
    worst = np.array([p for t in trades for p in t["worst"]], dtype=float)
    need(np.bincount(of, part, len(trades)).round(9) == 1, "are not sold in full, once")
    need(part > 0, "are of no part of the trade", of)
    if len(worst) != len(legs) or not {leg[1] for leg in legs} <= set(KINDS):
        raise ValueError(f"{m.key}: a sale without its worst price, or of a kind that is not one of {KINDS}")
    ends = np.array([t["legs"][-1][0] for t in trades], dtype=np.int64)
    again = np.r_[False, (np.diff(group) == 0) & (np.diff(own) == 0)][: len(trades)]      # sorted by who, share and day
    need(~again | (sig >= np.r_[0, ends[:-1]][: len(trades)]), "were signalled while the same share was still held")
    kind = np.array([KINDS.index(leg[1]) for leg in legs], dtype=np.int64)
    b, there = _bars_at(m, own[of], when.astype(np.int64))
    need(there & (when >= day[of]), "have no bar on the day of a sale", of)
    need(np.r_[True, (np.diff(when) >= 0) | (np.diff(of) > 0)], "are not in the order sold", of)
    at_open = kind == KINDS.index("open")
    need((kind == KINDS.index("close")) | ~m.bar_odd_o[b], "were sold on a day that opened at a wrong price", of)
    bar = np.where(at_open, m.bar_o[b], m.bar_c[b])
    need((kind == KINDS.index("in")) | (np.abs(price / bar - 1) <= _SAME), "were not sold at that day's open or close",
         of)
    low, high = m.bar_low[b] * (1 - _SAME), m.bar_high[b] * (1 + _SAME)
    need((price >= low) & (price <= high), "were sold at a price that day never saw", of)
    need((worst >= low) & (worst <= price * (1 + _SAME)), "have a worst price outside that day's range", of)

    # A price inside the day is a move from the close before it (from the price paid, when it was bought that day)
    paid, same = m.bar_ko[b0][of], b == b0[of]
    before = np.where(same, m.bar_o[b], m.bar_c[b - 1])
    until_then = np.where(same, 1.0, m.bar_k[b - 1] / paid)
    inside = lambda p: until_then * _held_back(p / before)
    worth = np.choose(kind, [m.bar_ko[b] / paid, inside(price), m.bar_k[b] / paid])
    return _Sheet(m=m, trades=trades, group=group, rows=rows, own=own, d=d, of=of,
                  x=np.minimum(np.searchsorted(m.sessions, when), len(m.sessions) - 1),    # not a session: the next
                  part=part, at_open=at_open, worth=worth, worst=np.where(worst == price, worth, inside(worst)),
                  alike=_similar(m, rows, d, own), alike_year=_similar(m, rows, d, own, by_year=True), groups=groups)


@dataclass
class Exam:
    """Every trade of every contestant with its similar shares picked, ready to be marked."""
    sheets: dict                # market -> its trades (_Sheet); the ones without enough similar shares are out
    left_out: list              # those, one dict each, with the reason
    n_months: int
    _judged: dict = field(default_factory=dict)
    _booked: dict = field(default_factory=dict)
    groups: tuple = GROUPS      # who sits it, the judged ones first ...
    n_judged: int = JUDGED      # ... and how many those are

    def judged(self, mk: str) -> _Sheet:
        """The trades of the contestants alone, without the rows that are only printed."""
        if mk not in self._judged:
            self._judged[mk] = self.sheets[mk].keep(self.sheets[mk].group < self.n_judged)
        return self._judged[mk]


def prepare(markets: dict[str, Market], trades: list[dict], groups: tuple = GROUPS, n_judged: int = JUDGED) -> Exam:
    """Every trade beside the shares it is compared with. The order the trades come in changes nothing. ``groups`` =
    who sits the exam and with which rows; the first ``n_judged`` of them are judged, the others only printed."""
    order = lambda t: (groups.index((t["who"], t["row"])), t["sym"], t["sig"])
    strangers = {t["mk"] for t in trades} - set(markets) | {(t["who"], t["row"]) for t in trades} - set(groups)
    if strangers:
        raise ValueError("trades of a market that was not built, or of nobody in this test: "
                         f"{sorted(map(str, strangers))}")
    sheets, left_out = {}, []
    for mk in sorted(markets, key=lambda k: list(config.LENS_TRIAL_MARKETS).index(k)):
        m, mine = markets[mk], sorted((t for t in trades if t["mk"] == mk), key=order)
        twice = next((a for a, b in zip(mine, mine[1:]) if order(a) == order(b)), None)
        if twice:
            raise ValueError(f"{mk}: {twice['who']} {twice['row']} {twice['sym']} signalled {_iso(twice['sig'])} "
                             "is in twice")
        s = _read(m, mine, groups)
        doubtful = m.wrong[s.d, s.own]                        # nobody can say how much such a share really moves
        for i in np.flatnonzero(doubtful | (s.alike.n == 0)):
            ranked = np.isfinite(m.jumpy[s.d[i], s.own[i]]) and np.isfinite(m.dollars[s.d[i], s.own[i]])
            left_out.append({**_tag(s.trades[i]), "why": "a recent wrong price" if doubtful[i] else
                             "too few similar shares" if ranked else "too little history to rank it"})
        sheets[mk] = s.keep(~doubtful & (s.alike.n > 0))
    return Exam(sheets, left_out, 1 + max((int(m.month[-1]) for m in markets.values()), default=0), groups=groups,
                n_judged=n_judged)


def _tag(t: dict) -> dict:
    return {"who": t["who"], "row": t["row"], "mk": t["mk"], "sym": t["sym"], "bought": _iso(t["day"])}


# ── following the money ──────────────────────────────────────────────────────

def least_fee(market: str) -> float:
    """The broker's assumed minimum a fill, in the market's money (no broker has been chosen)."""
    return float(config.VIVEK_ASSUMED_BROKER_MIN_FEE[market])


def _fees(market: str, worth: np.ndarray) -> np.ndarray:
    """What a fill of this worth costs: slippage, plus the larger of the commission and the assumed broker minimum."""
    slip, commission = (float(t[market]) / 1e4 for t in (config.VIVEK_SLIPPAGE_BPS, config.VIVEK_COMMISSION_BPS))
    least = least_fee(market) / float(config.VIVEK_BOT_POSITION_NOTIONAL)
    return slip * worth + np.maximum(commission * worth, least)


def _usual_days(m: Market) -> tuple[np.ndarray, np.ndarray]:
    """The fund's worth less what its average day over the whole test would have made of the same money: (at each
    close, at each open). A day is two parts, the night before it and the session, each with its own average: a
    trade bought at an open was not there the night before."""
    a = max(m.first, 1)
    night = float(np.mean(m.fund_open[a:] / m.fund[a - 1: -1] - 1))
    session = float(np.mean(m.fund[a:] / m.fund_open[a:] - 1))
    nights = night * np.cumsum(np.r_[0.0, np.nan_to_num(m.fund[:-1])])
    sessions = session * np.cumsum(np.nan_to_num(m.fund_open))
    return m.fund - nights - sessions, m.fund_open - nights - np.r_[0.0, sessions[:-1]]


def _on_its_money(s: _Sheet, sold: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What the similar shares made by each month end and by each sale on the trade's own money: every day their move
    counts on what the trade was worth that morning, not on what they were worth. (``sold`` = their worth at each sale.)

    Where everything rises, a trade that has gone up has more money at work than they have, and leads by that alone:
    a stop leaves only such trades standing."""
    m, e = s.m, s.d + 1
    last = np.zeros(len(e), dtype=np.int64)
    np.maximum.at(last, s.of, s.x)
    trade, step = _runs(last - e + 1)                         # a line for every session each trade was held on
    first = np.flatnonzero(step == 0)
    own = m.K[e[trade] + step, s.own[trade]] / m.Ko[e, s.own][trade]
    alike = s.alike.worth(m, trade, e[trade] + step)
    own_then, alike_then = (np.where(step == 0, 1.0, np.r_[1.0, x[:-1]]) for x in (own, alike))      # that morning
    day = own_then * (alike / alike_then - 1)
    before = np.cumsum(day) - day                             # made by that morning ...
    before -= before[first][trade]                            # ... each trade counted from its own buy
    held, at = first[s.ends[0]] + s.ends[1] - e[s.ends[0]], first[s.of] + s.x - e[s.of]
    return before[held] + day[held], before[at] + own_then[at] * (sold / alike_then[at] - 1)


def _book(s: _Sheet, n_months: int, everything: bool = True) -> tuple[dict, dict]:
    """(what each side made by calendar month {name: group x month}, and in the end {name: one a trade}).
    Not ``everything``: only the trades and their similar shares, which is all a blind run is marked on.
    ``held`` = how many trades were held at some time in each month."""
    m, e, one = s.m, s.d + 1, np.ones(len(s.d))
    trade, session = s.ends[:2]
    start, stop, group = m.month[e], m.month[s.x], s.group * n_months
    months, total = {}, {}

    def follow(name: str, at_ends, at_sale, bought: float = 1.0, weight=one) -> None:
        months[name] = _by_month(s, at_ends, at_sale, n_months, bought, weight)
        total[name] = (np.bincount(s.of, s.part * at_sale, len(e)) - bought) * weight

    def pay(name: str, at_sale) -> None:
        buy, sell = _fees(m.key, one), _fees(m.key, s.part * at_sale)
        months[name] = (np.bincount(group + start, buy, len(s.groups) * n_months)
                        + np.bincount(group[s.of] + stop, sell, len(s.groups) * n_months)).reshape(-1, n_months)
        total[name] = buy + np.bincount(s.of, sell, len(e))

    own = m.K[session, s.own[trade]] / m.Ko[e, s.own][trade]
    follow("own", own, s.worth)
    alike = s.alike.worth(m, trade, session), s.alike.worth(m, s.of, s.x, s.at_open)
    follow("alike", *alike)
    last = np.zeros(len(e), dtype=np.int64)
    np.maximum.at(last, s.of, s.x)
    size = len(s.groups) * n_months + 1                         # one up in its first month, one down after its last
    change = np.bincount(group + start, minlength=size) - np.bincount(group + m.month[last] + 1, minlength=size)
    months["held"] = np.cumsum(change)[:-1].reshape(-1, n_months)
    if not everything:
        return months, total
    for what in ("jumpy", "dollars", "year"):                 # how alike they were on the day of the signal
        table = np.log(np.maximum(m.dollars, 1.0)) if what == "dollars" else getattr(m, what)
        total[what] = table[s.d, s.own]
        total["alike_" + what], total["alike_year_" + what] = s.alike.mean(table, s.d), s.alike_year.mean(table, s.d)
    # check 5: as much money in them as in the trade, every morning, and scaled so that they move as much as it does
    follow("alike_scaled", *_on_its_money(s, alike[1]), 0.0, total["jumpy"] / total["alike_jumpy"])
    paid = m.fund_open[e]
    fund_sale = np.where(s.at_open, m.fund_open[s.x], m.fund[s.x]) / paid[s.of]
    follow("fund", m.fund[session] / paid[trade], fund_sale)
    pay("fees", s.worth)
    follow("worst", own, s.worst)
    pay("worst_fees", s.worst)
    pay("fund_fees", fund_sale)
    has = (s.alike_year.n > 0).astype(float)                  # check 4: its lead, over the trades that have such shares
    follow("year_lead", own - s.alike_year.worth(m, trade, session),
           s.worth - s.alike_year.worth(m, s.of, s.x, s.at_open), 0.0, has)
    total["year_lead"][has == 0] = np.nan
    close, opened = _usual_days(m)
    follow("timing", (close[session] - opened[e][trade]) / paid[trade],
           (np.where(s.at_open, opened[s.x], close[s.x]) - opened[e][s.of]) / paid[s.of], 0.0)
    days = s.x - e[s.of] + ~s.at_open                         # sessions held, the day of a sale too unless at its open
    total["days"] = np.zeros(len(e), dtype=np.int64)
    np.maximum.at(total["days"], s.of, days)
    total["money_days"] = np.bincount(s.of, s.part * days, len(e))
    odd = np.column_stack([m.odd, np.zeros(len(m.odd), dtype=m.odd.dtype)])
    total["alike_wrong"] = (odd[last[:, None], s.alike.names] > odd[s.d[:, None], s.alike.names]).any(axis=1)
    return months, total


def _booked(exam: Exam, mk: str) -> tuple[dict, dict]:
    if mk not in exam._booked:
        exam._booked[mk] = _book(exam.sheets[mk], exam.n_months)
    return exam._booked[mk]


# ── the pass mark ────────────────────────────────────────────────────────────

def _errors(months: np.ndarray) -> np.ndarray:
    """How many of its own errors each line's average month stands above zero (NaN when no two months differ)."""
    spread = months.std(axis=-1, ddof=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(spread > 0, months.mean(axis=-1) / (spread / np.sqrt(months.shape[-1])), np.nan)


def luck_bar(months: np.ndarray, rng: np.random.Generator) -> dict:
    """How many errors a contestant must lead by. Take every real lead out (each line's own average), redraw
    whole months with replacement, the same months for every line, and note how far the luckiest line gets; the
    bar is what only 1 history in 20 reaches, and never under 2.5. ``months`` = line x month."""
    least, draws = float(config.LENS_TRIAL_MIN_ERRORS), int(config.LENS_TRIAL_LUCK_DRAWS)
    x = months[months.std(axis=1) > 0]
    if not len(x):
        return {"bar": least, "luck": None}
    M = x.shape[1]
    x = x - x.mean(axis=1, keepdims=True)
    # how often each month comes up in each history: the averages are then two matrix products
    drawn = np.arange(draws)[:, None] * M + rng.integers(0, M, (draws, M))
    times = np.bincount(drawn.ravel(), minlength=draws * M).reshape(draws, M).astype(float)
    mean, square = times @ x.T / M, times @ (x * x).T / M
    apart = square - mean * mean
    # A line that traded in a month or two is often redrawn with neither in it. Its months are then all alike and
    # there is no error to count in; what rounding leaves of one would make it the luckiest line there ever was.
    with np.errstate(invalid="ignore", divide="ignore"):
        t = np.where(apart > _ALL_ALIKE * square, mean / np.sqrt(apart / (M - 1)), -np.inf)
    luck = float(np.quantile(t.max(axis=1), 1 - float(config.LENS_TRIAL_LUCK_SHARE)))
    return {"bar": max(luck, least), "luck": luck}


def _bar(lines: list[tuple], rng: np.random.Generator) -> dict:
    """``luck_bar`` over the lines, each (its lead, its trades held) by month, that held something long enough."""
    leads, held = (np.array(x) for x in zip(*lines))
    return luck_bar(leads[_enough(held)], rng)


def _late() -> int:
    """The first month of the late years."""
    return int(_month([_day(config.LENS_TRIAL_LATE_FROM)])[0])


def beats_luck(lead: np.ndarray, bar: float) -> bool:
    """Checks 1 and 5: a lead over the similar shares is at least ``bar`` times its own error."""
    return bool(_errors(lead) >= bar)


def _enough(held: np.ndarray) -> np.ndarray:
    """Did each line hold something in 24 months or more? Under that it is too few to judge: it cannot pass and has
    no say in the bar. ``held`` = trades held, by month."""
    return (held > 0).sum(axis=-1) >= int(config.LENS_TRIAL_MIN_MONTHS)


def _asked(by: dict, plain: bool, bar: float) -> dict:
    """Checks 1 to 5 on one contestant in one place, from its leads by month. The plain rule sits no check 4."""
    late = _late()
    both = lambda x: bool(x[:late].sum() > 0 and x[late:].sum() > 0)
    checks = {"beats_luck": beats_luck(by["lead"], bar), "both_halves": both(by["lead"]),
              "beats_the_fund": both(by["fund"])}
    if not plain:
        checks["same_past_year"] = bool(by["year"].sum() > 0)
    return {**checks, "same_jumpiness": beats_luck(by["scaled"], bar)}


def judge(by: dict, clean: dict, plain: bool, bar: float) -> dict:
    """The six checks and the verdict. ``by`` = the leads by month: ``lead`` over the similar shares, ``fund`` over
    the fund after fees, ``year`` over similar shares with the same past year, ``scaled`` with the same money at work;
    and ``held``. ``clean`` = the same without the trades that held a wrong price: check 6 is that checks 1 to 5
    all hold there too, by the same bar."""
    checks = _asked(by, plain, bar)
    checks["no_wrong_prices"] = all(_asked(clean, plain, bar).values())
    return {"checks": checks, "verdict": "TOO FEW" if not _enough(by["held"]) else
            "PASS" if all(checks.values()) else "NOT SHOWN"}


def _line(months: np.ndarray, n: int) -> dict:
    """One lead: a trade's average, its error (how much the months differ), the range two errors either side, and
    the early and the late years, each as a sum over its trades."""
    late, total = _late(), float(months.sum())
    spread = float(months.std(ddof=1) * np.sqrt(len(months)))
    reach = float(config.LENS_TRIAL_RANGE_ERRORS) * spread
    if not n:
        return {k: None for k in ("per_trade", "error", "t", "low", "high", "early", "late")}
    return {"per_trade": total / n, "error": spread / n, "t": total / spread if spread > 0 else None,
            "low": (total - reach) / n, "high": (total + reach) / n,
            "early": float(months[:late].sum()), "late": float(months[late:].sum())}


# ── the answer ───────────────────────────────────────────────────────────────

def _leads(months: dict) -> dict:
    """Every lead that is judged or printed, by month, from what each side made."""
    fund = months["own"] - months["fees"] - months["fund"]
    return {"lead": months["own"] - months["alike"], "fund": fund, "year": months["year_lead"],
            "scaled": months["own"] - months["alike_scaled"], "held": months["held"],
            "worst": months["worst"] - months["alike"],
            "worst_fund": months["worst"] - months["worst_fees"] - months["fund"],
            "fund_pays": fund + months["fund_fees"], "timing": months["timing"]}


def _places_of(exam: Exam) -> dict[str, list[str]]:
    return {"both": list(exam.sheets), **{mk: [mk] for mk in exam.sheets}}


def _by_place(exam: Exam) -> dict[str, dict]:
    """{place: every lead by month, a line per group}. Both places together are the two added up."""
    return {place: _leads({k: sum(_booked(exam, mk)[0][k] for mk in mks) for k in _booked(exam, mks[0])[0]})
            for place, mks in _places_of(exam).items()}


def _without(exam: Exam, odd: dict[str, dict]) -> Exam:
    """The contestants without the trades that held a wrong price (``odd`` = market -> their numbers)."""
    return Exam({mk: s.keep((s.group < exam.n_judged) & ~np.isin(np.arange(len(s.trades)), list(odd[mk])))
                 for mk, s in exam.sheets.items()}, [], exam.n_months, groups=exam.groups, n_judged=exam.n_judged)


def _cell(exam: Exam, g: int, place: str, months: dict) -> dict:
    """One contestant in one place: all that is printed about it but the verdict."""
    who, row = exam.groups[g]
    parts = [(exam.sheets[mk], np.flatnonzero(exam.sheets[mk].group == g), _booked(exam, mk)[1])
             for mk in _places_of(exam)[place]]
    each = {k: np.concatenate([total[k][i] for _s, i, total in parts]) for k in parts[0][2]}
    n = len(each["own"])
    by = {k: x[g] for k, x in months.items()}
    out = {"who": who, "row": row, "place": place, "trades": n, "months_held": int((by["held"] > 0).sum()),
           **{k: _line(x, n) for k, x in by.items() if k != "held"},
           "months": {k: by[k].tolist() for k in ("lead", "fund", "year", "scaled")}}
    out["year_trades"] = int(np.isfinite(each["year_lead"]).sum())      # the ones that have such shares
    out["year"] = _line(by["year"], out["year_trades"])
    if not n:
        return out
    lead, fund = each["own"] - each["alike"], each["own"] - each["fees"] - each["fund"]
    out["by_year"] = _years(parts, lead, fund, by)
    out["without_best"] = _without_best(parts, lead)
    out["money"] = _money(parts, each)
    out["likeness"] = _likeness(each)
    return out


def _judged_cell(exam: Exam, clean: Exam, g: int, place: str, months: dict, without: dict, bar: float) -> dict:
    """``_cell`` with the verdict. ``clean`` and ``without`` = the exam and its months without the trades that held a
    wrong price; ``clean`` in the cell has the figures checks 1 to 5 read there."""
    out = _cell(exam, g, place, months)
    by, again = ({k: x[g] for k, x in leads.items()} for leads in (months, without))
    has_year = np.concatenate([np.isfinite(_booked(clean, mk)[1]["year_lead"][clean.sheets[mk].group == g])
                               for mk in _places_of(exam)[place]])
    n = len(has_year)
    out |= {"bar": bar, **judge(by, again, exam.groups[g][0] == PLAIN, bar), "smallest_seen": None}
    if out["trades"]:
        out["smallest_seen"] = (bar + float(config.LENS_TRIAL_CATCH_ERRORS)) * out["lead"]["error"]
    out["clean"] = {"left_out": out["trades"] - n, "trades": n,
                    **{k: _line(again[k], n) for k in ("lead", "fund", "scaled")},
                    "year": _line(again["year"], int(has_year.sum()))}
    return out


def _years(parts: list, lead: np.ndarray, fund: np.ndarray, by: dict) -> list[dict]:
    """A line per calendar year: the trades BOUGHT in it with their whole lead, wherever its days fell (a trade's
    average), and what the year's own days added up to (``*_booked``: these add up to the whole)."""
    bought = np.concatenate([s.m.month[s.d[i] + 1] for s, i, _t in parts]) + _first_month()
    booked = np.arange(len(by["lead"])) + _first_month()
    out = []
    for y in range(int(booked[0] // 12), int(booked[-1] // 12) + 1):
        i, k = bought // 12 == y, booked // 12 == y
        out.append({"year": y + 1970, "trades": int(i.sum()),
                    "lead": float(lead[i].mean()) if i.any() else None,
                    "fund": float(fund[i].mean()) if i.any() else None,
                    "lead_booked": float(by["lead"][k].sum()), "fund_booked": float(by["fund"][k].sum())})
    return out


def _first_month() -> int:
    """The test's first month, counted from January 1970."""
    return int(np.datetime64(config.LENS_TRIAL_FROM, "M").astype(np.int64))


def _without_best(parts: list, lead: np.ndarray) -> dict:
    """How much of the lead is left without the five trades that led by most."""
    n = int(config.LENS_TRIAL_BEST_TRADES)
    top = np.argsort(-lead, kind="stable")[:n]
    trades = [s.trades[i] for s, idx, _t in parts for i in idx]
    rest = np.delete(lead, top)
    return {"best": [{**_tag(trades[i]), "lead": float(lead[i])} for i in top],
            "per_trade": float(rest.mean()) if len(rest) else None,
            "share_left": float(rest.sum() / lead.sum()) if lead.sum() > 0 else None}


def _money(parts: list, each: dict) -> dict:
    """How long, how many at once, how much money, and what it made a year. ``dollars`` = the money put in and not
    yet taken out, an average over the sessions of the test (A$ and US$ added one for one). The similar shares are
    charged the trade's own fees; the fund pays none."""
    size = float(config.VIVEK_BOT_POSITION_NOTIONAL)
    at_once = dollars = 0.0
    made = dict.fromkeys(("own", "alike", "fund"), 0.0)
    for s, i, total in parts:
        m = s.m
        sessions, years = len(m.sessions) - m.first, (m.sessions[-1] - m.sessions[m.first] + 1) / 365.25
        at_once += total["days"][i].sum() / sessions
        dollars += size * total["money_days"][i].sum() / sessions
        for side in made:
            made[side] += size * (total[side][i] - (0 if side == "fund" else total["fees"][i])).sum() / years
    return {"days_held": float(each["days"].mean()), "at_once": float(at_once), "dollars": float(dollars),
            "a_year": {side: float(x) for side, x in made.items()},
            "a_year_share": {side: float(x / dollars) for side, x in made.items()}}


def _likeness(each: dict) -> dict:
    """The trades beside their similar shares on the day of the signal: {what: [the trades, their similar shares,
    the similar shares of check 4]}, each an average. Dollars traded are averaged by their size (logs), or a few
    giants would be the whole figure. ``similar_wrong`` = the trades with a wrong price on the other side."""
    def average(x: np.ndarray) -> float | None:
        return float(np.nanmean(x)) if np.isfinite(x).any() else None

    out = {what: [average(each[side + what]) for side in ("", "alike_", "alike_year_")]
           for what in ("jumpy", "dollars", "year")}
    out["dollars"] = [None if x is None else float(np.exp(x)) for x in out["dollars"]]
    return {**out, "similar_wrong": int(each["alike_wrong"].sum())}


def _wrong_prices(s: _Sheet) -> dict[int, list[dict]]:
    """The trades that held a wrong price: {its number: each such day, and how many times the close before it that
    price was}. Any of a day's four prices counts, from the day of the buy to that of the last sale; but not that last
    day when it was sold at the open, for the share was gone by then."""
    m, out = s.m, {}
    last = np.zeros(len(s.d), dtype=np.int64)
    last[s.of] = np.arange(len(s.of))                         # each trade's last sale
    so_far = np.r_[0, np.cumsum(m.bar_times > 0)]
    b0, _ = _bars_at(m, s.own, m.sessions[s.d + 1])
    b1, _ = _bars_at(m, s.own, np.array([t["legs"][-1][0] for t in s.trades], dtype=np.int64))
    end = b1 + ~s.at_open[last]                               # one past the last bar it held
    for i in np.flatnonzero(so_far[end] > so_far[b0]):
        out[int(i)] = [{"day": _iso(m.bar_key[b] % _DAY_SPAN), "times": float(m.bar_times[b])}
                       for b in range(int(b0[i]), int(end[i])) if m.bar_times[b] > 0]
    return out


def mark(exam: Exam, bar: dict | None = None) -> dict:
    """The whole answer as plain numbers. ``cells`` = the twelve verdicts (four contestants, three places),
    ``printed`` = PhaseMap's Watch cards, Momentum's rule B and Ignition on its own floors, marked the same way
    without one. ``wrong_prices`` = the trades that held one, ``left_out`` = those that cannot be compared, and why.

    In a cell every lead is a dict from ``_line``:

        lead        over the similar shares, before fees (both sides pay the same)          checks 1 and 2
        fund        after its fees over the index fund, which pays none                     check 3
        year        over similar shares with about the same past year                       check 4
        scaled      over the similar shares with the same money at work, moving as much     check 5
        worst       lead, with stops filled at the day's low; ``worst_fund`` = fund, likewise
        fund_pays   fund, with the fund paying fees too
        timing      the fund's gain on the days held less its average day on the same money

    Beside them ``trades``, ``year_trades`` (how many had such shares), ``months`` (the judged leads by month),
    ``by_year``, ``without_best``, ``money`` and ``likeness`` (each explained where it is made); ``months_held``, the
    months it held something in; and in the twelve ``bar``, ``checks``, ``verdict``, ``clean`` (check 6: the leads
    without the trades that held a wrong price) and ``smallest_seen``, the smallest true lead a trade that would have
    been caught 8 times in 10.

    ``bar`` = the bar to hold them to, as ``luck_bar`` gives it, when lines of another exam have a say in it; without
    one it is made from the lines marked here."""
    months, odd = _by_place(exam), {mk: _wrong_prices(s) for mk, s in exam.sheets.items()}
    clean = _without(exam, odd)
    without = _by_place(clean)
    judged = [(g, place) for g in range(exam.n_judged) for place in months]
    bar = bar or _bar([(months[place]["lead"][g], months[place]["held"][g]) for g, place in judged],
               np.random.default_rng(int(config.LENS_TRIAL_SEED)))
    first = np.datetime64(config.LENS_TRIAL_FROM, "M")
    return {**bar, "months": [str(first + i) for i in range(exam.n_months)],
            "late_from": _late(),
            "markets": {mk: {"shares": len(s.m.tickers), "sessions": len(s.m.sessions) - s.m.first,
                             "from": _iso(s.m.sessions[s.m.first]), "to": _iso(s.m.sessions[-1])}
                        for mk, s in exam.sheets.items()},
            "cells": [_judged_cell(exam, clean, g, place, months[place], without[place], bar["bar"])
                      for g, place in judged],
            "printed": [_cell(exam, g, place, months[place])
                        for g in range(exam.n_judged, len(exam.groups)) for place in months],
            "wrong_prices": [{**_tag(s.trades[i]), "moves": moves}
                             for mk, s in exam.sheets.items() for i, moves in odd[mk].items()],
            "left_out": exam.left_out}


def per_trade(exam: Exam) -> dict:
    """One line a trade as columns, for a recount: what it, its similar shares and the fund made, and its fees."""
    out: dict[str, list] = {k: [] for k in ("who", "row", "mk", "sym", "bought")}
    for mk, s in exam.sheets.items():
        for t in s.trades:
            for k, v in _tag(t).items():
                out[k].append(v)
        for k, x in {**_booked(exam, mk)[1], "similar": s.alike.n}.items():
            out.setdefault(k, []).extend(None if x != x else x for x in np.asarray(x).tolist())
    return out


# ── one price step charged ───────────────────────────────────────────────────
# 28 Dec 2026, evening (the decision doc, "Specs again, with the price step charged"). REPORT ONLY: nothing here
# is read by ``mark``, by a blind run or by a verdict, and nothing here can pass.

def step_of(price, table) -> np.ndarray:
    """One price step at each price. ``table`` = ((under this price, the step), ..., (None, the step from there up)),
    lowest first: a price at a line exactly is in the band that starts there (10c is no longer "under 10c")."""
    price = np.asarray(price, dtype=float)
    out = np.full(price.shape, float(table[-1][1]))
    for below, step in reversed(table[:-1]):
        out = np.where(price < float(below), float(step), out)
    return out


def paid_up(price, table) -> np.ndarray:
    """What a buy at ``price`` is paid: one step above it."""
    price = np.asarray(price, dtype=float)
    return price + step_of(price, table)


def sold_down(price, table) -> np.ndarray:
    """What a sale at ``price`` gets: one step less. "A sale price is never taken below one step: a share at one step
    is sold at half its price": where one step less would be under one step, it gets half its price. (Both halves of
    that sentence at once: from two steps up, one step less is the larger of the two; under two steps, half is.)"""
    price = np.asarray(price, dtype=float)
    return np.maximum(price - step_of(price, table), float(config.LENS_TRIAL_SMALL_STEP_FLOOR) * price)


def _stored(m: Market, names: np.ndarray, t: np.ndarray, at_open: np.ndarray) -> np.ndarray:
    """The stored price of each share (a line of ``names`` for each session of ``t``) where ``K`` and ``Ko`` read
    theirs: its last close up to that session, or that session's own open where ``at_open`` and it has a bar that
    day. 1 where there is none (the spare column, which counts for nothing)."""
    key = names * _DAY_SPAN + m.sessions[t][:, None]
    i = np.searchsorted(m.bar_key, key, side="right") - 1
    there = (i >= 0) & (m.bar_key[np.maximum(i, 0)] // _DAY_SPAN == names)
    i = np.maximum(i, 0)
    own = there & (m.bar_key[i] == key) & at_open[:, None]
    return np.where(there, np.where(own, m.bar_o[i], m.bar_c[i]), 1.0)


def _alike_paying(s: _Sheet, table, trade: np.ndarray, t: np.ndarray, at_open: np.ndarray | None) -> np.ndarray:
    """``_Alike.worth`` with every similar share bought one step above its own open, so that the same money buys
    fewer of it; and, where ``at_open`` is given (a sale: at the open where True, else at the close), sold one step
    under its own price there. Without ``at_open`` it is only looked at, at that session's close."""
    m, names = s.m, s.alike.names[trade]
    opened = _stored(m, names, (s.d + 1)[trade], np.ones(len(trade), dtype=bool))
    keep = opened / paid_up(opened, table)
    now = m.K[t[:, None], names]
    if at_open is not None:
        now = np.where(at_open[:, None], m.Ko[t[:, None], names], now)
        price = _stored(m, names, t, at_open)
        keep = keep * (sold_down(price, table) / price)
    return (now * s.alike.each[trade] * keep).sum(axis=1)


def step_charged(exam: Exam, line: tuple, ticks: dict) -> dict:
    """One line's trades again with one price step charged against the trade on every fill (the decision doc, "28 Dec
    2026, evening: Specs again, with the price step charged"). ``line`` = (who, row); ``ticks`` = {market: its steps}.
    The same trades on the same days: nothing is added, dropped or moved, and no verdict is given.

    A buy is paid one step above its price, so the same money buys fewer shares (every later worth of the trade is
    less by that much, month ends too); every sale gets one step less than its own price, the last price of a trade
    still open when the prices end as well (``sold_down`` has the floor). The step is read off the stored price of
    the fill itself. Three readings, each a ``_line`` with its months:

        a   the lead over the similar shares with only the line charged
        b   the same with each similar share also bought one step up and sold one step down, at its own prices
        c   the line after its fees (as before) and the step, over the index fund, which is charged nothing

    ``before`` and ``before_fund`` = the two leads with nothing charged, as the answer has them. ``cost`` = what the
    step took off a trade, as a share of the money put in; ``steps_to_zero`` = the lead before the charge divided by
    the average cost: how many steps a side would take reading a to zero. ``each`` = a line a trade, for a recount."""
    g = exam.groups.index(tuple(line))
    months = {k: np.zeros(exam.n_months) for k in ("own", "alike", "fees", "fund", "paid", "alike_paid")}
    each: dict = {k: [] for k in ("sym", "bought", "px", "own", "alike", "fees", "fund", "paid", "alike_paid")}
    fills = {"buys": 0, "sales": 0, "floored": 0, "by_step": {}}
    for mk, whole in exam.sheets.items():
        if mk not in ticks:
            raise ValueError(f"{mk}: no price steps are known for this market")
        table, mine = ticks[mk], whole.group == g
        s, (by_month, total) = whole.keep(mine), _booked(exam, mk)
        for k in ("own", "alike", "fees", "fund"):
            months[k] += by_month[k][g]
            each[k] += total[k][mine].tolist()
        m, e = s.m, s.d + 1
        trade, session = s.ends[:2]
        px = np.array([t["px"] for t in s.trades], dtype=float)
        price = np.array([leg[2] for t in s.trades for leg in t["legs"]], dtype=float)
        keep, got = px / paid_up(px, table), sold_down(price, table)
        own = m.K[session, s.own[trade]] / m.Ko[e, s.own][trade] * keep[trade]
        sold = s.worth * keep[s.of] * (got / price)
        months["paid"] += _by_month(s, own, sold, exam.n_months)[g]
        each["paid"] += (np.bincount(s.of, s.part * sold, len(e)) - 1.0).tolist()
        alike = _alike_paying(s, table, s.of, s.x, s.at_open)
        months["alike_paid"] += _by_month(s, _alike_paying(s, table, trade, session, None), alike, exam.n_months)[g]
        each["alike_paid"] += (np.bincount(s.of, s.part * alike, len(e)) - 1.0).tolist()
        each["sym"] += [t["sym"] for t in s.trades]
        each["bought"] += [_iso(t["day"]) for t in s.trades]
        each["px"] += px.tolist()
        fills["buys"] += len(px)
        fills["sales"] += len(price)
        fills["floored"] += int((got > price - step_of(price, table)).sum())
        for step, n in zip(*np.unique(np.r_[step_of(px, table), step_of(price, table)], return_counts=True)):
            fills["by_step"][f"{float(step):g}"] = fills["by_step"].get(f"{float(step):g}", 0) + int(n)
    n = len(each["sym"])
    cost = np.array(each["own"]) - np.array(each["paid"])
    alike_cost = np.array(each["alike"]) - np.array(each["alike_paid"])
    series = {"before": months["own"] - months["alike"], "before_fund": months["own"] - months["fees"] - months["fund"],
              "a": months["paid"] - months["alike"], "b": months["paid"] - months["alike_paid"],
              "c": months["paid"] - months["fees"] - months["fund"]}
    out = {"line": list(line), "trades": n, "ticks": {mk: [list(band) for band in table] for mk, table in ticks.items()},
           "floor": float(config.LENS_TRIAL_SMALL_STEP_FLOOR), "fills": fills,
           **{k: {**_line(x, n), "months": x.tolist()} for k, x in series.items()},
           "cost": None, "alike_cost": None, "steps_to_zero": None, "each": {**each, "cost": cost.tolist()}}
    if n:
        q = np.quantile(cost, [0.25, 0.5, 0.75])
        out["cost"] = {"average": float(cost.mean()), "middle": float(q[1]), "quarter": float(q[0]),
                       "three_quarters": float(q[2])}
        out["alike_cost"] = {"average": float(alike_cost.mean()), "middle": float(np.median(alike_cost))}
        if cost.mean() > 0:
            out["steps_to_zero"] = float(out["before"]["per_trade"] / cost.mean())
    return out


# ── contestants that pick blindly ────────────────────────────────────────────

def blind_leads(exam: Exam, rng: np.random.Generator, near: bool = False) -> tuple[dict, dict]:
    """Every judged trade with its own days and portions but another name, drawn at random from the shares its similar
    shares came from (``near``: from its similar shares themselves), against similar shares of its own. A part that was
    sold inside a day is sold at its close. ({market: the lead by month}, {market: trades held}, a line per group.)"""
    months, held = {}, {}
    for mk in exam.sheets:
        s = exam.judged(mk)
        m, own, luck = s.m, np.empty(len(s.d), dtype=np.int64), rng.random(len(s.d))
        if near:
            own = s.alike.names[np.arange(len(s.d)), (luck * s.alike.n).astype(np.int64)]
        for lines in [] if near else _same_day(s.rows, s.d):
            names = m.compared(list(m.could_buy)[s.rows[lines[0]]], int(s.d[lines[0]]))[0]
            at = np.minimum(np.searchsorted(names, s.own[lines]), len(names) - 1)
            listed = names[at] == s.own[lines]
            pick = (luck[lines] * (len(names) - listed)).astype(np.int64)
            own[lines] = names[pick + (listed & (pick >= at))]                                # anyone but itself
        worth = np.where(s.at_open, m.Ko[s.x, own[s.of]], m.K[s.x, own[s.of]]) / m.Ko[s.d + 1, own][s.of]
        blind = replace(s, own=own, worth=worth, worst=worth, alike=_similar(m, s.rows, s.d, own, never=s.own if near else None))
        made = _book(blind, exam.n_months, everything=False)[0]
        months[mk], held[mk] = made["own"] - made["alike"], made["held"]
    return months, held


def blind_run(exam: Exam, k: int) -> dict:
    """Run ``k`` of the blind contestants: every judged trade keeps its days and its portions but gets a name drawn
    at random from the shares its similar shares came from (``blind_leads``).

    Marked on check 1 alone, by the bar of its own months: the other checks only make a pass harder, so a wrong
    marking could hide behind them. Too few to judge is too few here as well. The same ``k`` gives the same run,
    whoever runs it.

    A contestant judged in more than one row (the two halves of the lower bar) has a line for each: its cells and
    its passes then say which row, as a third word. One judged in its "judged" row alone says nothing more."""
    rng = np.random.default_rng([int(config.LENS_TRIAL_SEED), int(k)])
    months, held = blind_leads(exam, rng)
    judged = [(exam.groups[g], place, sum(months[mk][g] for mk in mks), sum(held[mk][g] for mk in mks))
              for g in range(exam.n_judged) for place, mks in _places_of(exam).items()]
    bar = _bar([line[2:] for line in judged], rng)
    cells = []
    for (who, row), place, lead, months_held in judged:
        t = float(_errors(lead))
        cells.append({"who": who, "place": place, **({} if row == "judged" else {"row": row}),
                      "lead": float(lead.sum()), "t": t if t == t else None,
                      "pass": bool(_enough(months_held)) and beats_luck(lead, bar["bar"])})
    return {"k": int(k), **bar, "passes": [[c["who"], c["place"], *([c["row"]] if "row" in c else [])]
                                           for c in cells if c["pass"]], "cells": cells}


def blind_verdict(runs: list[dict]) -> dict:
    """Is the marking itself fair? More than 5 of the 40 blind runs passing anywhere means it is not, and then no
    answer counts. Fewer runs than that say nothing yet, so ``ok`` is False for them too.

    ``errors_mean`` and ``errors_spread`` are the average and the spread of the blind leads, each lead counted in
    its own errors: about 0 and about 1 when nothing leans. ``leans`` has the same for each of the twelve."""
    passed = sum(1 for r in runs if r["passes"])
    asked, most = int(config.LENS_TRIAL_BLIND_RUNS), int(config.LENS_TRIAL_BLIND_MAX_PASSES)
    by: dict = {}
    for c in (c for r in runs for c in r["cells"] if c["t"] is not None):
        by.setdefault((c["who"], c["place"], c.get("row", "judged")), []).append(c["t"])
    every = [t for ts in by.values() for t in ts]
    lean = lambda ts: {"errors_mean": float(np.mean(ts)) if ts else None,
                       "errors_spread": float(np.std(ts, ddof=1)) if len(ts) > 1 else None}
    return {"runs": len(runs), "asked": asked, "passed": passed, "most": most,
            "ok": len({r["k"] for r in runs}) >= asked and passed <= most, **lean(every),
            "leans": [{"who": who, "place": place, **({} if row == "judged" else {"row": row}), "runs": len(ts),
                       **lean(ts)} for (who, place, row), ts in by.items()]}
