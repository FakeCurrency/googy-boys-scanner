"""Daily Discord digest of HIGH-CONVICTION VIVEK 5.0 plays (2026-09-08).

Two market-specific send slots (owner, 2026-09-09): ASX in the afternoon, NASDAQ
+ Crypto the next Melbourne morning. The times in config.MORNING_PLAYS_SLOTS
(16:30 and 06:30 Melbourne) are a FLOOR, not the send time: a slot goes out once
its market's closing scan is in (config.MORNING_PLAYS_SLOT_GATE).

DELAY-PROOF SCHEDULING (rebuilt 2026-09-10). cron-job.org asks for each slot
every 30 minutes through /api/morning_plays, and morning_plays.yml's own crons
are the backup. Every run names its slot with --slot and sends it when Melbourne
is AT OR PAST the floor, the closing scan is in AND it has not already gone out
today (a per-day marker in the sent-list). GitHub batched free-tier crons 2-5
HOURS late on 2026-09-09 and the old hour-EQUALITY gate no-op'd every delayed
run -- a whole day missed. "at or past" tolerates any delay; the marker stops
every later run that day from double-sending. Net: each slot delivers exactly
once per day, however late.

Collect the qualifying LONG setups for the live slot and post them to a Discord
channel as a CLEAN text list. READ-ONLY to the repo: it reads the COMMITTED
scan JSON (public/data/<market>_vivek.json) and posts -- it never scans, never
touches Yahoo, never commits. Its only state is a small actions/cache file (the
sent-list, below), the same cross-run pattern as the watchdog state. The shape
is evidence_brief.py's.

WHAT QUALIFIES (owner spec): LONG only, never a SHORT; never a fund/REIT/LIC/
preferred (`is_product`); and either
  * HIGH CONVICTION  -- the four-cell rule (owner, 2026-09-20), IMPORTED from
    scanner/conviction.py (conviction.HC_CELLS): grade A/A+ with an ARMED plan
    in a 1W reclaim, 1W break, 3D reclaim or 1D break -- one target mark per
    cell it fires on; or
  * (opt-in) a plain A+ long, when MORNING_PLAYS_INCLUDE_ALL_APLUS is True.

DE-DUP (owner ask, 2026-09-09): a ticker already SENT within the last
MORNING_PLAYS_DEDUP_DAYS days is skipped, so the reader (who charts each name)
is never handed the same ticker twice inside the window. Only tickers that were
ACTUALLY DELIVERED are recorded -- a failed post, a dry run or a missing webhook
records nothing -- and every new name is listed, however many there are, so no
name is ever silently buried. The record is counted from when a name was SENT,
not from when it went high-conviction, so a still-valid setup reappears once the
window passes.

Each market renders as a bold `MARKET PLAYS` header, then each label ONCE as a
sub-heading ("A+ High conviction" / "High conviction" / "A+") with its symbols one
per line -- no per-row arrows (owner, 2026-09-17). Scans still run on a day the
exchange is shut, so the digest still goes out: a line under its header names the
day and the session the prices are from (shut_note).

THE CHANNEL. Discord as an ALERT channel was removed 2026-08-27; this is the
"something new" the owner foreshadowed, on its OWN secret
(config.MORNING_PLAYS_WEBHOOK_ENV = DISCORD_MORNING_WEBHOOK_URL). The webhook
runs through config.clean_secret (the BOM lesson) and posts with a named UA.

Exit codes: 0 on a clean send / a "not my hour" skip / a missing webhook
(setup gap, warned loudly); 1 on a genuine delivery failure, so the run reddens.

    python scripts/morning_plays.py --slot asx      # the scheduled path (once/day)
    python scripts/morning_plays.py --force         # send all markets now (manual test)
    python scripts/morning_plays.py --force --dry-run   # print, post nothing
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys
import urllib.request
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:                # runnable as `python scripts/morning_plays.py`
    sys.path.insert(0, str(ROOT))

from scanner import config, conviction       # noqa: E402
from scanner.time_stop import no_session, time_stop_due  # noqa: E402  (stdlib-only, 3 Nov)
from scripts import _marketclock as clock     # noqa: E402  (REFINE200 #128)

DATA_DIR = ROOT / "public" / "data"
CONTENT_LIMIT = 1900                          # Discord caps `content` at 2000; leave slack


# ── the definition — IMPORTED, never re-typed (scanner/conviction.py) ────────
# Owner ruling 2026-09-20: 1W reclaim / 1W break / 3D reclaim / 1D break, armed,
# grade A/A+. The digest widened with the deck ("Widen to match") and each
# symbol carries one target mark per cell it fires on, like the deck badge.

is_high_conviction = conviction.is_high_conviction
conviction_count = conviction.conviction_count
MARK = "\U0001F3AF"                          # the deck's target mark


def sym(row: dict) -> str:
    """Just the ticker, CLEAN -- no marks (owner 2026-09-21: the 🎯 moved to
    the group HEADER so a copy of the ticker list is pure symbols)."""
    return str(row.get("symbol", "?"))


def _is_long(row: dict) -> bool:
    return str(row.get("dir", "LONG")).upper() != "SHORT"


def qualifies(row: dict) -> bool:
    """LONG, not a fund/REIT, and high-conviction (or a plain A+ when the A+
    opt-in is on)."""
    if not _is_long(row):
        return False
    if row.get("is_product"):                 # fund / REIT / LIC / preferred
        return False
    if is_high_conviction(row):
        return True
    return bool(getattr(config, "MORNING_PLAYS_INCLUDE_ALL_APLUS", False)
                and row.get("grade") == "A+")


def play_label(row: dict) -> str:
    aplus = row.get("grade") == "A+"
    hc = is_high_conviction(row)
    if aplus and hc:
        return "A+ High conviction"
    if hc:
        return "High conviction"
    return "A+" if aplus else ""


# ── loading + selecting ──────────────────────────────────────────────────────

def load_market(market: str, data_dir: pathlib.Path = DATA_DIR) -> dict:
    """Read one market's committed scan JSON, or an empty stand-in if absent."""
    path = data_dir / f"{market}_vivek.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _stamp(generated_at: str | None) -> dt.datetime | None:
    """A scan's `generated_at` as an instant (one without a zone is UTC), or
    None when it is missing or unreadable."""
    try:
        t = dt.datetime.fromisoformat(generated_at)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _scan_age_hours(generated_at: str | None, now_utc: dt.datetime) -> float | None:
    t = _stamp(generated_at)
    return None if t is None else (now_utc - t).total_seconds() / 3600.0


def select(rows: list[dict]) -> list[dict]:
    """Qualifying LONG rows, strongest first: most conviction cells fired,
    then score desc."""
    q = [r for r in rows if qualifies(r)]
    q.sort(key=lambda r: (-conviction_count(r), -(r.get("score") or 0),
                          str(r.get("symbol") or "")))
    return q


# ── de-dup memory: don't re-send a ticker within the window ──────────────────

def _seen_key(market: str, symbol) -> str:
    return f"{market}:{str(symbol or '').upper()}"


def _days_since(iso: str | None, today: dt.date) -> int | None:
    try:
        return (today - dt.date.fromisoformat(iso)).days
    except Exception:
        return None


def load_state(path: pathlib.Path) -> dict:
    """The sent-list state, or empty on a missing/corrupt file. Two maps:
      sent : {market:SYMBOL -> ISO date it was last sent}   (7-day ticker dedup)
      slots: {slot_name    -> ISO date it last went out}    (per-day once marker)
    """
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except Exception:
        data = {}
    sent = data.get("sent") if isinstance(data, dict) else None
    slots = data.get("slots") if isinstance(data, dict) else None
    return {"sent": dict(sent) if isinstance(sent, dict) else {},
            "slots": dict(slots) if isinstance(slots, dict) else {}}


def save_state(path: pathlib.Path, state: dict) -> None:
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"sent": state.get("sent", {}), "slots": state.get("slots", {}),
               "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def filter_unseen(picks_by_market: dict[str, list[dict]], sent: dict[str, str],
                  today: dt.date, window: int) -> dict[str, list[dict]]:
    """Drop rows whose ticker was sent within the last `window` days."""
    if window <= 0:
        return {m: list(v) for m, v in picks_by_market.items()}
    out: dict[str, list[dict]] = {}
    for market, rows in picks_by_market.items():
        kept = []
        for r in rows:
            d = _days_since(sent.get(_seen_key(market, r.get("symbol"))), today)
            if d is not None and 0 <= d < window:
                continue
            kept.append(r)
        out[market] = kept
    return out


def record_sent(sent: dict[str, str], delivered_by_market: dict[str, list[dict]],
                today: dt.date, window: int) -> dict[str, str]:
    """Stamp today onto every DELIVERED ticker, then forget anything now past
    the window (it can no longer suppress, so the file stays tiny)."""
    iso = today.isoformat()
    for market, rows in delivered_by_market.items():
        for r in rows:
            sent[_seen_key(market, r.get("symbol"))] = iso
    if window > 0:
        for k in list(sent):
            d = _days_since(sent[k], today)
            if d is None or d >= window:
                del sent[k]
    return sent


# ── formatting the clean text (pure) ─────────────────────────────────────────

LABEL_ORDER = ("A+ High conviction", "High conviction", "A+")
# The owner's 2026-09-21 mockup writes the conviction label as "High conviction
# A+"; the internal play_label() text stays as-is (other code groups on it), and
# this maps it to the header wording. The 🎯 cell count is appended per
# sub-group, so the copyable tickers below the header carry no emoji at all.
HEADER_TEXT = {
    "A+ High conviction": "High conviction A+",
    "High conviction": "High conviction",
    "A+": "A+",
}


def _market_block(market: str, picks: list[dict], age: float | None,
                  stale_h: float, already_sent: int = 0) -> list[str]:
    """One market, GROUPED BY LABEL (owner, 2026-09-17): a bold `MARKET PLAYS`
    header, then a sub-heading per (label, cell-count) carrying the 🎯 marks,
    with its symbols CLEAN one per line beneath -- so the ticker list copies as
    pure letters (owner 2026-09-21). Strongest label group first (LABEL_ORDER),
    fewer marks first inside a label. An empty list says whether the market had
    no play or `already_sent` ones that the de-dup held back."""
    lines = [f"**{market.upper()} PLAYS**"]
    if not picks:
        lines.append(f"(nothing new: {already_sent} already shared in the last "
                     f"{config.MORNING_PLAYS_DEDUP_DAYS} days)" if already_sent
                     else "(none today)")
    for label in LABEL_ORDER:
        group = [r for r in picks if play_label(r) == label]
        if not group:
            continue
        head = HEADER_TEXT.get(label, label)
        # Sub-group by conviction cell count and render one header per count,
        # fewer marks first (owner mockup). A non-HC "A+" group is count 0, so
        # its header is just "A+" with no mark.
        by_count: dict[int, list[dict]] = {}
        for r in group:
            by_count.setdefault(conviction_count(r), []).append(r)
        for count in sorted(by_count):
            header = f"{head} {MARK * count}" if count else head
            lines.append(header)
            lines.extend(sym(r) for r in by_count[count])
            lines.append("")
    if lines[-1] == "":
        lines.pop()
    if age is not None and stale_h and age > stale_h:
        lines.append(f"_(scan {age:.0f}h old)_")
    return lines


def next_time_stop(data_dir: pathlib.Path, max_hold: int,
                   today: dt.date | None = None) -> dt.date | None:
    """The first day an open pre-TP1 position's time stop falls due, on the
    engine's convention (scanner.time_stop.time_stop_due, the one Python
    definition; journal.js timeStopOf is the browser's). None when nothing is
    due (or the book is unreadable). This job runs on a bare Python: every
    import here stays stdlib-only (tests/test_bare_python_jobs.py; 3 Nov)."""
    if not max_hold > 0:
        return None
    try:
        book = json.loads((data_dir / "vivek_bot_book.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    due = [d for d in (time_stop_due(r, max_hold) for r in book.get("open") or [])
           if d is not None and (today is None or d >= today)]
    return min(due) if due else None


def bot_capacity_line(data_dir: pathlib.Path, today: dt.date | None = None) -> str | None:
    """One line when the paper bot has no slot to open anything (the owner's
    "20 more", 2 Nov): the digest lists the plays either way, so it says when
    a listed play is one the bot cannot take. None while a slot is free or
    bot_rules.json is unreadable -- the digest never guesses."""
    try:
        rules = json.loads((data_dir / "bot_rules.json").read_text(encoding="utf-8"))
        open_n, cap = int(rules.get("open_total")), int(rules.get("max_open_total"))
    except (OSError, ValueError, TypeError):
        return None
    if cap <= 0 or open_n < cap:
        return None
    try:
        hold = int(rules.get("max_hold_days") or 0)
    except (TypeError, ValueError):
        hold = 0
    nxt = next_time_stop(data_dir, hold, today)
    when = f"; its next time stops fall due {nxt:%a} {nxt.day} {nxt:%b}" if nxt else ""
    return (f"_Bot book full ({open_n}/{cap}): the paper bot opens none of these "
            f"until a position closes{when}._")


def shut_note(market: str, generated_at: str | None) -> str | None:
    """One line when the newest session behind this scan is a day the exchange
    was shut (config.MARKET_HOLIDAYS): the scan ran and stamped that day all the
    same, on the prices of the session before. Read off the scan's own stamp, so
    a list from the first day back never carries it. None after an ordinary
    session and for a 24/7 market."""
    session, stamp = config.VIVEK_JOURNAL_SESSION.get(market), _stamp(generated_at)
    if not session or stamp is None:
        return None
    day = clock.latest_weekday_at(stamp, config.MARKETS[market].timezone, *session[:2]).date()
    shut = config.MARKET_HOLIDAYS.get(market, {})
    if day.isoformat() not in shut:
        return None
    name = shut[day.isoformat()].split(" (")[0]            # "Boxing Day (observed; ...)"
    last = day
    while no_session(market, last):                        # the bot's own test of a shut day
        last -= dt.timedelta(days=1)
    return (f"_{market.upper()} was shut {day:%a} {day.day} {day:%b} ({name}): "
            f"prices are from {last:%a} {last.day} {last:%b}._")


def build_messages(picks_by_market: dict[str, list[dict]],
                   ages: dict[str, float | None],
                   when_label: str, already_sent: dict[str, int] | None = None,
                   bot_line: str | None = None,
                   notes: tuple[str, ...] = ()) -> list[str]:
    """One or more Discord `content` strings (chunked to CONTENT_LIMIT).

    `already_sent` is how many of each market's plays the de-dup held back: it
    tells an empty list with no plays at all from one with nothing new.
    `bot_line` (bot_capacity_line) goes under the header when there are plays;
    `notes` (shut_note) go under it every time.
    """
    already_sent = already_sent or {}
    header = "\n".join([f"\U0001f3af **VIVEK 5.0 plays — {when_label}**", *notes])
    markets_label = " + ".join(m.upper() for m in picks_by_market) or "the market"
    if not sum(len(v) for v in picks_by_market.values()):
        if any(already_sent.values()):
            return [header + f"\nNo new plays today — every current "
                    f"high-conviction name was already shared in the last "
                    f"{config.MORNING_PLAYS_DEDUP_DAYS} days."]
        return [header + f"\nNo high-conviction plays across {markets_label} "
                "today."]

    stale_h = float(getattr(config, "MORNING_PLAYS_STALE_H", 20.0) or 0)
    lines = [header] + ([bot_line] if bot_line else [])
    for market, picks in picks_by_market.items():
        lines.append("")
        lines.extend(_market_block(market, picks, ages.get(market), stale_h,
                                   already_sent.get(market, 0)))
    url = str(getattr(config, "MORNING_PLAYS_APP_URL", "") or "").strip()
    if url:
        lines += ["", url]
    return _chunk(lines)


def _chunk(lines: list[str], limit: int = CONTENT_LIMIT) -> list[str]:
    """Pack lines into <=limit-char messages, never splitting a line."""
    out, cur = [], ""
    for ln in lines:
        piece = (cur + "\n" + ln) if cur else ln
        if len(piece) > limit and cur:
            out.append(cur)
            cur = ln
        else:
            cur = piece
    if cur:
        out.append(cur)
    return out or [""]


# ── posting ──────────────────────────────────────────────────────────────────

def post(webhook: str, payload: dict, ua: str, urlopen=urllib.request.urlopen) -> int:
    """POST one payload; return the HTTP status. Raises on transport failure."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook, data=data, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": ua})
    with urlopen(req, timeout=20) as resp:
        return int(getattr(resp, "status", None) or resp.getcode())


# ── the run ──────────────────────────────────────────────────────────────────

def slot_markets(now_local: dt.datetime, force: bool):
    """Legacy hour-gate, used ONLY by a bare local run (no --slot, no --force).

    Returns the slot whose Melbourne HOUR is live, the whole union under --force,
    or None. The scheduled path does NOT use this -- it uses --slot + slot_due(),
    which tolerates GitHub's multi-hour cron delays. Kept so a plain
    `python morning_plays.py` on a laptop still does something sensible.
    """
    if force:
        return config.MORNING_PLAYS_MARKETS
    slot = config.MORNING_PLAYS_SCHEDULE.get(now_local.hour)
    return tuple(slot) if slot else None


def _slot_floor(slot_name: str, now_local: dt.datetime) -> dt.datetime:
    """The slot's floor (config.MORNING_PLAYS_SLOTS) on `now_local`'s own date."""
    slot = config.MORNING_PLAYS_SLOTS[slot_name]
    return now_local.replace(hour=int(slot["hour"]), minute=int(slot.get("minute", 0)),
                             second=0, microsecond=0)


def slot_due(slot_name: str, now_local: dt.datetime, slots_sent: dict[str, str]):
    """(due, reason) for a named slot on this run.

    Due iff Melbourne is AT OR PAST the slot's target time today AND the slot has
    not already gone out today. "at or past" is what makes a delayed cron still
    send; the per-day marker is what stops the slot's other DST cron (or any
    repeat run) from double-sending. reason is for the log: before / done / due.
    """
    if now_local < _slot_floor(slot_name, now_local):
        return False, "before"                       # too early (wrong-DST early cron)
    if slots_sent.get(slot_name) == now_local.date().isoformat():
        return False, "done"                         # already sent today
    return True, "due"


def _close_on(local: dt.datetime, gate: dict) -> dt.datetime:
    """The gate's close time on `local`'s own date, in the gate's zone."""
    return clock.at_local(local, gate["tz"], gate["hour"], gate.get("minute", 0))


def latest_close(gate: dict, now_utc: dt.datetime) -> dt.datetime:
    """The most recent WEEKDAY session close at or before now, in the gate's zone.

    Sunday morning walks back to Friday's close; a Monday before the bell walks
    back to Friday's too. (A holiday Monday reads as a Monday close -- scan.yml
    still runs and stamps a Monday generated_at, so the gate passes and the
    digest goes out with shut_note's line.)
    Before today's close this is the PREVIOUS session's close, so it only means
    "the close this slot owes" once that session is over -- scan_is_post_close
    refuses first while the owed session is still running (session_in_progress).
    """
    return clock.latest_weekday_at(now_utc, gate["tz"], gate["hour"],
                                   gate.get("minute", 0))


def session_in_progress(slot_name: str, now_utc: dt.datetime) -> bool:
    """True while the session this slot OWES is still running: a weekday in the
    gated market's zone, at/after its open (config.VIVEK_JOURNAL_SESSION), before
    today's close gate, and opened at/before the slot's floor on today's
    Melbourne date.

    Without this the gate compared a mid-session scan with YESTERDAY's close and
    passed it: under AEDT+EST the 20:15 UTC ladder rung is 07:15 Melbourne (past
    the 06:30 floor) but 15:15 New York, so the US digest went out on a
    mid-session list and marked itself done before the post-close scan landed.

    A session that opened AFTER the floor belongs to TOMORROW's slot: under
    AEST+EDT, 23:30-23:59 Melbourne is 09:30-09:59 New York on the same date,
    and tonight's slot still owes the previous, closed session.
    An ungated slot or a market with no session table entry (24/7) is never
    "in progress".
    """
    gate = config.MORNING_PLAYS_SLOT_GATE.get(slot_name) or {}
    session = config.VIVEK_JOURNAL_SESSION.get(gate.get("market"))
    if not session:
        return False
    local = now_utc.astimezone(ZoneInfo(gate["tz"]))
    opened = local.replace(hour=int(session[0]), minute=int(session[1]),
                           second=0, microsecond=0)
    floor = _slot_floor(slot_name, now_utc.astimezone(ZoneInfo(config.MORNING_PLAYS_TZ)))
    return (local.weekday() < 5 and opened <= floor
            and opened <= local < _close_on(local, gate))


def scan_is_post_close(slot_name: str, generated_at: str | None,
                       now_utc: dt.datetime) -> tuple[bool, str]:
    """(ok, why): may this slot send off a scan stamped `generated_at`?

    ok iff the session this slot owes is NOT still in progress AND the scan was
    generated AT/AFTER the gating market's latest weekday close
    (config.MORNING_PLAYS_SLOT_GATE). A slot with no gate is always ok.
    No / unreadable timestamp is NOT ok: sending a mid-session list because the
    stamp was missing is the exact failure the gate exists to stop.
    """
    gate = config.MORNING_PLAYS_SLOT_GATE.get(slot_name)
    if not gate:
        return True, "ungated"
    if session_in_progress(slot_name, now_utc):
        local = now_utc.astimezone(ZoneInfo(gate["tz"]))
        return False, (f"{gate['market']} session in progress ({local:%a %H:%M} "
                       f"{gate['tz']}, close gate {_close_on(local, gate):%H:%M})")
    if not generated_at:
        return False, f"no generated_at on the {gate['market']} scan"
    t = _stamp(generated_at)
    if t is None:
        return False, f"unreadable generated_at {generated_at!r}"
    tz = ZoneInfo(gate["tz"])
    close = latest_close(gate, now_utc)
    scan_local = t.astimezone(tz)
    if scan_local >= close:
        return True, (f"{gate['market']} scan {scan_local:%a %H:%M} is past the "
                      f"{close:%a %H:%M} close ({gate['tz']})")
    return False, (f"{gate['market']} scan {scan_local:%a %H:%M} predates the "
                   f"{close:%a %H:%M} close ({gate['tz']})")


def gather(markets, data_dir: pathlib.Path,
           now_utc: dt.datetime) -> tuple[dict, dict, tuple[str, ...]]:
    """(qualifying rows, scan age in hours) per market, and the shut-day lines."""
    picks_by_market: dict[str, list[dict]] = {}
    ages: dict[str, float | None] = {}
    notes: list[str | None] = []
    for market in markets:
        payload = load_market(market, data_dir)
        generated_at = payload.get("generated_at")
        picks_by_market[market] = select(payload.get("results", []))
        ages[market] = _scan_age_hours(generated_at, now_utc)
        notes.append(shut_note(market, generated_at))
    return picks_by_market, ages, tuple(n for n in notes if n)


def deliver(messages: list[str], dry_run: bool) -> tuple[int, bool]:
    """Emit the messages. Returns (exit_code, delivered).

    delivered is True only if every message actually POSTed 2xx -- so the caller
    records state only on a real send. dry-run prints (delivered False); a missing
    webhook warns and exits 0 (delivered False, a green setup gap); a transport
    error or non-2xx exits 1 (delivered False, retried next run).
    """
    if dry_run:
        for m in messages:
            print("-" * 8)
            print(m)
        return 0, False
    webhook = config.clean_secret(os.environ.get(config.MORNING_PLAYS_WEBHOOK_ENV))
    if not webhook:
        print(f"::warning::{config.MORNING_PLAYS_WEBHOOK_ENV} is not set - "
              "nothing was sent. Create a Discord webhook for the channel you "
              "want and add it as that Actions secret to switch this on.")
        return 0, False
    for i, msg in enumerate(messages, 1):
        try:
            status = post(webhook, {"content": msg}, config.MORNING_PLAYS_UA)
        except Exception as e:                              # noqa: BLE001
            print(f"::error::morning_plays: Discord POST {i}/{len(messages)} "
                  f"failed: {e.__class__.__name__}: {e}")
            return 1, False                                  # NOT recorded -> retried next run
        if not (200 <= status < 300):
            print(f"::error::morning_plays: Discord returned HTTP {status} on "
                  f"message {i}/{len(messages)} - not delivered.")
            return 1, False
    print(f"morning_plays: delivered {len(messages)} message(s).")
    return 0, True


def main(argv=None, now=None) -> int:
    ap = argparse.ArgumentParser(prog="morning_plays")
    ap.add_argument("--slot", choices=sorted(config.MORNING_PLAYS_SLOTS),
                    help="the scheduled slot this run serves (set by morning_plays.yml "
                         "from the cron); sends when Melbourne is at/past its target "
                         "and it has not gone out today")
    ap.add_argument("--redeliver", action="store_true",
                    help="with --slot: ignore the per-day 'already sent' marker (the "
                         "floor, the post-close data gate, the 7-day dedup and state "
                         "recording all still apply). For re-sending a slot whose "
                         "earlier delivery today missed names.")
    ap.add_argument("--force", action="store_true",
                    help="send all markets now regardless of hour/slot (manual test)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the messages, post nothing, record nothing")
    ap.add_argument("--data-dir", default=str(DATA_DIR))
    ap.add_argument("--seen-file",
                    default=str(ROOT / config.MORNING_PLAYS_SEEN_FILE),
                    help="the de-dup + per-day-marker state (actions/cache file)")
    args = ap.parse_args(argv)

    tz = ZoneInfo(config.MORNING_PLAYS_TZ)
    now_utc = now or dt.datetime.now(dt.timezone.utc)
    now_local = now_utc.astimezone(tz)
    today = now_local.date()
    window = int(getattr(config, "MORNING_PLAYS_DEDUP_DAYS", 0) or 0)
    seen_path = pathlib.Path(args.seen_file)

    # Which markets, and whether this run owns the per-day marker + dedup.
    if args.slot and not args.force:
        markets = config.MORNING_PLAYS_SLOTS[args.slot]["markets"]
        state = load_state(seen_path)
        due, reason = slot_due(args.slot, now_local, state["slots"])
        if not due and reason == "done" and args.redeliver:
            print(f"morning_plays: {args.slot} slot already went out today - "
                  "re-delivering on request (--redeliver); dedup + state still apply.")
            due = True
        if not due:
            msg = ("is before its target time" if reason == "before"
                   else "already went out today")
            print(f"morning_plays: {args.slot} slot {msg} "
                  f"({now_local:%a %H:%M} {config.MORNING_PLAYS_TZ}) - no-op.")
            return 0
        # The post-close data gate: a slot that is due on the clock still waits
        # until the scan it reads is a POST-CLOSE one. No marker is written, so
        # the next attempt in the trigger ladder retries.
        gate_market = (config.MORNING_PLAYS_SLOT_GATE.get(args.slot) or {}).get("market")
        if gate_market:
            stamp = load_market(gate_market, pathlib.Path(args.data_dir)).get("generated_at")
            ok, why = scan_is_post_close(args.slot, stamp, now_utc)
            if not ok:
                print(f"morning_plays: {args.slot} slot is waiting for a post-close "
                      f"{gate_market} scan ({why}) - no-op, retried on the next trigger.")
                return 0
            print(f"morning_plays: {args.slot} slot data gate passed ({why}).")
        slot_name, use_state = args.slot, window > 0
    else:
        # --force (send the union now) or a bare local run (legacy hour gate).
        markets = slot_markets(now_local, args.force)
        if markets is None:
            print(f"morning_plays: {now_local:%H:%M} {config.MORNING_PLAYS_TZ} matches "
                  "no send slot - this cron is a no-op today.")
            return 0
        state, slot_name, use_state = load_state(seen_path), None, (window > 0 and not args.force)

    # Portable day number: the glibc no-pad flag ("%" "-d") is rejected by
    # Windows' strftime, and the owner runs this locally on Windows.
    when_label = f"{now_local:%a} {now_local.day} {now_local:%b}, {now_local:%H:%M} Melbourne"
    picks_by_market, ages, notes = gather(markets, pathlib.Path(args.data_dir), now_utc)

    # 7-day ticker dedup applies whenever we keep state (never under --force).
    sent = state["sent"] if use_state else {}
    new_by_market = filter_unseen(picks_by_market, sent, today, window if use_state else 0)

    total_qual = sum(len(v) for v in picks_by_market.values())
    total_new = sum(len(v) for v in new_by_market.values())
    already_sent = {m: len(v) - len(new_by_market[m]) for m, v in picks_by_market.items()}
    messages = build_messages(new_by_market, ages, when_label, already_sent,
                              bot_line=bot_capacity_line(pathlib.Path(args.data_dir), today),
                              notes=notes)
    per = ", ".join(f"{m} {len(v)}" for m, v in new_by_market.items())
    print(f"morning_plays: {slot_name or '+'.join(markets)} slot: {total_new} new of "
          f"{total_qual} qualifying long plays ({per}); {len(messages)} message(s)")

    rc, delivered = deliver(messages, args.dry_run)
    if delivered and use_state:
        # Record what went out and mark the slot done, so any repeat run today
        # stays silent. A failed send records nothing, so it retries next run.
        record_sent(sent, new_by_market, today, window)
        if slot_name:
            state["slots"][slot_name] = today.isoformat()
        state["sent"] = sent
        save_state(seen_path, state)
    return rc


if __name__ == "__main__":
    sys.exit(main())
