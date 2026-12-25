"""Freshness watchdog (2026-07-20, Phase 5).

Closes the two silent failure classes the 2026-07-20 incident exposed:

  A. GREEN-BUT-EMPTY runs — a workflow succeeds while its output is thrown
     away (the Phase 3 staging bug ran green five times committing nothing).
     Content probes below catch the *symptom* (files stop getting fresher)
     no matter what the cause was; scripts/assert_staged.sh catches it at
     the source inside the committing workflows themselves.
  B. SKIPPED SCHEDULES — GitHub's cron is best-effort and dropped most of a
     morning's runs without any failure state existing anywhere. Run-history
     probes ask the GitHub Actions API for each critical workflow's last
     successful run: the authoritative heartbeat, already machine-readable,
     costing zero commits (a committed heartbeat would trigger a Cloudflare
     deploy every 30 minutes and require giving the kill-switch job write
     access — both rejected by design).

  (A third class — SERVICES WITH NO OUTPUT — was added 2026-07-28 for the
  cloud stop/target watcher at /api/tick, which committed nothing and could
  only be probed live. Both it and the manual journal it served were removed
  on 2026-09-21, and probe_endpoints went with them.)

Hosted as a step inside TWO existing 24/7 workflows, so there is no new cron
to be skipped: kill_switch.yml, which every finished scan wakes (2026-12-21;
its own :15/:45 cron is the fallback) and which keeps the state, and
crypto_bot.yml, which reads that state and annotates its own page.

Noise rules (the whole point — high signal, low volume):
  * State is remembered across runs (actions/cache on .cache/watchdog_state
    .json, same prefix-restore pattern as the frame cache): first detection
    alerts immediately, then ONE reminder every WATCHDOG_RENOTIFY_HOURS,
    then ONE recovery notice when it clears. Never a message per check.
  * If a workflow's latest concluded run FAILED, the watchdog stays silent
    about that workflow — GitHub already emailed the failure; this tool only
    speaks for problems that are otherwise invisible. Silent both ways: its
    open "last successful run" alarm is not called over either (probe_runs).
  * Thresholds live in scanner/config.py (config-first). They measure what
    the pipelines produce wherever they can, because GitHub's crons run hours
    late: a workflow whose own late runs prove nothing is not in
    WATCHDOG_RUNS at all (the comment there says which, and why).
  * All findings for a severity are batched into ONE message. CRITICAL goes
    to every channel in config.ALERT_CHANNELS["CRITICAL"] (incl. email and
    the ntfy phone push); WARNING skips both. Channel primitives are reused
    from alert_dispatch; send() itself is not used so existing alert
    behaviour stays untouched.

Usage:
  python -m scanner.watchdog             # probe, alert, update state
  python -m scanner.watchdog --dry-run   # probe + print only, no sends/state

Exit code is 0 even when findings exist (this is a monitor, not a gate — the
alerts ARE the signal); it is non-zero only if the watchdog itself crashes,
which must be loud too.

THE ALERTS HAD NOWHERE TO GO (REFINE200 #77, 2026-10-14). Every channel in
config.ALERT_CHANNELS is unconfigured since the 2026-08-27 Discord removal, so
the dispatch reached nobody. Two outputs now carry a finding regardless:
  * a GitHub annotation (::error:: for CRITICAL, ::warning:: below it) on the
    same first-alert / reminder cadence, so the run page names it;
  * on kill_switch.yml (WATCHDOG_RAISE=1) a CRITICAL that no channel has
    carried is raised ONCE per episode as `alarm=` in $GITHUB_OUTPUT, which
    fails that workflow's separate `watchdog-alarm` job: a red run, i.e.
    GitHub's failure email. See raise_alarm for why it is a separate job and
    not this step's exit code.

THE PHONE PUSH (2026-12-22, game plan phase 2). "ntfy" is a third channel in
the CRITICAL tier, off until the owner sets the NTFY_TOPIC secret (with none
set every line below is inert and the run is what it was). With it set:
  * a CRITICAL goes to the phone on first detection (loud), then as an
    ordinary reminder every WATCHDOG_RENOTIFY_HOURS; a finding that repeats
    (WATCHDOG_ALARM_REPEAT_DAYS) is re-sent on that cadence instead
    (_critical_push);
  * each finding a channel ACCEPTED is stamped `told` in the state. That
    stamp, not the channel being configured, is what spares it the red run
    (raise_alarm): a push the server refuses still ends as a failure email,
    and is tried again on every check until a channel takes it;
  * when it clears, the phone gets an all-clear naming only what it was told
    (the "CRITICAL_RECOVERY" route). It never hears a WARNING.
ONE HOST PUSHES: kill_switch.yml's copy, the one that keeps the memory.
crypto_bot.yml's watchdog step is not given NTFY_TOPIC, or every finding it
saw first would reach the phone twice (it cannot remember what it sent).

THE EVENTS THAT WERE GREEN RUNS (2026-12-22, game plan phase 2). Four more
kinds of finding ride the same first-alert / reminder / recovery cadence:
  * loss_guard_<market> (CRITICAL): the market's canonical book carries a
    guard stamp that reads breached, i.e. new entries are halted. A content
    probe (_guard_halt), read off the file every scan commits.
  * kill_switch_<market> (CRITICAL): the kill-switch step of the SAME job
    fired. That step commits nothing, so it leaves its verdict in the file
    named by KILL_SWITCH_RESULT (probe_kill_switch).
  * dispatch_token / dispatch_token_expired (CRITICAL, the red run repeating
    weekly): GH_DISPATCH_TOKEN's days left, read off the live /api/health on
    the host that sets WATCHDOG_SITE_HEALTH=1 (probe_token).
  * queue_wait_<workflow> (WARNING): a scan run waited too long for GitHub to
    start it, read off the jobs the run-history probe already fetched.
A probe that could NOT LOOK (no verdict file on this host, the site or GitHub's
API silent, a file in the checkout that does not read: unanswered_unread)
says nothing either way: its open findings ride through unchanged
(_hold_unjudged), named in a note, and are never "recovered" by an outage.
None of this decides anything: the guard and the kill switch act exactly as
before.

THE CHECKS THAT GOT NO ANSWER (2026-12-22). Some of the bot's checks carry on
when their answer cannot be had, and a green run was the only trace. Three are
read off what the runs already record (probe_unanswered), each a WARNING
first and CRITICAL once it stands:
  * sector_cap_<market>: the run could not give its rows a sector, so the
    per-sector cap does not see them;
  * unpriced_<market>: a held position has had no price for several runs, so
    its stop is not being tested;
  * earnings_blind_<market>: trade after trade was taken with the earnings
    lookup failed, so the days-before-results rule was not applied.

HELD SHARES WHOSE PRICE HAS QUIETLY STOPPED COMING (2026-12-22). A name can
look priced on every run and still not be (probe_held_prices):
  * no_trade_<market> (WARNING, never more): a held share shows no trade for
    whole sessions, so the price it is marked at is an old one;
  * behind_<market>: a quarter or more of a market's held names had no price
    from the day of its latest run, while others did. CRITICAL once this
    watchdog has seen it on run after run for hours: one odd run is a WARNING.
"""

import datetime as dt
import json
import math
import os
import pathlib
import urllib.error
import urllib.request

from . import config
from .time_stop import no_session

log_prefix = "watchdog:"

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATE_FILE = ROOT / ".cache" / "watchdog_state.json"

# Failure-ish conclusions GitHub already emails about -> watchdog stays quiet.
_NOISY_CONCLUSIONS = {"failure", "timed_out", "startup_failure"}


# ── small time helpers ─────────────────────────────────────────────────────────

def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _parse_ts(s: str) -> dt.datetime | None:
    """ISO timestamp (with or without offset / trailing Z) -> aware UTC."""
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc)


def _age_h(ts: dt.datetime | None, now: dt.datetime) -> float | None:
    return None if ts is None else (now - ts).total_seconds() / 3600.0


def _weekday_age_h(ts: dt.datetime, now: dt.datetime) -> float:
    """Age in hours counting only Mon-Fri (UTC) - the clock a weekday-only
    pipeline actually runs on.

    ASX and NASDAQ scan Mon-Fri, so wall-clock age balloons by ~65h over every
    weekend through no fault of the pipeline. Charging only weekday hours means
    one threshold works all week instead of one that has to be loose enough to
    survive Friday-close-to-Monday-open and is therefore useless at catching a
    source that died on Tuesday.
    """
    if now <= ts:
        return 0.0
    # Anything a month back is stale under any reading; short-circuit so a
    # garbage/epoch timestamp cannot spin this loop for thousands of days.
    raw = (now - ts).total_seconds() / 3600.0
    if raw > 24 * 31:
        return raw
    total = 0.0
    cur = ts
    while cur < now:
        midnight = (cur + dt.timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0)
        seg_end = min(midnight, now)
        if cur.weekday() < 5:
            total += (seg_end - cur).total_seconds() / 3600.0
        cur = seg_end
    return total


# ── probes ─────────────────────────────────────────────────────────────────────

def _finding(key: str, severity: str, msg: str) -> dict:
    return {"key": key, "severity": severity, "msg": msg}


def _ascii(v) -> str:
    """Text read out of a data file, safe for an ASCII-only log line."""
    return str(v).encode("ascii", "replace").decode("ascii")


def _usd(v, sign: int = 1) -> str:
    """-$4,812.33 / $120.00, or '?' for anything that is not a finite number
    (a junk figure must cost the message one '?', never the finding).
    `sign=-1` prints a limit stored as a positive number as the loss it is."""
    try:
        f = float(v) * sign
    except (TypeError, ValueError, OverflowError):
        return "?"
    if not math.isfinite(f):
        return "?"
    return f"{'-' if f < 0 else ''}${abs(f):,.2f}"


def _guard_halt_detail(name: str, g: dict) -> str:
    """What a breached guard stamp says, in one clause per breach kind. The
    figures are the stamp's own (vivek_guard.check wrote them); nothing here is
    measured or re-derived, so the message cannot disagree with the book."""
    kind = _ascii(g.get("breach_kind") or "loss limit")
    day = _ascii(g.get("day") or "date unknown")
    day_now, day_lim = _usd(g.get("session_usd")), _usd(g.get("limit_usd"), -1)
    week_now, week_lim = _usd(g.get("week_usd")), _usd(g.get("week_limit_usd"), -1)
    tail = (f"open positions are still managed and nothing was closed; the halt "
            f"lifts when a scan measures {name} back inside its limits")
    blind = g.get("unpriced") if isinstance(g.get("unpriced"), list) else []
    if kind == "daily":
        what = f"session P&L {day_now} against a daily limit of {day_lim}"
    elif kind == "weekly":
        what = f"trailing-week P&L {week_now} against a weekly limit of {week_lim}"
    elif kind == "unmeasured" and g.get("week_measured") is False and not blind:
        what = (f"the trailing week could not be measured, so the weekly limit of "
                f"{week_lim} cannot be ruled out")
        tail = "a measuring problem, not a measured loss: nothing was closed"
    elif kind == "unmeasured":
        names = ", ".join(_ascii(s) for s in blind[:8]) or "names not recorded"
        more = f" and {len(blind) - 8} more" if len(blind) > 8 else ""
        what = (f"{len(blind)} open position(s) could not be priced ({names}{more}); "
                f"valued at their stops the day could read "
                f"{_usd(g.get('worst_session_usd'))} (limit {day_lim}) and the week "
                f"{_usd(g.get('worst_week_usd'))} (limit {week_lim})")
        tail = ("a pricing problem, not a measured loss: nothing was closed, and a "
                "position with no price cannot be stopped out, so check those names")
    else:
        what = (f"session P&L {day_now} (limit {day_lim}), trailing week "
                f"{week_now} (limit {week_lim})")
    return f" ({kind}, stamped by the {day} scan): {what} - {tail}"


def _guard_halt(market: str, doc) -> dict | None:
    """The loss-guard halt a market's canonical book records, as a finding.

    vivek_run stamps `guard[<market>]` on every non-dry run of that market:
    `breached` once the day's or the trailing week's P&L is past its limit, or
    (`breach_kind` "unmeasured") once the part it could not measure could carry
    a window past on its own stops. A breach halts NEW entries for that market
    and was a green run that reached nobody (2026-12-22, phase 2). The stamp is
    read AS IT STANDS, exactly as the status lamp and /api/health read it
    (truthy `breached`), so the watchdog and the lamp cannot disagree: the
    finding opens on the scan that halted, stays open while the newest stamp
    still says so (a weekend included: nothing has measured the market back
    inside its limits), and recovers on the first scan that does.

    Never raises, and never loses a halt to a bad figure: a breached stamp is
    ALWAYS a finding, with a plain message if the detail cannot be read. Fails
    QUIET on a book with no guard block or one that is not a mapping (a fresh
    book, a hand-built fixture): no finding out of a shape error.
    """
    guard = doc.get("guard") if isinstance(doc, dict) else None
    g = guard.get(market) if isinstance(guard, dict) else None
    if not isinstance(g, dict) or not g.get("breached"):
        return None
    name = market.upper()
    try:
        detail = _guard_halt_detail(name, g)
    except Exception:                                              # noqa: BLE001
        detail = " - its stamp could not be read in full; open the journal page"
    return _finding(
        f"loss_guard_{market}", config.ALERT_SEVERITY.get("vivek_guard", "CRITICAL"),
        f"{name} loss guard has HALTED new entries{detail}")


def probe_content(root: pathlib.Path, now: dt.datetime) -> list[dict]:
    """Timestamps already inside committed files. Catches green-but-empty runs
    regardless of cause: if output stops getting fresher, these fire."""
    out: list[dict] = []

    # THE money path: is the track record being maintained? Every non-dry bot
    # run re-stamps updated_at; crypto runs hourly 24/7, so >4h = stalled.
    #
    # FRESHNESS IS READ OFF THE CANONICAL PER-MARKET FILES, NOT THE COMBINED ONE
    # (2026-07-28). journal/vivek_bot_book.json is DERIVED - book layout v2 made
    # journal/vivek_bot_book.<market>.json the files a run actually writes, and
    # the combined view is regenerated from them. `vivek_run --rebuild-combined`
    # stamps the derived file with the wall clock of the REBUILD, so the probe
    # this replaces was satisfied by the act of rebuilding, whatever it
    # rebuilt from. A run that scanned nothing, or scanned and saved nothing,
    # still refreshed the number being checked. That is a staleness detector
    # that its own pipeline resets, which is the one shape of monitor that is
    # worse than no monitor: it reports health it has not measured.
    book = root / "journal" / "vivek_bot_book.json"
    combined_ts = None
    if not book.exists():
        out.append(_finding("book_missing", "CRITICAL",
                            "journal/vivek_bot_book.json MISSING - the track "
                            "record file is gone; restore from git/backups"))
    else:
        try:
            combined_ts = _parse_ts(json.loads(
                book.read_text(encoding="utf-8")).get("updated_at"))
        except Exception as e:
            out.append(_finding("book_unreadable", "CRITICAL",
                                f"combined book unreadable ({e}) - see "
                                f"--verify / OPERATIONS.md"))

    # Freshest canonical write across all markets == "some run saved the
    # book". Missing per-market files are not an error on their own: a
    # market that has never run has nothing to write. Read whether or not the
    # combined view is there: a halt or a dead scan clock does not end with it.
    ages: dict[str, float] = {}
    stamps: dict[str, dt.datetime] = {}
    newest: dt.datetime | None = None
    for market in config.MARKETS:
        mf = root / "journal" / f"vivek_bot_book.{market}.json"
        if not mf.exists():
            continue
        try:
            doc = json.loads(mf.read_text(encoding="utf-8"))
            ts = _parse_ts(doc.get("updated_at"))
        except Exception:
            out.append(_finding(f"book_unreadable_{market}", "CRITICAL",
                                f"canonical book vivek_bot_book.{market}.json "
                                f"unreadable - see --verify / OPERATIONS.md"))
            continue
        # A loss-guard halt is read off the same file, whatever its age:
        # the stamp is the guard's last word on this market (2026-12-22).
        halt = _guard_halt(market, doc)
        if halt:
            out.append(halt)
        age_m = _age_h(ts, now)
        if age_m is None:
            continue
        ages[market] = age_m
        stamps[market] = ts
        if ts is not None and (newest is None or ts > newest):
            newest = ts

    if not ages:
        # Not one canonical file is there, or not one gives a save time: layout
        # v2 says the per-market files ARE the book, so this is not "no runs yet".
        out.append(_finding("book_canonical_missing", "CRITICAL",
                            "no journal/vivek_bot_book.<market>.json is there, "
                            "or none can be read - they ARE the track record and "
                            "the combined book is only derived from them; run "
                            "--verify, see OPERATIONS.md Runbook 2"))
    else:
        age = min(ages.values())
        if age > config.WATCHDOG_BOOK_MAX_AGE_H:
            detail = ", ".join(f"{m} {a:.1f}h" for m, a in sorted(ages.items()))
            out.append(_finding("book_stale", "CRITICAL",
                                f"bot book updated_at is {age:.1f}h old "
                                f"(limit {config.WATCHDOG_BOOK_MAX_AGE_H:.0f}h) - "
                                f"no run has saved the track record recently "
                                f"[{detail}]"))

        # EACH STOCK MARKET ON ITS OWN CLOCK (NEXT100 #13, 2026-11-03).
        # The min() above asks "did ANY run save the book?", and crypto's
        # hourly run answers yes 24/7 -- so a dead ASX or NASDAQ clock never
        # reached it, while their rows' stops and time stops fire only in
        # an in-session scan. Each stock market is judged on its OWN
        # canonical book's updated_at: _save_market_book stamps it on every
        # non-dry run of that market, after the run has marked the book and
        # run its stops (so it is the stamp of the thing at stake, not just
        # of a publish), and no other market's run touches it. The site's
        # twin (functions/api/health.js) cannot see journal/, so it reads
        # the market's published prices sidecar, which the same scan writes
        # a minute earlier. Measured in SESSION hours, so the night and the
        # weekend never count. Crypto keeps the rule above.
        for market in config.MARKET_SCAN_WINDOWS:
            ts = stamps.get(market)
            if ts is None:
                continue
            sh = market_session_hours(market, ts, now)
            limit = config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H
            if sh > limit:
                out.append(_finding(
                    f"scan_stale_{market}", "CRITICAL",
                    f"{market.upper()} book last saved by a scan "
                    f"{ts:%Y-%m-%d %H:%M} UTC - {sh:.1f} hours of its own "
                    f"trading session ago (limit {limit:.0f}h) - no "
                    f"in-session scan is running its stops and time stops"))

        # The combined view running AHEAD of every file it is derived from
        # means a rebuild ran with no scan behind it - harmless in itself,
        # and the exact thing that used to hide the finding above.
        if (combined_ts is not None and newest is not None
                and (combined_ts - newest).total_seconds() / 3600.0
                > config.WATCHDOG_BOOK_MAX_AGE_H):
            lead = (combined_ts - newest).total_seconds() / 3600.0
            out.append(_finding(
                "book_combined_ahead", "WARNING",
                f"combined book is {lead:.1f}h NEWER than the freshest "
                f"canonical per-market file - a --rebuild-combined ran "
                f"without a scan behind it; the combined view is fresh, "
                f"the data in it is not"))

    # A stock market whose in-session runs keep finding no price bar for the
    # day (2026-12-22): read off each canonical book, on its own clock.
    out += probe_no_bar(root, now)

    # Checks that got no answer, so the run carried on without them
    # (2026-12-22): the sector cap, a held row's stop, the earnings buffer.
    out += probe_unanswered(root)

    # Crypto scan output: generated_at is wall-clock at scan time, hourly 24/7.
    cv = root / "public" / "data" / "crypto_vivek.json"
    if cv.exists():
        try:
            age = _age_h(_parse_ts(json.loads(
                cv.read_text(encoding="utf-8")).get("generated_at")), now)
            if age is not None and age > config.WATCHDOG_CRYPTO_SCAN_MAX_AGE_H:
                out.append(_finding(
                    "crypto_scan_stale", "WARNING",
                    f"crypto_vivek.json generated {age:.1f}h ago (limit "
                    f"{config.WATCHDOG_CRYPTO_SCAN_MAX_AGE_H:.0f}h) - crypto "
                    f"pipeline output is not refreshing"))
        except Exception:
            out.append(_finding("crypto_scan_unreadable", "WARNING",
                                "crypto_vivek.json unreadable"))

    # PhaseMap nightly: run_date is a date; >=2 days behind = a missed night
    # plus a full day (alerts the following morning, never intra-day noise).
    lags = [(now.date() - d).days for d in _phasemap_days(root) if d]
    if lags and max(lags) >= config.WATCHDOG_PHASEMAP_MAX_LAG_DAYS:
        out.append(_finding(
            "phasemap_stale", "WARNING",
            f"PhaseMap latest.json is {max(lags)} days behind - the nightly "
            f"has not produced a fresh snapshot"))

    # Ticker rosters: data/universe_cache/<market>.json is re-stamped by every
    # successful directory fetch, and load_universe() silently falls back to it
    # when the fetch dies. That fallback is right - a scan on a day-old roster
    # beats no scan - but it made a DEAD source (asx.com.au, 2026-07-25) look
    # exactly like a flaky one for three days. Absent file stays silent: a fresh
    # clone or a market that has never been scanned is not a fault.
    for m in config.MARKETS:
        f = root / "data" / "universe_cache" / f"{m}.json"
        if not f.exists():
            continue
        try:
            ts = _parse_ts(json.loads(f.read_text(encoding="utf-8")).get("saved_at"))
        except Exception:
            out.append(_finding(f"universe_unreadable_{m}", "WARNING",
                                f"data/universe_cache/{m}.json unreadable"))
            continue
        if ts is None:
            continue
        wall = _age_h(ts, now)
        if m == "crypto":
            age, limit, unit = wall, config.WATCHDOG_UNIVERSE_CRYPTO_MAX_AGE_H, "h"
        else:
            age = _weekday_age_h(ts, now)
            limit, unit = config.WATCHDOG_UNIVERSE_MAX_AGE_H, "h of weekday time"
        if age > limit:
            out.append(_finding(
                f"universe_stale_{m}", "WARNING",
                f"{m.upper()} ticker roster last refreshed {wall:.0f}h ago "
                f"({age:.0f}{unit}, limit {limit:.0f}) - the directory fetch is "
                f"failing or no scan is running, so the universe is frozen and "
                f"new listings cannot appear"))

    # Backups: newest timestamped dir. No dirs at all -> the run-history probe
    # owns that case (first backup may simply not have happened yet).
    age = _age_h(_newest_backup(root), now)
    if age is not None and age > config.WATCHDOG_BACKUP_MAX_AGE_H:
        out.append(_finding(
            "backup_stale", "CRITICAL",
            f"newest backup is {age:.1f}h old (limit "
            f"{config.WATCHDOG_BACKUP_MAX_AGE_H:.0f}h) - the track "
            f"record is not being snapshotted"))

    # Exchange closures (2026-12-22): the bot books nothing on a day listed in
    # config.MARKET_HOLIDAYS, and a table that has run out fails in silence -
    # past a market's last listed day every weekday reads as a session, and only
    # the no-price-bar check (VIVEK_BOT_SKIP_NO_BAR_TODAY) then keeps the bot from
    # trading the next Christmas at the last session's close. ONE
    # finding for the whole table while there is still time to add the next
    # year (the markets are extended together, so it names them all: one red
    # run, not one per market), and a SECOND key once a market's last listed
    # closure is behind us or cannot be read, so the lapse itself is a new
    # episode and a second red run.
    # The markets walked are the ones WITH A SESSION (VIVEK_JOURNAL_SESSION),
    # never the table's own keys: an emptied table, or one that has lost a
    # market, is the worst lapse and must not read as nothing to check. A
    # key the gate cannot match (it tests day.isoformat() membership, so
    # "20280103" or a typo never matches) makes that market unreadable too.
    today, ends = now.date(), {}
    table = config.MARKET_HOLIDAYS if isinstance(config.MARKET_HOLIDAYS, dict) else {}
    for m in (k for k, hours in config.VIVEK_JOURNAL_SESSION.items() if hours):
        days = table.get(m)
        try:
            # a dict of ISO dates. A LIST of dates still answers the gate's
            # membership test, but shut_all_day indexes it by date (a TypeError
            # on the closure day, failing that bot run) and bot_rules_payload
            # calls dict() on it (a ValueError on every scan)
            if not isinstance(days, dict) or not days \
                    or any(dt.date.fromisoformat(k).isoformat() != k for k in days):
                raise ValueError(m)
            ends[m] = dt.date.fromisoformat(max(days))
        except (TypeError, ValueError):
            ends[m] = None
    listed = ", ".join(f"{m.upper()} {last.isoformat() if last else 'none readable'}"
                       for m, last in ends.items())
    todo = "for every market to config.MARKET_HOLIDAYS (scanner/config.py)"
    lapsed = [m.upper() for m, last in ends.items() if last is None or last < today]
    if lapsed:
        out.append(_finding(
            "holiday_table_lapsed", "CRITICAL",
            f"the exchange-closure table has run out or cannot be read for {' and '.join(lapsed)} "
            f"(last listed closures: {listed}) - only the no-price-bar check now "
            f"keeps the bot from trading on days "
            f"{'those markets are' if len(lapsed) > 1 else 'that market is'} shut. "
            f"Add the coming year's closures {todo}"))
    left = [(last - today).days for last in ends.values() if last is not None and last >= today]
    if left and min(left) <= config.WATCHDOG_HOLIDAY_TABLE_MIN_DAYS:
        when = "today" if min(left) == 0 else f"in {min(left)} day(s)"
        out.append(_finding(
            "holiday_table", "CRITICAL",
            f"the exchange-closure table runs out {when} (last listed closures: {listed}) - "
            f"past them only the no-price-bar check keeps the bot from trading on a shut day. "
            f"Add next year's closures "
            f"{todo}"))
    return out


def _phasemap_days(root: pathlib.Path) -> list:
    """Each market's PhaseMap run_date, None where its file does not give one."""
    days = []
    for market in config.MARKETS:
        f = root / "public" / "data" / "phasemap" / market / "latest.json"
        try:
            days.append(dt.date.fromisoformat(str(json.loads(
                f.read_text(encoding="utf-8")).get("run_date"))))
        except Exception:                                          # noqa: BLE001
            days.append(None)
    return days


def _newest_backup(root: pathlib.Path) -> dt.datetime | None:
    """When the newest backups/<stamp>/ was taken, or None when none says."""
    try:
        dated = sorted(d.name for d in (root / "backups").iterdir()
                       if d.is_dir() and len(d.name) == 19 and d.name[4] == "-")
        # dir names are %Y-%m-%dT%H-%M-%S (dashes in the time part)
        return dt.datetime.strptime(
            dated[-1], "%Y-%m-%dT%H-%M-%S").replace(tzinfo=dt.timezone.utc)
    except (OSError, IndexError, ValueError):
        return None


def _open_session_hours(market: str, start: dt.datetime, end: dt.datetime) -> float:
    """market_session_hours, less the hours that fall on a day
    config.MARKET_HOLIDAYS lists as shut for `market`.

    For the no-bar record only. A run on a listed closure is not in session, so
    it can neither add to the record nor clear it: to that record a closure is
    a second weekend, and counting its hours would turn one late skip on
    Christmas Eve into a red run on Christmas Day. A table that cannot be read
    gives the plain reading: louder, never quieter.
    """
    plain = market_session_hours(market, start, end)
    if not plain > 0:
        return 0.0
    from zoneinfo import ZoneInfo
    try:
        table = config.MARKET_HOLIDAYS if isinstance(config.MARKET_HOLIDAYS, dict) else {}
        listed = table.get(market) or ()
        tz = ZoneInfo(config.MARKET_SCAN_WINDOWS[market][0])
        day, last = start.astimezone(tz).date(), end.astimezone(tz).date()
        shut_h = 0.0
        for _ in range(SESSION_WALK_DAYS):
            if day > last:
                break
            if day.isoformat() in listed:
                lo = dt.datetime.combine(day, dt.time.min, tzinfo=tz)
                hi = dt.datetime.combine(day + dt.timedelta(days=1), dt.time.min, tzinfo=tz)
                shut_h += market_session_hours(market, max(start, lo), min(end, hi))
            day += dt.timedelta(days=1)
    except Exception:                                              # noqa: BLE001
        return plain
    return max(plain - shut_h, 0.0)


def probe_no_bar(root: pathlib.Path, now: dt.datetime) -> list[dict]:
    """`no_bar_<market>`: a stock market's in-session bot runs keep finding no
    price bar for the day (2026-12-22).

    The bot treats such a run as a shut market (vivek_run.no_bar_today): it
    opens, closes and time-stops nothing. That is right for a closure no
    calendar lists, and it is exactly what a price feed that has stopped
    returning the day's bar looks like too -- under which every stop sits
    untested while every run is green and the book's updated_at keeps moving,
    so scan_stale_<market> never fires. The run counts each skip on its own
    canonical book (top-level `no_bar`: runs in a row, `first` and `last` in
    UTC; the first in-session run with a bar removes it) and this reads it.

    Silent while the skipping has lasted under
    config.WATCHDOG_NO_BAR_WARN_SESSION_H hours of the market's own session
    since its first run (one early scan before any name has traded is normal),
    a WARNING from there, CRITICAL (a red run) once it has lasted more than
    config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H and a second run has found the
    same; recovered when the record is gone. The hours run to now, so ONE
    skipped run with nothing after it is a scan clock that stopped, not a feed
    that failed for hours: scan_stale_<market> goes red for that, and this
    stays a WARNING that says no run has looked again. A missing book says
    nothing here, an unreadable one is book_unreadable_<market>'s to report, and
    a record with no usable `first` is ignored: fail quiet, as the session clock
    itself does.
    """
    out: list[dict] = []
    for market in config.MARKET_SCAN_WINDOWS:
        try:
            doc = json.loads((root / "journal" / f"vivek_bot_book.{market}.json")
                             .read_text(encoding="utf-8"))
            found = _no_bar_finding(market, doc.get("no_bar") if isinstance(doc, dict) else None, now)
        except Exception:                                          # noqa: BLE001
            continue        # no book, or a record no reading can be made of
        if found:
            out.append(found)
    return out


def _no_bar_finding(market: str, rec, now: dt.datetime) -> dict | None:
    """One market's `no_bar` record -> its finding, or None while it is silent
    (see probe_no_bar). Only `first` has to be readable."""
    if not isinstance(rec, dict):
        return None
    first = _parse_ts(rec.get("first"))
    if first is None:
        return None
    lasted = _open_session_hours(market, first, now)
    limit = config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H
    if lasted < config.WATCHDOG_NO_BAR_WARN_SESSION_H:
        return None
    try:
        runs = int(rec.get("runs"))
    except Exception:                                              # noqa: BLE001
        runs = "?"                      # unreadable stays as loud as many
    try:
        last = _parse_ts(rec.get("last"))
    except Exception:                                              # noqa: BLE001
        last = None
    latest = f"{last:%Y-%m-%d %H:%M} UTC" if last is not None else "unknown"
    if runs == 1:
        seen = (f"1 in-session bot run found no price bar for the day "
                f"({first:%Y-%m-%d %H:%M} UTC) and none has looked again in the "
                f"{lasted:.1f} hours of its own trading session since (red past "
                f"{limit:.0f}h only once a second run finds the same)")
    else:
        seen = (f"{runs} in-session bot run(s) in a row found no price "
                f"bar for the day (first {first:%Y-%m-%d %H:%M} UTC, latest {latest}; "
                f"{lasted:.1f} hours of its own trading session, red past {limit:.0f}h)")
    return _finding(
        f"no_bar_{market}", "CRITICAL" if lasted > limit and runs != 1 else "WARNING",
        f"{market.upper()}: {seen} - "
        f"nothing is opened, closed or time-stopped while it lasts. Either the "
        f"market is shut on a day the closure table does not list (add the date "
        f"to config.MARKET_HOLIDAYS in scanner/config.py), or the price feed is "
        f"not returning the day's bar (stops are untested until it does)")


def probe_held_prices(root: pathlib.Path, unjudged: set | None = None,
                      state: dict | None = None) -> list[dict]:
    """`no_trade_<market>` and `behind_<market>`: held shares whose price has
    quietly stopped coming (2026-12-22). Every run marks such a row like any
    other, so nothing on it reads as a fault.

    Read off each stock market's canonical book and measured to its latest
    RUN, never to now: a scan clock that has died adds nothing here, because
    scan_stale_<market> is the one that says it. A night, a weekend and a listed
    closure add nothing either. Crypto is outside both.

    `state` is the watchdog's memory of what is already open. The book says how
    many names are behind on ONE run and not since when, so `behind` goes red on
    how long this watchdog has been seeing it (_behind_finding); without the
    memory it stays a WARNING.

    Reads, never decides. A book that is missing, unreadable or the wrong shape
    leaves both keys unjudged (_hold_unjudged), so an open finding is neither
    announced as over nor raised a second time. While the WHOLE market has no
    bar, `behind` is unjudged too: no_bar_<market> is that fault's own alarm.
    And while the feed is at fault either way, a name whose bars have only
    stopped is not judged: that is the feed's doing as likely as the share's.
    """
    unjudged = set() if unjudged is None else unjudged
    out: list[dict] = []
    for market in config.MARKET_SCAN_WINDOWS:
        no_trade, behind = f"no_trade_{market}", f"behind_{market}"
        try:
            doc = json.loads((root / "journal" / f"vivek_bot_book.{market}.json")
                             .read_text(encoding="utf-8"))
            rows = [p for p in doc["open"] if isinstance(p, dict)]
            at = _parse_ts(doc["updated_at"]).astimezone(dt.timezone.utc)
            seen = (state or {}).get(behind)
            late = None if doc.get("no_bar") else _behind_finding(
                behind, market, rows, at, _parse_ts(seen.get("first")) if isinstance(seen, dict) else None)
            fault = bool(doc.get("no_bar") or late)
            quiet = _no_trade_finding(no_trade, market, rows, at, fault)
        except Exception:                                          # noqa: BLE001
            unjudged.update((no_trade, behind))
            continue
        if doc.get("no_bar"):
            unjudged.add(behind)
        if fault and not quiet:
            unjudged.add(no_trade)
        out += [f for f in (quiet, late) if f]
    return out


def _iso_day(v) -> dt.date | None:
    """A stored YYYY-MM-DD as a date, or None for anything else."""
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _say_day(day: dt.date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


def _days_ran(rows: list) -> set:
    """The days a run marked the book on (`day_marks`). It is what tells a run
    from a hand close, which saves the book too, with no price behind it."""
    return {d for p in rows for d in (p.get("day_marks") or {})}


def _no_trade_finding(key: str, market: str, rows: list, at: dt.datetime,
                      fault: bool = False) -> dict | None:
    """A held share that has stopped trading. Either its run stamped the day it
    last traded (`last_trade_day`, off bars of volume 0), or its bars have simply
    ended: a row that is priced run after run off one old bar (`last_mark_day`).
    The second is not read while the feed itself is at `fault`, nor off a row
    with no price at all (unpriced_<market>).

    Counted in the market's own FULL sessions between that day and the day of
    its latest run. WARNING only: it needs his eyes, not an alarm at night, and
    an ordinary halt ends by itself."""
    from zoneinfo import ZoneInfo
    today = at.astimezone(ZoneInfo(config.MARKET_SCAN_WINDOWS[market][0])).date()
    run_day = max((d for d in map(_iso_day, _days_ran(rows)) if d and d <= today), default=today)
    quiet = []
    for p in rows:
        last, said = _iso_day(p.get("last_trade_day")), "last trade"
        if last is None and not fault and not p.get("unpriced_runs"):
            last, said = _iso_day(p.get("last_mark_day")), "last price bar"
        if last is None:
            continue
        missed = sum(1 for i in range(1, (run_day - last).days)
                     if not no_session(market, last + dt.timedelta(days=i)))
        if missed >= config.WATCHDOG_NO_TRADE_SESSIONS:
            mark = p.get("last_mark")                       # the feed's 1.85000002 is 1.85 to a person
            mark = f"{mark:.6g}" if isinstance(mark, (int, float)) else mark
            quiet.append((-missed, f"{p.get('symbol') or '?'} ({said} {_say_day(last)}, {missed} "
                                   f"sessions without one since, marked at {mark})"))
    if not quiet:
        return None
    return _finding(
        key, "WARNING",
        f"{market.upper()}: {len(quiet)} held share(s) show no trade for "
        f"{config.WATCHDOG_NO_TRADE_SESSIONS} full sessions or more: "
        f"{_few([said for _, said in sorted(quiet)])}. The price on the row is the last one the "
        f"feed gave, so its stop cannot be hit until it trades again, and a time stop would "
        f"sell it at that price. What to do: look up its announcements. A trading halt ends by "
        f"itself, and the first run that sees a trade clears this. If it has stopped for good "
        f"(taken over, suspended, delisted), ask Claude to close that one trade: the journal "
        f"page's Emergency close closes every trade at once, or the quiet ones you pick")


def _behind_finding(key: str, market: str, rows: list, at: dt.datetime,
                    seen: dt.datetime | None = None) -> dict | None:
    """The feed served some held names and left others out: a share of the open
    rows whose `last_mark_day` is older than the day of the market's latest run
    (an unpriced row keeps the day it had). A run before the scan window opens
    is judged on the session before it, since most names have no bar yet then.

    `seen` is when this finding was first seen (the watchdog's own memory). The
    red line counts the market's session hours from there to the latest run: a
    row can lose a bar it had an hour ago, so the book alone cannot say how long
    this has stood, and one odd run in the afternoon must not read as a day's."""
    from zoneinfo import ZoneInfo
    tz_name, lo, _ = config.MARKET_SCAN_WINDOWS[market]
    local = at.astimezone(ZoneInfo(tz_name))
    ran, run_day = _days_ran(rows), local.date()
    if local.hour * 60 + local.minute < lo:
        run_day -= dt.timedelta(days=1)
    for _ in range(SESSION_WALK_DAYS):
        if run_day.isoformat() in ran and not no_session(market, run_day):
            break
        run_day -= dt.timedelta(days=1)
    else:
        return None
    behind = sorted(str(p.get("symbol") or "?") for p in rows
                    if (day := _iso_day(p.get("last_mark_day"))) is not None and day < run_day)
    need = max(config.WATCHDOG_BEHIND_MIN_NAMES,
               math.ceil(config.WATCHDOG_BEHIND_MIN_SHARE * len(rows)))
    if len(behind) < need:
        return None
    lasted = _open_session_hours(market, seen, at)
    limit = config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H
    return _finding(
        key, "CRITICAL" if lasted > limit else "WARNING",
        f"{market.upper()}: {len(behind)} of {len(rows)} held names had no price from "
        f"{_say_day(run_day)} at the latest run ({at:%Y-%m-%d %H:%M} UTC): {_few(behind)}. "
        f"That run tested their stops on an earlier day's price or not at all "
        f"({lasted:.1f} hours of the market's own session since this was first seen, red past "
        f"{limit:.0f}h). What to do: the price feed is leaving names out, which mostly passes by "
        f"itself. Tap SCAN for that market, and ask Claude to look if this goes red. It clears "
        f"on the first run with fewer than {need} behind")


def _count(v) -> int:
    """A whole number above zero read out of a data file; 0 for anything else.
    A junk figure must never raise, nor become a finding of its own."""
    try:
        return max(int(v), 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _when(v) -> str:
    """A stored UTC stamp as a message prints it, or 'unknown'."""
    try:
        t = _parse_ts(v)
    except Exception:                                              # noqa: BLE001
        t = None
    return f"{t:%Y-%m-%d %H:%M} UTC" if t is not None else "unknown"


def _few(names: list, limit: int = 8) -> str:
    """The first `limit` names, and how many more there are."""
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(_ascii(n) for n in names[:limit]) + more


def _unanswered_records(root: pathlib.Path) -> dict:
    """{finding key: what it is judged on} for every finding read off a file in
    the checkout, probe_content's own included. None = nothing there to judge:
    the file or the record in it is missing, unreadable or the wrong shape.
    A NEW FINDING READ OFF A FILE ADDS ITS LINE HERE, or one bad read ends it.
    Not here: book_missing and book_canonical_missing (a file that is not there
    IS their answer), probe_held_prices and probe_kill_switch (each says so
    itself)."""
    out: dict = {}

    def read(*parts, unread: str = "") -> dict:
        """The file as a mapping, {} when it is not one. `unread` is the finding
        that says so: it is over once the file reads, not once it has gone."""
        f = root.joinpath(*parts)
        if unread:
            out[unread] = f.exists() or None
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except Exception:                                          # noqa: BLE001
            return {}
        return doc if isinstance(doc, dict) else {}

    def stamp(doc: dict, field: str):
        """The time an age is counted from, None when it is not a time."""
        return None if _when(doc.get(field)) == "unknown" else doc[field]

    fail_open = read("public", "data", "bot_rules.json").get("fail_open")
    for market in config.MARKETS:
        rec = fail_open.get(market) if isinstance(fail_open, dict) else None
        book = read("journal", f"vivek_bot_book.{market}.json", unread=f"book_unreadable_{market}")
        rows = book.get("open") if isinstance(book.get("open"), list) else None
        out[f"sector_cap_{market}"] = rec if isinstance(rec, dict) else None
        out[f"unpriced_{market}"] = rows
        out[f"earnings_blind_{market}"] = None if rows is None else [rows, book.get("closed")]
        # A book that reads and holds no `no_bar` HAS answered: no skip is standing.
        skips = book.get("no_bar")
        first = skips.get("first") if isinstance(skips, dict) else None
        lost = skips is not None and _when(first) == "unknown"
        out[f"no_bar_{market}"] = None if rows is None or lost else [skips]
        # The guard stamps every run, halted or not: no stamp is no word on it.
        guard = book.get("guard")
        verdict = guard.get(market) if isinstance(guard, dict) else None
        out[f"loss_guard_{market}"] = verdict if isinstance(verdict, dict) else None
        out[f"scan_stale_{market}"] = stamp(book, "updated_at")
        roster = read("data", "universe_cache", f"{market}.json", unread=f"universe_unreadable_{market}")
        out[f"universe_stale_{market}"] = stamp(roster, "saved_at")
    # The newest of the three books decides, so one of them is an answer ...
    out["book_stale"] = any(out[f"scan_stale_{m}"] for m in config.MARKETS) or None
    combined = read("journal", "vivek_bot_book.json", unread="book_unreadable")
    out["book_combined_ahead"] = out["book_stale"] and stamp(combined, "updated_at")
    crypto = read("public", "data", "crypto_vivek.json", unread="crypto_scan_unreadable")
    out["crypto_scan_stale"] = stamp(crypto, "generated_at")
    # ... and the market furthest behind decides here, so it takes all three.
    out["phasemap_stale"] = all(_phasemap_days(root)) or None
    out["backup_stale"] = _newest_backup(root)
    return out


def unanswered_unread(root: pathlib.Path) -> set[str]:
    """The keys above with nothing to judge this run. run() holds their open
    findings as they were (_hold_unjudged): a file nobody could read must
    neither announce a standing fault as over nor, once it reads again, raise a
    second red run for it."""
    return {key for key, seen in _unanswered_records(root).items() if seen is None}


def probe_unanswered(root: pathlib.Path) -> list[dict]:
    """Checks that got no answer, so the run carried on without them behind a
    green tick (2026-12-22): sector_cap_<market>, unpriced_<market> and
    earnings_blind_<market>.

    Each is read off what the runs themselves record -- bot_rules.json
    `fail_open`, the open rows' `unpriced_runs`, the fills' `earnings` stamps
    -- and counted in RUNS or TRADES, never hours, so there is no clock here: a
    night, a weekend and a listed closure add nothing, and no new run at all is
    scan_stale_<market>'s to say. Each recovers when the next record says the
    check answered. One finding per market, naming everything open in it.

    Reads, never decides. A file that is missing, unreadable or the wrong shape
    makes no finding (an unreadable book is book_unreadable_<market>'s) and
    ends none (unanswered_unread), and one market's junk never costs another
    its finding. A check that breaks says so under its own key, so it can
    neither fall silent nor be taken for the all-clear.
    """
    records = _unanswered_records(root)
    out: list[dict] = []
    for market in config.MARKETS:
        for name, judge in (("sector_cap", _sector_cap_finding), ("unpriced", _unpriced_finding),
                            ("earnings_blind", _earnings_blind_finding)):
            seen = records[f"{name}_{market}"]
            if seen is None:
                continue
            try:
                found = judge(market, seen)
            except Exception as e:                                 # noqa: BLE001
                found = _finding(f"{name}_{market}", "WARNING",
                                 f"{market.upper()}: the watchdog's {name} check failed on what the "
                                 f"last run recorded ({type(e).__name__}), so nothing is known about "
                                 f"it either way - the fault is in scanner/watchdog.py")
            if found:
                out.append(found)
    return out


def _sector_cap_finding(market: str, rec) -> dict | None:
    """The market's last in-session run could not give its rows a sector, and
    a row with no sector is outside the per-sector cap (`fail_open`: the step
    raised, or most of the list came out blank).

    A WARNING on one such run, CRITICAL from config.WATCHDOG_SECTOR_CAP_MAX_RUNS
    in a row (run.py counts them on the record). Stock markets only: crypto's
    buckets are read off the coin's own symbol (vivek_bot._sector_key), so
    nothing is let down there when this fails.
    """
    if market not in config.MARKET_SCAN_WINDOWS or not isinstance(rec, dict):
        return None
    raised, blank = bool(rec.get("sector_merge_failed")), _count(rec.get("sector_rows_blank"))
    if not raised and not blank:
        return None
    runs = max(_count(rec.get("sector_cap_off_runs")), 1)
    limit = config.WATCHDOG_SECTOR_CAP_MAX_RUNS
    rows, fills = rec.get("sector_rows"), _count(rec.get("fills"))
    seen = (f"{blank} of the {_count(rows)} names the latest run looked at had none"
            if isinstance(rows, int) else "how many is not recorded")
    took = (f"{_count(rec.get('blank_sector'))} of the {fills} trade(s) it opened went in outside it"
            if fills else "it opened no trade")
    if raised:
        what, ends = "The step that gives each name its sector failed", "that step works again"
        todo = ("open the latest scan run on GitHub, search its log for 'sector merge "
                "skipped' (that line names the error) and ask Claude to fix it")
    else:
        what, ends = "Most of the list came out with no sector", "most names have one again"
        # NASDAQ's ticker list ships no sector, so the map is its only source;
        # the ASX's come with the exchange's own list (scanner/universe.py).
        todo = ("data/sector_map.json, the only place NASDAQ sectors come from, is damaged "
                "or has shrunk: ask Claude to put the last good copy back from git"
                if market == "nasdaq" else
                f"the exchange's own company list came back without its sectors "
                f"(data/universe_cache/{market}.json is the last copy): ask Claude to look")
    return _finding(
        f"sector_cap_{market}", "CRITICAL" if runs >= limit else "WARNING",
        f"{market.upper()}: the cap of {config.VIVEK_BOT_MAX_PER_SECTOR} positions per "
        f"sector cannot see every name. {what} on {runs} in-session bot run(s) in a "
        f"row (first {_when(rec.get('sector_cap_off_since') or rec.get('at'))}, latest "
        f"{_when(rec.get('at'))}; red from {limit}), and a name with no sector is "
        f"outside the cap: {seen}, and {took}. One sector can be overfilled until "
        f"{ends}, which clears this. What to do: {todo}")


def _unpriced_finding(market: str, rows) -> dict | None:
    """Held positions the last runs could not price: the row is not marked and
    neither its stop nor its time stop is tested (`unpriced_runs`, counted by
    vivek_run on the row and dropped by the first run with a price).

    The loss guard speaks only once enough of them together could carry a
    limit at their stops, so one or two frozen rows were a log line. A WARNING
    from config.WATCHDOG_UNPRICED_WARN_RUNS runs in a row, CRITICAL from
    config.WATCHDOG_UNPRICED_MAX_RUNS. Every market: while cached bars last,
    nothing else here shows a dead crypto feed, because the scan republishes
    its cached list with a fresh time.
    """
    frozen = sorted(((_count(p.get("unpriced_runs")), str(p.get("symbol") or "?"), p)
                     for p in (rows if isinstance(rows, list) else []) if isinstance(p, dict)),
                    key=lambda t: (-t[0], t[1]))
    frozen = [t for t in frozen if t[0] >= config.WATCHDOG_UNPRICED_WARN_RUNS]
    if not frozen:
        return None
    limit = config.WATCHDOG_UNPRICED_MAX_RUNS
    stuck = [_ascii(sym) for n, sym, _ in frozen if n >= limit]
    listed = _few([f"{sym} ({n} runs in a row, last priced {p.get('last_mark_day') or 'unknown'})"
                   for n, sym, p in frozen])
    found = _finding(
        f"unpriced_{market}", "CRITICAL" if stuck else "WARNING",
        f"{market.upper()}: {len(frozen)} held position(s) have had no price, so their "
        f"stops and time stops are not being tested: {listed}. Red from {limit} runs in "
        f"a row. A position leaves this list on the first run that gets a price. What "
        f"to do: look the name up. If it still trades, the price feed is dropping it: "
        f"tap SCAN for that market, and ask Claude to look if it is still listed the "
        f"next day. If it has stopped trading for good (taken over, renamed, delisted) "
        f"no price will come back: ask Claude to close that one trade. The journal page's "
        f"Emergency close closes every trade at once, or the quiet ones you pick")
    found["names"] = stuck              # who is past the red line: raise_alarm reads it
    return found


def _earnings_blind_finding(market: str, rows) -> dict | None:
    """The newest trades, one after another, were all taken with the earnings
    lookup FAILED (`earnings.lookup` on the row). The buffer fails open, so
    while that lasts nothing keeps the bot out before a company reports.

    Read off open and closed rows alike, newest first, back to the last trade
    whose lookup answered; a row with no stamp is not judged either way. A
    WARNING from config.WATCHDOG_EARNINGS_BLIND_FILLS trades in a row (one bad
    run can take several), CRITICAL once they cover
    config.WATCHDOG_EARNINGS_BLIND_DAYS days.
    """
    if market not in config.VIVEK_BOT_EARNINGS_MARKETS or not config.VIVEK_BOT_EARNINGS_BUFFER_DAYS:
        return None
    asked = [p for part in rows if isinstance(part, list) for p in part
             if isinstance(p, dict) and isinstance(p.get("earnings"), dict)]
    asked.sort(key=lambda p: str(p.get("opened_at") or ""), reverse=True)
    blind = []
    for p in asked:
        if p["earnings"].get("lookup") != "failed":
            break
        blind.append(p)
    if len(blind) < config.WATCHDOG_EARNINGS_BLIND_FILLS:
        return None
    days = sorted({str(p.get("entry_date") or "?") for p in blind})
    limit = config.WATCHDOG_EARNINGS_BLIND_DAYS
    span = _ascii(days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}")
    return _finding(
        f"earnings_blind_{market}", "CRITICAL" if len(days) >= limit else "WARNING",
        f"{market.upper()}: the last {len(blind)} trades in a row were taken without "
        f"knowing when the company reports ({_few([p.get('symbol') or '?' for p in blind])}; "
        f"{span}). Yahoo did not answer the earnings lookup, and the bot carries on "
        f"when it does not, so the rule that keeps it out for "
        f"{config.VIVEK_BOT_EARNINGS_BUFFER_DAYS} days before results was not applied "
        f"to them. Red once it covers {limit} days. The next trade whose lookup works "
        f"clears this. What to do: nothing to the trades already open; if it goes on, "
        f"Yahoo has changed or blocked that page, so ask Claude to check the yfinance "
        f"version in requirements.txt")


def _default_fetch(url: str) -> dict:
    tok = os.environ.get("GITHUB_TOKEN", "")
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        **({"Authorization": f"Bearer {tok}"} if tok else {}),
    })
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def session_hours_between(start: dt.datetime, end: dt.datetime) -> float:
    """Hours between two instants during which SOME market was open to scan.

    Wall-clock age is the wrong ruler for scan.yml now that it only runs in
    market hours: the Friday-to-Monday gap is ~52 normal hours and zero
    *session* hours, so a weekend would alarm every week while a real weekday
    outage would have to wait three days to clear the same bar. Walks the
    interval in 15-minute steps against config.MARKET_SCAN_WINDOWS — coarse on
    purpose, since the thresholds it feeds are whole hours, and a step small
    enough to matter would cost more than the precision is worth.

    Returns 0.0 on any unusable input (bad tz, end before start): fail QUIET,
    because the alternative is a watchdog that invents an outage out of a
    timezone error.
    """
    from zoneinfo import ZoneInfo
    if start is None or end is None or end <= start:
        return 0.0
    try:
        zones = {m: (ZoneInfo(tz), lo, hi)
                 for m, (tz, lo, hi) in config.MARKET_SCAN_WINDOWS.items()}
    except Exception:                                              # noqa: BLE001
        return 0.0
    step = dt.timedelta(minutes=15)
    # Hard ceiling so a wildly stale timestamp cannot spin: 30 days of steps.
    max_steps = 30 * 24 * 4
    open_steps, t, n = 0, start, 0
    while t < end and n < max_steps:
        for _tz, lo, hi in zones.values():
            local = t.astimezone(_tz)
            if local.weekday() < 5 and lo <= local.hour * 60 + local.minute <= hi:
                open_steps += 1
                break
        t += step
        n += 1
    return open_steps * 0.25


# A stamp older than this many days is stale under any reading, so the
# per-market walk stops there. functions/api/health.js SESSION_WALK_DAYS
# mirrors it (pinned, tests/test_js_config_mirrors.py).
SESSION_WALK_DAYS = 31


def market_session_hours(market: str, start: dt.datetime | None,
                         end: dt.datetime | None) -> float:
    """Hours of ONE stock market's scan window between two instants
    (NEXT100 #13): the overlap of [start, end] with each weekday's
    config.MARKET_SCAN_WINDOWS [first, last] scan minute, in the market's own
    calendar and clock, so the Friday-to-Monday gap and every night count
    zero. Exact, not stepped like session_hours_between above, and the same
    sum as functions/api/health.js sessionHours: both run
    tests/fixtures/session_hours_cases.json.

    Exchange holidays are not modelled (scripts/_marketclock.py): a holiday
    weekday reads as a session, and the scans still run on one, so the stamp
    keeps moving. Returns 0.0 on any unusable input (unknown market, bad tz,
    end before start): fail QUIET, as session_hours_between does, rather than
    invent an outage out of a configuration error.
    """
    from zoneinfo import ZoneInfo
    if start is None or end is None or end <= start:
        return 0.0
    try:
        tz_name, lo, hi = config.MARKET_SCAN_WINDOWS[market]
        tz = ZoneInfo(tz_name)
        t_open, t_close = dt.time(lo // 60, lo % 60), dt.time(hi // 60, hi % 60)
    except Exception:                                              # noqa: BLE001
        return 0.0
    utc = dt.timezone.utc
    day = start.astimezone(tz).date()
    total = 0.0
    for _ in range(SESSION_WALK_DAYS):
        opens = dt.datetime.combine(day, t_open, tzinfo=tz).astimezone(utc)
        if opens >= end:
            break
        if day.weekday() < 5:
            closes = dt.datetime.combine(day, t_close, tzinfo=tz).astimezone(utc)
            a, b = max(start, opens), min(end, closes)
            if b > a:
                total += (b - a).total_seconds()
        day += dt.timedelta(days=1)
    return total / 3600.0


def _run_jobs(fetch, repo: str, run: dict) -> list[dict]:
    """The jobs of `run` (the jobs API, ONE call), or [] when the run has no
    jobs url and no id to build one from. Raises whatever `fetch` raises."""
    url = run.get("jobs_url")
    if not url:
        if run.get("id") is None:
            return []
        url = f"https://api.github.com/repos/{repo}/actions/runs/{run['id']}/jobs"
    data = fetch(url + ("&" if "?" in url else "?") + "per_page=100") or {}
    return [j for j in (data.get("jobs") or []) if isinstance(j, dict)]


def _job_conclusion(jobs: list[dict], job: str) -> str | None:
    """The conclusion of the job named `job` among a run's `jobs`, or None
    when the run lists no such job (cancelled before it was created, a
    renamed job)."""
    for j in jobs:
        if j.get("name") == job:
            return j.get("conclusion")
    return None


def _start_wait_min(run: dict, jobs: list[dict], job: str) -> float | None:
    """Minutes from `run` being created to its job `job` starting on a runner.

    The run's own stamps cannot say this: run_started_at equals created_at on
    a first attempt (GitHub's API; it moves only on a re-run). The job's can:
    run 50688006593 was created 22:22:17Z and its `gate` job STARTED
    23:00:28Z, while that job's own created_at read 23:00:22Z -- so the wait
    is measured from the RUN (this attempt: run_started_at), never from the
    job's created_at, which would have read six seconds.

    None when it cannot be measured: no such job, a job that never ran
    (skipped, or cancelled while it waited), a stamp that is missing or
    unreadable, or a job that started BEFORE this attempt (a re-run that kept
    the first attempt's job). Never a guess.
    """
    began_run = _parse_ts(run.get("run_started_at") or run.get("created_at"))
    for j in jobs:
        if j.get("name") != job or j.get("conclusion") in ("skipped", "cancelled"):
            continue
        began_job = _parse_ts(j.get("started_at"))
        if began_run is None or began_job is None or began_job < began_run:
            return None
        return (began_job - began_run).total_seconds() / 60.0
    return None


def _judge_by_job(fetch, repo: str, wf: str, concluded: list[dict], job: str,
                  notes: list | None, queue_job: str | None = None
                  ) -> tuple[list[dict], dt.datetime | None, int, list[dict]]:
    """Re-read concluded runs (newest first) by the conclusion of `job`.

    A run whose job was SKIPPED did none of the work (scan.yml's gate skips
    most superset crons, and the run still concludes success), so it is passed
    over. Every other run takes its job's conclusion. Stops at the first
    success, or after config.WATCHDOG_JOB_LOOKUPS lookups. Returns (runs that
    did the work, start of the oldest run examined, runs examined, the start
    waits measured on the way).

    The waits (2026-12-22) cost no API call: they are read off the jobs each
    lookup already fetched, for `queue_job` (config.WATCHDOG_RUNS), newest run
    first, as {"id", "wait_min", "created"} -- only for the runs where it
    could be measured (_start_wait_min).

    Fail-quiet, like the runs API: when the jobs cannot be read (an API error,
    or no job of that name) the run keeps its OWN conclusion -- the pre-#80
    reading, never a finding invented out of an outage -- and is marked
    `job_read` False, so that it is never the end of one either.
    """
    out: list[dict] = []
    waits: list[dict] = []
    oldest = None
    examined = 0
    for r in concluded[:max(1, int(config.WATCHDOG_JOB_LOOKUPS))]:
        examined += 1
        oldest = r.get("run_started_at") or oldest
        try:
            jobs = _run_jobs(fetch, repo, r)
        except Exception as e:                                     # noqa: BLE001
            if notes is not None:
                notes.append(f"{wf}: jobs lookup failed ({e}) - read the "
                             f"run's own conclusion")
            jobs = []
        if queue_job:
            try:
                wait = _start_wait_min(r, jobs, queue_job)
            except Exception:              # noqa: BLE001 - a wait is a nicety:
                wait = None                # it must never cost the run its verdict
            if wait is not None:
                waits.append({"id": r.get("id"), "wait_min": wait,
                              "created": r.get("run_started_at") or r.get("created_at")})
        c = _job_conclusion(jobs, job)
        if c == "skipped":
            continue
        out.append(dict(r, conclusion=c or r.get("conclusion"), job_read=c is not None))
        if out[-1]["conclusion"] == "success":
            break
    return out, _parse_ts(oldest), examined, waits


def _queue_wait(wf: str, queue_job: str, waits: list[dict],
                notes: list | None) -> dict | None:
    """WARNING `queue_wait_<wf>` when a run among `waits` (_judge_by_job) took
    longer than config.WATCHDOG_QUEUE_WAIT_MAX_MIN to start, else None.

    The finding names the WORST run still in the window the probe reads
    (newest first, back to the newest run that did the work), so it opens on
    the watchdog run that first sees the late run and recovers once a newer
    run that did the work started on time. The newest measured wait is noted
    on every run, late or not: the log is the record of how often it happens.
    """
    if not waits:
        return None
    limit = float(config.WATCHDOG_QUEUE_WAIT_MAX_MIN)
    newest = waits[0]
    if notes is not None:
        notes.append(f"{wf}: its newest run waited {newest['wait_min']:.1f} min "
                     f"for its `{queue_job}` job to start (limit {limit:.0f} min)")
    worst = max(waits, key=lambda w: w["wait_min"])
    if not (worst["wait_min"] > limit):
        return None
    made = _parse_ts(worst.get("created"))
    when = f", created {made:%Y-%m-%d %H:%M} UTC" if made else ""
    run_id = f" {_ascii(worst['id'])}" if worst.get("id") is not None else ""
    return _finding(
        f"queue_wait_{wf}", "WARNING",
        f"{wf}: run{run_id} waited {worst['wait_min']:.0f} min for GitHub to "
        f"start it (its `{queue_job}` job{when}; limit {limit:.0f} min) - the "
        f"scan ran that late, and nothing on our side can shorten a wait for "
        f"a runner")


def probe_runs(fetch, now: dt.datetime, repo: str | None = None,
               notes: list | None = None, unjudged: set | None = None) -> list[dict]:
    """GitHub Actions run history per critical workflow — the heartbeat.

    For each workflow: find the newest CONCLUDED run and the newest SUCCESS
    in the last page. If the newest concluded run failed -> stay silent
    (GitHub emailed already; note it in the summary instead). Otherwise, if
    the newest success is older than the threshold -> finding. Zero recorded
    runs -> note only (a brand-new workflow is not a breach).

    A workflow with a `job` in config.WATCHDOG_RUNS is judged by that job's
    conclusion (_judge_by_job), so a run that skipped the work is not a
    success. If no run in the window did the work, the newest real one is
    older than the window, so the window's own age is a LOWER bound: alarm
    when even that breaches, note and stay quiet when it does not.

    A workflow that also names a `queue_job` gets a second, separate finding
    off the same jobs lookups (_queue_wait): a run GitHub was slow to start.

    WHAT ENDS AN OPEN ONE (2026-12-22). `run_<wf>` is about the last SUCCESS, so
    a success inside the limit ends it -- unless the newest run FAILED, when
    "recovered" would say the opposite of GitHub's email about that run.
    `queue_wait_<wf>` ends on a newer run that did the work and started on
    time, whether or not a later one failed. Every key goes into `unjudged`
    first and only that takes it out, so anything else leaves the finding as
    it was (_hold_unjudged): no answer from GitHub, an empty page, a job whose
    result did not come, no success in the runs looked at."""
    repo = repo or os.environ.get("GITHUB_REPOSITORY", "")
    out: list[dict] = []
    unjudged = set() if unjudged is None else unjudged
    unjudged.update(f"run_{wf}" for wf in config.WATCHDOG_RUNS)
    unjudged.update(f"queue_wait_{wf}" for wf, spec in config.WATCHDOG_RUNS.items()
                    if spec.get("queue_job"))
    if not repo:
        if notes is not None:
            notes.append("run-history probes skipped (no GITHUB_REPOSITORY)")
        return out
    for wf, spec in config.WATCHDOG_RUNS.items():
        job = spec.get("job")
        per_page = int(config.WATCHDOG_JOB_RUNS_PAGE) if job else 10
        url = (f"https://api.github.com/repos/{repo}/actions/workflows/"
               f"{wf}/runs?per_page={per_page}&exclude_pull_requests=true")
        try:
            concluded = [r for r in fetch(url).get("workflow_runs", [])
                         if r.get("conclusion")]
        except Exception as e:
            if notes is not None:
                notes.append(f"{wf}: run-history fetch failed ({e})")
            continue
        if not concluded:
            if notes is not None:
                notes.append(f"{wf}: no recorded runs yet")
            continue
        oldest, examined = None, 0
        if job:
            queue_job = spec.get("queue_job")
            concluded, oldest, examined, waits = _judge_by_job(
                fetch, repo, wf, concluded, job, notes, queue_job)
            # Before the failed-run rule below: a run GitHub started late is
            # late whether or not it then failed, and no email says so.
            try:
                late = _queue_wait(wf, queue_job, waits, notes) if queue_job else None
                # Every start was read, back to a run whose job is known to have
                # done the work.
                if len(waits) == examined and concluded and concluded[-1]["job_read"] \
                        and concluded[-1]["conclusion"] == "success":
                    unjudged.discard(f"queue_wait_{wf}")
            except Exception as e:                                 # noqa: BLE001
                late = None                # never the staleness verdict below
                if notes is not None:
                    notes.append(f"{wf}: start wait not judged ({type(e).__name__})")
            if late:
                out.append(late)
        if concluded and concluded[0].get("conclusion") in _NOISY_CONCLUSIONS:
            if notes is not None:
                notes.append(f"{wf}: latest run FAILED - GitHub emailed; "
                             f"watchdog staying quiet")
            continue
        succ = next((r for r in concluded
                     if r.get("conclusion") == "success"), None)
        if succ is None and job:
            # Nothing in the window did the work: the newest real success (if
            # any) started before `oldest`, so its age is AT LEAST this.
            low = _age_h(oldest, now)
            if low is None:
                if notes is not None:
                    notes.append(f"{wf}: no run of its `{job}` job in the last "
                                 f"{examined} runs, and none of them is dated")
                continue
            measured, unit = low, "h"
            if spec.get("session_aware"):
                measured, unit = session_hours_between(oldest, now), "h in-session"
            if measured > spec["max_age_h"]:
                extra = (f", {measured:.1f}h of it in market hours"
                         if spec.get("session_aware") else "")
                out.append(_finding(
                    f"run_{wf}", spec["severity"],
                    f"{wf}: no run of its `{job}` job succeeded in the last "
                    f"{examined} runs (the oldest started {low:.1f}h ago{extra}; "
                    f"limit {spec['max_age_h']:.0f}{unit}) - schedule skipped "
                    f"or silently doing nothing"))
            elif notes is not None:
                notes.append(f"{wf}: none of the last {examined} runs ran its "
                             f"`{job}` job successfully (the oldest started "
                             f"{low:.1f}h ago) - inside the limit so far")
            continue
        last = _parse_ts((succ or {}).get("run_started_at"))
        age = _age_h(last, now)
        # A session-aware target is measured in hours a market was OPEN, not
        # wall-clock hours — see session_hours_between and the scan.yml entry.
        measured = age
        unit = "h"
        if spec.get("session_aware") and age is not None:
            measured = session_hours_between(last, now)
            unit = "h in-session"
        if measured is None or measured > spec["max_age_h"]:
            shown = "never" if age is None else f"{age:.1f}h ago"
            extra = ("" if not spec.get("session_aware") or age is None
                     else f", {measured:.1f}h of it in market hours")
            out.append(_finding(
                f"run_{wf}", spec["severity"],
                f"{wf}: last successful run {shown}{extra} (limit "
                f"{spec['max_age_h']:.0f}{unit}) - schedule skipped or silently "
                f"doing nothing"))
        elif succ.get("job_read", True):
            unjudged.discard(f"run_{wf}")
    return out


# ── probes that can fail to LOOK (2026-12-22) ─────────────────────────────────
#
# The two below read something that is not in the checkout: the verdict the
# kill-switch step of this job left behind, and the live site. Either can be
# simply absent (crypto_bot.yml's copy of the watchdog runs no kill switch; the
# site can be unreachable), and "could not look" must never read as "looked
# and found nothing": that would announce an open finding as recovered and
# raise it again, as a new red run, the next time the probe could see. So each
# adds the keys it could not judge to `unjudged`, and run() holds those keys'
# state as it was (_hold_unjudged).

def _kill_switch_keys() -> dict:
    return {m: f"kill_switch_{m}" for m in config.MARKETS}


def probe_kill_switch(now: dt.datetime, env=None, notes: list | None = None,
                      unjudged: set | None = None) -> list[dict]:
    """A fired kill switch, as one finding per market (2026-12-22, phase 2).

    The kill switch decides in its own step (scanner/broker/kill_switch.py)
    and commits nothing, so main() there leaves its verdict in the file the
    KILL_SWITCH_RESULT env var names: {at, dry_run, checked, triggered,
    flattened, unreadable, sessions}. This reads it; it measures nothing and
    decides nothing itself, so the two can never disagree about a breach.

    Judged only from a verdict written by THIS job: one younger than
    config.WATCHDOG_KILL_SWITCH_RESULT_MAX_AGE_MIN. No env var (a host that
    runs no kill switch), no file, an unreadable or old one, or a market the
    switch did not check (it could not read the book) = not judged.

    The finding lasts while the switch keeps firing for that market -- each
    check re-measures the market's session -- and recovers on the first check
    that finds it back inside the limit, the next market day at the latest.
    """
    env = os.environ if env is None else env
    keys = _kill_switch_keys()

    def not_judged(why: str = "") -> list[dict]:
        if unjudged is not None:
            unjudged.update(keys.values())
        if why and notes is not None:
            notes.append(f"kill-switch verdict {why} - not judged this run")
        return []

    path = str(env.get("KILL_SWITCH_RESULT") or "").strip()
    if not path:
        return not_judged()            # this host runs no kill switch: say nothing
    p = pathlib.Path(path)
    try:
        doc = json.loads((p if p.is_absolute() else ROOT / p).read_text(encoding="utf-8"))
    except Exception as e:                                         # noqa: BLE001
        return not_judged(f"unreadable ({type(e).__name__})")
    if not isinstance(doc, dict):
        return not_judged("is not a mapping")
    at = _parse_ts(doc.get("at"))
    limit = float(config.WATCHDOG_KILL_SWITCH_RESULT_MAX_AGE_MIN)
    age = None if at is None else (now - at).total_seconds() / 60.0
    if age is None or abs(age) > limit:
        return not_judged("has no usable time stamp" if age is None else
                          f"is {age:.0f} min old (limit {limit:.0f}): not this run's")

    def names(k: str) -> list:
        return doc.get(k) if isinstance(doc.get(k), list) else []

    checked, fired, flat = names("checked"), names("triggered"), names("flattened")
    sessions = doc.get("sessions") if isinstance(doc.get("sessions"), dict) else {}
    if doc.get("unreadable") and notes is not None:
        notes.append("the kill switch could not read the bot book - no market was checked")
    # Which account holds which market is the switch's own map; `flattened` is
    # the run's list of brokers it actually reached, so a market's message
    # names only its own (an unmapped market falls back to every broker, as
    # the switch itself does).
    routing = config.VIVEK_KILL_SWITCH_BROKERS or {}
    out: list[dict] = []
    for market, key in keys.items():
        if market in fired:
            s = sessions.get(market) if isinstance(sessions.get(market), dict) else {}
            mine = [_ascii(b) for b in flat if market not in routing or b in routing[market]]
            if doc.get("dry_run"):
                did = "a DRY RUN, so nothing was flattened"
            elif mine:
                did = f"broker flatten + cancel-all attempted on: {', '.join(mine)}"
            else:
                did = "no broker was flattened (a paper-only market, or no API keys set here)"
            out.append(_finding(
                key, config.ALERT_SEVERITY.get("kill_switch", "CRITICAL"),
                f"KILL SWITCH FIRED for {market.upper()}: session P&L "
                f"{_usd(s.get('session_usd'))} is past the daily loss limit of "
                f"{_usd(s.get('limit_usd'), -1)} - {did}; the paper book is "
                f"unchanged, and the loss guard, not this check, governs the next scan"))
        elif market not in checked and unjudged is not None:
            unjudged.add(key)
    return out


# A named User-Agent, as every other caller in this repo sends (alert_dispatch,
# ops, the digest): some hosts refuse Python's default one.
_UA = "vivek5-watchdog/1.0 (+github-actions)"

# The GitHub key's two findings: the early warning, and the lapse it warns of.
_TOKEN_KEYS = ("dispatch_token", "dispatch_token_expired")


def _default_health(url: str) -> dict:
    """GET the site's /api/health and return its JSON body.

    A 503 is still an answer: the endpoint says 503 when the published book is
    stale and sends the same body, token fields included -- and a lapsed token
    is one way the book goes stale. So an HTTP error's body is read too;
    anything that is not JSON raises, and the caller treats that as no answer.
    """
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=config.WATCHDOG_HEALTH_TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode("utf-8"))


def probe_token(fetch, now: dt.datetime, env=None, notes: list | None = None,
                unjudged: set | None = None) -> list[dict]:
    """GH_DISPATCH_TOKEN's expiry, off the live /api/health (2026-12-22).

    Only on a host that sets WATCHDOG_SITE_HEALTH=1 (kill_switch.yml): one GET
    of config.SITE_URL + WATCHDOG_HEALTH_PATH a run. The site already knows
    the date (functions/api/_token_expiry.js keeps what GitHub states on every
    dispatch) and showed it only on the status lamp, inside health.js's own
    14-day line. Here it is an alarm:
      * `dispatch_token`          token_days_left is between 0 and
                                  config.WATCHDOG_DISPATCH_TOKEN_MIN_DAYS
      * `dispatch_token_expired`  token_days_left is negative (the date passed)
    Two keys, so the lapse is its own episode and its own red run (the
    holiday_table / holiday_table_lapsed pattern); both repeat weekly.

    FAILS SOFT. A network error, a body that is not JSON, an answer without
    the field, or a KV the site could not read = not judged (a note, never a
    finding, and an open finding rides through). KV readable with NO date
    stored is an answer: the token in use does not expire, or nothing has been
    dispatched since it was set -- no finding.
    """
    env = os.environ if env is None else env

    def not_judged(why: str = "") -> list[dict]:
        if unjudged is not None:
            unjudged.update(_TOKEN_KEYS)
        if why and notes is not None:
            notes.append(f"GitHub key expiry not judged this run: {why}")
        return []

    if str(env.get("WATCHDOG_SITE_HEALTH") or "") != "1":
        return not_judged()            # this host does not read the site: say nothing
    site = str(config.SITE_URL or "").rstrip("/")
    if not site:
        return not_judged("config.SITE_URL is empty")
    try:
        doc = fetch(site + config.WATCHDOG_HEALTH_PATH)
    except Exception as e:                                         # noqa: BLE001
        return not_judged(f"{config.WATCHDOG_HEALTH_PATH} did not answer "
                          f"({type(e).__name__}: {_ascii(e)})")
    if not isinstance(doc, dict) or "token_days_left" not in doc:
        return not_judged(f"{config.WATCHDOG_HEALTH_PATH} answered without token_days_left")
    days = doc.get("token_days_left")
    if days is None:
        if doc.get("kv_read_ok") is True:
            if notes is not None:
                notes.append("the site holds no expiry date for the GitHub key (a token "
                             "that does not expire, or none dispatched since it was set)")
            return []
        return not_judged("the site could not read the stored date (kv_read_ok is not true)")
    if isinstance(days, bool) or not isinstance(days, (int, float)) or not math.isfinite(days):
        return not_judged(f"token_days_left is not a number ({_ascii(days)!r})")

    raw = doc.get("token_expires")
    date = raw[:10] if isinstance(raw, str) and _parse_ts(raw) else ""
    fix = ("Renew it: a new repo-scoped token (Actions: read and write), saved as "
           "GH_DISPATCH_TOKEN in Cloudflare Pages (OPERATIONS.md)")
    if days < 0:
        return [_finding(
            "dispatch_token_expired", "CRITICAL",
            f"the GitHub key that starts the scans (GH_DISPATCH_TOKEN) has EXPIRED"
            f"{f' (on {date} UTC)' if date else ''} - cron-job.org's scans, the SCAN "
            f"button, the digest ladders and the emergency close are being refused, "
            f"and only GitHub's own late crons still run. {fix}")]
    if days <= config.WATCHDOG_DISPATCH_TOKEN_MIN_DAYS:
        when = "within a day" if days < 1 else f"in {int(days)} day(s)"
        return [_finding(
            "dispatch_token", "CRITICAL",
            f"the GitHub key that starts the scans (GH_DISPATCH_TOKEN) expires {when}"
            f"{f' (on {date} UTC)' if date else ''} - past that date cron-job.org's scans, "
            f"the SCAN button, the digest ladders and the emergency close are all "
            f"refused. {fix}")]
    # Judged and quiet: say so, once a run. A probe that prints nothing when
    # all is well cannot be told from one that has stopped looking.
    if notes is not None:
        notes.append(f"GitHub key: {int(days)} days left{f' (expires {date} UTC)' if date else ''}; "
                     f"the alarm starts at {config.WATCHDOG_DISPATCH_TOKEN_MIN_DAYS}")
    return []


def reconcile(state: dict, findings: list[dict], now: dt.datetime,
              renotify_h: float | None = None) -> tuple[dict, list[dict], list[str]]:
    """(old state, current findings) -> (new state, findings to ALERT now,
    recovered keys). State: {key: {"first": iso, "last_alert": iso}}."""
    renotify_h = config.WATCHDOG_RENOTIFY_HOURS if renotify_h is None else renotify_h
    new_state: dict = {}
    to_alert: list[dict] = []
    current = {f["key"]: f for f in findings}
    for key, f in current.items():
        prev = state.get(key)
        if prev is None:
            to_alert.append(f)
            new_state[key] = {"first": now.isoformat(timespec="seconds"),
                              "last_alert": now.isoformat(timespec="seconds")}
        else:
            last = _parse_ts(prev.get("last_alert"))
            if last is None or _age_h(last, now) >= renotify_h:
                to_alert.append(f)
                # Keep the rest of the entry (the `raised` stamp, #77): a
                # reminder is the same episode, not a new one.
                new_state[key] = {**prev,
                                  "last_alert": now.isoformat(timespec="seconds")}
            else:
                new_state[key] = prev
    recovered = sorted(k for k in state if k not in current)
    return new_state, to_alert, recovered


def _hold_unjudged(state: dict, new_state: dict, recovered: list[str],
                   unjudged) -> list[str]:
    """Keep the state of every finding this run could NOT judge (2026-12-22).

    reconcile() reads an absent finding as recovered. For a key that got no
    verdict this run (`unjudged`: no kill-switch file on this host, the site or
    GitHub silent, a file that does not read, a newest run that FAILED) that is
    wrong twice over: it announces a recovery nobody measured, and it drops the
    entry, so the next run that CAN judge opens a new episode and raises a second
    red run for the same event. Such a key's entry is carried into `new_state` as
    it was (its `raised` stamp included) and it is taken off the recovered
    list. Returns that list.
    """
    still = []
    for key in recovered:
        if key in unjudged and key in state:
            new_state[key] = state[key]
        else:
            still.append(key)
    return still


# An early warning stops being emitted on the day the thing it warned about
# happens. That is the lapse, not the warning recovering: never announce
# "recovered" for the early key while its lapse key is open.
_LAPSES_AS = {"holiday_table": "holiday_table_lapsed",
              "dispatch_token": "dispatch_token_expired"}


def _soft(name: str, keys, probe, notes: list, unjudged: set) -> list[dict]:
    """Run a probe that must never cost the watchdog its run. Whatever it
    raises becomes a note (so it is seen, on the run page and in the log) and
    its `keys` are not judged this run; every other probe's findings, the
    state file and the alarm still go out."""
    try:
        return list(probe())
    except Exception as e:                                         # noqa: BLE001
        notes.append(f"{name} probe crashed ({type(e).__name__}: {_ascii(e)}) - "
                     f"not judged this run")
        unjudged.update(keys)
        return []


# ── sending (reuses alert_dispatch channel primitives; send() untouched) ──────

# The secrets each channel needs (alert_dispatch reads the same names), so a
# NOT-delivered line can say WHICH one is missing instead of "unconfigured or
# failing" (REFINE200 #127). A channel with no entry here has no sender.
_CHANNEL_SECRETS = {
    "telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"),
    "email": ("GBS_SMTP_HOST", "GBS_SMTP_USER", "GBS_SMTP_PASS", "GBS_ALERT_TO"),
    # The phone push (2026-12-22). NTFY_SERVER is optional, so it is not here.
    "ntfy": ("NTFY_TOPIC",),
}


def channel_problem(ch: str, env=None) -> str:
    """Why `ch` cannot deliver, or "" when it is configured. ASCII."""
    env = os.environ if env is None else env
    if ch not in _CHANNEL_SECRETS:
        return "no sender for this channel"
    missing = [n for n in _CHANNEL_SECRETS[ch]
               if not config.clean_secret(env.get(n))]
    why = f"secret(s) not set: {', '.join(missing)}" if missing else ""
    if ch == "telegram" and not config.TELEGRAM_ENABLED:
        # The deliberate mute is named FIRST: with it on, setting the secrets
        # alone still delivers nothing (REFINE200 #127).
        return "muted by config.TELEGRAM_ENABLED = False" + (f"; {why}" if why else "")
    if ch == "ntfy" and not why:
        # Set, but is it usable? The sender's own reading of the two secrets,
        # which names the one at fault and never quotes a value.
        from .broker import alert_dispatch as ad
        return ad.ntfy_target(env)[2]
    return why


def _undelivered(wanted: list[str], sent: list[str]) -> str:
    """'telegram (why), email (why)' for each wanted channel that did not
    deliver; a configured channel that still failed says so."""
    return ", ".join(
        f"{c} ({channel_problem(c) or 'configured, but the send failed - see the log'})"
        for c in wanted if c not in sent)


def _asked(severity: str) -> list[str]:
    """The channels a run's NOT-delivered note answers for: the severity's own
    list in config.ALERT_CHANNELS, without the phone push while it is not
    switched on (alert_dispatch.ntfy_off). With no NTFY_TOPIC the note reads
    as it did before the channel existed, and crypto_bot.yml's copy, which is
    never given the topic on purpose, does not report the phone as a fault on
    every run. The self-test names it either way: see test_alert."""
    from .broker import alert_dispatch as ad
    return [c for c in config.ALERT_CHANNELS.get(severity, [])
            if c != "ntfy" or not ad.ntfy_off()]


def _annotation(kind: str, title: str, msg: str) -> str:
    """A GitHub workflow command (::error:: / ::warning:: / ::notice::), with
    the data and property escaping GitHub requires, so a finding shows on the
    run page whatever channel config says (REFINE200 #77)."""
    def esc(v, prop=False):
        v = str(v).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return v.replace(":", "%3A").replace(",", "%2C") if prop else v
    return f"::{kind} title={esc(title, prop=True)}::{esc(msg)}"

# A CRITICAL the owner has already been told about once. It goes down the
# CRITICAL tier's own channels (never a list of its own, which could drift);
# only the phone push treats it differently, at the ordinary priority
# instead of the loud one (config.NTFY_PRIORITY).
_REMINDER = "CRITICAL_REMINDER"


def _dispatch(severity: str, text: str) -> list[str]:
    """Send `text` down the channels config.ALERT_CHANNELS lists for
    `severity` -- a severity, the "CRITICAL_RECOVERY" route, or _REMINDER --
    and return the ones that accepted it."""
    from .broker import alert_dispatch as ad
    sent = []
    tier = "CRITICAL" if severity == _REMINDER else severity
    for ch in config.ALERT_CHANNELS.get(tier, []):
        ok = False
        if ch == "telegram":
            ok = ad._telegram(text)
        elif ch == "email":
            subject = text.splitlines()[0][:120]
            ok = ad._email(subject, text)
        elif ch == "ntfy":
            ok = ad._ntfy(text, ad.ntfy_priority(severity))
        if ok:
            sent.append(ch)
    return sent


def _told(entry) -> str:
    """The `told` stamp of a state entry ("" for none, or for a junk entry)."""
    return str(entry.get("told") or "") if isinstance(entry, dict) else ""


def _carried(key: str, entry, now: dt.datetime) -> bool:
    """True while a channel's push stands as the owner's notice of this
    finding, so no red run is owed for it: any accepted push for an ordinary
    finding, and one inside the repeat window for a finding that repeats
    (WATCHDOG_ALARM_REPEAT_DAYS)."""
    told = _told(entry)
    return bool(told) and not _repeat_due(key, told, now)


def _critical_push(findings: list[dict], to_alert: list[dict], state: dict,
                   now: dt.datetime, retry: bool = False) -> list[dict]:
    """The CRITICAL findings to send down the channels this run.

    One no channel has accepted yet (no `told` stamp) goes when it is due an
    alert (first detection, then every WATCHDOG_RENOTIFY_HOURS): exactly the
    CRITICALs in `to_alert`, as always. With `retry` it also goes on every
    check in between, until a channel takes it: a free push service refuses by
    caller address (ntfy's limits are per IP, and a runner's IP is shared),
    the next check runs from another one, and six hours is a long time for a
    CRITICAL to wait on that. run() sets `retry` only where a channel is
    switched on, on the host that keeps the memory.

    Once told, an ordinary finding is re-sent on its reminder slot, and one
    that REPEATS (WATCHDOG_ALARM_REPEAT_DAYS: the closure table and the GitHub
    key, open for weeks by design) only when its repeat is due, the cadence
    its red run keeps. Six-hourly pushes for a month would get the channel
    muted.

    With no channel accepting anything, nothing is ever `told` and `retry` is
    off, so the list is to_alert's CRITICALs unchanged.
    """
    due = {f["key"] for f in to_alert}
    out = []
    for key, f in {f["key"]: f for f in findings}.items():
        if f["severity"] != "CRITICAL":
            continue
        told = _told(state.get(key))
        if not told:
            if key in due or retry:
                out.append(f)
        elif key in config.WATCHDOG_ALARM_REPEAT_DAYS:
            if _repeat_due(key, told, now):
                out.append(f)
        elif key in due:
            out.append(f)
    return out


def _paced(items: list[dict], channel: bool) -> dict:
    """{key: days} for the findings in `items` that a channel re-sends on
    their own cadence (WATCHDOG_ALARM_REPEAT_DAYS) instead of the reminder
    slot, so the message can say so. Empty where no channel is switched on:
    nothing is then ever `told`, and the text stays what it always was."""
    if not channel:
        return {}
    return {f["key"]: config.WATCHDOG_ALARM_REPEAT_DAYS[f["key"]]
            for f in items if f["key"] in config.WATCHDOG_ALARM_REPEAT_DAYS}


def _alert_text(severity: str, items: list[dict], host: str,
                paced: dict | None = None) -> str:
    """One message for a batch of findings. `paced` ({key: days}, see _paced)
    marks the ones the footer's reminder promise does not cover."""
    head = ("WATCHDOG CRITICAL" if severity == "CRITICAL"
            else "Watchdog warning")
    mark = "\U0001F6A8" if severity == "CRITICAL" else "⚠️"
    lines = [f"{mark} [Vivek 5.0] {head} - {len(items)} problem(s)"]
    paced = paced or {}
    lines += [f"- {f['msg']}"
              + (f" [this one repeats every {paced[f['key']]} days, not every "
                 f"{config.WATCHDOG_RENOTIFY_HOURS:.0f}h]" if f["key"] in paced else "")
              for f in items]
    lines.append(f"(host: {host}; reminders every "
                 f"{config.WATCHDOG_RENOTIFY_HOURS:.0f}h until resolved; "
                 f"see OPERATIONS.md 'Watchdog alerts')")
    return "\n".join(lines)


# ── entrypoint ─────────────────────────────────────────────────────────────────

def run(dry_run: bool = False, now: dt.datetime | None = None) -> dict:
    now = now or _utcnow()
    host = os.environ.get("WATCHDOG_HOST", "unknown")
    notes: list[str] = []
    # Keys that got no verdict this run: see _hold_unjudged.
    unjudged: set[str] = set()
    # The kill switch first: on a run where it fired, its line leads the log,
    # the run-page table and the alarm.
    findings = _soft("kill-switch", _kill_switch_keys().values(),
                     lambda: probe_kill_switch(now, notes=notes, unjudged=unjudged),
                     notes, unjudged)
    findings += probe_content(ROOT, now)
    unjudged |= unanswered_unread(ROOT)
    findings += probe_runs(_default_fetch, now, notes=notes, unjudged=unjudged)
    findings += _soft("GitHub key", _TOKEN_KEYS,
                      lambda: probe_token(_default_health, now, notes=notes,
                                          unjudged=unjudged),
                      notes, unjudged)

    state_path = pathlib.Path(os.environ.get("WATCHDOG_STATE", str(STATE_FILE)))
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            state = {}
    except Exception:
        state = {}

    # Held shares whose price has quietly stopped coming (2026-12-22): one that
    # no longer trades, or a feed that serves some names and leaves others out.
    # After the state: how long the second has stood is this watchdog's memory.
    findings += _soft("held-price", [f"{k}_{m}" for m in config.MARKET_SCAN_WINDOWS
                                     for k in ("no_trade", "behind")],
                      lambda: probe_held_prices(ROOT, unjudged, state), notes, unjudged)

    new_state, to_alert, recovered = reconcile(state, findings, now)
    recovered = _hold_unjudged(state, new_state, recovered, unjudged)
    # The early warning stops being emitted on the day the LAST market's list
    # runs out (or the GitHub key's date passes). That is the lapse, not the
    # warning recovering: never announce "recovered" for it while the lapse
    # itself is open.
    open_keys = {f["key"] for f in findings}
    recovered = [k for k in recovered if _LAPSES_AS.get(k) not in open_keys]
    # Held is not over: named here, or a page with nothing else on it would
    # read as the all-clear for an alarm that is still standing.
    held = sorted(set(new_state) - open_keys)
    if held:
        notes.append(f"still open, could not be checked this run: {', '.join(held)}")

    # Is a CRITICAL channel switched on (its secrets set and usable)? With
    # none, every line the answer touches below is what it was before a
    # channel could deliver: nothing is `told`, nothing is retried, and the
    # message text is unchanged.
    channel = any(not channel_problem(c)
                  for c in config.ALERT_CHANNELS.get("CRITICAL", []))
    # Re-sending an alert nobody took on EVERY check needs a memory of what
    # was taken, so only the host that keeps one does it: the raising host
    # (kill_switch.yml). crypto_bot.yml's copy saves no state.
    retry = channel and os.environ.get("WATCHDOG_RAISE", "") == "1"
    crit = _critical_push(findings, to_alert, state, now, retry=retry)
    warn = [f for f in to_alert if f["severity"] != "CRITICAL"]
    sent: dict = {}
    alarm: list[dict] = []
    if not dry_run:
        if crit:
            # Loud only when a finding in the batch has not reached a channel
            # yet; a batch of repeats is an ordinary notification.
            fresh = any(not _told(state.get(f["key"])) for f in crit)
            sent["CRITICAL"] = _dispatch(
                "CRITICAL" if fresh else _REMINDER,
                _alert_text("CRITICAL", crit, host, paced=_paced(crit, channel)))
            if sent["CRITICAL"]:
                # A channel took it: remember that per finding (`told`). It is
                # what stops the red run for it (raise_alarm), paces a
                # repeating finding and earns it an all-clear below.
                stamp = now.isoformat(timespec="seconds")
                for f in crit:
                    new_state[f["key"]] = {**new_state[f["key"]], "told": stamp}
        if warn:
            sent["WARNING"] = _dispatch("WARNING", _alert_text("WARNING", warn, host))
        if recovered:
            txt = ("✅ [Vivek 5.0] Watchdog recovered: "
                   + ", ".join(recovered) + f" (host: {host})")
            sent["RECOVERY"] = _dispatch("WARNING", txt)
            # A channel that hears CRITICAL only (the phone) gets the all-clear
            # for what it was told about and nothing else: never the recovery
            # of a WARNING, or of a CRITICAL whose push it never accepted.
            heard = [k for k in recovered if _told(state.get(k))]
            if heard:
                sent["RECOVERY"] = sent["RECOVERY"] + _dispatch(
                    "CRITICAL_RECOVERY",
                    "✅ [Vivek 5.0] Watchdog: recovered\n"
                    + ", ".join(heard) + f"\n(host: {host})")
        alarm = raise_alarm(new_state, findings, now)
        from .output import write_json      # TOP100 #64 — atomic + NaN-safe
        write_json(state_path, new_state)

    # ASCII-only stdout (repo rule); markdown summary for the Actions page.
    print(f"{log_prefix} {len(findings)} finding(s), "
          f"{len(to_alert)} alerted, {len(recovered)} recovered "
          f"({'dry-run' if dry_run else 'live'}, host={host})")
    for f in findings:
        print(f"{log_prefix}   [{f['severity']}] {f['msg']}")
    for n in notes:
        print(f"{log_prefix}   (note) {n}")

    # THE RUN PAGE CARRIES IT (REFINE200 #77). With every channel in
    # ALERT_CHANNELS unconfigured the dispatch above tells nobody; the
    # annotation puts the finding on the run page on the same first-alert /
    # reminder cadence (to_alert), whatever channels say. A finding raised as
    # an alarm this run is annotated too, even when it is not due a reminder.
    if not dry_run:
        for f in to_alert + [a for a in alarm if a not in to_alert]:
            kind = "error" if f["severity"] == "CRITICAL" else "warning"
            print(_annotation(kind, f"Watchdog {f['severity']}", f["msg"]))
        if recovered:
            print(_annotation("notice", "Watchdog recovered", ", ".join(recovered)))
        for sev in ("CRITICAL", "WARNING"):
            if sev in sent:
                miss = _undelivered(_asked(sev), sent[sev])
                if miss:
                    # Lead with the truth when a channel DID take it: a run
                    # page reading "NOT delivered" under a push that arrived
                    # sends the owner looking for a fault that is not there.
                    via = f"delivered via {', '.join(sent[sev])}; " if sent[sev] else ""
                    note = f"{sev} alert {via}NOT delivered: {miss}"
                    print(f"{log_prefix}   (note) {note}")
                    notes.append(note)
        _write_alarm_output(alarm)

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and not dry_run:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Watchdog ({host})\n\n")
            if findings:
                fh.write("| Severity | Problem |\n|---|---|\n")
                for f in findings:
                    fh.write(f"| {f['severity']} | {f['msg']} |\n")
            elif not held:
                fh.write("All monitored pipelines fresh.\n")
            for n in notes:
                fh.write(f"\n- note: {n}")
            fh.write("\n")
    return {"findings": findings, "alerted": to_alert,
            "recovered": recovered, "sent": sent, "notes": notes,
            "alarm": alarm}


def raise_alarm(new_state: dict, findings: list[dict], now: dt.datetime,
                env=None) -> list[dict]:
    """The CRITICAL findings this run must raise as a RED RUN (REFINE200 #77).

    Only on the host that can (WATCHDOG_RAISE=1: kill_switch.yml, whose
    `watchdog-alarm` job fails on this output while the kill-switch `check`
    job stays green and keeps its cache), only for a finding NO CHANNEL HAS
    CARRIED (see below), and ONCE per episode: the finding's state entry is
    stamped `raised`, the stamp rides the shared watchdog state, and recovery
    drops the entry, so the next episode raises again. A CRITICAL first seen
    by the other host (crypto_bot, which never raises) is raised by this one
    on its next run. A finding that lists what it is about (`names`:
    unpriced_<market>) is raised again when a NEW name joins it: a holding
    that will never have a price again keeps the finding open for good, and
    must not be what silences the next one. A name that has left the list is
    forgotten, so the next time it is stuck counts as new too. (With a channel
    that took the first one, the next reminder names the newcomer instead.)

    CARRIED means a channel ACCEPTED an alert naming the finding (its `told`
    stamp, written by run()). Until 2026-12-22 the test was "a CRITICAL
    channel is configured", which was the same thing only while none was: the
    day the phone push is switched on, a push the server refuses (ntfy is a
    free public service with rate limits) would have told nobody AND stopped
    the red run. So the red run is the fallback for any CRITICAL whose push
    did not land, on this run or ever in the episode; with no channel
    configured nothing is ever `told` and every CRITICAL is raised as before.

    The red run is GitHub's own failure email -- the one alarm that reaches
    the owner with no channel set up. Failing the watchdog STEP instead was
    rejected: a red job skips actions/cache's post-save (post-if: success()),
    so the state that makes it once-per-episode would never persist and every
    run would go red.
    """
    env = os.environ if env is None else env
    if env.get("WATCHDOG_RAISE", "") != "1":
        return []
    out = []
    for f in findings:
        entry = new_state.get(f["key"])
        if entry is None:
            continue
        named, known = f.get("names"), entry.get("raised_names") or []
        if named is not None and set(known) - set(named):
            known = [n for n in known if n in named]
            entry = new_state[f["key"]] = {**entry, "raised_names": known}
        if f["severity"] != "CRITICAL":
            continue
        if _carried(f["key"], entry, now):
            continue
        if entry.get("raised") and not set(named or ()) - set(known) \
                and not _repeat_due(f["key"], entry["raised"], now):
            continue
        new_state[f["key"]] = {**entry, "raised": now.isoformat(timespec="seconds")}
        if named:
            new_state[f["key"]]["raised_names"] = sorted({*known, *named})
        out.append(f)
    return out


def _repeat_due(key: str, raised: str, now: dt.datetime) -> bool:
    """True when a finding listed in WATCHDOG_ALARM_REPEAT_DAYS was last raised
    at least that many days ago (an unreadable stamp repeats: fail loud)."""
    days = config.WATCHDOG_ALARM_REPEAT_DAYS.get(key)
    if not days:
        return False
    try:
        last = dt.datetime.fromisoformat(str(raised))
        if last.tzinfo is None:
            last = last.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return True
    return now - last >= dt.timedelta(days=days)


def _write_alarm_output(alarm: list[dict]) -> None:
    """Hand the alarm to the workflow as one `alarm=` line in $GITHUB_OUTPUT
    (empty = no alarm). Single line by construction: messages are joined."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    text = " | ".join(f["msg"] for f in alarm).replace("\r", " ").replace("\n", " ")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"alarm={text}\n")


def test_alert() -> None:
    """Force ONE test message through every configured channel and print the
    per-channel delivery result (2026-07-21, Phase 6 P2). This is how the
    owner PROVES the alert paths actually deliver — before Phase 6 the email
    leg (GBS_SMTP_*) had never once been exercised, so a CRITICAL could have
    silently degraded to a single channel. Run locally with the secrets
    exported, or via a manual workflow dispatch. With no channel configured
    it prints NOT delivered for every route, each with its reason.

    The phone push (ntfy, 2026-12-22) is on two routes, so with NTFY_TOPIC
    set the phone gets two test notifications: a CRITICAL at its loud
    priority, then the all-clear route at the ordinary one. This is the one
    place that names the phone while it is OFF ("secret(s) not set:
    NTFY_TOPIC"): it is where the owner looks when nothing arrived, and a
    secret saved under a mistyped name has to show here as not set."""
    host = os.environ.get("WATCHDOG_HOST", "manual")
    text = (f"[Vivek 5.0] Watchdog TEST ALERT (host: {host}) - if you can "
            f"read this, this channel delivers. No action needed.")
    for severity in ("WARNING", "CRITICAL", "CRITICAL_RECOVERY"):
        wanted = config.ALERT_CHANNELS.get(severity, [])
        sent = _dispatch(severity, f"{text} [severity route: {severity}]")
        missing = _undelivered(wanted, sent)
        # The REAL reason per channel (REFINE200 #127): a missing secret by
        # name, the TELEGRAM_ENABLED mute, or a configured channel that failed.
        print(f"{log_prefix} test-alert {severity}: sent via "
              f"{','.join(sent) or 'NONE'}"
              + (f" - NOT delivered: {missing}" if missing else ""))


def main(argv: list[str] | None = None) -> None:
    import argparse
    p = argparse.ArgumentParser(description="Vivek 5.0 freshness watchdog")
    p.add_argument("--dry-run", action="store_true",
                   help="probe and print only - no alerts, no state update")
    p.add_argument("--test-alert", action="store_true",
                   help="send one TEST message through every configured "
                        "channel and report per-channel delivery")
    args = p.parse_args(argv)
    if args.test_alert:
        test_alert()
        return
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
