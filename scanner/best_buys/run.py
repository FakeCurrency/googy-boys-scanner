"""Best buys CLI: one market a run, after its close.

    python -m scanner.best_buys.run --market asx|nasdaq [--limit N] [--dry-run]

Downloads daily bars for the whole list through the one fetch path, drops
forming bars (config.BAR_FINAL), screens every name with engine.py and writes
two files into public/data/best_buys/: `<market>.json` (the list) and
`<market>_charts.json` (the mini charts, compact).

Then THE SAME BARS are screened again on each other timeframe in
config.BEST_BUYS_TIMEFRAMES (the weekly list, owner 2026-12-29) and written as
the same two files with the timeframe in the name: `<market>_weekly.json` and
`<market>_weekly_charts.json`. One download a run, never a second one. The
daily list is the lens's own and is written FIRST: a fault in the weekly list,
in making it or in writing it, is exit 4 and never costs the daily one (only a
run killed outright loses both, and the next wake-up runs the market again).

Exit codes:
    0  screened and published, every timeframe
    3  published nothing ON PURPOSE (no data, or every frame too old): the
       last good files stand
    4  the daily list was published and another timeframe's was NOT (it
       failed, could not be written, or no name had the history for it): any
       files of its that were published before stand, and the caller is told
       so it can land the daily list and then say so loudly. A dry run gives
       it too: "would have been"
    1  failed

REPORT-ONLY. Nothing here reaches the bot, the grades or confluence, and it
only READS the sector labels (never refreshes or writes them).
"""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import time
from collections import Counter
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from scanner import config, output, scanerrors, sectorcache
from scanner import data as sdata
from scanner import universe as suniverse
from scanner.time_stop import no_session

from . import engine, products, thumbs

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "public" / "data" / "best_buys"
SCHEMA_VERSION = 1
TIMEFRAME = "1d"                 # the interval DOWNLOADED, whatever a list is read on
PRIMARY = engine.DAILY           # the list a run must publish (the due gate reads its file)
# What each timeframe's two files are called: "<market><tag>.json" and
# "<market><tag>_charts.json". The page carries the same table (FILE_TAG in
# public/js/best-buys.js), held to this one by tests/test_best_buys_weekly.py.
FILE_TAG = {engine.DAILY: "", engine.WEEKLY: "_weekly"}
# What a timeframe is called in a log line ("" = the daily list, as it always was).
_SAID = {engine.DAILY: "", engine.WEEKLY: " weekly"}
# How each published figure is rounded (decimals). Prices keep significant
# figures instead (a sub-cent ASX price rounds to 0 at fixed decimals).
_PRICE_SIG = 6
_DECIMALS = {"turnover": 0, "vs_sma_fast_pct": 2, "vs_sma_slow_pct": 2, "range_pos": 3,
             "rsi": 1, "change_pct": 2, "below_high_pct": 2, "atr_pct": 2, "atr_rank": 3,
             "ema_spread_pct": 2}


def out_path(market: str, timeframe: str = PRIMARY) -> pathlib.Path:
    return OUT_DIR / f"{market}{FILE_TAG[timeframe]}.json"


def charts_path(market: str, timeframe: str = PRIMARY) -> pathlib.Path:
    return OUT_DIR / f"{market}{FILE_TAG[timeframe]}_charts.json"


def _bar_final(market: str) -> tuple:
    zone, hh, mm = config.BAR_FINAL[market]
    return zone, (hh, mm)


def completed_bars(frame: pd.DataFrame, market: str, now: dt.datetime) -> pd.DataFrame:
    """The frame without its forming bars, if it has any."""
    return sdata.completed_bars(frame, now, *_bar_final(market))


def newest_session(market: str, now: dt.datetime) -> dt.date:
    """The newest day `market` has a finished bar for at `now`: back over the
    bar still forming, weekends and the days its exchange was shut. A bar from
    that day is never too old to screen (the last day of a four-day close)."""
    zone, final = _bar_final(market)
    day = now.astimezone(ZoneInfo(zone)).date()
    while sdata.bar_is_forming(day, now, zone, final) or no_session(market, day):
        day -= dt.timedelta(days=1)
    return day


def week_closed(market: str, last: dt.date) -> bool:
    """True when `last` was the final session of its Monday-to-Sunday week on
    the market's own calendar: no session is left in it. False = the weekly
    list's newest bar is the week SO FAR. A closure nobody listed reads as a
    session, so that week says "so far" until its last listed day is in."""
    day = last + dt.timedelta(days=1)
    while day.weekday() != 0:
        if not no_session(market, day):
            return False
        day += dt.timedelta(days=1)
    return True


def _frame_age_days(frame: pd.DataFrame, market: str) -> Optional[int]:
    """Days since the frame's last bar on the market's own calendar (the
    tested helper in scanner.data, which fails closed on a bad zone)."""
    try:
        return int(sdata._frame_age_days(frame, config.MARKETS[market].timezone))
    except Exception:
        return None


def _last_day(frame: pd.DataFrame) -> Optional[dt.date]:
    try:
        return pd.Timestamp(frame.index[-1]).date()
    except Exception:
        return None


def _round(row: dict) -> dict:
    out = dict(row)
    for key in ("price", "high_close"):
        if out.get(key) is not None:
            out[key] = float(f"{float(out[key]):.{_PRICE_SIG}g}")
    for key, places in _DECIMALS.items():
        if out.get(key) is not None:
            out[key] = round(float(out[key]), places)
    return out


def params() -> dict:
    """The rule numbers, published so the page's key never types one."""
    return {"exclude_products": bool(config.BEST_BUYS_EXCLUDE_PRODUCTS),
            "min_turnover": dict(config.BEST_BUYS_MIN_TURNOVER),
            "turnover_len": config.BEST_BUYS_TURNOVER_LEN,
            "max_zero_vol_days": config.BEST_BUYS_MAX_ZERO_VOL_DAYS,
            "zero_vol_len": config.BEST_BUYS_ZERO_VOL_LEN,
            "sma_fast": config.BEST_BUYS_SMA_FAST, "sma_slow": config.BEST_BUYS_SMA_SLOW,
            "min_close_vs_fast": config.BEST_BUYS_MIN_CLOSE_VS_FAST,
            "range_len": config.BEST_BUYS_RANGE_LEN,
            "min_range_pos": config.BEST_BUYS_MIN_RANGE_POS,
            "rsi_len": config.BEST_BUYS_RSI_LEN, "rsi_min": config.BEST_BUYS_RSI_MIN,
            "rsi_max": config.BEST_BUYS_RSI_MAX,
            "change_len": config.BEST_BUYS_CHANGE_LEN,
            "coil_min_change_pct": config.BEST_BUYS_COIL_MIN_CHANGE_PCT,
            "coil_min_bars_since_high": config.BEST_BUYS_COIL_MIN_BARS_SINCE_HIGH,
            "coil_min_below_high_pct": config.BEST_BUYS_COIL_MIN_BELOW_HIGH_PCT,
            "atr_len": config.BEST_BUYS_ATR_LEN,
            "atr_rank_window": config.BEST_BUYS_ATR_RANK_WINDOW,
            "atr_rank_min_periods": config.BEST_BUYS_ATR_RANK_MIN_PERIODS,
            "coil_max_atr_rank": config.BEST_BUYS_COIL_MAX_ATR_RANK,
            "emas": list(config.BEST_BUYS_EMAS),
            "coil_max_ema_spread_pct": config.BEST_BUYS_COIL_MAX_EMA_SPREAD_PCT,
            "retest_min_bars_since_high": config.BEST_BUYS_RETEST_MIN_BARS_SINCE_HIGH,
            "retest_max_bars_since_high": config.BEST_BUYS_RETEST_MAX_BARS_SINCE_HIGH,
            "retest_min_below_high_pct": config.BEST_BUYS_RETEST_MIN_BELOW_HIGH_PCT,
            "retest_max_below_high_pct": config.BEST_BUYS_RETEST_MAX_BELOW_HIGH_PCT,
            "min_bars": config.BEST_BUYS_MIN_BARS}


def _download(market: str, limit: int):
    """(universe rows, {yf: frame}, source report) through `data.fetch`, the
    same entry point every other reader prices through."""
    rows = suniverse.load_universe(market)
    if limit:
        rows = rows[:limit]
    frames, report = sdata.fetch(market, [r["yf"] for r in rows],
                                 period=config.BEST_BUYS_DATA_PERIOD, interval=TIMEFRAME)
    return rows, frames, report


def load(market: str, limit: int = 0, now: Optional[dt.datetime] = None) -> Optional[dict]:
    """THE run's one download, for every timeframe: what `screen_market` is
    handed (`rows`, `frames`, `now`, `cache_stats`, `started`), or None when
    nothing fresh came down and the last good files stand."""
    started = time.time()
    rows, fresh, report = _download(market, limit)
    now = now or dt.datetime.now(dt.timezone.utc)          # the clock is read AFTER the download
    fresh = {t: completed_bars(f, market, now) for t, f in fresh.items()}
    tickers = [r["yf"] for r in rows]
    frames, cache_stats = sdata.merge_with_cache(
        f"best-buys-{market}", {t: f for t, f in fresh.items() if len(f)}, tickers,
        refused=report.get("refused") or (),
        rejected_venues=report.get("rejected_venues"))
    if not cache_stats.get("fresh"):
        # Nothing came down this run. Saved bars alone are not a new list:
        # the last good file stands and the next timer tries again.
        print(f"best buys: no fresh data for {market} (download blocked or empty) - "
              "keeping the existing file", flush=True)
        return None
    return {"rows": rows, "frames": frames, "now": now, "cache_stats": cache_stats,
            "started": started}


def screen_market(market: str, *, limit: int = 0,
                  frames: Optional[Dict[str, pd.DataFrame]] = None,
                  rows: Optional[List[dict]] = None,
                  sectors: Optional[Dict[str, str]] = None,
                  now: Optional[dt.datetime] = None,
                  charts_out: Optional[dict] = None,
                  timeframe: str = PRIMARY,
                  cache_stats: Optional[dict] = None,
                  started: Optional[float] = None) -> Optional[dict]:
    """One timeframe's list payload, or None when nothing should be published
    (the last good file stands). `frames`, `rows`, `sectors` and `now` can be
    handed in, so a test never touches the network, the clock or the sector
    file; `main` hands in what `load` downloaded, once, for every timeframe
    (with the download's own `cache_stats` and start time)."""
    if timeframe not in FILE_TAG or timeframe not in config.BEST_BUYS_TIMEFRAMES:
        raise ValueError(f"unknown Best buys timeframe: {timeframe!r}")
    said = _SAID[timeframe]
    if frames is None:
        got = load(market, limit, now)
        if got is None:
            return None
        rows, frames, now = got["rows"], got["frames"], got["now"]
        cache_stats, started = got["cache_stats"], got["started"]
    else:
        rows = rows or []
        now = now or dt.datetime.now(dt.timezone.utc)
        frames = {t: completed_bars(f, market, now) for t, f in frames.items()}
        frames = {t: f for t, f in frames.items() if len(f)}
    cache_stats = dict(cache_stats or {})
    started = time.time() if started is None else started
    if not frames:
        print(f"best buys: no data for {market} (download blocked or empty) - "
              "keeping the existing file", flush=True)
        return None
    if sectors is None:
        sectors = sectorcache.sector_map_for(market)

    by_yf = {r["yf"]: r for r in rows}
    newest = newest_session(market, now)
    errs = scanerrors.ErrorLog(f"best buys [{market}{said}]")
    skipped: Counter = Counter()
    results: List[dict] = []
    screened = stale = funds_out = 0
    last_bars: List[dt.date] = []
    for yf in sorted(frames):
        frame = frames[yf]
        info = by_yf.get(yf, {})
        symbol = str(info.get("symbol") or yf)
        try:
            age = _frame_age_days(frame, market)
            last = _last_day(frame)
            if (age is None or age > config.BEST_BUYS_MAX_DATA_AGE_DAYS) and (
                    last is None or last < newest):
                stale += 1
                continue
            row, why = engine.screen_frame(frame, market, timeframe)
            if why:
                skipped[why] += 1
                continue
            screened += 1
            if last is not None:
                last_bars.append(last)
            if row is None:
                continue
            # The list's own label wins; the saved sector map fills a blank one.
            raw = str(info.get("sector") or "").strip() or str(sectors.get(symbol.upper()) or "")
            if config.BEST_BUYS_EXCLUDE_PRODUCTS and products.is_product(
                    info.get("name"), raw, symbol, market):
                funds_out += 1                             # a fund or trust: matched, left out
                continue
            key = engine.bucket(raw)
            row = _round(row)
            # Who it is first, then the figures (the order the schema lists them in).
            results.append({"setup": row.pop("setup"), "symbol": symbol, "yf": yf,
                            "name": str(info.get("name") or ""), "sector": raw,
                            "sector_key": key, "sector_name": engine.sector_name(key),
                            **row, "data_age_days": age})
        except Exception as exc:                          # noqa: BLE001 -- one name never costs the run
            errs.record(symbol, exc)
    errs.report(screened)
    if screened == 0 and errs:
        raise RuntimeError(f"every {market} name failed to screen: {dict(errs.kinds())}")
    if screened == 0:
        print(f"best buys: nothing screenable for {market}{said} ({stale} stale frames) - "
              + ("keeping the existing file" if timeframe == PRIMARY else
                 f"any{said} files published before stand"), flush=True)
        return None

    # Listed in a fixed order that ranks nothing: setup, then sector, then ticker.
    results.sort(key=lambda r: (engine.SETUPS.index(r["setup"]), r["sector_key"] == "",
                                r["sector_key"], r["symbol"]))
    counts = Counter(r["setup"] for r in results)
    generated_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    payload = {
        "schema_version": SCHEMA_VERSION, "lens": "best_buys",
        "generated_at": generated_at, "market": market, "timeframe": timeframe,
        "last_closed_bar": str(max(last_bars)) if last_bars else None,
        # Weekly only: is the newest bar a whole week, or the week so far?
        **({} if timeframe == engine.DAILY else
           {"week_closed": week_closed(market, max(last_bars)) if last_bars else None}),
        "ruleset_version": config.BEST_BUYS_RULESET_VERSION,
        "params": params(),
        "summary": {"universe": len(rows), "downloaded": cache_stats.get("fresh", len(frames)), "screened": screened,
                    "stale_frames": stale, "skipped_by_reason": dict(sorted(skipped.items())),
                    "coiled": counts.get("coiled", 0), "retest": counts.get("retest", 0),
                    "products_left_out": funds_out,
                    "no_sector": sum(1 for r in results if not r["sector_key"]),
                    "errors": len(errs), "cache": cache_stats,
                    "elapsed_s": round(time.time() - started, 1)},
        "results": results,
        "errors": errs.sample(),
    }
    if charts_out is not None:
        chart_errs = scanerrors.ErrorLog(f"best buys charts [{market}{said}]")
        chart_rows, missing = thumbs.build(results, frames, on_error=chart_errs.record,
                                           timeframe=timeframe)
        chart_errs.report(len(results))
        charts_out.update(thumbs.payload(market, generated_at, chart_rows, missing, timeframe))
        charts_out.update(chart_errs.payload("chart_"))
    return payload


def publish(market: str, payload: dict, charts: dict,
            timeframe: str = PRIMARY) -> List[pathlib.Path]:
    """The list first, then the charts (compact). A write that raises is the
    caller's to judge: a failed run for the daily list, exit 4 for another's."""
    return [output.write_json(out_path(market, timeframe), payload, newline=True),
            output.write_json(charts_path(market, timeframe), charts, indent=None,
                              separators=(",", ":"), newline=True)]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Best buys watchlist (report only)")
    p.add_argument("--market", default="asx", choices=sorted(config.BEST_BUYS_MARKETS))
    p.add_argument("--limit", type=int, default=0,
                   help="screen only the first N names; never published")
    p.add_argument("--dry-run", action="store_true", help="screen and print, write nothing")
    return p


def _screen_other(market: str, timeframe: str, loaded: dict, charts: dict) -> Optional[dict]:
    """Another timeframe's list off the SAME download, or None with the reason
    printed. It never raises: the daily list must not be lost to it."""
    said = _SAID[timeframe].strip()
    try:
        payload = screen_market(market, timeframe=timeframe, charts_out=charts, **loaded)
    except Exception as exc:                              # noqa: BLE001
        print(f"::error::best buys: {market} {said} list FAILED - {type(exc).__name__}: {exc} - "
              f"any {said} files published before stand", flush=True)
        return None
    if payload is None:
        print(f"::error::best buys: {market} {said} list NOT MADE - no name had the history "
              f"for it - any {said} files published before stand", flush=True)
    return payload


def _publish_other(market: str, timeframe: str, payload: dict,
                   charts: dict) -> Optional[List[pathlib.Path]]:
    """Another timeframe's two files, or None with the reason printed. It never
    raises: the daily pair is already on disk by now, and a run that ended as
    "failed" here would leave it uncommitted."""
    said = _SAID[timeframe].strip()
    try:
        return publish(market, payload, charts, timeframe)
    except Exception as exc:                              # noqa: BLE001
        print(f"::error::best buys: {market} {said} list NOT WRITTEN - {type(exc).__name__}: {exc} - "
              f"any {said} files published before stand", flush=True)
        return None


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        loaded = load(args.market, args.limit)
        if loaded is None:
            return 3
        made, missed = [], []                             # (timeframe, payload, charts); timeframes lost
        for timeframe in [PRIMARY] + [t for t in config.BEST_BUYS_TIMEFRAMES if t != PRIMARY]:
            charts: dict = {}
            if timeframe == PRIMARY:
                payload = screen_market(args.market, charts_out=charts, **loaded)
                if payload is None:
                    return 3
            else:
                payload = _screen_other(args.market, timeframe, loaded, charts)
                if payload is None:
                    missed.append(timeframe)
                    continue
            s = payload["summary"]
            print(f"best buys: {args.market}{_SAID[timeframe]} screened {s['screened']} of "
                  f"{s['universe']} names: "
                  f"{s['coiled']} still coiled, {s['retest']} broke and retesting "
                  f"(bars to {payload['last_closed_bar']})", flush=True)
            made.append((timeframe, payload, charts))
        if args.dry_run or args.limit:
            print("best buys: dry run - nothing written", flush=True)
            return 4 if missed else 0
        for timeframe, payload, charts in made:           # the daily list is the first of them
            if timeframe == PRIMARY:
                wrote = publish(args.market, payload, charts, timeframe)
            else:
                wrote = _publish_other(args.market, timeframe, payload, charts)
                if wrote is None:
                    missed.append(timeframe)
                    continue
            for path in wrote:
                print(f"best buys: wrote {path.relative_to(ROOT)}", flush=True)
        return 4 if missed else 0
    except Exception as exc:                              # noqa: BLE001
        print(f"::error::best buys: {args.market} FAILED - {type(exc).__name__}: {exc}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
