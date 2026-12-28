"""The index fund on a sharp dip in an uptrend: part one, 2008 to 2018.
(29 Dec 2026, his "Yes to all"; docs/DECISIONS_2026-10-14.md, "29 Dec 2026: the
wide search, and the three things he said yes to", section D)

PURE: a frame of daily bars in, the trades and the answer out. No clock,
no network, no file. scripts/dip_rule_check.py fetches the bars and writes the
report; nothing else reads this module, and nothing that trades, grades or
publishes may (tests/test_dip_rule.py fences it both ways).

THE RULE (Connors, 2008; the published numbers, fixed, no grid; config.DIP_RULE_*).
A signal is a close above the average of the last 200 closes with Wilder's
2-session RSI under 10 (the house RSI, scanner.indicators.rsi). Buy at the next
session's open. Sell at the open after the first close above the average of the
last 5 closes, or at the open after the 10th session held, whichever comes first.
One position: a close is no signal while one is open. 0.1% a side. A trade still
open at the last bar is closed at the last close and flagged.

THESE YEARS CAN ONLY FAIL THE RULE. How it did from 2008 to 2018 is in print, so
a good figure here proves nothing. The record knows two answers on the rule,
FAILED and NOT FAILED, and so does this module: there is no floor on the number of
trades, because the record has none (a book with no trade at all has no average
above zero, which is FAILED). COULD NOT CHECK is not an answer on the rule: it is
said only when the bars are not the ones asked for, BEFORE an average, an RSI, a
signal or a trade is worked out, so no figure of the rule has been seen and the
one run has not been spent on it. The script adds COULD NOT FETCH when no bars
came.

THE CUT-OFF COMES FIRST. `prepare` drops every bar after config.DIP_RULE_CUT_OFF
(and every bar before DIP_RULE_BARS_FROM) before an average, an RSI or a signal
is worked out, so a later price can change nothing here.

THE OPPONENT is the same trades moved later: every trade bought k sessions later
and sold k sessions later, for k = 1 to 60, each keeping its own length. A moved
trade that runs past the last bar is closed at the last close; one whose buy day
is past the last bar cannot be bought and is not in that book (counted, printed).
P = the share of the 61 books, the real one counted, whose average trade after
costs is at least the real one's. A book whose average cannot be worked out
counts against the rule.

Every comparison is written so that a NaN is "no": `not (x < 10)` is no signal,
`not (x > 0)` is FAILED.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from . import config
from .indicators import rsi, sma

FAILED = "FAILED"
NOT_FAILED = "NOT FAILED"
COULD_NOT_CHECK = "COULD NOT CHECK"
ANSWERS = (FAILED, NOT_FAILED, COULD_NOT_CHECK)
BEGIN, END = "@@BEGIN", "@@END"
LABEL = "DIP RULE CHECK"
COULD_NOT_FETCH = "COULD NOT FETCH"      # the script's own fourth last line: no bars came, nothing was looked at


class Bars(NamedTuple):
    dates: list          # datetime.date, strictly rising
    open: np.ndarray
    close: np.ndarray


class Trade(NamedTuple):
    entry_i: int         # the session bought at the open of
    exit_i: int          # the session sold at the open of; len(bars) when it never came
    sessions: int        # closes held
    entry_date: dt.date
    exit_date: dt.date
    entry_px: float
    exit_px: float
    ret: float           # after costs
    open_at_end: bool    # closed at the last close because the bars ran out


def _day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def prepare(frame, *, first: dt.date, last: dt.date, edge_days: int) -> tuple[Bars | None, str]:
    """The bars the rule may see, or None and why. Bars after `last` go FIRST."""
    if frame is None or not hasattr(frame, "index") or not hasattr(frame, "columns"):
        return None, "no bars"
    if "Open" not in frame.columns or "Close" not in frame.columns:
        return None, "the bars have no Open or no Close"
    try:
        index = pd.DatetimeIndex(pd.to_datetime(frame.index))
        if index.tz is not None:
            index = index.tz_localize(None)
        days = [stamp.date() for stamp in index]
    except Exception:
        return None, "the bars' dates cannot be read"
    keep = [i for i, day in enumerate(days) if first <= day <= last]
    if not keep:
        return None, "no bar between the two days asked for"
    days = [days[i] for i in keep]
    opens = np.asarray(frame["Open"], dtype=float)[keep]
    closes = np.asarray(frame["Close"], dtype=float)[keep]
    if any(not (b > a) for a, b in zip(days, days[1:])):
        return None, "the bars are out of order or one day is there twice"
    for name, values in (("open", opens), ("close", closes)):
        if not all(math.isfinite(v) and v > 0 for v in values):
            return None, f"a bar has no usable {name}"
    if (days[0] - first).days > edge_days:
        return None, f"the bars begin on {days[0].isoformat()}, too late for the averages"
    if (last - days[-1]).days > edge_days:
        return None, f"the bars end on {days[-1].isoformat()}, before the cut-off"
    return Bars(days, opens, closes), ""


def signals(bars: Bars, *, trend: int, rsi_sessions: int, rsi_under: float, from_day: dt.date) -> list[bool]:
    """True where the close is a signal. Warm-up and anything unreadable is False."""
    close = pd.Series(bars.close)
    average = sma(close, trend).to_numpy()
    strength = rsi(close, rsi_sessions).to_numpy()
    out = []
    for i, day in enumerate(bars.dates):
        if day < from_day or not (bars.close[i] > average[i]) or not (strength[i] < rsi_under):
            out.append(False)
        else:
            out.append(True)
    return out


def _trade(bars: Bars, entry_i: int, exit_i: int, cost: float) -> Trade | None:
    """One purchase at the open of entry_i, sold at the open of exit_i. None when
    the buy day is past the last bar; closed at the last close when the sale is."""
    n = len(bars.dates)
    if entry_i > n - 1:
        return None
    if exit_i <= n - 1:
        exit_px, exit_date, open_at_end = float(bars.open[exit_i]), bars.dates[exit_i], False
    else:
        exit_i, exit_px, exit_date, open_at_end = n, float(bars.close[n - 1]), bars.dates[n - 1], True
    entry_px = float(bars.open[entry_i])
    ret = exit_px * (1.0 - cost) / (entry_px * (1.0 + cost)) - 1.0
    return Trade(entry_i, exit_i, exit_i - entry_i, bars.dates[entry_i], exit_date, entry_px, exit_px, ret, open_at_end)


def real_book(bars: Bars, signal: list[bool], *, exit_closes: int, max_sessions: int, cost: float) -> list[Trade]:
    """The rule's own trades, one at a time."""
    n = len(bars.dates)
    average = sma(pd.Series(bars.close), exit_closes).to_numpy()
    trades: list[Trade] = []
    i = 0
    while i < n - 1:                      # a signal at the last close has no next open
        if not signal[i]:
            i += 1
            continue
        entry = i + 1
        j = entry
        while j <= n - 1 and not (bars.close[j] > average[j]) and j < entry + max_sessions - 1:
            j += 1
        trade = _trade(bars, entry, j + 1, cost)
        trades.append(trade)
        i = trade.exit_i                  # flat again at that session's close, not before
    return trades


def moved_book(bars: Bars, trades: list[Trade], k: int, cost: float) -> tuple[list[Trade], int]:
    """The same trades k sessions later, each its own length. (trades, how many could not be bought)."""
    out, dropped = [], 0
    for t in trades:
        moved = _trade(bars, t.entry_i + k, t.exit_i + k, cost)
        if moved is None:
            dropped += 1
        else:
            out.append(moved)
    return out, dropped


def mean(values) -> float:
    values = list(values)
    return math.fsum(values) / len(values) if values else float("nan")


def median(values) -> float:
    values = sorted(values)
    if not values:
        return float("nan")
    half = len(values) // 2
    return values[half] if len(values) % 2 else (values[half - 1] + values[half]) / 2.0


def p_value(real_avg: float, moved_avgs: list[float]) -> float:
    """The share of all the books, the real one counted, that average at least the real one."""
    at_least = 1 + sum(1 for m in moved_avgs if not (m < real_avg))
    return at_least / (1 + len(moved_avgs))


def verdict(avg: float, p: float, *, max_p: float) -> str:
    """The record's two answers and no third: however few the trades, it is one of them."""
    if not (avg > 0) or not (p <= max_p):
        return FAILED
    return NOT_FAILED


def check(frame) -> dict:
    """The whole of part one on a frame of daily bars, at the numbers in config."""
    first, start, last = (_day(config.DIP_RULE_BARS_FROM), _day(config.DIP_RULE_SIGNALS_FROM),
                          _day(config.DIP_RULE_CUT_OFF))
    cost = config.DIP_RULE_COST_SIDE
    out = {"symbol": config.DIP_RULE_SYMBOL, "bars_from": first.isoformat(), "signals_from": start.isoformat(),
           "cut_off": last.isoformat(), "max_p": config.DIP_RULE_MAX_P,
           "moves": config.DIP_RULE_MOVES, "cost_side": cost, "stake": config.DIP_RULE_STAKE_USD}
    bars, why = prepare(frame, first=first, last=last, edge_days=config.DIP_RULE_EDGE_DAYS)
    if bars is None:
        return out | {"answer": COULD_NOT_CHECK, "reason": why, "trades": []}
    n = len(bars.dates)
    signal = signals(bars, trend=config.DIP_RULE_TREND_CLOSES, rsi_sessions=config.DIP_RULE_RSI_SESSIONS,
                     rsi_under=config.DIP_RULE_RSI_UNDER, from_day=start)
    trades = real_book(bars, signal, exit_closes=config.DIP_RULE_EXIT_CLOSES,
                       max_sessions=config.DIP_RULE_MAX_SESSIONS, cost=cost)
    rets = [t.ret for t in trades]
    avg = mean(rets)
    moved_avgs, dropped = [], []
    for k in range(1, config.DIP_RULE_MOVES + 1):
        book, lost = moved_book(bars, trades, k, cost)
        moved_avgs.append(mean(t.ret for t in book))
        dropped.append(lost)
    p = p_value(avg, moved_avgs)
    answer = verdict(avg, p, max_p=config.DIP_RULE_MAX_P)
    reason = ""
    since = next((i for i, day in enumerate(bars.dates) if day >= start), n)
    counted = n - since
    stake = float(config.DIP_RULE_STAKE_USD)
    rule_usd = stake
    for r in rets:
        rule_usd *= 1.0 + r
    held_usd = float("nan")
    if counted > 0:
        held_usd = stake * float(bars.close[-1]) * (1.0 - cost) / (float(bars.open[since]) * (1.0 + cost))
    usable = [m for m in moved_avgs if math.isfinite(m)]
    return out | {
        "answer": answer, "reason": reason,
        "bars": n, "first_bar": bars.dates[0].isoformat(), "last_bar": bars.dates[-1].isoformat(),
        "signal_closes": sum(signal), "n_trades": len(trades), "open_at_end": sum(t.open_at_end for t in trades),
        "avg": avg, "median": median(rets),
        "share_up": (sum(1 for r in rets if r > 0) / len(rets)) if rets else float("nan"),
        "sessions_counted": counted, "sessions_in": sum(t.sessions for t in trades),
        "share_in": (sum(t.sessions for t in trades) / counted) if counted > 0 else float("nan"),
        "rule_usd": rule_usd, "held_usd": held_usd, "held_from": bars.dates[since].isoformat() if counted > 0 else None,
        "p": p, "books_at_least": 1 + sum(1 for m in moved_avgs if not (m < avg)),
        "moved_avgs": moved_avgs, "moved_min": min(usable) if usable else float("nan"),
        "moved_median": median(usable), "moved_max": max(usable) if usable else float("nan"),
        "moved_unreadable": len(moved_avgs) - len(usable), "moved_dropped": dropped,
        "trades": [{"entry": t.entry_date.isoformat(), "exit": t.exit_date.isoformat(), "sessions": t.sessions,
                    "entry_px": t.entry_px, "exit_px": t.exit_px, "ret": t.ret, "open_at_end": t.open_at_end}
                   for t in trades],
    }


def _pct(x: float, places: int = 3) -> str:
    return f"{100.0 * x:+.{places}f}%" if isinstance(x, float) and math.isfinite(x) else "n/a"


def _usd(x: float) -> str:
    return f"US${x:,.0f}" if isinstance(x, float) and math.isfinite(x) else "n/a"


def last_line(answer: str, reason: str = "") -> str:
    return f"{LABEL}: {answer}" + (f" ({reason})" if reason else "")


def trade_lines(result: dict) -> list[str]:
    """Every trade, one a line, for a second copy to be laid beside."""
    lines = [BEGIN, "entry,exit,sessions,return"]
    for t in result.get("trades", []):
        lines.append(f"{t['entry']},{t['exit']},{t['sessions']},{t['ret']:+.6f}" + (",open" if t["open_at_end"] else ""))
    return lines + [END]


def render(result: dict) -> str:
    """The report: markdown that also reads as plain text in a log. Its last line is the answer."""
    r = result
    answer = r["answer"]
    lines = [
        "# Index dip rule, part one: " + r["symbol"] + ", " + r["signals_from"][:4] + " to " + r["cut_off"][:4],
        "",
        "These years are in print and can only fail the rule: a good figure here proves nothing.",
        "Report only. No trade rule, grade, gate, page or book row reads any of this.",
        "",
        f"- Bars: daily, adjusted for dividends, from {r['bars_from']}; every bar after {r['cut_off']} was cut off "
        "before anything was worked out.",
    ]
    if "n_trades" not in r:
        lines += ["", f"**{answer}**: {r['reason']}.",
                  "Nothing of the rule was worked out, so no figure of it has been seen.", ""]
    else:
        lines += [
            f"- Bars used: {r['bars']} ({r['first_bar']} to {r['last_bar']}); signals from {r['signals_from']}.",
            "",
            "## The answer",
            "",
        ]
        if answer == FAILED:
            lines += [f"**FAILED.** The average trade after costs is {_pct(r['avg'])} and P is {r['p']:.3f} "
                      f"(it fails when the average is not above zero or P is over {r['max_p']}).",
                      "The rule is dropped, and not tried again with other numbers or on another fund."]
        else:
            lines += [f"**NOT FAILED.** The average trade after costs is {_pct(r['avg'])} and P is {r['p']:.3f} "
                      f"(it fails when the average is not above zero or P is over {r['max_p']}).",
                      "That starts part two, forward on paper from 1 Jan 2027, and says nothing else."]
        lines += [
            "",
            "## Judged",
            "",
            f"- Average trade after costs ({_pct(r['cost_side'], 1).lstrip('+')} a side): {_pct(r['avg'])}",
            f"- P: {r['p']:.3f} ({r['books_at_least']} of the {1 + len(r['moved_avgs'])} books, the real one counted, "
            "average at least what the real one does)",
            "",
            "## Printed beside, never judged",
            "",
            f"- Trades: {r['n_trades']}" + (f" ({r['open_at_end']} still open at the cut-off, closed at the last close)"
                                           if r["open_at_end"] else ""),
            f"- Median trade after costs: {_pct(r['median'])}",
            f"- Trades above zero: {_pct(r['share_up'], 1).lstrip('+')}",
            f"- Sessions in the market: {_pct(r['share_in'], 1).lstrip('+')} "
            f"({r['sessions_in']} of {r['sessions_counted']} from {r['signals_from']})",
            f"- {_usd(float(r['stake']))} in the rule, every trade with all of it: {_usd(r['rule_usd'])} at the cut-off",
            f"- {_usd(float(r['stake']))} in {r['symbol']} bought at the open of {r['held_from']} and held to the "
            f"cut-off, the same cost a side: {_usd(r['held_usd'])}",
            f"- The {len(r['moved_avgs'])} moved books' averages: lowest {_pct(r['moved_min'])}, "
            f"median {_pct(r['moved_median'])}, highest {_pct(r['moved_max'])}",
            f"- Moved trades whose buy day fell after the last bar (not in their book): {sum(r['moved_dropped'])} "
            f"in all, {max(r['moved_dropped']) if r['moved_dropped'] else 0} at most in one book"
            + (f"; {r['moved_unreadable']} books had no trade at all and count against the rule"
               if r["moved_unreadable"] else ""),
            "",
            "The rule sits in cash most days and is expected to end behind the fund in dollars. It is never",
            "worded as beating the fund.",
            "",
        ]
    lines += ["## Every trade (entry, exit, sessions held, return after costs)", "", "```", *trade_lines(r), "```", "",
              last_line(answer, r.get("reason", ""))]
    return "\n".join(lines) + "\n"
