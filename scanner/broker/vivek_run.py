"""VIVEK execution/runner layer — Phase 1–2 (dry-run + paper book).

This is the thin orchestration layer that sits between the pure decision engine
(`vivek_bot.decide`) and a broker. In Phase 1–2 there is NO broker: it keeps a
persistent PAPER book per market and resolves it with the same intraday
mark-to-market the journal uses. Live execution is deliberately NOT wired here —
the runner refuses to place a real order regardless of config (see the hard
gates below), so this can run on every scan with zero risk.

What it does each run, per market:

  1. Loads the persistent book (journal/vivek_bot_book.json) — Gap 1. The book
     survives across runs, so the position caps, short-slot reserve and one-per-
     symbol rules hold over time, not just within a single scan. The book-size
     ceiling is GLOBAL (config.VIVEK_BOT_MAX_OPEN_TOTAL, 60 open across every
     market since 2026-09-27; 30 before), so this step also counts the sibling
     markets' canonical book files via `_open_elsewhere` — and refuses new
     entries outright if any of them is unreadable, rather than guessing low
     and blowing the cap.
  2. Marks every OPEN position to the observed intraday price (reusing the
     journal's `_mark` / `manage_position`), booking scale-outs and closing on
     stops — but only during the delay-adjusted market session.
  3. Asks `vivek_bot.decide(..., open_book=...)` what NEW A+ entries to add,
     filling the remaining capacity. New fills enter at the current intraday
     price with the journal's don't-chase guard.
  4. Writes the book back — UNLESS dry-run is on, in which case it logs the
     decisions and leaves the book untouched (final safety gate).

Every position the runner records carries the entry-type label, timeframe and
grade end-to-end (Gap 3), so the audit trail never loses why a trade was taken.

SAFETY — three independent gates, all must be cleared for a live order, and the
third is not implemented in this phase so a live order is impossible here:

    VIVEK_BOT_ENABLED       master switch (False → runner is a no-op)
    VIVEK_BOT_DRY_RUN       True → decide + log only, never mutate the book
    VIVEK_BOT_MODE[market]  "live" is logged and TREATED AS PAPER in this phase
    VIVEK_LIVE_CONFIRMED    extra hard lock checked by the (future) broker layer
"""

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
from ..vivek_journal import (_close_remaining, _current_price, _excursion, _mark,
                             _mark_intrabar, _snapshot, bar_start_stop, costs_for, init_ohlc_seen,
                             intrabar_bar, intrabar_prior_bar, market_open)
from ..journal_common import atomic_write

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
TIMEFRAMES = ("1D", "1W")          # server-side intraday timeframes (4H is browser-only)
MAX_CLOSED = 4000                  # per MARKET file now (was: whole book)
# How many daily reference marks to keep per position (vivek_guard windows).
# The widest window the guard measures is the trailing SEVEN CALENDAR days, so
# 9 stored sessions covers it on crypto (7 sessions a week) with slack, and
# covers it nearly twice over on ASX/NASDAQ (5 a week ~= 13 calendar days).
_DAY_MARK_KEEP = 9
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


def _alert_book_corrupt(err: Exception) -> None:
    """Best-effort CRITICAL alert — must never mask the abort itself."""
    try:
        from .alert_dispatch import send as _alert
        _alert("scan_error",
               "VIVEK bot book CORRUPT — run aborted, book NOT modified",
               f"{BOOK_FILE} failed to parse: {err}\n"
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
        _alert_book_corrupt(e)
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
    out["summary"] = {
        "open": len(out["open"]),
        "unreal_usd": round(sum(p.get("unreal_usd", 0.0) or 0.0 for p in out["open"]), 2),
        "updated_day": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }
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


def _finite_pos(v) -> float | None:
    """`v` as a finite float > 0, else None (missing, junk, NaN, inf, <= 0)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and f > 0 else None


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
         realized_r finite (_open_row_money_problems).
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
            problems += _open_row_money_problems(market, mb["open"])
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


def _open_row_money_problems(market: str, rows: list) -> list[str]:
    """Open-row money checks (NEXT100 #7), one ASCII line per failure naming
    the market, the row id and the field. Split-restated rows divide entry,
    stop and risk by the same ratio and resized rows freeze all three, so the
    stop invariant holds on both."""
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
    """
    book["summary"] = _summary_of(book, day)

    prev = ((book.get("guard") or {}).get(market) or {})
    try:
        equity = float(config.VIVEK_BOT_ACCOUNT_EQUITY or 0)
        marks  = {str(p.get("symbol") or "").upper(): _book_mark(p)
                  for p in book.get("open") or []}
        guard  = vivek_guard.check(book, market, day, equity,
                                   lambda s: marks.get(str(s or "").upper()))
    except Exception as e:                                 # noqa: BLE001
        # A stale guard is worse than a fresh one, but a book that failed to save
        # is worse than both. Never let the restamp be the reason a close is lost.
        log.warning("could not restamp the %s guard after a close: %s", market, e)
        return
    guard["notified"] = prev.get("notified") or ""
    book.setdefault("guard", {})[market] = guard


def _stamp_identity(pos: dict, frame, src: str | None, anchor_of) -> None:
    """After a crypto mark is ACCEPTED (or a position opened): record the
    venue that priced it (`data_source`; the chart draws that venue) and the
    frame's own last COMPLETED close as `anchor` [date, close] -- the evidence
    the kill switch and the off-universe fetch check every later price
    against (data.held_price_kwargs). A real past close, not a mark: a mark
    only moves when a price is accepted, so an anchor built from marks
    lagged the market after an outage and then refused the real coin for
    ever (third pre-merge review, 2026-09-28). Only an identity-checked frame
    may write it (anchor_of enforces that)."""
    if src:
        pos["data_source"] = src
    a = anchor_of(frame)
    if a:
        pos["anchor"] = [a[0], round(float(a[1]), 10)]


def _stamp_day_ref(pos: dict, day: str, price: float | None) -> None:
    """Record the mark this position CARRIED INTO `day` (vivek_guard reference).

    WHY (2026-07-28, TOP100 #13). A daily loss guard has to measure a day. To
    do that it needs to know what each open position was worth when the day
    began — otherwise the only reference it has is the ENTRY price, and it
    charges a position's whole life to every session until it closes. So the
    runner leaves a breadcrumb: `day_marks[day]` = the price the position was
    last marked at BEFORE this day's first run touched it.

    THE ORDERING IS LOAD-BEARING — this must be called BEFORE `_mark_sanity`,
    which overwrites `last_mark` with today's observation. The reference has to
    be the PREVIOUS run's mark, so that an overnight gap is charged to the
    session it gapped INTO. Stamp it after the mark and the gap lands in no
    session at all: it would sit between the two references and escape the
    daily guard entirely, which is precisely the move the guard exists to catch.

    Written once per day and never overwritten (crypto runs 48 scans a day), on
    priced AND unpriced runs alike — a position nobody could price still
    carried a value into the session, and `vivek_guard` fails closed against
    exactly those. Falls back to the observed price only when there is no prior
    mark at all (a book row that has never been through a stamping run).
    """
    if not day:
        return
    try:
        ref = float(pos.get("last_mark") or 0.0)
    except (TypeError, ValueError):
        ref = 0.0
    if ref != ref or ref <= 0:                       # missing, NaN or nonsense
        ref = float(price) if price is not None else 0.0
    if ref <= 0:
        return
    marks = pos.get("day_marks")
    if not isinstance(marks, dict):
        marks = {}
    marks.setdefault(str(day), round(ref, 8))
    if len(marks) > _DAY_MARK_KEEP:
        for stale in sorted(marks)[:-_DAY_MARK_KEEP]:
            marks.pop(stale, None)
    pos["day_marks"] = marks
    flags = pos.get("day_mark_flags")
    if isinstance(flags, dict):               # holiday carry flags trim with their marks
        pos["day_mark_flags"] = {d: v for d, v in flags.items() if d in marks}
        if not pos["day_mark_flags"]:
            pos.pop("day_mark_flags")


def _is_holiday_carry_day(market: str, day: str, is_open: bool) -> bool:
    """Is this run on a stock market's exchange HOLIDAY (owner ruling,
    2026-12-02; config.VIVEK_BOT_HOLIDAY_GATE)? Then the run writes flat
    carry-forward day marks and freezes every mark (see run_market). Only on a
    MARKET_HOLIDAYS date inside MARKET_HOLIDAYS_COVERED_THROUGH on which
    market_open() said shut; weekends, crypto and the flag off are untouched."""
    if not config.VIVEK_BOT_HOLIDAY_GATE or is_open:
        return False
    if not config.VIVEK_JOURNAL_SESSION.get(market):
        return False                                     # 24/7 (crypto)
    if str(day) > str(config.MARKET_HOLIDAYS_COVERED_THROUGH):
        return False
    from ..market_calendar import is_holiday
    return is_holiday(market, day)


def _stamp_holiday_carry(pos: dict, day: str) -> None:
    """Flag `day_marks[day]` as a holiday carry-forward (owner ruling,
    2026-12-02). day_marks keeps its {day: float} schema (vivek_guard.ref_price,
    scripts/decision_pack.py and data.py read it); the flag lives in the
    sibling `day_mark_flags` {day: {"holiday_carry": true}}, trimmed to the
    days day_marks still holds. No day mark (a row with no last_mark and no
    price) -> no flag."""
    marks = pos.get("day_marks")
    if not isinstance(marks, dict) or str(day) not in marks:
        return
    flags = pos.get("day_mark_flags")
    if not isinstance(flags, dict):
        flags = {}
    flags[str(day)] = {"holiday_carry": True}
    pos["day_mark_flags"] = {d: v for d, v in flags.items() if d in marks}


def _holiday_price_of(book: dict, market: str, day: str, price_of):
    """The loss guard's price_of on a holiday: each held row at its carry mark
    (day_marks[day], the window's own reference), so the holiday's window is
    exactly zero; a row with no carry falls back to `price_of`."""
    carry = {}
    for p in book.get("open") or []:
        if p.get("market") == market:
            v = (p.get("day_marks") or {}).get(str(day))
            if v is not None:
                carry[p.get("symbol")] = v

    def _of(sym):
        v = carry.get(sym)
        return v if v is not None else price_of(sym)
    return _of


def _mark_sanity(pos: dict, price: float, market: str,
                 session_open: bool = True, frame=None,
                 day: str | None = None) -> float | None:
    """Gate an observed price before it may manage `pos`. Returns the price to
    use, or None to SKIP managing this run (freeze, like an unpriced run).

    WHY (2026-07-21, Phase 6 P1): the data layer runs auto_adjust=True, so a
    stock SPLIT rewrites the whole price basis overnight while the position's
    stored entry/stop stay in the OLD basis — the next observed price reads as
    an impossible collapse/spike against a stale stop and would book a fake
    catastrophic exit into the ONLY track record. Same for a vendor bad print.

    Discipline (all constants in config, per-market):
      * move vs the LAST ACCEPTED mark <= VIVEK_MARK_SANITY_PCT -> accept.
      * beyond it -> reject; count suspect_price_runs on the position (visible
        in the book, like unpriced_runs); ALERT on the 2nd consecutive hit.
      * on the VIVEK_MARK_SANITY_ACCEPT_RUNS-th consecutive hit -> ACCEPT the
        price and resume managing: a REAL crash is delayed a couple of runs,
        never ignored (and the live-quote kill switch watches it meanwhile).
    Seeding: the first guarded observation of a position (no last_mark yet)
    is accepted unconditionally — legacy runners far from entry must not
    false-positive on rollout.

    `session_open=False` FREEZES BUT DOES NOT SPEND (2026-07-28, TOP100 #18).
    The accept-run budget is a promise that a real crash is delayed "a couple of
    runs, never ignored" — and a run is only worth spending if it could have
    acted. Managing is gated on `is_open` at the call site, so a closed-market
    run never fills a stop no matter what this returns. Left counting, the three
    runs of grace were consumed by scans that could not have used them: scan.yml
    walks all three markets in every window, so while ASX is in session NASDAQ
    gets scanned CLOSED. A split on a NASDAQ name overnight was therefore
    auto-accepted after three ASX-window scans, `last_mark` was rebased to the
    post-split price, and the guard passed the very first in-session tick — into
    a stop still stored in the pre-split basis, which books a fake catastrophic
    exit into the one and only track record. That is precisely the sequence this
    function exists to prevent, arriving through its own escape hatch.

    A closed-market suspect price still freezes (so `unreal_r`/`unreal_usd` are
    not stamped from a bad print, and the loss guard reads no lie) and still
    alerts ONCE on the transition into suspect, because a split showing up
    before the open is worth knowing about before the open. It just does not
    advance the counter, so the position enters its next session with the full
    budget it was promised.

    SPLITS ARE RESTATED, NOT ACCEPTED AS MOVES (REFINE200 #8). Accepting used to
    rebase only `last_mark`: entry/stop/risk/TPs/units stayed in the old basis,
    so the same run's `_mark` read a 2-for-1 split as a -50% gap through the
    stop. On the accepting run `_split_ratio` checks whether the vendor rewrote
    history by a clean ratio (needs `frame`, which run_market passes, and the
    session of the last accepted mark, `last_mark_day`, stamped on every
    accept); if so `_apply_split` restates the position into the new basis
    first. Anything that does not match cleanly is accepted as a real move,
    exactly as before. `day` only dates the audit entry.
    """
    bar_day = _last_bar_day(frame) or day
    limit = (config.VIVEK_MARK_SANITY_PCT or {}).get(market, 0.0)
    ref = pos.get("last_mark") or 0.0
    if limit <= 0 or ref <= 0:
        pos["last_mark"] = round(price, 8)               # seed; guard from next run
        _stamp_mark_day(pos, bar_day)
        return price
    move = abs(price / ref - 1.0)
    if move <= limit:
        pos["last_mark"] = round(price, 8)
        _stamp_mark_day(pos, bar_day)
        pos.pop("suspect_price_runs", None)
        pos.pop("suspect_price", None)
        pos.pop("suspect_closed", None)
        return price

    if not session_open:
        # Freeze without spending the budget. `suspect_closed` is the dedupe for
        # the announcement, not a counter — there is nothing to count, because
        # every one of these runs is worth the same zero.
        first = not pos.get("suspect_closed")
        pos["suspect_price"]  = round(price, 8)
        pos["suspect_closed"] = True
        log.warning("vivek_run: SUSPECT price for %s [%s] while the market is "
                    "CLOSED: %.6g is %+.0f%% vs last mark %.6g (limit %.0f%%) - "
                    "frozen, accept-run budget NOT spent",
                    pos.get("symbol"), market, price, move * 100, ref, limit * 100)
        if first:
            try:
                from .alert_dispatch import send as _alert
                _alert("anomaly",
                       f"SUSPECT price on {pos.get('symbol')} [{market}] - "
                       f"appeared while the market was closed",
                       f"Observed {price:.6g} vs last mark {ref:.6g} "
                       f"({move * 100:+.0f}%; limit {limit * 100:.0f}%). Likely a "
                       f"split/bad print. Marking is frozen and the position will "
                       f"start its next session with the full "
                       f"{int(config.VIVEK_MARK_SANITY_ACCEPT_RUNS or 3)}"
                       f"-run challenge budget - check the stop basis before then.")
            except Exception as e:
                log.warning("could not send suspect-price alert: %s", e)
        return None

    pos.pop("suspect_closed", None)
    n = int(pos.get("suspect_price_runs") or 0) + 1
    pos["suspect_price_runs"] = n
    pos["suspect_price"] = round(price, 8)
    accept_n = int(config.VIVEK_MARK_SANITY_ACCEPT_RUNS or 3)
    if n >= accept_n:
        ratio = _split_ratio(pos, price, ref, frame, limit)
        if ratio is not None:
            _apply_split(pos, ratio, day, ref, price, market)
        else:
            log.warning("vivek_run: %s [%s] price %.6g is %+.0f%% vs last mark %.6g "
                        "for the %dth consecutive run - ACCEPTING as real",
                        pos.get("symbol"), market, price, move * 100, ref, n)
        pos["last_mark"] = round(price, 8)
        _stamp_mark_day(pos, bar_day)
        pos.pop("suspect_price_runs", None)
        pos.pop("suspect_price", None)
        return price
    log.warning("vivek_run: SUSPECT price for %s [%s]: %.6g is %+.0f%% vs last "
                "mark %.6g (limit %.0f%%) - managing SUSPENDED (%d/%d)",
                pos.get("symbol"), market, price, move * 100, ref,
                limit * 100, n, accept_n)
    if n == 2:                       # second consecutive hit -> tell the owner
        try:
            from .alert_dispatch import send as _alert
            _alert("anomaly",
                   f"SUSPECT price on {pos.get('symbol')} [{market}] - "
                   f"managing suspended",
                   f"Observed {price:.6g} vs last mark {ref:.6g} "
                   f"({move * 100:+.0f}%; limit {limit * 100:.0f}%). Likely a "
                   f"split/bad print. Auto-accepts on run {accept_n} if it "
                   f"persists; stop/TP handling is paused until then.")
        except Exception as e:
            log.warning("could not send suspect-price alert: %s", e)
    return None


def _stamp_mark_day(pos: dict, day: str | None) -> None:
    """Record the session an ACCEPTED mark belongs to (`last_mark_day`): the
    date of the frame bar the price was read from -- the session whose close
    `_split_ratio` later looks up in the vendor's history. A pre-market run
    reads yesterday's bar, so its mark is dated yesterday, not today."""
    if day:
        pos["last_mark_day"] = str(day)


def _last_bar_day(frame) -> str | None:
    """ISO date of the frame's last bar (the session its last Close belongs to)."""
    try:
        return frame.index[-1].date().isoformat() if frame is not None and len(frame) else None
    except Exception:                                       # noqa: BLE001
        return None


def _close_on_or_before(frame, last_day: str):
    """The frame's last Close dated on/before `last_day` (ISO), or None."""
    try:
        closes = frame["Close"].tolist()
        for ts, c in zip(reversed(list(frame.index)), reversed(closes)):
            if ts.date().isoformat() <= last_day:
                c = float(c)
                return c if c == c and c > 0 else None
    except Exception:                                       # noqa: BLE001
        return None
    return None


def _split_ratio(pos: dict, price: float, ref: float, frame,
                 limit: float) -> float | None:
    """The clean split ratio (old price / new price) behind a suspect move, or
    None when the move should be accepted as a real one.

    The test is the vendor's own HISTORY, not the size of the move. With
    auto_adjust a split rewrites every past bar, so the frame's close for the
    session of the last accepted mark sits a clean ratio away from that mark
    (the same close, in two bases); a crash leaves history alone, so the two
    agree. Three conditions, all required:
      1. the last accepted mark belongs to an EARLIER session than the price
         being judged (`last_mark_day` < the frame's last bar; splits happen
         between sessions);
      2. mark / that session's close is within VIVEK_SPLIT_RATIO_TOL of a ratio
         in VIVEK_SPLIT_RATIOS;
      3. the new price is an ordinary move from the restated mark (inside the
         same sanity band), i.e. the position is consistent in the new basis.

    RESIDUAL AMBIGUITY, stated rather than hidden: (a) a vendor that does NOT
    back-adjust (or adjusts later than it quotes) makes a split look like a
    crash -- it is then accepted as a move, the pre-#8 behaviour; (b) a history
    adjustment that is not a split but lands on a clean ratio (a very large
    spin-off or special-dividend factor near 1/2) is restated as one, which is
    still the right basis to hold the row in; (c) a split whose move stays
    inside the sanity band (3-for-2 is -33%) is never challenged at all, so it
    never reaches this; (d) a row whose last accepted mark came from the SAME
    session's bar (or that predates `last_mark_day`) cannot be checked and is
    accepted as a move. A crash can only be misread if the vendor's history
    also moved by a clean ratio for the session before it, which a crash never
    does.
    """
    last_day = str(pos.get("last_mark_day") or "")
    cur_day = _last_bar_day(frame)
    if not cur_day or not last_day or last_day >= cur_day or ref <= 0:
        return None
    hist = _close_on_or_before(frame, last_day)
    if not hist:
        return None
    seen = ref / hist
    tol = float(config.VIVEK_SPLIT_RATIO_TOL)
    for r in config.VIVEK_SPLIT_RATIOS:
        r = float(r)
        if abs(seen / r - 1.0) <= tol and abs(price * r / ref - 1.0) <= limit:
            return r
    return None


#: The fields of an open row that are PRICES (or a price distance) and so move
#: with the share basis. Everything denominated in R or dollars -- realized_r,
#: gross_r, cost_r, mae_r/mfe_r, risk_usd, notional, review -- is basis-free and
#: must not move; units moves the other way.
_SPLIT_PRICE_FIELDS = ("entry", "stop", "risk", "tp1", "tp2", "tp3",
                       "mae", "mfe", "signal_entry")


def _apply_split(pos: dict, ratio: float, day: str | None, ref: float,
                 price: float, market: str) -> None:
    """Restate an open position into the post-split basis (REFINE200 #8).

    Prices / ratio, units x ratio, so R, notional and risk_usd are unchanged.
    The booked exits and the guard's day references are restated too: the
    cost model re-derives cost_r from entry + exit prices + risk on every mark,
    and the loss guard measures windows from day_marks, so leaving either in
    the old basis would move realised R or fake a day's loss. Audited in
    `splits` [{date, ratio, mark_before, mark_after}]. `units_before` (the
    2026-09-27 resize's audit) is history in the old basis and is left alone.
    """
    k = 1.0 / ratio
    num = (int, float)
    for f in _SPLIT_PRICE_FIELDS:
        v = pos.get(f)
        if isinstance(v, num) and not isinstance(v, bool):
            pos[f] = round(float(v) * k, 8)
    if isinstance(pos.get("units"), num):
        pos["units"] = round(float(pos["units"]) * ratio, 8)
    marks = pos.get("day_marks")
    if isinstance(marks, dict):
        pos["day_marks"] = {d: (round(float(v) * k, 8) if isinstance(v, num) else v)
                            for d, v in marks.items()}
    a = pos.get("anchor")
    if isinstance(a, list) and len(a) == 2 and isinstance(a[1], num):
        pos["anchor"] = [a[0], round(float(a[1]) * k, 10)]
    for e in pos.get("exits") or []:
        if isinstance(e, dict) and isinstance(e.get("price"), num):
            e["price"] = round(float(e["price"]) * k, 8)
    seen = pos.get("ohlc_seen")                       # audit S1 state, if any
    if isinstance(seen, dict):
        for f in ("low", "high", "stop"):
            if isinstance(seen.get(f), num) and not isinstance(seen.get(f), bool):
                seen[f] = round(float(seen[f]) * k, 8)
    pos.setdefault("splits", []).append(
        {"date": day, "ratio": round(ratio, 6),
         "mark_before": round(ref, 8), "mark_after": round(price, 8)})
    log.warning("vivek_run: %s [%s] SPLIT %g:1 detected (last mark %.6g, vendor "
                "history rewritten; now %.6g) - position restated into the new "
                "basis: entry %.6g stop %.6g units %.6g",
                pos.get("symbol"), market, ratio, ref, price,
                pos.get("entry") or 0.0, pos.get("stop") or 0.0, pos.get("units") or 0.0)
    try:
        from .alert_dispatch import send as _alert
        _alert("anomaly",
               f"SPLIT restated on {pos.get('symbol')} [{market}]",
               f"Last mark {ref:.6g} -> {price:.6g}, and the vendor's history moved "
               f"by the same clean ratio ({ratio:g}:1), so this was read as a split, "
               f"not a crash. Prices / {ratio:g}, units x {ratio:g}; R, notional "
               f"and risk_usd unchanged. Check the new stop "
               f"({pos.get('stop')}) against the chart.")
    except Exception as e:                                  # noqa: BLE001
        log.warning("could not send split alert: %s", e)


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
    # ids) is identical to the forward-test journal — single source of truth.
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
    # book derives is R x risk_usd -- unreal_usd, the loss guard,
    # kill_switch.trade_pnl, the review share -- so a fill-basis R was being
    # priced with a signal-basis dollar (SMCI stored $563 against a real $692).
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
    snap["lens"] = "vivek"     # lens attribution — journal lens tracker reads it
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

    limit = 0.0
    try:
        from . import vivek_bot as _vb
        limit = _vb.daily_loss_limit()
    except Exception:                                      # noqa: BLE001
        pass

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
    log.info("trade-review alert [%s]: %s", market, ", ".join(syms))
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
    later re-stall is a fresh episode. Rows without `unreal_r` (unpriced this
    run) are SKIPPED, not flagged — no price means no movement claim, and the
    unpriced-runs warning above already owns that failure.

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
    log.info("stale-position probe [%s]: %s", market, ", ".join(syms))
    return syms


def _close_time_stop(pos: dict, price: float, day: str,
                     costs: tuple[float, float] | None) -> None:
    """Close a stalled position at the observed price (exit_reason 'time') —
    the journal's one close writer (vivek_journal._close_remaining, #92)."""
    _close_remaining(pos, price, day, "time", costs)


def _intrabar_mark(pos: dict, frame, price: float, market: str, day: str,
                   now: dt.datetime, costs, mark_age_h) -> str | None:
    """Run the intrabar High/Low test (vivek_journal._mark_intrabar; audit
    item 3 / S1, 2026-12-02, config.VIVEK_BOT_INTRABAR_MARKS -- hc4-3
    candidate, owner approval required) for one held position.

    The caller has already gated on an in-session run and a close mark that
    _mark_sanity ACCEPTED (`price`). Here: never off a frame the cache reused
    (its extremes are a past observation), only off a bar dated the market's
    own `day` (else nothing new is known: close-only stands), and never when
    an extreme sits outside the mark-sanity band around the accepted close (a
    bad tick must not stop a trade the close guard would have frozen; it is
    left unseen and re-read next run). Logs what it did, ASCII only.

    The PRIOR bar first (repair, 2026-12-02): on the first look at a new date,
    when the frame's previous row is the date `ohlc_seen` was stamped for, that
    now-complete bar's extremes beyond the seen ones (printed after the last
    in-session look) run through steps 2-3 dated THAT date, before today's
    open is tested -- the replay's whole-bar test -- against `ohlc_seen.stop`,
    THAT date's bar-start stop (owner ruling 2026-12-02 (b)). Fully unseen bars between
    the two dates (a session with no accepted mark) are still not read: a
    known gap, named in config. A prior-leg close is dated the prior date, so
    it lands in that day's guard window (the weekly guard sees it; today's
    daily window does not -- it is not today's loss).
    """
    from ..data import CACHE_REUSED     # deferred, as run_market's data imports
    attrs = getattr(frame, "attrs", None) or {}
    if attrs.get(CACHE_REUSED):
        return None                     # the reuse tag itself, whatever its stamp says
    try:
        if mark_age_h(frame, now) > 0:  # fallback (an age with no tag)
            return None
    except Exception:                                       # noqa: BLE001
        return None
    bar = intrabar_bar(frame, day)
    if bar is None:
        return None
    limit = float((config.VIVEK_MARK_SANITY_PCT or {}).get(market, 0.0) or 0.0)

    def _outside(b: dict) -> bool:
        return limit > 0 and (b["low"] < price * (1.0 - limit)
                              or b["high"] > price * (1.0 + limit))

    if _outside(bar):
        log.warning("vivek_run [%s]: %s intrabar range %.6g-%.6g is outside the "
                    "%.0f%% sanity band around the accepted mark %.6g - extremes "
                    "NOT used this run", market, pos.get("symbol"), bar["low"],
                    bar["high"], limit * 100, price)
        return None
    seen = pos.get("ohlc_seen")
    if (isinstance(seen, dict) and seen.get("date") and str(seen.get("date")) != str(day)
            and ((seen.get("low") is not None and seen.get("high") is not None)
                 or seen.get("fill") is not None)):
        # A "whole_bar" fill stamped with no bar (a `fill` key, no extremes):
        # the fill bar is this prior bar, and _mark_intrabar seeds it from the
        # fill (owner ruling (c), repair 2026-12-02). A stamp with no extremes
        # and no `fill` (post_fill, _reset_seen_after_close_move) is skipped:
        # prints before it are missed, never invented.
        prior_day = str(seen["date"])
        prior = intrabar_prior_bar(frame, day, prior_day)
        if prior is not None and _outside(prior):
            log.warning("vivek_run [%s]: %s prior bar %s range %.6g-%.6g is outside "
                        "the sanity band - its unseen remainder NOT used",
                        market, pos.get("symbol"), prior_day, prior["low"], prior["high"])
            prior = None
        if prior is not None:
            ev0 = _mark_intrabar(pos, prior, prior_day, costs)
            if ev0 in ("gap_stop", "stop"):
                log.info("vivek_run [%s]: INTRABAR STOP %s on the rest of %s's bar - "
                         "%s filled @ %g (%+.2fR)", market, pos.get("symbol"), prior_day,
                         pos.get("exit_reason"), pos.get("exit_price") or 0,
                         pos.get("realized_r") or 0)
                return ev0
            if ev0 == "target":
                log.info("vivek_run [%s]: INTRABAR target %s on the rest of %s's bar - "
                         "booked to %.0f%%, stop now %g", market, pos.get("symbol"),
                         prior_day, 100 * float(pos.get("booked_pct") or 0),
                         pos.get("stop") or 0)
    event = _mark_intrabar(pos, bar, day, costs)
    if event in ("gap_stop", "stop"):
        log.info("vivek_run [%s]: INTRABAR %s %s - %s filled @ %g (%+.2fR)",
                 market, "GAP-STOP" if event == "gap_stop" else "STOP",
                 pos.get("symbol"), pos.get("exit_reason"), pos.get("exit_price") or 0,
                 pos.get("realized_r") or 0)
    elif event == "target":
        log.info("vivek_run [%s]: INTRABAR target %s - booked to %.0f%%, stop now %g",
                 market, pos.get("symbol"), 100 * float(pos.get("booked_pct") or 0),
                 pos.get("stop") or 0)
    return event


def _reset_seen_after_close_move(pos: dict, day: str, stop_before) -> None:
    """When the CLOSE mark moved the stop (a TP booked off the close) on a run
    whose intrabar pass did not leave `ohlc_seen` current for `day` (no bar
    dated today, a reused cache frame, a bar outside the sanity band), stamp
    `ohlc_seen` for `day` with no extremes and `stop` = `stop_before`, the
    bar-start stop. Two guarantees ride on it (audit S1 final review,
    2026-12-02, kept under the owner's bar-start-stop ruling of the same day):
      * the move takes effect from the NEXT date (ruling (b)): without the
        stamp, today's first intrabar look would see a "new date" and take
        the moved stop as today's bar-start stop;
      * no exit is dated BEFORE the TP that moved the stop: the stale
        `ohlc_seen`'s date (its prior-bar remainder) is dropped, so a print
        on that earlier date cannot stop the trade after a TP booked today.
        (Prior-bar lows are tested against `ohlc_seen.stop`, that date's own
        bar-start stop, so they are never charged to a later-moved stop
        either way.)
    The next look on `day` only initialises from its bar (tests nothing); a
    later date starts afresh from its open -- prints before the move are
    missed, never invented. Only called with VIVEK_BOT_INTRABAR_MARKS on.
    """
    if pos.get("status") != "open" or pos.get("stop") == stop_before:
        return
    seen = pos.get("ohlc_seen")
    if (isinstance(seen, dict) and str(seen.get("date")) == str(day)
            and seen.get("low") is not None and seen.get("high") is not None):
        return                          # intrabar is current: seen.stop holds the bar start
    start = stop_before
    if (isinstance(seen, dict) and str(seen.get("date")) == str(day)
            and isinstance(seen.get("stop"), (int, float)) and seen.get("stop") > 0):
        start = seen["stop"]            # an earlier move today already stamped the bar start
    pos["ohlc_seen"] = {"date": str(day), "low": None, "high": None, "stop": start}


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


def close_bot_position(symbol: str, market: str, price: float,
                       direction: str | None = None, day: str | None = None,
                       reason: str = "manual") -> dict | None:
    """Close ONE open bot-book position at `price` and persist the book.

    The REAL manual close for the one-and-only track record (2026-07-20,
    review C4 — the old "Close position" workflow edited the RETIRED journals
    and never touched the book, so a stuck position could squat a slot
    forever). Same accounting as every other close path: the remaining
    un-booked fraction exits at `price` (a market fill, so slippage applies
    via the cost model), costs are applied, exit_* fields stamped. Returns
    the closed position, or None if no matching OPEN position exists — the
    book is then left untouched and unsaved.
    """
    price = float(price)
    if price <= 0:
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
        if market not in config.MARKETS or not sym or price <= 0:
            failed.append({**e, "why": "invalid entry (symbol/market/price)"})
            continue
        try:
            row = close_bot_position(sym, market, price,
                                     direction=e.get("direction") or None,
                                     day=e.get("day") or None)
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
    day and gated at ~$252k), while scan.py, vivek_parity._adv_usd_at and
    vivek_backtest all honoured the flag. Owner: "Yeah fix it" (2026-09-28).
    Fixing it can only ADD crypto takes: scan.py's $3M real-volume floor still
    drops a thin coin before the bot sees it. Pinned equal to _adv_usd_at by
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


#: decide() skip codes that mean "a cap had no room" -- the only refusals a
#: plan freed at the fill can change (see the refill in run_market).
#: WHY EACH CANDIDATE WAS NOT TAKEN, per market, from the last in-session run
#: of this process (the owner's "20 more" #14, 2 Nov). REPORT ONLY: nothing
#: reads it to decide; scanner/run.py merges it into bot_rules.json `skips`
#: for the deck's "not taken" chip. A market whose session was shut keeps its
#: last published record.
LAST_SKIPS: dict[str, dict] = {}


def _record_skips(market: str, decision: dict, fill_codes: dict[str, str],
                  guard_breached: bool, now: dt.datetime) -> None:
    """{symbol: code} for every row decide() refused (its own skip code) and
    every plan this run did not fill (the fill-time code, or `loss_guard`
    when a breached guard halted new entries)."""
    reasons: dict[str, str] = {}
    for s in decision.get("skipped") or []:
        sym = str(s.get("symbol") or "").upper()
        if sym and s.get("code"):
            reasons[sym] = str(s["code"])
    for out in decision.get("plans") or []:
        sym = str(((out.get("plan") or {}).get("symbol")) or "").upper()
        if sym and guard_breached:
            reasons[sym] = "loss_guard"
    reasons.update(fill_codes)
    LAST_SKIPS[market] = {"at": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "reasons": dict(sorted(reasons.items()))}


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


# ── per-market run ────────────────────────────────────────────────────────────

def run_market(market: str, results: list[dict], frames: dict, universe: list[dict],
               equity: float | None = None, dry_run: bool | None = None,
               now: dt.datetime | None = None) -> dict:
    """Run the execution layer for ONE market and return the (updated) book.

    No-op (returns the loaded book unchanged) when VIVEK_BOT_ENABLED is False.
    When `dry_run` (defaults to VIVEK_BOT_DRY_RUN) is True it decides + logs but
    does NOT write the book — the final safety gate.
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
    holiday_carry = _is_holiday_carry_day(market, day, is_open)
    yf_map = {u["symbol"]: u["yf"] for u in universe}
    from ..data import anchor_of, mark_age_h, venue_of  # deferred, like fetch below
    costs = costs_for(market)                         # fees + slippage R-drag (None = off)

    # A cache-reused frame's last close is a PAST price (config
    # VIVEK_BOT_MAX_MARK_AGE_H): past the limit it is not a mark, so the
    # position is unpriced this run -- for management AND for the loss guard,
    # which both read this one function. `stale_marks` names them for the log.
    max_mark_h = float(config.VIVEK_BOT_MAX_MARK_AGE_H or 0)
    stale_marks: dict[str, float] = {}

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
        # The venue this mark came from (the chart draws that venue's
        # candles) -- stamped below only if the mark is ACCEPTED, so a
        # suspect print never relabels the position's source.
        src = venue_of(frames, yf_map.get(pos["symbol"])) if market == "crypto" else None
        # Auditable freeze detection: a position that can't be priced can't be
        # stopped out. Count consecutive unpriced runs on the position itself
        # so the book (and anyone reading it) SEES the freeze instead of a
        # silently stale mark.
        if holiday_carry:
            pass        # a holiday is not a run that could have priced/acted:
                        # unpriced_runs neither counts nor resets (owner 2026-12-02)
        elif price is None:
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
        if holiday_carry:
            # Owner ruling 2026-12-02: the day mark above IS the flat carry
            # (the prior last_mark); flag it, then freeze -- the quote moves
            # no last_mark / unreal_* / MAE-MFE and spends no sanity budget.
            _stamp_holiday_carry(pos, day)
            price = None
        # Mark-sanity guard (2026-07-21, Phase 6 P1): an impossible one-interval
        # move (split / bad print) must not book fake exits into the track
        # record. None -> skip managing this run, exactly like unpriced.
        # `session_open` is what stops a closed-market scan burning the 3-run
        # challenge budget on a run that could never have managed anything.
        if price is not None:
            price = _mark_sanity(pos, price, market, session_open=is_open,
                                 frame=frames.get(yf_map.get(pos["symbol"])), day=day)
        intrabar_first = bool(config.VIVEK_BOT_INTRABAR_MARKS and is_open
                              and price is not None)
        if intrabar_first:
            # Audit S1 (hc4-3 candidate): the bar's NEW High/Low first --
            # only an ACCEPTED mark, in session, off a fresh frame. BEFORE the
            # close folds into MAE/MFE: a trade the intrabar test closes was
            # out before the close printed, so the close (a print after the
            # exit) must not reach its MAE/MFE (repair, 2026-12-02).
            _intrabar_mark(pos, frames.get(yf_map.get(pos["symbol"])), price,
                           market, day, now, costs, mark_age_h)
        if price is not None and pos.get("status") != "closed":
            # An ACCEPTED mark is a price the book used -- it becomes last_mark,
            # unreal_r and tomorrow's guard reference -- so it belongs in
            # MAE/MFE whether or not the session is open (REFINE200 #144).
            _excursion(pos, price)
        if price is not None and market == "crypto":
            _stamp_identity(pos, frames.get(yf_map.get(pos["symbol"])), src, anchor_of)
        if is_open and price is not None:
            if pos.get("status") != "closed":
                stop_before = pos.get("stop")
                if intrabar_first:
                    # Owner ruling 2026-12-02 (b): the close is tested against
                    # the stop live at the START of today's bar; a stop moved
                    # earlier today (a target) applies from the next date.
                    _mark(pos, price, day, costs, stop=bar_start_stop(pos, day))
                    _reset_seen_after_close_move(pos, day, stop_before)
                else:
                    _mark(pos, price, day, costs)
            # Day-14 stamp (hc4-2 item 4) -- REPORT ONLY, before any exit below.
            _stamp_d14(pos, price, day)
            # Time stop: hasn't reached TP1 after MAX_HOLD_DAYS → it's going
            # nowhere and squatting in a scarce slot. Runners past TP1 are
            # exempt (already risk-free). Session-only, like every other fill.
            if (pos.get("status") == "open" and max_hold > 0
                    and not pos.get("tp1_hit")
                    and (_held_days(pos, day) or 0) > max_hold):
                _close_time_stop(pos, price, day, costs)
                log.info("vivek_run [%s]: TIME-STOP %s - %s days without TP1, "
                         "closed @ %g (%+.2fR)", market, pos["symbol"],
                         _held_days(pos, day), price, pos.get("realized_r") or 0)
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
    # Owner ruling 2026-12-02: on a holiday the guard values each held row at
    # its flagged carry mark, so the holiday's window is exactly $0 (the week
    # window still telescopes to the last session's whole-life figure).
    guard = vivek_guard.check(book, market, day, equity,
                              _holiday_price_of(book, market, day, price_of)
                              if holiday_carry else price_of)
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
            hit_usd = guard.get("worst_session_usd", 0.0)
            hit_lim = guard["limit_usd"]
            subject = (f"VIVEK loss guard [{market}] — UNMEASURED, halting on the "
                       f"worst case (${hit_usd:.2f})")
            body = (
                f"{len(blind)} open position(s) could not be priced this run, so "
                f"the loss guard cannot rule out a breach and has failed CLOSED. "
                f"Unpriced: {', '.join(blind) or '?'}.\n"
                f"Measured P&L today ${guard['session_usd']:.2f} vs limit "
                f"-${hit_lim:.2f}; worst case if every unpriced name gapped to "
                f"its own stop ${hit_usd:.2f} today / "
                f"${guard.get('worst_week_usd', 0.0):.2f} this week (weekly limit "
                f"-${guard.get('week_limit_usd', 0.0):.2f}).\n"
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
                _smart("vivek_guard", subject, body)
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
        log.warning("vivek_run [%s]: sector merge skipped (%s) - the per-sector "
                    "cap will only bind on rows that already carry one", market, e)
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
    results, level_gate_skipped = _apply_level_gate(results)
    if level_gate_skipped:
        log.info("vivek_run [%s]: level gate (%s) dropped %d candidate row(s) "
                 "before decide()", market,
                 "/".join(config.VIVEK_BOT_LEVEL_TF_ALLOW or ()),
                 level_gate_skipped)
    cooldown = _cooldown_symbols(book, market, day)
    decision = vivek_bot.decide(results, equity, market=market, open_book=open_book,
                                cooldown_syms=cooldown, **gate)

    # 4) fill new entries at the current intraday price (session only, guard clear).
    added, chased, earnings_skipped = 0, 0, 0
    earnings_gate = (market in (config.VIVEK_BOT_EARNINGS_MARKETS or ()))
    earnings_buffer = int(config.VIVEK_BOT_EARNINGS_BUFFER_DAYS or 0)
    opened_events: list[dict] = []          # for the end-of-run alert digest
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
    fill_codes: dict[str, str] = {}      # why a plan was refused at the fill (report only)
    if is_open and not guard["breached"]:
        plans = decision["plans"]
        refused: set[str] = set()        # skipped at the fill this run
        refills = 0
        max_refills = int(config.VIVEK_BOT_REFILL_PASSES or 0)
        while True:
            skipped_now: set[str] = set()
            for out in plans:
                sym = out["plan"]["symbol"]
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
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "no_price"
                    continue
                # Earnings gap-avoidance (best-effort, fail-open) — only for the
                # handful of names actually being filled, never the universe.
                if earnings_gate and _earnings_within(yf_map.get(sym), earnings_buffer,
                                                      today=now.date(), cache=_EARNINGS_CACHE):
                    earnings_skipped += 1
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
                    chased += 1
                    skipped_now.add(str(sym).upper())
                    fill_codes[str(sym).upper()] = "refused_at_fill"
                    continue
                if market == "crypto":
                    _stamp_identity(pos, frames.get(yf_map.get(sym)),
                                    venue_of(frames, yf_map.get(sym)), anchor_of)
                if config.VIVEK_BOT_INTRABAR_MARKS:
                    # Audit S1: stamp the fill bar's seen extremes and its
                    # bar-start stop; how much of the fill bar is "seen" is
                    # config.VIVEK_BOT_INTRABAR_ENTRY_BAR (owner ruling (c)).
                    init_ohlc_seen(pos, frames.get(yf_map.get(sym)), day)
                # guard against a duplicate already in the persistent book
                if any(p["symbol"] == sym and p.get("market") == market for p in book["open"]):
                    skipped_now.add(str(sym).upper())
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
            decision = vivek_bot.decide(
                [r for r in results if str(r.get("symbol") or "").upper() not in refused],
                equity, market=market, open_book=_open_book_view(book, market),
                cooldown_syms=cooldown, **gate)
            decisions.append(decision)
            plans = decision["plans"]

    if opened_events:
        try:                     # REPORT ONLY: a stamp may never cost a fill its record
            _stamp_fills(opened_events, market=market, rows=results, decisions=decisions,
                         closed_now=closed_events, open_at_start=open_at_start,
                         open_elsewhere=gate.get("open_elsewhere") if max_total else 0,
                         now=now, earnings_on=earnings_gate and earnings_buffer > 0,
                         yf_map=yf_map)
        except Exception as e:
            _stamp_failed(market, "fill stamps", ",".join(
                str(p.get("id")) for p in opened_events), e)

    if is_open:
        _record_skips(market, decision, fill_codes, bool(guard["breached"]), now)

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

    _notify_reviews(market, opened_events)
    _stale_probe(market, book, day)

    # Trade-event digest through the shared alert dispatcher. OFF by default:
    # the scan workflow exports SMTP creds and alert_dispatch fires every
    # configured channel, so this would EMAIL each bot trade event. Flip
    # VIVEK_BOT_NOTIFY_TRADES in config when pushes are wanted.
    if config.VIVEK_BOT_NOTIFY_TRADES and (opened_events or closed_events):
        try:
            from .alert_dispatch import send as _alert
            lines = [f"OPEN  {p['symbol']} {p.get('direction','?')} @ {p.get('entry')} "
                     f"({p.get('timeframe','?')} {p.get('entry_type','?')})"
                     for p in opened_events]
            # `exit_price`, the field every close path writes (REFINE200 #23:
            # this read `exit`, the backtest's name, and printed "@ None").
            lines += [f"CLOSE {p['symbol']} {p.get('exit_reason','?')} @ {p.get('exit_price')} "
                      f"→ {(p.get('realized_r') or 0):+.2f}R"     # .get default won't catch a stored None
                      for p in closed_events]
            _alert("order_placed",
                   f"VIVEK bot [{market}]: {len(opened_events)} opened, {len(closed_events)} closed",
                   "\n".join(lines))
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
