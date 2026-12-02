"""The day a position's time stop falls due -- standard library only.

This is the ONE Python definition (journal.js timeStopOf is the browser's).
It lives apart from vivek_journal because scripts/morning_plays.py imports it,
and the digest job (morning_plays.yml) runs on a bare Python with no packages
installed. On 3 Nov 2026 the digest imported it through vivek_journal, whose
imports reach numpy, and the ASX slot crashed with ModuleNotFoundError before
it posted. Keep this file to the standard library:
tests/test_bare_python_jobs.py walks every bare-runner script's imports.
vivek_journal re-exports the name, so `vivek_journal.time_stop_due` still
resolves.
"""
from __future__ import annotations

import datetime as dt


def _holidays_of(market, holidays) -> frozenset:
    """The ISO dates a stock market is shut on, for the roll below. `holidays`
    is a {market: {iso: name}} table (as config.MARKET_HOLIDAYS / bot_rules.json
    `market_holidays`); None reads config -- and only when
    VIVEK_BOT_HOLIDAY_GATE is on (audit B4, 2026-12-02; hc4-3 candidate): off,
    no holiday is modelled, exactly as before. scanner.config is stdlib-only
    (scripts/decision_pack.py and the digest already import it bare)."""
    if holidays is None:
        try:
            from scanner import config
        except ImportError:                        # pragma: no cover - always importable
            return frozenset()
        # A DIRECT read, never getattr with a default: a renamed or missing
        # flag must raise here, not quietly switch the holiday roll off.
        if not config.VIVEK_BOT_HOLIDAY_GATE:
            return frozenset()
        holidays = config.MARKET_HOLIDAYS
    return frozenset((holidays or {}).get(market) or ())


def time_stop_due(pos: dict, max_hold: int, holidays: dict | None = None) -> dt.date | None:
    """The day a position's pre-TP1 time stop falls due, as the engine applies
    it (vivek_run.run_market): the first in-session run whose market date is
    MORE than `max_hold` calendar days after entry -- day max_hold + 1 -- and
    on a stock market the Monday when that day is a weekend. With
    config.VIVEK_BOT_HOLIDAY_GATE on, market_open() is False on a
    MARKET_HOLIDAYS date too, so the day also rolls off a holiday (and any
    weekend after it); off, holidays are not modelled ("on or after").
    journal.js timeStopOf is the browser's copy. None past TP1 (a runner is
    exempt), with the rule off, or no entry date. Display only: nothing
    decides on it."""
    if not max_hold > 0 or pos.get("tp1_hit"):
        return None
    try:
        due = dt.date.fromisoformat(str(pos.get("entry_date") or "")[:10]) + dt.timedelta(days=max_hold + 1)
    except ValueError:
        return None
    if pos.get("market") != "crypto" and due.weekday() >= 5:
        due += dt.timedelta(days=7 - due.weekday())
    if pos.get("market") != "crypto":
        shut = _holidays_of(pos.get("market"), holidays)
        while shut and (due.weekday() >= 5 or due.isoformat() in shut):
            due += dt.timedelta(days=1)
    return due
