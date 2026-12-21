"""config.MARKET_HOLIDAYS -- the full-day exchange closures (NEXT100 #4).

A TRADE GATE since 2026-12-22 (owner: "stop the bot trading on days the
market's shut"): the bot's session gate reads this table through
scanner.time_stop.no_session, so on a listed day it books nothing
(tests/test_shut_days.py), and scripts/decision_pack.py lists the time stops a
closure moved and audits what the book dated on one. PhaseMap's nightly
carries its last scan over one and the Discord digest names the shut day, both
through the same no_session. Its shape and its certain dates:

  * a dated table per stock market, every key an ISO date on or after
    2026-09-01, a weekday, with a short comment; every market listed to the
    Christmas closures of the same year (the table's end is READ OFF the
    table, so adding a year is ONE edit, in scanner/config.py, and none
    here);
  * no crypto entry (crypto never closes) and no early-close day;
  * the dates nobody can dispute are in it (Labor Day 7 Sep, Thanksgiving
    26 Nov, Christmas on both markets, the ASX's Boxing Day substitute);
  * every listed date is one the exchange's own closure RULES give for the
    table's window, and every date the rules give is listed -- so a date
    dropped, mistyped or invented when next year's closures are typed in
    turns this file red and names the date. No clock: the window is read off
    the table.
"""
from __future__ import annotations

import datetime as dt

from scanner import config

START = "2026-09-01"                  # the first day the table answers for


def test_the_table_is_a_dated_closure_list_per_stock_market():
    assert set(config.MARKET_HOLIDAYS) == {"asx", "nasdaq"}, "crypto never closes; no other market is traded"
    for market, days in config.MARKET_HOLIDAYS.items():
        assert days, market
        for day, why in days.items():
            d = dt.date.fromisoformat(day)                       # a real ISO date
            assert d.isoformat() == day
            assert day >= START, (market, day)
            assert d.weekday() < 5, (market, day, "a weekend is never a closure to list")
            assert isinstance(why, str) and why.strip() and why.isascii(), (market, day)
        assert list(days) == sorted(days), f"{market}: keep the table in date order"


def test_every_market_is_listed_to_the_end_of_the_same_year():
    """Nothing here names the table's last year: extending it is the one edit
    the watchdog's holiday_table alarm asks for (scanner/config.py). What IS
    held is that a year arrives whole and for both markets -- each market's
    last listed closure is its Christmas or Boxing Day closure of the same
    year -- so a year is never added for one market only or half-typed, and
    the alarm (WATCHDOG_HOLIDAY_TABLE_MIN_DAYS before a market's last closure)
    always lands in November."""
    last = {market: max(days) for market, days in config.MARKET_HOLIDAYS.items()}
    assert len({day[:4] for day in last.values()}) == 1, \
        f"extend both markets to the same year together: {last}"
    for market, day in last.items():
        assert day[5:] >= "12-24", (market, day, "a listed year ends with its Christmas closures")
    assert all(day[:4] >= "2027" for day in last.values()), last     # it never shrinks


def test_the_certain_dates_are_listed():
    nasdaq, asx = config.MARKET_HOLIDAYS["nasdaq"], config.MARKET_HOLIDAYS["asx"]
    assert nasdaq["2026-09-07"].startswith("Labor Day")
    assert nasdaq["2026-11-26"].startswith("Thanksgiving")
    assert "2026-12-25" in nasdaq and "2026-12-25" in asx
    assert asx["2026-12-28"].startswith("Boxing Day")             # 26 Dec 2026 is a Saturday
    assert nasdaq["2027-12-24"].startswith("Christmas")          # 25 Dec 2027 is a Saturday


def test_early_closes_and_open_days_are_not_closures():
    nasdaq, asx = config.MARKET_HOLIDAYS["nasdaq"], config.MARKET_HOLIDAYS["asx"]
    for day in ("2026-11-27", "2026-12-24", "2027-11-26"):       # US 1 pm closes
        assert day not in nasdaq, day
    for day in ("2026-12-24", "2026-12-31", "2027-12-24", "2027-12-31",   # ASX early closes
                "2026-09-07", "2026-11-26",                             # US holidays, ASX open
                "2027-04-26"):                                          # listed as a trading day
        assert day not in asx, day


# -- the table against the exchanges' own rules ---------------------------------
#
# The table is typed by hand once a year (the watchdog's holiday_table alarm
# asks for it). The functions below DERIVE each market's full-day closures for
# a year from the exchange's standing rules, so the typed dates are checked
# against something other than themselves. A one-off closure no rule gives (a
# day of mourning, a storm) goes in EXTRA with its reason; a day a rule gives
# on which the exchange has said it WILL trade goes in OPEN_ANYWAY. If an
# exchange changes a rule, change the rule here in the same commit.

EXTRA: dict[tuple[str, str], str] = {}         # {(market, "YYYY-MM-DD"): "why it is shut"}
OPEN_ANYWAY: dict[tuple[str, str], str] = {}   # {(market, "YYYY-MM-DD"): "why it trades"}


def _easter(y: int) -> dt.date:
    """Easter Sunday (Gregorian; the anonymous algorithm)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e, f = b // 4, b % 4, (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    return dt.date(y, (h + m - 7 * n + 114) // 31, (h + m - 7 * n + 114) % 31 + 1)


def _nth(y: int, month: int, weekday: int, n: int) -> dt.date:
    """The n-th `weekday` (Mon=0) of a month; n = -1 is the last one."""
    if n > 0:
        first = dt.date(y, month, 1)
        return first + dt.timedelta(days=(weekday - first.weekday()) % 7, weeks=n - 1)
    last = dt.date(y + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def _us_observed(d: dt.date) -> dt.date:
    """A Saturday holiday is kept on the Friday, a Sunday one on the Monday."""
    return d - dt.timedelta(days=1) if d.weekday() == 5 else d + dt.timedelta(days=1) if d.weekday() == 6 else d


def _nasdaq_closures(y: int) -> set[dt.date]:
    days = {_nth(y, 1, 0, 3),                           # Martin Luther King Jr. Day
            _nth(y, 2, 0, 3),                           # Washington's Birthday
            _easter(y) - dt.timedelta(days=2),          # Good Friday
            _nth(y, 5, 0, -1),                          # Memorial Day
            _us_observed(dt.date(y, 6, 19)),            # Juneteenth
            _us_observed(dt.date(y, 7, 4)),             # Independence Day
            _nth(y, 9, 0, 1),                           # Labor Day
            _nth(y, 11, 3, 4),                          # Thanksgiving Day
            _us_observed(dt.date(y, 12, 25))}           # Christmas Day
    new_year = dt.date(y, 1, 1)
    if new_year.weekday() != 5:                         # a Saturday New Year's Day is NOT kept on the Friday
        days.add(_us_observed(new_year))
    return days


def _asx_closures(y: int) -> set[dt.date]:
    def monday(d: dt.date) -> dt.date:                  # a weekend day is kept on the Monday
        return d + dt.timedelta(days=7 - d.weekday()) if d.weekday() >= 5 else d
    easter = _easter(y)
    days = {monday(dt.date(y, 1, 1)),                   # New Year's Day
            monday(dt.date(y, 1, 26)),                  # Australia Day
            easter - dt.timedelta(days=2),              # Good Friday
            easter + dt.timedelta(days=1),              # Easter Monday
            _nth(y, 6, 0, 2)}                           # King's Birthday
    if dt.date(y, 4, 25).weekday() < 5:                 # Anzac Day; on a weekend the ASX trades the Monday
        days.add(dt.date(y, 4, 25))
    # Christmas Day and Boxing Day, kept as a pair of weekdays
    pair = {4: (25, 28), 5: (27, 28), 6: (26, 27)}.get(dt.date(y, 12, 25).weekday(), (25, 26))
    return days | {dt.date(y, 12, day) for day in pair}


def test_the_rules_reproduce_closures_nobody_disputes():
    """The rule functions themselves, on days that are a matter of record."""
    assert _easter(2026) == dt.date(2026, 4, 5) and _easter(2027) == dt.date(2027, 3, 28)
    assert dt.date(2021, 12, 24) in _nasdaq_closures(2021)        # Christmas on a Saturday: the Friday
    assert dt.date(2021, 12, 31) not in _nasdaq_closures(2022)    # New Year's Day on a Saturday: no Friday
    assert dt.date(2022, 1, 3) not in _nasdaq_closures(2022)
    assert dt.date(2023, 1, 2) in _nasdaq_closures(2023)          # ... on a Sunday: the Monday
    assert dt.date(2026, 7, 3) in _nasdaq_closures(2026)          # 4 July 2026 is a Saturday
    assert dt.date(2026, 11, 26) in _nasdaq_closures(2026)        # Thanksgiving 2026
    assert {dt.date(2021, 12, 27), dt.date(2021, 12, 28)} <= _asx_closures(2021)   # Christmas on a Saturday
    assert {dt.date(2022, 12, 26), dt.date(2022, 12, 27)} <= _asx_closures(2022)   # ... on a Sunday
    assert dt.date(2022, 1, 3) in _asx_closures(2022)             # New Year's Day on a Saturday: the Monday
    assert dt.date(2026, 4, 27) not in _asx_closures(2026)        # Anzac Day on a Saturday: Monday trades
    assert dt.date(2025, 4, 25) in _asx_closures(2025)            # ... on a Friday: shut
    assert dt.date(2026, 6, 8) in _asx_closures(2026)             # King's Birthday 2026


def test_the_closure_table_is_the_exchanges_rules_for_its_own_window():
    for market, rule in (("nasdaq", _nasdaq_closures), ("asx", _asx_closures)):
        listed = set(config.MARKET_HOLIDAYS[market])
        first = dt.date.fromisoformat(START)
        last = dt.date(int(max(listed)[:4]), 12, 31)              # the table's own last year, whole
        want = {d.isoformat() for y in range(first.year, last.year + 1) for d in rule(y) if first <= d <= last}
        want -= {day for (m, day) in OPEN_ANYWAY if m == market}
        extra = {day for (m, day) in EXTRA if m == market}
        missing, unknown = sorted(want - listed), sorted(listed - want - extra)
        assert not missing, (f"{market}: the exchange's rules give these closures and config.MARKET_HOLIDAYS does "
                             f"not list them: {missing} (if the exchange trades that day, say so in OPEN_ANYWAY)")
        assert not unknown, (f"{market}: listed as shut, but no rule gives it: {unknown} (a mistyped date? a "
                             f"one-off closure goes in EXTRA with its reason)")
