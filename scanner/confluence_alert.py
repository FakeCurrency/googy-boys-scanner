"""Multi-lens confluence alert engine.

When the same name has ACTIVE, direction-aligned setups on more than one
lens (VIVEK 200-SMA reaction · PhaseMap trap/displacement · Specs volume
breakout), record it: the ALERTS page log is the durable record, and the
delivery state tracks what a push channel owes the owner. Mirrors the
frontend's PM.loadConfluence exactly.

    python -m scanner.confluence_alert            # all markets
    python -m scanner.confluence_alert --dry-run  # preview, write nothing new

DELIVERY REMOVED 2026-08-27 (owner ruling: "get rid of the discord aspect,
I will work on implementing something new in the future"). The Discord
webhook post is gone; everything below it survives on purpose:
  * State-deduped (journal/confluence_state.json): an alignment is owed one
    ping, when it first appears — and again only if it UPGRADES (2-lens ->
    3-lens) or fully lapses and later re-forms. Undelivered alignments are
    recorded with NEGATIVE counts (see build_state), exactly as the old
    "webhook not configured" branch did — so the first run after the next
    channel lands pings everything still current, with nothing burned.
  * The lens threshold (config.CONF_ALERT_MIN_LENSES) is the only gate on
    what counts as push-worthy. A WATCHLIST-AWARE bypass let starred names
    and open manual positions ping below it; both the stars and the synced
    journal they lived in were removed 2026-09-21, and it went with them.
  * The ALERTS page log (append_history) is written for EVERY new alignment
    regardless of the push threshold — and the daily edge pipeline ingests
    it, so it must keep being written.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
from zoneinfo import ZoneInfo

from . import config, output

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "public" / "data"
STATE_FILE = ROOT / "journal" / "confluence_state.json"
HISTORY_FILE = DATA / "phasemap" / "alert_history.json"
HISTORY_CAP = 800

MARKETS = ("asx", "nasdaq", "crypto")
PM_ACTIVE = {"SWEPT", "DISPLACED", "RUNNING"}


def _read(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def compute_alignments(market: str) -> list[dict]:
    """Direction-aware 2+ lens alignments for one market (frontend mirror)."""
    vivek = _read(DATA / f"{market}_vivek.json")
    pm = _read(DATA / "phasemap" / market / "latest.json")
    spec = _read(DATA / f"{market}_spec.json")

    entries: dict[str, dict] = {}
    # The VIVEK row's research context AT THE MOMENT the alignment is seen
    # (REFINE200 #139): the edge ledger copies it from the history entry. Its
    # own later join could only match the ONE scan on disk on the alert's own
    # day, and the daily run lands after the next ASX session's first scan,
    # so ~2/3 of ASX ledger rows froze blank. Same session, no look-ahead.
    context: dict[str, dict] = {}

    def ent(t):
        return entries.setdefault(t, {"long": {}, "short": {}})

    for r in (vivek or {}).get("results", []):
        side = "short" if str(r.get("dir", "LONG")).upper() == "SHORT" else "long"
        ent(r["symbol"])[side]["VIVEK"] = f"VIVEK {r.get('grade', '')}".strip()
        context[r["symbol"]] = {k: r[k] for k in ("grade_raw", "score", "is_product")
                                if r.get(k) is not None}
    for r in (pm or {}).get("results", []):
        if r.get("state") not in PM_ACTIVE:
            continue
        side = "short" if r.get("direction") == "bearish" else "long"
        label = f"PHASEMAP {r['state']}" + (f" {r['tier']}" if r.get("tier") else "")
        ent(r["ticker"])[side]["PHASEMAP"] = label
    for r in (spec or {}).get("results", []):
        ent(r["symbol"])["long"]["SPECS"] = f"SPECS {r.get('grade', '')}".strip()

    out = []
    for ticker, e in entries.items():
        side = "long" if len(e["long"]) >= len(e["short"]) else "short"
        lenses = e[side]
        if len(lenses) < 2:
            continue
        out.append({
            "market": market, "ticker": ticker, "side": side,
            "count": len(lenses),
            "lenses": sorted(lenses),                 # e.g. ["PHASEMAP", "VIVEK"]
            "labels": [lenses[k] for k in sorted(lenses)],
            **({"context": context[ticker]} if context.get(ticker) else {}),
        })
    out.sort(key=lambda x: (-x["count"], x["ticker"]))
    return out


def _utcnow() -> dt.datetime:
    """The clock waits_for_final_bar reads (one place, so a test can set it)."""
    return dt.datetime.now(dt.timezone.utc)


def waits_for_final_bar(market: str, generated_at, now: dt.datetime | None = None) -> bool:
    """Is this market's VIVEK scan one its alerts must not be logged off
    (hc4-4, owner 2026-12-24, item 12b)? True only when ALL of these hold:

      * the market is named in config.CONF_ALERT_WAIT_BAR_FINAL;
      * the scan is stamped, on the market's own clock, at or after the bell
        and before the daily bar is final (config.BAR_FINAL);
      * that stamp is from the market's CURRENT day; and
      * the clock NOW (`now`, default the real one) is before bar-final.

    So a stamp from an earlier day never waits (its bar has long been final:
    the overnight pass must log it), and nor does a pass that runs once the
    bar is final. A stamp that does not read, or a market with no session or
    no bar-final time, never waits: the pass runs as before."""
    if market not in tuple(config.CONF_ALERT_WAIT_BAR_FINAL or ()):
        return False
    sess, final = config.VIVEK_JOURNAL_SESSION.get(market), config.BAR_FINAL.get(market)
    if not sess or not final:
        return False
    try:
        zone = ZoneInfo(final[0])
        at = dt.datetime.fromisoformat(str(generated_at))
        if at.tzinfo is None:
            return False
        at = at.astimezone(zone)
        now = _utcnow() if now is None else now
        if now.tzinfo is None:
            return False
        now = now.astimezone(zone)
    except (TypeError, ValueError):
        return False
    final_min = final[1] * 60 + final[2]
    cur = at.hour * 60 + at.minute
    if not (sess[2] * 60 + sess[3] <= cur < final_min):
        return False
    return at.date() == now.date() and now.hour * 60 + now.minute < final_min


def _state_key(a: dict) -> str:
    return f"{a['market']}:{a['ticker']}:{a['side']}"


def diff_new(alignments: list[dict], state: dict) -> list[dict]:
    """New or upgraded alignments vs the saved state (for the ALERTS-page log).

    State values are SIGNED (see build_state): the magnitude is the last count
    this layer has SEEN, so history compares against abs(prev) — an alignment
    persisting at the same count is not news, whether or not it was posted.
    """
    return [a for a in alignments if a["count"] > abs(state.get(_state_key(a), 0))]


def build_state(alignments: list[dict], state: dict, posted_keys: set[str]) -> dict:
    """Next state. Lapsed keys are pruned so a re-formed alignment pings again.

    SIGNED COUNTS (2026-07-29): +count means "this count was actually POSTED",
    -count means "seen for the history log, but never delivered". The old state
    recorded a bare +count for EVERYTHING current — including 2-lens alignments
    that were below the push threshold (CONF_ALERT_MIN_LENSES) and not
    watchlisted.
    That burned the count: star the name a day later and `count > prev` is
    `2 > 2` — the ping the watchlist bypass exists for can never fire. The
    webhook secret already had exactly this protection ("don't mark as seen").
    (The watchlist bypass itself was removed with the manual journal on
    2026-09-21; the signed state stays, because a logged-but-undelivered
    alignment must still ping when it upgrades.)

    Pre-fix state files hold bare positive counts, which read as "posted" —
    correct for everything at/above the threshold, conservative (no
    retroactive ping) for the sub-threshold entries burned before the fix.
    """
    out = {}
    for a in alignments:
        key = _state_key(a)
        prev = state.get(key, 0)
        if key in posted_keys:
            out[key] = a["count"]                    # delivered at this count
        elif abs(prev) == a["count"]:
            out[key] = prev                          # unchanged — keep its sign
        else:
            out[key] = -a["count"]                   # seen, not delivered
    return out


def _market_tz(market: str):
    m = config.MARKETS.get(market)
    return ZoneInfo(m.timezone) if m else dt.timezone.utc


def _entry_session_day(e: dict) -> str:
    """A stored history entry's date in ITS market's calendar, for dedup.

    Dedup runs on the MARKET's calendar date, not UTC's: one AEDT ASX session
    runs 23:00–05:00 UTC — two UTC dates — so a UTC day key can log the same
    alignment twice per session (one session-day per market-local calendar day).
    The stored `date` field stays a UTC timestamp; BOTH sides of the comparison
    convert to the market's day, or the boundary hour would just move instead
    of closing."""
    try:
        stamp = dt.datetime.fromisoformat(str(e.get("date", "")))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=dt.timezone.utc)
        return stamp.astimezone(_market_tz(str(e.get("market", "")))).strftime("%Y-%m-%d")
    except ValueError:
        return str(e.get("date", ""))[:10]         # unparseable → old behaviour


def append_history(fresh: list[dict]) -> None:
    """Site-side alert log (public/data/phasemap/alert_history.json) — push
    pings scroll away; the ALERTS page doesn't. Written for EVERY new
    alignment regardless of the push threshold, deduped per market-day.
    The edge pipeline ingests this file daily — it must keep being written."""
    if not fresh:
        return
    try:
        hist = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        hist = {}
    entries = hist.get("entries", [])
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    seen = {(_entry_session_day(e), e.get("market"), e.get("ticker"),
             e.get("side"), e.get("count")) for e in entries}
    for a in fresh:
        key = (dt.datetime.now(_market_tz(a["market"])).strftime("%Y-%m-%d"),
               a["market"], a["ticker"], a["side"], a["count"])
        if key in seen:
            continue
        entries.insert(0, {"date": now, "market": a["market"], "ticker": a["ticker"],
                           "side": a["side"], "count": a["count"],
                           "lenses": a["lenses"], **(a.get("context") or {})})
    # TOP100 #64 — atomic + NaN-safe
    output.write_json(HISTORY_FILE, {"entries": entries[:HISTORY_CAP]},
                      indent=1, newline=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="confluence alert")
    ap.add_argument("--market", default="all")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    markets = MARKETS if args.market == "all" else tuple(args.market.split(","))

    # hc4-4, item 12b: a market whose scan is stamped after the bell and
    # before its bar is final sits this pass out. Its alignments are not
    # computed and its state keys are kept, exactly like a market this run was
    # not asked for; the closing scan's pass logs what still aligns.
    waiting = tuple(m for m in markets if waits_for_final_bar(
        m, (_read(DATA / f"{m}_vivek.json") or {}).get("generated_at")))
    for m in waiting:
        print(f"confluence: {m} scan is from after the bell and before the bar is final - "
              f"its alerts wait for the closing scan")
    markets = tuple(m for m in markets if m not in waiting)

    alignments = []
    for m in markets:
        alignments.extend(compute_alignments(m))
    state = {}
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    fresh = diff_new(alignments, state)
    # Only alignments at/above the lens threshold are push-worthy (default:
    # triples only). The site still shows every 2-lens alignment visually —
    # state tracks them all (signed, see build_state), so a 2->3 upgrade
    # always earns a ping.
    min_lenses = config.CONF_ALERT_MIN_LENSES
    # THE WATCHLIST BYPASS IS GONE (2026-09-21). Starred names and open manual
    # positions used to ping at 2 lenses even while the channel was
    # triples-only, read from the synced journal via GBS_SYNC_CODE. Both the
    # stars and that journal were removed with the manual side, so the
    # threshold is now the only gate. The SIGNED state below is untouched and
    # still matters: a 2-lens alignment logged but never delivered keeps a
    # negative count, so a later upgrade to 3 still pings.
    to_post = [a for a in alignments
               if a["count"] >= min_lenses
               and a["count"] > state.get(_state_key(a), 0)]
    print(f"confluence: {len(alignments)} active, {len(fresh)} new/upgraded, "
          f"{len(to_post)} to post (>= {min_lenses} lenses)")
    if not args.dry_run:
        append_history(fresh)   # the ALERTS page log — independent of any push
    # DELIVERY REMOVED 2026-08-27 (owner ruling). No payload is built and no
    # webhook is read; push-worthy alignments are printed for the run log and
    # the state is saved with NO posted keys, so build_state records each one
    # as seen-but-undelivered (negative count). That is deliberately the same
    # path the old "webhook not configured" branch took: the first run after
    # the replacement channel lands finds `count > signed prev` true for
    # everything still current and pings the lot, with nothing burned.
    for a in to_post:
        print(f"confluence: push-worthy (undelivered) {a['market']}:"
              f"{a['ticker']} {a['side'].upper()} {a['count']}-lens - "
              f"{' + '.join(a['labels'])}")
    if args.dry_run:
        return 0
    # A one-market run keeps the other markets' keys: dropped, the next full run
    # would log every one of their alignments again as new.
    kept = {k: v for k, v in state.items() if k.split(":", 1)[0] not in markets}
    _save_state_if_changed(state, {**kept, **build_state(alignments, state, set())})
    return 0


def _save_state_if_changed(old: dict, new: dict) -> None:
    if old != new:
        output.write_json(STATE_FILE, new, sort_keys=True, newline=True)


if __name__ == "__main__":
    raise SystemExit(main())
