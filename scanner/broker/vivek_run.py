"""VIVEK execution/runner layer — Phase 1–2 (dry-run + paper book).

This is the thin orchestration layer that sits between the pure decision engine
(`vivek_bot.decide`) and a broker. In Phase 1–2 there is NO broker: it keeps a
persistent PAPER book per market and resolves it with vivek_journal's intraday
mark-to-market. Live execution is deliberately NOT wired here — the runner
refuses to place a real order regardless of config (see the hard gates below),
so this can run on every scan with zero risk.

What it does each run, per market:

  1. Loads the market's persistent book (journal/vivek_bot_book.<market>.json) —
     Gap 1. The book survives across runs, so the position caps, short-slot
     reserve and one-per-symbol rules hold over time, not just within a single
     scan. The book-size ceiling is GLOBAL (config.VIVEK_BOT_MAX_OPEN_TOTAL, 60
     open across every market since 2026-09-27; 30 before), so this step also
     counts the sibling markets' canonical book files via `_book_elsewhere` —
     and refuses new entries outright if any of them is unreadable, rather than
     guessing low and blowing the cap.
  2. Marks every OPEN position to the observed intraday price (reusing the
     journal's `_mark` / `manage_position`), booking scale-outs and closing on
     stops — but only during the delay-adjusted market session.
  3. Asks `vivek_bot.decide(..., open_book=...)` what NEW A/A+ entries to add,
     filling the remaining capacity. New fills enter at the current intraday
     price with the journal's don't-chase guard.
  4. Writes the book back — UNLESS dry-run is on, in which case it logs the
     decisions and leaves the book untouched (final safety gate).

Every position the runner records carries the entry-type label, timeframe and
grade end-to-end (Gap 3), so the audit trail never loses why a trade was taken.

SAFETY — four independent gates must all be cleared for a live order, and no
broker is wired in this phase, so a live order is impossible here:

    VIVEK_BOT_ENABLED       master switch (False → runner is a no-op)
    VIVEK_BOT_DRY_RUN       True → decide + log only, never mutate the book
    VIVEK_BOT_MODE[market]  "live" is logged and TREATED AS PAPER in this phase
    VIVEK_LIVE_CONFIRMED    extra hard lock checked by the (future) broker layer
"""

import copy
import datetime as dt
import json
import math
import numbers
import os
import logging
import pathlib
import subprocess
from zoneinfo import ZoneInfo

from .. import config, output
from . import vivek_bot, vivek_guard
from .mark_sanity import (_DAY_MARK_KEEP,  # noqa: F401  (read by the tests)
                          _mark_sanity, _stamp_day_ref, _stamp_identity)
from ..vivek_journal import (_close_remaining, _current_price, _excursion, _mark,
                             _snapshot, costs_for, market_open)
from ..journal_common import atomic_write
from ..time_stop import no_session as _no_session

log = logging.getLogger("vivek_run")

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOOK_DIR = ROOT / "journal"
# BOOK LAYOUT v2 (2026-07-20, Phase 3 — structural fix for the C1 race class):
#   CANONICAL: journal/vivek_bot_book.<market>.json — one file per market.
#     run_market(m) can only ever touch market m's file, so one market's run
#     clobbering another's closes is impossible BY CONSTRUCTION (not merely
#     by workflow scheduling, which remains as belt-and-braces).
#   DERIVED:   journal/vivek_bot_book.json (+ the public/data twin) — the
#     combined view, regenerated from the canonical files on every save.
#     Same name + schema as the old single book, so the frontend, backup
#     tooling, kill switch and older tests keep working unchanged. If it is
#     ever stale/corrupt it is REGENERABLE: python -m scanner.broker.vivek_run
#     --rebuild-combined. The canonical files are the track record.
#   MIGRATION: first load of a market whose canonical file doesn't exist
#     splits that market's slice out of the legacy combined file (read-only —
#     the legacy file itself is never mutated by migration; git history holds
#     the pre-split state). Entries with an unrecognised market go to
#     vivek_bot_book.unassigned.json so nothing can be silently dropped.
BOOK_FILE = BOOK_DIR / "vivek_bot_book.json"           # combined, DERIVED
PUBLIC_FILE = ROOT / "public" / "data" / "vivek_bot_book.json"
UNASSIGNED_FILE = BOOK_DIR / "vivek_bot_book.unassigned.json"

BOOK_VERSION = 2                   # v2 = per-market canonical files
MAX_CLOSED = 4000                  # per MARKET file now (was: whole book)
# --close-batch ceiling (main()). It TRACKS THE BOOK CAP rather than repeating
# it (2026-09-27, with the owner's 60-slot resize): the batch was a literal 30
# while the book was 30, and once the book went to 60 that literal would have
# refused a close-all of a full book. A batch can never need more rows than the
# book can hold, so the book cap is the natural bound. With the global cap off
# (0) the largest possible book is the per-market cap in every market. functions/api/close.js and
# journal.js CLOSE_ALL_MAX carry the same number as literals (Workers/browser
# code cannot import config); a parity test pins all three to config.
CLOSE_BATCH_MAX = (int(config.VIVEK_BOT_MAX_OPEN_TOTAL or 0)
                   or int(config.VIVEK_BOT_MAX_POSITIONS) * len(config.MARKETS))


def _market_book_file(market: str) -> pathlib.Path:
    return BOOK_DIR / f"vivek_bot_book.{market}.json"


# ── persistence (separate from the signal journal — Decision §9.2) ────────────

class BookCorruptError(SystemExit):
    """The bot book EXISTS but cannot be read/parsed.

    Deliberately a SystemExit subclass (2026-07-20, review C2): the paper book
    is the system's ONLY track record, so an unreadable book must ABORT the
    process with a non-zero exit instead of silently restarting from an empty
    book — the old behaviour parked the file on the ephemeral CI runner and
    then committed a blank book over the real history. SystemExit is NOT
    caught by the best-effort `except Exception` wrappers in scanner/run.py,
    so the workflow fails loudly and nothing overwrites the file. Recovery is
    manual: inspect/fix the file (or restore from git / backups/) and re-run.
    """


def _alert_book_corrupt(path: pathlib.Path, err: Exception) -> None:
    """Best-effort CRITICAL alert — must never mask the abort itself."""
    try:
        from .alert_dispatch import send as _alert
        _alert("scan_error",
               "VIVEK bot book CORRUPT — run aborted, book NOT modified",
               f"{path} failed to parse: {err}\n"
               f"The runner exited before writing anything. Restore or fix the "
               f"book (git history or backups/), then re-run the scan.")
    except Exception as e:                       # alerting must not hide the abort
        log.warning("could not send corrupt-book alert: %s", e)


def _read_json_or_abort(path: pathlib.Path, what: str) -> dict:
    """Parse a book file or ABORT the process (C2 rule: an unreadable track
    record must never be silently replaced; the file is left untouched)."""
    try:
        b = json.loads(path.read_text(encoding="utf-8"))
        b.setdefault("open", [])
        b.setdefault("closed", [])
        return b
    except Exception as e:
        log.error("vivek %s CORRUPT (%s) - aborting run, file left untouched at %s",
                  what, e, path)
        _alert_book_corrupt(path, e)
        raise BookCorruptError(
            f"vivek_run: corrupt {what} at {path} ({e}) - run aborted, "
            f"file left untouched; restore from git/backups before re-running"
        ) from e


def _split_from_legacy(market: str) -> dict | None:
    """One-time migration: derive `market`'s slice from the legacy combined
    file. Read-only on the legacy file. Returns None when there is nothing to
    migrate (fresh install). On the first split, entries whose market isn't in
    config.MARKETS are preserved to UNASSIGNED_FILE — never dropped."""
    if not BOOK_FILE.exists():
        return None
    legacy = _read_json_or_abort(BOOK_FILE, "legacy combined book (migration)")
    known = set(config.MARKETS)
    if not UNASSIGNED_FILE.exists():
        stray = ([p for p in legacy["open"] if p.get("market") not in known]
                 + [p for p in legacy["closed"] if p.get("market") not in known])
        if stray:
            output.write_json(UNASSIGNED_FILE,
                {"version": BOOK_VERSION, "note": "entries with unknown market, "
                 "preserved by the v2 per-market split", "entries": stray}, indent=2)
            log.warning("book migration: %d entries with unknown market preserved "
                        "to %s", len(stray), UNASSIGNED_FILE.name)
    mbook = {
        "version": BOOK_VERSION, "mode": legacy.get("mode", "paper"),
        "market": market,
        "open": [p for p in legacy["open"] if p.get("market") == market],
        "closed": [p for p in legacy["closed"] if p.get("market") == market],
        "guard": {market: (legacy.get("guard") or {}).get(market)}
                 if (legacy.get("guard") or {}).get(market) else {},
    }
    log.info("book migration: split %s slice from legacy combined "
             "(%d open, %d closed)", market, len(mbook["open"]), len(mbook["closed"]))
    return mbook


def _load_market_book(market: str) -> dict:
    """CANONICAL per-market book. Missing file -> migrate from legacy combined,
    else a legitimate fresh start. Corrupt file -> abort (C2)."""
    p = _market_book_file(market)
    if not p.exists():
        migrated = _split_from_legacy(market)
        if migrated is not None:
            return migrated
        return {"version": BOOK_VERSION, "mode": "paper", "market": market,
                "open": [], "closed": []}
    return _read_json_or_abort(p, f"bot book [{market}]")


def _book_elsewhere(market: str) -> dict | None:
    """What every market EXCEPT `market` is holding right now — both the
    position COUNT and the open NOTIONAL — read straight from the canonical
    per-market book files.

    This is the runner's half of the two global ceilings
    (config.VIVEK_BOT_MAX_OPEN_TOTAL and VIVEK_BOT_MAX_PORTFOLIO_NOTIONAL):
    vivek_bot.decide() only ever sees one market's scan, so it cannot know what
    the others hold. Reading the sibling files is safe and race-free by
    construction -- scan.yml and crypto_bot.yml share `concurrency: group: scan`
    with cancel-in-progress false, so no two market runs are ever live at once.
    A run still WRITES only its own file, so the layout-v2 guarantee
    (cross-market clobber impossible) is untouched.

    Returns None when a sibling book cannot be parsed. The caller must then take
    NO new entries: a risk cap that silently ignores the markets it cannot see
    is worse than one that pauses. That state is never quiet -- the owning
    market's own run aborts on a corrupt book and fires a CRITICAL alert.
    """
    total, notional = 0, 0.0

    def _add(rows) -> None:
        nonlocal total, notional
        for p in rows:
            total += 1
            notional += float(p.get("notional") or 0)

    for m in config.MARKETS:
        if m == market:
            continue
        p = _market_book_file(m)
        if not p.exists():
            continue                    # fresh clone / never scanned -> 0 open
        try:
            mb = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:          # noqa: BLE001 - logged; caller fails closed
            log.error("vivek_run [%s]: cannot read %s for the global position "
                      "cap (%s) - taking no new entries until it is readable",
                      market, p.name, e)
            return None
        # Count every open row in the file rather than filtering on the market
        # tag: the file IS that market's book, and an untagged row must not go
        # uncounted against a risk cap. Matches how _combined_view merges them.
        _add(mb.get("open") or [])
    # Positions whose market is not in config.MARKETS live in UNASSIGNED_FILE.
    # They show on the journal page as open risk, and they belong to no market's
    # own open_book, so without this they would be invisible to the ceiling.
    # They are "elsewhere" from every market's point of view -> always counted.
    if UNASSIGNED_FILE.exists():
        try:
            stray = json.loads(UNASSIGNED_FILE.read_text(encoding="utf-8"))
        except Exception as e:          # noqa: BLE001 - same fail-closed rule
            log.error("vivek_run [%s]: cannot read %s for the global position "
                      "cap (%s) - taking no new entries until it is readable",
                      market, UNASSIGNED_FILE.name, e)
            return None
        _add([p for p in stray.get("entries", []) if p.get("status") == "open"])
    return {"count": total, "notional": round(notional, 2)}


def _open_elsewhere(market: str) -> int | None:
    """Position count half of `_book_elsewhere` (None = a sibling is unreadable)."""
    seen = _book_elsewhere(market)
    return None if seen is None else seen["count"]


def _combined_view(override: dict | None = None) -> dict:
    """The combined book, merged from the canonical per-market files (plus any
    preserved unassigned entries). `override` = {market: mbook} lets a dry-run
    show its in-memory slice without touching disk."""
    override = override or {}
    out = {"version": BOOK_VERSION, "mode": "paper", "open": [], "closed": [],
           "guard": {}}
    for market in config.MARKETS:
        if market in override:
            mb = override[market]
        else:
            p = _market_book_file(market)
            if p.exists():
                mb = _read_json_or_abort(p, f"bot book [{market}]")
            else:
                mb = _split_from_legacy(market) or {"open": [], "closed": []}
        out["open"].extend(mb.get("open") or [])
        out["closed"].extend(mb.get("closed") or [])
        out["guard"].update(mb.get("guard") or {})
        if mb.get("mode") and mb["mode"] != "paper":
            out["mode"] = mb["mode"]
    if UNASSIGNED_FILE.exists():
        try:
            stray = json.loads(UNASSIGNED_FILE.read_text(encoding="utf-8"))
            out["open"].extend([p for p in stray.get("entries", [])
                                if p.get("status") == "open"])
            out["closed"].extend([p for p in stray.get("entries", [])
                                  if p.get("status") != "open"])
        except Exception as e:                     # display-only; never fatal
            log.warning("could not fold unassigned entries into combined view: %s", e)
    out["summary"] = _summary_of(out, dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"))
    out["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return out


def _write_combined() -> None:
    """Regenerate the DERIVED combined view (journal + public twin) from the
    canonical files. Written after the canonical save, so a crash in between
    leaves combined at most one run stale - and always regenerable.

    Serialised by `output.dumps` (NEXT100 #8): non-finite floats become null
    and allow_nan=False stands behind it, so one NaN can never publish the bare
    token JSON.parse rejects -- which would blank the deck, the journal and the
    status lamp at once. The canonical save names any it finds."""
    payload = output.dumps(_combined_view(), indent=2)
    atomic_write(BOOK_FILE, payload, newline="\n")
    atomic_write(PUBLIC_FILE, payload, newline="\n")


#: `v` as a finite float > 0, else None (missing, junk, NaN, inf, <= 0): the
#: guard's own price test, used here on stops, risk and sizes too.
_finite_pos = vivek_guard._price


def _non_finite_fields(book: dict) -> list[str]:
    """'<row id> <field>' for every non-finite number in a book about to be
    written (rows named by id; book-level fields by their key path). A
    DETECTOR for the warning only: the scrub itself is output._finite."""
    found: list[str] = []

    def walk(v, path: str, owner: str) -> None:
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{path}.{k}" if path else str(k), owner)
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]", owner)
        elif (isinstance(v, numbers.Real) and not isinstance(v, numbers.Integral)
              and not math.isfinite(float(v))):
            found.append(f"{owner} {path}".strip())

    for key, val in (book or {}).items():
        if key in ("open", "closed") and isinstance(val, list):
            for row in val:
                rid = (str(row.get("id") or row.get("symbol") or "?")
                       if isinstance(row, dict) else "?")
                walk(row, "", f"{key}:{rid}")
        else:
            walk(val, str(key), "book")
    return found


def verify_books(head: bool = True) -> list[str]:
    """Integrity audit of book layout v2. Returns problem strings ([] = healthy).

    READ-ONLY. Run by the scan/close workflows AFTER their write steps (Phase 4
    monitoring): a bad book state fails the run loudly — failure email + no
    commit — instead of a broken track record quietly reaching main. Checks:
      1. every canonical market file parses and is shaped {open:[], closed:[]}
      2. no entry sits in the WRONG market's file (cross-contamination)
      3. no duplicate open symbols inside a market (one-per-symbol rule)
      4. the derived combined file + its public twin match what the canonical
         files derive to right now (volatile timestamps ignored) — staleness
         is recoverable with --rebuild-combined, and the next scan self-heals
      5. APPEND-ONLY against git HEAD (NEXT100 #7): every closed row HEAD
         holds is still there, byte-for-byte as parsed JSON; every open row
         HEAD holds is still there by id (open, or closed since); the closed
         count never falls -- except the oldest rows _save_market_book's
         MAX_CLOSED trim drops, exactly that. No git / no HEAD = one notice,
         and this check alone is skipped. `head=False` (the CLI's
         `--verify --no-head`) skips it on purpose with a loud notice: a
         RESTORE check only (a snapshot predates every row opened or closed
         since, so against HEAD it lists them all) -- never in a workflow
         (tests/test_book_integrity.py pins that).
      6. open-row money: entry, risk, units, notional finite and > 0; a long's
         stop at or above its original (entry - risk; the stop only ever
         moves up); booked_pct in [0, 1] and equal to its exits' pct sum;
         realized_r finite; risk_usd, where the row has one, finite and > 0;
         and entry_date, which the time stop counts from: a date, and not
         after the day the book was saved (_open_row_money_problems).
      7. the pending next-open intents (hc4-4, item 12a): `pending` a list of
         usable intents, one per symbol, none for a symbol the book holds
         (_pending_problems).
    """
    problems: list[str] = []
    market_files = [m for m in config.MARKETS if _market_book_file(m).exists()]
    parse_ok = True
    if not head:
        log.warning("book verify NOTICE: --no-head - the APPEND-ONLY check vs git HEAD "
                    "is OFF for this run (a restore check only; never in a workflow)")
    head_books = _head_books(market_files) if (market_files and head) else {}
    for market in market_files:
        p = _market_book_file(market)
        try:
            mb = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            problems.append(f"{p.name}: UNPARSEABLE ({e})")
            parse_ok = False
            continue
        if isinstance(mb.get("open"), list):
            problems += _open_row_money_problems(market, mb["open"], _saved_day(market, mb))
        # hc4-4, item 12a: the next-open intents the book carries between runs.
        problems += _pending_problems(market, mb)
        if market in head_books and isinstance(mb.get("open"), list) \
                and isinstance(mb.get("closed"), list):
            problems += _append_only_problems(market, head_books[market], mb)
        for section in ("open", "closed"):
            rows = mb.get(section)
            if not isinstance(rows, list):
                problems.append(f"{p.name}: '{section}' is not a list")
                parse_ok = False
                continue
            strays = [t.get("symbol") for t in rows if t.get("market") != market]
            if strays:
                problems.append(f"{p.name}: {len(strays)} {section} entr"
                                f"{'y' if len(strays) == 1 else 'ies'} belong to a "
                                f"DIFFERENT market: {strays[:5]}")
        counts: dict = {}
        for t in (mb.get("open") or []) if isinstance(mb.get("open"), list) else []:
            counts[t.get("symbol")] = counts.get(t.get("symbol"), 0) + 1
        dupes = sorted(s for s, n in counts.items() if n > 1)
        if dupes:
            problems.append(f"{p.name}: duplicate open symbols {dupes} "
                            f"(one-per-symbol rule)")
    if not market_files:
        return problems          # pre-migration / fresh install: nothing to cross-check
    if not parse_ok:
        return problems          # combined comparison would abort on a corrupt file

    def _stable(d: dict) -> dict:
        d = json.loads(json.dumps(d))                     # deep copy
        d.pop("updated_at", None)
        (d.get("summary") or {}).pop("updated_day", None)
        return d

    derived = _stable(_combined_view())
    for path, label in ((BOOK_FILE, "combined book"),
                        (PUBLIC_FILE, "public combined book")):
        if not path.exists():
            problems.append(f"{label}: MISSING ({path.name}) - run "
                            f"python -m scanner.broker.vivek_run --rebuild-combined")
            continue
        try:
            disk = _stable(json.loads(path.read_text(encoding="utf-8")))
        except Exception as e:
            problems.append(f"{label}: unparseable ({e}) - run --rebuild-combined")
            continue
        if disk != derived:
            problems.append(f"{label}: STALE - does not match the canonical "
                            f"market files (run --rebuild-combined)")
    return problems


# Float slack for the stop check: prices and risk are stored rounded to 8 dp,
# so entry - risk can sit a few 1e-9 off the stop it was measured from.
_STOP_TOL_ABS = 2e-8
_STOP_TOL_REL = 1e-9
_PCT_TOL = 1e-6


def _saved_day(market: str, book: dict) -> str | None:
    """The market's own date when its book was last saved, or None when
    `updated_at` does not read. That stamp is UTC and `entry_date` is the
    market's date: an ASX morning is still the day before in UTC."""
    try:
        at = dt.datetime.fromisoformat(book["updated_at"])
        return at.astimezone(ZoneInfo(config.MARKETS[market].timezone)).date().isoformat()
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _open_row_money_problems(market: str, rows: list, saved_day: str | None = None) -> list[str]:
    """Open-row money checks (NEXT100 #7), one ASCII line per failure naming
    the market, the row id and the field. Split-restated rows divide entry,
    stop and risk by the same ratio and resized rows freeze all three, so the
    stop invariant holds on both.

    And the row's entry_date (2026-12-22), read as the time stop reads it
    (_held_days): one it cannot read never fires it, one after `saved_day`
    fires it late, and nothing said so."""
    todo = ("What to do: OPERATIONS.md, Runbook 2. If main's own copy of the book fails "
            "this too, put the last good copy back; if it passes, this run made the fault "
            "and nothing was saved. Never type a value in")
    out: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            out.append(f"{market}: open row is not an object ({type(row).__name__})")
            continue
        rid = row.get("id") or row.get("symbol") or "?"
        for k in ("entry", "risk", "units", "notional"):
            if _finite_pos(row.get(k)) is None:
                out.append(f"{market}: open {rid} '{k}' is not a finite number > 0 "
                           f"({row.get(k)!r})")
        if "risk_usd" in row and _finite_pos(row["risk_usd"]) is None:
            out.append(f"{market}: open {rid} 'risk_usd' is not a finite number > 0 "
                       f"({row['risk_usd']!r}) - the loss guard turns R into dollars with it, "
                       f"so this position's loss would not count. {todo}")
        # With no save stamp to hold it to, only whether it reads.
        held = _held_days(row, saved_day or row.get("entry_date"))
        if held is None:
            out.append(f"{market}: open {rid} 'entry_date' does not read as a date "
                       f"({row.get('entry_date')!r}) - its {config.VIVEK_BOT_MAX_HOLD_DAYS}-day "
                       f"time stop would never fire. {todo}")
        elif held < 0:
            out.append(f"{market}: open {rid} 'entry_date' {row['entry_date']} is after the day "
                       f"the book was saved ({saved_day}) - its "
                       f"{config.VIVEK_BOT_MAX_HOLD_DAYS}-day time stop would fire late. {todo}")
        entry, risk = _finite_pos(row.get("entry")), _finite_pos(row.get("risk"))
        stop = vivek_guard._finite(row.get("stop"))
        if stop is None:
            out.append(f"{market}: open {rid} 'stop' is not a finite number "
                       f"({row.get('stop')!r})")
        elif entry is not None and risk is not None:
            tol = _STOP_TOL_ABS + _STOP_TOL_REL * entry
            side = str(row.get("direction") or "").strip().lower()
            if side == "long" and stop < entry - risk - tol:
                out.append(f"{market}: open {rid} 'stop' {stop:g} is BELOW the original "
                           f"stop {entry - risk:g} (entry {entry:g} - risk {risk:g})")
            elif side == "short" and stop > entry + risk + tol:
                out.append(f"{market}: open {rid} 'stop' {stop:g} is ABOVE the original "
                           f"stop {entry + risk:g} (entry {entry:g} + risk {risk:g})")
        booked = vivek_guard._finite(row.get("booked_pct"))
        exits = row.get("exits") if isinstance(row.get("exits"), list) else None
        if booked is None or not (-_PCT_TOL <= booked <= 1 + _PCT_TOL):
            out.append(f"{market}: open {rid} 'booked_pct' is not in [0, 1] "
                       f"({row.get('booked_pct')!r})")
        elif exits is None:
            out.append(f"{market}: open {rid} 'exits' is not a list")
        else:
            total = sum(vivek_guard._num(x.get("pct")) if isinstance(x, dict) else math.nan
                        for x in exits)
            if not (abs(total - booked) <= _PCT_TOL):
                out.append(f"{market}: open {rid} 'booked_pct' {booked:g} does not match "
                           f"its exits' pct sum {total:g}")
        if vivek_guard._finite(row.get("realized_r")) is None:
            out.append(f"{market}: open {rid} 'realized_r' is not finite "
                       f"({row.get('realized_r')!r})")
    return out


def _head_books(markets: list[str]) -> dict:
    """{market: its canonical book as committed at git HEAD}. A market whose
    file HEAD does not carry (a new file) is simply absent. When git or HEAD
    cannot be read at all, ONE notice is logged and {} comes back: the
    append-only check is skipped, never failed (a tarball, a fresh init)."""
    # The repository that holds BOOK_DIR is the one consulted, whatever an
    # outer process exported (a hook's GIT_DIR would point at another repo).
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}

    def _git(*args, cwd):
        return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                              text=True, encoding="utf-8", timeout=60, env=env)
    try:
        top = _git("rev-parse", "--show-toplevel", cwd=BOOK_DIR)
        if top.returncode != 0:
            raise RuntimeError("not inside a git checkout")
        root = pathlib.Path(top.stdout.strip())
        if _git("rev-parse", "--verify", "-q", "HEAD", cwd=root).returncode != 0:
            raise RuntimeError("no HEAD commit")
    except (OSError, subprocess.SubprocessError, RuntimeError) as e:
        log.info("book verify NOTICE: append-only check vs git HEAD skipped (%s)", e)
        return {}
    out: dict = {}
    for m in markets:
        try:
            rel = _market_book_file(m).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            continue
        try:
            got = _git("show", f"HEAD:{rel}", cwd=root)
        except (OSError, subprocess.SubprocessError) as e:
            log.info("book verify NOTICE: git show HEAD:%s failed (%s) - its "
                     "append-only check is skipped", rel, e)
            continue
        if got.returncode != 0:
            continue                  # not in HEAD: a new file, nothing to hold it to
        try:
            out[m] = json.loads(got.stdout)
        except ValueError as e:
            log.info("book verify NOTICE: HEAD's %s does not parse (%s) - its "
                     "append-only check is skipped", rel, e)
    if out:
        log.info("book verify: append-only check vs HEAD over %s", ", ".join(sorted(out)))
    return out


def _append_only_problems(market: str, head: dict, now: dict) -> list[str]:
    """NEXT100 #7: the book may only GROW against what HEAD committed. A
    closed row is never edited and never dropped; an open row never vanishes
    (it stays open or it closes); the closed count never falls. The one
    legal loss is _save_market_book's MAX_CLOSED trim, which drops the OLDEST
    rows from the front once the file holds MAX_CLOSED -- allowed exactly:
    with `appended` = the rows now holds that HEAD does not, the trim drops
    d = len(head) + appended - MAX_CLOSED rows, so now must be HEAD's last
    len(head) - d rows, unchanged and in order, then the appended rows -- none
    of which may carry the id of a row HEAD already closed (a closed id never
    closes twice, so a rewrite cannot pass as trim + append)."""
    from collections import Counter

    def canon(r) -> str:
        return json.dumps(r, sort_keys=True)

    out: list[str] = []
    head_closed = head.get("closed") if isinstance(head.get("closed"), list) else []
    head_open = head.get("open") if isinstance(head.get("open"), list) else []
    now_closed, now_open = now["closed"], now["open"]
    pool = Counter(canon(r) for r in now_closed)
    missing: list[tuple[int, dict]] = []
    for i, r in enumerate(head_closed):
        c = canon(r)
        if pool[c] > 0:
            pool[c] -= 1
        else:
            missing.append((i, r))
    # Exactly the trim (see the docstring): d rows off HEAD's front, no more.
    head_pool = Counter(canon(r) for r in head_closed)
    appended = 0
    for r in now_closed:
        c = canon(r)
        if head_pool[c] > 0:
            head_pool[c] -= 1
        else:
            appended += 1
    d = len(head_closed) + appended - MAX_CLOSED
    keep = len(head_closed) - d
    head_ids = {r.get("id") for r in head_closed if isinstance(r, dict)}
    trimmed = (0 < d <= len(head_closed) and len(now_closed) == MAX_CLOSED
               and [canon(r) for r in now_closed[:keep]]
               == [canon(r) for r in head_closed[d:]]
               and not any(isinstance(r, dict) and r.get("id") in head_ids
                           for r in now_closed[keep:]))
    if missing and not trimmed:
        now_by_id: dict = {}
        for r in now_closed:
            if isinstance(r, dict):
                now_by_id.setdefault(r.get("id"), r)
        for _, r in missing[:10]:
            rid = r.get("id") if isinstance(r, dict) else None
            cur = now_by_id.get(rid)
            if cur is None:
                out.append(f"{market}: closed {rid} is GONE from the book "
                           f"(it is in HEAD; closed rows are never removed)")
            else:
                diff = sorted(k for k in set(r) | set(cur) if canon(r.get(k)) != canon(cur.get(k)))
                out.append(f"{market}: closed {rid} was REWRITTEN ({', '.join(diff[:8]) or '?'}"
                           f"{' ...' if len(diff) > 8 else ''}) - closed rows are never edited")
        if len(missing) > 10:
            out.append(f"{market}: ... and {len(missing) - 10} more closed row(s) changed or gone")
    now_ids = {r.get("id") for r in now_open + now_closed if isinstance(r, dict)}
    for r in head_open:
        rid = r.get("id") if isinstance(r, dict) else None
        if rid not in now_ids:
            out.append(f"{market}: open {rid} VANISHED - in HEAD's open book, now "
                       f"neither open nor closed")
    if len(now_closed) < len(head_closed) and not trimmed:
        out.append(f"{market}: closed count fell from {len(head_closed)} to "
                   f"{len(now_closed)} - the closed book only grows")
    return out


def _save_market_book(market: str, mbook: dict) -> None:
    """Persist ONE market's canonical file, then refresh the combined view."""
    mbook["version"] = BOOK_VERSION
    mbook["market"] = market
    mbook["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if len(mbook["closed"]) > MAX_CLOSED:
        mbook["closed"] = mbook["closed"][-MAX_CLOSED:]
    # NaN-PROOF (NEXT100 #8): through the one publish path, which writes a
    # non-finite float as null (output._finite) -- named here, once per save,
    # so the bad value is found at its row rather than as a blank page.
    bad = _non_finite_fields(mbook)
    if bad:
        shown = ", ".join(bad[:12]) + (" ..." if len(bad) > 12 else "")
        log.warning("vivek_run [%s]: WARNING %d non-finite value(s) written as null: %s",
                    market, len(bad),
                    shown.encode("ascii", "backslashreplace").decode("ascii"))
    output.write_json(_market_book_file(market), mbook, indent=2)
    _write_combined()


def _summary_of(book: dict, day: str) -> dict:
    """Book-level snapshot for the UI/header: open count + live unrealised P&L.

    ONE WRITER (2026-07-28, TOP100 #21). `run_market` built this dict inline and
    every other path that mutated the book left the previous run's copy in place,
    so the two could not be kept in step by inspection.
    """
    open_ = book.get("open") or []
    return {
        "open": len(open_),
        "unreal_usd": round(sum(p.get("unreal_usd", 0.0) or 0.0 for p in open_), 2),
        "updated_day": day,
    }


def _book_mark(pos: dict) -> float | None:
    """The last price this position was accepted at, or None if it has none."""
    try:
        px = float(pos.get("last_mark") or 0.0)
    except (TypeError, ValueError):
        return None
    return px if px > 0 else None


def _restamp(book: dict, market: str, day: str) -> None:
    """Bring `summary` and `guard` back in step with the book about to be saved.

    WHY THIS EXISTS (2026-07-28, TOP100 #21). `close_bot_position` moved a row
    from `open` to `closed`, realised its R, and persisted — while `summary` still
    counted the closed position as open and reported the P&L of a book that no
    longer existed, and `guard` still described a session whose realised total had
    just changed. The window was meant to be brief (the next scan recomputes both
    from scratch) but nothing guarantees a next scan: close the last position of
    the day on a Friday and the book carries a summary contradicting its own rows
    all weekend, which is what the dashboard, the health check and any human
    reading the file actually see.

    NOT a trade change, and the distinction matters. `run_market` recomputes the
    guard itself before `decide()` is ever called, so no entry decision has ever
    been made against the stale copy and none is made differently now. What
    changes is only what the SAVED book says about itself.

    Priced off each position's own `last_mark`, the same fallback `kill_switch`
    uses between scans: there is no quote feed on the manual-close path, and
    handing the guard a `price_of` that returns None for everything would mark the
    whole book unpriced and manufacture an `unmeasured` fail-closed breach out of
    a routine close. `notified` is carried forward verbatim so the recompute
    cannot make the next scan re-announce a breach it has already announced.

    Measured on COPIES carrying the day's reference mark, as the kill switch
    does: before the day's first run no row has one stamped, and the guard
    would charge the oldest stored mark, several sessions of P&L, to one day.
    The rows themselves are left for that run to stamp.
    """
    book["summary"] = _summary_of(book, day)

    prev = ((book.get("guard") or {}).get(market) or {})
    try:
        equity = float(config.VIVEK_BOT_ACCOUNT_EQUITY or 0)
        rows   = copy.deepcopy(book.get("open") or [])
        for p in rows:
            _stamp_day_ref(p, day, None)
        marks  = {str(p.get("symbol") or "").upper(): _book_mark(p) for p in rows}
        guard  = vivek_guard.check({**book, "open": rows}, market, day, equity,
                                   lambda s: marks.get(str(s or "").upper()))
    except Exception as e:                                 # noqa: BLE001
        # A stale guard is worse than a fresh one, but a book that failed to save
        # is worse than both. Never let the restamp be the reason a close is lost.
        log.warning("could not restamp the %s guard after a close: %s", market, e)
        return
    guard["notified"] = prev.get("notified") or ""
    book.setdefault("guard", {})[market] = guard


def _apply_level_gate(results: list[dict]) -> tuple[list[dict], int]:
    """Return (rows decide() may consider, dropped count) under the W3 gate.

    VIVEK_BOT_LEVEL_TF_ALLOW empty/unset -> gate OFF: the input list is
    returned unchanged (same object, zero dropped) so prior behaviour is
    byte-identical. Gate ON -> only rows whose level_tf normalises into the
    allowlist survive; missing/blank level_tf is dropped (FAIL-CLOSED - see
    the call site and config comment for the evidence trail). Pure function
    over the rows list: it never reads or writes the book.
    """
    allow = tuple(str(a).strip().lower()
                  for a in (config.VIVEK_BOT_LEVEL_TF_ALLOW or ()))
    if not allow:
        return results, 0
    kept = [r for r in (results or [])
            if str(r.get("level_tf") or "").strip().lower() in allow]
    return kept, len(results or []) - len(kept)


def _ticket_to_position(out: dict, entry_price: float, market: str, day: str,
                        level_tf: str | None = None,
                        trigger_bar: str | None = None) -> dict | None:
    """Build a paper book position from a decide() plan, filling at the current
    intraday price with the journal's don't-chase guard. Carries entry_type +
    label + timeframe + grade + sector end-to-end. Returns None to not-chase,
    and None when the stop sits wider than VIVEK_BOT_MAX_STOP_PCT from the
    FILL (see below).

    ``level_tf`` is AUDIT-ONLY (which 200-SMA produced the signal: weekly/3d/h4).
    It never gates entry, sizing, or management — stamped so the n≥30 ruling can
    split expectancy by level without re-deriving history. vivek_bot.py is not
    touched; the runner copies it off the scan row at fill time.

    ``trigger_bar`` is AUDIT-ONLY too (NEXT100 #2): the date of the bar that
    triggered the plan the bot walked to. decide()'s ticket is built by the
    ringfenced plan_trade, which never copied it, so every row carried null;
    the runner now reads it off the scan row's own plan, like level_tf.
    """
    plan = out["plan"]
    tf = plan["timeframe"]
    # A FILL NEEDS REAL NUMBERS (NEXT100 #8). A NaN quote passed every
    # comparison below -- `entry_price <= stop` is False for NaN, so the
    # journal's don't-chase guard let it through, and `fill > 0` is False, so
    # the stop cap was skipped -- and a NaN-priced row reached the book. Same
    # `not (x > 0)` discipline as the guards (#63): a non-finite or
    # non-positive fill or stop refuses the fill.
    fill_px, stop_px = _finite_pos(entry_price), _finite_pos(plan.get("stop"))
    if fill_px is None or stop_px is None:
        log.info("SKIP  %-8s [bad_fill] fill %r / stop %r is not a finite positive price",
                 plan.get("symbol"), entry_price, plan.get("stop"))
        return None
    # Reuse the journal's snapshot so the fill model (don't-chase, risk, MAE/MFE,
    # ids) is identical to the backtest's — single source of truth.
    row = {
        "symbol": plan["symbol"],
        "name": plan.get("name", plan["symbol"]),
        "sector": plan.get("sector", ""),   # persists so the sector cap holds across runs
        "dir": "SHORT" if plan["direction"] == "short" else "LONG",
        "grade": plan["grade"],
        "entry_types": [plan["entry_type"]],
    }
    jplan = {
        "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"], "tp3": plan["tp3"],
        "scale": plan["scale"], "entry_trigger": plan["entry_type"],
        "armed": True,
        "trigger_bar": trigger_bar if trigger_bar is not None else plan.get("trigger_bar"),
    }
    snap = _snapshot(row, tf, jplan, market, entry_price, day)
    if snap is None:
        log.info("SKIP  %-8s [no_chase] fill %g is not between the stop %g and TP1 %g",
                 plan["symbol"], fill_px, stop_px, plan["tp1"])
        return None
    # The row's 1R as stored (8 dp): a fill a hair off its stop can round to 0.
    if _finite_pos(snap.get("risk", abs(fill_px - stop_px))) is None:
        log.info("SKIP  %-8s [bad_fill] risk %r at the fill is not a finite positive number",
                 plan["symbol"], snap.get("risk"))
        return None
    # THE STOP CAP, RE-READ AT THE FILL (owner, 2026-09-24 --
    # reviews/2026-09-24-bot-vs-cells.md). evaluate_setup tests
    # VIVEK_BOT_MAX_STOP_PCT against the plan's entry, the signal close; the
    # book fills later at a live quote, and a fill that moved away from the
    # close can carry a stop wider than the cap (CVLT 26.6%, SMCI 26.3%,
    # BNB 25.04% were booked that way). Same cap, same `>`, measured where the
    # money goes in. ENTRY ONLY: held positions never pass through here.
    cap = float(config.VIVEK_BOT_MAX_STOP_PCT or 0)
    fill = float(snap["entry"])               # finite and > 0: checked above
    if cap > 0:
        fill_pct = abs(fill - float(plan["stop"])) / fill * 100.0
        if fill_pct > cap:
            log.info("SKIP  %-8s [wide_stop_at_fill] stop %.2f%% from the fill %g > max %g%%",
                     plan["symbol"], fill_pct, fill, cap)
            return None
    # THE FILL RE-CHECK (#152, hc4-2, owner-approved 2026-11-02). A break
    # plan's entry is the level that was broken; the trigger bar has already
    # closed above it, so the book fills higher (median 3.96% above the plan
    # entry live; WBC filled 0.03R short of its own TP1). The plan's R:R was
    # measured from the plan entry; for the triggers config names it must also
    # hold from the FILL. _snapshot above already measured it there -- the
    # same R:R to TP2, rounded the same way as the plan's -- and its don't-
    # chase guard already refused a fill at or past TP1, so this is the one
    # check left: the fill's R:R against the same VIVEK_BOT_MIN_RR floor. It
    # can only refuse an entry, and a refusal frees the slot for the next-
    # ranked row (the refill in run_market). ENTRY ONLY.
    if plan.get("entry_type") in tuple(config.VIVEK_BOT_FILL_RECHECK_TRIGGERS or ()):
        fill_rr = float(snap.get("rr") or 0)
        min_rr = float(config.VIVEK_BOT_MIN_RR or 0)
        if fill_rr < min_rr:
            log.info("SKIP  %-8s [fill_rr] %s R:R %.2f from the fill %g < min %.1f "
                     "(plan entry %g gave %.2f)", plan["symbol"], plan["entry_type"],
                     fill_rr, fill, min_rr, float(plan.get("entry") or 0),
                     float(plan.get("rr") or 0))
            return None
    # Bolt the bot-specific sizing + the auditable entry-type label onto the
    # position so the book records exactly what the bot decided.
    snap["entry_type_label"] = plan["entry_type_label"]
    snap["units"] = plan["units"]
    snap["notional"] = plan["notional"]
    snap["leverage"] = plan["leverage"]
    snap["leverage_target"] = plan["leverage_target"]
    # RISK AT THE FILL (REFINE200 #15). plan["risk_usd"] is units x (signal
    # entry - stop): decide() sizes at the plan entry, the signal close. The
    # row's own `risk` is fill - stop (_snapshot), and every dollar figure the
    # book derives is R x risk_usd -- unreal_usd, the loss guard, the kill
    # switch, the review share -- so a fill-basis R was being priced with a
    # signal-basis dollar (SMCI stored $563 against a real $692).
    # Units and notional stay exactly as sized; only what one R of THIS fill
    # costs is restated, and risk_pct with it where it is derived from it
    # (fixed notional). Rows opened before this keep their signal-basis figure
    # and are never restated; `risk_usd_basis` tells the two apart.
    plan_risk = float(plan.get("risk_usd") or 0)
    fill_risk = round(float(plan["units"]) * abs(fill - float(plan["stop"])), 2)
    snap["risk_pct"] = plan["risk_pct"]
    if plan.get("sizing_mode") == "fixed_notional" and plan_risk > 0:
        snap["risk_pct"] = round(float(plan["risk_pct"]) * fill_risk / plan_risk, 4)
    snap["risk_usd"] = fill_risk
    snap["risk_usd_basis"] = "fill"
    # WHICH SIZER PRODUCED THIS ROW (2026-07-28). size_position returns it and
    # decide() splats it onto the ticket, but nothing was copying it down here,
    # so the book recorded the NUMBERS of a sizing decision without recording
    # which mode made them. The book is now a permanent mixture -- positions
    # opened before 03:34 UTC today were sized risk-% off a $10,000 equity
    # (~$400 notional, $35 risk), everything after is fixed $5,000 -- and
    # without this label the only way to tell a legacy row from a new one is to
    # infer it from the notional, which stops working the moment either number
    # is retuned. Audit field: nothing reads it to make a decision.
    # 2026-09-27: the fixed amount itself was retuned ($5,000 -> $2,500). Rows
    # either side both read "fixed_notional", so tell them apart by `notional`,
    # and an open row restated by scripts/resize_book_notional.py by its
    # `resized_at` / `notional_before` stamps.
    snap["sizing_mode"] = plan.get("sizing_mode", "")
    # CYCLE MARKER (2026-08-02, w3 gate enablement). Audit-only tag so pre-gate
    # and in-cycle cohorts never blur in later reads - the sizing_mode
    # precedent one line up: nothing reads it to make a decision, and a row
    # written while no cycle is active simply has no key (absent != empty,
    # same convention as the review flags below).
    _cycle = str(config.VIVEK_BOT_CYCLE_TAG or "")
    if _cycle:
        snap["cycle"] = _cycle
    # REVIEW FLAGS ride down onto the book row (2026-07-28, owner: "Flag this in
    # the future so i can verify whether claude or I should take the position or
    # not"). The flag is computed on the TICKET, which lives for the length of
    # one decide() call and is then gone -- if it does not land here it exists
    # only in a log line inside a finished Actions run, which is not a place a
    # decision gets made. On the row it reaches the journal page, the review
    # push below, and any later post-mortem asking "was this one marked when it
    # was taken?". Stored as a list, empty when clean, so
    # "no flags" and "written before flags existed" stay distinguishable at
    # every reader. Report-only, exactly as on the ticket: nothing downstream
    # branches on it -- vivek_run does not size, skip or close differently for a
    # flagged row, and the daily/weekly guards never read it.
    # Re-measured at the FILL (REFINE200 #15) with the same review_flags the
    # ticket used: same threshold, same wording, but against the risk this row
    # actually carries. A fill at the signal price reproduces the ticket's list.
    snap["review"] = vivek_bot.review_flags(
        {"risk_usd": fill_risk, "entry": fill, "stop": float(plan["stop"])})
    snap["source"] = "vivek_bot"
    snap["lens"] = "vivek"     # lens attribution, audit only
    # AUDIT-ONLY level_tf (n≥30 pack). Prefer the scan-row value the runner
    # passed in; fall back to anything already on the ticket. Never default to
    # a guessed timeframe — missing stays missing so backfill can fill it.
    ltf = level_tf if level_tf is not None else plan.get("level_tf")
    if ltf:
        snap["level_tf"] = ltf
    # Signal-vs-fill: record the plan's entry level next to the actual fill so
    # the scan-cadence slippage is MEASURED, not assumed. Positive bps = the
    # fill was worse than the signal (paid up on a long / sold down on a short).
    sig = float(plan.get("entry") or 0)
    if sig > 0:
        slip_bps = (float(snap["entry"]) - sig) / sig * 1e4
        if plan["direction"] == "short":
            slip_bps = -slip_bps
        snap["signal_entry"] = round(sig, 8)
        snap["fill_slip_bps"] = round(slip_bps, 1)
    # Mark-sanity reference (Phase 6 P1): a NEW position is guarded from its
    # very first re-mark — the fill price is the first accepted mark. (Legacy
    # positions without last_mark get seeded on their first guarded run.)
    snap["last_mark"] = round(float(snap["entry"]), 8)
    snap["last_mark_day"] = day
    return snap


def _notify_reviews(market: str, opened: list[dict], send=None) -> list[str]:
    """Push a NOTICE for positions opened carrying a review flag.

    Owner, 2026-07-28: "Flag this in the future so i can verify whether claude
    or I should take the position or not." This is the delivery half of that.
    The flag itself is computed in `vivek_bot.review_flags` and is REPORT-ONLY;
    so is this. By the time it runs the position is open and saved -- nothing
    here can un-take it, and nothing here tries.

    What it is actually for: the owner's choice is not take-or-skip (the bot has
    already taken it, correctly, under rules that are his) but WHOSE position it
    is. Leave it and it is the bot's, sized at VIVEK_BOT_POSITION_NOTIONAL
    ($2,500 since 2026-09-27) like everything else. Close it in the book and
    it is his, sized however he wants. That choice has a shelf life of hours,
    so it has to arrive as a push and not as a row on a page he might open on
    Thursday.

    Called AFTER `_save_market_book`, deliberately: a dry run returns before
    that line and must stay silent, and pinging about a position that then
    failed to persist would be worse than not pinging at all.

    The COMBINED share is the number worth the message on its own. One flagged
    open at 13% of the daily guard is a judgement call; three in one run at 13%
    each is ~40% of the day gone on three names (27% / 81% at the pre-2026-09-27
    $5,000; a new plan now tops out at 13.9%), and nobody is summing that by
    hand from three separate notifications -- which is the argument for one
    message per run rather than one per position, quite apart from the noise.

    Rate limiting is ours, not the router's (`ALERT_RATE_LIMITS["trade_review"]`
    is 0). Opens are inherently one-shot, so there is no storm to suppress; a
    limit could only ever drop the second market's flagged open in a sequential
    run, and losing one of these is the whole failure mode.

    Returns the symbols it pinged about (empty if none, or if the push is off).
    """
    flagged = [p for p in (opened or []) if p.get("review")]
    if not flagged:
        return []
    if not config.VIVEK_BOT_REVIEW_PUSH:
        return []
    if send is None:
        try:
            from .alert_router import smart_send as send
        except Exception:                                  # noqa: BLE001
            return []

    limit = vivek_bot.daily_loss_limit()
    lines, total = [], 0.0
    for p in flagged:
        risk = float(p.get("risk_usd") or 0)
        total += risk
        note = ""
        for f in p.get("review") or []:
            if f.get("note"):
                note = str(f["note"])
                break
        lines.append(f"{str(p.get('symbol','?')).upper()} "
                     f"{str(p.get('direction','?')).upper()} @ {p.get('entry')} "
                     f"(stop {p.get('stop')}) - {note}")
    if limit > 0 and len(flagged) > 1:
        lines.append(f"Together they put ${total:,.0f} at risk, "
                     f"{total / limit * 100:.0f}% of the ${limit:,.0f} daily guard, "
                     f"in one run.")
    lines.append("The bot has taken these under your rules and they stay taken. "
                 "Leave them and they are the bot's at $"
                 f"{float(config.VIVEK_BOT_POSITION_NOTIONAL or 0):,.0f} "
                 "each; close them in the book and take them yourself if you want "
                 "them sized your way.")
    site = str(config.SITE_URL or "").rstrip("/")
    if site:
        lines.append(f"{site}/journal.html")

    n = len(flagged)
    try:
        send("trade_review",
             f"YOUR CALL - {market.upper()}: {n} heavy position"
             f"{'s' if n != 1 else ''} opened",
             "\n".join(lines))
    except Exception as e:                                 # noqa: BLE001
        log.warning("could not send trade-review alert: %s", e)
        return []
    syms = [str(p.get("symbol", "")).upper() for p in flagged]
    log.info("vivek_run [%s]: opened with a review flag: %s", market, ", ".join(syms))
    return syms


def _stale_probe(market: str, book: dict, day: str, send=None) -> list[str]:
    """Ping the owner about positions that have sat still long enough to need
    a human decision. REPORT-ONLY: it closes nothing and takes nothing.

    Owner ask, 2026-07-29 (answering "what rotation rule do you want" with):
    "no rotation rule. maybe a PROBE that position has been open for 2 weeks
    with minimal movement for me then to manually make a decision."

    Who this catches that the automatic rules never will: MAX_HOLD_DAYS (28)
    time-stops a pre-TP1 stall but says nothing at the half-way mark, and a
    runner past TP1 is exempt from it FOREVER — a +0.1R runner can squat one
    of the book's scarce slots (30 then, 60 since 2026-09-27) for months with
    nothing ever asking about it. "Minimal movement" is |unreal_r| <
    STALE_PROBE_MAX_ABS_R: a row further red than that is the stop's business,
    further green is a working position.

    Dedupe is per POSITION, stamped into the row (`stale_pinged`, a date) so
    it commits with the book and survives the container — the same lesson as
    every other alert memory in this repo. Re-pings every REPEAT_DAYS while
    the row still qualifies; a row that starts moving loses its stamp, so a
    later re-stall is a fresh episode. A row with no `unreal_r` yet (never
    priced) is SKIPPED, not flagged — no price means no movement claim. A row
    unpriced this run keeps its last `unreal_r` and is judged on it; the
    unpriced-runs warning above owns that failure.

    Called after `_save_market_book`; re-saves iff a stamp changed. A save
    that then fails re-pings next run — for a reminder, failing toward
    repetition beats failing toward silence.
    """
    days_min = int(config.VIVEK_BOT_STALE_PROBE_DAYS or 0)
    if days_min <= 0 or not config.VIVEK_BOT_STALE_PROBE_PUSH:
        return []
    max_r = float(config.VIVEK_BOT_STALE_PROBE_MAX_ABS_R or 0.5)
    repeat = int(config.VIVEK_BOT_STALE_PROBE_REPEAT_DAYS or 0)

    def _days_between(a: str, b: str) -> int | None:
        try:
            return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
        except Exception:
            return None

    stale, changed = [], False
    for pos in book.get("open") or []:
        if pos.get("status") != "open" or pos.get("market", market) != market:
            continue
        held = _held_days(pos, day)
        ur = pos.get("unreal_r")
        qualifies = (held is not None and held >= days_min
                     and isinstance(ur, (int, float)) and abs(ur) < max_r)
        if not qualifies:
            if pos.pop("stale_pinged", None) is not None:
                changed = True                     # moving again — fresh episode later
            continue
        stamp = pos.get("stale_pinged")
        since = _days_between(str(stamp), day) if stamp else None
        if stamp and (since is None or since < repeat):
            continue                               # already pinged this episode
        pos["stale_pinged"] = day
        changed = True
        stale.append((pos, held, float(ur)))

    if changed:
        _save_market_book(market, book)
    if not stale:
        return []
    if send is None:
        try:
            from .alert_router import smart_send as send
        except Exception:                                  # noqa: BLE001
            return []

    lines = []
    for pos, held, ur in stale:
        leg = "past TP1, runner" if pos.get("tp1_hit") else \
            f"pre-TP1 (time stop at {int(config.VIVEK_BOT_MAX_HOLD_DAYS or 0)}d)"
        lines.append(f"{str(pos.get('symbol', '?')).upper()} "
                     f"{str(pos.get('direction', '?')).upper()} - {held}d held, "
                     f"{ur:+.2f}R, {leg}")
    lines.append("Going nowhere is a decision too - these hold "
                 f"{len(stale)} of the book's slots. Close in the book to free "
                 "the slot, or leave them and this asks again in "
                 f"{repeat} day(s).")
    site = str(config.SITE_URL or "").rstrip("/")
    if site:
        lines.append(f"{site}/journal.html")
    n = len(stale)
    try:
        send("stale_position",
             f"YOUR CALL - {market.upper()}: {n} position"
             f"{'s' if n != 1 else ''} sitting still",
             "\n".join(lines))
    except Exception as e:                                 # noqa: BLE001
        log.warning("could not send stale-position probe: %s", e)
        return []
    syms = [str(p.get("symbol", "")).upper() for p, _h, _u in stale]
    log.info("vivek_run [%s]: sitting still, flagged for review: %s", market, ", ".join(syms))
    return syms


def _close_time_stop(pos: dict, price: float, day: str,
                     costs: tuple[float, float] | None) -> None:
    """Close a stalled position at the observed price (exit_reason 'time') —
    the journal's one close writer (vivek_journal._close_remaining, #92)."""
    _close_remaining(pos, price, day, "time", costs)


def _held_days(pos: dict, day: str) -> int | None:
    try:
        return (dt.date.fromisoformat(day) - dt.date.fromisoformat(pos["entry_date"])).days
    except Exception:
        return None


def _stamp_d14(pos: dict, price: float, day: str) -> None:
    """THE DAY-14 STAMP (hc4-2 item 4, owner-approved 2026-11-02). REPORT ONLY.

    The 14 Oct replay's best variant cut a trade at day 14 if it had never
    reached +0.5R (0.0535R per slot-month against 0.0318R; it failed the
    robustness gate). Rather than trade it, the book now records what that
    cut would have seen: on the first in-session run at or past
    VIVEK_BOT_D14_STAMP_DAYS held, `d14` = the day, days held, the best R so
    far (mfe_r, already folded with this mark), the R of this mark (per unit
    of the original risk, before costs and before any partial booking) and
    whether TP1 had been hit. Written once; nothing reads it to decide
    anything -- scripts/decision_pack.py prints the what-if beside the rules'
    own result. It survives the close (it is not an open-only field).
    """
    days = int(config.VIVEK_BOT_D14_STAMP_DAYS or 0)
    if days <= 0 or pos.get("d14") or pos.get("status") != "open":
        return
    held = _held_days(pos, day)
    if held is None or held < days:
        return
    entry, risk = pos.get("entry"), pos.get("risk") or 0.0
    if entry is None or not (risk > 0):
        return
    is_long = pos.get("direction", "long") == "long"
    r_now = ((price - entry) if is_long else (entry - price)) / risk
    if r_now != r_now:            # NaN-safe: a bad mark stamps nothing
        return
    pos["d14"] = {"day": day, "held": held,
                  "mfe_r": pos.get("mfe_r"),
                  "r": round(r_now, 3),
                  "tp1_hit": bool(pos.get("tp1_hit"))}


def _stamp_horizon(pos: dict, price: float, day: str) -> None:
    """THE HORIZON STAMP (NEXT100 item 5's input). REPORT ONLY.

    The time stop closes a pre-TP1 row on the first in-session run with held >
    VIVEK_BOT_MAX_HOLD_DAYS (day 29), so a row still OPEN on that run or any
    later one is a runner past TP1 -- the rules let it run, the replay's fixed
    horizon would have cut it. On the first in-session run at or past
    VIVEK_BOT_HORIZON_STAMP_DAYS held, `horizon` records what such a cut would
    have booked: the day, days held, r = realised + unrealised R at THIS mark
    (after this run's management), the R already booked and whether TP1 had
    been hit. Called AFTER management and the time stop, on a row they left
    open, so a pre-TP1 row is already closed and never stamped. Written once;
    nothing reads it to decide anything (scripts/decision_pack.py reports it);
    it survives the close like `d14`. NaN-safe: a bad mark stamps nothing.

    Readers filter on `cycle` (hc4-2's rows reach day 29 from 1 Dec 2026): a
    runner already PAST the horizon when this stamp shipped -- seven hc4-1
    rows held 35-42 days on 3 Nov 2026 -- is stamped late, on its first run
    after it, with that day's R; `held` says how late. A weekend or holiday
    can also put a first in-session run a few days past the horizon.
    """
    days = int(config.VIVEK_BOT_HORIZON_STAMP_DAYS or 0)
    if days <= 0 or pos.get("horizon") or pos.get("status") != "open":
        return
    held = _held_days(pos, day)
    if held is None or held < days:
        return
    px, entry, risk = _finite_pos(price), _finite_pos(pos.get("entry")), _finite_pos(pos.get("risk"))
    booked = vivek_guard._finite(pos.get("realized_r"))
    if px is None or entry is None or risk is None or booked is None:
        return
    unreal = vivek_guard._unreal_r(pos, px)
    total = booked + unreal
    if not math.isfinite(total):
        return
    pos["horizon"] = {"day": day, "held": held,
                      "r": round(total, 3),
                      "booked": round(booked, 4),
                      "tp1_hit": bool(pos.get("tp1_hit"))}


def _stamp_failed(market: str, what: str, ids, e: Exception) -> None:
    """One ASCII WARNING for a REPORT-ONLY stamp that raised. The run carries
    on: the row (and the book write) stands, only the stamp is missing."""
    msg = f"{type(e).__name__}: {e}".encode("ascii", "backslashreplace").decode("ascii")
    log.warning("vivek_run [%s]: WARNING %s skipped for %s (%s) - report only, "
                "the book is unaffected", market, what, ids, msg)


# ── fill stamps (NEXT100 #2) -- REPORT ONLY ──────────────────────────────────
# The last CALENDAR day a traded timeframe's bar covers, as days after its
# label: scanner.vivek._resample_weekly_ohlc labels a W-FRI bar by the Friday
# it ENDS on; _resample_3day_ohlc's epoch-anchored 72h bins are labelled by
# the day they START, so the bar ends two days later; a daily bar is its own
# day. Pinned against the real resamplers (tests/test_fill_stamps.py).
_BAR_END_OFFSET_DAYS = {"1D": 0, "3D": 2, "1W": 0}


def _trigger_bar_forming(market: str, tf: str | None, bar: str | None,
                         now: dt.datetime) -> bool | None:
    """Was the plan's trigger bar still FORMING at `now` (the fill)? None when
    it cannot be told (no bar, an unknown timeframe, an unparseable date).
    A bar forms until its last day's daily bar is final (scan._bar_is_forming,
    the same clock the scan drops a forming daily bar by)."""
    off = _BAR_END_OFFSET_DAYS.get(str(tf or ""))
    if off is None or not bar:
        return None
    try:
        last = dt.date.fromisoformat(str(bar)[:10]) + dt.timedelta(days=off)
    except ValueError:
        return None
    from ..scan import _bar_is_forming          # deferred, as in _enrich_adv
    return bool(last > now.date() or _bar_is_forming(market, last, now))


def _slot_queue(rows: list[dict], decisions: list[dict]) -> list[str]:
    """The run's slot candidates, in the order decide() walked them (the
    scan's grade -> score -> R:R order): every plan a decide() pass returned
    plus every row a capacity cap turned away (_CAPACITY_SKIPS). `rank` is a
    fill's 1-based place in it and `rank_of` its length."""
    want: set[str] = set()
    for d in decisions:
        for out in d.get("plans") or []:
            want.add(str((out.get("plan") or {}).get("symbol") or "").upper())
        for s in d.get("skipped") or []:
            if s.get("code") in _CAPACITY_SKIPS and s.get("symbol"):
                want.add(str(s["symbol"]).upper())
    queue: list[str] = []
    for r in rows or []:
        sym = str(r.get("symbol") or "").upper()
        if sym and sym in want and sym not in queue:
            queue.append(sym)
    return queue


def _earnings_seen(yf_symbol: str | None, today: dt.date, cache: dict | None) -> dict | None:
    """What the earnings buffer saw for this fill, from the per-day cache the
    gate itself filled (never a second lookup): the next report date on or
    after `today` and whether the lookup worked. None = no lookup was made."""
    key = (str(yf_symbol or ""), today.isoformat())
    if not yf_symbol or cache is None or key not in cache:
        return None
    dates = cache[key]
    if dates is None:
        return {"next": None, "lookup": "failed"}
    nxt = min((d for d in dates if d >= today), default=None)
    return {"next": nxt.isoformat() if nxt else None, "lookup": "ok"}


def _stamp_fills(opened: list[dict], *, market: str, rows: list[dict],
                 decisions: list[dict], closed_now: list[dict], open_at_start: int,
                 open_elsewhere: int | None, now: dt.datetime,
                 earnings_on: bool, yf_map: dict) -> None:
    """Stamp the run's NEW rows with what the run saw when it took them
    (NEXT100 #2). REPORT ONLY: nothing reads these to decide anything; they
    exist so liquidity, slot order, forming bars, earnings and same-run
    rotations can be judged on hc4-2's own rows from their first fill.

      adv / adv_share  the 20-day ADV the liquidity gates read (row adv_usd,
                       market currency; null = none, the gate was exempt) and
                       notional / adv
      score            the scan row's score
      rank / rank_of   place among the run's slot candidates (_slot_queue)
      freed_by         {id, exit_reason} of the row this run closed whose slot
                       the fill took (the position caps, filled in close
                       order); absent when the book had room anyway
      trigger_bar_forming  whether the plan's trigger bar was still forming
      earnings         NASDAQ (the gated markets): {next, lookup}
    """
    by_sym = {str(r.get("symbol") or "").upper(): r for r in rows or []}
    queue = _slot_queue(rows, decisions)
    max_pos = int(config.VIVEK_BOT_MAX_POSITIONS or 0)
    max_total = int(config.VIVEK_BOT_MAX_OPEN_TOTAL or 0)
    for k, pos in enumerate(opened, 1):
        sym = str(pos.get("symbol") or "").upper()
        row = by_sym.get(sym) or {}
        adv = _finite_pos(row.get("adv_usd"))
        pos["adv"] = round(adv, 2) if adv else None
        notional = _finite_pos(pos.get("notional"))
        if adv and notional:
            pos["adv_share"] = round(notional / adv, 8)
        pos["score"] = row.get("score")
        if sym in queue:
            pos["rank"], pos["rank_of"] = queue.index(sym) + 1, len(queue)
        # Slots the run freed are handed out in close order: the k-th fill
        # needed one when the book it started with was already full at it.
        over = []
        if max_pos:
            over.append(open_at_start + k - max_pos)
        if max_total and open_elsewhere is not None:
            over.append(open_elsewhere + open_at_start + k - max_total)
        need = max(over) if over else 0
        if 1 <= need <= len(closed_now):
            src = closed_now[need - 1]
            pos["freed_by"] = {"id": src.get("id"), "exit_reason": src.get("exit_reason")}
        forming = _trigger_bar_forming(market, pos.get("timeframe"),
                                       pos.get("trigger_bar"), now)
        if forming is not None:
            pos["trigger_bar_forming"] = forming
        if earnings_on:
            seen = _earnings_seen(yf_map.get(pos.get("symbol")), now.date(),
                                  _EARNINGS_CACHE)
            if seen is not None:
                pos["earnings"] = seen


# ── fill-bar stamps (Phase 3, 2026-12-22) -- REPORT ONLY ─────────────────────
# What a NEW row was taken against, so a fill can be re-drawn and audited once
# the scan row has moved on, and so a fill booked after the bell can be set
# beside the next session's open. Nothing reads any of them to decide anything;
# each is optional on a row (absent = not known) and survives the close.
#
#   level       the level of the plan the bot walked to
#               (row["plans"][timeframe]["level"]): the average its trigger was
#               tested against. It belongs to the row's `timeframe`, which is
#               not always the `level_tf` the row reacted at -- a 1D break on a
#               weekly-level row carries the Daily average here.
#   sma_window  bars in that average: 200 = a true 200, fewer = the short-
#               history stand-in vivek.build_tf_plan falls back to.
#   level_asof  the newest DAILY bar the scan built that plan on -- the real
#               session behind the level AND behind a weekly or 3-Day
#               `trigger_bar`, whose own date is only a bin label (the week's
#               Friday, a 3-Day bin's first day; the trigger bar is always the
#               plan frame's last bar).
#   fill_bar    {date, open} of the daily bar the fill price was read from
#               (the frame's last bar: today's forming bar in session).
#   post_bell   true, present only when the fill was booked with the regular
#               session shut (_post_bell).
#   next_open   {date, open} of the first daily bar after fill_bar.date, on a
#               post_bell row, written once by a later in-session run
#               (_stamp_next_open).
#
# The shapes are a contract with the readers (the decision pack, the chart, the
# close-side stamps): a key is written only when every part of it is readable.

def _bar_day(ts) -> dt.date | None:
    """The calendar date of a frame index entry, or None when it has none."""
    try:
        day = ts.date() if isinstance(ts, dt.datetime) else ts
        if not isinstance(day, dt.date):
            day = dt.date.fromisoformat(str(ts)[:10])
        return dt.date(day.year, day.month, day.day)
    except (AttributeError, TypeError, ValueError):
        return None


def _stamp_last_trade(pos: dict, frame, market: str, day: str) -> None:
    """`last_trade_day`: the date of the newest bar in which a held share
    TRADED, on a row that has since had a whole session without a trade
    (2026-12-22). REPORT ONLY: the watchdog (no_trade_<market>) and the
    journal's Now cell read it, nothing decides on it.

    A halted share still looks priced: Yahoo fills each past day with a flat
    bar of volume 0 and gives none for the current one, so every run marks it at
    the last price it traded at (PPC from 17 Dec 2026). Volume is what tells
    that from a price that is merely late. A bar of the run's own `day` with no
    trade in it YET says nothing, nor does one on a day the market was shut, and
    a volume that is missing or unreadable proves nothing: no stamp. The first
    run that sees a trade, or cannot tell, takes the stamp off. A row that
    closes with it on keeps it: its exit price was that day's."""
    last, quiet = None, False
    if frame is not None and "Volume" in frame:
        for ts, vol in zip(reversed(list(frame.index)), reversed(frame["Volume"].tolist())):
            bar = _bar_day(ts)
            if bar is None or not isinstance(vol, (int, float)) or not vol >= 0:
                break
            if vol > 0:
                last = bar
                break
            quiet = quiet or (bar.isoformat() < day and not _no_session(market, bar))
    if last is not None and quiet:
        pos["last_trade_day"] = last.isoformat()
    else:
        pos.pop("last_trade_day", None)


def _bar_stamp(frame, i: int) -> dict | None:
    """{date, open} of the frame's i-th daily bar -- or None unless BOTH are
    readable (the open a finite number > 0), so a reader never meets half."""
    try:
        day, px = _bar_day(frame.index[i]), _finite_pos(frame["Open"].iloc[i])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None
    if day is None or px is None:
        return None
    return {"date": day.isoformat(), "open": round(px, 8)}


def _scan_clock(market: str, scan_at, now: dt.datetime) -> dt.datetime:
    """The instant the SCAN judged forming bars at (its payload's generated_at,
    handed to run_market as `scan_at`), on the market's own clock -- else the
    bot's own `now`, a minute or two later, so the two differ only on a run
    that straddles the close. An unreadable or zone-less value is `now`."""
    at = scan_at
    if not isinstance(at, dt.datetime):
        try:
            at = dt.datetime.fromisoformat(str(scan_at)) if scan_at else None
        except ValueError:
            at = None
    if at is None or at.tzinfo is None:
        return now
    return at.astimezone(ZoneInfo(config.MARKETS[market].timezone))


def _plan_asof(market: str, frame, at: dt.datetime) -> str | None:
    """ISO date of the newest daily bar the scan built its plans on: the
    frame's last bar, or the one before it when scan.py dropped the last as
    still forming (the same VIVEK_DROP_FORMING_BAR + _bar_is_forming test, on
    the same clock)."""
    if frame is None or not len(frame):
        return None
    last = _bar_day(frame.index[-1])
    if last is None:
        return None
    from ..scan import _bar_is_forming          # deferred, as in _enrich_adv
    if config.VIVEK_DROP_FORMING_BAR and _bar_is_forming(market, last, at):
        last = _bar_day(frame.index[-2]) if len(frame) > 1 else None
    return last.isoformat() if last else None


def _post_bell(market: str, now: dt.datetime) -> bool:
    """Was the regular session SHUT at `now` (market-local)? At or after its
    close, before its open, or on a day with no session at all. The session
    is config.VIVEK_JOURNAL_SESSION WITHOUT the feed delay: market_open keeps
    the bot's window open VIVEK_JOURNAL_FEED_DELAY_MIN past the close, and
    scan._bar_is_forming calls the day's bar complete AT the close, so a run
    landing in between fills at that bar's own close -- a price no order sent
    then could get (24 of the 182 hc4-1/hc4-2 stock fills). While the session
    gate is on, that window is the only time a fill can be booked with the
    session shut; before the open and on a shut day need the gate off.
    Crypto has no bell. An EARLY close is in no config table, so a fill after
    one is not flagged."""
    sess = config.VIVEK_JOURNAL_SESSION.get(market)
    if not sess:
        return False
    oh, om, ch, cm = sess
    cur = now.hour * 60 + now.minute
    return bool(cur >= ch * 60 + cm or cur < oh * 60 + om
                or _no_session(market, now.date()))


def _stamp_fill_bars(opened: list[dict], *, market: str, rows: list[dict],
                     frames: dict, yf_map: dict, now: dt.datetime,
                     scan_at=None) -> None:
    """Stamp the run's NEW rows with the level, the plan's as-of bar, the bar
    the fill landed in and whether it was booked after the bell (the table
    above). REPORT ONLY: called after every fill is decided and booked."""
    by_sym = {str(r.get("symbol") or "").upper(): r for r in rows or []}
    at = _scan_clock(market, scan_at, now)
    after_bell = _post_bell(market, now)
    for pos in opened:
        row = by_sym.get(str(pos.get("symbol") or "").upper()) or {}
        plan = (row.get("plans") or {}).get(pos.get("timeframe")) or {}
        frame = (frames or {}).get(yf_map.get(pos.get("symbol")))
        level = _finite_pos(plan.get("level"))
        if level is not None:
            pos["level"] = round(level, 8)
        window = vivek_guard._finite(plan.get("sma_window"))
        if window is not None and window >= 1 and window == int(window) \
                and not isinstance(plan.get("sma_window"), bool):
            pos["sma_window"] = int(window)
        asof = _plan_asof(market, frame, at)
        if asof:
            pos["level_asof"] = asof
        bar = _bar_stamp(frame, -1) if frame is not None and len(frame) else None
        if bar:
            pos["fill_bar"] = bar
        if after_bell:
            pos["post_bell"] = True


def _first_bar_after(frame, day: dt.date) -> int | None:
    """Position of the frame's first bar dated AFTER `day`, or None."""
    hit = None
    for i in range(len(frame) - 1, -1, -1):
        d = _bar_day(frame.index[i])
        if d is None or d <= day:
            break
        hit = i
    return hit


def _stamp_next_open(pos: dict, frame) -> None:
    """THE NEXT-OPEN STAMP. REPORT ONLY.

    A row filled after the bell (`post_bell`) was booked at a close no order
    could get; the first price an order sent then could get is the next
    session's open. Once the frame holds a daily bar newer than the bar the
    fill landed in, `next_open` records that bar's {date, open} -- the first
    bar after fill_bar.date, which is the next session even when the run
    reading it is days late. Written once, on a row still open, BEFORE the
    run's own management (so a row stopped on that same run carries it), and
    only from a run that is in session and accepted the row's mark: a
    pre-open placeholder bar or a refused print stamps nothing, and the next
    run tries again. It survives the close. Nothing reads it to decide
    anything -- the decision pack prints how far this open sat from the fill,
    in R.
    """
    if not pos.get("post_bell") or pos.get("next_open") or pos.get("status") != "open":
        return
    landed = pos.get("fill_bar")
    if not isinstance(landed, dict) or frame is None or not len(frame):
        return
    try:
        filled = dt.date.fromisoformat(str(landed.get("date"))[:10])
    except ValueError:
        return
    i = _first_bar_after(frame, filled)
    bar = _bar_stamp(frame, i) if i is not None else None
    if bar:
        pos["next_open"] = bar


#: The fill-bar stamps that are PRICES, as key paths. mark_sanity._apply_split
#: restates a row's own prices into the post-split basis; these were written
#: by this module, so this module moves them with it (_restate_fill_stamps).
_STAMP_PRICE_PATHS = (("level",), ("fill_bar", "open"), ("next_open", "open"))


def _split_count(pos: dict) -> int:
    """How many split restatements the row's audit list holds (0 for none, or
    for anything that is not a list: this is read outside every guard)."""
    done = pos.get("splits")
    return len(done) if isinstance(done, list) else 0


def _restate_fill_stamps(pos: dict, ratio) -> None:
    """Divide the price stamps by a split `ratio` the mark-sanity guard just
    restated the row by, so the level and the opens stay in the basis of the
    row's entry and stop. REPORT ONLY. `ratio` is the audit entry's (rounded
    to 6 dp there); it is snapped back to the configured ratio it came from."""
    r = _finite_pos(ratio)
    if r is None:
        return
    exact = min((float(x) for x in config.VIVEK_SPLIT_RATIOS),
                key=lambda x: abs(x - r), default=r)
    if abs(exact - r) <= 1e-6:
        r = exact
    for path in _STAMP_PRICE_PATHS:
        box = pos if len(path) == 1 else pos.get(path[0])
        if not isinstance(box, dict):
            continue
        px = _finite_pos(box.get(path[-1]))
        if px is not None and not isinstance(box.get(path[-1]), bool):
            box[path[-1]] = round(px / r, 8)


# ── close-side stamps (Phase 3, 2026-12-22) -- REPORT ONLY ───────────────────
# What the daily bars say about a close this run just booked, read off the
# frame its exit price came from. Nothing reads either to decide anything.
# Each is written whole or not at all (absent = not known), once, by the run
# that closes the row: a closed row is never touched again, and a hand close
# (close_bot_position holds no frame) carries neither. Long rows only: both
# shapes name a LOW, a long's stop side.
#
#   stop_bar      {date, open, low} of the exit day's daily bar, on a stop fill
#                 (_STOP_BAR_EXITS). The book fills a stop at the price a scan
#                 SAW; with this bar the distance past the stop splits into
#                 the gap (stop to the open) and the scan's own lag. The bar
#                 is still FORMING when the exit is booked: `open` is the
#                 day's open, `low` the day's low up to that scan -- not the
#                 session's final low.
#   resting_stop  {hit, px, r} on a row that never reached TP1, so its stop
#                 never moved: what an order RESTING at the original stop
#                 (entry - risk) would have got. hit = the date of the first
#                 daily bar after the fill bar that traded at or under it;
#                 px = the stop, or that bar's open when it opened at or under
#                 it (a gap fills at the open); r = (px - entry) / risk, before
#                 costs. Three nulls = bars were read and none reached it.
#                 Since 29 Dec 2026 (the decision doc, "Where a stop gets
#                 filled") a RULES close of a row that DID reach TP1 gets it
#                 too, as {hit, px, r, tp1, tp1_day, tp1_bar}: the same three
#                 read over the bars after the fill bar and BEFORE the bar TP1
#                 was booked on (after that the order no longer rests at the
#                 original stop), tp1 = true, tp1_day = that bar's date, and
#                 tp1_bar = true when the TP1 bar itself traded at or under
#                 the stop (daily bars cannot order the two: it counts as NOT
#                 touched and is counted apart). Three nulls on such a row =
#                 the order never filled, so the book's own result stands.

#: The stop fills `stop_bar` is written on: the stop before TP1 and the trail
#: after it. The 10% runner's stop after TP3 ("target") is not one of them.
_STOP_BAR_EXITS = ("stop", "trail")


def _bar_ohl(frame, i: int) -> dict | None:
    """{date, open, low} of the frame's i-th daily bar -- or None unless ALL
    three are readable (both prices finite and > 0). `low` is never above the
    bar's own Close: a vendor's Low can miss the last trade (271 of the 1.04M
    archived ASX bars close under their own low), and the book's exit price is
    that Close, so the bare Low could tell a stopped row its stop was never
    reached."""
    try:
        day = _bar_day(frame.index[i])
        opened, low = _finite_pos(frame["Open"].iloc[i]), _finite_pos(frame["Low"].iloc[i])
        last = _finite_pos(frame["Close"].iloc[i])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None
    if day is None or opened is None or low is None:
        return None
    if last is not None:
        low = min(low, last)
    return {"date": day.isoformat(), "open": round(opened, 8), "low": round(low, 8)}


def _stamp_stop_bar(pos: dict, frame) -> None:
    """THE STOP-BAR STAMP. REPORT ONLY.

    On a long the run just closed on a stop fill: the daily bar its exit price
    was read from -- the frame's last bar -- as {date, open, low}. Written
    only when that bar IS the exit day's (a frame that ends on an earlier
    session has no bar of the exit to name) and all three parts are readable.
    """
    if (pos.get("status") != "closed" or "stop_bar" in pos
            or pos.get("direction") != "long"
            or pos.get("exit_reason") not in _STOP_BAR_EXITS
            or frame is None or not len(frame)):
        return
    bar = _bar_ohl(frame, -1)
    if bar and bar["date"] == str(pos.get("exit_date") or "")[:10]:
        pos["stop_bar"] = bar


def _resting_stop(pos: dict, frame) -> dict | None:
    """The `resting_stop` stamp for a closed long that never reached TP1, or
    None when the frame cannot answer without a guess.

    BARS: every daily bar dated AFTER the fill bar (`fill_bar.date`; a row
    older than that stamp counts from its `entry_date`), oldest first. The
    fill bar itself is never read -- its low may predate the fill -- so a touch
    later on the fill's own day is not seen, and a row stopped out on that day
    has no bar to read (None). The frame must reach back to the fill bar, and
    a bar in the way with no date, open or low, or dated out of order, ends it
    (None): it could hide the touch. A bar still forming is read as it stands:
    a touch already made stays made.

    PRICES: the row is booked in the prices that traded; a stock frame is
    back-adjusted, so each bar before a dividend's ex-date reads LOWER than
    it traded (data.py auto_adjust; splits are restated on the row by the
    mark-sanity guard). The check is the fill bar's own open: the frame's open
    for that bar against the one stamped at the fill.
      * within VIVEK_BOT_RESTING_STOP_BASIS_TOL, or crypto (exchange klines
        are never adjusted): the bars are the row's prices -- the first touch
        is reported whichever bar it is.
      * lower, or no check possible (no `fill_bar`): earlier bars may read low
        but never high, so two answers still hold -- NO bar reached the stop
        even so (three nulls), or the first to reach it is the EXIT DAY's own
        bar, the frame's newest, which is as traded (no later ex-date exists
        to rebase it; the exit price was read off it). An earlier bar reaching
        it may be the adjustment's doing, and so may a newest bar from a past
        session (the name has not printed on the exit day, which may be an
        ex-date): None.
      * higher: the series was scaled up since the fill, which no dividend
        does: None.
    """
    entry, risk = _finite_pos(pos.get("entry")), _finite_pos(pos.get("risk"))
    if entry is None or risk is None:
        return None
    # The ORIGINAL stop (it never moved before TP1), at the 8 dp the book
    # stores every price to, so a low AT the stop compares equal.
    stop = round(entry - risk, 8)
    if not (stop > 0):
        return None
    landed = pos.get("fill_bar") if isinstance(pos.get("fill_bar"), dict) else None
    filled = None
    for raw in ((landed or {}).get("date"), pos.get("entry_date")):
        try:
            filled = dt.date.fromisoformat(str(raw)[:10])
            break
        except ValueError:
            landed = None                    # an unreadable stamp is no stamp
    if filled is None:
        return None
    n = len(frame)
    first_after = later = None
    for i in range(n - 1, -1, -1):
        day = _bar_day(frame.index[i])
        if day is None or (later is not None and not (day < later)):
            return None                      # the bars cannot be put in order
        if day <= filled:
            break
        first_after, later = i, day
    else:
        return None                          # the frame starts after the fill bar
    if first_after is None:
        return None                          # no bar after the fill bar yet
    same_prices = pos.get("market") == "crypto"
    if not same_prices and landed is not None:
        at_fill = _bar_stamp(frame, first_after - 1)
        stamped = _finite_pos(landed.get("open"))
        if at_fill and stamped and at_fill["date"] == filled.isoformat():
            ratio = at_fill["open"] / stamped
            tol = float(config.VIVEK_BOT_RESTING_STOP_BASIS_TOL)
            if abs(ratio - 1.0) <= tol:
                same_prices = True
            elif ratio > 1.0:
                return None
    exit_day = str(pos.get("exit_date") or "")[:10]
    for j in range(first_after, n):
        bar = _bar_ohl(frame, j)
        if bar is None:
            return None
        if min(bar["low"], bar["open"]) <= stop:
            if not same_prices and not (j == n - 1 and bar["date"] == exit_day):
                return None
            px = bar["open"] if bar["open"] <= stop else stop
            return {"hit": bar["date"], "px": round(px, 8),
                    "r": round((px - entry) / risk, 4)}
    return {"hit": None, "px": None, "r": None}


def _tp1_day(pos: dict) -> dt.date | None:
    """The day target 1 was booked, off the row's own `exits` list (the one
    {"reason": "tp1", "date": ...} entry the journal writes at the fill), or
    None when the row does not say so exactly once in a readable date."""
    exits = pos.get("exits")
    if not isinstance(exits, list):
        return None
    days = [e.get("date") for e in exits if isinstance(e, dict) and e.get("reason") == "tp1"]
    if len(days) != 1 or not isinstance(days[0], str):
        return None
    try:
        return dt.date.fromisoformat(days[0][:10])
    except ValueError:
        return None


def _resting_stop_tp1(pos: dict, frame) -> dict | None:
    """The `resting_stop` stamp for a closed long that DID reach TP1 (owner,
    29 Dec 2026; the decision doc, "Where a stop gets filled"), or None when
    the row and the frame cannot answer without a guess.

    An order resting at the stop AS TAKEN (entry - risk) is alive from the
    fill until target 1 is booked. BARS: every daily bar dated after the fill
    bar and BEFORE the TP1 bar, oldest first; the first that traded at or
    under the stop is the fill (hit, px, r exactly as _resting_stop has them:
    at the stop, or at that bar's open on a gap). None did: three nulls, the
    book's own result stands. A touch on the TP1 bar itself cannot be put in
    order from daily bars: `tp1_bar` true, counted as NOT touched.

    What it needs, else None (no key = not known):
      * the day TP1 was booked (_tp1_day), not before the fill bar;
      * a readable `fill_bar` (the row is from 22 Dec 2026 on) that the frame
        still holds; the bars in order; when TP1 came on a later day than the
        fill, the TP1 bar itself; every bar from the fill to the TP1 bar
        read whole. These are checked BEFORE any touch is looked for: with a
        hole in them the row gets no stamp, touched or not;
      * prices: the frame's open for the fill bar must reproduce the stamped
        one within VIVEK_BOT_RESTING_STOP_BASIS_TOL (crypto klines are never
        adjusted). Not reproduced, lower or higher: not known, WHATEVER the
        bars then say. _resting_stop keeps "none reached it" off bars that
        read low (a dividend went ex since); this one must not: a touched
        target-1 row is the read's large negative difference, so stamping
        the untouched rows of dividend payers while dropping the touched
        ones would lean the pack's read toward a saving. Whether a row is
        missing may not depend on how it came out.
    A TP1 booked on the fill bar's own day leaves nothing to read: the fill
    bar is never read (its low may predate the fill), so three nulls and
    `tp1_bar` false.
    """
    entry, risk = _finite_pos(pos.get("entry")), _finite_pos(pos.get("risk"))
    if entry is None or risk is None:
        return None
    stop = round(entry - risk, 8)
    if not (stop > 0):
        return None
    landed = pos.get("fill_bar")
    if not isinstance(landed, dict):
        return None
    try:
        filled = dt.date.fromisoformat(str(landed.get("date"))[:10])
    except ValueError:
        return None
    tp1 = _tp1_day(pos)
    if tp1 is None or tp1 < filled:
        return None
    n = len(frame)
    first_after = later = at_fill = None
    for i in range(n - 1, -1, -1):
        day = _bar_day(frame.index[i])
        if day is None or (later is not None and not (day < later)):
            return None                      # the bars cannot be put in order
        if day <= filled:
            at_fill = i if day == filled else None
            break
        first_after, later = i, day
    else:
        return None                          # the frame starts after the fill bar
    if at_fill is None:
        return None                          # the fill bar is no longer in the frame
    if pos.get("market") != "crypto":
        bar, stamped = _bar_stamp(frame, at_fill), _finite_pos(landed.get("open"))
        if not bar or not stamped:
            return None
        if abs(bar["open"] / stamped - 1.0) > float(config.VIVEK_BOT_RESTING_STOP_BASIS_TOL):
            return None                      # not the prices the fill was booked on
    out = {"hit": None, "px": None, "r": None, "tp1": True,
           "tp1_day": tp1.isoformat(), "tp1_bar": False}
    # FIRST whether the bars can answer at all, and only then what they say:
    # every bar after the fill bar up to and including the TP1 bar must be
    # there and read whole. A touch found before a hole is not reported, as
    # an untouched row over the same hole is not: no key for either.
    seen_tp1, bars = tp1 == filled, []
    for j in (range(first_after, n) if first_after is not None else ()):
        day = _bar_day(frame.index[j])
        if day > tp1:
            break
        bar = _bar_ohl(frame, j)
        if bar is None:
            return None
        bars.append((day, bar))
        if day == tp1:
            seen_tp1 = True
            break
    if not seen_tp1:
        return None                          # the TP1 bar is not in the frame
    for day, bar in bars:
        touched = min(bar["low"], bar["open"]) <= stop
        if day == tp1:
            out["tp1_bar"] = touched
            break
        if touched:
            px = bar["open"] if bar["open"] <= stop else stop
            out.update(hit=bar["date"], px=round(px, 8), r=round((px - entry) / risk, 4))
            break
    return out


def _stamp_resting_stop(pos: dict, frame) -> None:
    """THE RESTING-STOP STAMP. REPORT ONLY.

    The book closes a stop at the price a scan saw, up to an hour (and a
    15-minute feed delay) after the stop was crossed, and never closes one the
    price crossed and recovered from between two scans. On a long the run
    just closed WITHOUT ever reaching TP1 -- stopped, or timed out -- this
    records what a resting stop order would have got (_resting_stop). Since
    29 Dec 2026 a rules close of a long that DID reach TP1 is stamped too
    (_resting_stop_tp1): the order rested until TP1 was booked.
    """
    if (pos.get("status") != "closed" or "resting_stop" in pos
            or pos.get("direction") != "long"
            or frame is None or not len(frame)):
        return
    if pos.get("tp1_hit") is False:
        rest = _resting_stop(pos, frame)
    elif (pos.get("tp1_hit") is True
          and pos.get("exit_reason") in config.VIVEK_BOT_RULES_EXITS):
        rest = _resting_stop_tp1(pos, frame)
    else:
        return
    if rest is not None:
        pos["resting_stop"] = rest


def close_bot_position(symbol: str, market: str, price: float,
                       direction: str | None = None, day: str | None = None,
                       reason: str = "manual", at_mark: bool = False) -> dict | None:
    """Close ONE open bot-book position at `price` and persist the book.

    The REAL manual close for the one-and-only track record (2026-07-20,
    review C4 — the old "Close position" workflow edited the RETIRED journals
    and never touched the book, so a stuck position could squat a slot
    forever). Same accounting as every other close path: the remaining
    un-booked fraction exits at `price` (a market fill, so slippage applies
    via the cost model), costs are applied, exit_* fields stamped. Returns
    the closed position, or None if no matching OPEN position exists — the
    book is then left untouched and unsaved.

    `at_mark` (the site's closes, close_bot_batch): the price is the row's own
    last mark in the book being edited, and `price` only stands in for a row
    that has none.
    """
    price = float(price)
    # NaN and +inf are not <= 0 (CLAUDE.md, NaN discipline): either one closed
    # the row at a price and an R that are not numbers, for good.
    if not (math.isfinite(price) and price > 0):
        raise ValueError(f"close price must be positive, got {price!r}")
    book = _load_market_book(market)     # corrupt book -> BookCorruptError (C2)
    sym = str(symbol or "").upper()
    if day is None:
        tz = config.MARKETS[market].timezone if market in config.MARKETS else "UTC"
        day = dt.datetime.now(ZoneInfo(tz)).strftime("%Y-%m-%d")

    match = None
    for p in book["open"]:
        if (str(p.get("symbol") or "").upper() == sym
                and p.get("market") == market
                and (direction is None or p.get("direction") == direction)):
            match = p
            break
    if match is None:
        log.warning("close_bot_position: no open %s position for %s [%s] - book untouched",
                    direction or "any-direction", sym, market)
        return None
    mark = _book_mark(match) if at_mark else None
    if mark is not None and math.isfinite(mark):
        if abs(mark / price - 1) > 1e-6:
            log.info("close_bot_position: %s [%s] was sent at %g, the book has it at %g now",
                     sym, market, price, mark)
        price = mark

    # The exit RECORD is always "manual" (a market fill at the caller's price);
    # `reason` is only the trade-level label -- as it always was.
    _close_remaining(match, price, day, "manual", costs_for(market), exit_reason=reason)

    book["open"] = [p for p in book["open"] if p is not match]
    book["closed"].append(match)
    # The book's own description of itself has to change with it (TOP100 #21).
    # `_close_time_stop` needs no equivalent: it only ever runs inside
    # `run_market`, which recomputes both further down the same call.
    _restamp(book, market, day)
    _save_market_book(market, book)
    log.info("close_bot_position: CLOSED %s %s [%s] @ %g -> %+.2fR (%s)",
             sym, match.get("direction"), market, price,
             match.get("realized_r") or 0.0, reason)
    return match


def close_bot_batch(entries: list[dict]) -> tuple[list[dict], list[dict]]:
    """Close MANY bot-book positions in ONE process — one checkout, one commit.

    WHY (2026-08-13, owner: "I want to close each one FAST"). The serial UI
    was correct about the collision (two RUNS racing the same book files) and
    wrong about the unit of work: nine closes as nine workflow runs is nine
    dispatch->run->deploy round trips behind the `scan` mutex — ~half an hour
    of babysitting to clear a stalled strip. The collision was never between
    closes; it was between RUNS. N closes inside one run touch the book
    sequentially in-process, commit once, deploy once, and take roughly the
    wall-clock of one.

    PER-ENTRY TOLERANCE, not all-or-nothing. `bash -e` semantics on a loop of
    single `--close` calls would let one stale row (a symbol whose time-stop
    landed between the strip rendering and the batch arriving) kill eight good
    closes. Here each entry closes independently: a no-match is reported and
    skipped, and the batch succeeds if ANY entry closed. The skipped symbol is
    not lost either way — if it is already closed it leaves the open book, so
    the UI's book-poll settles it as done; if it genuinely failed it stays
    open and the UI times out to "check the book". Honest per-row outcomes.

    AT THE BOOK'S OWN PRICE (2026-12-25). Only the site sends a batch, and the
    price in it is the mark of the moment the button was pressed. The run may
    then wait up to ~15 minutes behind a scan, whose newer marks are in the
    book this edits, or a split that scan restated: 14.93 booked over a row now
    marked 7.47 is a win nobody had. So each row closes at the mark it carries
    as it is closed. A deliberate price of one's own goes through the single
    form (`--close`), which books what it is given.

    Returns (closed, failed) — failed entries carry a "why". The CLI wrapper
    exits 2 only when NOTHING closed, mirroring --close's loud-failure rule.
    """
    closed_all: list[dict] = []
    failed: list[dict] = []
    for e in entries:
        sym = str(e.get("symbol") or "").upper()
        market = str(e.get("market") or "").lower()
        try:
            price = float(e.get("price"))
        except (TypeError, ValueError):
            price = 0.0
        if (market not in config.MARKETS or not sym
                or not (math.isfinite(price) and price > 0)):   # NaN/inf are not <= 0
            failed.append({**e, "why": "invalid entry (symbol/market/price)"})
            continue
        try:
            row = close_bot_position(sym, market, price,
                                     direction=e.get("direction") or None,
                                     day=e.get("day") or None, at_mark=True)
        except Exception as exc:                       # noqa: BLE001 — one bad
            # entry must not take down the rest; the book save for it never
            # happened (close_bot_position persists only on success).
            failed.append({**e, "why": f"{type(exc).__name__}: {exc}"})
            continue
        if row is None:
            failed.append({**e, "why": "no matching open position (already closed?)"})
        else:
            closed_all.append(row)
    return closed_all, failed


def _cooldown_symbols(book: dict, market: str, day: str) -> set[str]:
    """Symbols fully stopped out within VIVEK_BOT_REENTRY_COOLDOWN_DAYS of `day`."""
    days = int(config.VIVEK_BOT_REENTRY_COOLDOWN_DAYS or 0)
    if days <= 0:
        return set()
    try:
        cutoff = (dt.date.fromisoformat(day) - dt.timedelta(days=days)).isoformat()
    except ValueError:
        return set()
    return {str(t.get("symbol") or "").upper()
            for t in book.get("closed", [])
            if t.get("market") == market and t.get("exit_reason") == "stop"
            and cutoff <= str(t.get("exit_date") or "") <= day}


# Earnings calendars already looked up in THIS process, keyed by
# (yf_symbol, market-local day) -> [report dates], or None for a lookup that
# FAILED (NEXT100 #2: the fill stamps it as `lookup: failed`). One scan process
# walks every market, and the refill passes (#6) can revisit the fill loop, so
# a name is asked about once per day per process, not once per fill attempt.
# A failed lookup is cached for the day too: it fails open either way, and a
# throttled Yahoo is not helped by asking again a minute later.
_EARNINGS_CACHE: dict[tuple[str, str], list | None] = {}


def _earnings_dates(yf_symbol: str) -> list | None:
    """The report dates Yahoo lists for `yf_symbol`, as plain dates. None when
    the lookup itself failed (NEXT100 #2: the fill stamps `lookup: failed`
    instead of a failure reading as "no report due"); the caller fails OPEN
    either way."""
    try:
        import yfinance as yf
        cal = yf.Ticker(yf_symbol).calendar
        raw = []
        if isinstance(cal, dict):
            got = cal.get("Earnings Date") or []
            raw = got if isinstance(got, (list, tuple)) else [got]
        elif cal is not None and hasattr(cal, "loc"):        # legacy DataFrame shape
            raw = list(cal.loc["Earnings Date"]) if "Earnings Date" in getattr(cal, "index", []) else []
    except Exception:
        return None
    out = []
    for d in raw:
        # Normalise datetime/pandas-Timestamp -> plain date. A datetime IS a
        # date subclass, so comparing it against a date raises TypeError --
        # without this the gate would silently fail-open on Timestamps.
        if isinstance(d, dt.datetime):
            d = d.date()
        if isinstance(d, dt.date):
            out.append(d)
    return out


def _earnings_within(yf_symbol: str | None, buffer_days: int,
                     today: dt.date | None = None, cache: dict | None = None) -> bool:
    """Best-effort: does this name report within `buffer_days`? Fail-OPEN —
    any lookup problem returns False so a data hiccup never blocks trading.
    Called only for the handful of fills per run, never the universe.

    `today` is the MARKET's date (REFINE200 #10): run_market passes its
    market-local clock. It used to be `dt.date.today()`, the runner's date --
    UTC on GitHub, which is the PREVIOUS day for the whole ASX morning
    (10:00 AEDT = 23:00 UTC), so the window sat a day early there. The
    runner's date is only the fallback for a caller with no clock. `cache`
    (run_market passes _EARNINGS_CACHE) memoises the calendar per symbol per
    day; None = look it up every call."""
    if not yf_symbol or buffer_days <= 0:
        return False
    today = today or dt.date.today()
    key = (str(yf_symbol), today.isoformat())
    if cache is not None and key in cache:
        dates = cache[key]
    else:
        dates = _earnings_dates(yf_symbol)
        if cache is not None:
            for stale in [k for k in cache if k[1] != key[1]]:
                cache.pop(stale, None)                        # a past day's answers
            cache[key] = dates
    horizon = today + dt.timedelta(days=buffer_days)
    return any(today <= d <= horizon for d in (dates or ()))


def _enrich_adv(results: list[dict], frames: dict, yf_map: dict,
                market: str | None = None, now: dt.datetime | None = None) -> None:
    """Stamp row['adv_usd'] (20-day average dollar volume, quote currency) on
    each scan row so the decision engine's liquidity gates can read it.
    Missing/broken data leaves the row un-stamped (exempt, fail-open).

    A market whose Volume is ALREADY dollar volume (`volume_is_usd`: crypto,
    Yahoo and the exchange klines alike) averages Volume itself; every other
    market multiplies by Close. Until 2026-09-28 this always multiplied, so
    crypto adv_usd read price x dollar-volume: a coin under ~4c gated far below
    its real liquidity and size_vs_adv wrongly REFUSED it (XDC traded ~$8.4M a
    day and gated at ~$252k), while scan.py, vivek_parity._adv_series and
    vivek_backtest all honoured the flag. Owner: "Yeah fix it" (2026-09-28).
    Fixing it can only ADD crypto takes: scan.py's $3M real-volume floor still
    drops a thin coin before the bot sees it. Pinned equal to _adv_series by
    tests/test_enrich_adv.py.

    COMPLETED BARS ONLY (REFINE200 #9), exactly like scan.py: a still-forming
    trailing bar carries a part-day's volume, and averaging it in understated
    every in-session ADV by up to 1/20 of a day -- the liquidity gate scan.py
    applies drops it first (VIVEK_DROP_FORMING_BAR + _bar_is_forming) and so
    does this now. `now` is the market-local clock (run_market's); without one
    the market's own wall clock is read."""
    mcfg = config.MARKETS.get(market) if market else None
    usd_volume = bool(getattr(mcfg, "volume_is_usd", False))
    if mcfg is not None and now is None:
        now = dt.datetime.now(ZoneInfo(mcfg.timezone))
    from ..scan import _bar_is_forming          # deferred: scan imports the broker lazily
    for row in results:
        df = frames.get(yf_map.get(row.get("symbol")))
        if df is None or "Volume" not in getattr(df, "columns", ()):
            continue
        try:
            if (config.VIVEK_DROP_FORMING_BAR and mcfg is not None and len(df)
                    and _bar_is_forming(market, df.index[-1].date(), now)):
                df = df.iloc[:-1]
            tail = df.tail(config.LIQUIDITY_LOOKBACK)
            if usd_volume:
                adv = float(tail["Volume"].mean())
            else:
                adv = float((tail["Close"] * tail["Volume"]).mean())
            if adv > 0:
                row["adv_usd"] = round(adv, 2)
        except Exception:
            continue


#: WHY EACH CANDIDATE WAS NOT TAKEN, per market, from the last in-session run
#: of this process (the owner's "20 more" #14, 2 Nov). REPORT ONLY: nothing
#: reads it to decide; scanner/run.py merges it into bot_rules.json `skips`
#: for the deck's "not taken" chip. A market whose session was shut keeps its
#: last published record.
LAST_SKIPS: dict[str, dict] = {}


def _has_cell_tag(row: dict) -> bool:
    """Does the deck mark this row "Bot cell"? The grade it SHOWS is one the
    bot buys and a plan is armed in an entry cell (app.js convictionCells)."""
    return (row.get("grade") in config.VIVEK_BOT_GRADES
            and vivek_bot._pick_plan(row)[1] is not None)


def _record_skips(market: str, decision: dict, fill_codes: dict[str, str],
                  guard_breached: bool, now: dt.datetime, *,
                  rows: list[dict], gated: list[dict]) -> None:
    """{symbol: code} for every row the deck tags "Bot cell" that this run did
    not take: decide()'s own skip code, the fill-time code, `loss_guard` when
    a breached guard halted new entries, `level_gate` for the rows the level
    gate kept from decide() (`gated`).

    `rows` is the exact list the LAST decide() was given. It files each row
    once, in order, under `plans` or `skipped`, so walking the three together
    names every refusal: only decide()'s drop() writes the symbol on its
    record, evaluate_setup and plan_trade (wide_stop, illiquid, fund_reit...)
    do not."""
    def sym(row: dict) -> str:
        return str(row.get("symbol") or "").upper()

    reasons = {sym(r): "level_gate" for r in gated if _has_cell_tag(r)}
    plans, skipped = iter(decision["plans"]), iter(decision["skipped"])
    planned = next(plans, None)
    for row in rows:
        if planned and planned["plan"]["symbol"] == row.get("symbol"):
            code = "loss_guard" if guard_breached else None
            planned = next(plans, None)
        else:
            code = next(skipped)["code"]
        if code and _has_cell_tag(row):
            reasons[sym(row)] = code
    reasons.update(fill_codes)
    LAST_SKIPS[market] = {"at": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "reasons": dict(sorted(reasons.items()))}


#: FAIL-OPEN PASSES, per market, from the last in-session run of this process
#: (finding #121, 2026-12-22). COUNTING ONLY. Three entry gates let a row
#: through when they cannot be answered -- the earnings buffer (a failed
#: lookup, or no report date listed), the per-sector cap (a row with no
#: sector is exempt) and the liquidity gates (no ADV is exempt) -- and a
#: sector merge that raises leaves rows blank for that cap. This counts the
#: FILLS a run took that way. It changes no gate and nothing reads it to
#: decide; scanner/run.py merges it into bot_rules.json `fail_open` the way
#: LAST_SKIPS becomes `skips`, so a market that did not run in session keeps
#: its last published record. The watchdog reads it there to SAY so
#: (watchdog.probe_unanswered), never to decide.
LAST_FAIL_OPEN: dict[str, dict] = {}


def _record_fail_open(market: str, opened: list[dict], now: dt.datetime, *,
                      rows: list[dict], yf_map: dict, earnings_on: bool,
                      sector_merge_ok: bool) -> None:
    """Count the fills this run took past a gate that could not be answered.

      fills                   rows the run opened: the denominator
      earnings_lookup_failed  taken with the earnings lookup unanswered (it
                              failed, or none could be made for the name)
      earnings_no_date        taken with the lookup answered and no report
                              date listed on or after the day: nothing to
                              check. Both are null where the market has no
                              earnings buffer (config.VIVEK_BOT_EARNINGS_MARKETS)
      blank_sector            taken with no sector bucket -- the bot's own
                              _sector_key blank -- so outside the sector cap
      adv_unknown             taken with no ADV on the scan row, so outside
                              the liquidity gates (the same test plan_trade
                              applies)
      sector_merge_failed     this run's sector merge raised
      sector_rows,            how many rows the bot was given and how many of
      sector_rows_blank       them the sector cap could not see. Written ONLY
                              when the merge raised or most of a real list
                              came out blank: an unreadable or emptied sector
                              map raises nothing (load_cache answers {}), and
                              leaves the cap just as blind
                              (config.WATCHDOG_SECTOR_MIN_SHARE / _MIN_ROWS)

    The earnings figures come from the per-day cache the gate itself filled
    (_earnings_seen): never a second lookup. scanner/run.py adds how many runs
    in a row it has been so, and the watchdog says it (sector_cap_<market>).
    """
    by_sym = {str(r.get("symbol") or "").upper(): r for r in rows or []}
    failed = no_date = blank = no_adv = 0
    for pos in opened:
        sym = pos.get("symbol")
        if earnings_on:
            seen = _earnings_seen(yf_map.get(sym), now.date(), _EARNINGS_CACHE)
            if seen is None or seen.get("lookup") != "ok":
                failed += 1
            elif not seen.get("next"):
                no_date += 1
        if not vivek_bot._sector_key(sym, pos.get("sector"), market):
            blank += 1
        adv = (by_sym.get(str(sym or "").upper()) or {}).get("adv_usd")
        try:
            known = adv is not None and adv > 0
        except TypeError:
            known = False
        if not known:
            no_adv += 1
    rec = {
        "at": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fills": len(opened),
        "earnings_lookup_failed": failed if earnings_on else None,
        "earnings_no_date": no_date if earnings_on else None,
        "blank_sector": blank,
        "adv_unknown": no_adv,
        "sector_merge_failed": not sector_merge_ok,
    }
    given = len(rows or [])
    unseen = sum(1 for r in rows or []
                 if not vivek_bot._sector_key(r.get("symbol"), r.get("sector"), market))
    if not sector_merge_ok or (given >= config.WATCHDOG_SECTOR_MIN_ROWS
                               and given - unseen < config.WATCHDOG_SECTOR_MIN_SHARE * given):
        rec["sector_rows"], rec["sector_rows_blank"] = given, unseen
    LAST_FAIL_OPEN[market] = rec


#: decide() skip codes that mean "a cap had no room" -- the only refusals a
#: plan freed at the fill can change (see the refill in run_market).
_CAPACITY_SKIPS = frozenset({"book_full", "global_cap", "notional_cap",
                             "long_cap", "sector_cap"})


def _open_book_view(book: dict, market: str) -> list[dict]:
    """The projection of this market's open rows that decide() counts caps from.
    `name` rides along for one-position-per-company (#12, hc4-2): the issuer
    key is read off it (vivek_bot._company_key)."""
    return [{"symbol": p["symbol"], "direction": p.get("direction"),
             "sector": p.get("sector", ""),
             "notional": p.get("notional", 0),
             "name": p.get("name", "")}
            for p in book["open"] if p.get("market") == market]


def _trade_lines(opened: list[dict], closed: list[dict]) -> list[str]:
    """One line for each row this run opened and each it closed: the scan log
    prints them and the (switched-off) trade digest sends them.

    They are written AFTER the book is saved, so nothing here may raise: a row
    with a missing or non-numeric price prints "?" in its place and the run
    goes on to its review and stale checks. A close reads `exit_price`, the
    field every close path writes (REFINE200 #23: this read `exit`, the
    backtest's name, and printed "@ None")."""
    def num(v, fmt: str) -> str:
        try:
            return format(float(v), fmt)
        except (TypeError, ValueError):
            return "?"

    lines = [f"OPEN  {p.get('symbol', '?')} {p.get('direction', '?')} @ {num(p.get('entry'), 'g')} "
             f"({p.get('timeframe', '?')} {p.get('entry_type', '?')})"
             for p in opened]
    lines += [f"CLOSE {p.get('symbol', '?')} {p.get('exit_reason', '?')} @ {num(p.get('exit_price'), 'g')} "
              f"-> {num(p.get('realized_r') or 0, '+.2f')}R"   # .get default won't catch a stored None
              for p in closed]
    return lines


# ── per-market run ────────────────────────────────────────────────────────────


def shut_all_day(market: str, now: dt.datetime | None = None) -> str | None:
    """The name of the full-day exchange closure keeping `market` shut at `now`
    (market-local; default: the market's own clock), else None -- so None on
    every ordinary day, for crypto, and while the session gate is switched off
    (config.VIVEK_JOURNAL_MARKET_HOURS False: nothing is then held back). The
    SHORT name: "Boxing Day", without the table's "(observed; ...)" note, so
    a sentence can wrap it in brackets.
    run_market's log line and scanner.run's printed bot line both say it, so
    a scan log on a holiday shows WHY the run booked nothing (owner,
    2026-12-22)."""
    if now is None:
        now = dt.datetime.now(ZoneInfo(config.MARKETS[market].timezone))
    # Keyed on the DATE being listed, as the gate is: a closure with an empty
    # name is still a closure.
    days, key = config.MARKET_HOLIDAYS.get(market) or {}, now.strftime("%Y-%m-%d")
    if key not in days or market_open(market, now):
        return None
    return str(days[key] or "").split(" (")[0] or "exchange closure"


def _last_bar_date(frame) -> dt.date | None:
    """The date of a frame's newest bar, or None for no frame, an empty one,
    or a last index label that is not a real date (NaT, junk). NEVER raises:
    pandas' NaT answers .date() with NaT, and comparing that with a date is a
    TypeError, which escaped no_bar_today and failed the whole bot run when
    such a frame came first (2026-12-22, hardening)."""
    try:
        if frame is None or not len(frame):
            return None
        last = frame.index[-1]
        last = last.date() if hasattr(last, "date") else dt.date.fromisoformat(str(last)[:10])
        return dt.date(last.year, last.month, last.day)   # NaT's fields are NaN: refused here
    except Exception:                                  # noqa: BLE001
        return None


def _bars_today(frames: dict | None, today: dt.date) -> bool | None:
    """True when a frame holds a bar dated `today` or later, False when frames
    hold bars and not one of them is, None when no frame has a readable
    newest bar at all (nothing to judge by)."""
    seen = False
    for f in (frames or {}).values():
        last = _last_bar_date(f)
        if last is None:
            continue
        if last >= today:
            return True
        seen = True
    return False if seen else None


#: {market: this process's `no_bar` record} for a run_market that skipped for
#: want of the day's bar; emptied for the market at the start of every run, so
#: it only ever describes the run just made. scanner.run's bot line reads it
#: through no_bar_note (the book's own copy outlives the run; this does not).
LAST_NO_BAR: dict[str, dict] = {}


def _no_bar_skip(book: dict, market: str, frames: dict | None, now: dt.datetime) -> dict | None:
    """Judge the no-bar rule for an IN-SESSION run and keep the book's count.

    Returns the record when this run must skip (no_bar_today), else None.

    A skip used to leave no trace outside one log line, and a price feed that
    has stopped returning the day's bar looks exactly like a closure from in
    here: stops would go untested for days with every run green. So each skip
    is COUNTED on the market's own canonical book, top level, never in a row:
        "no_bar": {"market", "day" (the market's date of the latest skip),
                   "runs" (in-session runs skipped in a row),
                   "first", "last" (UTC, of the first and the latest of them)}
    The scan commit already carries that file, and the watchdog raises
    `no_bar_<market>` off it. The first in-session run that HAS a bar for the
    day removes the key (so does one with the rule switched off); a run with
    no readable frame at all leaves it as it stands. A weekend, a listed
    closure and an out-of-hours run never get here, so they neither write nor
    clear it. Why the book file: it is the file this run already saves and the
    scan already commits, in the same atomic write as the updated_at stamp the
    watchdog judges; the combined view and its public twin are built from
    named keys (_combined_view), so no page ever sees it; --verify, the
    decision pack, the resize script and a hand close read rows only and
    write the loaded dict back whole, so they keep it."""
    today = now.date()
    if no_bar_today(market, frames, today):
        prev = book.get("no_bar")
        prev = prev if isinstance(prev, dict) else {}
        first = prev.get("first")
        try:
            # A `first` that is no time starts the count again, like a junk
            # count does: the watchdog ignores a record it cannot date, so
            # carrying one would hold its alarm quiet while the feed is dead.
            dt.datetime.fromisoformat(first.replace("Z", "+00:00"))
            runs = max(int(prev.get("runs") or 0), 0)
        except (AttributeError, TypeError, ValueError, OverflowError):  # junk, NaN, Infinity
            runs = 0
        at = now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec = {"market": market, "day": now.strftime("%Y-%m-%d"), "runs": runs + 1,
               "first": first if runs else at, "last": at}
        book["no_bar"] = rec
        LAST_NO_BAR[market] = dict(rec)
        return rec
    prev = book.get("no_bar")
    if prev is not None and _bars_today(frames, today) is not None:
        book.pop("no_bar", None)
        if isinstance(prev, dict):
            log.info("vivek_run [%s]: a price bar for the day is back after %s in-session "
                     "run(s) without one (the first was %s) - trading as normal",
                     market, prev.get("runs"), prev.get("first"))
    return None


def no_bar_note(market: str) -> str | None:
    """Plain ASCII words for the scan's bot line when this process's last run
    of `market` skipped for want of the day's price bar, else None. The
    wording follows the listed-closure note beside it (shut_all_day)."""
    rec = LAST_NO_BAR.get(market)
    if not rec:
        return None
    n = rec.get("runs")
    return (f"{market.upper()} has no price bar for {rec.get('day')}: "
            f"{n} in-session run{'' if n == 1 else 's'} in a row found none "
            f"(the first at {rec.get('first')}), nothing opened, closed or time-stopped")


def no_bar_today(market: str, frames: dict | None, today: dt.date) -> bool:
    """True when a STOCK market's frames hold bars and not one of them is dated
    `today` (the market's own date) or later. Off with
    VIVEK_BOT_SKIP_NO_BAR_TODAY False; never for crypto (no session); never
    with no readable frame at all (nothing can be priced then anyway). A frame
    whose newest label is not a real date is ignored (_last_bar_date).
    Counted before it was switched on, over the bot's own in-session window:
    in 1,066 scans across 178 ordinary sessions (18 Aug to 22 Dec 2026) it
    would have fired once, on the ASX at 10:18 on Fri 25 Sep before any name
    had traded, and nothing was booked on that scan; every weekend and
    listed-closure scan in the window had no bar."""
    if not config.VIVEK_BOT_SKIP_NO_BAR_TODAY or not config.VIVEK_JOURNAL_SESSION.get(market):
        return False
    return _bars_today(frames, today) is False


# ── hc4-4 (owner, 2026-12-24): the share's OWN bar, and the next-open fill ───

def _own_bar_today(frame, today: dt.date) -> bool:
    """Does this ONE name's frame hold a bar dated `today` (the market's own
    date) or later? False for no frame, an empty one or an unreadable label.
    Items 13 and 14: a buy and a sale each need it (stock markets only)."""
    last = _last_bar_date(frame)
    return last is not None and last >= today


def _last_traded_bar(frame) -> dt.date | None:
    """The date of the newest bar in which the share TRADED (volume above 0).
    Yahoo fills a halted share's past days with flat bars of volume 0, so the
    newest BAR is not the newest TRADE. A frame with no volume column, or a
    newest volume that does not read, proves nothing either way: the newest
    readable bar stands. A frame of nothing but zero-volume bars answers its
    oldest bar (the last trade is at least that old). None = no readable bar."""
    try:
        if frame is None or not len(frame):
            return None
        stamps = list(frame.index)
        vols = frame["Volume"].tolist() if "Volume" in frame else None
    except Exception:                                  # noqa: BLE001
        return None
    oldest = None
    for i in range(len(stamps) - 1, -1, -1):
        bar = _bar_day(stamps[i])
        if bar is None:
            break
        if vols is None:
            return bar
        vol = vols[i]
        if not isinstance(vol, (int, float)) or not vol >= 0:
            return bar if oldest is None else oldest
        if vol > 0:
            return bar
        oldest = bar
    return oldest


def _sessions_between(market: str, after: dt.date, before: dt.date) -> int:
    """FULL sessions of `market` strictly between two dates (weekends and the
    listed closures left out, time_stop.no_session). Bounded: a gap of more
    than a year answers the year's count."""
    n, d = 0, after + dt.timedelta(days=1)
    for _ in range(370):
        if d >= before:
            break
        if not _no_session(market, d):
            n += 1
        d += dt.timedelta(days=1)
    return n


def _sale_gate(market: str, frame, today: dt.date) -> tuple[str, dict | None]:
    """Item 14 (owner, 2026-12-24): may this run book a SALE for a held share?

      ("ok", None)       its frame has its own bar for the day, the rule is
                         off, or the market has no session (crypto)
      ("hold", info)     no bar of its own for the day: no stop, target, trail
                         or time stop is booked this run
      ("stale", info)    no bar of its own for the day AND the share has gone
                         VIVEK_BOT_STALE_SALE_SESSIONS full sessions without a
                         trade: a sale that is DUE is booked at the last
                         traded price and the row is marked (`stale_close`)

    info = {"price_date": the last traded bar's date (ISO, or None),
            "sessions": full sessions since it}.
    """
    if not (config.VIVEK_BOT_SALE_NEEDS_OWN_BAR and config.VIVEK_JOURNAL_SESSION.get(market)):
        return "ok", None
    if _own_bar_today(frame, today):
        return "ok", None
    last = _last_traded_bar(frame)
    quiet = _sessions_between(market, last, today) if last is not None else 0
    info = {"price_date": last.isoformat() if last else None, "sessions": quiet}
    # THE PRICE a stale sale is tested against and booked at: the close of
    # that last traded bar itself, never a later padding bar's (a halted
    # share's flat zero-volume bars can sit under a stop no trade ever hit).
    px, px_day = _close_on_or_before(frame, last)
    if px is not None:
        info["price"] = px
        info["price_date"] = px_day.isoformat()
    need = int(config.VIVEK_BOT_STALE_SALE_SESSIONS or 0)
    if last is not None and px is not None and need > 0 and quiet >= need:
        return "stale", info
    return "hold", info


def _close_on_or_before(frame, day: dt.date | None) -> tuple[float | None, dt.date | None]:
    """The newest close that is a finite number above zero on a bar dated
    `day` or earlier, with that bar's date. (None, None) when there is none."""
    if day is None:
        return None, None
    try:
        stamps = list(frame.index)
        closes = frame["Close"].tolist()
    except Exception:                                  # noqa: BLE001
        return None, None
    for i in range(len(stamps) - 1, -1, -1):
        bar = _bar_day(stamps[i])
        if bar is None or bar > day:
            continue
        px = _finite_pos(closes[i])
        if px is not None:
            return px, bar
    return None, None


def _sale_due(pos: dict, px, day: str, max_hold: int) -> bool:
    """Is a sale DUE on this open row at price `px`: its stop is hit there, or
    its time stop is due? What item 14's way out may book, and what starts
    the `sale_hold` clock. Targets and the trail are never due off an earlier
    day's price."""
    px = _finite_pos(px)
    stop = vivek_guard._finite(pos.get("stop"))
    if px is not None and stop is not None:
        if (px <= stop) if pos.get("direction") == "long" else (px >= stop):
            return True
    return bool(max_hold > 0 and not pos.get("tp1_hit")
                and (_held_days(pos, day) or 0) > max_hold)


def _sale_hold(pos: dict, market: str, day: str, today: dt.date, due: bool) -> str | None:
    """THE HOLD'S UPPER BOUND (item 14, review of 24 Dec). The hold counts
    sessions since the last TRADED bar, and a frame whose newest bar keeps
    moving but never reaches today (a feed one session behind, padding with a
    volume that does not read, no volume column) never gets there. So the
    first market day a DUE sale is held is stamped on the row, `sale_hold`
    {since, runs}; once VIVEK_BOT_STALE_SALE_SESSIONS full sessions have
    passed since `since` the way out fires whatever the volume column says.
    Returns `since` when it fires, else None. The caller removes the stamp
    when the share's own bar is seen or the sale books."""
    hold = pos.get("sale_hold")
    ok = isinstance(hold, dict) and isinstance(hold.get("since"), str)
    if ok:
        try:
            since = dt.date.fromisoformat(hold["since"])
        except ValueError:
            ok = False
    if not ok:
        if not due:
            return None
        hold, since = {"since": day, "runs": 0}, today
    runs = hold.get("runs")
    hold["runs"] = (runs if isinstance(runs, int) and runs >= 0 else 0) + 1
    pos["sale_hold"] = hold
    need = int(config.VIVEK_BOT_STALE_SALE_SESSIONS or 0)
    if need > 0 and _sessions_between(market, since, today) >= need:
        return hold["since"]
    return None


def _next_session_day(market: str, day: dt.date) -> dt.date:
    """The market's first session day AFTER `day` (weekends and the listed
    closures skipped, time_stop.no_session)."""
    d = day + dt.timedelta(days=1)
    for _ in range(30):
        if not _no_session(market, d):
            return d
        d += dt.timedelta(days=1)
    return d


def _session_over(market: str, now: dt.datetime) -> bool:
    """Is the bot's own window for `now`'s day already behind it (past the
    session close plus the feed delay, market-local)? False for crypto."""
    sess = config.VIVEK_JOURNAL_SESSION.get(market)
    if not sess:
        return False
    return now.hour * 60 + now.minute > sess[2] * 60 + sess[3] + int(
        config.VIVEK_JOURNAL_FEED_DELAY_MIN or 0)


#: The scan-row fields a pending intent keeps: what vivek_bot.decide() reads to
#: take the row again, and what the fill stamps report. Nothing else.
_INTENT_ROW_KEYS = ("symbol", "name", "sector", "dir", "grade", "grade_raw",
                    "entry_types", "price", "adv_usd", "score", "level_tf")
_INTENT_PLAN_KEYS = ("armed", "entry_trigger", "entry", "stop", "tp1", "tp2", "tp3",
                     "rr", "scale", "trigger_bar", "level", "sma_window")
_INTENT_PRICES = ("entry", "stop", "tp1", "tp2", "tp3")
#: How many finished intents the book keeps (`pending_done`, newest last).
_PENDING_DONE_KEEP = 200


def _intent_dates(it) -> tuple[dt.date | None, dt.date | None]:
    """An intent's `day` and `due` as dates. Each must be a STRING that is
    its own date's ISO form ("2024-01-03"; never 20240103, an int, or a date
    with a time): the run compares the parsed dates, and one that reads any
    other way is None, so a bad type can never raise before the save."""
    out = []
    for k in ("day", "due"):
        v = it.get(k) if isinstance(it, dict) else None
        d = None
        if isinstance(v, str):
            try:
                d = dt.date.fromisoformat(v)
            except ValueError:
                d = None
            if d is not None and d.isoformat() != v:
                d = None
        out.append(d)
    return out[0], out[1]


def _intent_problem(it, market: str) -> str | None:
    """Why this `pending` entry is not a usable intent, or None when it is.
    The ONE shape check: run_market drops what fails it (and says so), and
    --verify fails on it, so a bad entry can never sit in a saved book."""
    if not isinstance(it, dict):
        return f"not an object ({type(it).__name__})"
    sym = it.get("symbol")
    if not isinstance(sym, str) or not sym.strip():
        return "no symbol"
    if it.get("market") != market:
        return f"{sym}: market {it.get('market')!r} is not {market!r}"
    day, due = _intent_dates(it)
    if day is None or due is None:
        return (f"{sym}: 'day' / 'due' are not dates written YYYY-MM-DD "
                f"({it.get('day')!r}, {it.get('due')!r})")
    nxt = _next_session_day(market, day)
    if due != nxt:
        return (f"{sym}: due {due} is not the first session after the day it was "
                f"recorded ({day}: {nxt})")
    row = it.get("row")
    plans = row.get("plans") if isinstance(row, dict) else None
    if not isinstance(row, dict) or row.get("symbol") != sym \
            or not isinstance(plans, dict) or len(plans) != 1:
        return f"{sym}: 'row' is not one scan row with one plan"
    plan = next(iter(plans.values()))
    if not isinstance(plan, dict) or any(_finite_pos(plan.get(k)) is None for k in _INTENT_PRICES):
        return f"{sym}: the plan's entry, stop and targets are not finite prices above 0"
    return None


def _pending_problems(market: str, book: dict) -> list[str]:
    """--verify's check of the pending intents (hc4-4, item 12a): `pending` a
    list of usable intents (_intent_problem), one per symbol, none for a
    symbol the book already holds; `pending_done` a list of objects."""
    out: list[str] = []
    pend = book.get("pending")
    if pend is not None and not isinstance(pend, list):
        return [f"{market}: 'pending' is not a list"]
    seen: set[str] = set()
    held = {str(p.get("symbol") or "").upper() for p in book.get("open") or []
            if isinstance(p, dict)}
    for it in pend or []:
        why = _intent_problem(it, market)
        if why:
            out.append(f"{market}: pending intent {why}")
            continue
        sym = it["symbol"].upper()
        if sym in seen:
            out.append(f"{market}: pending intent {sym} is listed twice")
        if sym in held:
            out.append(f"{market}: pending intent {sym} is for a symbol the book already holds")
        seen.add(sym)
    done = book.get("pending_done")
    if done is not None and (not isinstance(done, list)
                             or any(not isinstance(x, dict) for x in done)):
        out.append(f"{market}: 'pending_done' is not a list of objects")
    return out


def _intent_from(row: dict, out: dict, *, market: str, day: str, due: dt.date,
                 close: float, yf: str | None, level_asof: str | None,
                 now: dt.datetime) -> dict:
    """The intent recorded for a plan the bot would have filled after the
    bell: the scan row cut down to the ONE plan the bot walked to, so decide()
    takes the same plan again at the next open and nothing else of the row can
    drift in. A deep copy through JSON: the book never shares a dict with the
    scan's rows."""
    tf = out["plan"]["timeframe"]
    plan = ((row.get("plans") or {}).get(tf)) or {}
    kept = {k: row[k] for k in _INTENT_ROW_KEYS if k in row}
    kept["plans"] = {tf: {k: plan[k] for k in _INTENT_PLAN_KEYS if k in plan}}
    it = {"symbol": out["plan"]["symbol"], "market": market, "day": day,
          "due": due.isoformat(),
          "recorded_at": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
          "close": round(float(close), 8), "yf": yf, "row": kept}
    if level_asof:
        it["level_asof"] = level_asof
    return json.loads(output.dumps(it))


def _intent_done(book: dict, it: dict, outcome: str, code: str, now: dt.datetime, **extra) -> None:
    """File a finished intent (filled, refused or lapsed) on the book's
    `pending_done`, newest last, at most _PENDING_DONE_KEEP of them. REPORT
    ONLY: nothing reads it to decide anything."""
    rec = {"symbol": it.get("symbol") if isinstance(it, dict) else None,
           "day": it.get("day") if isinstance(it, dict) else None,
           "due": it.get("due") if isinstance(it, dict) else None,
           "close": it.get("close") if isinstance(it, dict) else None,
           "outcome": outcome, "code": code,
           "at": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **extra}
    done = book.get("pending_done")
    done = done if isinstance(done, list) else []
    book["pending_done"] = (done + [rec])[-_PENDING_DONE_KEEP:]


#: {market: {"recorded", "filled", "refused", "lapsed", "waiting"}} for this
#: process's last run of the market, emptied at the start of every run. The
#: scan's bot line reads it through pending_note.
LAST_PENDING: dict[str, dict] = {}


def pending_note(market: str) -> str | None:
    """Plain ASCII words for the scan's bot line when this process's last run
    of `market` recorded, filled, refused or dropped a next-open intent, or
    still holds one, else None."""
    rec = LAST_PENDING.get(market) or {}
    parts = [f"{rec[k]} {k}" for k in ("recorded", "filled", "refused", "lapsed", "waiting")
             if rec.get(k)]
    return ("next-open buys: " + ", ".join(parts)) if parts else None


def run_market(market: str, results: list[dict], frames: dict, universe: list[dict],
               equity: float | None = None, dry_run: bool | None = None,
               now: dt.datetime | None = None, scan_at=None) -> dict:
    """Run the execution layer for ONE market and return the (updated) book.

    No-op (returns the loaded book unchanged) when VIVEK_BOT_ENABLED is False.
    When `dry_run` (defaults to VIVEK_BOT_DRY_RUN) is True it decides + logs but
    does NOT write the book — the final safety gate.

    `scan_at` is REPORT ONLY: the instant the scan that built `results` judged
    forming bars at (its payload's generated_at). Only the `level_asof` fill
    stamp reads it (_plan_asof); no decision does.
    """
    if not config.VIVEK_BOT_ENABLED:
        log.info("vivek_run [%s]: disabled (VIVEK_BOT_ENABLED=False) - no-op", market)
        return _combined_view()

    equity = config.VIVEK_BOT_ACCOUNT_EQUITY if equity is None else equity
    dry_run = config.VIVEK_BOT_DRY_RUN if dry_run is None else dry_run
    mode = config.VIVEK_BOT_MODE.get(market, "paper")
    # Phase 1–2 NEVER places a live order. A "live" mode is logged loudly and
    # treated as paper until the broker layer (Phase 3) is wired and reviewed.
    if mode == "live":
        if not (config.VIVEK_LIVE_CONFIRMED and not dry_run):
            log.warning("vivek_run [%s]: MODE=live but live execution is NOT wired "
                        "(LIVE_CONFIRMED=%s, dry_run=%s) - treating as PAPER",
                        market, config.VIVEK_LIVE_CONFIRMED, dry_run)
        mode = "paper"

    mkt = config.MARKETS[market]
    if now is None:
        now = dt.datetime.now(ZoneInfo(mkt.timezone))
    day = now.strftime("%Y-%m-%d")
    is_open = market_open(market, now)
    # A full-day exchange closure (config.MARKET_HOLIDAYS, read by market_open
    # through time_stop.no_session; owner, 2026-12-22). The scan still runs on
    # one, so say in the log why this run books nothing.
    shut_today = shut_all_day(market, now)
    if shut_today:
        log.info("vivek_run [%s]: the exchange is shut all day (%s) - nothing is "
                 "opened, closed or time-stopped on %s", market, shut_today, day)
    # The no-bar rule is judged further down, on the frames as they stand AFTER
    # the held-name refetch. This run's own note starts empty.
    LAST_NO_BAR.pop(market, None)
    LAST_PENDING.pop(market, None)
    yf_map = {u["symbol"]: u["yf"] for u in universe}
    from ..data import anchor_of, mark_age_h, venue_of  # deferred, like fetch below
    costs = costs_for(market)                         # fees + slippage R-drag (None = off)

    # A cache-reused frame's last close is a PAST price (config
    # VIVEK_BOT_MAX_MARK_AGE_H): past the limit it is not a mark, so the
    # position is unpriced this run -- for management AND for the loss guard,
    # which both read this one function. `stale_marks` names them for the log.
    max_mark_h = float(config.VIVEK_BOT_MAX_MARK_AGE_H or 0)
    stale_marks: dict[str, float] = {}
    refused_marks: dict[str, float | None] = {}      # symbol -> its last ACCEPTED mark

    def guard_price_of(sym):
        """The loss guard's price: the last accepted mark for a position whose
        print mark-sanity refused this run (None = valued at its stop, the
        guard's own fail-closed rule), else the run's price."""
        return refused_marks[sym] if sym in refused_marks else price_of(sym)

    def price_of(sym):
        t = yf_map.get(sym)
        if max_mark_h:
            age = mark_age_h(frames.get(t) if t else None, now)
            if age > max_mark_h:
                stale_marks[sym] = age
                return None
        return _current_price(frames, t)

    # CANONICAL per-market slice: this run can only ever write THIS market's
    # file (Phase 3 book layout v2) — cross-market interference is impossible.
    book = _load_market_book(market)
    book["mode"] = mode

    # Open-book symbols can fall OUT of the universe while still being live
    # positions (delisting, index-tier change, curated-list swap — MDB froze
    # exactly this way after the 2026-07-09 NASDAQ expansion: unpriceable, so
    # its stop could never fire and it squatted a slot). The caller only
    # downloads universe tickers, so fetch the stragglers directly here — a
    # handful at most, best-effort, never breaks the run.
    missing = sorted({p["symbol"] for p in book["open"]
                      if p.get("market") == market and p["symbol"] not in yf_map})

    # Held positions IN the universe whose frame is absent or only a cache
    # older than VIVEK_BOT_MAX_MARK_AGE_H (2026-10-06). Yahoo throttles the
    # ~2,000-ticker ASX download in 120-ticker batches, and a starved batch
    # starves the same names run after run: PMT went unpriced for 7 runs on
    # 2026-10-06 (its stop untested all session) while 3 of 7 recovery
    # batches came back empty. One small direct fetch of just these names
    # usually gets through; one that does not leaves them exactly as before.
    def _unfresh(sym):
        f = frames.get(yf_map[sym])
        if f is None or len(f) == 0:
            return True
        return bool(max_mark_h) and mark_age_h(f, now) > max_mark_h

    refetch = sorted({p["symbol"] for p in book["open"]
                      if p.get("market") == market and p["symbol"] in yf_map
                      and _unfresh(p["symbol"])})
    if missing or refetch:
        yf_missing = {s: s + mkt.suffix for s in missing}
        want = {**yf_missing, **{s: yf_map[s] for s in refetch}}
        try:
            # data.fetch: crypto from the same exchange klines the scan
            # used (config.CRYPTO_DATA_SOURCE), stocks from Yahoo as before.
            from ..data import fetch, held_price_kwargs
            # Held crypto must reproduce its own recorded history (a
            # day_marks anchor) or its last mark -- never priced on whichever
            # venue lists the ticker first, which can be a different token.
            held = [p for p in book["open"]
                    if p.get("market") == market and p["symbol"] in want]
            extra = fetch(market, list(want.values()), period="6mo",
                          **held_price_kwargs(held))[0]
            # Only a frame that came back replaces anything: a failed refetch
            # must not blank the cached frame the stale-mark rule reads.
            got = {t: v for t, v in extra.items() if v is not None and len(v)}
            frames = {**frames, **got}
            yf_map = {**yf_map, **yf_missing}
            if missing:
                log.info("vivek_run [%s]: %d open position(s) no longer in the "
                         "universe - fetched directly (%d priced): %s",
                         market, len(missing),
                         sum(1 for s in missing if yf_missing[s] in got),
                         ", ".join(missing))
            if refetch:
                log.info("vivek_run [%s]: %d held position(s) had no fresh frame "
                         "from the scan download - refetched directly (%d priced): %s",
                         market, len(refetch),
                         sum(1 for s in refetch if yf_map[s] in got),
                         ", ".join(refetch))
        except Exception as e:
            log.warning("vivek_run [%s]: could not fetch book symbols %s: %s",
                        market, ", ".join(missing + refetch), e)

    # NO BAR FOR THE DAY (owner, 2026-12-22: "Switch on the skip rule for stale
    # markets"). A one-off closure is in no calendar; on one, every frame's
    # newest bar is a past session's, and the run would trade at that close.
    # The whole run then behaves as on a listed closure.
    # Judged HERE, on the frames the refetch above has merged in (2026-12-22,
    # hardening). When the scan's own frames are yesterday's cache, that
    # refetch is what brings a held name's bar for today; judged before it,
    # the rule called a live session shut and the stop that bar was through
    # went unbooked. Nothing between the session gate and this line reads
    # is_open, and on a real closure the refetched frames end at the last
    # session too, so a closure skips exactly as it did.
    # Every skip is counted on the book and said out loud (_no_bar_skip).
    no_bar = _no_bar_skip(book, market, frames, now) if is_open else None
    if no_bar:
        is_open = False
        log.warning("vivek_run [%s]: no price bar dated %s in %d frame(s) - treated as "
                    "a shut market: nothing is opened, closed or time-stopped "
                    "(in-session run %d in a row with no bar for the day; the first was %s)",
                    market, day, len(frames or {}), no_bar["runs"], no_bar["first"])

    # 1) manage open positions for THIS market — mark to the observed price.
    closed_now = 0
    closed_events: list[dict] = []          # for the end-of-run alert digest
    # What this market held BEFORE the run closed anything: the fill stamps'
    # `freed_by` counts which new row took a slot a close just freed.
    open_at_start = sum(1 for p in book["open"] if p.get("market") == market)
    still_open = []
    max_hold = int(config.VIVEK_BOT_MAX_HOLD_DAYS or 0)
    for pos in book["open"]:
        if pos.get("market") != market:
            still_open.append(pos)
            continue
        price = price_of(pos["symbol"])
        # A print that is not a finite number above zero is not a price
        # (2026-12-22, hardening; `not (x > 0)`, never `x <= 0`). It used to
        # reach mark-sanity, which "accepted" a 0.0 close on the third run and
        # closed the row at 0; a NaN close became the row's mark. It is no
        # price at all: the row is UNPRICED this run, exactly like a missing
        # frame, and the loss guard (which refuses the same print itself)
        # values it at its stop. This only tightens, on a print the feed has
        # never yet sent.
        if price is not None and _finite_pos(price) is None:
            log.warning("vivek_run [%s]: %s [bad_price] the feed's last close is %r, "
                        "not a price - treated as UNPRICED, its stop is not tested "
                        "this run", market, pos["symbol"], price)
            price = None
        # The venue this mark came from (the chart draws that venue's
        # candles) -- stamped below only if the mark is ACCEPTED, so a
        # suspect print never relabels the position's source.
        src = venue_of(frames, yf_map.get(pos["symbol"])) if market == "crypto" else None
        # Auditable freeze detection: a position that can't be priced can't be
        # stopped out. Count consecutive unpriced runs on the position itself
        # so the book (and anyone reading it) SEES the freeze instead of a
        # silently stale mark.
        if price is None:
            if pos["symbol"] in stale_marks:
                log.warning("vivek_run [%s]: %s [stale_cache] only a cached frame "
                            "%.1fh old (limit %.1fh) - treated as UNPRICED, its stop "
                            "is not tested this run", market, pos["symbol"],
                            stale_marks[pos["symbol"]], max_mark_h)
            pos["unpriced_runs"] = int(pos.get("unpriced_runs") or 0) + 1
            if pos["unpriced_runs"] in (3, 10, 30):
                log.warning("vivek_run [%s]: %s has had NO price for %d "
                            "consecutive runs - stop cannot fire",
                            market, pos["symbol"], pos["unpriced_runs"])
        else:
            pos.pop("unpriced_runs", None)
        # Loss-guard day reference (2026-07-28, TOP100 #13) — BEFORE the sanity
        # guard, which overwrites last_mark. See _stamp_day_ref: the reference
        # must be the PREVIOUS run's mark or an overnight gap escapes the guard.
        _stamp_day_ref(pos, day, price)
        # Mark-sanity guard (2026-07-21, Phase 6 P1): an impossible one-interval
        # move (split / bad print) must not book fake exits into the track
        # record. None -> skip managing this run, exactly like unpriced.
        # `session_open` is what stops a closed-market scan burning the 3-run
        # challenge budget on a run that could never have managed anything.
        if price is not None:
            splits_seen = _split_count(pos)
            price = _mark_sanity(pos, price, market, session_open=is_open,
                                 frame=frames.get(yf_map.get(pos["symbol"])), day=day)
            if price is None:
                # hc4-3 (owner, 2026-12-22): the loss guard below must not
                # value the position at the print this run just refused.
                refused_marks[pos["symbol"]] = _book_mark(pos)
            elif _split_count(pos) > splits_seen:
                # The guard just restated the row into a post-split basis; the
                # fill-bar price stamps follow it. REPORT ONLY, guarded.
                try:
                    _restate_fill_stamps(pos, pos["splits"][-1].get("ratio"))
                except Exception as e:
                    _stamp_failed(market, "split restatement of the fill-bar stamps",
                                  pos.get("id"), e)
        if price is not None:
            # An ACCEPTED mark is a price the book used -- it becomes last_mark,
            # unreal_r and tomorrow's guard reference -- so it belongs in
            # MAE/MFE whether or not the session is open (REFINE200 #144).
            _excursion(pos, price)
        if price is not None and market == "crypto":
            _stamp_identity(pos, frames.get(yf_map.get(pos["symbol"])), src, anchor_of)
        if price is not None and market != "crypto":
            # A share that has stopped trading says so on its row -- REPORT
            # ONLY, before management, so a row this run closes carries it too.
            try:
                _stamp_last_trade(pos, frames.get(yf_map.get(pos["symbol"])), market, day)
            except Exception as e:
                _stamp_failed(market, "last-trade stamp", pos.get("id"), e)
        if is_open and price is not None:
            # Next-open stamp on a row filled after the bell -- REPORT ONLY,
            # BEFORE this run's management, so a row it closes carries it too.
            # A report stamp may never cost the run its book write.
            if pos.get("post_bell") and not pos.get("next_open"):
                try:
                    _stamp_next_open(pos, frames.get(yf_map.get(pos["symbol"])))
                except Exception as e:
                    _stamp_failed(market, "next-open stamp", pos.get("id"), e)
            was_open = pos.get("status") == "open"
            # A SALE NEEDS THE SHARE'S OWN BAR FOR THE DAY (hc4-4, owner,
            # 2026-12-24, item 14; every open row, whatever its cycle). With
            # none, `price` is an earlier day's close: no stop, target, trail
            # or time stop is booked off it ("hold"), unless the share has
            # gone two full sessions without a trade ("stale"): then a sale
            # that is DUE -- the stop is hit at that last traded price, or the
            # time stop is due -- is booked there and the row is marked.
            sale, quiet = _sale_gate(market, frames.get(yf_map.get(pos["symbol"])), now.date())
            # The price a sale without the day's own bar is tested against
            # and booked at: the close of the last TRADED bar (`price_date`),
            # never a later padding bar's. With the day's bar it is `price`.
            sale_px = price if sale == "ok" else (quiet or {}).get("price")
            if sale == "ok":
                pos.pop("sale_hold", None)       # its own bar is here: the clock ends
            elif sale == "hold":
                # The hold is BOUNDED: see _sale_hold.
                since = _sale_hold(pos, market, day, now.date(),
                                   _sale_due(pos, sale_px, day, max_hold))
                if since and sale_px is not None:
                    sale, quiet = "stale", dict(quiet or {}, since=since)
            if sale == "hold":
                log.info("vivek_run [%s]: %s [no_own_bar] no price bar of its own for %s "
                         "(last trade %s, %s full session(s) ago) - no sale is booked "
                         "off an earlier day's close this run", market, pos["symbol"], day,
                         (quiet or {}).get("price_date"), (quiet or {}).get("sessions"))
            elif sale == "stale":
                is_long = pos.get("direction") == "long"
                stop = vivek_guard._finite(pos.get("stop"))
                if stop is not None and (sale_px <= stop if is_long else sale_px >= stop):
                    _mark(pos, sale_px, day, costs)      # the stop, at the last traded price
            else:
                _mark(pos, price, day, costs)
            # Day-14 stamp (hc4-2 item 4) -- REPORT ONLY, before any exit below.
            _stamp_d14(pos, price, day)
            # Time stop: hasn't reached TP1 after MAX_HOLD_DAYS → it's going
            # nowhere and squatting in a scarce slot. Runners past TP1 are
            # exempt (already risk-free). Session-only, like every other fill.
            if (sale != "hold" and pos.get("status") == "open" and max_hold > 0
                    and not pos.get("tp1_hit")
                    and (_held_days(pos, day) or 0) > max_hold):
                _close_time_stop(pos, sale_px, day, costs)
                log.info("vivek_run [%s]: TIME-STOP %s - %s days without TP1, "
                         "closed @ %g (%+.2fR)", market, pos["symbol"],
                         _held_days(pos, day), sale_px, pos.get("realized_r") or 0)
            if was_open and pos.get("status") == "closed":
                if sale == "stale":
                    # The marker (item 14): this close was booked at a price
                    # from an earlier day. exit_reason stays the real one.
                    pos["stale_close"] = {k: v for k, v in (quiet or {}).items()
                                          if k != "price"}
                    log.warning("vivek_run [%s]: %s closed (%s) at its last traded price "
                                "%g of %s: %s full sessions without a trade", market,
                                pos["symbol"], pos.get("exit_reason"), sale_px,
                                (quiet or {}).get("price_date"), (quiet or {}).get("sessions"))
                pos.pop("sale_hold", None)       # the sale booked: the clock ends
                # Close-side stamps -- REPORT ONLY, on a row THIS run just
                # closed, off the frame its exit price was read from. Each
                # apart: one never costs the other, or the run its book write.
                exit_frame = frames.get(yf_map.get(pos["symbol"]))
                try:
                    _stamp_stop_bar(pos, exit_frame)
                except Exception as e:
                    _stamp_failed(market, "stop-bar stamp", pos.get("id"), e)
                try:
                    _stamp_resting_stop(pos, exit_frame)
                except Exception as e:
                    _stamp_failed(market, "resting-stop stamp", pos.get("id"), e)
        if pos.get("status") == "closed":
            book["closed"].append(pos)
            closed_events.append(pos)
            closed_now += 1
        else:
            # stamp live unrealised P&L so the book/UI/guard can read it
            if price is not None:
                ur = vivek_guard._unreal_r(pos, price)
                pos["unreal_r"] = round(ur, 3)
                pos["unreal_usd"] = round(ur * (pos.get("risk_usd", 0.0) or 0.0), 2)
                # Horizon stamp -- REPORT ONLY, AFTER management and the time
                # stop, so only a row they left open (a runner) is stamped.
                # A report stamp may never cost the run its book write.
                if is_open:
                    try:
                        _stamp_horizon(pos, price, day)
                    except Exception as e:
                        _stamp_failed(market, "horizon stamp", pos.get("id"), e)
            still_open.append(pos)
    book["open"] = still_open

    # 2) daily-loss guardrail — once the session is down ≥ the limit, stop adding
    #    risk for the rest of the day (open positions are still managed above).
    # The previous run's ping memory has to be read BEFORE the new guard dict
    # replaces it on the next line, or every scan re-announces the same breach.
    _prev_notified = ((book.get("guard") or {}).get(market) or {}).get("notified") or ""
    guard = vivek_guard.check(book, market, day, equity, guard_price_of)
    guard["notified"] = _prev_notified          # carried forward, stamped below
    book.setdefault("guard", {})[market] = guard
    if guard["breached"]:
        kind = guard.get("breach_kind") or "daily"
        blind = list(guard.get("unpriced") or [])
        if kind == "unmeasured":
            # TOP100 #15. Nothing has breached on what we can SEE; the halt is
            # because the part we could NOT see is big enough to carry a window
            # over on its own stops. The message has to say that in the subject,
            # not the body: "you are down $X" and "I cannot tell what you are
            # down" call for completely different responses from him, and the
            # second one is fixed by a price feed, not by closing anything.
            # The figure is the day's, unless only the week's worst case is over.
            hit_usd, hit_lim = guard["worst_session_usd"], guard["limit_usd"]
            if not (hit_lim > 0 and hit_usd <= -hit_lim):
                hit_usd, hit_lim = guard["worst_week_usd"], guard["week_limit_usd"]
            subject = (f"VIVEK loss guard [{market}] — UNMEASURED, halting on the "
                       f"worst case (${hit_usd:.2f})")
            body = (
                f"{len(blind)} open position(s) could not be priced this run, so "
                f"the loss guard cannot rule out a breach and has failed CLOSED. "
                f"Unpriced: {', '.join(blind) or '?'}.\n"
                f"Measured P&L today ${guard['session_usd']:.2f} vs limit "
                f"-${guard['limit_usd']:.2f}; worst case if every unpriced name "
                f"gapped to its own stop ${guard['worst_session_usd']:.2f} today / "
                f"${guard['worst_week_usd']:.2f} this week (weekly limit "
                f"-${guard['week_limit_usd']:.2f}).\n"
                f"New entries are halted for {day}. Open positions are still "
                f"managed — but a position with no price cannot be stopped out, "
                f"so check these names yourself. "
                f"{'DRY RUN.' if dry_run else 'Paper book.'}")
        else:
            hit_usd = guard["session_usd"] if kind == "daily" else guard.get("week_usd", 0.0)
            hit_lim = guard["limit_usd"] if kind == "daily" else guard.get("week_limit_usd", 0.0)
            subject = f"VIVEK {kind}-loss guard [{market}] — P&L ${hit_usd:.2f}"
            body = (f"Limit -${hit_lim:.2f}. New entries halted for {day}. "
                    f"{'DRY RUN.' if dry_run else 'Paper book — managing open positions only.'}")
            if blind:
                body += (f" NOTE: {len(blind)} position(s) unpriced this run "
                         f"({', '.join(blind)}) — the real number may be worse.")
        log.warning("vivek_run [%s]: %s-LOSS GUARD - P&L $%.2f <= -$%.2f "
                    "- halting new entries for %s",
                    market, kind.upper(), hit_usd, hit_lim, day)
        # ROUTED, and deduped in the BOOK (2026-07-28). Three things were wrong
        # with the old `alert_dispatch.send` call here:
        #   1. it skipped the router, so a CRITICAL guard breach arrived with no
        #      severity, no channel policy and the generic fallback emoji;
        #   2. nothing deduped it, so a breached crypto guard — 48 scans a day,
        #      24/7 — would have fired 48 identical CRITICALs down every channel;
        #   3. the router's own rate limit could not have fixed (2), because it
        #      is keyed per EVENT TYPE and scan.yml runs the markets sequentially
        #      in ONE job: any nonzero limit silently swallows the second
        #      market's breach, which is the message you cannot afford to lose.
        # So the dedupe lives where scan_health's does — in the file the same
        # run commits — keyed by day AND kind AND (by construction, since the
        # per-market book files are canonical) market. The stamp is written only
        # after a channel accepts, so a failed send retries on the next scan.
        _stamp = f"{day}:{kind}"
        if _prev_notified == _stamp:
            log.info("vivek_run [%s]: guard breach already announced for %s",
                     market, _stamp)
        else:
            try:
                from .alert_router import smart_send as _smart
                if _smart("vivek_guard", subject, body):
                    guard["notified"] = _stamp
            except Exception as e:
                log.warning("could not send guard alert: %s", e)

    # 3) decide NEW entries against the CURRENT book (caps/short-bias across runs).
    # Sector rides along so decide() can enforce the per-sector correlation cap;
    # ADV is stamped on the rows for the liquidity gates; recently-stopped
    # symbols are handed over for the re-entry cooldown.
    _enrich_adv(results, frames, yf_map, market, now=now)
    # Sector merge (2026-07-28, owner-authorised — REFINEMENTS #38). The
    # per-sector cap exempts rows with no sector, so NASDAQ had no
    # correlation control whatsoever: its universe file ships no sector column.
    # data/sector_map.json already covered every scanned NASDAQ row; nothing
    # merged it in. Best-effort by design — a failure here leaves rows exactly
    # as they were and decide() then logs its own loud "the cap cannot bind"
    # warning, so this can never fail a scan.
    #
    # The SAME merge is applied to the open book, which back-fills positions
    # opened before this existed (18 of the 23 rows carried sector:'') so the
    # cap counts what is actually held, not just what is being added today.
    sector_merge_ok = True               # COUNTING ONLY: bot_rules.json `fail_open`
    try:
        from .. import sectorcache
        cache = sectorcache.load_cache()
        filled_rows = sectorcache.enrich_rows(results, market, cache)
        # Back-fill the OPEN BOOK from two sources, this scan's own rows FIRST:
        # ASX ships GICS sectors on the universe rows themselves and so never
        # lands in the Yahoo-sourced cache at all (0 asx keys in it today) —
        # cache-only back-fill would leave every legacy ASX position exempt
        # from the cap it should be occupying. `held` is a new list of the SAME
        # dicts, so filling them mutates book["open"] in place, which is what
        # persists the back-fill when the book is written back.
        held = [p for p in book["open"] if p.get("market") == market]
        from_scan = {str(r.get("symbol") or "").upper(): str(r.get("sector") or "").strip()
                     for r in results if str(r.get("sector") or "").strip()}
        filled_book = 0
        for pos in held:
            if str(pos.get("sector") or "").strip():
                continue
            sec = from_scan.get(str(pos.get("symbol") or "").upper())
            if sec:
                pos["sector"] = sec
                filled_book += 1
        # ...then this market's UNIVERSE file, which is the canonical taxonomy
        # (#112) and the only source with full coverage: today it carries a
        # sector for 2,212 of 2,212 ASX names, while a scan lists only the ~336
        # that produced a setup. A holding that has dropped out of the scan is
        # exactly the row the cap most needs to see — it occupies a slot and,
        # blank, is exempt from the cap it should be filling. Without this the
        # back-fill reached only names still setting up, which is why three ASX
        # positions (BGA/FPH/AIA) sat sector-less through every scan.
        from_universe = {str(u.get("symbol") or "").upper():
                         str(u.get("sector") or "").strip()
                         for u in (universe or [])
                         if str(u.get("sector") or "").strip()}
        if from_universe:
            for pos in held:
                if str(pos.get("sector") or "").strip():
                    continue
                sec = from_universe.get(str(pos.get("symbol") or "").upper())
                if sec:
                    pos["sector"] = sec
                    filled_book += 1
        # ...then the cache, for holdings neither the scan nor the universe
        # lists (NASDAQ ships no sector column, so this is its only source).
        filled_book += sectorcache.enrich_rows(held, market, cache)
        if filled_rows or filled_book:
            log.info("vivek_run [%s]: sector map filled %d scan rows and "
                     "back-filled %d open positions", market, filled_rows, filled_book)
        # Taxonomy divergence is REPORTED, never rewritten (2026-07-28) — see
        # sectorcache.diverging. Blank-filling above is unaffected: that fills
        # nothing-shaped holes, this would overwrite an answer, and overwriting
        # changes which trades get taken (owner's call, REFINEMENTS #112).
        odd = sectorcache.diverging(held, results)
        if odd:
            log.warning("vivek_run [%s]: %d held position(s) carry a sector this "
                        "market's universe disagrees with, so the per-sector cap "
                        "counts them as separate buckets: %s (REFINEMENTS #112)",
                        market, len(odd), ", ".join(odd))
        # The per-sector cap is per-MARKET; the position and notional ceilings
        # are global. So a real sector can sit at the per-market cap (6 since
        # 2026-09-27) in every market at once and every check still passes.
        # Reported, never enforced — closing the gap changes which trades get
        # taken (owner's call, REFINEMENTS #113).
        heavy = sectorcache.global_sector_load(
            book["open"], int(config.VIVEK_BOT_MAX_PER_SECTOR or 0))
        if heavy:
            log.warning("vivek_run [%s]: %d sector(s) exceed the %d-per-sector cap "
                        "once ALL markets are counted together (the cap is enforced "
                        "per market): %s (REFINEMENTS #113)",
                        market, len(heavy),
                        int(config.VIVEK_BOT_MAX_PER_SECTOR or 0),
                        ", ".join(heavy))
    except Exception as e:                                       # noqa: BLE001
        sector_merge_ok = False
        # ASCII like every scanner log line: the error text is a library's.
        why = f"{type(e).__name__}: {e}".encode("ascii", "backslashreplace").decode("ascii")
        log.warning("vivek_run [%s]: sector merge skipped (%s) - the per-sector "
                    "cap will only bind on rows that already carry one", market, why)
    # NOTIONAL RIDES ALONG TOO (2026-07-28). decide() seeds `open_notional` from
    # this projection, so omitting the field made the $150,000 ceiling count
    # every market's exposure EXCEPT the one it was deciding for — an effective
    # ceiling of $150,000 plus whatever this market already held. Latent while
    # every position is the same size and the slot cap binds first at exactly
    # $150,000 (30 x $5,000, then 60 x $2,500 from 2026-09-27), but it is a risk
    # cap reading a number it believes is complete -- and it is NOT latent across
    # a size cut, when old-size rows can fill the $150,000 with slots to spare.
    # `direction` is READ, not required (2026-07-28, TOP100 #22). It used to be
    # `p["direction"]`, so one row missing the key raised KeyError here and took
    # the WHOLE market run with it — including the mark refresh and the stop
    # checks on every other position, which is a worse failure than the caps
    # miscounting. decide() classifies an unreadable direction as neither side,
    # counts the slot it is really holding, and says so loudly.
    open_book = _open_book_view(book, market)
    # Global ceiling across every market (owner, 2026-07-28): the book may hold
    # VIVEK_BOT_MAX_OPEN_TOTAL positions distributed however the setups fall,
    # instead of a fixed slice per market. decide() sees one market, so the
    # cross-market count is supplied here; None = a sibling book is unreadable
    # and decide() will then take nothing.
    gate: dict = {}
    max_total = int(config.VIVEK_BOT_MAX_OPEN_TOTAL or 0)
    max_notional = float(config.VIVEK_BOT_MAX_PORTFOLIO_NOTIONAL or 0)
    if max_total or max_notional:
        # ONE read of the sibling books feeds BOTH ceilings, so the count and
        # the notional can never disagree about what is open elsewhere.
        seen = _book_elsewhere(market)
        if max_total:
            gate["max_open_total"] = max_total
            gate["open_elsewhere"] = None if seen is None else seen["count"]
        if max_notional:
            gate["max_portfolio_notional"] = max_notional
            gate["notional_elsewhere"] = None if seen is None else seen["notional"]
    # W3-ONLY LEVEL GATE (owner-signed 2026-08-02, cycle "w3-1"). Filters the
    # CANDIDATE rows decide() may consider down to the levels in
    # VIVEK_BOT_LEVEL_TF_ALLOW - the only cohort that passed all three
    # pre-registered confirmation samples. Deliberately OUTSIDE the ringfenced
    # vivek_bot.py: decide() and every skip/cap/guard inside it are untouched;
    # this narrows what it is shown, exactly like VIVEK_BOT_EXCLUDE_FUNDS
    # narrows by instrument type. FAIL-CLOSED: a row with no readable level_tf
    # is dropped and counted - an unlabelled level is precisely the row the
    # evidence cannot vouch for. Held positions, exits, time-stops and guards
    # never pass through here (they run in steps 1-2 above off the book).
    scanned = results
    results, level_gate_skipped = _apply_level_gate(results)
    if level_gate_skipped:
        log.info("vivek_run [%s]: level gate (%s) dropped %d candidate row(s) "
                 "before decide()", market,
                 "/".join(config.VIVEK_BOT_LEVEL_TF_ALLOW or ()),
                 level_gate_skipped)
    cooldown = _cooldown_symbols(book, market, day)
    added = 0
    earnings_gate = (market in (config.VIVEK_BOT_EARNINGS_MARKETS or ()))
    earnings_buffer = int(config.VIVEK_BOT_EARNINGS_BUFFER_DAYS or 0)
    opened_events: list[dict] = []          # for the end-of-run alert digest
    fill_codes: dict[str, str] = {}      # why a plan was refused at the fill (report only)
    has_session = bool(config.VIVEK_JOURNAL_SESSION.get(market))

    # 3b) THE NEXT-OPEN INTENTS (hc4-4, owner, 2026-12-24, item 12a). A plan the
    # bot would have filled after the bell was not filled: it was recorded on
    # this market's book (`pending`). Here, BEFORE today's rows are decided:
    #   * an intent whose session has passed (or that does not read) is dropped
    #     and filed, on ANY run, in session or not;
    #   * on its due day it is DECIDED ONCE, by the first in-session run with
    #     the regular session open that has the share's own bar for the day,
    #     fetched this run. Before that run (no bar of its own yet, only a
    #     cached frame) it waits. On that run it FILLS at that bar's open or
    #     it ENDS: a halted book (loss guard), vivek_bot.decide() against the
    #     book as it stands NOW (caps, sector, company, cooldown: an intent
    #     reserved nothing, and it does not wait for room), the earnings
    #     buffer, then _ticket_to_position at the open (the stop cap,
    #     don't-chase, the R:R re-check; an open at or under the stop is
    #     refused there). The open is the price of ONE moment: a later run
    #     could not get it, so nothing is carried to one;
    #   * with the regular session shut (after the bell) it never fills: it
    #     lapses when the bot's window ends.
    # A symbol whose intent ended on its due day without a fill is not decided
    # afresh for the rest of that market day (`ended_today`), on this run or a
    # later one: its buy was the intent's, at the open, or nothing.
    pending_tally = {"recorded": 0, "filled": 0, "refused": 0, "lapsed": 0}
    pending: list[dict] = []
    today_d = now.date()
    ended_today: dict[str, str] = {}     # SYMBOL -> the code its intent ended on
    for rec in (book.get("pending_done") if isinstance(book.get("pending_done"), list) else []):
        if (isinstance(rec, dict) and rec.get("due") == day and rec.get("outcome") != "filled"
                and isinstance(rec.get("symbol"), str)):
            code = str(rec.get("code") or "open_refused")
            ended_today[rec["symbol"].upper()] = "open_refused" if code == "bad_intent" else code

    def _end_intent(it, outcome, code, **extra):
        _intent_done(book, it, outcome, code, now, **extra)
        if it in pending:
            pending.remove(it)
        pending_tally[outcome] += 1
        if isinstance(it, dict) and isinstance(it.get("symbol"), str):
            # `bad_intent` is the book's word, not one of the deck's: on
            # screen an intent that did not read is one refused at its open.
            shown = "open_refused" if code == "bad_intent" else code
            # (an intent that did not read blocks the name on this run
            # whatever its dates say: nothing about it can be trusted)
            if it.get("due") == day or code == "bad_intent":
                ended_today[it["symbol"].upper()] = shown
            if is_open:
                fill_codes[it["symbol"].upper()] = shown

    due_now: list[dict] = []
    for it in (book.get("pending") if isinstance(book.get("pending"), list) else []):
        why = _intent_problem(it, market)
        if why:
            log.warning("vivek_run [%s]: pending intent dropped, it does not read (%s)",
                        market, why.encode("ascii", "backslashreplace").decode("ascii"))
            _end_intent(it, "refused", "bad_intent")
            continue
        _, due_d = _intent_dates(it)             # dates, never strings, are compared
        if today_d > due_d or (today_d == due_d and _session_over(market, now)):
            log.info("vivek_run [%s]: pending intent %s (recorded %s) LAPSED - not filled "
                     "in its session of %s", market, it["symbol"], it["day"], it["due"])
            _end_intent(it, "lapsed", "intent_lapsed")
            continue
        pending.append(it)
        if today_d == due_d:
            due_now.append(it)
    intent_fills: list[dict] = []
    intent_meta: dict[str, dict] = {}    # filled row id -> {yf, level_asof} (stamps only)
    intent_rows: list[dict] = []
    intent_decisions: list[dict] = []
    if due_now and is_open and not (has_session and _post_bell(market, now)):
        min_stop = float(config.VIVEK_BOT_MIN_STOP_PCT or 0)
        for it in due_now:
            sym = it["symbol"]
            key = sym.upper()
            # FIRST: is this the run that decides it? Only one with the
            # share's own bar for the day, fetched this run.
            t = it.get("yf") or yf_map.get(sym)
            frame = frames.get(t) if t else None
            if max_mark_h and mark_age_h(frame, now) > 0:
                fill_codes[key] = "stale_cache"      # only a cached frame: it waits
                continue
            bar = _bar_stamp(frame, -1) if _last_bar_date(frame) == today_d else None
            if bar is None:
                fill_codes[key] = "no_own_bar"       # no bar of its own for the day yet: it waits
                continue
            # From here it fills or it ends, on this run.
            if guard["breached"]:
                log.info("vivek_run [%s]: pending intent %s REFUSED at its open [loss_guard] "
                         "new entries are halted", market, sym)
                _end_intent(it, "refused", "loss_guard", open=bar["open"])
                continue
            # One decide() an intent, in the order they were recorded, each
            # against the book as the one before it left it.
            intent_rows.append(it["row"])
            d_i = vivek_bot.decide([it["row"]], equity, market=market,
                                   open_book=_open_book_view(book, market),
                                   cooldown_syms=cooldown, **gate)
            intent_decisions.append(d_i)
            if not d_i["plans"]:
                code = str(((d_i["skipped"] or [{}])[0]).get("code") or "skip")
                log.info("vivek_run [%s]: pending intent %s REFUSED at its open [%s]",
                         market, sym, code)
                _end_intent(it, "refused", code, open=bar["open"])
                continue
            out = d_i["plans"][0]
            if earnings_gate and _earnings_within(t, earnings_buffer, today=today_d,
                                                  cache=_EARNINGS_CACHE):
                log.info("vivek_run [%s]: pending intent %s REFUSED at its open [earnings] "
                         "reports within %dd", market, sym, earnings_buffer)
                _end_intent(it, "refused", "earnings", open=bar["open"])
                continue
            walked = next(iter(it["row"]["plans"].values()))
            pos = _ticket_to_position(out, bar["open"], market, day,
                                      level_tf=it["row"].get("level_tf"),
                                      trigger_bar=walked.get("trigger_bar"))
            # The stop's FLOOR is read again from the open too (the cap is
            # inside _ticket_to_position): under it the name is glued to its
            # level and the fixed notional buys a position that cannot move.
            if pos is not None and min_stop > 0 and (
                    abs(pos["entry"] - float(out["plan"]["stop"])) / pos["entry"] * 100.0 < min_stop):
                log.info("SKIP  %-8s [stop_too_tight] stop under %g%% from the open %g",
                         sym, min_stop, pos["entry"])
                pos = None
            if pos is None or any(p["symbol"] == sym and p.get("market") == market
                                  for p in book["open"]):
                log.info("vivek_run [%s]: pending intent %s REFUSED at its open %g "
                         "[open_refused]", market, sym, bar["open"])
                _end_intent(it, "refused", "open_refused", open=bar["open"])
                continue
            # REPORT ONLY: what the fill was carried over from.
            pos["intent"] = {"day": it["day"], "close": it.get("close"),
                             "recorded_at": it.get("recorded_at")}
            book["open"].append(pos)
            opened_events.append(pos)
            intent_fills.append(pos)
            intent_meta[str(pos.get("id"))] = {"yf": t, "level_asof": it.get("level_asof")}
            added += 1
            _intent_done(book, it, "filled", "OK", now, open=bar["open"], id=pos.get("id"))
            pending.remove(it)
            pending_tally["filled"] += 1
            log.info("vivek_run [%s]: pending intent %s (recorded %s after the bell at %s) "
                     "FILLED at the open %g of %s", market, sym, it["day"], it.get("close"),
                     bar["open"], day)
    # A symbol with a live intent, or one whose intent ended today without a
    # fill, is not decided afresh: its rows never reach decide() below, so it
    # takes no slot from another row and cannot be bought at the current price.
    pending_syms = {it["symbol"].upper() for it in pending}
    for it in pending:
        fill_codes.setdefault(it["symbol"].upper(), "post_bell")
    all_results = results
    results = [r for r in (results or [])
               if str(r.get("symbol") or "").upper() not in pending_syms
               and str(r.get("symbol") or "").upper() not in ended_today]
    if is_open:
        for key, code in ended_today.items():
            fill_codes.setdefault(key, code)

    open_book = _open_book_view(book, market)
    decision = vivek_bot.decide(results, equity, market=market, open_book=open_book,
                                cooldown_syms=cooldown, **gate)
    asked = results                      # the rows behind `decision` (_record_skips)

    # 4) fill new entries at the current intraday price (session only, guard clear).
    # symbol → level_tf from this scan's rows (audit stamp on new tickets).
    level_tf_by_sym = {
        str(r.get("symbol") or "").upper(): r.get("level_tf")
        for r in (results or []) if r.get("symbol")
    }
    # symbol -> its scan row, for the trigger bar of the plan the bot walked
    # to (row["plans"][ticket timeframe]) -- NEXT100 #2, audit only.
    row_by_sym = {str(r.get("symbol") or "").upper(): r
                  for r in (results or []) if r.get("symbol")}
    decisions = [decision]               # every decide() pass, for the rank stamp
    # 12a: a stock fill with the regular session already shut is not booked.
    # 13: a stock fill needs the name's own bar for the day.
    defer = bool(config.VIVEK_BOT_POST_BELL_NEXT_OPEN and has_session
                 and _post_bell(market, now))
    needs_own_bar = bool(config.VIVEK_BOT_FILL_NEEDS_OWN_BAR and has_session)
    recorded_now: list[dict] = []        # intents this run recorded
    if is_open and not guard["breached"]:
        plans = decision["plans"]
        refused: set[str] = set()        # skipped at the fill this run
        refills = 0
        max_refills = int(config.VIVEK_BOT_REFILL_PASSES or 0)
        while True:
            skipped_now: set[str] = set()
            for out in plans:
                sym = out["plan"]["symbol"]
                if str(sym).upper() in pending_syms:
                    continue                 # its buy is a pending intent's (3b above)
                # A FILL needs a price fetched THIS run (VIVEK_BOT_MAX_MARK_AGE_H):
                # skipping is re-tried next run; a fill off a cached frame books a
                # price nobody traded at.
                if max_mark_h and mark_age_h(frames.get(yf_map.get(sym)), now) > 0:
                    log.info("SKIP  %-8s [stale_cache] only a cached frame this run - "
                             "no fill off a past price", sym)
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "stale_cache"
                    continue
                price = _current_price(frames, yf_map.get(sym))
                if price is None:
                    log.info("SKIP  %-8s [no_price] no live price this run", sym)
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "no_price"
                    continue
                # THE SHARE'S OWN BAR (hc4-4, owner, 2026-12-24, item 13). The
                # no-bar rule above is all-or-nothing: with a bar for ANY name
                # the session is open, and a name that has not traded yet was
                # filled at an earlier day's close (LFG, 26 Nov: 3.17 on a day
                # it never traded under 3.22). Now each buy needs its own
                # frame to hold a bar dated today; the next run tries again.
                if needs_own_bar and not _own_bar_today(frames.get(yf_map.get(sym)), now.date()):
                    log.info("SKIP  %-8s [no_own_bar] no price bar of its own for %s - "
                             "no fill off an earlier day's close", sym, day)
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "no_own_bar"
                    continue
                # Earnings gap-avoidance (best-effort, fail-open) — only for the
                # handful of names actually being filled, never the universe.
                if earnings_gate and _earnings_within(yf_map.get(sym), earnings_buffer,
                                                      today=now.date(), cache=_EARNINGS_CACHE):
                    log.info("SKIP  %-8s [earnings] reports within %dd - gap risk",
                             sym, earnings_buffer)
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "earnings"
                    continue
                walked = (((row_by_sym.get(str(sym or "").upper()) or {}).get("plans")
                           or {}).get(out["plan"].get("timeframe")) or {})
                pos = _ticket_to_position(
                    out, price, market, day,
                    level_tf=level_tf_by_sym.get(str(sym or "").upper()),
                    trigger_bar=walked.get("trigger_bar"),
                )
                if pos is None:                              # don't chase / wide at fill
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "refused_at_fill"
                    continue
                if market == "crypto":
                    _stamp_identity(pos, frames.get(yf_map.get(sym)),
                                    venue_of(frames, yf_map.get(sym)), anchor_of)
                # guard against a duplicate already in the persistent book
                if any(p["symbol"] == sym and p.get("market") == market for p in book["open"]):
                    skipped_now.add(str(sym).upper())
                    continue
                if defer:
                    # AFTER THE BELL (hc4-4, owner, 2026-12-24, item 12a): this
                    # price is the day's close and no order sent now could get
                    # it. The plan passed every gate a fill passes, so the
                    # INTENT is recorded and the buy is priced at the next
                    # session's open (3b above), where every gate is read
                    # again. Not added to skipped_now: within this run it keeps
                    # the place decide() gave it, so no refill is spent on it.
                    srow = row_by_sym.get(str(sym or "").upper()) or {}
                    try:
                        asof = _plan_asof(market, frames.get(yf_map.get(sym)),
                                          _scan_clock(market, scan_at, now))
                    except Exception:                    # noqa: BLE001 (a report stamp)
                        asof = None
                    it = _intent_from(srow, out, market=market, day=day,
                                      due=_next_session_day(market, now.date()),
                                      close=price, yf=yf_map.get(sym), level_asof=asof, now=now)
                    why = _intent_problem(it, market)
                    if why:                              # never save what --verify would refuse
                        log.warning("vivek_run [%s]: no intent recorded for %s (%s)", market,
                                    sym, why.encode("ascii", "backslashreplace").decode("ascii"))
                        skipped_now.add(str(sym).upper())
                        fill_codes[str(sym).upper()] = "refused_at_fill"
                        continue
                    pending.append(it)
                    recorded_now.append(it)
                    pending_syms.add(str(sym).upper())
                    pending_tally["recorded"] += 1
                    fill_codes[str(sym).upper()] = "post_bell"
                    log.info("vivek_run [%s]: AFTER THE BELL - %s not filled at the close %g; "
                             "intent recorded for the open of %s", market, sym, price, it["due"])
                    continue
                book["open"].append(pos)
                opened_events.append(pos)
                added += 1
            # CAPACITY RELEASE (REFINE200 #6). decide() counted every plan it
            # returned against the slot, notional and sector caps; a plan the
            # fill then refused (stale frame, no price, earnings, don't-chase,
            # stop wider than the cap at the fill) left its capacity reserved
            # for nothing, so the next-ranked eligible row waited a whole run
            # for a slot that was free. Ask decide() again over the rows it has
            # not refused this run, against the book AS FILLED: same rows, same
            # order, same caps -- the refused names simply sit out until the
            # next run. Only when a cap actually turned a row away (otherwise
            # every eligible row was already planned) and at most
            # VIVEK_BOT_REFILL_PASSES times.
            if not skipped_now or refills >= max_refills:
                break
            capped = set(decision["summary"]["skip_reasons"]) & _CAPACITY_SKIPS
            if not capped:
                break
            refused |= skipped_now
            refills += 1
            log.info("vivek_run [%s]: refill %d - %d plan(s) refused at the fill (%s) "
                     "freed capacity a cap had refused (%s); re-deciding",
                     market, refills, len(skipped_now), ", ".join(sorted(skipped_now)),
                     ", ".join(sorted(capped)))
            asked = [r for r in results if str(r.get("symbol") or "").upper() not in refused]
            # An intent recorded THIS run keeps, for this run only, the place
            # decide() gave it: the re-decide sees it as held (its own row
            # comes back dup_symbol, and stays `post_bell` on the record).
            held_view = _open_book_view(book, market) + [
                {"symbol": it["symbol"], "direction": "long",
                 "sector": it["row"].get("sector", ""),
                 "notional": float(config.VIVEK_BOT_POSITION_NOTIONAL or 0),
                 "name": it["row"].get("name", "")} for it in recorded_now]
            decision = vivek_bot.decide(
                asked, equity, market=market, open_book=held_view,
                cooldown_syms=cooldown, **gate)
            decisions.append(decision)
            plans = decision["plans"]

    # The book keeps its intents (top level, like `no_bar`; never a row, never
    # in the combined view). No key at all when there is none.
    if pending:
        book["pending"] = pending
    else:
        book.pop("pending", None)
    if any(pending_tally.values()) or pending:
        LAST_PENDING[market] = {**pending_tally, "waiting": len(pending) - len(recorded_now)}

    new_fills = [p for p in opened_events if not any(p is q for q in intent_fills)]
    # Stamped apart: an intent's fill is stamped off the row it was recorded
    # with, a fill of this scan off this scan's row.
    for group, g_rows, g_dec, g_start in (
            (intent_fills, intent_rows, intent_decisions, open_at_start),
            (new_fills, results, decisions, open_at_start + len(intent_fills))):
        if not group:
            continue
        g_yf = yf_map if group is new_fills else {
            **yf_map, **{p["symbol"]: intent_meta[str(p.get("id"))]["yf"] for p in group}}
        try:                     # REPORT ONLY: a stamp may never cost a fill its record
            _stamp_fills(group, market=market, rows=g_rows, decisions=g_dec,
                         closed_now=closed_events, open_at_start=g_start,
                         open_elsewhere=gate.get("open_elsewhere") if max_total else 0,
                         now=now, earnings_on=earnings_gate and earnings_buffer > 0,
                         yf_map=g_yf)
        except Exception as e:
            _stamp_failed(market, "fill stamps", ",".join(
                str(p.get("id")) for p in group), e)
        try:                     # REPORT ONLY, and apart: one set never costs the other
            _stamp_fill_bars(group, market=market, rows=g_rows, frames=frames,
                             yf_map=g_yf, now=now, scan_at=scan_at)
        except Exception as e:
            _stamp_failed(market, "fill-bar stamps", ",".join(
                str(p.get("id")) for p in group), e)
    for pos in intent_fills:
        # An intent's fill was priced at an open, never after the bell, and its
        # plan was built on the bars of the day it was recorded.
        pos.pop("post_bell", None)
        pos.pop("level_asof", None)
        asof = (intent_meta.get(str(pos.get("id"))) or {}).get("level_asof")
        if asof:
            pos["level_asof"] = asof

    if is_open:
        try:                     # REPORT ONLY too: it may never cost the save below
            kept = {id(r) for r in all_results}      # the level gate's own cut only
            _record_skips(market, decision, fill_codes, bool(guard["breached"]), now,
                          rows=asked, gated=[r for r in scanned or [] if id(r) not in kept])
        except Exception as e:
            _stamp_failed(market, "not-taken record", "this run", e)
    if is_open and not dry_run:
        # COUNTING ONLY (finding #121): the fills this run really booked past
        # a gate that could not be answered. A dry run books none, so it
        # leaves the last real run's record standing.
        try:
            _record_fail_open(market, opened_events, now, rows=[*results, *intent_rows],
                              yf_map=yf_map,
                              earnings_on=earnings_gate and earnings_buffer > 0,
                              sector_merge_ok=sector_merge_ok)
        except Exception as e:
            _stamp_failed(market, "fail-open count", "this run", e)

    book_open = sum(1 for p in book["open"] if p.get("market") == market)
    book_short = sum(1 for p in book["open"]
                     if p.get("market") == market and p.get("direction") == "short")

    # Book-level snapshot for the UI/header: total open + live unrealised P&L.
    book["summary"] = _summary_of(book, day)

    if dry_run:
        log.info("vivek_run [%s]: DRY-RUN | %s | would add %d, close %d "
                 "(book unchanged: %d open, %d short) | decision: %s",
                 market, "OPEN" if is_open else "closed-session", added, closed_now,
                 book_open, book_short, decision["summary"]["skip_reasons"] or "none")
        # Combined view with THIS market's in-memory (unsaved) slice overlaid.
        return _combined_view(override={market: book})

    _save_market_book(market, book)
    log.info("vivek_run [%s]: %s | %s | +%d new, %d closed (%d open, %d short)",
             market, mode.upper(), "OPEN" if is_open else "closed-session",
             added, closed_now, book_open, book_short)
    trades = _trade_lines(opened_events, closed_events)
    for line in trades:
        log.info("vivek_run [%s]: %s", market, line)

    _notify_reviews(market, opened_events)
    # Not on a weekend or a day the exchange is shut all day (owner, 2026-12-22):
    # a ping there asks for a call nobody can act on and spends the repeat.
    # Gated on the DAY, never on is_open: the 16:40 closing scan is outside the
    # bot's window and must still ping.
    if not _no_session(market, dt.date.fromisoformat(str(day)[:10])):
        _stale_probe(market, book, day)

    # Trade-event digest through the shared alert dispatcher. OFF by default:
    # the scan workflow exports SMTP creds and alert_dispatch fires every
    # configured channel, so this would EMAIL each bot trade event. Flip
    # VIVEK_BOT_NOTIFY_TRADES in config when pushes are wanted.
    if config.VIVEK_BOT_NOTIFY_TRADES and trades:
        try:
            from .alert_dispatch import send as _alert
            _alert("order_placed",
                   f"VIVEK bot [{market}]: {len(opened_events)} opened, {len(closed_events)} closed",
                   "\n".join(trades))
        except Exception as e:                            # alerts must never break a run
            log.warning("could not send trade-event alert: %s", e)
    # Return the cross-market combined view (same shape callers always saw).
    return _combined_view()


# ── CLI: dry-run smoke test from the latest scan JSON ─────────────────────────

def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="VIVEK execution/runner layer (paper book)")
    parser.add_argument("--market", action="append", choices=[*config.MARKETS, "all"],
                        help="market(s) to run; default = all")
    parser.add_argument("--dry-run", action="store_true",
                        help="force dry-run (decide + log only, never write the book)")
    parser.add_argument("--live", action="store_true",
                        help="force-write the paper book (overrides VIVEK_BOT_DRY_RUN); "
                             "still PAPER only — never a real order")
    # Manual close of ONE bot-book position (review C4). Used by the
    # close_position.yml workflow with journal_type=bot.
    parser.add_argument("--close", metavar="SYMBOL",
                        help="close one open bot-book position and exit")
    parser.add_argument("--price", type=float, help="exit price for --close")
    parser.add_argument("--direction", choices=["long", "short"],
                        help="disambiguate --close when both sides exist")
    parser.add_argument("--day", help="exit date YYYY-MM-DD for --close (default: today)")
    parser.add_argument("--close-batch", action="store_true",
                        help="close MANY positions in one process: reads a JSON "
                             "array of {symbol, market, direction?, price, day?} "
                             "from the VIVEK_CLOSE_BATCH env var. One checkout, "
                             "one commit, one deploy for the lot.")
    parser.add_argument("--rebuild-combined", action="store_true",
                        help="regenerate the derived combined book from the "
                             "canonical per-market files and exit")
    parser.add_argument("--verify", action="store_true",
                        help="read-only integrity audit of the book files; "
                             "exit 1 (and list problems) if anything is wrong")
    parser.add_argument("--no-head", action="store_true",
                        help="with --verify: skip the append-only check vs git HEAD "
                             "(a RESTORE check only - a snapshot predates every row "
                             "opened or closed since; never used by a workflow)")
    args = parser.parse_args()
    if args.no_head and not args.verify:
        parser.error("--no-head only goes with --verify")

    if args.verify:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        problems = verify_books(head=not args.no_head)
        if problems:
            for pr in problems:
                print(f"BOOK VERIFY FAIL: {pr}")
            raise SystemExit(1)
        v = _combined_view()
        n_files = sum(1 for m in config.MARKETS if _market_book_file(m).exists())
        print(f"book verify OK - {n_files} market file(s), "
              f"{len(v['open'])} open / {len(v['closed'])} closed combined"
              + (" (--no-head: append-only vs HEAD NOT checked)" if args.no_head else ""))
        return

    if args.rebuild_combined:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        _write_combined()
        v = _combined_view()
        print(f"combined view rebuilt: {len(v['open'])} open, {len(v['closed'])} closed")
        return

    if args.close_batch:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        raw = os.environ.get("VIVEK_CLOSE_BATCH", "")
        try:
            entries = json.loads(raw)
            assert isinstance(entries, list) and entries
        except (ValueError, AssertionError):
            parser.error("--close-batch needs VIVEK_CLOSE_BATCH set to a "
                         "non-empty JSON array")
        # Same ceiling close.js enforces — belt and braces, since this env var
        # arrives through a workflow input. CLOSE_BATCH_MAX = the book cap.
        if len(entries) > CLOSE_BATCH_MAX:
            parser.error(f"--close-batch capped at {CLOSE_BATCH_MAX} entries, "
                         f"got {len(entries)}")
        closed, failed = close_bot_batch(entries)
        for row in closed:
            print(f"closed {row['symbol']} {row['direction']} [{row['market']}] "
                  f"@ {row['exit_price']} -> {row.get('realized_r', 0):+.2f}R (manual)")
        for e in failed:
            print(f"SKIPPED {e.get('symbol')} [{e.get('market')}]: {e.get('why')}")
        print(f"batch: {len(closed)} closed, {len(failed)} skipped")
        if not closed:
            # Mirrors --close's loud-failure rule: a batch that changed nothing
            # must not commit a no-op "success".
            raise SystemExit(2)
        return

    if args.close:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        if not args.market or len(args.market) != 1 or args.market[0] == "all":
            parser.error("--close needs exactly one --market")
        if args.price is None:
            parser.error("--close needs --price")
        closed = close_bot_position(args.close, args.market[0], args.price,
                                    direction=args.direction, day=args.day or None)
        if closed is None:
            print(f"no open position matched {args.close} [{args.market[0]}] - book untouched")
            raise SystemExit(2)
        print(f"closed {closed['symbol']} {closed['direction']} [{args.market[0]}] "
              f"@ {closed['exit_price']} -> {closed.get('realized_r', 0):+.2f}R (manual)")
        return

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not config.VIVEK_BOT_ENABLED:
        print("VIVEK_BOT_ENABLED is False - runner is a no-op. "
              "Set it True in config.py to exercise the paper book.")
        return

    dry_run = True if args.dry_run else (False if args.live else None)
    markets = list(config.MARKETS) if (not args.market or "all" in args.market) else args.market

    from ..universe import load_universe
    from ..data import fetch, identity_kwargs, merge_with_cache

    for market_key in markets:
        pub = ROOT / "public" / "data" / f"{market_key}_vivek.json"
        if not pub.exists():
            print(f"[{market_key}] no scan JSON ({pub.name}) - run the scanner first")
            continue
        results = json.loads(pub.read_text(encoding="utf-8")).get("results", [])
        # v5 payload split (2026-07-31): the published summary carries LITE
        # plans only, and plan_trade builds tickets from row["plans"][tf] —
        # so this STANDALONE path re-joins the detail sidecar to reconstruct
        # exactly the rows the scheduled in-memory path hands run_market.
        # MERGE-ONLY (no decision logic here) and FAIL-CLOSED: without the
        # sidecar the rows keep lite plans and evaluate_setup skips them —
        # the same "run the scanner first" posture as a missing scan file.
        det = pub.with_name(f"{market_key}_vivek_detail.json")
        drows = {}
        if det.exists():
            try:
                drows = (json.loads(det.read_text(encoding="utf-8")) or {}).get("rows") or {}
            except (OSError, ValueError):
                print(f"[{market_key}] detail sidecar unreadable - rows stay lite (fail-closed)")
        elif results and not any("analysis" in r for r in results[:5]):
            print(f"[{market_key}] no detail sidecar ({det.name}) - lite rows, entries will be skipped")
        for r in results:
            extra = drows.get(str(r.get("symbol") or ""))
            if isinstance(extra, dict):
                r.update(extra)
        universe = load_universe(market_key, full=True)
        fresh, rep = fetch(market_key, [u["yf"] for u in universe], period=config.VIVEK_DATA_PERIOD,
                           **identity_kwargs(market_key, universe))
        frames, _ = merge_with_cache(market_key, fresh, [u["yf"] for u in universe],
                                     refused=rep.get("refused") or (),
                                     rejected_venues=rep.get("rejected_venues"))
        run_market(market_key, results, frames, universe, dry_run=dry_run)


if __name__ == "__main__":
    main()
