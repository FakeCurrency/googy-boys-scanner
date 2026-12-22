"""The day a position's time stop falls due -- standard library only.

This is the ONE definition repo code imports (journal.js timeStopOf is the
browser's; the check-in skill's script, which imports nothing from the repo,
holds a copy pinned to this one by tests/test_vivek5_checkin.py).
It lives apart from vivek_journal because scripts/morning_plays.py imports it,
and the digest job (morning_plays.yml) runs on a bare Python with no packages
installed. On 3 Nov 2026 the digest imported it through vivek_journal, whose
imports reach numpy, and the ASX slot crashed with ModuleNotFoundError before
it posted. Keep this file to the standard library:
tests/test_bare_python_jobs.py walks every bare-runner script's imports.
vivek_journal re-exports the name, so `vivek_journal.time_stop_due` still
resolves.

SHUT DAYS (owner, 2026-12-22: "stop the bot trading on days the market's
shut"). `no_session` below is the ONE definition of a day a stock market has
no session at all -- a weekend, or a full-day closure in
config.MARKET_HOLIDAYS. The engine's session gate
(vivek_journal.market_open) reads it, so on such a day the bot opens nothing,
books no stop, target or trail and fires no time stop; and `time_stop_due`
rolls past the same days, so the day the journal counts to is one the engine
can act on. scanner.config is standard library only as well (it imports
dataclasses and nothing else), so the bare runners still load this file.
"""
from __future__ import annotations

import datetime as dt

from . import config


def no_session(market: str | None, day: dt.date) -> bool:
    """True when `market` has no session at all on `day` (a date in the
    market's own calendar): a weekend, or a full-day exchange closure listed
    in config.MARKET_HOLIDAYS. Crypto trades every day. A half day (an early
    close) is a session and is not in the table."""
    if market == "crypto":
        return False
    return day.weekday() >= 5 or day.isoformat() in (config.MARKET_HOLIDAYS.get(market) or {})


def _run_day(day: dt.date, market: str | None) -> dt.date:
    """`day`, or the first day after it the market has a session."""
    while no_session(market, day):
        day += dt.timedelta(days=1)
    return day


def time_stop_due(pos: dict, max_hold: int) -> dt.date | None:
    """The day a position's pre-TP1 time stop falls due, as the engine applies
    it (vivek_run.run_market): the first in-session run whose market date is
    MORE than `max_hold` calendar days after entry -- day max_hold + 1 -- and
    on a stock market the next session day when that day is a weekend or a
    listed exchange holiday (`no_session`). journal.js timeStopOf is the
    browser's copy. None past TP1 (a runner is exempt), with the rule off, or
    no entry date. Display only: nothing decides on it (the engine's own gate
    is market_open, which reads the same `no_session`)."""
    if not max_hold > 0 or pos.get("tp1_hit"):
        return None
    try:
        due = dt.date.fromisoformat(str(pos.get("entry_date") or "")[:10]) + dt.timedelta(days=max_hold + 1)
    except ValueError:
        return None
    return _run_day(due, pos.get("market"))


def next_slot_day(pos: dict, max_hold: int, today: dt.date) -> dt.date | None:
    """The next day this position's time stop can close it: `time_stop_due`,
    or the next run day from `today` when that day has gone by and the row is
    still open (no scan ran that day, or the row had no price). Display only."""
    due = time_stop_due(pos, max_hold)
    if due is None:
        return None
    return _run_day(max(due, today), pos.get("market"))
