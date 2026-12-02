"""Exchange session calendar -- standard library only (owner ruling 2026-12-02).

ONE place that answers "when does `market` close on `day`, and when is that
day's bar final in the free feed", from three config tables:
VIVEK_JOURNAL_SESSION (the normal bell), MARKET_HOLIDAYS (full-day closures)
and MARKET_EARLY_CLOSES (scheduled early closes), plus BAR_FINAL_BUFFER_MIN.

Pure calendar: no flag is read here. Callers decide under their own flags
(scan._bar_is_forming under VIVEK_FORMING_UNTIL_BAR_FINAL,
vivek_journal.market_open and vivek_run's holiday carry under
VIVEK_BOT_HOLIDAY_GATE). Every answer is market-LOCAL (hour, minute) for the
market's own calendar date, so DST on either side needs no handling.

Keep this file to the standard library: scanner.config is stdlib-only and is
imported lazily, the same way scanner/time_stop.py does, so a bare-Python job
may import this module (tests/test_bare_python_jobs.py).
"""
from __future__ import annotations

import datetime as dt


def _config():
    from scanner import config
    return config


def _iso(day) -> str:
    if isinstance(day, dt.datetime):
        return day.date().isoformat()
    if isinstance(day, dt.date):
        return day.isoformat()
    return str(day)[:10]


def _weekday(day) -> int:
    return dt.date.fromisoformat(_iso(day)).weekday()


def _hm(text: str) -> tuple[int, int]:
    h, m = str(text).split(":")
    return int(h), int(m)


def is_holiday(market: str, day) -> bool:
    """`day` (date, datetime or ISO string, market-local) is a full-day closure
    of `market` in config.MARKET_HOLIDAYS."""
    return _iso(day) in ((_config().MARKET_HOLIDAYS or {}).get(market) or {})


def early_close(market: str, day) -> tuple[int, int] | None:
    """The scheduled early close (hour, minute) of `market` on `day`, or None
    on a normal day (config.MARKET_EARLY_CLOSES)."""
    text = ((_config().MARKET_EARLY_CLOSES or {}).get(market) or {}).get(_iso(day))
    return _hm(text) if text else None


def session_close(market: str, day) -> tuple[int, int] | None:
    """The scheduled close (hour, minute, market-local) of `market` on `day`:
    the early close when MARKET_EARLY_CLOSES lists the day, else the normal
    bell (VIVEK_JOURNAL_SESSION). None when the market does not trade that day
    (a weekend or a MARKET_HOLIDAYS date) and for a 24/7 market (crypto)."""
    sess = (_config().VIVEK_JOURNAL_SESSION or {}).get(market)
    if not sess:
        return None
    if _weekday(day) >= 5 or is_holiday(market, day):
        return None
    return early_close(market, day) or (int(sess[2]), int(sess[3]))


def bar_final(market: str, day) -> tuple[int, int] | None:
    """When `day`'s daily bar is final in the free feed (hour, minute,
    market-local): the scheduled close + BAR_FINAL_BUFFER_MIN (the "early"
    buffer on an early-close day). None when session_close is None. On a
    normal day this equals config.BAR_FINAL (pinned)."""
    close = session_close(market, day)
    if close is None:
        return None
    buffers = (_config().BAR_FINAL_BUFFER_MIN or {}).get(market) or {}
    kind = "early" if early_close(market, day) else "normal"
    total = close[0] * 60 + close[1] + int(buffers.get(kind) or 0)
    return total // 60, total % 60
