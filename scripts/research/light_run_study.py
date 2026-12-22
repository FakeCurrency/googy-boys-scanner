#!/usr/bin/env python3
"""Would one signal run a day plus a light price run have booked the same fills?

    python3 scripts/research/light_run_study.py              # print the answer, write nothing
    python3 scripts/research/light_run_study.py --write      # also rewrite data/research/light_run/
    python3 scripts/research/light_run_study.py --self-test  # the pure helpers, no git

THE QUESTION (game plan, Phase 6; review findings #23 and #30). Today every
stock scan downloads the whole universe about seven times a session, and the
bot books fills off whichever scan it follows. The proposal is ONE full
"signal" run per market after the close, which writes the next session's
armed candidates, and a light "price" run in the session that fetches only
the held names and those candidates. This script asks history whether that
split would have booked the fills the book actually holds. No live code is
involved and nothing here is read by a scan, the bot or the site.

HOW IT READS HISTORY. Committed files only:

  journal/vivek_bot_book.<market>.json  the paper book at HEAD: every row of
                                        the cycles in CYCLE_CELLS is one fill
  public/data/<market>_vivek.json       the scan's published rows, at every
                                        commit that changed them
  public/data/<market>_vivek_detail.json  the same scans' plan levels

For every fill it finds
  * the FILL SCAN: the last scan stamped at or before the row's opened_at;
  * the REFERENCE SCAN, the stand-in for the signal run. Stocks: the LAST
    scan stamped from the previous session's close up to this session's
    open. Crypto (no session; the daily bar closes at 00:00 UTC): the FIRST
    scan of the fill's UTC day, or of the day before when that first scan
    booked the fill itself;
and asks one thing of the reference scan: was this symbol a long at a bot
grade, on an allowed level, whose cell walk (vivek_bot._pick_plan's order)
lands on the SAME timeframe and trigger the fill was booked on? If so the
light run had the name on its list and would have priced it off the same
delayed feed at the same minute. The plan's entry and stop in the two scans
are then compared (PLAN_TOL).

The reference is the LAST scan before the open, and on some days that is an
overnight or weekend re-scan a single signal run would not have. So a stock
fill is also asked the strictest way (`first_final_scan`): was it listed by
the FIRST scan stamped once the bar was final (config.BAR_FINAL)? None = no
scan was stamped between then and the open.

VERDICTS, one per fill:
  same          an in-session fill of a name the reference scan already listed
                in the same cell: the light run books it too (`plan` says
                whether the levels it would have carried are the fill scan's).
                A fill booked on a day the exchange was shut is judged the same
                way and counted apart (phase `shut_day`);
  closing_scan  booked by the scan that first read that day's bar: a stock
                scan between the close and the bot's cut-off 15 minutes later,
                or crypto's first scan of the UTC day. `carried` says whether
                the same plan was already on the previous list, so a light run
                could have had it; the rest need a signal run that still books;
  missed        an in-session fill of a name the reference scan did NOT list
                in that cell: the light run would not have had it (`reason`);
  unknown       history cannot say (no reference scan was published, or the
                fill scan is not in history).

For the stock markets it also sets, session by session,
  * the reference list against the lists of that session's own in-session
    scans (list_drift): names only one side carries bound the fills a light
    run could add or lose beyond the book's;
  * every published row's completed closes (its `spark`) in the reference scan
    against the session's freshest scan (close_drift): a close that reads
    differently a session later was not final when the reference scan read
    it. Split by whether that scan had filled names from the frame cache (the
    payload's `from_cache`): data.merge_with_cache hands back the frame an
    EARLIER run fetched for a name the download dropped, and the scan judges
    its last bar by the clock, so after the bell an earlier price is read as
    the close.
A missed fill carries the same comparison for its own row (`series`), and the
200-bar average its plan is built on in the reference scan, the fill scan and
the scan after it (`level`): the closes compared are only the last 30, so older
prices that changed under a row show up there and nowhere else.

WHAT THIS CANNOT SHOW (repeated in the output):
  * the rows the bot read were in memory; the published rows are a copy;
  * book gates (slots, sector cap, cooldown, earnings buffer, ADV, the R:R
    re-check at the fill) are not replayed: a light run would run the same
    code on the same book, so they are taken as equal, not proven;
  * which names a scan filled from the cache is not published, only how many;
  * a scan that ran but never committed is invisible;
  * exits are not tested: a stop, target or time stop needs only a price for
    a held name, which the light run fetches by design.

STDLIB + the git CLI only (scanner.config and scanner.time_stop are standard
library only). READ-ONLY apart from --write, which touches only OUT_DIR.
ASCII prints. On a checkout that holds every blob it takes about a minute; on
a blobless partial clone git fetches each old version on first read, so the
first run is slow (about 1,600 stock scans) and later runs are not.
"""

from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import json
import os
import pathlib
import statistics
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner import config  # noqa: E402
from scanner.time_stop import no_session  # noqa: E402

OUT_DIR = ROOT / "data" / "research" / "light_run"
SCHEMA = 1
MARKETS = ("asx", "nasdaq", "crypto")
UTC = dt.timezone.utc

# HISTORY, typed here on purpose: config carries only the LIVE cycle's cells,
# and a fill is judged on the table its own cycle traded. Walk order matters
# (vivek_bot._pick_plan takes the first armed plan in table order).
CYCLE_CELLS = {
    "hc4-1": {"1W": ("reclaim", "break"), "3D": ("reclaim",), "1D": ("break",)},
    "hc4-2": {"1W": ("reclaim", "break"), "3D": ("reclaim",), "1D": ("break",)},
    "hc4-3": {"1W": ("reclaim", "break"), "1D": ("break",)},
}
# The first market date of each cycle (config.py's own dated notes). Used only
# to pick the cell table for a SESSION in the list comparison; a fill carries
# its own cycle tag.
CYCLE_FROM = {"hc4-1": "2026-09-21", "hc4-2": "2026-11-02", "hc4-3": "2026-12-22"}
# Two weeks before the first cycle, for its reference scans. A full UTC stamp:
# git reads a bare date in the machine's own zone.
HISTORY_FROM = "2026-09-07T00:00:00+00:00"
# A plan counts as the same plan when its entry and stop both sit within this
# fraction of the fill scan's (the frames are float32 and Yahoo re-bases
# adjusted closes, so the last digits wobble between two downloads).
PLAN_TOL = 0.001
# A fill scan must be stamped within this many minutes before opened_at.
FILL_SCAN_MAX_LAG_MIN = 30.0
# A scan is committed after it is stamped, by seconds to about ten minutes
# (measured on the stock books: a row is committed 0.1 to 9.2 minutes after
# its opened_at). Commits this long after a time are still checked for a scan
# stamped before it.
COMMIT_LAG = dt.timedelta(minutes=45)

GRADES = tuple(config.VIVEK_BOT_GRADES)
LEVELS = tuple(str(a).strip().lower() for a in (config.VIVEK_BOT_LEVEL_TF_ALLOW or ()))


# ── git ──────────────────────────────────────────────────────────────────────

def _git(*args: str, inp: bytes | None = None) -> bytes:
    return subprocess.run(("git", "-C", str(ROOT)) + args, input=inp,
                          capture_output=True, check=True).stdout


def commits_touching(path: str) -> list[tuple[dt.datetime, str]]:
    """(committer time, commit) for every commit that changed `path` since
    HISTORY_FROM, oldest first."""
    out = _git("log", "--format=%H %cI", f"--since={HISTORY_FROM}", "--", path).decode()
    rows = []
    for line in out.splitlines():
        if line.strip():
            commit, stamp = line.split()
            rows.append((dt.datetime.fromisoformat(stamp).astimezone(UTC), commit))
    return sorted(rows)


def blobs(specs: list[str], chunk: int = 24):
    """Yield (spec, bytes or None) for 'commit:path' specs, in order, through
    `git cat-file --batch` (one process per chunk; a missing object is None)."""
    for i in range(0, len(specs), chunk):
        part = specs[i:i + chunk]
        out = _git("cat-file", "--batch", inp=("\n".join(part) + "\n").encode())
        pos = 0
        for spec in part:
            nl = out.index(b"\n", pos)
            head = out[pos:nl].split()
            if head[-1] == b"missing":
                pos = nl + 1
                yield spec, None
                continue
            size = int(head[2])
            yield spec, out[nl + 1:nl + 1 + size]
            pos = nl + 1 + size + 1


def _json(body: bytes | None):
    if body is None:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


# ── the market clock ─────────────────────────────────────────────────────────

def tz_of(market: str) -> ZoneInfo:
    return ZoneInfo(config.MARKETS[market].timezone)


def _session(market: str):
    """(open minute, close minute, bot cut-off minute) of a stock market, or
    None for crypto. The scan reads today's bar as complete from the close
    (scan._bar_is_forming); the bot books until close + the feed delay
    (vivek_journal.market_open)."""
    sess = config.VIVEK_JOURNAL_SESSION.get(market)
    if not sess:
        return None
    oh, om, ch, cm = sess
    return oh * 60 + om, ch * 60 + cm, ch * 60 + cm + int(config.VIVEK_JOURNAL_FEED_DELAY_MIN)


def prev_session_day(market: str, day: dt.date) -> dt.date:
    d = day - dt.timedelta(days=1)
    while no_session(market, d):
        d -= dt.timedelta(days=1)
    return d


def phase(market: str, local: dt.datetime) -> str:
    """Where a stock scan stamped `local` sits: shut_day | pre_open |
    in_session | after_bell (the close up to the bot's cut-off: today's bar is
    read as complete AND the bot still books) | post_close."""
    open_m, close_m, cut_m = _session(market)
    if no_session(market, local.date()):
        return "shut_day"
    t = local.hour * 60 + local.minute
    if t < open_m:
        return "pre_open"
    if t < close_m:
        return "in_session"
    return "after_bell" if t <= cut_m else "post_close"


def reference_window(market: str, day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """[previous session's close, this day's open), as UTC instants."""
    open_m, close_m, _ = _session(market)
    tz = tz_of(market)
    prev = prev_session_day(market, day)
    start = dt.datetime.combine(prev, dt.time(close_m // 60, close_m % 60), tz)
    end = dt.datetime.combine(day, dt.time(open_m // 60, open_m % 60), tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def bar_final_instant(market: str, day: dt.date) -> dt.datetime:
    """When `day`'s bar is final in the free feed (config.BAR_FINAL), as a
    UTC instant."""
    _, hour, minute = config.BAR_FINAL[market]
    return dt.datetime.combine(day, dt.time(hour, minute), tz_of(market)).astimezone(UTC)


def stamped(market: str, ref_local: dt.datetime, day: dt.date) -> str:
    """When a stock session's reference scan was stamped: on the evening of
    the previous close before or after the bar was final in the free feed
    (config.BAR_FINAL), or on a later day (overnight, a weekend, before the
    open)."""
    if ref_local.date() != prev_session_day(market, day):
        return "later_day"
    _, hour, minute = config.BAR_FINAL[market]
    return "after_bar_final" if (ref_local.hour, ref_local.minute) >= (hour, minute) \
        else "before_bar_final"


# ── scans ────────────────────────────────────────────────────────────────────

class Scan:
    """One committed scan. `reused` is the payload's from_cache: the names the
    download dropped and the frame cache filled in (data.merge_with_cache),
    each with a frame an EARLIER run fetched; `scanned` is the names read."""
    __slots__ = ("commit", "gen", "local", "rows", "reused", "scanned")

    def __init__(self, commit, gen, local, rows, reused=None, scanned=None):
        self.commit, self.gen, self.local, self.rows = commit, gen, local, rows
        self.reused, self.scanned = reused, scanned


def _series(spark) -> tuple | None:
    """A row's completed daily closes (its `spark`: the last SPARK_BARS, the
    forming bar already dropped) as a small signature: (hash of all but the
    last, hash of all but the first, the last close, the one before it)."""
    if not isinstance(spark, list) or len(spark) < 3:
        return None
    t = tuple(spark)
    return hash(t[:-1]), hash(t[1:]), t[-1], t[-2]


def series_kind(ref: tuple | None, later: tuple | None) -> str:
    """How a row's completed closes in a later scan sit against an earlier
    scan's: same | revised (the same bars, the last close differs) |
    bar_missing (the later scan ends one bar EARLIER) | bar_added (it has one
    more bar) | other | unknown (a row carried no series)."""
    if ref is None or later is None:
        return "unknown"
    if ref[0] == later[0]:
        return "same" if ref[2] == later[2] else "revised"
    if later[1] == ref[0]:
        return "bar_missing"
    if later[0] == ref[1]:
        return "bar_added"
    return "other"


SERIES_KINDS = ("same", "revised", "bar_missing", "bar_added", "other", "unknown")


def _slim(row: dict) -> tuple:
    """What the cell walk needs from one published row."""
    plans = row.get("plans") or {}
    armed = {tf: (p.get("entry_trigger") or None)
             for tf, p in plans.items() if isinstance(p, dict) and p.get("armed")}
    return ("S" if str(row.get("dir", "LONG")).upper() == "SHORT" else "L",
            row.get("grade_raw") or row.get("grade"),
            str(row.get("level_tf") or "").strip().lower(),
            armed,
            (row.get("entry_types") or [None])[0],
            row.get("entry_trigger"), row.get("trigger_bar"), row.get("price"),
            _series(row.get("spark")))


def _seen(row: tuple | None) -> dict | None:
    """A published row in words, for the fills a light run would have missed.
    `last_close` is the row's price: the newest COMPLETED bar's close."""
    if row is None:
        return None
    return {"side": "short" if row[0] == "S" else "long", "grade": row[1], "level": row[2],
            "trigger": row[5], "trigger_bar": row[6], "last_close": row[7]}


class ScanIndex:
    """A market's committed scans. Payloads load on demand and are cached, so
    a fill costs two or three blobs; `all()` loads the lot."""

    def __init__(self, market: str):
        self.market = market
        self.tz = tz_of(market)
        self.path = f"public/data/{market}_vivek.json"
        self.commits = commits_touching(self.path)
        self.times = [t for t, _ in self.commits]
        self._cache: dict[int, Scan | None] = {}

    def _parse(self, commit: str, body: bytes | None) -> Scan | None:
        d = _json(body)
        if not isinstance(d, dict) or not d.get("generated_at"):
            return None
        try:
            gen = dt.datetime.fromisoformat(d["generated_at"])
        except ValueError:
            return None
        if gen.tzinfo is None:
            gen = gen.replace(tzinfo=self.tz)
        gen = gen.astimezone(UTC)
        rows = {r["symbol"]: _slim(r) for r in d.get("results") or [] if r.get("symbol")}
        return Scan(commit, gen, gen.astimezone(self.tz), rows,
                    d.get("from_cache"), d.get("scanned"))

    def load(self, ks) -> None:
        ks = [k for k in ks if k not in self._cache and 0 <= k < len(self.commits)]
        specs = [f"{self.commits[k][1]}:{self.path}" for k in ks]
        for k, (_, body) in zip(ks, blobs(specs)):
            self._cache[k] = self._parse(self.commits[k][1], body)

    def scan(self, k: int) -> Scan | None:
        if k not in self._cache:
            self.load([k])
        return self._cache.get(k)

    def last_before(self, when: dt.datetime, inclusive: bool = True) -> Scan | None:
        """The latest scan STAMPED at or before `when` (before it, when not
        inclusive). A scan is committed after it is stamped, so commits up to
        COMMIT_LAG past `when` are read too."""
        def ok(s):
            return s is not None and (s.gen <= when if inclusive else s.gen < when)
        best = None
        k = bisect.bisect_right(self.times, when) - 1
        while k >= 0:
            s = self.scan(k)
            if ok(s):
                best = s
                break
            k -= 1
        k = bisect.bisect_right(self.times, when)
        while k < len(self.commits) and self.times[k] <= when + COMMIT_LAG:
            s = self.scan(k)
            if ok(s) and (best is None or s.gen > best.gen):
                best = s
            k += 1
        return best

    def first_from(self, when: dt.datetime) -> Scan | None:
        """The earliest scan stamped at or after `when`."""
        k = bisect.bisect_left(self.times, when)
        while k < len(self.commits):
            s = self.scan(k)
            if s is not None and s.gen >= when:
                return s
            k += 1
        return None

    def between(self, after: dt.datetime, upto: dt.datetime) -> list[Scan]:
        """Scans stamped after `after` and at or before `upto`, oldest first."""
        lo = bisect.bisect_left(self.times, after)
        hi = bisect.bisect_right(self.times, upto + COMMIT_LAG)
        self.load(range(lo, hi))
        got = [self._cache.get(k) for k in range(lo, hi)]
        return sorted((s for s in got if s is not None and after < s.gen <= upto),
                      key=lambda s: s.gen)

    def all(self) -> list[Scan]:
        self.load(range(len(self.commits)))
        seen: dict[dt.datetime, Scan] = {}
        for k in range(len(self.commits)):
            s = self._cache.get(k)
            if s is not None:
                seen.setdefault(s.gen, s)
        return [seen[g] for g in sorted(seen)]


def cell_of(row: tuple | None, cells: dict) -> tuple[tuple[str, str] | None, str]:
    """((timeframe, trigger), "ok") when the published row is a long at a bot
    grade on an allowed level with an armed plan in a cell, walked in the
    bot's order (a plan armed on a trigger its cell does not list falls
    through to the next cell); else (None, why not). The published row does
    not carry a plan's levels, so the bot's "complete level set" test is made
    only for the fills, through the detail sidecar."""
    if row is None:
        return None, "not_listed"
    side, grade, level_tf, armed, et0 = row[:5]
    if side != "L":
        return None, "short_side"
    if grade not in GRADES:
        return None, "below_grade"
    if LEVELS and level_tf not in LEVELS:
        return None, "level_gate"
    for tf, triggers in cells.items():
        if tf in armed:
            trig = armed[tf] or et0
            if trig in triggers:
                return (tf, trig), "ok"
    return None, "not_armed"


def first_final_scan(market: str, index: ScanIndex, day: dt.date) -> Scan | None:
    """The first scan stamped once the previous session's bar was final and
    before `day`'s open: the strictest stand-in for ONE signal run. None when
    nothing was stamped in between."""
    s = index.first_from(bar_final_instant(market, prev_session_day(market, day)))
    return s if s is not None and s.gen < reference_window(market, day)[1] else None


def candidates(scan: Scan, cells: dict) -> dict[str, tuple[str, str]]:
    out = {}
    for sym, row in scan.rows.items():
        cell, _ = cell_of(row, cells)
        if cell:
            out[sym] = cell
    return out


def close_instant(market: str, day: dt.date) -> dt.datetime:
    _, close_m, _ = _session(market)
    return dt.datetime.combine(day, dt.time(close_m // 60, close_m % 60),
                               tz_of(market)).astimezone(UTC)


def reused_share(scan: Scan) -> float | None:
    try:
        return float(scan.reused or 0) / float(scan.scanned) if scan.scanned else None
    except (TypeError, ValueError):
        return None


def compare_rows(ref: Scan, later: Scan) -> dict:
    """series_kind counted over every row both scans published."""
    c = collections.Counter()
    for sym, row in later.rows.items():
        if sym in ref.rows:
            c[series_kind(ref.rows[sym][8], row[8])] += 1
    return {"rows": sum(c.values()), **{k: c[k] for k in SERIES_KINDS if c[k]}}


# ── fills ────────────────────────────────────────────────────────────────────

def load_fills(market: str) -> list[dict]:
    """Every row of a studied cycle in the book at HEAD, oldest first. The
    book is append-only (vivek_run --verify proves it against git on every
    scan) and its closed list is far under the trim cap, so this is every
    fill the cycles made."""
    (_, body), = blobs([f"HEAD:journal/vivek_bot_book.{market}.json"])
    book = _json(body) or {}
    rows = [r for r in (book.get("open") or []) + (book.get("closed") or [])
            if r.get("cycle") in CYCLE_CELLS and r.get("id")]
    return sorted(rows, key=lambda r: (r.get("opened_at") or "", r["id"]))


def detail_plans(market: str, pairs: set[tuple[str, str]]) -> dict:
    """{(commit, symbol): plans} from <market>_vivek_detail.json."""
    by_commit = collections.defaultdict(list)
    for commit, sym in pairs:
        by_commit[commit].append(sym)
    commits = sorted(by_commit)
    out = {}
    specs = [f"{c}:public/data/{market}_vivek_detail.json" for c in commits]
    for commit, (_, body) in zip(commits, blobs(specs, chunk=8)):
        rows = (_json(body) or {}).get("rows") or {}
        for sym in by_commit[commit]:
            plans = (rows.get(sym) or {}).get("plans")
            if isinstance(plans, dict):
                out[(commit, sym)] = plans
    return out


def _rel(a, b) -> float | None:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return None
    if not (a > 0) or not (b > 0):
        return None
    return abs(a - b) / b


def _book_r(row: dict) -> float | None:
    """What the fill has made in the book: a closed row's realised R, an open
    row's booked R plus its open part at the last mark (the decision pack's
    reading). Context only: the study decides nothing on it."""
    try:
        r = float(row.get("realized_r") or 0.0)
        if row.get("status") == "open":
            r += float(row.get("unreal_r") or 0.0)
    except (TypeError, ValueError):
        return None
    # 4 dp: the book stores realized_r to 4 and unreal_r to 3, so nothing is
    # rounded away here and the totals are the sums of the book's own figures
    return round(r, 4) if r == r else None


def _iso(ts: dt.datetime) -> str:
    return ts.isoformat(timespec="seconds")


WHY = {
    "not_listed": "the name was not among the reference scan's published rows",
    "short_side": "the reference scan had it as a short",
    "below_grade": "the reference scan graded it below A",
    "level_gate": "the reference scan had it on a level the bot does not trade",
    "not_armed": "the reference scan had no armed plan for it in a bot cell",
    "other_cell": "the reference scan's cell walk landed on a different cell",
}


def study_fills(market: str, index: ScanIndex) -> list[dict]:
    stock = _session(market) is not None
    recs = []
    want: set[tuple[str, str]] = set()
    for row in load_fills(market):
        cells = CYCLE_CELLS[row["cycle"]]
        took = (row.get("timeframe"), row.get("entry_type"))
        rec = {"id": row["id"], "market": market, "cycle": row["cycle"],
               "symbol": row["symbol"], "cell": f"{took[0]} {took[1]}",
               "entry_date": row.get("entry_date"), "opened_at": row.get("opened_at"),
               "status": row.get("status"), "r": _book_r(row)}
        recs.append(rec)
        try:
            opened = dt.datetime.fromisoformat(row["opened_at"]).astimezone(UTC)
        except (KeyError, TypeError, ValueError):
            rec.update(verdict="unknown", reason="no_opened_at")
            continue
        fscan = index.last_before(opened)
        if fscan is None or (opened - fscan.gen).total_seconds() / 60.0 > FILL_SCAN_MAX_LAG_MIN:
            rec.update(verdict="unknown", reason="no_fill_scan")
            continue
        local = fscan.local
        if stock:
            ph = phase(market, local)
            start, end = reference_window(market, local.date())
            ref = index.last_before(end, inclusive=False)
            if ref is not None and ref.gen < start:
                ref = None
        else:
            day0 = dt.datetime.combine(local.date(), dt.time(0, 0), index.tz).astimezone(UTC)
            ref = index.first_from(day0)
            ph = "first_of_day" if ref is fscan else "later_in_day"
            if ref is fscan:
                # the day's first scan booked it itself: the list a light run
                # was carrying then is the previous UTC day's first scan
                ref = index.first_from(day0 - dt.timedelta(days=1))
                if ref is None or ref.gen >= day0:
                    ref = None
        fcell, fwhy = cell_of(fscan.rows.get(row["symbol"]), cells)
        rec["fill_scan"] = {"at": _iso(local), "commit": fscan.commit[:8], "phase": ph,
                            "lag_min": round((opened - fscan.gen).total_seconds() / 60.0, 1),
                            "agrees": fcell == took,
                            "read": f"{fcell[0]} {fcell[1]}" if fcell else fwhy}
        own_scan = ph in ("after_bell", "first_of_day")
        if ref is None and not own_scan:
            rec.update(verdict="unknown", reason="no_reference_scan")
            continue
        listed, rwhy = None, None
        if ref is not None:
            rcell, rwhy = cell_of(ref.rows.get(row["symbol"]), cells)
            if rcell and rcell != took:
                rcell, rwhy = None, "other_cell"
            listed = bool(rcell)
            rec["reference_scan"] = {
                "at": _iso(ref.local), "commit": ref.commit[:8],
                "hours_before_fill": round((fscan.gen - ref.gen).total_seconds() / 3600.0, 1),
                "listed_in_cell": listed, "read": rwhy, "reused_frames": ref.reused}
            if stock:
                rec["reference_scan"]["stamped"] = stamped(market, ref.local, local.date())
            if stock and not own_scan:
                first = first_final_scan(market, index, local.date())
                rec["first_final_scan"] = None
                if first is not None:
                    srow, frow = first.rows.get(row["symbol"]), fscan.rows.get(row["symbol"])
                    scell, swhy = cell_of(srow, cells)
                    if scell and scell != took:
                        scell, swhy = None, "other_cell"
                    rec["first_final_scan"] = {
                        "at": _iso(first.local), "commit": first.commit[:8],
                        "is_reference_scan": first.gen == ref.gen,
                        "listed_in_cell": bool(scell), "read": swhy,
                        "reused_frames": first.reused,
                        "series": series_kind(srow[8] if srow else None,
                                              frow[8] if frow else None)}
            if listed:
                want.add((ref.commit, row["symbol"]))
            rec["_ref"] = ref.commit
        want.add((fscan.commit, row["symbol"]))
        rec["_fill"] = fscan.commit
        rec["_stop0"] = (row.get("entry") or 0) - (row.get("risk") or 0)
        if own_scan:
            rec.update(verdict="closing_scan", carried=listed,
                       reason="carried" if listed else
                       "born_at_that_close" if listed is False else "no_reference_scan")
            if stock:
                # the list a light run would carry into the NEXT session: the
                # last scan stamped before its open (this scan, when none follows)
                nxt = local.date() + dt.timedelta(days=1)
                while no_session(market, nxt):
                    nxt += dt.timedelta(days=1)
                nstart, nend = reference_window(market, nxt)
                nref = index.last_before(nend, inclusive=False)
                if nref is not None and nref.gen >= nstart:
                    ncell, _ = cell_of(nref.rows.get(row["symbol"]), cells)
                    rec["next_session"] = {"day": nxt.isoformat(), "list_at": _iso(nref.local),
                                           "listed_in_cell": ncell == took,
                                           "is_this_scan": nref is fscan}
        elif listed:
            rec.update(verdict="same", reason="listed")
        else:
            rec.update(verdict="missed", reason=rwhy, why=WHY.get(rwhy, rwhy))
            # what the two scans showed, and when the name first read this cell
            rec["reference_scan"]["row"] = _seen(ref.rows.get(row["symbol"]))
            rec["fill_scan"]["row"] = _seen(fscan.rows.get(row["symbol"]))
            later = index.between(ref.gen, fscan.gen)
            listing = [s for s in later if cell_of(s.rows.get(row["symbol"]), cells)[0] == took]
            rec["first_listed"] = {"at": _iso(listing[0].local) if listing else None,
                                   "scans_after_reference": len(later),
                                   "scans_listing_it": len(listing)}
            # did the completed bars under the row change between the two scans?
            a, b = ref.rows.get(row["symbol"]), fscan.rows.get(row["symbol"])
            rec["series"] = series_kind(a[8] if a else None, b[8] if b else None)
            rec["series_all_rows"] = compare_rows(ref, fscan)
            # and did the reading last? the scan after the one the bot followed
            after = index.first_from(fscan.gen + dt.timedelta(seconds=1))
            if after is not None:
                c = after.rows.get(row["symbol"])
                rec["next_scan"] = {"at": _iso(after.local), "commit": after.commit[:8],
                                    "listed_in_cell": cell_of(c, cells)[0] == took,
                                    "series": series_kind(b[8] if b else None, c[8] if c else None)}
                want.add((after.commit, row["symbol"]))
                rec["_next"] = after.commit
            want.add((ref.commit, row["symbol"]))
            if stock and a and a[8] and rec["reference_scan"]["stamped"] != "later_day":
                # an evening reference: was its last close the value the scan
                # before it (stamped after the same close) already carried?
                before = index.between(close_instant(market, ref.local.date())
                                       - dt.timedelta(seconds=1),
                                       ref.gen - dt.timedelta(seconds=1))
                prior = before[-1].rows.get(row["symbol"]) if before else None
                if prior and prior[8]:
                    rec["reference_scan"]["last_close_is_the_earlier_scan_value"] = \
                        prior[8][2] == a[8][2]

    # plan levels: the reference scan's against the fill scan's, and the fill
    # scan's stop against the stop the book row was opened with
    plans = detail_plans(market, want)
    for rec in recs:
        ref_c, fill_c = rec.pop("_ref", None), rec.pop("_fill", None)
        stop0, next_c = rec.pop("_stop0", None), rec.pop("_next", None)
        if fill_c is None:
            continue
        tf = rec["cell"].split()[0]
        b = (plans.get((fill_c, rec["symbol"])) or {}).get(tf)
        if rec["verdict"] == "missed":
            rec["level"] = {"timeframe": tf, "bars": (b or {}).get("sma_window"), **{
                k: ((plans.get((c, rec["symbol"])) or {}).get(tf) or {}).get("level")
                for k, c in (("reference_scan", ref_c), ("fill_scan", fill_c),
                             ("next_scan", next_c))}}
        if b:
            d0 = _rel(b.get("stop"), stop0)
            rec["fill_scan"]["stop_is_book_stop"] = bool(d0 is not None and d0 <= PLAN_TOL)
        if not (rec.get("reference_scan") or {}).get("listed_in_cell"):
            continue
        a = (plans.get((ref_c, rec["symbol"])) or {}).get(tf)
        if not (a and b):
            rec["plan"] = {"levels": "unknown"}
            continue
        de, ds = _rel(a.get("entry"), b.get("entry")), _rel(a.get("stop"), b.get("stop"))
        same = de is not None and ds is not None and de <= PLAN_TOL and ds <= PLAN_TOL
        rec["plan"] = {
            "levels": "same" if same else "moved",
            "entry_ref": a.get("entry"), "entry_fill_scan": b.get("entry"),
            "stop_ref": a.get("stop"), "stop_fill_scan": b.get("stop"),
            "trigger_bar_ref": a.get("trigger_bar"),
            "trigger_bar_fill_scan": b.get("trigger_bar"),
            "entry_diff_pct": None if de is None else round(de * 100, 4),
            "stop_diff_pct": None if ds is None else round(ds * 100, 4)}
        if not same and rec["verdict"] == "closing_scan":
            # a new bar made a new plan: the previous list's plan is not this fill
            rec.update(carried=False, reason="born_at_that_close")
    return recs


# ── the other direction: do the two lists differ at all? ─────────────────────

def _cells_on(day: dt.date) -> dict:
    tag = None
    for name, start in sorted(CYCLE_FROM.items(), key=lambda kv: kv[1]):
        if day.isoformat() >= start:
            tag = name
    return CYCLE_CELLS[tag] if tag else {}


GROUPS = tuple(f"{k}/{r}" for k in ("before_bar_final", "after_bar_final", "later_day")
               for r in ("fresh", "reused"))


def ref_group(market: str, ref: Scan, day: dt.date) -> str:
    """A session's reference scan by when it was stamped and whether it had
    filled any name from the frame cache."""
    return f"{stamped(market, ref.local, day)}/{'reused' if (ref.reused or 0) > 0 else 'fresh'}"


def sessions_of(market: str, scans: list[Scan]):
    """(day, index of its reference scan or None, its in-session scans) for
    every stock session of a studied cycle that published an in-session scan."""
    by_day = collections.defaultdict(list)
    for s in scans:
        by_day[s.local.date()].append(s)
    gens = [s.gen for s in scans]
    for day in sorted(by_day):
        ins = [s for s in by_day[day] if phase(market, s.local) == "in_session"]
        if not _cells_on(day) or not ins:
            continue
        start, end = reference_window(market, day)
        j = bisect.bisect_left(gens, end) - 1
        yield day, (j if j >= 0 and gens[j] >= start else None), ins


def list_drift(market: str, scans: list[Scan]) -> dict:
    """Per stock session with a reference scan: the reference list against the
    lists of that session's own in-session scans (the forming bar dropped, so
    both read completed bars only)."""
    tot = collections.Counter()
    by_group = collections.defaultdict(collections.Counter)
    for day, j, ins in sessions_of(market, scans):
        cells = _cells_on(day)
        tot["sessions"] += 1
        if j is None:
            tot["sessions_without_reference"] += 1
            continue
        ref = candidates(scans[j], cells)
        day_lists = [candidates(s, cells) for s in ins]
        ever = set().union(*[set(x) for x in day_lists])
        first = day_lists[0]
        g = by_group[ref_group(market, scans[j], day)]
        g["sessions"] += 1
        g["reference_names"] += len(ref)
        g["only_on_reference_list"] += len(set(ref) - ever)
        g["only_in_session_lists"] += len(ever - set(ref))
        tot["sessions_compared"] += 1
        tot["in_session_scans"] += len(ins)
        tot["reference_names"] += len(ref)
        tot["only_on_reference_list"] += len(set(ref) - ever)
        tot["only_in_session_lists"] += len(ever - set(ref))
        tot["missing_at_first_scan"] += len(set(ref) - set(first))
        tot["new_at_first_scan"] += len(set(first) - set(ref))
        tot["new_later_in_session"] += len(ever - set(first) - set(ref))
        tot["same_name_other_cell"] += sum(1 for k in set(ref) & set(first) if ref[k] != first[k])
        if all(x == ref for x in day_lists):
            tot["sessions_identical_all_day"] += 1
            g["sessions_identical_all_day"] += 1
    keys = ("sessions", "sessions_without_reference", "sessions_compared",
            "sessions_identical_all_day", "in_session_scans", "reference_names",
            "only_on_reference_list", "only_in_session_lists", "missing_at_first_scan",
            "new_at_first_scan", "new_later_in_session", "same_name_other_cell")
    out = {k: tot[k] for k in keys}
    out["by_reference"] = {
        g: {k: by_group[g][k] for k in ("sessions", "sessions_identical_all_day",
                                        "reference_names", "only_on_reference_list",
                                        "only_in_session_lists")}
        for g in GROUPS if g in by_group}
    return out


# ── did the daily data move under the list? ──────────────────────────────────

def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return round(v[min(len(v) - 1, int(q * len(v)))], 3)


def close_drift(market: str, scans: list[Scan]) -> dict:
    """Per stock session: every row published by BOTH the reference scan and
    the session's freshest in-session scan (the one that filled the fewest
    names from the cache), by series_kind. Both read completed bars only, so
    `revised` is the previous session's close reading differently a session
    later. Three checks sit beside it, each on the revised rows:
      * did the reference scan's value equal the scan BEFORE it that evening
        (so it was carrying an earlier price, not a fresh one)? The same count
        on the unchanged rows is the base rate;
      * which reading did the NEXT session's reference scan side with;
      * how big was the difference.
    Rounded to SPARK_SIG_FIGS, so a smaller revision is not seen."""
    todo = [(day, j, min(ins, key=lambda s: (s.reused or 0, s.gen)))
            for day, j, ins in sessions_of(market, scans) if j is not None]
    groups = collections.defaultdict(collections.Counter)
    sizes = collections.defaultdict(list)
    shares = collections.defaultdict(list)
    points = []                    # evening references: (cache share, share of rows revised)
    bell, bell_sizes = collections.Counter(), []
    by_day = collections.defaultdict(list)
    for s in scans:
        by_day[s.local.date()].append(s)
    for i, (day, j, ses) in enumerate(todo):
        ref, cells = scans[j], _cells_on(day)
        key = ref_group(market, ref, day)
        g = groups[key]
        g["sessions"] += 1
        if reused_share(ref):
            shares[key].append(reused_share(ref))
        before = (g["rows"], g["revised"])
        earlier = None
        if not key.startswith("later_day") and j > 0 \
                and scans[j - 1].gen >= close_instant(market, ref.local.date()):
            earlier = scans[j - 1]
        nxt = None
        if i + 1 < len(todo) and prev_session_day(market, todo[i + 1][0]) == day:
            nxt = scans[todo[i + 1][1]]
        for sym, row in ses.rows.items():
            old = ref.rows.get(sym)
            if old is None:
                continue
            kind = series_kind(old[8], row[8])
            g["rows"] += 1
            g[kind] += 1
            if cell_of(old, cells)[0] != cell_of(row, cells)[0]:
                g["candidate_changed"] += 1
                g["candidate_changed_series_same"] += kind == "same"
            if kind not in ("same", "revised"):
                continue
            was = earlier.rows.get(sym) if earlier else None
            if was and was[8]:
                g[f"{kind}_with_earlier_scan"] += 1
                g[f"{kind}_equal_to_earlier_scan"] += was[8][2] == old[8][2]
            if kind != "revised":
                continue
            try:
                sizes[key].append(abs(old[8][2] - row[8][2]) / abs(row[8][2]) * 100.0)
            except (TypeError, ZeroDivisionError):
                pass
            then = nxt.rows.get(sym) if nxt else None
            if then and then[8]:
                g["revised_next_reference_sides_with_session"] += then[8][3] == row[8][2]
                g["revised_next_reference_sides_with_reference"] += then[8][3] == old[8][2]
                g["revised_with_next_reference"] += 1
        if not key.startswith("later_day") and g["rows"] > before[0]:
            points.append((reused_share(ref) or 0.0,
                           (g["revised"] - before[1]) / (g["rows"] - before[0])))
        # the after-the-bell scan of the previous session against the same reading
        ab = [s for s in by_day[prev_session_day(market, day)]
              if phase(market, s.local) == "after_bell"]
        if ab:
            c = compare_rows(ab[-1], ses)
            bell["sessions"] += 1
            for k, v in c.items():
                bell[k] += v
            for sym, row in ses.rows.items():
                old = ab[-1].rows.get(sym)
                if old and row[8] and row[8][2] and series_kind(old[8], row[8]) == "revised":
                    bell_sizes.append(abs(old[8][2] - row[8][2]) / abs(row[8][2]) * 100.0)
    keys = ("sessions", "rows") + SERIES_KINDS + (
        "revised_with_earlier_scan", "revised_equal_to_earlier_scan",
        "same_with_earlier_scan", "same_equal_to_earlier_scan",
        "revised_with_next_reference", "revised_next_reference_sides_with_session",
        "revised_next_reference_sides_with_reference",
        "candidate_changed", "candidate_changed_series_same")
    out = {"sessions": len(todo), "by_reference": {}, "all": {}}
    total = collections.Counter()
    for key in GROUPS:
        if key not in groups:
            continue
        g = groups[key]
        total.update(g)
        d = {k: int(g[k]) for k in keys}
        d["revised_median_pct"] = _quantile(sizes[key], 0.5)
        d["revised_p90_pct"] = _quantile(sizes[key], 0.9)
        if shares[key]:
            d["reused_share_median"] = _quantile(shares[key], 0.5)
            d["reused_share_max"] = round(max(shares[key]), 3)
        out["by_reference"][key] = d
    out["all"] = {k: int(total[k]) for k in keys}
    # across the evening references: does a bigger cache share go with more
    # revised rows? None when no scan used the cache (nothing varies).
    out["evening_sessions"] = len(points)
    try:
        out["cache_share_vs_revised_correlation"] = round(
            statistics.correlation([x for x, _ in points], [y for _, y in points]), 2)
    except statistics.StatisticsError:
        out["cache_share_vs_revised_correlation"] = None
    out["after_bell_scan"] = {
        **{k: int(bell[k]) for k in ("sessions", "rows") + SERIES_KINDS},
        "revised_median_pct": _quantile(bell_sizes, 0.5)}
    return out


# ── the summary ──────────────────────────────────────────────────────────────

def level_moved(f: dict) -> bool:
    """The plan's level read differently in the reference scan and the scan
    the bot followed."""
    lv = f.get("level") or {}
    d = _rel(lv.get("reference_scan"), lv.get("fill_scan"))
    return d is not None and d > PLAN_TOL


def fill_scan_at_fault(f: dict) -> bool:
    """Was the reading a missed fill was booked on the wrong one? True when
    that scan was short of the previous session's bar, or read the same last
    closes but a level that neither the reference scan nor the next scan had."""
    if f.get("series") == "bar_missing":
        return True
    lv = f.get("level") or {}
    back = _rel(lv.get("next_scan"), lv.get("reference_scan"))
    return bool(f.get("series") == "same" and level_moved(f)
                and back is not None and back <= PLAN_TOL)


def on_shut_day(f: dict) -> bool:
    return (f.get("fill_scan") or {}).get("phase") == "shut_day"


def only_later(f: dict) -> bool:
    """A `same` fill the first final scan did not list: only a later re-scan
    before the open had it."""
    return f["verdict"] == "same" and bool(f.get("first_final_scan")) \
        and not f["first_final_scan"]["listed_in_cell"]


def strict_tally(fills: list[dict]) -> dict:
    """The in-session stock fills on the strictest reading (first_final_scan)."""
    asked = [f for f in fills if "first_final_scan" in f]
    had = [f["first_final_scan"] for f in asked if f["first_final_scan"]]
    return {"asked": len(asked), "with_one": len(had), "none": len(asked) - len(had),
            "listed_in_cell": sum(1 for x in had if x["listed_in_cell"]),
            "is_the_reference_scan": sum(1 for x in had if x["is_reference_scan"])}


def tally(fills: list[dict]) -> dict:
    c = collections.Counter(f["verdict"] for f in fills)
    closing = [f for f in fills if f["verdict"] == "closing_scan"]
    same = [f for f in fills if f["verdict"] == "same"]
    levels = collections.Counter((f.get("plan") or {}).get("levels", "unknown") for f in same)

    def r_sum(verdict):
        vals = [f["r"] for f in fills if f["verdict"] == verdict and f.get("r") is not None]
        return round(sum(vals), 2)

    return {"fills": len(fills), "same": c["same"],
            "booked_in_session": c["same"] + c["missed"] + c["unknown"],
            "booked_on_a_shut_day": sum(1 for f in fills if on_shut_day(f)),
            "same_plan_levels": {k: levels[k] for k in ("same", "moved", "unknown")},
            "book_r": {"same": r_sum("same"), "closing_scan": r_sum("closing_scan"),
                       "missed": r_sum("missed")},
            "closing_scan": c["closing_scan"],
            "closing_scan_born_at_that_close": sum(1 for f in closing if f.get("carried") is False),
            "closing_scan_listed_with_another_plan": sum(
                1 for f in closing if f.get("carried") is False
                and (f.get("reference_scan") or {}).get("listed_in_cell")),
            "closing_scan_carried": sum(1 for f in closing if f.get("carried") is True),
            "missed": c["missed"], "unknown": c["unknown"],
            "missed_fill_scan_at_fault": sum(1 for f in fills if f["verdict"] == "missed"
                                             and fill_scan_at_fault(f)),
            "first_final_scan": strict_tally(fills),
            "missed_by_reason": dict(sorted(collections.Counter(
                f["reason"] for f in fills if f["verdict"] == "missed").items())),
            "unknown_by_reason": dict(sorted(collections.Counter(
                f["reason"] for f in fills if f["verdict"] == "unknown").items()))}


def build() -> dict:
    live = config.VIVEK_BOT_CYCLE_TAG
    notes = []
    if live not in CYCLE_CELLS:
        notes.append(f"live cycle {live} is not in CYCLE_CELLS: its fills are not studied")
    elif {k: tuple(v) for k, v in config.VIVEK_BOT_ENTRY_CELLS.items()} != CYCLE_CELLS[live]:
        notes.append(f"config's entry cells differ from this script's table for {live}")
    fills, lists, closes, history = [], {}, {}, {}
    for market in MARKETS:
        index = ScanIndex(market)
        recs = study_fills(market, index)
        fills += recs
        history[market] = {"scan_commits": len(index.commits),
                           "first_commit": _iso(index.times[0]) if index.times else None,
                           "last_commit": _iso(index.times[-1]) if index.times else None}
        if _session(market) is not None:
            every = index.all()
            lists[market] = list_drift(market, every)
            closes[market] = close_drift(market, every)
    by_market = {m: tally([f for f in fills if f["market"] == m]) for m in MARKETS}
    by_cycle = {c: tally([f for f in fills if f["cycle"] == c]) for c in CYCLE_CELLS}
    by_market_cycle = {m: {c: tally([f for f in fills if f["market"] == m and f["cycle"] == c])
                           for c in CYCLE_CELLS} for m in MARKETS}
    found = [f for f in fills if f.get("fill_scan")]
    quiet = []
    for m, d in lists.items():
        n = sum(g["sessions"] for k, g in d["by_reference"].items()
                if k.startswith("before_bar_final"))
        if n:
            quiet.append(f"before {n} of {d['sessions_compared']} {LABEL[m]} sessions")
    data_commit = _git("log", "-1", "--abbrev=8", "--format=%h %cI", "--",
                       "journal", "public/data").decode().split()
    return {
        "schema": SCHEMA,
        "question": ("Would one signal run a day after the close plus a light price run over "
                     "held names and that run's armed candidates have booked the fills the "
                     "book holds?"),
        "data_commit": ({"commit": data_commit[0], "committed": _iso(
            dt.datetime.fromisoformat(data_commit[1]).astimezone(UTC))}
            if data_commit else None),
        "assumptions": {
            "cycles": {c: {"from": CYCLE_FROM[c], "cells": CYCLE_CELLS[c]} for c in CYCLE_CELLS},
            "grades": list(GRADES), "levels": list(LEVELS),
            "session": {m: config.VIVEK_JOURNAL_SESSION.get(m) for m in MARKETS},
            "feed_delay_min": int(config.VIVEK_JOURNAL_FEED_DELAY_MIN),
            "plan_tolerance": PLAN_TOL, "history_from": HISTORY_FROM,
            "completed_bars": f"a row's last {config.SPARK_BARS} completed daily closes as "
                              f"published (its spark, {config.SPARK_SIG_FIGS} significant "
                              "figures)",
            "reference_scan": {
                "stocks": "the last scan stamped from the previous session's close up to this "
                          "session's open",
                "crypto": "the first scan of the fill's UTC day (of the day before, when "
                          "that first scan booked the fill itself)"},
            "first_final_scan": "stocks only: the first scan stamped once the previous "
                                "session's bar was final (config.BAR_FINAL) and before the "
                                "open"},
        "notes": notes,
        "totals": tally(fills),
        "by_market": by_market, "by_cycle": by_cycle, "by_market_cycle": by_market_cycle,
        "self_check": {
            "fills": len(fills), "fill_scan_found": len(found),
            "fill_scan_reads_the_same_cell": sum(1 for f in found if f["fill_scan"]["agrees"]),
            "fill_scan_stop_is_the_book_stop": sum(
                1 for f in found if f["fill_scan"].get("stop_is_book_stop")),
            "fill_scan_plan_levels_read": sum(
                1 for f in found if "stop_is_book_stop" in f["fill_scan"])},
        "history": history,
        "lists": lists,
        "closes": closes,
        "not_shown_by_history": [
            "The rows the bot read were in memory; the published rows are a copy.",
            "The book's own gates (free slots, the sector cap, the re-entry cooldown, the "
            "earnings buffer, the liquidity gates, the R:R re-check at the fill) are not "
            "replayed. A light run would run the same code on the same book, so they are taken "
            "as equal. For the same reason nobody can say whether a name that was only on the "
            "previous list would have been booked.",
            "The price a light run would have fetched is taken to be the full scan's, since "
            "both would read the same delayed feed at the same minute. A price run that fires "
            "earlier or more often would book sooner, at another price; that is not modelled.",
            "Which names a scan filled from its frame cache is not published, only how many. "
            "That a changed close was an earlier price rests on it matching the scan before.",
            "Why one download carried different older prices for a name from the next one. Only "
            "the result is published.",
            *([f"What a signal run placed after the bar is final would have listed on the nights "
               f"no scan was stamped then ({', '.join(quiet)})."] if quiet else []),
            "A scan that ran but never committed is invisible.",
            "Exits are not tested: a stop, target or time stop needs only a price for a held "
            "name, which the light run fetches by design.",
            "The crypto lists were not compared scan by scan "
            f"({history['crypto']['scan_commits']:,} scan commits for "
            f"{by_market['crypto']['fills']} fills); each crypto fill is judged on its own."],
        "fills": fills,
    }


LABEL = {"asx": "ASX", "nasdaq": "NASDAQ", "crypto": "Crypto"}
CITY = {"asx": "Sydney", "nasdaq": "New York", "crypto": "UTC"}
STAMP_WORDS = {"before_bar_final": "that evening, before the bar was final",
               "after_bar_final": "that evening, after the bar was final",
               "later_day": "on a later day (overnight, a weekend, before the open)"}
REUSE_WORDS = {"fresh": "every name downloaded", "reused": "some names filled from the cache"}


def _pct(n: int, d: int, places: int = 0) -> str:
    return f"{100.0 * n / d:.{places}f}%" if d else "n/a"


def _num(x) -> str:
    try:
        return f"{float(x):.6g}"
    except (TypeError, ValueError):
        return str(x)


def _when(iso: str | None) -> str:
    try:
        d = dt.datetime.fromisoformat(str(iso))
    except ValueError:
        return str(iso)
    return f"{d.day} {d.strftime('%b')} {d.strftime('%H:%M')}"


def _row_words(row: dict | None) -> str:
    if not row:
        return "not listed"
    trig = f"{row['level']} {row['trigger']}" if row.get("trigger") else "no trigger"
    return (f"{row['side']}, {row['grade']}, {trig}, bar {row['trigger_bar']}, "
            f"last close {_num(row['last_close'])}")


def _what_changed(f: dict) -> str:
    """Why a missed fill's two scans disagreed, as far as the rows show."""
    ref, got = f["reference_scan"], f["fill_scan"]
    a, b = ref.get("row") or {}, got.get("row") or {}
    kind, rows = f.get("series"), f.get("series_all_rows") or {}
    if kind == "bar_missing":
        share = _pct(rows.get("bar_missing", 0), rows.get("rows", 0))
        return ("The later scans had lost the previous session's bar "
                f"({share} of that scan's rows had) and triggered on an older one.")
    if kind == "bar_added":
        return "The later scan had one more completed bar: it reached the feed late."
    if kind == "revised":
        text = (f"The last close read {_num(a.get('last_close'))} at the previous close's scan "
                f"and {_num(b.get('last_close'))} in session.")
        if ref.get("last_close_is_the_earlier_scan_value"):
            text += " The first was the price the scan before it already had."
        return text
    if kind == "same" and level_moved(f):
        lv = f["level"]
        text = (f"The last {config.SPARK_BARS} closes were the same, but the {lv['timeframe']} "
                f"{lv['bars']}-bar average read {_num(lv['reference_scan'])} at the previous "
                f"close's scan and {_num(lv['fill_scan'])} in the one the bot followed: ")
        if fill_scan_at_fault(f):
            return text + ("that download carried different older prices. The next scan read "
                           f"{_num(lv['next_scan'])} again.")
        return text + "the older prices behind it had changed."
    if kind == "same":
        return (f"Both scans read the same last {config.SPARK_BARS} closes. The row changed in "
                "session; the history does not show why.")
    if a.get("last_close") != b.get("last_close"):
        return (f"The completed bars differed: last close {_num(a.get('last_close'))} "
                f"against {_num(b.get('last_close'))}.")
    return "The completed bars differed between the two scans."


def _dated(fills: list[dict]) -> str:
    """'NGI, PMT, SNL on 2026-09-21; OBL on 2026-12-01'."""
    by = collections.defaultdict(list)
    for f in fills:
        by[f["entry_date"]].append(f["symbol"])
    return "; ".join(f"{', '.join(names)} on {day}" for day, names in sorted(by.items()))


def _of(n: int, total: int) -> str:
    return f"all {total}" if n == total else f"{n} of the {total}"


def _signed(x: float) -> str:
    return f"{x:+.2f}R"


def render_md(s: dict) -> str:
    t, fills = s["totals"], s["fills"]
    n, ins = t["fills"], t["booked_in_session"]
    cycles = [c for c in s["by_cycle"] if s["by_cycle"][c]["fills"]]
    empty = [c for c in s["by_cycle"] if not s["by_cycle"][c]["fills"]]
    bell = [f for f in fills if f["verdict"] == "closing_scan"]
    stock_bell = [f for f in bell if f["market"] != "crypto"]
    data = s.get("data_commit") or {}
    stock = [m for m in MARKETS if _session(m)]
    cut = "; ".join(f"{_session(m)[2] // 60}:{_session(m)[2] % 60:02d} {CITY[m]}" for m in stock)
    final = "; ".join(f"{config.BAR_FINAL[m][1]}:{config.BAR_FINAL[m][2]:02d} {CITY[m]}"
                      for m in stock)
    lv = t["same_plan_levels"]
    out = ["# Light price run: would it have booked the same fills?", ""]
    out.append("Report only: nothing reads this file. Written by "
               "`python3 scripts/research/light_run_study.py --write` from the book and the "
               f"scan files as committed at `{data.get('commit')}` "
               f"({str(data.get('committed'))[:16].replace('T', ' ')} UTC). "
               "Every fill is in `summary.json` beside it.")
    out += ["", "## The question", ""]
    out.append("The plan is one full **signal run** per market after the close, which lists the "
               "next session's armed candidates, and a light **price run** in the session that "
               "fetches only the held names and that list. Would that have booked the fills the "
               "paper book holds?")
    out += ["", "## The answer", ""]
    out.append(f"Mostly yes. The book holds {n} fills from {' and '.join(cycles)}"
               + (f" ({', '.join(empty)} has none yet)" if empty else "")
               + f". {ins} were booked in session, which is the light run's job, and "
               f"{t['closing_scan']} by the closing scan.")
    shut = [f for f in fills if on_shut_day(f)]
    if shut:
        out.append(f"{len(shut)} of the {ins} fell on a day the exchange was shut "
                   f"({_dated(shut)}): the bot has had a rule against that since 22 December "
                   "2026, and a light run would keep it.")
    out.append("")
    out.append(f"- **{t['same']} of the {ins} in-session fills ({_pct(t['same'], ins)}) are the "
               "same fill.** The previous close's scan already listed the name in the same "
               "cell, so a light run prices it at the same minute off the same feed and books "
               f"it. For {lv['same']} of them the entry and stop were the same to within "
               f"{s['assumptions']['plan_tolerance'] * 100:g}% in both scans.")
    fault = t["missed_fill_scan_at_fault"]
    out.append(f"- **{t['missed']} ({_pct(t['missed'], ins)}) would have been missed.** The "
               "previous close's scan did not list the name in that cell. A later full scan "
               "did, and the bot followed it."
               + (f" For {fault} of the {t['missed']} that later reading was the wrong one."
                  if fault else ""))
    st = t["first_final_scan"]
    if st["with_one"]:
        late = [f for f in fills if only_later(f)]
        old = [f for f in late if f["first_final_scan"]["series"] in ("revised", "bar_added")]
        out.append(f"- **On the strictest reading it is {st['listed_in_cell']} of "
                   f"{st['with_one']} ({_pct(st['listed_in_cell'], st['with_one'])}).** The list "
                   "above is the last one before the open, some days an overnight or weekend "
                   "re-scan that a single signal run would not have. The first scan stamped once "
                   f"the bar was final ({final}) listed "
                   + ", ".join(f"{LABEL[m]} {x['listed_in_cell']} of {x['with_one']}"
                               for m, x in ((m, s["by_market"][m]["first_final_scan"])
                                            for m in stock) if x["with_one"])
                   + "."
                   + (f" {len(late)} of the same fills were on a later re-scan only "
                      f"({_dated(late)}); that first scan still read an older price for "
                      f"{_of(len(old), len(late))}." if late else "")
                   + (f" The other {st['none']} stock fills had no such scan to ask."
                      if st["none"] else ""))
    new = t["closing_scan_born_at_that_close"]
    moved_plan = t["closing_scan_listed_with_another_plan"]
    out.append(f"- **{t['closing_scan']} fills were booked by the closing scan itself**, minutes "
               f"after it first read that day's bar. {new} of them were new at that close"
               + (f" ({new - moved_plan} not on the previous list, {moved_plan} on it with another "
                  "plan)" if moved_plan else "")
               + ": only a signal run that still books could have those."
               + (f" The other {t['closing_scan_carried']} were already on the previous list."
                  if t["closing_scan_carried"] else ""))
    if t["unknown"]:
        out.append(f"- {t['unknown']} could not be judged.")
    held = []
    for m in stock:
        for key, d in s["lists"][m]["by_reference"].items():
            kind, reuse = key.split("/")
            if kind == "later_day":
                continue
            differ = d["only_on_reference_list"] + d["only_in_session_lists"]
            held.append((m, reuse, differ, d["reference_names"]))
    if held:
        parts = []
        for m in stock:
            for reuse in ("fresh", "reused"):
                rows = [h for h in held if h[0] == m and h[1] == reuse]
                if rows:
                    a, b = sum(h[2] for h in rows), sum(h[3] for h in rows)
                    parts.append(f"{LABEL[m]}, {REUSE_WORDS[reuse]}: {a:,} against {b:,} "
                                 f"listed ({_pct(a, b, 1)})")
        out.append("- **The whole list barely moves when the evening scan downloaded every "
                   "name.** Names on one side only, that evening's list or the next session's, "
                   "against the names it listed (a name counts once a session): "
                   + "; ".join(parts) + ".")
    out += ["", "## Counts per market", ""]
    out.append("| Market | Fills | Booked in session | Same fill | Missed | "
               "Booked by the closing scan | Cannot say |")
    out.append("|---|---|---|---|---|---|---|")
    for label, b in [(LABEL[m], s["by_market"][m]) for m in MARKETS] + [("All", t)]:
        out.append(f"| {label} | {b['fills']} | {b['booked_in_session']} | {b['same']} | "
                   f"{b['missed']} | {b['closing_scan']} "
                   f"({b['closing_scan_born_at_that_close']} new at that close) | "
                   f"{b['unknown']} |")
    out.append("")
    out.append("By cycle: " + "; ".join(
        f"{c} {b['fills']} fills ({b['same']} same, {b['missed']} missed, "
        f"{b['closing_scan']} by the closing scan)" if b["fills"] else f"{c} none yet"
        for c, b in s["by_cycle"].items()) + ".")
    r = t["book_r"]
    out.append("")
    out.append("For scale, what those fills have made in the book so far (booked R plus open R "
               f"at the last mark): the {t['same']} same fills {_signed(r['same'])} in total, "
               f"the {t['missed']} missed {_signed(r['missed'])}, the {t['closing_scan']} "
               f"booked by the closing scan {_signed(r['closing_scan'])}.")
    out += ["", "## Terms", ""]
    out.append("- **Cell**: a timeframe and trigger the bot may trade, for example 1W reclaim.")
    out.append("- **Previous close's scan**: the stand-in for the signal run. For a stock fill "
               "it is the last scan stamped from the previous session's close up to the open. "
               "For crypto it is the first scan of the fill's UTC day, because the daily bar "
               "closes at 00:00 UTC.")
    out.append("- **Closing scan**: a stock scan stamped from the close to the bot's cut-off "
               f"15 minutes later ({cut}), or crypto's first scan of the UTC day. It is the "
               "first scan to read that day's bar as complete, and the bot can still book.")
    out.append("- **Same fill**: same name, same cell and, run at the same minute, the same "
               "price. A price run that fires earlier or more often than today's scans would "
               "book the same name sooner, at that minute's price.")
    out.append("- **Different last close**: a later scan reads the last completed close "
               "differently while the closes before it are unchanged (to "
               f"{config.SPARK_SIG_FIGS} significant figures). A row whose whole series moved, as "
               "after a dividend, or that gained or lost a bar is not counted.")
    out += ["", "## The fills a light run would have missed", ""]
    missed = [f for f in fills if f["verdict"] == "missed"]
    if not missed:
        out.append("None.")
    else:
        out.append("| Fill | Cell | Booked (market time) | Previous close's scan showed | "
                   "The scan the bot followed showed | What changed |")
        out.append("|---|---|---|---|---|---|")
        for f in missed:
            ref, got = f["reference_scan"], f["fill_scan"]
            out.append(f"| {LABEL[f['market']]} {f['symbol']} | {f['cell']} | "
                       f"{_when(got['at'])} {CITY[f['market']]} | {_when(ref['at'])}: "
                       f"{_row_words(ref.get('row'))} | {_row_words(got.get('row'))} | "
                       f"{_what_changed(f)} |")
        moved = sum(1 for f in missed if f.get("series") != "same" or level_moved(f))
        wrong = [f for f in missed if fill_scan_at_fault(f)]
        out.append("")
        out.append("A weekly bar carries its Friday's date and a 3-day bar the date it starts, "
                   "so a weekly bar can be dated after the scan.")
        out.append("")
        out.append(f"In {_of(moved, len(missed))} the daily prices under the row were not "
                   "the same in the two scans. Both read completed bars only, so the data "
                   "itself changed in between. Repeated full scans pick such a change up; a "
                   "single signal run does not, and the light run would trade the older list "
                   "all session.")
        if wrong:
            out.append("")
            out.append(f"In {len(wrong)} of them ({', '.join(f['symbol'] for f in wrong)}) the "
                       "scan the bot followed was the one at fault: it was short of the previous "
                       "session's bar, or read older prices that neither the previous close's "
                       "scan nor the next one had. A miss like that is not the light run's loss.")
    out += ["", "## Booked by the closing scan", ""]
    new_bell = sum(1 for f in stock_bell if f.get("carried") is False)
    again = [f for f in stock_bell if (f.get("next_session") or {}).get("listed_in_cell")]
    itself = sum(1 for f in again if f["next_session"].get("is_this_scan"))
    out.append(f"{len(stock_bell)} stock fills were booked between the bell and the bot's "
               f"cut-off ({cut}), on a scan that had just read that day's bar. "
               f"{new_bell} of them were new at that close. "
               f"A signal run placed after the bar is final ({final}) is past the cut-off and "
               "would book none of them. "
               f"{len(again)} of the {len(stock_bell)} were in the same cell on the last list "
               "written before the next open"
               + (f" (for {itself} that list is the booking scan itself: nothing ran after it)"
                  if itself else "")
               + ", so a light run would have priced them a session later, at that day's "
               "price. Keeping the fills as they are means a signal run that still books "
               "inside the cut-off.")
    out.append("")
    for m in MARKETS:
        rows = [f for f in bell if f["market"] == m]
        if rows:
            out.append(f"- {LABEL[m]} ({len(rows)}): "
                       + ", ".join(f"{f['symbol']} {f['entry_date']}"
                                   + (" (already listed)" if f.get("carried") else "")
                                   for f in rows) + ".")
    halves = []
    for m in stock:
        ab = (s["closes"].get(m) or {}).get("after_bell_scan") or {}
        if ab.get("rows"):
            halves.append(f"{LABEL[m]} {_pct(ab['revised'], ab['rows'], 1)} "
                          f"({ab['revised']:,} of {ab['rows']:,}, typically by "
                          f"{ab['revised_median_pct'] or 0:.2g}%)")
    if halves:
        out.append("")
        out.append("How finished was the bar those fills were read from? Of all the rows an "
                   "after-the-bell scan published, the share with a different last close a "
                   "session later: " + ", ".join(halves) + ".")
    out += ["", "## Where the two lists differ, and why", ""]
    out.append("The fills are only the names the bot took. This sets the whole list from the "
               "previous close's scan (longs at A or A+ with an armed plan in a bot cell, the "
               "book's own gates not applied) against the lists of that session's in-session "
               "scans, and counts the published rows with a different last close a session "
               "later.")
    out.append("")
    out.append("| Market | Previous close's scan was stamped | Sessions | Lists identical all "
               "session | Names on its list | On its list only | On in-session lists only | "
               "Rows with a different last close next session |")
    out.append("|---|---|---|---|---|---|---|---|")
    for m in stock:
        for key, d in s["lists"][m]["by_reference"].items():
            kind, reuse = key.split("/")
            c = s["closes"][m]["by_reference"].get(key) or {}
            out.append(f"| {LABEL[m]} | {STAMP_WORDS[kind]}; {REUSE_WORDS[reuse]} | "
                       f"{d['sessions']} | {d['sessions_identical_all_day']} | "
                       f"{d['reference_names']} | {d['only_on_reference_list']} | "
                       f"{d['only_in_session_lists']} | {c.get('revised', 0):,} of "
                       f"{c.get('rows', 0):,} "
                       f"({_pct(c.get('revised', 0), c.get('rows', 0), 1)}) |")
    out.append("")
    out.append("A name on its list only is one a light run would have carried, and could have "
               "booked, while no full scan that session listed it. A name on in-session lists "
               "only is one a light run would not have had.")
    for m in stock:
        by = s["closes"][m]["by_reference"]
        bad = [by[k] for k in by if k.endswith("/reused") and not k.startswith("later_day")]
        good = [by[k] for k in by if k.endswith("/fresh") and not k.startswith("later_day")]
        if not bad:
            continue
        tot = collections.Counter()
        for d in bad:
            tot.update({k: v for k, v in d.items() if isinstance(v, int)})
        mid = max(d["reused_share_median"] for d in bad)
        hi = max(d["reused_share_max"] for d in bad)
        med = max(d["revised_median_pct"] or 0 for d in bad)
        corr = s["closes"][m].get("cache_share_vs_revised_correlation")
        out.append("")
        out.append(f"**{LABEL[m]}: the closing scan often reads an earlier price as the "
                   "close.** When a download drops names the scan fills them from its frame "
                   "cache, with whatever an earlier scan fetched, and after the bell that "
                   "frame's last bar is read as the finished day. In "
                   f"{tot['sessions']} sessions the previous close's scan, stamped that "
                   f"evening, had filled names that way: typically {mid * 100:.0f}% of them, at "
                   f"most {hi * 100:.0f}%. {tot['revised']:,} of the {tot['rows']:,} rows "
                   "both scans published "
                   f"({_pct(tot['revised'], tot['rows'], 1)}) then read a last close that the "
                   f"next session read differently (typically by {med:.1f}%). Where a scan "
                   "before it that evening had the name too, the value was exactly that scan's in "
                   f"{tot['revised_equal_to_earlier_scan']:,} of "
                   f"{tot['revised_with_earlier_scan']:,}, against "
                   f"{_pct(tot['same_equal_to_earlier_scan'], tot['same_with_earlier_scan'])} "
                   "of the rows that did not change, and the next close's scan sided with "
                   "the session's reading in "
                   f"{tot['revised_next_reference_sides_with_session']:,} of "
                   f"{tot['revised_with_next_reference']:,}."
                   + (f" The more names came from the cache, the more rows changed "
                      f"(correlation {corr:.2f} over {s['closes'][m]['evening_sessions']} "
                      "sessions)." if corr is not None else ""))
        if good:
            g = collections.Counter()
            for d in good:
                g.update({k: v for k, v in d.items() if isinstance(v, int)})
            out.append(f"In the {g['sessions']} sessions where that scan downloaded every "
                       f"name, {g['revised']:,} of {g['rows']:,} rows "
                       f"({_pct(g['revised'], g['rows'], 1)}) differed.")
    changed = []
    for m in stock:
        a = s["closes"][m]["all"]
        if a.get("candidate_changed"):
            diff = a["candidate_changed"] - a["candidate_changed_series_same"]
            changed.append(f"{LABEL[m]} {diff} of {a['candidate_changed']}")
    if changed:
        out.append("")
        out.append("Of the rows whose bot cell was not the same in the two scans (a cell in one "
                   "and none in the other, or another cell), those whose completed closes also "
                   "differed: " + ", ".join(changed) + ".")
    out += ["", "## What a signal run needs, from the above", ""]
    stale = [f for f in fills if (f.get("first_final_scan") or {}).get("listed_in_cell") is False
             and f["first_final_scan"]["series"] in ("revised", "bar_added")]
    out.append("- Every listed name read off a frame fetched after the bar is final. A name the "
               "cache filled in carries an earlier price: fetch it again or leave it off the "
               "list. The bot already refuses to fill off a cached frame; the published list "
               "does not."
               + (f" It costs fills: {', '.join(f['symbol'] for f in stale)} were not on the "
                  "first list written once the bar was final because it read an older price for "
                  "them." if stale else ""))
    out.append("- A ruling on the after-the-bell fills: a booking pass inside the cut-off, or "
               "those fills move to the next session.")
    out += ["", "## What the history cannot show", ""]
    out += [f"- {line}" for line in s["not_shown_by_history"]]
    out += ["", "## How it was read", ""]
    c, h = s["self_check"], s["history"]
    out.append("Each fill's own scan is the last one stamped before the fill. As a check on "
               f"the method, that scan was found for {c['fill_scan_found']} of {c['fills']} "
               "fills, its published row walks to the cell the fill was booked on for "
               f"{c['fill_scan_reads_the_same_cell']}, and its plan's stop is the stop the book "
               f"row was opened with for {c['fill_scan_stop_is_the_book_stop']}. Scan commits "
               f"since {s['assumptions']['history_from'][:10]}: "
               + ", ".join(f"{LABEL[m]} {h[m]['scan_commits']:,}" for m in MARKETS)
               + " (every stock scan was read; crypto scans were read around its fills).")
    for note in s.get("notes") or []:
        out.append(f"- Note: {note}.")
    return "\n".join(out) + "\n"


def dumps(summary: dict) -> str:
    """Pretty JSON with one fill per line (the list is the bulk of the file)."""
    head = dict(summary, fills="@FILLS@")
    text = json.dumps(head, indent=1, allow_nan=False, ensure_ascii=True)
    rows = ",\n  ".join(json.dumps(f, allow_nan=False, ensure_ascii=True, separators=(",", ":"))
                        for f in summary["fills"])
    return text.replace('"@FILLS@"', "[\n  " + rows + "\n ]" if rows else "[]") + "\n"


def _write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, suffix=".tmp",
                                     encoding="utf-8", newline="\n") as f:
        f.write(text)
        tmp = f.name
    os.chmod(tmp, 0o644)           # a temp file is created owner-only
    os.replace(tmp, path)


def self_test() -> int:
    """The pure helpers on hand-made cases (no git, no files). Exit 0 = pass."""
    def at(market, y, mo, d, h, mi):
        return dt.datetime(y, mo, d, h, mi, tzinfo=tz_of(market))

    def row(side="L", grade="A+", level="weekly", armed=None, first="reclaim"):
        return (side, grade, level, armed or {}, first, None, None, 1.0, None)

    def index_of(*stamps):
        """An ASX index holding scans stamped at these (month, day, hour,
        minute) Sydney times, each committed five minutes after its stamp."""
        ix = ScanIndex.__new__(ScanIndex)
        local = [at("asx", 2026, *x) for x in stamps]
        ix.market, ix.tz = "asx", tz_of("asx")
        ix.times = [x.astimezone(UTC) + dt.timedelta(minutes=5) for x in local]
        ix.commits = [(t, str(i)) for i, t in enumerate(ix.times)]
        ix._cache = {i: Scan(str(i), x.astimezone(UTC), x, {}) for i, x in enumerate(local)}
        return ix

    def first_of(*stamps):
        got = first_final_scan("asx", index_of(*stamps), mon)
        return got and got.local.strftime("%d %H:%M")

    def missed(series, ref, fill, nxt):
        return fill_scan_at_fault({"series": series, "level": {
            "reference_scan": ref, "fill_scan": fill, "next_scan": nxt}})

    r = _series([1.0, 2.0, 3.0, 4.0])
    old, new = CYCLE_CELLS["hc4-2"], CYCLE_CELLS["hc4-3"]
    mon, fri = dt.date(2026, 11, 23), (2026, 11, 20)
    cases = [
        ("series same", series_kind(r, _series([1.0, 2.0, 3.0, 4.0])), "same"),
        ("series revised", series_kind(r, _series([1.0, 2.0, 3.0, 5.0])), "revised"),
        ("series bar_missing", series_kind(r, _series([0.5, 1.0, 2.0, 3.0])), "bar_missing"),
        ("series bar_added", series_kind(r, _series([2.0, 3.0, 4.0, 9.0])), "bar_added"),
        ("series other", series_kind(r, _series([9.0, 9.0, 9.0, 9.0])), "other"),
        ("series unknown", series_kind(r, _series(None)), "unknown"),
        # Monday 23 Nov 2026, Sydney: the bell is 16:00, the bot's cut-off 16:15
        ("09:59", phase("asx", at("asx", 2026, 11, 23, 9, 59)), "pre_open"),
        ("10:00", phase("asx", at("asx", 2026, 11, 23, 10, 0)), "in_session"),
        ("15:59", phase("asx", at("asx", 2026, 11, 23, 15, 59)), "in_session"),
        ("16:00", phase("asx", at("asx", 2026, 11, 23, 16, 0)), "after_bell"),
        ("16:15", phase("asx", at("asx", 2026, 11, 23, 16, 15)), "after_bell"),
        ("16:16", phase("asx", at("asx", 2026, 11, 23, 16, 16)), "post_close"),
        ("a Saturday", phase("asx", at("asx", 2026, 11, 21, 12, 0)), "shut_day"),
        ("window", reference_window("asx", mon),
         (at("asx", *fri, 16, 0), at("asx", 2026, 11, 23, 10, 0))),
        ("stamp 16:45", stamped("asx", at("asx", *fri, 16, 45), mon), "after_bar_final"),
        ("stamp 16:20", stamped("asx", at("asx", *fri, 16, 20), mon), "before_bar_final"),
        ("stamp Sunday", stamped("asx", at("asx", 2026, 11, 22, 9, 0), mon), "later_day"),
        ("1W reclaim", cell_of(row(armed={"1W": "reclaim"}), old), (("1W", "reclaim"), "ok")),
        ("trigger from the row", cell_of(row(armed={"1W": None}, first="break"), old),
         (("1W", "break"), "ok")),
        ("falls through to 3D", cell_of(row(armed={"1W": "retest", "3D": "reclaim"}), old),
         (("3D", "reclaim"), "ok")),
        ("no 3D cell in hc4-3", cell_of(row(armed={"1W": "retest", "3D": "reclaim"}), new),
         (None, "not_armed")),
        ("1D break", cell_of(row(armed={"1D": "break"}), new), (("1D", "break"), "ok")),
        ("short", cell_of(row(side="S", armed={"1W": "reclaim"}), old), (None, "short_side")),
        ("B+", cell_of(row(grade="B+", armed={"1W": "reclaim"}), old), (None, "below_grade")),
        ("daily level", cell_of(row(level="daily", armed={"1W": "reclaim"}), old),
         (None, "level_gate")),
        ("absent", cell_of(None, old), (None, "not_listed")),
        # the bar is final at 16:40 Sydney and 16:30 New York, summer and winter
        ("final, Sydney summer", bar_final_instant("asx", dt.date(2026, 11, 20)),
         dt.datetime(2026, 11, 20, 5, 40, tzinfo=UTC)),
        ("final, Sydney winter", bar_final_instant("asx", dt.date(2026, 9, 18)),
         dt.datetime(2026, 9, 18, 6, 40, tzinfo=UTC)),
        ("final, New York winter", bar_final_instant("nasdaq", dt.date(2026, 11, 20)),
         dt.datetime(2026, 11, 20, 21, 30, tzinfo=UTC)),
        ("final, New York summer", bar_final_instant("nasdaq", dt.date(2026, 9, 18)),
         dt.datetime(2026, 9, 18, 20, 30, tzinfo=UTC)),
        # Friday 16:38 was committed at 16:43 but stamped before the bar was final
        ("first final scan", first_of((11, 20, 16, 38), (11, 20, 16, 45), (11, 22, 9, 0)),
         "20 16:45"),
        ("a weekend re-scan is the first", first_of((11, 20, 16, 14), (11, 22, 9, 0)), "22 09:00"),
        ("none before the open", first_of((11, 20, 16, 14), (11, 23, 10, 5)), None),
        # the scan a missed fill was booked on: at fault, or not?
        ("short of a bar", missed("bar_missing", 1.0, 1.0, 1.0), True),
        ("one scan's level", missed("same", 114.807, 117.575, 114.807), True),
        ("the level stayed moved", missed("same", 114.807, 117.575, 117.575), False),
        ("no next scan", missed("same", 114.807, 117.575, None), False),
        ("a revised close", missed("revised", 1.617, 1.617, 1.617), False),
    ]
    bad = [(name, got, want) for name, got, want in cases if got != want]
    for name, got, want in bad:
        print(f"self-test FAILED: {name}: got {got!r}, want {want!r}")
    print(f"self-test: {len(cases) - len(bad)} of {len(cases)} cases pass")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true",
                    help="rewrite data/research/light_run/summary.json and summary.md")
    ap.add_argument("--self-test", action="store_true",
                    help="check the pure helpers on hand-made cases and exit (no git)")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    summary = build()
    md = render_md(summary)
    if args.write:
        _write(OUT_DIR / "summary.json", dumps(summary))
        _write(OUT_DIR / "summary.md", md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
