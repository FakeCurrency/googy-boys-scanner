#!/usr/bin/env python3
"""Confluence edge report (2026-08-20, edge-research batch Task 1).

Answers, on demand and with growing precision as data/alert_forward_returns.json
matures: DO MULTI-LENS ALIGNED ALERTS PREDICT FORWARD RETURNS — and how do they
compare against plain single-lens A+ setups?

Two modes:
  python scripts/alert_edge_report.py                # ledger-only cohort stats
  python scripts/alert_edge_report.py --baseline     # + the A+ comparison, built
                                                     # from git history's committed
                                                     # <m>_prices.json snapshots

READ-ONLY RESEARCH. Writes nothing, changes nothing about how alerts are
generated, graded or displayed. Not imported by the engine.

METHOD NOTES (the parts that keep the numbers honest):
  * Returns are SIGNED by the alert's side: long -> +r, short -> -r, so "edge"
    always means "return in the called direction". Raw moves are in the ledger.
  * The ledger's returns are daily closes (alert_returns.py): Yahoo for
    stocks, an exchange or Yahoo for crypto (the row's `price_source`). The
    --baseline comparison instead prices BOTH cohorts from the same committed
    scan snapshots (last <m>_prices.json commit of each session day), because a
    cohort comparison across two different price sources measures the sources.
  * DEDUP: the same name re-aligns day after day while the setup lasts.
    Counting every re-fire pseudo-replicates one bet; the dedup view keeps
    only the FIRST occurrence per (market, ticker, side). Both views print.
  * Right-censoring: a base day within H sessions of the newest snapshot has
    no forward price yet and is skipped (counted, not hidden).
  * SE printed beside every mean; buckets under MIN_N are labelled too-thin
    rather than reported as findings.
  * EXCLUSIONS ARE COUNTED, never silent (REFINE200 #140, 2026-10-14):
    clean() leaves out of every statistic (a) a Saturday/Sunday-dated stock
    row that duplicates another row of the same name and side on the same
    session's base bar (the weekend heal-scan and nightly-alert copies), and
    (b) a legacy crypto row priced from Yahoo's same-ticker STRANGER (no
    price_source; base_close more than EDGE_CRYPTO_WRONG_TOKEN_FACTOR away
    from the coin's current scan price - JUP at $0.0003). The rows stay in
    the ledgers; only the summary statistics skip them, and say how many.
  * EXCESS (REFINE200 #28): rows stamped since 2026-10-14 carry `bench`, the
    market benchmark over the same bars; excess = signed(fwd - bench). It is
    printed with its own n, which starts small and only grows.
  * Sectors are folded to the 11 GICS sectors for analysis only
    (config.EDGE_SECTOR_ALIASES, REFINE200 #40); the bot's labels are untouched.
  * BOT SETUPS (2026-12-22): the A+ longs that sat in one of the bot's live
    cells on a level its level gate allows, read off two facts frozen on the
    roster row (`armed_plans`, `level_tf`: edge_rosters.py) under the bot's
    CURRENT tables in config - so the cut follows a rule change by itself,
    and the weeks before a change are a look back, not a forward test of it.
    WHAT A ROW CAN TELL: the alignment ledger carries no timeframe, entry
    type or level at all; a roster row carries them only when filed once
    edge_rosters.py stamped them (late December 2026) or backfilled from its
    own scan, and never before 2026-10-14. Rows that cannot tell are counted
    and left out; their nearest cut is the High-conviction tag by rule (any
    cell, any level). It is the SETUP, not the bot's trade: A+ only (the bot
    also takes A: 40 of its 130 long entries from 14 Oct to 22 Dec 2026),
    the session's CLOSING scan (the bot acts on the hourly ones, and by the
    close a plan's trigger can read differently: of the 90 A+ entries, 49
    had the name in that day's roster and 37 of those carried the entry's
    own plan; measured once, on a backfilled copy), close-to-close moves, no
    fill, stop, target or time stop and none of the bot's other gates (the
    published plans carry no price levels, so not even "a complete plan").
    A product in a cell is not a bot setup and counts with the other A+
    longs. Each name counts at its first sighting in the line's own group, so
    the first week whose rows can tell is a backlog of names already
    mid-setup.
  * BY ISO WEEK (2026-12-22): the same rows as the headline lines (each name
    once, at its first sighting), filed under the ISO week of the session
    they were flagged in, one row per week. Rows flagged in one week share
    the market's weather, so the row-count SE beside a pooled mean is too
    small: clustered_se() is the SE of the SAME mean with the weeks as the
    independent draws (cluster-robust, with the G/(G-1) factor for few
    weeks). A 20-session move spans four weeks, so neighbouring weeks still
    overlap and even that SE is on the small side.
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import statistics as st
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scanner import config                                          # noqa: E402
from scripts._edge_common import (                                  # noqa: E402
    base_day_for, load_sectors, read_shards)

LEDGER = os.path.join(ROOT, "data", "alert_forward_returns.json")
CRYPTO_PRICES = os.path.join(ROOT, "public", "data", "crypto_prices.json")
MIN_N = 10
HORIZONS = ("5", "10", "20")
MARKETS = ("asx", "nasdaq", "crypto")
SECTOR_ALIASES = dict(config.EDGE_SECTOR_ALIASES)
WRONG_TOKEN_FACTOR = float(config.EDGE_CRYPTO_WRONG_TOKEN_FACTOR)
# The High-conviction rule a legacy roster row (no `hc_rule` stamp) was
# judged under, by base_day. The rule changed 2026-09-20; the run that filed
# a day landed hours after it, so the two weekend days either side of the
# change cannot be attributed and read as "unknown" (their hiconv rate already
# matches the new rule's). Rows filed since 2026-10-14 carry the stamp.
HC_RULE_RETIRED = "retired 2026-09-20: 1W reclaim, A/A+ or >=2 structural TPs"
HC_RULE_FOUR_CELL = "cells=1W:reclaim/break;3D:reclaim;1D:break grades=A+/A"
HC_RULE_UNKNOWN = "unknown (filed across the 2026-09-20 change)"


def signed(ret, side):
    """Edge return: positive means the move went the alert's way."""
    if ret is None:
        return None
    return ret if side == "long" else -ret


def cohort_stats(values):
    """(n, mean, se, median, win_rate) for a list of signed returns."""
    vals = [v for v in values if v is not None]
    n = len(vals)
    if n == 0:
        return {"n": 0}
    mean = st.mean(vals)
    se = (st.pstdev(vals) / math.sqrt(n)) if n > 1 else float("nan")
    return {"n": n, "mean": mean, "se": se, "median": st.median(vals),
            "win": sum(1 for v in vals if v > 0) / n}


def fmt(s, label):
    if s["n"] == 0:
        return f"{label}: n=0"
    se = f"{s['se']*100:.2f}pp" if s["se"] == s["se"] else "n/a"     # one row has no SE
    line = (f"{label}: n={s['n']:4d}  mean={s['mean']*100:+.2f}%"
            f" (SE {se})  median={s['median']*100:+.2f}%"
            f"  win={s['win']*100:.0f}%")
    if s["n"] < MIN_N:
        line += "   [TOO THIN - not a finding]"
    return line


def dedup_first(rows, key=lambda x: (x["market"], x["ticker"], x["side"])):
    """First occurrence per identity, in base-day order."""
    seen, out = set(), []
    for x in sorted(rows, key=lambda x: x.get("base_day") or x.get("day") or ""):
        k = key(x)
        if k in seen:
            continue
        seen.add(k)
        out.append(x)
    return out


def crypto_prices(path=None):
    """{coin: current price} from the crypto scan's slim prices (read only)."""
    try:
        with open(path or CRYPTO_PRICES, encoding="utf-8") as fh:
            p = json.load(fh).get("prices") or {}
        return p if isinstance(p, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def wrong_token(e, prices):
    """A legacy crypto row (no price_source: stamped from Yahoo <SYM>-USD)
    whose base is a different instrument from the coin the scan prices."""
    if e.get("market") != "crypto" or e.get("price_source"):
        return False
    base, now = e.get("base_close"), prices.get(e.get("ticker"))
    if not (isinstance(base, (int, float)) and base > 0 and isinstance(now, (int, float)) and now > 0):
        return False
    r = base / now
    return r > WRONG_TOKEN_FACTOR or r < 1.0 / WRONG_TOKEN_FACTOR


def clean(rows, prices=None):
    """(kept rows, {reason: count}) - the rows every statistic reads.

    weekend_duplicates: a Saturday/Sunday-dated row on a stock market whose
    (market, ticker, side) also has a row on the same session (its Sat/Sun
    rolled to Monday) - a weekday row wins; among weekend-only copies the
    earliest day's rows stay. They shared one base bar, so nothing measured
    is lost. crypto_wrong_token: see wrong_token()."""
    prices = crypto_prices() if prices is None else prices
    groups = collections.defaultdict(list)
    for e in rows:
        groups[(e.get("market"), e.get("ticker"), e.get("side"),
                base_day_for(e.get("base_day"), e.get("market")))].append(e)
    drop = set()
    for (_m, _t, _s, session), g in groups.items():
        days = {e.get("base_day") for e in g}
        if len(days) < 2:
            continue
        keep_day = session if session in days else min(days)
        drop.update(id(e) for e in g if e.get("base_day") != keep_day)
    counts = {"weekend_duplicates": len(drop), "crypto_wrong_token": 0}
    kept = []
    for e in rows:
        if id(e) in drop:
            continue
        if wrong_token(e, prices):
            counts["crypto_wrong_token"] += 1
            continue
        kept.append(e)
    return kept, counts


def excess(e, h):
    """Signed excess return at horizon h (the move beyond the market's, in
    the called direction), or None when the row carries no benchmark."""
    f, b = (e.get("fwd") or {}).get(h), (e.get("bench") or {}).get(h)
    if f is None or b is None:
        return None
    return signed(f - b, e.get("side"))


def norm_sector(label):
    """A sector label folded to its GICS sector (analysis only)."""
    s = (label or "").strip()
    return SECTOR_ALIASES.get(s, s) or "(no sector)"


def sector_of(e, sectors):
    """The row's own frozen sector, else today's lookup - folded."""
    return norm_sector(e.get("sector") or sectors.get((e.get("market"), e.get("ticker")), ""))


def hc_rule_of(e):
    """The High-conviction rule a roster row's `hiconv` was judged under."""
    if e.get("hc_rule"):
        return e["hc_rule"]
    day = str(e.get("base_day") or "")
    if day <= "2026-09-18":
        return HC_RULE_RETIRED
    if day <= "2026-09-20":
        return HC_RULE_UNKNOWN
    return HC_RULE_FOUR_CELL


# ── by ISO week, and the week-clustered SE ───────────────────────────────────

def iso_week(day):
    """'2026-W43' for an ISO date, None when it cannot be read."""
    try:
        year, week, _ = dt.date.fromisoformat(str(day)[:10]).isocalendar()
    except ValueError:
        return None
    return f"{year}-W{week:02d}"


def week_of(e):
    """The ISO week a row is filed under: the week of the session whose close
    is its base (a weekend stock row rolls to Monday, as it was measured)."""
    return iso_week(base_day_for(e.get("base_day"), e.get("market")))


def clustered_se(groups):
    """SE of the mean of every value in `groups` (one list per cluster) when
    the CLUSTERS, not the rows, are the independent draws: the cluster-robust
    sandwich for a mean, sqrt(G/(G-1) * sum over clusters of (the cluster's
    summed deviations from the pooled mean)^2) / n. With one value per cluster
    it is the textbook SD/sqrt(n). NaN under two clusters."""
    groups = [[v for v in g if v is not None] for g in groups]
    groups = [g for g in groups if g]
    n, k = sum(len(g) for g in groups), len(groups)
    if k < 2:
        return float("nan")
    mean = sum(sum(g) for g in groups) / n
    return math.sqrt(k / (k - 1) * sum(sum(v - mean for v in g) ** 2 for g in groups)) / n


def week_stats(rows, value):
    """cohort_stats() of value(row) over `rows`, plus `se_week` (the same
    mean's SE with ISO weeks as the draws) and `weeks` (how many weeks hold a
    value). A row whose value is None is not an observation."""
    by = collections.defaultdict(list)
    for e in rows:
        v = value(e)
        if v is not None:
            by[week_of(e)].append(v)
    s = cohort_stats([v for g in by.values() for v in g])
    if s["n"]:
        s["se_week"], s["weeks"] = clustered_se(by.values()), len(by)
    return s


def first_matured(rows, h):
    """The rows a headline line counts at horizon h: matured, each name once."""
    return dedup_first([e for e in rows if (e.get("fwd") or {}).get(h) is not None])


def weekly(rows, h):
    """One cohort at one horizon, cut by ISO week - the SAME rows its headline
    line counts (first_matured), so the weeks sum to the headline n. Returns
    {"all": week_stats of the signed move, "excess": week_stats of the move
    beyond the index, "by_week": [(week, cohort_stats, excess cohort_stats)]}
    in week order."""
    first = first_matured(rows, h)

    def raw(e):
        return signed(e["fwd"][h], e["side"])

    def beyond(e):
        return excess(e, h)

    by = collections.defaultdict(list)
    for e in first:
        by[week_of(e)].append(e)
    return {"all": week_stats(first, raw), "excess": week_stats(first, beyond),
            "by_week": [(wk, cohort_stats([raw(e) for e in g]), cohort_stats([beyond(e) for e in g]))
                        for wk, g in sorted(by.items(), key=lambda kv: str(kv[0]))]}


# ── the bot's own setups ─────────────────────────────────────────────────────

def bot_cell_names():
    """The bot's live cells in its own walk order: 1W reclaim, 1W break, ..."""
    return [f"{tf} {et}" for tf, ets in config.VIVEK_BOT_ENTRY_CELLS.items() for et in ets]


def bot_levels():
    """The levels the bot's level gate allows, normalised as the gate does."""
    return tuple(str(a).strip().lower() for a in (config.VIVEK_BOT_LEVEL_TF_ALLOW or ()))


def bot_cell(e):
    """The live bot cell a roster row sat in, read off the facts frozen on the
    row: "1W reclaim". "" = in none (nothing armed is a known no); None = the
    row cannot tell (no `armed_plans` on it, or the level gate is on and it has
    no level). The walk is the bot's: its cell table in order, the first armed
    plan whose trigger the cell lists, on a row whose level the gate allows (an
    empty gate allows every level). Tables read from config at call time, never
    typed here."""
    armed = e.get("armed_plans")
    if not isinstance(armed, dict):
        return None
    levels = bot_levels()
    if levels:
        level = str(e.get("level_tf") or "").strip().lower()
        if not level:
            return None
        if level not in levels:
            return ""
    for tf, triggers in config.VIVEK_BOT_ENTRY_CELLS.items():
        if armed.get(tf) in tuple(triggers or ()):
            return f"{tf} {armed[tf]}"
    return ""


def bot_setups(rosters):
    """The roster's long rows split by what the bot's tables say of them:
    {"in": {cell: [rows]} (products left out, as the bot leaves out funds and
    products), "other": [rows that can tell and are not a bot setup],
    "blind": [rows that cannot tell]}."""
    out = {"in": {c: [] for c in bot_cell_names()}, "other": [], "blind": []}
    for e in rosters:
        if e.get("side") != "long":
            continue
        cell = bot_cell(e)
        if cell is None:
            out["blind"].append(e)
        elif cell and e.get("is_product") is not True:
            out["in"].setdefault(cell, []).append(e)
        else:
            out["other"].append(e)
    return out


def long_cohorts(entries, rosters):
    """The three long cohorts the weekly cut follows, {name: rows}: the
    aligned ledger, the A+ baseline (rosters minus that day's aligned names -
    the roster report's own disjoint pool) and the bot setups (every roster
    row in a bot cell, aligned or not: the bot takes them either way)."""
    aligned_days = {(e["market"], e["base_day"], e["ticker"]) for e in entries}
    setups = bot_setups(rosters)
    return {
        "aligned_long": [e for e in entries if e["side"] == "long"],
        "baseline_aplus_long": [e for e in rosters if e["side"] == "long"
                                and (e["market"], e["base_day"], e["ticker"]) not in aligned_days],
        "bot_setups": [e for rows in setups["in"].values() for e in rows],
    }


# ── ledger mode ──────────────────────────────────────────────────────────────

def ledger_report(entries):
    print("=" * 72)
    print("LEDGER COHORT (daily closes, alert_forward_returns.json)")
    print("=" * 72)
    sectors = load_sectors()
    for h in HORIZONS:
        rows = [e for e in entries if e["fwd"].get(h) is not None]
        print(f"\n-- {h}-session horizon: {len(rows)} matured of {len(entries)} --")
        if not rows:
            continue
        sg = lambda es: [signed(e["fwd"][h], e["side"]) for e in es]  # noqa: E731
        print(fmt(cohort_stats(sg(rows)), "  all (every re-fire)     "))
        first = dedup_first(rows)
        print(fmt(cohort_stats(sg(first)), "  dedup (first per name)  "))
        for s in ("long", "short"):
            print(fmt(cohort_stats(sg([e for e in first if e["side"] == s])), f"    dedup {s:5}           "))
        for m in MARKETS:
            print(fmt(cohort_stats(sg([e for e in first if e["market"] == m])), f"    dedup {m:7}         "))
        combos = collections.Counter("+".join(sorted(e.get("lenses") or [])) for e in first)
        for combo, _ in combos.most_common():
            sub = [e for e in first if "+".join(sorted(e.get("lenses") or [])) == combo]
            print(fmt(cohort_stats(sg(sub)), f"    dedup {combo[:20]:20}"))
        ex = [excess(e, h) for e in first]
        print(fmt(cohort_stats(ex), "    dedup EXCESS vs index  "))
        by_sec = collections.defaultdict(list)
        for e in first:
            by_sec[sector_of(e, sectors)].append(signed(e["fwd"][h], e["side"]))
        named = [(k, v) for k, v in by_sec.items() if len(v) >= MIN_N]
        if named:
            print("    by sector (dedup, buckets >= %d only):" % MIN_N)
            for k, v in sorted(named, key=lambda kv: -len(kv[1])):
                print(fmt(cohort_stats(v), f"      {k[:22]:22}"))
        # batch-100 item 11: the enrichment stamps buy one more honest cut,
        # operating companies vs products.
        prod = [signed(e["fwd"][h], e["side"]) for e in first if e.get("is_product") is True]
        real = [signed(e["fwd"][h], e["side"]) for e in first if e.get("is_product") is False]
        if len(prod) + len(real) >= MIN_N:
            print(fmt(cohort_stats(real), "    dedup operating cos    "))
            print(fmt(cohort_stats(prod), "    dedup products         "))
        # batch-100 item 12: day-clustered SEs — one observation per base day,
        # the honest control for the serial correlation re-fires create.
        byday = collections.defaultdict(list)
        for e in rows:
            byday[e.get("base_day")].append(signed(e["fwd"][h], e["side"]))
        daymeans = [st.mean(v) for v in byday.values() if len(v) >= 3]
        print(fmt(cohort_stats(daymeans), "    day-clustered means    "))


# ── baseline mode (git snapshots) ────────────────────────────────────────────

def snapshot_days(market):
    path = f"public/data/{market}_prices.json"
    out = subprocess.run(["git", "log", "--format=%H %ad", "--date=format:%Y-%m-%d",
                          "--", path], capture_output=True, text=True, cwd=ROOT).stdout
    last = {}
    for line in out.splitlines():
        if not line.strip():
            continue
        sha, day = line.split()
        last.setdefault(day, sha)          # newest-first: first hit = last commit of the day
    return dict(sorted(last.items()))


def load_snapshot(market, sha):
    path = f"public/data/{market}_prices.json"
    try:
        raw = subprocess.run(["git", "show", f"{sha}:{path}"], capture_output=True,
                             text=True, cwd=ROOT, check=True).stdout
        d = json.loads(raw)
        return {"prices": d.get("prices") or {}, "rows": d.get("rows") or {}}
    except (subprocess.CalledProcessError, ValueError):
        return None


def forward_return(days, snaps, day, sym, h):
    """h-session forward return off the committed snapshot price series."""
    if day not in days:
        return None
    i = days.index(day)
    if i + h >= len(days):
        return None                        # right-censored, not yet answerable
    p0 = snaps[day]["prices"].get(sym)
    p1 = snaps[days[i + h]]["prices"].get(sym)
    if not p0 or not p1 or p0 <= 0:
        return None
    return p1 / p0 - 1.0


def baseline_report(entries, h=5):
    print("\n" + "=" * 72)
    print(f"BASELINE COMPARISON ({h}-session, BOTH cohorts on scan-snapshot prices)")
    print("aligned = in the confluence ledger that day; A+ = grade_raw A+ rows")
    print("NOT aligned that day. Identical price plumbing on both sides.")
    print("=" * 72)
    aligned_by = collections.defaultdict(set)
    side_of = {}
    for e in entries:
        aligned_by[(e["market"], e["base_day"])].add(e["ticker"])
        side_of[(e["market"], e["base_day"], e["ticker"])] = e["side"]

    al_rows, ap_rows = [], []
    censored = 0
    for m in MARKETS:
        day_shas = snapshot_days(m)
        days = list(day_shas)
        snaps = {}
        for day, sha in day_shas.items():
            s = load_snapshot(m, sha)
            if s:
                snaps[day] = s
        days = [d for d in days if d in snaps]
        for day in days:
            al = aligned_by.get((m, day), set())
            for sym in al:
                r = forward_return(days, snaps, day, sym, h)
                if r is None:
                    censored += 1
                    continue
                side = side_of[(m, day, sym)]
                al_rows.append({"market": m, "ticker": sym, "side": side,
                                "base_day": day, "signed": signed(r, side)})
            for sym, row in snaps[day]["rows"].items():
                if row.get("grade_raw") != "A+" or sym in al:
                    continue
                r = forward_return(days, snaps, day, sym, h)
                if r is None:
                    continue
                side = "long" if row.get("dir") == "LONG" else "short"
                ap_rows.append({"market": m, "ticker": sym, "side": side,
                                "base_day": day, "signed": signed(r, side)})

    for name, rows in (("aligned", al_rows), ("A+ only", ap_rows)):
        first = dedup_first(rows)
        print(fmt(cohort_stats([x["signed"] for x in rows]), f"  {name:8} all           "))
        print(fmt(cohort_stats([x["signed"] for x in first]), f"  {name:8} dedup         "))
        for s in ("long", "short"):
            print(fmt(cohort_stats([x["signed"] for x in first if x["side"] == s]),
                      f"    {name:8} dedup {s:5} "))
    print(f"  (right-censored aligned observations skipped: {censored})")


ROSTERS = os.path.join(ROOT, "data", "edge_rosters.json")


def load_rosters(path=None):
    """Every roster row, READ ONLY: the monthly shards under
    data/edge_rosters/ (REFINE200 #62) plus any rows the single file itself
    holds (a roster from before the shards; the alert ledger, which
    decision_pack.py reads through here too). No file means no rows yet; a
    shard or a file that is there but unreadable is skipped and named."""
    path = path or ROSTERS
    rows, bad = read_shards(path)
    for sp, _ in bad:
        print(f"(roster shard unreadable, skipped: {os.path.basename(sp)})")
    keys = {r.get("key") for r in rows}
    single = []
    try:
        with open(path, encoding="utf-8") as fh:
            single = json.load(fh).get("entries") or []
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        print(f"(ledger file unreadable, skipped: {os.path.basename(path)})")
    rows.extend(r for r in single if r.get("key") not in keys)
    return rows


def roster_report(entries, rosters):
    """Aligned vs plain-A+ on the SAME price plumbing (batch-100 WS-B item
    20) — the comparison that used to need git archaeology, now read straight
    off the two ledgers. Roster rows that were themselves aligned that day are
    excluded from the baseline so the cohorts stay disjoint. Per market, and
    the High-conviction tag split BY THE RULE that judged it (two definitions
    are pooled across 2026-09-20 otherwise), each name at its first sighting
    UNDER THAT RULE: deduped across the rules, a name first filed in August
    would never be counted under today's."""
    print("\n" + "=" * 72)
    print("ROSTER BASELINE (both cohorts on daily closes, from the two ledgers)")
    print("=" * 72)
    aligned_days = {(e["market"], e["base_day"], e["ticker"]) for e in entries}
    for h in HORIZONS:
        al = dedup_first([e for e in entries if e["fwd"].get(h) is not None])
        pool = [e for e in rosters
                if e["fwd"].get(h) is not None
                and (e["market"], e["base_day"], e["ticker"]) not in aligned_days]
        ap = dedup_first(pool)
        if not al and not ap:
            continue
        print(f"\n-- {h}-session --")
        print(fmt(cohort_stats([signed(e["fwd"][h], e["side"]) for e in al]), "  aligned dedup          "))
        print(fmt(cohort_stats([signed(e["fwd"][h], e["side"]) for e in ap]), "  roster A+ dedup        "))
        for s in ("long", "short"):
            print(fmt(cohort_stats([signed(e["fwd"][h], e["side"]) for e in al if e["side"] == s]),
                      f"    aligned {s:5}         "))
            print(fmt(cohort_stats([signed(e["fwd"][h], e["side"]) for e in ap if e["side"] == s]),
                      f"    roster  {s:5}         "))
        for m in MARKETS:
            print(fmt(cohort_stats([signed(e["fwd"][h], e["side"]) for e in ap if e["market"] == m]),
                      f"    roster  {m:7}       "))
        print(fmt(cohort_stats([excess(e, h) for e in al]), "  aligned EXCESS vs index"))
        print(fmt(cohort_stats([excess(e, h) for e in ap]), "  roster  EXCESS vs index"))
        for rule in sorted({hc_rule_of(e) for e in pool if e["side"] == "long"}):
            longs = dedup_first([e for e in pool if e["side"] == "long" and hc_rule_of(e) == rule])
            print(f"    hiconv longs, rule: {rule}")
            print(fmt(cohort_stats([signed(e["fwd"][h], "long") for e in longs if e.get("hiconv")]),
                      "      hiconv               "))
            print(fmt(cohort_stats([signed(e["fwd"][h], "long") for e in longs if not e.get("hiconv")]),
                      "      not hiconv           "))


# ── the bot's setups, and every long cohort by ISO week ──────────────────────

def fmt_weeks(s, label):
    """fmt() plus the same mean's week-clustered SE, when it has one."""
    line = fmt(s, label)
    se = s.get("se_week")
    if se is not None and se == se:
        line += f"   [SE by week {se*100:.2f}pp, {s['weeks']} weeks]"
    return line


def setup_report(rosters):
    """BOT SETUPS: the A+ longs that sat in one of the bot's live cells on a
    level its gate allows, against the other A+ longs that can tell - and,
    first, how many rows can tell at all."""
    setups = bot_setups(rosters)
    in_rows = [e for rows in setups["in"].values() for e in rows]
    told = in_rows + setups["other"]
    blind = len(setups["blind"])
    print("\n" + "=" * 72)
    print(f"BOT SETUPS ({config.VIVEK_BOT_CYCLE_TAG or 'no cycle'}): A+ longs in a live bot cell")
    print(f"cells: {', '.join(bot_cell_names())}; level: {'/'.join(bot_levels()) or 'any'}")
    print("(scanner/config.py as it stands now: every row is cut by these, whatever")
    print("cells were live on the day it was filed. Weeks from before these cells were")
    print("chosen are a look back at them, not a forward test)")
    print("=" * 72)
    print("What a row can tell: the alignment ledger carries no timeframe, entry")
    print("type or level, so it cannot be cut by cell. A roster row can when it")
    if told:
        print(f"carries its level and armed plans: {len(told)} of {len(told) + blind} long rows do")
        print(f"(from {min(str(e.get('base_day')) for e in told)}), {blind} do not and are left out."
              " For those the nearest")
    else:
        print(f"carries its level and armed plans: none of the {blind} long rows does yet,")
        print("so there is nothing to cut. Until rows carry them the nearest")
    print("cut is the High-conviction tag by rule, above: any of its cells, any level.")
    print("This is the SETUP, not the bot's trade: A+ only (the bot also takes A),")
    print("read off each session's closing scan (the bot acts on the hourly scans,")
    print("and by the close a plan's trigger can read differently), close-to-close")
    print("moves with no fill, stop, target or time stop, and none of the bot's")
    print("price, liquidity, R:R, stop-width, earnings, cooldown or slot gates.")
    print("A product (the row's is_product flag) is never a bot setup: it counts with")
    print("the other A+ longs. Each name counts once per line, at its first sighting")
    print("in that line's group - so the first week rows can tell is a BACKLOG (every")
    print("name already in a cell that week, not fresh setups): read it apart in the")
    print("weekly table below.")
    shown = False
    for h in HORIZONS:
        cut, other = first_matured(in_rows, h), first_matured(setups["other"], h)
        if not cut and not other:
            continue
        shown = True

        def raw(e, h=h):
            return signed(e["fwd"][h], e["side"])

        def beyond(e, h=h):
            return excess(e, h)

        print(f"\n-- {h}-session --")
        # the move itself, then the same lines beyond the market index
        for value, tag in ((raw, ""), (beyond, " vs index")):
            print(fmt_weeks(week_stats(cut, value), f"  {'in a bot cell' + tag:25}"))
            for cell in bot_cell_names():
                print(fmt_weeks(week_stats(first_matured(setups["in"][cell], h), value), f"    {cell:23}"))
            for m in MARKETS:
                print(fmt_weeks(week_stats([e for e in cut if e["market"] == m], value), f"    {m:23}"))
            print(fmt_weeks(week_stats(other, value), f"  {'other A+ longs' + tag:25}"))
    if told and not shown:
        print("\n(no row that can tell has matured yet: the first 5-session figures"
              " land about a week after rows start carrying their plans)")


WEEKLY_COHORTS = (("aligned_long", "aligned longs"),
                  ("baseline_aplus_long", "roster A+ longs (the baseline)"),
                  ("bot_setups", "bot setups"))


def _pct(v, unit="%", sign="+"):
    """A fraction as a percent; a dot when there is none."""
    return f"{v * 100:{sign}.2f}{unit}" if v is not None and v == v else "."


def _week_cell(n, mean, beyond, thin=False, thin_beyond=False):
    """One horizon's three figures in a fixed 27 columns: n, mean, vs idx,
    a figure standing on too few rows marked with a star."""
    return (f"{n:>5}{'*' if thin else ' '}{mean:>8} "
            f"{beyond:>8}{'*' if thin_beyond else ' '}   ")


def weekly_report(entries, rosters):
    """One row per ISO week for each long cohort, the three horizons side by
    side, and under each cohort both SEs of its pooled mean: counting rows as
    independent draws, and counting weeks."""
    cohorts = long_cohorts(entries, rosters)

    def thin(s):
        return 0 < s["n"] < MIN_N

    print("\n" + "=" * 72)
    print("BY ISO WEEK (longs; the same rows as the lines above: each name once,")
    print("at its first sighting, filed under the week of the session it was")
    print("flagged in). mean = the move over the horizon; vs idx = the same rows'")
    print("move beyond the market index (rows stamped since 2026-10-14 only).")
    print(f"* = stands on under {MIN_N} rows, too thin to read alone.")
    print("=" * 72)
    for name, label in WEEKLY_COHORTS:
        cuts = {h: weekly(cohorts[name], h) for h in HORIZONS}
        weeks = sorted({wk for c in cuts.values() for wk, _, _ in c["by_week"]}, key=str)
        if not weeks:
            print(f"\n-- {label}: nothing matured yet --")
            continue
        print(f"\n-- {label} --")
        print(f"  {'week':13}" + "".join(f"{h + '-session':<27}" for h in HORIZONS).rstrip())
        print(f"  {'':13}" + "".join(_week_cell("n", "mean", "vs idx") for _ in HORIZONS).rstrip())
        for wk in weeks:
            cells = []
            for h in HORIZONS:
                s, x = next(((s, x) for w2, s, x in cuts[h]["by_week"] if w2 == wk), ({"n": 0}, {"n": 0}))
                cells.append(_week_cell(s["n"] or ".", _pct(s.get("mean")), _pct(x.get("mean")),
                                        thin(s), thin(x)))
            print(f"  {str(wk or 'no date'):13}" + "".join(cells).rstrip())
        tot = [(cuts[h]["all"], cuts[h]["excess"]) for h in HORIZONS]
        for foot, cell in (
                ("all weeks", lambda a, x: _week_cell(a["n"] or ".", _pct(a.get("mean")), _pct(x.get("mean")),
                                                      thin(a), thin(x))),
                ("SE, by rows", lambda a, x: _week_cell("", _pct(a.get("se"), "pp", ""),
                                                        _pct(x.get("se"), "pp", ""))),
                ("SE, by weeks", lambda a, x: _week_cell("", _pct(a.get("se_week"), "pp", ""),
                                                         _pct(x.get("se_week"), "pp", ""))),
                ("weeks", lambda a, x: _week_cell("", a.get("weeks", "."), x.get("weeks", "."))),
                ("rows vs idx", lambda a, x: _week_cell("", "", x["n"] or "."))):
            print(f"  {foot:13}" + "".join(cell(a, x) for a, x in tot).rstrip())
    print("\nSE, by rows treats every row as an independent draw; SE, by weeks treats")
    print("each ISO week as one draw (rows flagged in a week share the market's")
    print("weather). Where the two differ read the larger: a by-weeks SE under the")
    print("by-rows one is noise, not extra precision. A 20-session move spans four")
    print("weeks, so neighbouring weeks still overlap and even the by-weeks SE is on")
    print("the small side.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Confluence alert edge report")
    p.add_argument("--baseline", action="store_true",
                   help="also build the single-lens A+ comparison from git snapshots")
    args = p.parse_args(argv)
    try:
        entries = json.load(open(LEDGER, encoding="utf-8"))["entries"]
    except (OSError, ValueError, KeyError) as e:
        print(f"ledger unreadable: {e.__class__.__name__}: {e}")
        return 2
    prices = crypto_prices()
    entries, ex_a = clean(entries, prices)
    rosters, ex_r = clean(load_rosters(), prices)
    print(f"excluded from every statistic (rows kept in the ledgers): aligned {ex_a}; rosters {ex_r}")
    ledger_report(entries)
    if rosters:
        roster_report(entries, rosters)
        setup_report(rosters)
    else:
        print("\n(no roster ledger yet - the A+ baseline starts accruing with the"
              " next daily run; --baseline uses git snapshots)")
    weekly_report(entries, rosters)
    if args.baseline:
        baseline_report(entries)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
