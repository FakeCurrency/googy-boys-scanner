"""Session clocks for the stock markets — when is a daily bar FINAL?

REFINE200 #131: phasemap.yml's 08:30 UTC cron lands hours late, at any time
of day and often inside the NASDAQ session, and the nightly assumed equity
bars were complete. They were not: 586-757 published NASDAQ closes a night
differed from the final close, so sweeps, displacement and tiers were read
off a partial candle. 24/7 markets have engine.scanner's
drop_forming_bar (v1.3.0); this module is the same rule for session
markets, keyed off each market's BAR-FINAL time.

The bar-final table is scanner.config.ALERT_RETURNS_BAR_FINAL — market-local
(hour, minute) from which TODAY's bar counts as final (the closing print plus
the ~15-20 min delayed feed: ASX 16:45 Sydney, NASDAQ 16:30 New York), read
in MARKETS[m].timezone so DST needs no handling. The edge ledger freezes its
forward returns on the same rule. Read, never retyped; a market missing from
it trades 24/7 and is left to drop_forming_bar.

Data hygiene only — nothing here touches detection maths: the engine simply
never sees a bar that is not finished yet.
"""

import datetime as dt
import zoneinfo

from phasemap.config import CONFIG, CRYPTO_DAY_READY_UTC


def bar_final(market: str):
    """(tz, hour, minute) when `market`'s daily bar is final, or None."""
    try:
        from scanner import config as house
    except Exception:                       # the engine stays importable alone
        return None
    v = house.ALERT_RETURNS_BAR_FINAL.get(market)
    mc = house.MARKETS.get(market)
    if not v or mc is None:
        return None
    hh, mm = v
    return zoneinfo.ZoneInfo(mc.timezone), int(hh), int(mm)


def latest_final_session(market: str, now: dt.datetime = None):
    """The newest weekday (market-local) whose daily bar is final at `now`,
    or None for a market with no session clock. Holidays are not modelled
    here: on one this names a session Yahoo will never print."""
    fin = bar_final(market)
    if fin is None:
        return None
    tz, hh, mm = fin
    now = now or dt.datetime.now(dt.timezone.utc)
    local = now.astimezone(tz)
    day = local.date()
    if not (local.isoweekday() <= 5 and (local.hour, local.minute) >= (hh, mm)):
        day -= dt.timedelta(days=1)
    while day.isoweekday() > 5:
        day -= dt.timedelta(days=1)
    return day


def latest_trading_session(market: str, now: dt.datetime = None):
    """latest_final_session walked back over the exchange's full-day closures
    (scanner.config.MARKET_HOLIDAYS, through scanner.time_stop.no_session, the
    bot's own test of a shut day): the newest bar Yahoo can have printed.
    Only newest_bar below reads it — drop_unfinal_bar keeps the calendar-only
    answer, so a wrong date in the table never drops a real bar."""
    day = latest_final_session(market, now)
    if day is None:
        return None
    from scanner.time_stop import no_session
    while no_session(market, day):
        day -= dt.timedelta(days=1)
    return day


def newest_bar(market: str, now: dt.datetime = None):
    """(date, instant): the newest daily bar a scan at `now` can read, and when
    it became readable. A stock market's is its latest trading session, from
    bar_final on that day; a 24/7 market's is the last UTC day that closed, from
    CRYPTO_DAY_READY_UTC on the day after it. None without the house tables.
    The ONE answer to "is there a newer bar than the file has?": run.py's carry
    and the after-close gate (scripts/phasemap_due.py) both ask it, so the gate
    never starts a scan that would only carry. Standard library only: the gate
    runs before any pip install."""
    if market in CONFIG.drop_forming_bar_markets:
        now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
        ready = now.replace(hour=CRYPTO_DAY_READY_UTC[0], minute=CRYPTO_DAY_READY_UTC[1],
                            second=0, microsecond=0)
        if ready > now:
            ready -= dt.timedelta(days=1)
        return ready.date() - dt.timedelta(days=1), ready
    day = latest_trading_session(market, now)
    if day is None:
        return None
    tz, hh, mm = bar_final(market)
    return day, dt.datetime.combine(day, dt.time(hh, mm), tzinfo=tz)


def bar_date(v):
    return v.date() if hasattr(v, "date") else v


def drop_unfinal_bar(df, market: str, now: dt.datetime = None):
    """Drop trailing rows dated after the latest FINAL session — the bar a
    mid-session (or pre-final) run would otherwise scan as complete."""
    if df is None or not len(df):
        return df
    final = latest_final_session(market, now)
    if final is None:
        return df
    n = len(df)
    while n and bar_date(df["Date"].iloc[n - 1]) > final:
        n -= 1
    return df if n == len(df) else df.iloc[:n]
