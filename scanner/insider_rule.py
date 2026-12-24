"""The insider rule, as its exam has it (24 Dec 2026): forms and prices in, signals and trades out.
SIMULATION ONLY: nothing that trades, grades or publishes may import it, and it needs no network, no clock and
no file.

When at least two officers or directors of a US company have reported buying its shares within about a week, and
together they paid US$100,000 or more, its share is bought at the next open and sold after 21 daily prices.

The law is the pass mark in docs/DECISIONS_2026-10-14.md, "24 Dec 2026: the insider rule takes the same exam". The
numbers in brackets below are the points of its small print; the settings are ``config.INSIDER_TRIAL_*``. Point 1 is
already met by every form handed in, and so is point 2 but for the price (scripts/sec_data_check.py, purchase_list).

    forms, left = counted_forms(doc["forms"], shares)      which lines and forms count (2, 3)
    found = signals(forms, sessions)                       who signals, and when (4 to 7)
    trades, fates = trades_of(found, listed, sessions, on_list)      on one list: which share, bought and sold (8, 9)

How a share is bought, held and sold is the exam of 23 December's own code (scanner/lens_trial_rules.py).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from . import config
from . import lens_trial_rules as rules

WHO = "insiders"
#: Another holding time, by the row it is printed in.
HOLDS = {f"hold_{n}": int(n) for n in config.INSIDER_TRIAL_OTHER_HOLDS}
STOP_ROW = f"stop_{config.VIVEK_BOT_MAX_STOP_PCT:g}"
#: Who sits the exam: the judged row first, then the ones that are only printed.
GROUPS = tuple((WHO, row) for row in ("judged", *HOLDS, STOP_ROW))
MARKET = "nasdaq"               # floors, fees and slippage of both lists are the bot's NASDAQ ones

_NOISE = 1e-9                   # 3.60 is 20% above 3.00, whatever the last binary digit says


@dataclass
class Share:
    """One share of the long list."""
    bars: rules.Bars
    cik: int | None             # the company it belongs to, None when the SEC's ticker file does not say
    seen: np.ndarray            # per bar: the close people saw that day, NaN where nobody can tell


@dataclass
class Form:
    """A form with at least one line that counts."""
    cik: int
    day: int                    # the filing day
    accession: str
    filers: frozenset
    dollars: Fraction           # what its counting lines paid, to the last digit


@dataclass
class Found:
    """One signal of one company."""
    cik: int
    session: int                # its place among the sessions ...
    day: int                    # ... and that session's day
    paid: list                  # what each buyer paid, the most first

    @property
    def buyers(self) -> int:
        return len(self.paid)

    @property
    def dollars(self) -> float:
        return float(sum(self.paid))


def day_of(iso: str) -> int:
    """A date as whole days since 1 January 1970."""
    return int(np.datetime64(iso, "D").astype(np.int64))


# ── which lines and forms count (2, 3) ───────────────────────────────────────

def close_seen(share: Share, day: int) -> float:
    """The close people saw on that day, or the last one in the 5 calendar days before it; NaN when there is none."""
    at = int(np.searchsorted(share.bars.day, day, side="right")) - 1
    while at >= 0 and share.bars.day[at] >= day - config.INSIDER_TRIAL_PRICE_DAYS:
        if share.seen[at] > 0:
            return float(share.seen[at])
        at -= 1
    return math.nan


def _paid(number, price) -> Fraction:
    """What a line came to, exactly, from its two numbers as the form prints them."""
    return Fraction(repr(number)) * Fraction(repr(price))


def _fits(price: float, closes: list[float]) -> bool:
    """Is the price no more than 20% away from the close of any share of the company?"""
    return any(abs(price / c - 1) <= config.INSIDER_TRIAL_PRICE_AWAY + _NOISE for c in closes)


def by_company(shares: list[Share]) -> dict[int, list[Share]]:
    """{company: its shares, by ticker}."""
    out: dict = defaultdict(list)
    for s in sorted(shares, key=lambda s: s.bars.ticker):
        if s.cik is not None:
            out[s.cik].append(s)
    return dict(out)


def counted_forms(forms: list, shares: list[Share]) -> tuple[list[Form], dict]:
    """(the forms that count, how many lines and forms were left out at each step). ``forms`` as the lines file has
    them, ``shares`` = the long list.

    A line counts when its price fits the company's close of that day and no EARLIER form that counts has a line that
    counts with the same trade day, number of shares and price. Two equal lines on one form are no copy of each other.
    Each line is counted under the first reason that leaves it out."""
    of = by_company(shares)
    out, left = [], Counter({k: 0 for k in (
        "forms", "lines", "lines_no_company", "lines_no_close", "lines_price_away", "lines_copies", "lines_used",
        "forms_no_company", "forms_no_line_left", "forms_used", "companies", "companies_no_share")})
    before: dict[int, set] = defaultdict(set)
    years: dict[str, Counter] = defaultdict(Counter)          # the lines by the year of the trade, and the trade days of a
    near, far = defaultdict(set), defaultdict(set)            # company whose prices fit or do not: only printed
    companies, strangers = set(), set()
    for cik, filed, accession, filers, lines in sorted(forms, key=lambda f: (f[0], f[1], f[2])):
        left["forms"] += 1
        left["lines"] += len(lines)
        companies.add(cik)
        if cik not in of:
            left["forms_no_company"] += 1
            left["lines_no_company"] += len(lines)
            strangers.add(cik)
            continue
        paid, here = [], set()
        for traded, number, price in lines:
            closes = [c for c in (close_seen(s, day_of(traded)) for s in of[cik]) if c == c]
            line = (traded, float(number), float(price))
            fate = ("lines_no_close" if not closes else "lines_price_away" if not _fits(price, closes) else
                    "lines_copies" if line in before[cik] else "lines_used")
            left[fate] += 1
            years[traded[:4]][fate] += 1
            if closes:
                (far if fate == "lines_price_away" else near)[cik].add(traded)
            if fate == "lines_used":
                paid.append(_paid(number, price))
                here.add(line)
        before[cik] |= here
        if paid:
            out.append(Form(cik, day_of(filed), accession, frozenset(who for who, _ticked in filers), sum(paid)))
        else:
            left["forms_no_line_left"] += 1
    left["forms_used"], left["companies"], left["companies_no_share"] = len(out), len(companies), len(strangers)
    misfits = sorted(of[cik][0].bars.ticker for cik in far
                     if len(first := set(sorted(far[cik] | near[cik])[:3])) == 3 and not first & near[cik])
    return out, {**left, "by_year": {year: dict(n) for year, n in sorted(years.items())}, "misfits": misfits}


# ── who signals, and when (4 to 7) ───────────────────────────────────────────

def buyers(forms: list[Form]) -> list:
    """What each different buyer paid, the most first. Forms that share any filer are one buyer, also through a third
    form; so is one form that several file together."""
    groups: list[tuple[set, list]] = []                       # (the filers, the dollars) of each buyer so far
    for f in forms:
        linked = [g for g in groups if g[0] & f.filers]
        groups = [g for g in groups if not g[0] & f.filers]
        groups.append((set(f.filers).union(*(g[0] for g in linked)), [f.dollars, *(d for g in linked for d in g[1])]))
    return sorted((sum(dollars) for _who, dollars in groups), reverse=True)


def signals(forms: list[Form], sessions: np.ndarray) -> list[Found]:
    """Every signal, by session and then company, the ones outside the dates that count left out.

    A form belongs to the session of its filing day, or to the last one before it. The forms of a session and of the 5
    before it are looked at together, on sessions to which a form belongs. After a signal the company is quiet for 60
    sessions; a signal before 2019 is not counted but keeps the company quiet all the same."""
    at: dict[int, dict[int, list[Form]]] = defaultdict(lambda: defaultdict(list))
    for f in forms:
        session = int(np.searchsorted(sessions, f.day, side="right")) - 1
        if session >= 0:
            at[f.cik][session].append(f)
    first, last = day_of(config.LENS_TRIAL_FROM), day_of(config.INSIDER_TRIAL_TO)
    out = []
    for cik, filed in at.items():
        quiet_to = -1
        for session in sorted(filed):
            if session <= quiet_to:
                continue
            paid = buyers([f for k in range(session - config.INSIDER_TRIAL_BEFORE_SESSIONS, session + 1)
                           for f in filed.get(k, ())])
            if len(paid) < config.INSIDER_TRIAL_BUYERS or sum(paid) < config.INSIDER_TRIAL_USD:
                continue
            quiet_to = session + config.INSIDER_TRIAL_QUIET_SESSIONS
            if first <= sessions[session] <= last:
                out.append(Found(cik, session, int(sessions[session]), paid))
    return sorted(out, key=lambda s: (s.session, s.cik))


def small_seconds(found: list[Found]) -> int:
    """How many signals had fewer than two buyers who paid US$10,000 or more."""
    enough = lambda s: sum(p >= config.INSIDER_TRIAL_SMALL_SECOND_USD for p in s.paid)
    return sum(enough(s) < config.INSIDER_TRIAL_BUYERS for s in found)


# ── which share, bought and sold (8, 9, 14) ──────────────────────────────────

def pick(shares: list[Share], day: int) -> Share | None:
    """The company's share with the most dollars traded a day over its own last 20 prices up to that day's close. One
    with fewer prices is passed over; a tie goes to the first ticker."""
    n, best, most = int(config.LENS_TRIAL_DOLLAR_SESSIONS), None, -1.0
    for s in sorted(shares, key=lambda s: s.bars.ticker):
        end = int(np.searchsorted(s.bars.day, day, side="right"))
        if end >= n:
            dollars = float(np.mean(s.bars.c[end - n: end] * s.bars.v[end - n: end]))
            if dollars > most:
                best, most = s, dollars
    return best


class _Orders:
    """One share the way an order in the market sees it."""

    def __init__(self, b: rules.Bars, sessions: np.ndarray):
        self.b, on = b, np.isin(b.day, sessions)
        self.traded = on & (b.v > 0)
        self.wrong_open, self.in_market = rules.wrong_prices(b)
        self.can_buy = rules.buyable(b)
        # its last price. One from a day the market was shut fills nothing, but it stays one of the share's prices, and a
        # trade still open at the end counts at the last of them; nothing after the last session is read
        self.last = int(np.searchsorted(b.day, sessions[-1], side="right")) - 1

    def bar(self, day: int) -> int:
        """The number of that day's bar, -1 without one."""
        i = int(np.searchsorted(self.b.day, day))
        return i if i < len(self.b.day) and self.b.day[i] == day else -1

    def refused(self, day: int, next_day: int | None, free: int) -> str:
        """Why a signal at this session's close buys nothing at the next open, or "". ``free`` = the day the last
        trade in the share was closed. The words and their order are lens_trial_rules.trades_of's."""
        i = self.bar(day)
        buy = -1 if next_day is None else self.bar(next_day)
        return ("not_buyable" if i < 0 or not self.can_buy[i] else
                "trade_open" if day < free else
                "no_next_session" if next_day is None else
                "no_trade_next_session" if buy < 0 or not self.traded[buy] else
                "wrong_price" if self.wrong_open[buy] else "")

    def trade(self, row: str, cik: int, day: int, next_day: int, hold: int, stop: float | None = None) -> dict:
        """Bought at the open of ``next_day``, sold at the first open after ``hold`` daily prices, or at the stop."""
        buy, b = self.bar(next_day), self.b
        s = rules.Signal(row=row, i=self.bar(day), stop=-math.inf if stop is None else stop, hold=hold)
        legs, worst = rules._sales(self.in_market, self.traded & ~self.wrong_open, buy, self.last, s)
        return {"who": WHO, "row": row, "mk": b.market, "sym": b.ticker, "sig": day, "day": next_day,
                "px": float(b.o[buy]), "stop": stop, "legs": legs, "worst": worst, "cik": cik}


def trades_of(found: list[Found], listed: list[Share], sessions: np.ndarray,
              on_list: set | None = None) -> tuple[list[dict], dict]:
    """(every trade on one list, what became of the signals: {row: [(ticker or None, why not or ""), ...]}, a line per
    signal, in their order). ``listed`` = the shares on that list that have a price, ``sessions`` = the calendar of the long one,
    ``on_list`` = the companies with a share on that list, priced or not: one without a price has fewer than 20.

    The row with a stop holds the judged row's own trades again, so it has no line of its own."""
    of, orders = by_company(listed), {}
    on_list = set(of) | (on_list or set())
    rows = {"judged": int(config.INSIDER_TRIAL_HOLD), **HOLDS}
    trades: list[dict] = []
    fates: dict[str, list] = {row: [] for row in rows}
    free: dict[tuple, int] = {}                               # (row, ticker) -> the day its last trade was closed
    for s in found:
        mine = of.get(s.cik, [])
        share = pick(mine, s.day)
        if share is None:
            for row in rows:
                fates[row].append((None, "few_prices" if s.cik in on_list else "no_share_on_list"))
            continue
        ticker = share.bars.ticker
        if ticker not in orders:
            orders[ticker] = _Orders(share.bars, sessions)
        book = orders[ticker]
        next_day = int(sessions[s.session + 1]) if s.session + 1 < len(sessions) else None
        for row, hold in rows.items():
            why = book.refused(s.day, next_day, free.get((row, ticker), 0))
            fates[row].append((ticker, why))
            if why:
                continue
            t = book.trade(row, s.cik, s.day, next_day, hold)
            free[row, ticker] = t["legs"][-1][0]
            trades.append(t)
            if row == "judged":
                stop = t["px"] * (1 - config.VIVEK_BOT_MAX_STOP_PCT / 100)
                trades.append(book.trade(STOP_ROW, s.cik, s.day, next_day, hold, stop))
    return trades, fates
