#!/usr/bin/env python3
"""Vivek 5.0 check-in: everything the REPO can say about the scanner, in
Melbourne time, with a verdict list at the end. Read-only.

    python3 scanner_status.py                    # fetches origin/main first
    python3 scanner_status.py --since "2026-10-08 09:00 +1100"
    python3 scanner_status.py --rev <sha> --now 2026-10-06T16:20:00+11:00   # replay a past moment

It answers from committed files only (origin/main by default): scan stamps,
the funnel ledger, lens files, the paper book and its git history, the
confluence log and backups. It does NOT see GitHub run results, the digest's
Discord post, cron-job.org or the live site; the skill covers those.

Stdlib only. Every stamp is converted to Melbourne before it is compared:
the files mix Sydney, New York, UTC and Melbourne offsets.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    MEL = ZoneInfo("Australia/Melbourne")
    SYD = ZoneInfo("Australia/Sydney")
    NY = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError:  # Windows ships no tz database; the repo venv has tzdata (via pandas)
    sys.exit("scanner_status: no time-zone data. Run it with the repo's venv python, or pip install tzdata.")
UTC = dt.timezone.utc

# Copied from scanner/config.py (MARKET_SCAN_WINDOWS, MORNING_PLAYS_SLOT_GATE,
# VIVEK_JOURNAL_SESSION, IGNITION_MARKETS, IGNITION_BAR_FINAL) and
# scanner/momentum/config.py (BAR_FINAL, CRYPTO_DUE_UTC), and from
# the cron-job.org jobs in CLAUDE.md. tests/test_vivek5_checkin.py fails if
# config moves and these do not; the script stays stdlib-only so it runs with
# `python3 -I` from any checkout.
WINDOW = {"asx": ((11, 0), (16, 45), SYD), "nasdaq": ((10, 30), (16, 45), NY)}
CLOSE_GATE = {"asx": (16, 40), "nasdaq": (16, 5)}
# How long after the close gate a missing closing scan is still only "pending":
# the ASX 17:20 close probe (job 8587683) heals a scan stamped 16:26-16:39 that
# the 16:40 ping found too fresh; NASDAQ's 16:10 hourly ping covers its close.
CLOSE_GRACE_MIN = {"asx": 50, "nasdaq": 30}
FIRST_PING = {"asx": (11, 10), "nasdaq": (10, 40)}  # jobs 8587588 / 8587591
FIRST_SCAN_LATE_MIN = 30   # first scan of a session this long after its ping = that ping was lost
GAP_FLAG_MIN = 80          # hourly pings: a gap longer than this inside a session is a miss
CRYPTO_GAP_FLAG_MIN = 120  # crypto pings hourly at :22; one ~100 min gap is normal
MOMENTUM_OWE = {"asx": ((16, 40), SYD), "nasdaq": ((16, 30), NY)}  # the bar-final (momentum BAR_FINAL)
MOMENTUM_CRYPTO_DUE_UTC = (8, 0)  # crypto: daily, UTC
MOMENTUM_FLAG_H = 3
# Saturday and Sunday (UTC) crypto Momentum rides GitHub's crons only (the digest
# ladder that also wakes it runs Mon-Fri UTC); on those days it lands hours late.
MOMENTUM_CRYPTO_WEEKEND_FLAG_H = 7
IGNITION_BAR_FINAL = {"asx": ((16, 40), SYD), "nasdaq": ((16, 30), NY)}  # crypto: UTC daily bar
IGNITION_FLAG_H = 10       # its GitHub crons land late; past this the screen is missing
# PhaseMap scans each market after its close on weekdays and all three overnight
# (GitHub's 08:30 UTC cron, at any hour, most often 01:30-07:45 AEDT); run_date is
# the Melbourne date a market was published, so last night's file can carry
# yesterday's. A run_date older than YESTERDAY is the depth-proof rule; the commit
# time (full clones only) catches a missed day about 15 h sooner. It is the newest
# of the three files': one already published that day is not written again.
PHASEMAP_MAX_AGE_H = 30
IGNITION_CRYPTO_GRACE_H = 2  # the page's STALE badge lights 6 h past the UTC bar; its cron lands ~16:45-17:00

REPO = "."
REV = "origin/main"


def git(*args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True, check=True,
                          env=env).stdout


def load(path: str, rev: str | None = None):
    try:
        return json.loads(git("show", f"{rev or REV}:{path}"))
    except subprocess.CalledProcessError:
        return None


def ts(s) -> dt.datetime:
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def mel(t: dt.datetime, fmt: str = "%a %H:%M") -> str:
    return t.astimezone(MEL).strftime(fmt)


def ago(t: dt.datetime, now: dt.datetime) -> str:
    m = (now - t).total_seconds() / 60
    if m < 90:
        return f"{m:.0f} min ago"
    if m < 48 * 60:
        return f"{m / 60:.1f} h ago"
    return f"{m / 1440:.1f} days ago"


def dur(t: dt.datetime, now: dt.datetime) -> str:
    return ago(t, now).replace(" ago", "")


def at(day: dt.date, hm: tuple[int, int], tz) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(*hm), tz)


def last_weekday_at(now: dt.datetime, hm, tz) -> dt.datetime:
    """The most recent weekday moment hm (in tz) that is at or before now."""
    d = now.astimezone(tz).date()
    for _ in range(8):
        cand = at(d, hm, tz)
        if d.weekday() < 5 and cand <= now:
            return cand
        d -= dt.timedelta(days=1)
    return at(d, hm, tz)


def clocks(now: dt.datetime) -> str:
    """Today's New York offset from Melbourne, read from the tz database. The
    skill's schedule.md pairs New York times with Melbourne ones for ONE season
    (its header names it); this line is how a check-in sees that season pass
    (US summer time starts the second Sunday of March, Melbourne's the first
    Sunday of October; they end the first Sunday of November and of April)."""
    m, n = now.astimezone(MEL), now.astimezone(NY)
    hours = (m.utcoffset() - n.utcoffset()).total_seconds() / 3600
    return (f"clocks: Melbourne {m:%Z}, New York {n:%Z}: New York + {hours:.0f} h = Melbourne "
            "(schedule.md pairs New York and Melbourne times for the season its header names)")


def in_window(m: str, t: dt.datetime) -> bool:
    (h0, h1, tz) = WINDOW[m]
    lt = t.astimezone(tz)
    return lt.weekday() < 5 and h0 <= (lt.hour, lt.minute) <= h1


def closures(rules, m: str) -> dict:
    """The market's full-day exchange closures, {ISO date: name}, as the engine
    published them (bot_rules.json `market_holidays`). {} for crypto, for a
    rules file from before 22 Dec 2026 and for anything unreadable."""
    table = rules.get("market_holidays") if isinstance(rules, dict) else None
    days = table.get(m) if isinstance(table, dict) else None
    return days if isinstance(days, dict) else {}


def closure_name(shut: dict, iso: str) -> str:
    """A listed closure's short name ("Boxing Day", never its "(observed; ...)"
    note). The DATE being listed is what shuts the market, as in the engine's
    gate, so a day with no usable name is still named."""
    name = shut.get(iso)
    return (name.split(" (")[0] if isinstance(name, str) else "") or "exchange closure"


def time_stop_day(entry: dt.date, m: str, hold_max: int, shut: dict) -> tuple[dt.date, list[str]]:
    """The first day the bot CAN time-stop a pre-TP1 row, and the closures that
    pushed it there: the day after hold_max calendar days, rolled past a stock
    market's weekend and its listed closures (`shut`), because the bot books
    nothing on a day with no session (owner, 22 Dec 2026). A copy of
    scanner/time_stop.py time_stop_due -- this script imports nothing from the
    repo -- and tests/test_vivek5_checkin.py runs the engine's own case table
    through it."""
    day, past = entry + dt.timedelta(days=hold_max + 1), []
    while m != "crypto" and (day.weekday() >= 5 or day.isoformat() in shut):
        if day.isoformat() in shut:
            past.append(f"{day:%a %d %b} {closure_name(shut, day.isoformat())}")
        day += dt.timedelta(days=1)
    return day, past


FLAGS: list[str] = []      # looks wrong
WAITING: list[str] = []    # not due yet / normal lag worth saying out loud


def section(title: str) -> None:
    print(f"\n== {title}")


# ---------------------------------------------------------------------------
def scans(now: dt.datetime) -> None:
    section("SCANS (Melbourne time; trigger h = cron-job.org heartbeat, c = GitHub cron, m = manual)")
    fh = load("public/data/funnel_history.json") or {"markets": {}}
    rules = load("public/data/bot_rules.json") or {}
    health = load("data/scan_health.json") or {}
    for m in ("asx", "nasdaq", "crypto"):
        col = fh["markets"].get(m) or {"t": [], "trigger": []}
        trig = col.get("trigger") or []
        off = len(col["t"]) - len(trig)          # align from the END if lengths differ
        rows = [(ts(x), (trig[i - off] if 0 <= i - off < len(trig) else "") or "?")
                for i, x in enumerate(col["t"])]
        prices = load(f"public/data/{m}_prices.json") or {}
        vivek_meta = {}
        last = ts(prices["generated_at"]) if prices.get("generated_at") else None
        dry = (health.get(m) or {}).get("dry", 0)
        if m == "crypto":
            recent = [(t, k) for t, k in rows if now - t <= dt.timedelta(hours=24)]
            gaps = [(b[0] - a[0]).total_seconds() / 60 for a, b in zip(recent, recent[1:])]
            big = [f"{mel(recent[i][0])}->{mel(recent[i + 1][0])} ({g:.0f} min)"
                   for i, g in enumerate(gaps) if g > CRYPTO_GAP_FLAG_MIN]
            kinds = {k: sum(1 for _, x in recent if x == k) for k in sorted({x for _, x in recent})}
            print(f"crypto: {len(recent)} scans in the last 24 h {kinds}; last {mel(last) if last else '?'}"
                  f" ({ago(last, now) if last else 'never'})")
            if last and now - last > dt.timedelta(hours=2):
                FLAGS.append(f"crypto has not scanned for {dur(last, now)} (pings run hourly at :22)")
            if big:
                FLAGS.append("crypto gaps over 2 h in the last 24 h: " + ", ".join(big))
        else:
            h0, h1, tz = WINDOW[m]
            # The session the owner means: today's if it has started, else the last weekday's.
            open_today = at(now.astimezone(tz).date(), h0, tz)
            sess_day = (now.astimezone(tz).date() if now >= open_today and now.astimezone(tz).weekday() < 5
                        else last_weekday_at(now, h0, tz).astimezone(tz).date())
            close_gate = at(sess_day, CLOSE_GATE[m], tz)
            day_rows = [(t, k) for t, k in rows if t.astimezone(tz).date() == sess_day]
            lo, hi = at(sess_day, h0, tz) - dt.timedelta(minutes=30), close_gate + dt.timedelta(minutes=75)
            sess = [(t, k) for t, k in day_rows if lo <= t <= hi]
            times = " ".join(f"{mel(t, '%H:%M')}{k[0]}" for t, k in sess)
            off_hours = len(day_rows) - len(sess)
            closed_scan = next((t for t, _ in day_rows if t >= close_gate), None)  # a late catch-up still counts
            label = "ASX" if m == "asx" else "NASDAQ"
            where = "" if m == "asx" else " New York"
            print(f"{m}: the {sess_day:%a %d %b}{where} session: {len(sess)} scans [{times}]"
                  + (f" (+{off_hours} outside trading hours)" if off_hours else ""))
            listed = closures(rules, m)
            if sess_day.isoformat() in listed:
                # Scans still run on a closure (the freshness alarms read their stamps); they read
                # the last session's close, and the bot books nothing on that day, by rule. The line
                # never claims a scan that is not recorded. In the first 30 minutes none is due yet
                # (the same wait the "no scans at all this session" flag below gives the first
                # ping); after that LOOKS WRONG lists the outage.
                early = sess_day == now.astimezone(tz).date() and now < open_today + dt.timedelta(minutes=30)
                ran = ("the scans ran on the last session's close" if sess else
                       f"only {len(day_rows)} scan(s) outside trading hours are recorded for it" if day_rows else
                       "its first scan is not in yet (they still run on a closure, on the last "
                       "session's close)" if early else
                       "NO scan is recorded for it (they still run on a closure, on the last session's close)")
                print(f"    {label} was SHUT all day on {sess_day:%a %d %b} "
                      f"({closure_name(listed, sess_day.isoformat())}): {ran}, "
                      "and the paper bot opens, closes and time-stops nothing on a shut day")
            # gaps inside the window, up to now or the window end
            win_end = min(now, at(sess_day, h1, tz))
            pts = [at(sess_day, h0, tz)] + [t for t, _ in sess if in_window(m, t)] + [win_end]
            gaps = [(a, b) for a, b in zip(pts, pts[1:]) if (b - a).total_seconds() / 60 > GAP_FLAG_MIN]
            if gaps:
                spans = ", ".join(f"{mel(a, '%H:%M')}-{mel(b, '%H:%M')}" for a, b in gaps)
                FLAGS.append(f"{label}: {len(gaps)} gap(s) over {GAP_FLAG_MIN} min with no scan in the "
                             f"{sess_day:%a %d %b}{where} session, Melbourne {spans} "
                             f"(hourly pings should give a scan ~5 min past each hour)")
            # the first ping's scan: a gap from the window open would not reach 80 min
            first_ping = at(sess_day, FIRST_PING[m], tz)
            late_by = first_ping + dt.timedelta(minutes=FIRST_SCAN_LATE_MIN)
            in_win = [t for t, _ in sess if in_window(m, t)]
            if in_win and now >= late_by and in_win[0] > late_by:
                FLAGS.append(f"{label}: the session's first scan (due ~{mel(first_ping + dt.timedelta(minutes=5), '%H:%M')} "
                             f"Melbourne) did not land until {mel(in_win[0], '%H:%M')}; that ping's scan was lost")
            gate_txt = f"{CLOSE_GATE[m][0]:02d}:{CLOSE_GATE[m][1]:02d} {'Sydney' if m == 'asx' else 'New York'}"
            grace_end = close_gate + dt.timedelta(minutes=CLOSE_GRACE_MIN[m])
            if closed_scan:
                print(f"    closing scan: {mel(closed_scan)} (counts from {gate_txt})")
            elif now >= grace_end:
                FLAGS.append(f"{label}: no closing scan for the {sess_day:%a %d %b}{where} session (nothing stamped at/after "
                             f"{gate_txt})")
            elif now >= close_gate:
                WAITING.append(f"{label} closing scan not in yet (counts from {mel(close_gate, '%H:%M')} Melbourne; "
                               + ("the 17:20 close probe covers a late one; " if m == "asx" else "")
                               + f"missing only if still absent at {mel(grace_end, '%H:%M')})")
            else:
                WAITING.append(f"{label} closing scan not due yet (from {mel(close_gate, '%H:%M')} Melbourne)")
            if not sess and now >= open_today + dt.timedelta(minutes=30) and now.astimezone(tz).weekday() < 5:
                FLAGS.append(f"{label}: no scans at all this session (a public holiday does not stop them: they run "
                             "on the last close) - check the runs before saying broken")
            vivek_meta = load(f"public/data/{m}_vivek.json") or {}
            if vivek_meta:
                print(f"    last scan data: {vivek_meta.get('scanned')}/{vivek_meta.get('universe_size')} names, "
                      f"{vivek_meta.get('from_cache')} from cache, {vivek_meta.get('errors')} errors, "
                      f"{(vivek_meta.get('funnel') or {}).get('setups')} setups")
        if dry:
            FLAGS.append(f"{m}: {dry} dry scan run(s) in a row (data/scan_health.json) - it ran but got no prices")


# ---------------------------------------------------------------------------
def lenses(now: dt.datetime) -> None:
    section("AFTER-CLOSE LENSES")
    for m in ("asx", "nasdaq", "crypto"):
        d = load(f"public/data/momentum/{m}.json")
        if not d:
            FLAGS.append(f"momentum {m}: file missing")
            continue
        g = ts(d["generated_at"])
        owe = (last_weekday_at(now, *MOMENTUM_OWE[m]) if m in MOMENTUM_OWE
               else (lambda c: c if c <= now else c - dt.timedelta(days=1))(
                   dt.datetime.combine(now.astimezone(UTC).date(), dt.time(*MOMENTUM_CRYPTO_DUE_UTC), UTC)))
        state = "fresh" if g >= owe else f"OWED since {mel(owe)}"
        print(f"momentum {m}: {mel(g)} ({ago(g, now)}), bar {d.get('last_closed_bar')}, "
              f"{(d.get('summary') or {}).get('hits')} hits - {state}")
        if g < owe:
            late = (now - owe).total_seconds() / 3600
            weekend = m == "crypto" and owe.astimezone(UTC).weekday() in (5, 6)
            limit = MOMENTUM_CRYPTO_WEEKEND_FLAG_H if weekend else MOMENTUM_FLAG_H
            (FLAGS if late > limit else WAITING).append(
                f"momentum {m} owed since {mel(owe)} ({late:.1f} h)" + ("" if late > limit else (
                    " - on Saturdays and Sundays it can land hours late" if weekend
                    else " - normally lands within ~1 h")))
    ic = load("public/data/ignition/crypto.json")
    if not ic:
        FLAGS.append("ignition crypto: file missing")
    else:
        g = ts(ic["generated_at"])
        utc = now.astimezone(UTC)
        want = (utc - dt.timedelta(hours=30)).date().isoformat()
        stale = (ic.get("last_closed_bar") or "") < want or now - g > dt.timedelta(hours=26)
        print(f"ignition crypto: {mel(g)} ({ago(g, now)}), newest bar {ic.get('last_closed_bar')}"
              + (" - STALE on the page" if stale else ""))
        if stale:
            # the badge lights at 06:00 UTC sharp; the screen usually lands minutes later
            past_grace = (utc.hour * 60 + utc.minute) >= (6 + IGNITION_CRYPTO_GRACE_H) * 60 \
                or now - g > dt.timedelta(hours=26)
            (FLAGS if past_grace else WAITING).append(
                "ignition crypto is STALE on the page (no completed bar from UTC-yesterday)"
                + ("" if past_grace else f" - its cron usually lands by {mel(utc.replace(hour=8, minute=0), '%H:%M')} Melbourne"))
    for m, (hm, tz) in IGNITION_BAR_FINAL.items():
        d = load(f"public/data/ignition/{m}.json")
        if not d:
            FLAGS.append(f"ignition {m}: file missing")
            continue
        g = ts(d["generated_at"])
        close = last_weekday_at(now, hm, tz)
        print(f"ignition {m}: {mel(g)} ({ago(g, now)}), newest bar {d.get('last_closed_bar')}"
              + ("" if g >= close else f" - not yet screened since the {mel(close)} bar went final"))
        if g < close:
            hrs = (now - close).total_seconds() / 3600
            (FLAGS if hrs > IGNITION_FLAG_H else WAITING).append(
                f"ignition {m.upper()} not screened since the {mel(close)} bar went final ({hrs:.1f} h)"
                + ("" if hrs > IGNITION_FLAG_H else " - its GitHub cron usually lands within an hour or two, sometimes much later"))
    pm_paths = {m: f"public/data/phasemap/{m}/latest.json" for m in ("asx", "nasdaq", "crypto")}
    pm = {m: load(p) or {} for m, p in pm_paths.items()}
    rd = pm["asx"].get("run_date")
    # %P is empty on a shallow clone's boundary commit, which git reports as touching
    # every file: its date is not when PhaseMap ran, so it must not be shown as one.
    last = git("log", "-1", "--format=%cI %P", REV, "--", *pm_paths.values()).split()
    ran = ts(last[0]) if len(last) >= 2 else None
    print(f"phasemap: run_date {rd}, " + (f"last ran {mel(ran, '%a %d %b %H:%M')} ({ago(ran, now)})" if ran
                                          else "run time unknown (history too shallow)")
          + "; bars to " + ", ".join(f"{m} {d.get('as_of') or '?'}" for m, d in pm.items()))
    yesterday = now.astimezone(MEL).date() - dt.timedelta(days=1)
    if not rd:
        FLAGS.append("PhaseMap latest.json has no run_date")
    elif rd < yesterday.isoformat():
        FLAGS.append(f"PhaseMap has not run since {rd} (due after each close on weekdays, and overnight at any hour)")
    elif ran and now - ran > dt.timedelta(hours=PHASEMAP_MAX_AGE_H):
        FLAGS.append(f"PhaseMap last ran {ago(ran, now)} (due after each close on weekdays, and overnight at any hour)")
    for path, label, limit_h in (("data/alert_forward_returns.json", "edge ledgers", 30),):
        d = load(path) or {}
        stamp = d.get("updated_at") or d.get("generated_at")
        if stamp:
            g = ts(stamp)
            print(f"{label}: {mel(g, '%a %d %b %H:%M')} ({ago(g, now)})")
            if now - g > dt.timedelta(hours=limit_h):
                FLAGS.append(f"{label} not updated for {dur(g, now)}")
    dirs = sorted(x.split("/")[-1] for x in git("ls-tree", "--name-only", REV, "backups/").split()
                  if x.split("/")[-1][:2] == "20")
    if dirs:
        n = dirs[-1]
        g = ts(n[:10] + "T" + n[11:].replace("-", ":") + "+00:00")
        print(f"backup: {mel(g, '%a %d %b %H:%M')} ({ago(g, now)}), {len(dirs)} kept")
        if now - g > dt.timedelta(hours=26):
            FLAGS.append(f"newest bot-book backup is {ago(g, now)} (limit 26 h)")


# ---------------------------------------------------------------------------
def book(now: dt.datetime, since: dt.datetime) -> None:
    section(f"PAPER BOT (changes since {mel(since, '%a %d %b %H:%M')})")
    rules = load("public/data/bot_rules.json") or {}
    cap = rules.get("max_open_total", 60)
    hold_max = rules.get("max_hold_days", 28)
    zone = {"asx": SYD, "nasdaq": NY}
    total = 0
    stalled = 0
    for m in ("asx", "nasdaq", "crypto"):
        path = f"journal/vivek_bot_book.{m}.json"
        b = load(path)
        if not b:
            FLAGS.append(f"bot book {m}: missing or unreadable")
            continue
        g = (b.get("guard") or {}).get(m) or {}
        upd = ts(b["updated_at"])
        total += len(b["open"])
        cur = "A$" if m == "asx" else "$"
        guard = (f"BREACHED ({g.get('breach_kind')}) - new entries halted, nothing sold" if g.get("breached")
                 else "clear")
        print(f"{m}: {len(b['open'])} open, last updated {mel(upd)} ({ago(upd, now)}); loss guard {guard}: "
              f"day {cur}{g.get('session_usd', 0):+,.0f} of -{cur}{g.get('limit_usd', 0):,.0f}, "
              f"week {cur}{g.get('week_usd', 0):+,.0f} of -{cur}{g.get('week_limit_usd', 0):,.0f}")
        if g.get("breached"):
            FLAGS.append(f"{m} loss guard breached ({g.get('breach_kind')}): the guard working, new entries halted for the day")
        shut = closures(rules, m)
        today = now.astimezone(zone[m]).date().isoformat() if m in zone else ""
        if today in shut:
            print(f"    exchange shut today ({closure_name(shut, today)}): the bot opens, closes and time-stops "
                  "nothing on a shut day, by rule; rows are marked at the last session's close")
        if m == "crypto" and now - upd > dt.timedelta(hours=2):
            FLAGS.append(f"crypto bot book not updated for {dur(upd, now)}")
        # exact opens/closes since `since`, from the book's own git history
        then_sha = git("log", REV, "-1", f"--until={since.isoformat()}", "--format=%H", "--", path).strip()
        if then_sha:
            tb = load(path, then_sha) or {"open": [], "closed": []}
            was_open = {p["id"] for p in tb["open"]}
            was_closed = {t["id"] for t in tb["closed"]}
            for p in b["open"] + b["closed"]:
                if p["id"] not in was_open and p["id"] not in was_closed:
                    flag = "; ".join(f["note"] for f in p.get("review") or [])
                    print(f"    OPENED {p['symbol']} {p.get('grade')} {p.get('timeframe')} {p.get('entry_type')} "
                          f"at {p['entry']:g}, stop {p['stop']:g}" + (f" - REVIEW: {flag}" if flag else ""))
            for t in b["closed"]:
                if t["id"] not in was_closed:
                    who = "you" if t.get("exit_reason") in (None, "", "manual") else "the rules"
                    print(f"    CLOSED {t['symbol']} {t.get('exit_date')} {t.get('exit_reason') or 'by hand'} "
                          f"({who}) {t.get('realized_r', 0):+.2f}R")
        else:
            print("    (git history too shallow to diff; run git fetch --deepen=300 origin main)")
        unpriced = sorted(((p["unpriced_runs"], p["symbol"]) for p in b["open"] if p.get("unpriced_runs")),
                          reverse=True)
        if unpriced:
            FLAGS.append(f"{m}: {len(unpriced)} held name(s) had no price on the last run, so their stops were "
                         "not tested: " + ", ".join(f"{s_} ({n} run{'s' if n > 1 else ''})" for n, s_ in unpriced))
        for p in b["open"]:
            why = []
            if p.get("unpriced_runs"):
                why.append(f"NO PRICE for {p['unpriced_runs']} run(s), its stop is not being tested")
            last, stop, risk = p.get("last_mark") or p["entry"], p["stop"], p.get("risk") or 0
            if risk and (last - stop) / risk < 0.25:
                why.append(f"{(last - stop) / risk:.2f}R above its stop")
            try:
                # Counted from the market's own date NOW, never older than the book's last
                # save: on a Monday morning the book was last saved on Friday, and a count
                # from Friday read "in 4 day(s)" beside a date one day away.
                mkt_day = now.astimezone(zone.get(m, UTC)).date()
                try:
                    book_day = dt.date.fromisoformat(b["summary"]["updated_day"])
                except (KeyError, TypeError, ValueError):
                    book_day = mkt_day      # no readable save day: the market's own date
                cur_day = max(book_day, mkt_day)
                entry_day = dt.date.fromisoformat(str(p["entry_date"])[:10])
                held = (cur_day - entry_day).days
            except (KeyError, TypeError, ValueError):
                held, entry_day = 0, None
            if entry_day is not None and not p.get("tp1_hit") and hold_max > 0 and held >= hold_max - 3:
                # the day the ENGINE can act: day hold_max + 1, or the next session after a
                # weekend or a listed closure (never "in 0 days" on a day the market is shut)
                due, past = time_stop_day(entry_day, m, hold_max, shut)
                left = (due - cur_day).days
                moved = f"; shut {' and '.join(past)}" if past else ""
                why.append(f"time stop in {left} day(s) ({due:%a %d %b}{moved})" if left > 0 else
                           f"time stop due today ({due:%a %d %b}{moved}): it goes at the first in-session scan "
                           "with a price" if left == 0 else
                           f"time stop was due {due:%a %d %b}{moved} and has not fired ({-left} day(s) late)")
            if p.get("stale_pinged"):
                stalled += 1
            if why:
                print(f"    WATCH {p['symbol']}: " + ", ".join(why))
    print(f"total: {total}/{cap} open" + (" - book FULL, new setups are skipped by design" if total >= cap else
                                            f", {cap - total} free"))
    if stalled:
        print(f"stalled (14+ days, under 0.5R either way): {stalled} positions - shown on the journal page")


# ---------------------------------------------------------------------------
def confluence(now: dt.datetime, since: dt.datetime) -> None:
    section("CONFLUENCE")
    h = load("public/data/phasemap/alert_history.json") or {}
    new = [e for e in h.get("entries") or [] if e.get("date") and ts(e["date"]) >= since]
    by = {}
    for e in new:
        by[e.get("count")] = by.get(e.get("count"), 0) + 1
    triples = [f"{e['market']} {e['ticker']} {e['side']}" for e in new if (e.get("count") or 0) >= 3]
    print(f"new multi-lens alignments since {mel(since, '%a %H:%M')}: {len(new)} "
          + (str({f'{k}-lens': v for k, v in sorted(by.items())}) if by else ""))
    if triples:
        print("    TRIPLES (all three lenses agree): " + ", ".join(triples))


# ---------------------------------------------------------------------------
def main() -> int:
    global REPO, REV
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--rev", default="origin/main")
    ap.add_argument("--now", help="ISO time to judge at (default: now); use with --rev to replay")
    ap.add_argument("--since", help="window start for book/confluence changes (any git date; default 24 h before now)")
    ap.add_argument("--no-fetch", action="store_true")
    a = ap.parse_args()
    REPO, REV = a.repo, a.rev
    fetch = not a.no_fetch and a.rev == "origin/main"
    if fetch:
        subprocess.run(["git", "-C", REPO, "fetch", "-q", "origin", "main"], check=False)
        try:
            git("rev-parse", "--verify", "-q", "origin/main")
        except subprocess.CalledProcessError:
            REV = "FETCH_HEAD"  # a clone with no remote-tracking refspec only updates FETCH_HEAD
    now = ts(a.now) if a.now else dt.datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=MEL)  # a bare --now means Melbourne
    since = now - dt.timedelta(hours=24)
    if a.since:
        try:
            since = ts(a.since)
        except ValueError:
            # git's own date parser ("yesterday 9am", "3 hours ago"); unlike GNU
            # `date -d` it works on Windows too, and TZ makes "9am" Melbourne's
            # rather than the cloud machine's UTC. Relative forms count from the
            # real clock, not --now. It prints --max-age=<epoch>; unreadable text
            # means "now", which the PAPER BOT header then shows.
            out = git("rev-parse", f"--since={a.since}", env=dict(os.environ, TZ="Australia/Melbourne")).strip()
            since = dt.datetime.fromtimestamp(int(out.split("=", 1)[1]), UTC)
        if since.tzinfo is None:
            since = since.replace(tzinfo=MEL)  # a bare "2026-10-08 09:00" means Melbourne
        if since > now:
            print(f"(--since {a.since!r} is after the check-in time; using the last 24 h instead)")
            since = now - dt.timedelta(hours=24)
    # The book diff needs a commit from before `since`, and a fresh cloud clone is
    # often under a day deep (main takes 30-70 commits a day). Deepen only then.
    if (fetch and git("rev-parse", "--is-shallow-repository").strip() == "true"
            and not git("log", "-1", f"--until={since.isoformat()}", "--format=%H", REV).strip()):
        subprocess.run(["git", "-C", REPO, "fetch", "-q", "--deepen=300", "origin", "main"], check=False)
    head = git("log", "-1", "--format=%h %cI", REV).split()
    print(f"Vivek 5.0 status at {mel(now, '%a %d %b %H:%M %Z')} Melbourne; repo {REV} {head[0]} "
          f"(last commit {mel(ts(head[1]), '%H:%M')})")
    print(clocks(now))
    for fn in (lambda: scans(now), lambda: lenses(now), lambda: book(now, since), lambda: confluence(now, since)):
        try:
            fn()
        except Exception as e:  # one broken section must not hide the rest
            FLAGS.append(f"status script could not read a section: {type(e).__name__}: {e}")
    section("VERDICT FROM REPO DATA")
    print("LOOKS WRONG:" if FLAGS else "LOOKS WRONG: nothing in the repo data")
    for f in FLAGS:
        print(f"  - {f}")
    if WAITING:
        print("NOT DUE YET / NORMAL LAG:")
        for w in WAITING:
            print(f"  - {w}")
    print("NOT CHECKED HERE (use the GitHub tools): failure emails / red runs, whether the digest posted, "
          "kill switch + watchdog lines, cron-job.org pings, the live site.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
