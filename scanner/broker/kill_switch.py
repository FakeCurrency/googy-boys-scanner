"""Daily-loss kill-switch.

Checks each market's session P&L on the BOT BOOK against the VIVEK daily loss
limit (VIVEK_BOT_MAX_DAILY_LOSS_PCT of VIVEK_BOT_ACCOUNT_EQUITY). If the limit
is breached, flattens the broker that holds that market and cancels its orders,
then fires an alert via alert_dispatch.

Runs as the kill_switch.yml workflow (python -m scanner.broker.kill_switch)
after every finished scan, with a half-hourly cron as the fallback. (The
bybit_run / paper_run pre-trade callers were removed with the AI BOT page on
2026-09-17.)

A FIRE REACHES THE OWNER AS A RED RUN (2026-12-22, game plan phase 2). This
step still ends green (firing is the safety net working), but main() now
leaves its verdict in the file the KILL_SWITCH_RESULT env var names, and the
watchdog step that follows in the same job (scanner/watchdog.probe_kill_switch)
raises a fired market as a CRITICAL finding, which kill_switch.yml's separate
watchdog-alarm job turns into one red run per episode. The file reports what
this check decided; nothing reads it back to decide anything.
"""

import logging
import math
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

log = logging.getLogger(__name__)


_LEGACY_BROKERS = ("bybit", "alpaca")   # sentinel: try each in order, first-keyed wins


def _flatten_bybit() -> None:
    from scanner.broker import bybit_client as bc
    try:
        bc.cancel_all_orders()
        log.info("kill-switch: Bybit orders cancelled")
    except Exception as e:
        log.error("kill-switch: error cancelling Bybit orders: %s", e)
    try:
        bc.close_all_positions()
        log.info("kill-switch: Bybit positions closed")
    except Exception as e:
        log.error("kill-switch: error closing Bybit positions: %s", e)


def _flatten_alpaca() -> None:
    from scanner.broker import alpaca_client as ac
    try:
        resp = ac.close_all_positions()
        log.info("kill-switch: Alpaca positions closed: %s", resp)
    except Exception as e:
        log.error("kill-switch: error closing Alpaca positions: %s", e)
    try:
        resp = ac.cancel_all_orders()
        log.info("kill-switch: Alpaca orders cancelled: %s", resp)
    except Exception as e:
        log.error("kill-switch: error cancelling Alpaca orders: %s", e)


# name -> the env var that says "this account is reachable from here". The
# flatten itself is resolved through module globals at call time, not bound
# here, so a test (or a future broker) can replace _flatten_<name> and be seen.
_FLATTEN_KEYS = {"bybit": "BYBIT_API_KEY", "alpaca": "ALPACA_API_KEY"}


def _flatten(name: str) -> None:
    globals()[f"_flatten_{name}"]()


def _vivek_daily_limit() -> float:
    """The per-market daily loss limit in dollars: equity x MAX_DAILY_LOSS_PCT.

    The same two config values vivek_guard.check reads. It is check_and_kill's
    DEFAULT limit since 2026-10-14 (REFINE200 #91): the default used to be the
    retired scalp journal's SCALP_MAX_DAILY_LOSS ($500), a number nothing in
    the live system is sized against. Production never relied on it --
    run_standalone has always passed this figure explicitly -- so the switch
    behaves identically; only a bare call stops measuring a dead journal's rule.
    """
    from scanner import config
    equity = float(config.VIVEK_BOT_ACCOUNT_EQUITY or 0)
    pct = float(config.VIVEK_BOT_MAX_DAILY_LOSS_PCT or 0)
    return equity * pct / 100.0


def _armed_brokers(wanted, legacy: bool) -> list[str]:
    """Of the brokers this breach may flatten, the ones that can actually act.

    "Can act" means the account is reachable from this process at all — i.e. its
    API key is in the environment. Under the LEGACY sentinel the first keyed
    broker wins and the rest are dropped, which is exactly the old
    `if BYBIT_API_KEY: ... elif ALPACA_API_KEY: ...`. Under an explicit list
    every keyed broker acts, because the caller has told us they each hold part
    of the book that breached.

    Shared by check_and_kill (which flattens them) and run_standalone (which
    reports them) so the Actions summary cannot claim an account was flattened
    that check_and_kill never had the keys to touch.
    """
    armed = [b for b in wanted if os.environ.get(_FLATTEN_KEYS[b])]
    return armed[:1] if legacy else armed


def _session_total(j: dict) -> float:
    """The session P&L check_and_kill compares with its limit: vivek_guard's
    own window figure, set by `_book_market_journal`.

    Missing, junk, NaN or infinite counts as 0 (REFINE200 #19): `NaN >= -limit`
    is False, so one corrupt row did not disarm this switch, it FIRED it,
    flattening an account on garbage.
    """
    from .vivek_guard import _num
    return _num(j.get("session_usd"))


def check_and_kill(j: dict, dry_run: bool = False,
                   limit_usd: float | None = None, label: str = "session",
                   brokers: tuple[str, ...] | None = None) -> bool:
    """Return True if the kill switch fired (caller must abort new orders).

    j          — the session to judge: a bot-book slice already measured by
                 vivek_guard (`session_usd`, see `_book_market_journal`)
    limit_usd  — loss limit; defaults to the VIVEK daily limit
                 (`_vivek_daily_limit`, the figure run_standalone passes). It
                 was the retired scalp journal's SCALP_MAX_DAILY_LOSS until
                 2026-10-14 (REFINE200 #91).
    label      — names the P&L source in logs/alerts (e.g. "bot book [asx]").
    brokers    — WHICH ACCOUNTS THIS BREACH IS ALLOWED TO FLATTEN. None (the
                 default, and every pre-existing caller) keeps the old
                 behaviour exactly: try Bybit, else Alpaca. An explicit tuple
                 restricts it; an explicit EMPTY tuple flattens nothing.

    THE FLATTEN IS ACCOUNT-WIDE AND THE CHECK IS NOT (2026-07-28). run_standalone
    evaluates the bot book market by market and calls this once per market, but
    `close_all_positions()` does not take a market — it closes everything on the
    account. So an ASX breach used to liquidate the entire Bybit crypto book,
    which held none of the positions that lost the money and was inside its own
    limit. `brokers` is how the caller says which account actually holds the
    losing positions; config.VIVEK_KILL_SWITCH_BROKERS is the map.

    An empty tuple still ALERTS, still logs, still returns True. Not flattening
    is not the same as not firing: the breach is real, the caller must still
    abort new orders, and the operator must still hear about it. What changes is
    only that a paper market stops reaching for a live account.

    A limit of 0 (or less) is OFF, as it is in vivek_guard.check: it used to
    fire on any loss at all, i.e. flatten on the first red cent.
    """
    limit = _vivek_daily_limit() if limit_usd is None else float(limit_usd)
    total_session = _session_total(j)

    if limit <= 0 or total_session >= -limit:
        return False

    legacy  = brokers is None
    wanted  = _LEGACY_BROKERS if legacy else tuple(brokers)
    armed   = _armed_brokers(wanted, legacy)

    log.warning("KILL SWITCH TRIGGERED - %s P&L = $%.2f (limit -$%.2f)",
                label, total_session, limit)

    if dry_run:
        plan = "DRY RUN — not flattening."
    elif armed:
        plan = f"Flattening {', '.join(armed)} now."
    elif not wanted:
        plan = "No broker holds this market — nothing to flatten (paper book)."
    else:
        plan = f"No API keys for {', '.join(wanted)} — nothing was flattened."

    # Dispatch alert to all configured channels. Say what will ACTUALLY happen:
    # the old wording promised "Flattening all positions now" even on a paper
    # market with no broker and no keys, so the one message that has to be
    # trustworthy described an action that never occurred.
    try:
        from .alert_dispatch import send as _alert
        _alert(
            "kill_switch",
            f"Kill switch triggered — {label} P&L ${total_session:.2f}",
            f"Daily loss limit: -${limit:.2f}. {plan}",
        )
    except Exception as e:
        log.warning("could not send kill-switch alert: %s", e)

    if dry_run:
        log.info("kill-switch: dry_run=True - not flattening")
        return True

    for name in armed:
        _flatten(name)
    if not armed:
        log.warning("kill-switch: %s", plan)

    return True


def _bar_older_than_mark(frame, pos) -> bool:
    """True when `frame`'s newest bar is dated before the position's
    `last_mark_day`. Anything unreadable is False (the quote is used, as before)."""
    try:
        day = str((pos or {}).get("last_mark_day") or "")[:10]
        if not day or frame is None or not len(frame):
            return False
        return frame.index[-1].date().isoformat() < day
    except Exception:                                  # noqa: BLE001
        return False


def _live_marks(book: dict) -> dict:
    """(symbol, market) -> latest price for every open book position.

    Best-effort, batched (2026-07-20 Phase 4): the standalone
    check runs BETWEEN scans, and pricing open risk off the marks the runner
    stamped last scan meant a fast adverse move could stay invisible for up to
    an hour (crypto overnight/weekend especially). Daily bars: the last close
    IS the running candle for crypto and the delayed session price for stocks —
    exactly the freshness a scan run would have stamped at this moment.

    CRYPTO IS PRICED THROUGH `data.fetch` (2026-09-28, owner: "make the VIVEK
    crypto scan and paper bot go to the binance or bybit ... so it's all in
    SYNC"): the same exchange klines the scan marks the book with, so the
    loss check never measures a position on a different venue's print than
    the one that opened and stops it. Stocks stay one Yahoo batch.

    Returns {} on ANY failure so every caller falls back to the last-scan
    marks per position — the safety net can never end up WORSE than before.
    """
    open_pos = [p for p in book.get("open", []) if p.get("symbol")]
    if not open_pos:
        return {}
    try:
        from scanner import config
        from scanner.data import download, fetch, held_fetch_period, held_price_kwargs
        from scanner.vivek_journal import _current_price
        want = {}                                # yf ticker -> (symbol, market)
        for p in open_pos:
            m = p.get("market")
            if m in config.MARKETS:
                want[p["symbol"] + config.MARKETS[m].suffix] = (p["symbol"], m)
        if not want:
            return {}
        crypto = sorted(t for t, (_, m) in want.items() if m == "crypto")
        other = sorted(t for t in want if t not in crypto)
        frames = {}
        if other:
            frames.update(download(other, period="5d", retries=1))
        if crypto:
            # Each position must reproduce its OWN recorded history (a
            # day_marks anchor) or its last mark: a same-ticker token on any
            # venue must never reach the loss check (2026-09-28 reviews).
            hk = held_price_kwargs(open_pos)
            # The window must reach back to every anchor date (an old one =
            # the bot stopped marking, exactly when this check matters).
            frames.update(fetch("crypto", crypto, period=held_fetch_period(hk),
                                retries=1, **hk)[0])
        by_key = {}
        for p in open_pos:
            m = p.get("market")
            if m in config.MARKETS:
                by_key[(p["symbol"], m)] = p
        quotes = {}
        stale_quotes = 0
        for yf_t, key in want.items():
            px = _current_price(frames, yf_t)
            # NaN passes `px <= 0` AND the sanity ratio below (every NaN
            # comparison is False), so a NaN close on a forming bar used to
            # reach the loss check as a live quote (REFINE200 #19).
            if px is None or not math.isfinite(px) or px <= 0:
                continue
            # Mark-sanity filter (2026-07-21, Phase 6 P1): a split/bad print
            # must not fake-trigger the loss check either. A quote that moved
            # beyond the per-market sanity limit vs the runner's last ACCEPTED
            # mark is dropped -> that position falls back to its stamped mark.
            pos = by_key.get(key)
            # hc4-3 (owner, 2026-12-22): a stock quote whose newest bar is
            # dated BEFORE the day the runner last marked the position is an
            # older price than the mark it would replace (Yahoo serving a
            # stale batch). Keep the mark.
            if key[1] != "crypto" and _bar_older_than_mark(frames.get(yf_t), pos):
                stale_quotes += 1
                continue
            ref = (pos or {}).get("last_mark") or 0.0
            limit = (config.VIVEK_MARK_SANITY_PCT or {}).get(
                key[1], 0.0)
            if ref > 0 and limit > 0 and abs(px / ref - 1.0) > limit:
                log.warning("kill-switch: dropping SUSPECT quote for %s [%s]: "
                            "%.6g vs last mark %.6g (limit %.0f%%)",
                            key[0], key[1], px, ref, limit * 100)
                continue
            quotes[key] = px
        if stale_quotes:
            log.info("kill-switch: %d stock quote(s) older than the book's mark - "
                     "kept the mark", stale_quotes)
        return quotes
    except Exception as e:
        log.warning("kill-switch: live quote fetch failed (%s) - falling back "
                    "to last-scan marks", e)
        return {}


def _book_market_journal(book: dict, market: str, market_day: str,
                         quotes: dict | None = None) -> dict:
    """Measure ONE market's slice of the BOT BOOK the way the runner's guard does.

    TODAY MEANS A WINDOW (2026-10-14, REFINE200 #16). This used to hand
    check_and_kill each open position's WHOLE-LIFE P&L as "today" (its
    unrealised R from entry plus every partial it ever banked) and each of
    today's closes at its whole-life R -- the exact model vivek_guard dropped
    on 2026-07-28 (TOP100 #13/#14) because it arrived pre-breached: a position
    down 5R since June read as a 5R day, every half hour, until it closed. And
    on this switch a false breach is not a halted entry, it is a flatten.

    So the figure is now vivek_guard.session_pnl itself, for `market_day`:
      * each open position is a COPY given the runner's own day reference
        (vivek_run._stamp_day_ref, which never overwrites one a run already
        wrote) -- between the day's first run and midnight the runner has
        stamped it; before that first run the copy gets exactly the stamp that
        run will write, the mark carried in from the last run;
      * priced at its live quote where `quotes` has one, else at its last-scan
        mark (`last_mark`), the fallback the runner's own restamp uses;
      * today's closes through the same closed-leg window.
    The book itself is never touched (this job commits nothing anyway).

    Only the MEASURED figure is acted on. A position with neither a quote nor a
    mark is left out (named in `guard["unpriced"]`), not valued at its stop:
    halting new entries on a blind spot is the runner guard's job (#15), and
    flattening an account on one is not this switch's.

    Returns {"session_usd", "guard" (the full session_pnl dict), "positions",
    "live_marks"}; check_and_kill reads `session_usd`.
    """
    import copy

    from scanner.broker import vivek_run as vr

    from . import vivek_guard
    open_rows, marks, live_n = [], {}, 0
    for p in book.get("open", []):
        if p.get("market") != market:
            continue
        row = copy.deepcopy(p)
        vr._stamp_day_ref(row, market_day, None)
        open_rows.append(row)
        sym = row.get("symbol")
        q = (quotes or {}).get((sym, market))
        if q is not None:
            marks[sym] = q
            live_n += 1
        else:
            marks[sym] = vr._book_mark(row)
    closed = [t for t in book.get("closed", []) if t.get("market") == market]
    pnl = vivek_guard.session_pnl({"open": open_rows, "closed": closed}, market,
                                  market_day, marks.get)
    return {"session_usd": pnl["session_usd"], "guard": pnl,
            "positions": len(open_rows), "live_marks": live_n}


def _note_session(out: dict, market: str, j: dict, limit: float) -> None:
    """Record the two numbers check_and_kill is about to compare for `market`,
    for the run's verdict file (_write_result) -- REPORT ONLY (2026-12-22).

    Nothing reads `out["sessions"]` to decide anything, and it cannot cost a
    market its check: whatever goes wrong here is logged and swallowed, and
    the decision is made from `j` and `limit` on the lines that follow,
    exactly as before.
    """
    try:
        out.setdefault("sessions", {})[market] = {
            "session_usd": _session_total(j), "limit_usd": limit}
    except Exception as e:      # a report must never stand between a breach and the switch
        log.warning("kill-switch: could not record the %s session figure for "
                    "the verdict file: %s", market, e)


def run_standalone(dry_run: bool = False) -> dict:
    """Check the BOT BOOK — the one-and-only track record — per market.

    Rewritten 2026-07-20 (review C5): the old version read the retired scalp
    journal, whose file no longer exists — session P&L was always $0.00 and
    the switch could never fire. It now reads journal/vivek_bot_book.json and
    applies the same per-market limit the runner's own guard uses
    (VIVEK_BOT_MAX_DAILY_LOSS_PCT of VIVEK_BOT_ACCOUNT_EQUITY), to the same
    session figure the runner's guard computes (vivek_guard.session_pnl over
    the market-local day; see _book_market_journal, REFINE200 #16).
    Returns {"triggered": [markets], "checked": [markets], "flattened": [brokers]},
    plus "unreadable" (the error) when the book could not be read, in which
    case nothing was checked and all three lists are empty. "sessions"
    (2026-12-22) is the figure each market was judged on, {market:
    {"session_usd", "limit_usd"}}: a REPORT of the numbers already compared
    (the watchdog's red-run message quotes them), read by nothing that decides.

    EACH BROKER IS FLATTENED AT MOST ONCE PER RUN (2026-07-28). The loop calls
    check_and_kill once per market and the flatten is account-wide, so two
    markets mapped to the same broker used to mean two full cancel-all +
    close-all cycles against the same account, the second one racing the first's
    reduce-only orders. `done` makes the second breach alert and count as
    triggered without re-flattening an account that is already flat. Only
    ATTEMPTED brokers are recorded, and never under --dry-run, so a dry pass
    still reports what each market would have reached for.
    """
    import datetime as dt
    import json
    from zoneinfo import ZoneInfo

    from scanner import config
    from scanner.broker.vivek_run import BOOK_FILE

    book = {"open": [], "closed": []}
    if BOOK_FILE.exists():
        try:
            book = json.loads(BOOK_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            # Fail LOUD (C2 spirit): an unreadable track record must alert,
            # and must never be judged as an EMPTY book, which reads as "OK".
            log.error("kill-switch: could not read bot book (%s)", e)
            try:
                from .alert_dispatch import send as _alert
                _alert("scan_error", "Kill-switch could not read the bot book",
                       f"{BOOK_FILE}: {e} - loss guard is flying blind until fixed.")
            except Exception:
                pass
            return {"triggered": [], "checked": [], "flattened": [],
                    "unreadable": f"{type(e).__name__}: {e}"}
    else:
        log.warning("kill-switch: no bot book at %s yet - nothing to guard", BOOK_FILE)

    # Live re-pricing (2026-07-20 Phase 4): between scans the stamped marks can
    # be up to an hour old — exactly the window this standalone check exists to
    # cover. One batched fetch; empty dict on failure = last-scan marks.
    quotes = _live_marks(book)
    if book.get("open"):
        log.info("kill-switch: live quotes for %d/%d open position(s); "
                 "the rest use last-scan marks", len(quotes), len(book["open"]))

    limit = _vivek_daily_limit()
    routing = config.VIVEK_KILL_SWITCH_BROKERS or {}
    out = {"triggered": [], "checked": [], "flattened": [], "sessions": {}}
    done: set[str] = set()
    for market, mkt in config.MARKETS.items():
        market_day = dt.datetime.now(ZoneInfo(mkt.timezone)).strftime("%Y-%m-%d")
        j = _book_market_journal(book, market, market_day, quotes=quotes)
        out["checked"].append(market)
        _note_session(out, market, j, limit)

        if market in routing:
            brokers = tuple(b for b in routing[market] if b not in done)
        else:
            # Unmapped market: keep the old flatten-everything behaviour rather
            # than silently leaving it unguarded, and say so loudly enough that
            # whoever added the market fixes the map.
            log.warning("kill-switch: market %r is not in VIVEK_KILL_SWITCH_BROKERS "
                        "- falling back to the account-wide flatten", market)
            brokers = None

        if check_and_kill(j, dry_run=dry_run, limit_usd=limit,
                          label=f"bot book [{market}]", brokers=brokers):
            out["triggered"].append(market)
            # Record what check_and_kill could ACTUALLY reach, not what the map
            # pointed at: a mapped broker with no API key in this environment
            # was never touched, and the run summary must not say it was.
            if not dry_run:
                hit = _armed_brokers(
                    _LEGACY_BROKERS if brokers is None else brokers,
                    brokers is None)
                done.update(hit)
                out["flattened"].extend(b for b in hit if b not in out["flattened"])
        else:
            log.info("kill-switch OK [%s] - session P&L $%.2f / limit -$%.2f "
                     "(%d open, %d live-priced, %d unpriced)",
                     market, _session_total(j), limit, j.get("positions", 0),
                     j.get("live_marks", 0), len(j["guard"].get("unpriced") or []))
    return out


def _write_step_summary(result: dict, dry_run: bool) -> None:
    """Put a fired kill switch on the Actions run page, not just in the log.

    THE FIRING LEAVES NO OTHER TRACE (2026-07-28). This workflow holds
    `permissions: contents: read` and has no commit step, so nothing it learns
    reaches the repo; the book is not stamped, no state file is written, and
    `run_standalone` returns to a `__main__` that discarded its result. Until
    today the alert was the ONLY output, and the alert had no secrets exported
    (see the env block in kill_switch.yml), so a fired switch was a green run
    with a warning buried 300 lines into a collapsed step. A green run that
    flattened the account and a green run that found nothing looked identical
    from the Actions list, which is the only place anyone looks.

    Deliberately NOT made to fail the job: firing is the safety net WORKING,
    and a red run here would train the eye to ignore red on the one workflow
    where red must mean something. The summary is the signal -- and, since
    2026-12-22, so is ONE red run per episode from the workflow's separate
    watchdog-alarm job (see _write_result): with no alert channel configured a
    summary on a green run reached nobody. This job itself still ends green.

    Deliberately does NOT halt the next scan either — `vivek_run`'s own
    `vivek_guard` owns that, in the book, per market. Wiring this into entry
    decisions changes which trades get taken and is the owner's call.
    """
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    fired = result.get("triggered") or []
    try:
        with open(path, "a", encoding="utf-8") as fh:
            if result.get("unreadable"):
                fh.write("Kill switch could not read the bot book. Nothing was "
                         f"checked: {result['unreadable']}\n")
            elif fired:
                fh.write("## KILL SWITCH TRIGGERED\n\n")
                fh.write(f"Markets: **{', '.join(fired)}**\n\n")
                flat = result.get("flattened") or []
                if dry_run:
                    fh.write("Dry run - nothing was flattened.\n")
                else:
                    fh.write(
                        f"Broker flatten + cancel-all attempted on: "
                        f"**{', '.join(flat)}**.\n" if flat else
                        "NO BROKER WAS FLATTENED - the breached market(s) are "
                        "paper-only, or the mapped broker has no API keys set "
                        "here. See `VIVEK_KILL_SWITCH_BROKERS`.\n"
                    )
                    fh.write(
                        "\nThe PAPER BOOK IS UNCHANGED - it still shows these "
                        "positions open, and the next scan is governed by "
                        "`vivek_guard`, not by this run.\n"
                    )
                fh.write(f"\nChecked: {', '.join(result.get('checked') or [])}\n")
            else:
                fh.write(
                    f"Kill switch OK - no market breached "
                    f"({', '.join(result.get('checked') or []) or 'none'} checked).\n"
                )
    except Exception as e:      # a summary must never break the safety net
        log.warning("kill-switch: could not write step summary: %s", e)


def _write_result(result: dict, dry_run: bool, now=None) -> None:
    """Leave this check's verdict for the NEXT STEP of the same job (2026-12-22).

    A fired switch was a green run with an annotation, and with no alert
    channel configured that reached nobody (game plan phase 2). The watchdog
    step that follows in kill_switch.yml can raise a red run, once per
    episode, from a separate job -- but it has to be told, and this job
    commits nothing. So when the KILL_SWITCH_RESULT env var names a file
    (kill_switch.yml sets it on the `check` job; unset anywhere else, which
    makes this a no-op) the verdict is written there: when, dry or live, the
    markets checked / triggered, the brokers flattened, the unreadable-book
    error if any, and the session figure each market was judged on.

    REPORT ONLY. The file says what this check already decided; nothing reads
    it back to decide anything, here or in the trade path. It is .cache/
    scratch (gitignored), written atomically, and a failure to write it is
    logged and swallowed: the hand-off must never break the safety net.
    """
    path = (os.environ.get("KILL_SWITCH_RESULT") or "").strip()
    if not path:
        return
    try:
        import datetime as dt

        from scanner.output import write_json
        p = pathlib.Path(path)
        stamp = now or dt.datetime.now(dt.timezone.utc)
        write_json(p if p.is_absolute() else ROOT / p, {
            "at": stamp.isoformat(timespec="seconds"),
            "dry_run": bool(dry_run),
            "checked": list(result.get("checked") or []),
            "triggered": list(result.get("triggered") or []),
            "flattened": list(result.get("flattened") or []),
            "unreadable": result.get("unreadable") or None,
            "sessions": dict(result.get("sessions") or {}),
        })
    except Exception as e:      # the hand-off must never break the safety net
        log.warning("kill-switch: could not write the verdict file: %s", e)


def main(argv: list[str] | None = None) -> int:
    """The CLI kill_switch.yml runs. Extracted from the bare ``__main__``
    block 2026-08-20 so the entrypoint the workflow actually invokes can be
    driven by tests (the vivek_run.main / watchdog.main pattern) — the body
    is the old block verbatim, plus an explicit ``return 0``: the run stays
    GREEN even when the switch fires, per _write_step_summary's doctrine
    (firing is the safety net WORKING; the summary + ::error:: annotation
    are the signal, never a red job). The red run a fire now raises
    (2026-12-22) comes from the watchdog step reading _write_result's file,
    through the workflow's separate watchdog-alarm job; this exit code is
    still 0."""
    import argparse
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S UTC",
    )
    p = argparse.ArgumentParser(description="Run the daily-loss kill-switch check")
    p.add_argument("--dry-run", action="store_true", help="Log only, don't flatten")
    args = p.parse_args(argv)
    _result = run_standalone(dry_run=args.dry_run)
    _write_step_summary(_result, args.dry_run)
    _write_result(_result, args.dry_run)
    if _result.get("triggered"):
        # ::error:: so it surfaces in the Actions UI annotation rail even when
        # the job stays green. See _write_step_summary for why it stays green.
        print("::error::KILL SWITCH TRIGGERED for: "
              + ", ".join(_result["triggered"]))
    if _result.get("unreadable"):
        # Green as well: the watchdog is the next step of this same job.
        print("::error::kill switch could not read the bot book - nothing was "
              f"checked ({_result['unreadable']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
