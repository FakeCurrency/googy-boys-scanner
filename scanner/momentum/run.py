"""CLI: python -m scanner.momentum.run --market asx|nasdaq|crypto

Screens one market and publishes ONE file, `public/data/momentum/<market>.json`.

THE WRITE-SET IS THE FENCE. This module may write nowhere else, and
`tests/test_momentum_fences.py` reads it to prove that -- it may not name
another lens's artefact, the bot book, the alert history or the funnel ledger.

A MARKET WITH NO DATA KEEPS ITS LAST GOOD FILE. This copies `scanner/run.py`:
publishing `"results": []` OVER the previous good file would make the page say
"nothing set up today" when the truth is "we could not look" (the defect
`spec_run.py` had until REFINE200 #179). Here an empty download with nothing
cached, or one where no name can be screened (every bar past MAX_DATA_AGE_DAYS:
the source is down and the cache has aged out), is a reported decision -- exit
code 3, a `::warning::`-friendly line on stdout, nothing written -- and the
workflow branches on it instead of failing a must-change gate that is correctly
unmet.

EXIT CODES, because the workflow needs to tell three outcomes apart:
    0  screened and published
    3  deliberately published nothing (no data, or none fresh enough to
       screen); the previous file stands
    1  a real failure
"""

from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import time
from typing import Any, Dict, List, Mapping, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from scanner import data as sdata
from scanner import output
from scanner import scanerrors
from scanner import universe as suniverse
from scanner.time_stop import no_session

from . import backtest as bt
from . import config, gates
from .screen import screen_symbol

# The ONE output location. A subdirectory rather than
# `public/data/<market>_momentum.json` on purpose: nothing in the repo globs
# `public/data/*.json` today, but a subdirectory cannot be caught by one that
# appears later, and deletion is a single `git rm -r`.
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "public" / "data" / "momentum"

TIMEFRAME = "1d"


def out_path(market: str) -> pathlib.Path:
    """The screen's published file."""
    return OUT_DIR / f"{market}.json"


def backtest_path(market: str) -> pathlib.Path:
    """The backtest's published file -- the lens's second and last write
    target, in the same directory, so deletion is still one `git rm -r`."""
    return OUT_DIR / f"{market}_backtest.json"


def _frame_age_days(frame: pd.DataFrame, market: str) -> Optional[int]:
    """Days since the frame's last bar, in the MARKET's own calendar.

    Borrowed from `scanner.data` rather than reimplemented. It is a private
    name, which is impolite, but it is the tested implementation of a bug this
    repo has already paid for: a naive local date understates ASX staleness by
    a day, and the tz fallback there fails CLOSED rather than returning 0
    ("perfectly fresh") on an unusable zone. A second implementation would
    reintroduce exactly that.
    """
    meta = config.MARKETS_META.get(market)
    tz = getattr(meta, "timezone", None)
    try:
        return int(sdata._frame_age_days(frame, tz))
    except Exception:
        return None


def _bar_final(market: str) -> tuple:
    """(zone, the local (hour, minute) its daily bar is final) from
    config.BAR_FINAL: ASX 16:40 Sydney, NASDAQ 16:30 New York, the close plus
    the delayed feed. Crypto has no entry: its bar rolls at 00:00 UTC, so it
    forms all day, and a run just after midnight used to publish a minutes-old
    candle as its `last_closed_bar`."""
    if market not in config.BAR_FINAL:
        return "UTC", None
    zone, hh, mm = config.BAR_FINAL[market]
    return zone, (hh, mm)


def bar_is_forming(market: str, last_idx, now: dt.datetime) -> bool:
    """Is a frame's last daily bar still FORMING at `now`? Spec 5.11: the screen
    reads closed bars only, and `screen_symbol` says the CALLER drops the rest."""
    return sdata.bar_is_forming(last_idx, now, *_bar_final(market))


def completed_bars(frame: pd.DataFrame, market: str, now: dt.datetime) -> pd.DataFrame:
    """The frame without its forming bars, if it has any."""
    return sdata.completed_bars(frame, now, *_bar_final(market))


def newest_session(market: str, now: dt.datetime) -> dt.date:
    """The newest day `market` has a finished bar for at `now`: back over the
    bar still forming, weekends and the days its exchange was shut. A bar from
    that day is never too old to screen.

    The ASX shuts Fri 25 and Mon 28 Dec 2026. On that Monday Thursday's bar is 4
    days old AND the newest there is. Held to MAX_DATA_AGE_DAYS alone, every
    name was dropped and nothing written, so each later timer found no new file
    and downloaded the whole market again (17 runs in the 22 Dec rehearsal), and
    the page called a right list STALE. Once a session has finished since, the
    limit is the plain one again: a download blocked on Tue 29 Dec must not put
    Tuesday's stamp on Thursday's list.
    """
    day = now.astimezone(ZoneInfo(_bar_final(market)[0])).date()
    while bar_is_forming(market, day, now) or no_session(market, day):
        day -= dt.timedelta(days=1)
    return day


def _last_bar(frame: pd.DataFrame) -> Optional[str]:
    try:
        return str(pd.Timestamp(frame.index[-1]).date())
    except Exception:
        return None


def screen_market(market: str, *, cfg=None, limit: int = 0,
                  frames: Optional[Dict[str, pd.DataFrame]] = None,
                  rows: Optional[List[dict]] = None,
                  now: Optional[dt.datetime] = None) -> Optional[dict]:
    """Screen one market and return the payload, or None when there is no data.

    `frames`, `rows` and `now` are injectable so the whole path is testable
    without a network call -- the download is the only part that cannot be
    exercised in CI, so it is the only part left out.

    A downloaded frame loses its FORMING bars (`completed_bars`) before
    anything reads it, and before the frame cache saves it: a cached mid-day
    snapshot, reused the next day when the source drops the ticker, would
    otherwise be screened as a finished bar. Injected frames are taken as
    completed bars unless `now` is passed too, so a fixture ending "today"
    does not screen differently depending on the hour the suite runs.
    """
    cfg = (cfg or config.DEFAULTS).validate().assert_screenable()
    started = time.time()

    if rows is None:
        rows = suniverse.load_universe(market)
    if limit:
        rows = rows[:limit]
    by_yf = {r["yf"]: r for r in rows}

    cache_stats: Dict[str, Any] = {}
    if frames is None:
        fresh = sdata.download([r["yf"] for r in rows], period=config.DATA_PERIOD,
                               interval=TIMEFRAME)
        # The clock is read AFTER the download: "forming" is judged when the
        # bars are in hand, not when a multi-minute download started.
        now = now or dt.datetime.now(dt.timezone.utc)
        fresh = {t: completed_bars(f, market, now) for t, f in fresh.items()}
        frames, cache_stats = sdata.merge_with_cache(
            f"momentum-{market}", {t: f for t, f in fresh.items() if len(f)},
            [r["yf"] for r in rows])
    if now is not None:
        frames = {t: f for t, f in ((t, completed_bars(f, market, now))
                                    for t, f in frames.items()) if f is not None and len(f)}

    if not frames:
        # Nothing fresh AND nothing cached: the source is fully blocked. Keep
        # the existing JSON rather than clobbering it with an empty list.
        print(f"momentum: no data for {market} (download blocked/empty) - "
              f"keeping the existing file", flush=True)
        return None

    errs = scanerrors.ErrorLog(f"momentum [{market}]")
    results: List[dict] = []
    skipped: Dict[str, int] = {}
    stale = 0
    newest = newest_session(market, now or dt.datetime.now(dt.timezone.utc))

    for yf_ticker in sorted(frames):
        frame = frames[yf_ticker]
        meta = by_yf.get(yf_ticker, {})
        symbol = meta.get("symbol") or yf_ticker
        try:
            reason = gates.gate_frame(frame, market, cfg=cfg,
                                      name=meta.get("name"), sector=meta.get("sector"))
            if reason is None:
                age = _frame_age_days(frame, market)
                if age is not None and age > config.MAX_DATA_AGE_DAYS \
                        and pd.Timestamp(frame.index[-1]).date() < newest:
                    # THE most dangerous silent failure a screener has: a fresh
                    # signal computed off a last bar that is not today's.
                    reason = f"stale frame ({age} days old)"
                    stale += 1
            if reason is not None:
                key = gates.reason_key(reason)
                skipped[key] = skipped.get(key, 0) + 1
                continue

            row = screen_symbol(frame, cfg, symbol=symbol, market=market)
            row["name"] = meta.get("name") or ""
            row["sector"] = meta.get("sector") or ""
            row["yf"] = yf_ticker
            row["is_product"] = gates.is_product(meta.get("name"), meta.get("sector"))
            row["dollar_adv_20"] = gates.dollar_adv(frame, market)
            row["data_age_days"] = _frame_age_days(frame, market)
            results.append(row)
        except Exception as exc:                      # noqa: BLE001
            # One symbol must never take down the market (spec 7.12), and the
            # error is PUBLISHED rather than logged: a name that throws every
            # night is otherwise indistinguishable from one that never sets up.
            errs.record(symbol, exc)

    screened = len(results)
    errs.report(screened)        # prints its own line
    if screened == 0 and errs:
        raise RuntimeError(f"no name could be screened and {len(errs)} threw")
    if screened == 0:
        # Frames came back but NONE could be screened: every bar is past the age
        # ceiling (the source is down and the cache has aged out). "Nothing
        # fired" would be false.
        print(f"momentum: nothing screenable for {market} ({skipped}) - "
              f"keeping the existing file", flush=True)
        return None
    hits = gates.select(results, cfg.mode)
    aligned = sum(1 for r in hits if gates.directions_agree(r))

    payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "market": market,
        "timeframe": TIMEFRAME,
        "last_closed_bar": max((_last_bar(f) for f in frames.values() if _last_bar(f)),
                               default=None),
        "ruleset_version": config.RULESET_VERSION,
        "mode": cfg.mode,
        "params": cfg.to_dict(),
        "summary": {
            "universe": len(rows),
            "downloaded": len(frames),
            "scanned": screened,
            "skipped_gates": sum(skipped.values()),
            "skipped_by_reason": dict(sorted(skipped.items(), key=lambda kv: -kv[1])),
            "stale_frames": stale,
            "hits": len(hits),
            "hits_rule_a": sum(1 for r in hits if r.get("rule_a")),
            "hits_rule_b": sum(1 for r in hits if r.get("rule_b")),
            "hits_both_aligned": aligned,
            "products_flagged": sum(1 for r in results if r.get("is_product")),
            "errors": sum(errs.kinds().values()),
            "cache": cache_stats,
            "elapsed_s": round(time.time() - started, 1),
        },
        "results": hits,
        # A first-class part of the payload, not a log line.
        "errors": errs.sample(),
    }
    return payload


def backtest_market(market: str, *, rows: Optional[List[dict]] = None,
                    frames: Optional[Mapping[str, pd.DataFrame]] = None,
                    cfg=None, limit: int = 0) -> Optional[dict]:
    """Replay the lens over `config.BT_PERIOD` of history and score it in R.

    The engine half is `backtest.replay_symbol` (pure, no network, no clock);
    this is the half that downloads and stamps. It deliberately bypasses the
    screen's frame cache: that cache holds `DATA_PERIOD` (3y) frames under the
    `momentum-<market>` key, and mixing 5y replay frames into it would change
    what the next screen reads. Returns None when nothing downloaded -- the
    previous backtest file stands, the same rule the screen follows.
    """
    cfg = (cfg or config.DEFAULTS).validate().assert_screenable()
    started = time.time()
    if rows is None:
        rows = suniverse.load_universe(market)
    if limit:
        rows = rows[:limit]
    by_yf = {r["yf"]: r for r in rows}
    if frames is None:
        fresh = sdata.download([r["yf"] for r in rows], period=config.BT_PERIOD,
                               interval=TIMEFRAME)
        now = dt.datetime.now(dt.timezone.utc)       # after the download, as above
        frames = {t: completed_bars(f, market, now) for t, f in fresh.items()}
    if not frames:
        print(f"momentum: backtest {market} - no data (download blocked/empty) - "
              f"keeping the existing file", flush=True)
        return None

    errs = scanerrors.ErrorLog(f"momentum-backtest [{market}]")
    trades: List[dict] = []
    gated: Dict[str, int] = {}
    replayed = 0
    for yf_ticker in sorted(frames):
        meta = by_yf.get(yf_ticker, {})
        symbol = meta.get("symbol") or yf_ticker
        try:
            got, g = bt.replay_symbol(frames[yf_ticker], market, symbol=symbol,
                                      name=meta.get("name"), sector=meta.get("sector"), cfg=cfg)
            trades.extend(got)
            for k, v in g.items():
                gated[k] = gated.get(k, 0) + v
            replayed += 1
        except Exception as exc:                      # noqa: BLE001
            errs.record(symbol, exc)

    trades.sort(key=lambda t: (t["signal_date"], t["symbol"], t["rule"], t["direction"]))
    closed = [t for t in trades if t.get("closed_by") != "eod"]
    payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "market": market,
        "timeframe": TIMEFRAME,
        "ruleset_version": config.RULESET_VERSION,
        "bt_version": config.BT_VERSION,
        "period": config.BT_PERIOD,
        "first_signal": trades[0]["signal_date"] if trades else None,
        "last_signal": trades[-1]["signal_date"] if trades else None,
        "model": {
            "entry": "signal-bar close (the Pine Auto trade box's entry)",
            "stop": {"swing_bars": config.BT_SWING_BARS, "atr_pad": config.BT_ATR_PAD,
                     "max_stop_pct": config.BT_MAX_STOP_PCT, "min_stop_pct": config.BT_MIN_STOP_PCT,
                     "fill": config.BT_STOP_FILL,
                     "second_column": "worst print of the bar (the 5.0 backtest's fill)"},
            "targets_r": list(config.BT_R_LADDER),
            "scale": {k: list(v) for k, v in config.BT_SCALE.items()},
            "management": "5.0 house ladder: stop to break-even at TP1, to TP1 at TP2, runner",
            "costs_bps": {"slippage": config.BT_SLIPPAGE_BPS.get(market),
                          "commission": config.BT_COMMISSION_BPS.get(market)},
            "rule_b_min_score": cfg.min_signal_score,
            "warmup_bars": cfg.warn_bars,
            "notional": config.BT_NOTIONAL,
        },
        "coverage": {"universe": len(rows), "downloaded": len(frames), "replayed": replayed,
                     "signals_gated": dict(sorted(gated.items(), key=lambda kv: -kv[1])),
                     "errors": sum(errs.kinds().values())},
        "summary": bt.summarise(trades, config.BT_NOTIONAL),
        # the same trades under the 5.0 backtest's worst-print stop fill
        # (2026-09-24, like-for-like R): `summary` is the house rule
        "summary_worst_print": bt.summarise(trades, config.BT_NOTIONAL, fill="worst_print"),
        "recent": closed[-config.BT_RECENT_TRADES:],
        "caveats": [
            "today's universe: names that delisted in the window are missing (survivorship)",
            "trades still open at the end are marked at the last close (closed_by 'eod'; "
            "their exit_reason follows the 5.0 convention and may read 'target' or 'trail')",
            "each rule x direction stream holds one trade at a time per symbol; "
            "every stream is scored independently, with no portfolio or capital limit",
        ],
        "errors": errs.sample(),
        "elapsed_s": round(time.time() - started, 1),
    }
    errs.report(replayed)        # prints its own line
    return payload


def publish_backtest(market: str, payload: dict) -> pathlib.Path:
    return output.write_json(backtest_path(market), payload, newline=True)


def publish(market: str, payload: dict) -> pathlib.Path:
    """Atomic, NaN-safe, LF-pinned -- `output.write_json` does all three.

    Never a hand-rolled publish: a bare NaN token makes the browser reject the
    WHOLE file (a blank page for one bad bar), and a non-atomic write can leave
    a truncated one. `tests/test_publish_integrity.py` sweeps `scanner/`
    recursively for the hand-rolled shapes, so this package is already enrolled
    in that gate.
    """
    return output.write_json(out_path(market), payload, newline=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m scanner.momentum.run",
        description="VIVEK MOMENTUM - report-only divergence lens (%s)"
                    % config.RULESET_VERSION)
    p.add_argument("--market", default="asx", choices=sorted(config.MARKETS),
                   help="market to screen")
    p.add_argument("--mode", default=None, choices=sorted(config.MODES),
                   help="A = divergence only (default); B = A or B; "
                        "C = both, directions agreeing")
    p.add_argument("--window", type=int, default=None,
                   help="freshness, in BARS, for both rules (default 1)")
    p.add_argument("--limit", type=int, default=0,
                   help="screen at most N symbols (0 = no limit); for smoke tests")
    p.add_argument("--dry-run", action="store_true",
                   help="screen and print the summary, publish nothing")
    p.add_argument("--backtest", action="store_true",
                   help="replay the lens over BT_PERIOD and publish <market>_backtest.json "
                        "instead of screening")
    return p


def _backtest_main(args, cfg) -> int:
    print(f"momentum: backtest {config.BT_VERSION}  market={args.market}  "
          f"period={config.BT_PERIOD}", flush=True)
    try:
        payload = backtest_market(args.market, cfg=cfg, limit=args.limit)
    except Exception as exc:                          # noqa: BLE001
        print(f"::error::momentum: backtest {args.market} FAILED - "
              f"{type(exc).__name__}: {exc}", flush=True)
        return 1
    if payload is None:
        return 3
    c, s = payload["coverage"], payload["summary"]
    print(f"momentum: backtest {args.market} replayed {c['replayed']}/{c['universe']} "
          f"(downloaded {c['downloaded']})  {payload['elapsed_s']}s", flush=True)
    for key in ("all", "rule_a_long", "rule_a_short", "rule_b_long", "rule_b_short"):
        x = s[key]
        print(f"    {key:<13} {x['trades']:6d} trades  win {x['win_pct']}%  "
              f"R won {x['r_won']:+.1f}  R lost {x['r_lost']:+.1f}  net {x['net_r']:+.1f}R  "
              f"({x['expectancy_r']}R/trade)  ${x.get('net_usd', 0):+,.0f} at "
              f"${config.BT_NOTIONAL:,.0f}", flush=True)
    if args.dry_run:
        print("momentum: dry run - nothing written", flush=True)
        return 0
    path = publish_backtest(args.market, payload)
    print(f"momentum: wrote {path.relative_to(ROOT)}", flush=True)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    kw: Dict[str, Any] = {}
    if args.mode:
        kw["mode"] = args.mode
    if args.window:
        kw["div_fresh_bars"] = kw["signal_fresh_bars"] = args.window
    cfg = config.DEFAULTS.replace(**kw) if kw else config.DEFAULTS
    if args.backtest:
        return _backtest_main(args, cfg)

    print(f"momentum: ruleset {config.RULESET_VERSION}  market={args.market}  "
          f"mode={cfg.mode}  window={cfg.div_fresh_bars}", flush=True)
    try:
        payload = screen_market(args.market, cfg=cfg, limit=args.limit)
    except Exception as exc:                          # noqa: BLE001
        print(f"::error::momentum: {args.market} FAILED - "
              f"{type(exc).__name__}: {exc}", flush=True)
        return 1

    if payload is None:
        return 3

    s = payload["summary"]
    print(f"momentum: {args.market} scanned {s['scanned']}/{s['universe']}  "
          f"skipped {s['skipped_gates']}  hits {s['hits']} "
          f"(A {s['hits_rule_a']}, B {s['hits_rule_b']}, aligned "
          f"{s['hits_both_aligned']})  errors {s['errors']}  "
          f"{s['elapsed_s']}s", flush=True)
    for reason, n in list(s["skipped_by_reason"].items())[:6]:
        print(f"    gate: {n:5d}  {reason}", flush=True)

    if args.dry_run:
        print("momentum: dry run - nothing written", flush=True)
        return 0
    path = publish(args.market, payload)
    print(f"momentum: wrote {path.relative_to(ROOT)}", flush=True)
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
