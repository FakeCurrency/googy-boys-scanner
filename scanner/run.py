"""Command-line entry point.

Examples:
    python -m scanner.run                      # scan every configured market
    python -m scanner.run --market asx         # ASX only
    python -m scanner.run --market asx --market nasdaq
    python -m scanner.run --limit 40           # small universe (quick test)
"""

import argparse
import datetime as dt
import json
import logging
import pathlib
import sys

from . import config, output, scan
from .data import (carried_by_yahoo, download, fetch, identity_kwargs, merge_with_cache,
                   source_summary)
from .universe import load_universe

DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[1] / "public" / "data"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _record_skip(market_key: str) -> None:
    """Note that `market_key` deliberately published nothing this run.

    Read by scan.yml and crypto_bot.yml, which otherwise cannot tell this decision
    apart from the silent-staging bug its per-market `assert_staged` exists to catch — see the
    SCAN_SKIP_MARKER block in config.py for the full incident.

    APPEND, never truncate: a full cycle runs `scanner.run` three times in one
    checkout (nasdaq, crypto, asx) and each process must be able to add itself
    without erasing an earlier one's line.

    Best-effort by construction. This is bookkeeping ABOUT a degraded run; a
    read-only filesystem or a lost race on it must never be the thing that takes
    the scan down, which would invert the entire point of the fix.
    """
    try:
        with open(REPO_ROOT / config.SCAN_SKIP_MARKER, "a", encoding="ascii") as fh:
            fh.write(f"{market_key}\n")
    except Exception as e:   # noqa: BLE001 - deliberately total, see docstring
        print(f"  (could not record skip marker for {market_key}: "
              f"{type(e).__name__}) - CI will treat this as a hard miss",
              flush=True)


def _scan_health(market_key: str, published: bool, send=None) -> int:
    """Count CONSECUTIVE dry runs per market and ping ONCE at the threshold.

    A "dry" run is the deliberate keeping-existing-JSON exit above: green by
    design, which the 2026-07-29 Yahoo throttling proved is also invisible by
    design — every ASX scan of a session ran dry and nothing said so. One dry
    run is weather; SCAN_DRY_ALERT_RUNS in a row is an outage worth a NOTICE.

    The counter lives in config.SCAN_HEALTH_FILE, which scan.yml's SHARED
    staging list commits — the container-death lesson (journal/alert_state.json
    is NOT staged, so any state kept
    there reads "never fired" every run). Firing EXACTLY at the threshold —
    `==`, not `>=` — is the whole dedupe: one ping per episode, no repeat
    while the outage drags on (the external /api/health monitor owns
    escalation), and the counter resets on the first successful publish.

    Best-effort like _record_skip: health bookkeeping must never take the
    scan down. Returns the consecutive-dry count after this run (0 when
    published), which is also what the tests assert on.
    """
    path = REPO_ROOT / config.SCAN_HEALTH_FILE
    try:
        try:
            health = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            health = {}
        if not isinstance(health, dict):
            health = {}
        row = health.get(market_key)
        if not isinstance(row, dict):
            row = {}
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if published:
            row = {"dry": 0, "last_publish": now,
                   "last_dry": row.get("last_dry")}
        else:
            row = {"dry": int(row.get("dry") or 0) + 1,
                   "last_publish": row.get("last_publish"), "last_dry": now}
        health[market_key] = row
        output.write_json(path, health, sort_keys=True, newline=True)

        threshold = config.SCAN_DRY_ALERT_RUNS
        if not published and threshold and row["dry"] == threshold:
            if send is None:
                try:
                    from .broker.alert_router import smart_send as send
                except Exception:
                    return row["dry"]
            last = row.get("last_publish") or "unknown"
            send("scan_dry",
                 f"{market_key.upper()} scans running dry",
                 f"{threshold} consecutive scans returned no data - the "
                 f"dashboard is still showing the artefact from {last}. "
                 f"The data source is likely throttling or refusing this "
                 f"runner; scheduled runs keep retrying, or press SCAN on "
                 f"the site to force one.")
        return row["dry"]
    except Exception as e:   # noqa: BLE001 - bookkeeping must never kill the scan
        print(f"  (scan-health bookkeeping failed for {market_key}: "
              f"{type(e).__name__})", flush=True)
        return -1


def tag_sources(vk: dict, market_key: str, src_report: dict) -> None:
    """Where the bars came from, said out loud (additive keys, no schema bump).

    Every payload gets `data_sources` (mode, per-venue counts, venues that
    refused the runner, the Yahoo-fallback count). Crypto rows also name their
    own venue in `data_source`, so the chart can draw the SAME series the scan
    read (2026-09-28, owner: "so it's all in SYNC"); "cache" = the last-good
    frame cache covered a coin the fetch missed this run. Stock rows are left
    alone -- one source, and the ASX payload is on a diet."""
    vk["data_sources"] = source_summary(src_report)
    if market_key != "crypto":
        return
    suffix = config.MARKETS[market_key].suffix
    src_of = src_report.get("source_of") or {}
    for r in vk.get("results") or []:
        r["data_source"] = src_of.get(f"{r.get('symbol')}{suffix}", "cache")


def bot_rules_payload() -> dict:
    """The executing bot's rules as published to public/data/bot_rules.json.

    Reads config, the clock and three kinds of committed file (the canonical
    per-market books for the counts, `capacity` and the live evidence; the
    long-only backtest for `entry_quality` and the replay evidence; the last
    bot_rules.json for `skips`); writes nothing. ONE builder, two writers
    (2026-09-28). main() publishes it after every scan; resize_book.yml's
    resize loop republishes it in the SAME commit as the restated open book.
    Before that second writer existed, the restatement landed first and the
    rules followed at the next scanner.run (up to ~an hour later), and in that
    window journal.js's off-scale marker told the owner every freshly restated
    $2,500 row was "held at $2,500 - the book now sizes each position at
    $5,000", with the deck / status / stalled caps reading 30 of 30. Both
    writers call this function and output.write_json(..., newline=True), so
    the two publishes differ only in generated_at.
    """
    # Publish the executing bot's ACTUAL rules (scanner/config.py) so the
    # dashboard risk engine reads the same numbers instead of drifting on its
    # own JS defaults (2026-07-09 — the two engines had already diverged: at
    # that time Python risked 0.35%/10 positions while the JS defaults said
    # 0.25%/5. Both numbers below are read live from config, so don't update
    # that parenthetical when the caps move — it is a record of the drift that
    # motivated publishing them, not a statement about today's rules).
    rules = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "scanner/config.py — single source of truth for bot rules",
        # 2026-09-21: `grades` + `entry_cells` replace the retired min_grade /
        # skip_entry_types / prefer_tf trio (the bot trades the deck's four
        # conviction cells at A/A+). The old keys are NOT republished — a
        # reader that still wants them is reading a rule that no longer exists.
        "grades": list(config.VIVEK_BOT_GRADES),
        "entry_cells": {tf: list(ets) for tf, ets in config.VIVEK_BOT_ENTRY_CELLS.items()},
        "cycle_tag": config.VIVEK_BOT_CYCLE_TAG,
        "min_rr": config.VIVEK_BOT_MIN_RR,
        "allow_shorts": config.VIVEK_BOT_ALLOW_SHORTS,
        "max_positions": config.VIVEK_BOT_MAX_POSITIONS,
        "max_open_total": config.VIVEK_BOT_MAX_OPEN_TOTAL,
        # Sizing (2026-07-28): position_notional > 0 means FIXED-NOTIONAL mode
        # and risk_pct is then a derived per-trade figure, not an input. The
        # journal mirrors these, so publishing them is what keeps the page's
        # dollar P&L on the same basis as the executing bot.
        "position_notional": config.VIVEK_BOT_POSITION_NOTIONAL,
        "max_portfolio_notional": config.VIVEK_BOT_MAX_PORTFOLIO_NOTIONAL,
        "account_equity": config.VIVEK_BOT_ACCOUNT_EQUITY,
        "risk_pct": config.VIVEK_BOT_RISK_PCT,
        "leverage": dict(config.VIVEK_BOT_LEVERAGE),
        "max_daily_loss_pct": config.VIVEK_BOT_MAX_DAILY_LOSS_PCT,
        "exclude_funds": config.VIVEK_BOT_EXCLUDE_FUNDS,
        "exclude_products": config.VIVEK_BOT_EXCLUDE_PRODUCTS,
        "skip_no_bar_today": config.VIVEK_BOT_SKIP_NO_BAR_TODAY,
        # hc4-4 (owner, 2026-12-24): the name rules, the next-open fill and
        # the own-bar rules, as they stand. The page's words read these.
        "fund_whole_words": config.VIVEK_BOT_FUND_WHOLE_WORDS,
        "lic_needs_sector": config.VIVEK_BOT_LIC_NEEDS_SECTOR,
        "exclude_listing_classes": config.VIVEK_BOT_EXCLUDE_LISTING_CLASSES,
        "refuse_symbols": ({m: sorted(v) for m, v in config.VIVEK_BOT_REFUSE_SYMBOLS.items()}
                           if config.VIVEK_BOT_REFUSE_LISTED else {}),
        "post_bell_next_open": config.VIVEK_BOT_POST_BELL_NEXT_OPEN,
        "fill_needs_own_bar": config.VIVEK_BOT_FILL_NEEDS_OWN_BAR,
        "sale_needs_own_bar": config.VIVEK_BOT_SALE_NEEDS_OWN_BAR,
        "stale_sale_sessions": config.VIVEK_BOT_STALE_SALE_SESSIONS,
        # Tradeability gates (2026-07: quality-of-fill filters, not strategy)
        "min_price": dict(config.VIVEK_BOT_MIN_PRICE),
        "max_stop_pct": config.VIVEK_BOT_MAX_STOP_PCT,
        "min_stop_pct": config.VIVEK_BOT_MIN_STOP_PCT,
        "max_per_sector": config.VIVEK_BOT_MAX_PER_SECTOR,
        # The synthetic crypto buckets _sector_key builds at decide time
        # (majors -> "crypto-major", the rest -> "crypto-alt"). Published
        # (2026-08-20) so the deck's sector-cap badge can reproduce the SAME
        # bucketing the bot blocks on, instead of guessing at it.
        "crypto_majors": list(config.VIVEK_BOT_CRYPTO_MAJORS),
        # hc4-2 (#13 / #143): the label -> GICS sector table _sector_key reads,
        # so the deck's SECTOR n/6 marker buckets exactly as decide() does.
        "sector_gics": dict(config.VIVEK_BOT_SECTOR_GICS),
        # hc4-2 entry rules (#12, #152), published with the rest of the rulebook.
        "one_per_company": config.VIVEK_BOT_ONE_PER_COMPANY,
        "fill_recheck_triggers": list(config.VIVEK_BOT_FILL_RECHECK_TRIGGERS),
        "min_adv": dict(config.VIVEK_BOT_MIN_ADV),
        "max_notional_pct_adv": config.VIVEK_BOT_MAX_NOTIONAL_PCT_ADV,
        "max_hold_days": config.VIVEK_BOT_MAX_HOLD_DAYS,
        # The full-day exchange closures the session gate reads
        # (config.MARKET_HOLIDAYS through time_stop.no_session; owner,
        # 2026-12-22): the bot books nothing on one. Published so journal.js
        # rolls its time-stop countdown past the same days without re-typing
        # a date; `capacity.time_stops_due` below already carries the roll.
        "market_holidays": {m: dict(days) for m, days in config.MARKET_HOLIDAYS.items()},
        "reentry_cooldown_days": config.VIVEK_BOT_REENTRY_COOLDOWN_DAYS,
        # Which closes are the RULES' (NEXT100 #9): a classification for the
        # readers, never a gate. journal.js / app.js / status.js count rules vs
        # hand closes with this list; their MECHANICAL_EXITS literal is only
        # the fallback for a missing or older rules file.
        "rules_exits": list(config.VIVEK_BOT_RULES_EXITS),
        "max_data_age_days": config.VIVEK_BOT_MAX_DATA_AGE_DAYS,
        "earnings_buffer_days": config.VIVEK_BOT_EARNINGS_BUFFER_DAYS,
        "max_weekly_loss_pct": config.VIVEK_BOT_MAX_WEEKLY_LOSS_PCT,
        # Cost model (bps) — mirrored by the journal + cloud watcher
        "commission_bps": dict(config.VIVEK_COMMISSION_BPS),
        "slippage_bps": dict(config.VIVEK_SLIPPAGE_BPS),
        # Exit ladder (TOP100 #33). public/js/journal.js re-typed these three
        # fractions as a JS literal and nothing ever compared the two, so the
        # page's booked-R for every scaled exit rode on a copy that could drift
        # from the executing ladder without a single test failing. Publishing
        # them lets the journal ADOPT the real ones and shout when they differ,
        # which is the same contract every other number here already has.
        "tp_scale": {
            "long": list(config.VIVEK_TP_SCALE_LONG),
            "short": list(config.VIVEK_TP_SCALE_SHORT),
        },
        # Open positions across ALL markets right now (REFINE200), counted the
        # way the global cap counts them (vivek_run._book_elsewhere over every
        # canonical book + the unassigned file), so the nav badge reads
        # "N / max_open_total" off this one small file instead of the book.
        # closed_total feeds the SYSTEM page's "N closed trades so far".
        # null = a book was unreadable; never a guessed 0. Fresh as of this
        # publish: a manual close lands in the count at the next scan.
        **_book_counts(),
        # The three entry-trigger tints the deck paints on its Reclaim /
        # Retest / Break chips (REFINE200 #69): copied here from the 1MB
        # long-only backtest so the browser stops downloading the whole file
        # to read three numbers. null when the file is missing or unreadable.
        "entry_quality": _entry_quality(),
        # The owner's "20 more" (2 Nov), DISPLAY ONLY: when slots free up (the
        # time stops falling due) and each market's GICS sector load, read off
        # the canonical books with the bot's own _sector_key; and why each
        # A/A+ cell row was not taken at the last in-session run (`skips`).
        "capacity": _capacity(),
        "skips": _skips(),
        # COUNTING ONLY (finding #121, 2026-12-22): per market, how many fills
        # the last in-session run took past a gate that fails open -- the
        # earnings lookup failed or listed no date, no sector for the sector
        # cap, no ADV for the liquidity gates -- and whether its sector merge
        # raised. No gate reads it; the gates are unchanged.
        "fail_open": _fail_open(),
        # The system page's evidence card (the owner's "20 more" #7): three
        # readings per market, copied here like entry_quality so the browser
        # downloads no 1MB file and re-derives nothing.
        "evidence_by_market": _evidence_by_market(),
        # REFINE200 #121: these two used to sit beside the real rules (TOP100
        # #34 published them for the browser risk engine, removed 2026-09-17).
        # Nothing in the trade path enforces either one, so they are no longer
        # published AS rules; enforcing them would change which trades are
        # taken, which is the owner's call.
        "not_enforced": {
            "consec_loss_pause": config.CONSEC_LOSS_PAUSE,
            "portfolio_heat_limit_pct": round(config.PORTFOLIO_HEAT_LIMIT * 100, 4),
            "why": "declared in scanner/config.py, read by no trade path",
        },
    }
    return rules


ENTRY_QUALITY_SOURCE = REPO_ROOT / "public" / "data" / "vivek_backtest_longonly.json"
_ENTRY_QUALITY_FIELDS = ("n", "expectancy_r", "win_rate", "profit_factor")


def _book_counts() -> dict:
    """{open_total, closed_total} over every canonical book; None for a count
    a book could not be read for (a display field, never fatal).

    open_total is `_book_elsewhere(None)`: it excludes no market, so it is the
    global cap's own count (and already logs an unreadable file)."""
    out = {"open_total": None, "closed_total": None}
    try:
        from .broker import vivek_run
        seen = vivek_run._book_elsewhere(None)
        if seen is not None:
            out["open_total"] = int(seen["count"])
        closed = 0
        for m in config.MARKETS:
            f = vivek_run._market_book_file(m)
            if f.exists():
                closed += len(json.loads(f.read_text(encoding="utf-8")).get("closed") or [])
        out["closed_total"] = closed
    except Exception as e:          # noqa: BLE001 - a display field, never fatal
        print(f"  WARNING book counts skipped ({type(e).__name__}: {e})", flush=True)
    return out


def _capacity(today: dt.date | None = None) -> dict | None:
    """{time_stops_due: [[date, n], ...] (the next 12 days with any), sector_load:
    {market: {gics sector: open n}}}; None when a book cannot be read (a
    display field, never fatal)."""
    try:
        from collections import Counter

        from .broker import vivek_bot, vivek_run
        from .time_stop import next_slot_day
        hold = int(config.VIVEK_BOT_MAX_HOLD_DAYS or 0)
        today = today or dt.datetime.now(dt.timezone.utc).date()
        due: Counter = Counter()
        load: dict[str, Counter] = {}
        for m in config.MARKETS:
            f = vivek_run._market_book_file(m)
            if not f.exists():
                continue
            for p in json.loads(f.read_text(encoding="utf-8")).get("open") or []:
                d = next_slot_day(dict(p, market=p.get("market") or m), hold, today)
                if d is not None:
                    due[d.isoformat()] += 1
                k = vivek_bot._sector_key(p.get("symbol"), p.get("sector"), m)
                if k:
                    load.setdefault(m, Counter())[k] += 1
        return {"time_stops_due": [[d, n] for d, n in sorted(due.items())[:12]],
                "sector_load": {m: dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))
                                for m, c in load.items()}}
    except Exception as e:          # noqa: BLE001 - a display field, never fatal
        print(f"  WARNING capacity skipped ({type(e).__name__}: {e})", flush=True)
        return None


BOT_RULES_FILE = REPO_ROOT / "public" / "data" / "bot_rules.json"


def _last_run_records(key: str, live, path: pathlib.Path, fold=None) -> dict:
    """{market: record}: this process's in-session bot runs (`live()`, one of
    vivek_run's per-market dicts) over the last published `key`, so a market
    that did not run keeps its last record (and resize_book's republish keeps
    them all). `fold(previous record, new record)` may carry something over
    from the record a new one replaces."""
    out: dict = {}
    try:
        prev = json.loads(path.read_text(encoding="utf-8")).get(key)
        if isinstance(prev, dict):
            out.update(prev)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        new = live()
        out.update({m: fold(out.get(m), rec) for m, rec in new.items()} if fold else new)
    except Exception as e:          # noqa: BLE001 - a display field, never fatal
        print(f"  WARNING {key} not merged ({type(e).__name__}: {e})", flush=True)
    return dict(sorted(out.items()))


def _skips(path: pathlib.Path = BOT_RULES_FILE) -> dict:
    """{market: {at, reasons: {symbol: code}}}: why each tagged row was not
    taken at the market's last in-session run (vivek_run.LAST_SKIPS)."""
    def live():
        from .broker import vivek_run
        return vivek_run.LAST_SKIPS
    return _last_run_records("skips", live, path)


def _sector_cap_streak(prev, rec):
    """`rec`, one market's new fail_open record, carrying how many in-session
    runs IN A ROW have left the sector cap unable to see its rows and when the
    first of them was: `sector_cap_off_runs` and `sector_cap_off_since`, read
    off the record this one replaces. Both are there only while it lasts, so a
    run whose rows have their sectors again publishes neither and the count is
    over. The same run published twice counts once. REPORT ONLY: the watchdog
    reads them (sector_cap_<market>)."""
    def off(r) -> bool:
        return isinstance(r, dict) and bool(r.get("sector_merge_failed") or r.get("sector_rows_blank"))
    if not off(rec):
        return rec
    runs, since = 1, rec.get("at")
    if off(prev):
        try:
            runs = max(int(prev.get("sector_cap_off_runs") or 1), 1)
        except (TypeError, ValueError, OverflowError):
            pass
        since = prev.get("sector_cap_off_since") or prev.get("at") or since
        if prev.get("at") != rec.get("at"):
            runs += 1
    return {**rec, "sector_cap_off_runs": runs, "sector_cap_off_since": since}


def _fail_open(path: pathlib.Path = BOT_RULES_FILE) -> dict:
    """{market: {at, fills, earnings_lookup_failed, earnings_no_date,
    blank_sector, adv_unknown, sector_merge_failed}}: how many fills the
    market's last in-session run took past a gate that could not be answered
    (vivek_run.LAST_FAIL_OPEN, finding #121). COUNTING ONLY, merged exactly
    as `skips` is; nothing reads it to decide. While the sector cap cannot see
    its rows the record also says how many rows, for how many runs in a row
    and since when (_sector_cap_streak), which the watchdog raises."""
    def live():
        from .broker import vivek_run
        return vivek_run.LAST_FAIL_OPEN
    return _last_run_records("fail_open", live, path, _sector_cap_streak)


def _evidence_by_market(bt_path: pathlib.Path = ENTRY_QUALITY_SOURCE) -> dict:
    """{market: {backtest, live}} -- each None when its file is unreadable.

    backtest: the 10-year long-only replay's trades under the bot's OWN entry
      rule today (grades, entry cells, level gate; long only): n + avg R.
    live:     the paper book's rules closes, every cycle and every setup (ones
      since dropped included, unlike the replay's; the card's heading says so):
      n + avg R.
    The third reading on the page (A+ longs against the index) is the
    evidence pipeline's research summary, which the engine never reads
    (a test fences it, both ways): the browser reads that file itself.
    Display only; every number is copied or averaged."""
    mkts = list(config.MARKETS)
    out = {m: {"backtest": None, "live": None} for m in mkts}

    def avg(vals):
        vals = [v for v in vals if isinstance(v, (int, float)) and v == v]
        return {"n": len(vals), "avg_r": round(sum(vals) / len(vals), 3) if vals else None}

    try:
        bt = json.loads(bt_path.read_text(encoding="utf-8"))
        cells = {tf: set(ets) for tf, ets in config.VIVEK_BOT_ENTRY_CELLS.items()}
        grades, levels = set(config.VIVEK_BOT_GRADES), set(config.VIVEK_BOT_LEVEL_TF_ALLOW or ())
        for m in mkts:
            out[m]["backtest"] = dict(avg(
                t.get("realized_r") for t in bt.get("trades") or []
                if t.get("market") == m and t.get("direction") == "long"
                and t.get("grade") in grades and t.get("entry_type") in cells.get(t.get("timeframe"), ())
                and (not levels or t.get("level_tf") in levels)),
                period=(bt.get("params") or {}).get("period"), generated_at=bt.get("generated_at"))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    try:
        from .broker import vivek_run
        for m in mkts:
            f = vivek_run._market_book_file(m)
            if f.exists():
                closed = json.loads(f.read_text(encoding="utf-8")).get("closed") or []
                # a rules close (config.VIVEK_BOT_RULES_EXITS); anything else
                # was a hand close
                out[m]["live"] = avg(r.get("realized_r") for r in closed
                                     if str(r.get("exit_reason") or "").lower()
                                     in config.VIVEK_BOT_RULES_EXITS)
    except Exception as e:          # noqa: BLE001 - a display field, never fatal
        print(f"  WARNING live evidence skipped ({type(e).__name__}: {e})", flush=True)
    return out


def _entry_quality(path: pathlib.Path = ENTRY_QUALITY_SOURCE):
    """{generated_at, by_entry_type: {code: {n, expectancy_r, win_rate,
    profit_factor}}} read from the long-only backtest, the same
    results.by_entry_type the deck used to fetch whole. None when the file is
    missing, unreadable or carries no usable cohort."""
    try:
        bt = json.loads(path.read_text(encoding="utf-8"))
        by = (bt.get("results") or {}).get("by_entry_type") or {}
    except (OSError, ValueError, AttributeError):
        return None
    out = {}
    for code in ("reclaim", "retest", "break"):
        s = by.get(code)
        if isinstance(s, dict) and isinstance(s.get("expectancy_r"), (int, float)):
            out[code] = {k: s.get(k) for k in _ENTRY_QUALITY_FIELDS}
    if not out:
        return None
    return {"source": path.name, "generated_at": bt.get("generated_at"),
            "by_entry_type": out}


def main() -> None:
    parser = argparse.ArgumentParser(description="Vivek 5.0 market scan")
    parser.add_argument(
        "--market", action="append", choices=[*config.MARKETS, "all"],
        help="market to scan: asx | nasdaq | crypto | all (repeatable); default = all",
    )
    parser.add_argument(
        "--limit", type=int, default=None,
        help="cap the universe size (handy for a quick test run)",
    )
    parser.add_argument(
        "--curated", action="store_true",
        help="use the bundled lists instead of the live directories "
             "(NASDAQ: 98 names; the bundled ASX list is the full one)",
    )
    # --journal and --alert flags removed 2026-07-20 (hygiene pass): both drove
    # RETIRED systems (the old track-record journal and the legacy email
    # alerter, which read scan files the VIVEK-only pipeline no longer writes).
    # scanner/journal.py remains reachable via close_position.yml for the
    # manual swing/scalp pages only.
    parser.add_argument(
        "--out", default=str(DEFAULT_OUT),
        help="directory to publish into (<market>_vivek.json and the files beside it)",
    )
    args = parser.parse_args()

    # The bot and the data layer log what they did (opens, closes, refused
    # fills, recovered tickers) at INFO: it belongs beside the scan's own lines.
    # The decision engine stays at WARNING: it logs a SKIP line for every row it
    # passes over, up to a couple of hundred a market.
    logging.basicConfig(level=logging.INFO, format="  %(message)s", stream=sys.stdout)
    logging.getLogger("vivek_bot").setLevel(logging.WARNING)

    def tradeable(payload):
        return sum(1 for r in payload["results"] if r["grade"] in config.TRADEABLE_GRADES)

    # page-market -> (frames, universe) so the sector page can show real
    # stock-level winners/losers & rotation depth (ASX scan -> "asx" page,
    # NASDAQ scan -> "us" page).
    mover_inputs: dict[str, tuple] = {}
    # TOP100 #67. A market that THREW used to print one line and let main() run
    # to completion, so the process exited 0 — a scan that scanned nothing was
    # indistinguishable in CI from a scan that found nothing, which is the one
    # reading nobody investigates. Collected here, raised at the very END of
    # main() so every publish step below still runs (see the exit block).
    failed_markets: list[tuple[str, str]] = []

    markets = list(config.MARKETS) if (not args.market or "all" in args.market) else args.market
    for market_key in markets:
        market = config.MARKETS[market_key]
        print(f"Scanning {market.label} ...", flush=True)
        try:
            universe = load_universe(market_key, full=not args.curated)
            if args.limit:
                universe = universe[:args.limit]
            # The app is VIVEK-only: download the deep (5y) history VIVEK needs for
            # a Weekly 200 SMA, ONCE.
            dl_period = config.VIVEK_DATA_PERIOD
            print(f"  downloading {len(universe)} tickers ({dl_period}) ...", flush=True)
            # data.fetch (2026-09-28, owner: "make the VIVEK crypto scan and
            # paper bot go to the binance or bybit ... so it's all in SYNC"):
            # crypto from exchange daily klines (config.CRYPTO_DATA_SOURCE),
            # Yahoo only for coins no exchange lists; stocks unchanged.
            fresh, src_report = fetch(market_key, [u["yf"] for u in universe],
                                      period=dl_period, sweep=carried_by_yahoo(market_key),
                                      **identity_kwargs(market_key, universe))
            # Reuse last-good cached frames for tickers Yahoo dropped this run, so
            # transient throttling no longer shrinks coverage (the cache refreshes
            # with whatever we DID get). Aging is reported honestly per row.
            # A coin the identity check REFUSED is never refilled from the
            # cache: the cache would hand back the stranger it just refused.
            deep_frames, cache_stats = merge_with_cache(
                market_key, fresh, [u["yf"] for u in universe],
                refused=src_report.get("refused") or (),
                rejected_venues=src_report.get("rejected_venues"))
            cov = 100 * len(deep_frames) // max(len(universe), 1)
            reused_note = f" (+{cache_stats['reused']} cached)" if cache_stats["reused"] else ""
            low = (cov < config.SCAN_COVERAGE_LOW_PCT
                   and len(universe) > config.SCAN_COVERAGE_MIN_UNIVERSE)
            print(f"  coverage: {len(deep_frames)}/{len(universe)} ({cov}%)  "
                  f"{cache_stats['fresh']} fresh{reused_note}"
                  f"{'  !! LOW' if low else ''}", flush=True)
            # Guard: nothing fresh AND nothing cached → the source is fully blocked.
            # Skip rather than clobber yesterday's good JSON.
            if not deep_frames:
                print(f"  no data for {market_key} (download blocked/empty) - "
                      f"keeping existing JSON", flush=True)
                _record_skip(market_key)
                dry = _scan_health(market_key, published=False)
                if dry > 0:
                    print(f"  scan-health: {dry} consecutive dry run(s) for "
                          f"{market_key}", flush=True)
                continue
            # Sector movers read recent bars; the deep tail is fine for them.
            frames = {t: df.tail(config.DATA_DAILY_BARS) for t, df in deep_frames.items()}
            if market_key in ("asx", "nasdaq"):
                mover_inputs["us" if market_key == "nasdaq" else "asx"] = (frames, universe)

            # VIVEK (5.0-style 200 SMA reactions) -> <market>_vivek.json — the
            # only scan the app consumes.
            vk = scan.scan_vivek_market(market_key, out_root=args.out,
                                        universe=universe, frames=deep_frames,
                                        progress=False,
                                        from_cache=cache_stats["reused"])
            tag_sources(vk, market_key, src_report)
            # v5 payload split (owner-ruled payload diet): summary + detail
            # sidecar in one publish step. ORDER IS THE FENCE: run_market
            # below receives `vk`'s in-memory rows, and split_vivek never
            # mutates its input — the bot sees full plans regardless of what
            # the browser downloads first. scan.published() is a stamped COPY
            # (display mcap/sector, runner-only keys dropped; REFINE200 #72/#73)
            # and never mutates `vk` either.
            output.write_vivek_pair(scan.published(vk, market_key), args.out, market_key)
            _scan_health(market_key, published=True)
            # Funnel history (owner-ruled Task 2): append this publish's
            # counts to the report-only trend file. A report artefact must
            # never kill the scan, so the failure is named and the scan walks on.
            try:
                from . import funnelhistory
                funnelhistory.append(market_key, vk, args.out,
                                     trigger=funnelhistory.trigger_from_env())
            except (OSError, ValueError, TypeError, KeyError) as e:  # report-only
                print(f"  WARNING funnel history append failed: {e.__class__.__name__}: {e}")
            print(f"  vivek: {len(vk['results'])} setups ({tradeable(vk)} A+/A) | "
                  f"{vk['scanned']}/{vk['universe_size']} scanned")

            # Slim per-market companion (2026-07-20, perf): the journal page
            # only needs symbol -> price + grade/dir to mark positions, but was
            # downloading the FULL scan file (ASX ~1.2MB, NASDAQ ~1.6MB) for
            # that map. This is ~5% of the size; the full file stays canonical.
            slim = {
                "schema_version": vk["schema_version"],
                "generated_at": vk["generated_at"],
                "market": market_key,
                "prices": vk["prices"],
                # Sparse {symbol: days} — only the marks that are NOT from
                # today's session (TOP100 #24). Absent = fresh. Carried into the
                # slim file because this file IS the journal's price source: the
                # page marks every open position off it, so a fossil close was
                # being drawn as a live price with nothing on screen to say so.
                "price_age": vk.get("price_age") or {},
                "rows": {r["symbol"]: {"grade": r["grade"],
                                       "grade_raw": r.get("grade_raw"),
                                       "dir": r["dir"]}
                         for r in vk["results"]},
            }
            output.write_json(pathlib.Path(args.out) / f"{market_key}_prices.json",
                              slim, indent=None, separators=(",", ":"), newline=True)

            # Track-record journal RETIRED (owner 2026-07-09): it logged EVERY
            # armed A+/A on every timeframe with no position cap — 200+ open
            # trades whose early expectancy read as noise. The bot book
            # (A/A+ longs in its entry cells, a 60-position ceiling across all markets
            # at $2,500 a position since 2026-09-27, one per symbol, 6 per
            # sector per market) is the only track record now. vivek_journal.py stays: the backtester and the bot
            # runner import its trade-management primitives.

            # $0 forward archive (owner order 2026-08-15): persist the day's
            # result-row adjusted bars from the frames ALREADY downloaded.
            # STORAGE ONLY — nothing downstream reads it — and fail-soft: an
            # archive problem must never cost a scan.
            try:
                from . import history_archive
                ha = history_archive.update(market_key, vk["results"], deep_frames)
                if ha and ha.get("written"):
                    print(f"  history archive: {ha['written']} file(s), "
                          f"+{ha['new_bars']} bars ({ha['total_files']} names)", flush=True)
            except Exception as e:
                print(f"  WARNING: history archive skipped "
                      f"({type(e).__name__}: {e})", flush=True)

            # VIVEK execution/runner layer (Phase 1–2: dry-run + paper book).
            # Gated by VIVEK_BOT_ENABLED — a no-op (and silent) until switched on.
            # It NEVER places a live order in this phase. A crash in it lets the
            # publishes below finish, then fails the run.
            if config.VIVEK_BOT_ENABLED:
                try:
                    from .broker import vivek_run
                    # scan_at: REPORT ONLY -- the clock this scan dropped a
                    # forming bar by, for the fill's `level_asof` stamp.
                    bk = vivek_run.run_market(market_key, vk["results"], deep_frames, universe,
                                              scan_at=vk.get("generated_at"))
                    bo = sum(1 for p in bk["open"] if p.get("market") == market_key)
                    bs = sum(1 for p in bk["open"]
                             if p.get("market") == market_key and p.get("direction") == "short")
                    # A full-day exchange closure (owner, 2026-12-22): the run
                    # above priced and saved the book and booked nothing. Said
                    # HERE because this is the line a scan log always prints.
                    try:
                        shut = vivek_run.shut_all_day(market_key)
                    except Exception:       # wording only: never fail a bot run that worked
                        shut = None
                    # No price bar for the day (2026-12-22): the run above
                    # skipped as on a closure and counted the skip on the book.
                    # A dead price feed looks the same, so it is said here too.
                    try:
                        nobar = vivek_run.no_bar_note(market_key)
                    except Exception:       # wording only, as above
                        nobar = None
                    # Next-open intents (hc4-4, 2026-12-24): buys held over
                    # from after the bell, and what became of them this run.
                    try:
                        pend = vivek_run.pending_note(market_key)
                    except Exception:       # wording only, as above
                        pend = None
                    print(f"  bot book: {bo} open | {bs} short"
                          f"{' | DRY-RUN' if config.VIVEK_BOT_DRY_RUN else ''}"
                          + (f" | {market_key.upper()} is shut all day ({shut}): nothing "
                             f"opened, closed or time-stopped" if shut else "")
                          + (f" | {nobar}" if nobar else "")
                          + (f" | {pend}" if pend else ""))
                except Exception as e:
                    # REFINE200 #20. This used to print "skipped" and walk on,
                    # so a run_market crash -- the book not managed, no stop
                    # tested, no entry decided -- exited 0 and read green. The
                    # scan above is already written; the failure is recorded
                    # beside the markets that threw, so main() still runs every
                    # publish below and THEN exits non-zero, exactly as they do.
                    print(f"  bot book: FAILED ({type(e).__name__}: {e})", flush=True)
                    failed_markets.append(
                        (market_key, f"bot book: {type(e).__name__}: {e}"))
        except Exception as e:
            print(f"  ERROR scanning {market_key}: {e}", flush=True)
            # EXCEPTIONS ONLY — the deliberate `continue` above (no data
            # downloaded, keep the existing JSON) is NOT counted here, on
            # purpose. That path is a reported decision rather than a fault, it
            # is already caught on scheduled runs by scan.yml's per-market
            # assert_staged, and failing on it would turn every Yahoo-blocked
            # crypto run red under crypto_bot.yml's plain `bash -e` step.
            failed_markets.append((market_key, f"{type(e).__name__}: {e}"))

    # Sector & index dashboard (ASX + US) with an auto market read.
    from . import sectors as _sectors
    print("Fetching sector dashboard ...", flush=True)
    sec = _sectors.fetch()
    for page_key, (frames, universe) in mover_inputs.items():
        if page_key in sec["markets"]:
            _sectors.enrich(sec["markets"][page_key], frames, universe,
                            config.SECTOR_MOVER_MIN_DVOL.get(
                                page_key, config.SECTOR_MOVER_MIN_DVOL_DEFAULT),
                            market_key=page_key)
    # Keep the enrichment this run could not recompute, and the closes Yahoo no
    # longer serves (see sectors.carry_forward).
    sec_file = pathlib.Path(args.out) / "sectors.json"
    try:
        carried = _sectors.carry_forward(
            sec, json.loads(sec_file.read_text(encoding="utf-8")))
    except Exception:
        carried = 0  # no previous file / unreadable -> publish what we have
    output.write_json(sec_file, sec)
    print(f"  sectors: ASX {len(sec['markets']['asx']['sectors'])} sectors | "
          f"US {len(sec['markets']['us']['sectors'])} sectors"
          + (f" | carried {carried} field(s) forward" if carried else ""))

    # FX honesty: the ASX book is A$ while NASDAQ/crypto are US$ — the journal
    # converts ASX P&L at this rate so combined totals stop mixing currencies
    # at face value (~50% overstatement). Fail-soft: keep the last-good file.
    try:
        fx_frames = download(["AUDUSD=X"], period="5d")
        fx_df = fx_frames.get("AUDUSD=X")
        rate = float(fx_df["Close"].dropna().iloc[-1]) if fx_df is not None else None
        if rate and config.FX_AUDUSD_SANITY_MIN < rate < config.FX_AUDUSD_SANITY_MAX:
            output.write_json(pathlib.Path(args.out) / "fx.json", {
                "audusd": round(rate, 4),
                "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }, newline=True)
            print(f"  fx: AUDUSD {rate:.4f}")
    except Exception as e:
        print(f"  fx: skipped ({e})", flush=True)

    # Publish the executing bot's ACTUAL rules. The payload is built by
    # bot_rules_payload() (module level, above) so resize_book.yml can
    # republish the SAME bytes in the commit that restates the book.
    output.write_json(pathlib.Path(args.out) / "bot_rules.json", bot_rules_payload(),
                      newline=True)

    # TOP100 #67 — the exit, placed HERE rather than inside the loop on purpose.
    # Raising at the throw site would skip the sectors / FX / bot_rules
    # publishes below it, so one market's bad frame
    # would silently stop the OTHER markets' surfaces from updating: a fix that
    # costs more than the defect. Everything publishes first; the process then
    # reports what actually happened.
    #
    # Safe in both callers, checked: scan.yml runs each market as its own
    # process under `set +e` with per-market rc capture and gates on ASX and
    # NASDAQ only, so a crypto failure can never block an ASX commit.
    # crypto_bot.yml runs `python -m scanner.run --market crypto` as a plain
    # `bash -e` step, so a non-zero exit fails the crypto job — which is the
    # whole point: it was green while doing nothing.
    if failed_markets:
        # A scan that threw left its data unchanged; a "bot book:" line means
        # the scan WAS written and the paper book was not managed (#20).
        print(f"\n!! {len(failed_markets)} market(s) FAILED "
              f"- a scan failure leaves that market's data unchanged; a bot-book "
              f"failure leaves its book unmanaged:", flush=True)
        for market_key, why in failed_markets:
            print(f"    {market_key}: {why}", flush=True)
        # stdout, then exit — Actions interleaves stdout and stderr unreliably,
        # so a summary written to stderr can surface above the lines it summarises.
        raise SystemExit(1)


if __name__ == "__main__":
    main()
