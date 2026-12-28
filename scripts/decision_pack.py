#!/usr/bin/env python3
"""Numbers behind the owner's decision pack (REFINE200, 2026-10-14).

    python scripts/decision_pack.py            # from the repo root

Recomputes every live-book and evidence figure quoted in
docs/DECISIONS_2026-10-14.md from the COMMITTED files, so the pack can be
re-read on any later day without re-deriving anything by hand:

  journal/vivek_bot_book.<market>.json    the paper book (closed + open rows)
  public/data/vivek_backtest_longonly.json  the 10y long-only replay
  data/edge_rosters.json (+ its monthly shards)  A+ rosters, aligned names included
  data/alert_forward_returns.json         multi-lens alignments
  data/history/asx/<SYMBOL>.json          completed ASX bars (archive)

READ-ONLY: it opens files for reading and prints to stdout. Nothing is
written, nothing is downloaded, and nothing under scanner/broker/ is
imported (tests/test_decision_pack.py pins all three). STDLIB-ONLY: the two
scanner modules it reads, scanner.time_stop and scanner.config (the rules-exit
list, the holiday table), and scripts/alert_edge_report.py, whose roster
statistics it prints, are standard library only, and the test walks the whole
import tree.

THE PRE-REGISTRATION (PREREG below) is FROZEN on 2026-10-14, deliberately
hardcoded beside the code that evaluates it -- the evidence_brief pattern.
The point of writing a threshold down before the data arrives is that it
cannot be moved once the data is in; a test pins the doc's register to these
numbers, so moving one means editing both in plain sight. ASCII prints only.
Two register changes were set on 3 Nov 2026 (NEXT100 #5, owner-approved,
each written before the data it judges): PR-1 carries its replay-veto read
(`veto`), which holds its first-read trip for one FINAL re-read at its second
n; and hc4-2's live lines are read by ENTRY COHORT (`"read": "entry"`): the
cycle's first n entries, each at its time-stop horizon, instead of the first
n closes (in close order the quick losers land first).
hc4-4's five lines (PR-17..PR-21) were FROZEN on 2026-12-24 (his number 18):
drafted for hc4-3 and moved to hc4-4, which they read by entry cohort. PR-19
has a deadline and is the one line that asks the date (utc_today, or the
`today` handed to evaluate / main); PR-21 is the GO line (evaluate_go).

OPEN ROWS AND THE TIME STOP (NEXT100 #4). An open row is valued at what it
has booked (`realized_r`: a runner's TP legs, less the entry cost) PLUS its
open part at today's mark (`unreal_r`). Every projected or scheduled
time-stop day is scanner.time_stop.time_stop_due's -- the engine's day
max_hold + 1, moved on a stock market to the next session when it lands on a
weekend or on a full-day closure in scanner.config.MARKET_HOLIDAYS.

SHUT DAYS (owner, 2026-12-22: "stop the bot trading on days the market's
shut"). The engine books nothing on a listed closure, so the pack no longer
warns of a time stop "on a shut market": it lists the stops a closure moved
(holiday_stops) and audits what the book booked on a closure
(shut_day_bookings) -- the Thanksgiving 2026 rows from before the ruling,
kept as taken, and a fault to chase if one is ever dated after it.

THE REPLAY SUMMARY (NEXT100 #6). Beside every checkpoint read the pack prints
the standard error of the read's mean R (sample SD / sqrt n), the ISO weeks
its entries span, and the replay's figure for the same cohort entered in the
same ISO weeks, read from data/research/decision_replay/summary.json (the
decision replay writes it; without the file the line says so). Schema 1, the
live-rules arm only:

    {"schema": 1,
     "generated_at": "2026-11-03T10:00:00Z",   # ISO timestamp
     "run": {...},                             # free-form: run id, code, window
     "trades": [{"m": "asx",                   # market: asx | nasdaq | crypto
                 "s": "BHP",                   # symbol
                 "cell": "3D reclaim",         # 1W reclaim | 1W break | 3D reclaim | 1D break
                 "grade": "A+",                # A+ | A
                 "entry": "2026-09-28",        # entry date, YYYY-MM-DD
                 "exit": "2026-10-20",         # exit date, or null while still open
                 "r": -0.42,                   # R of the trade (a mark when open)
                 "reason": "stop"}]}           # exit reason (stop, time, trail, ...)

A same-weeks figure averages the CLOSED trades (exit set) of the cohort
(all / cell / market / grade, as the live line spells it) entered in the
read's ISO weeks; trades still open are counted apart.

The writer is scanner/replay_summary.py (NEXT100 #14): decision_replay.yml's
commit-summary job commits the file after every replay, beside inputs.json
(per sampled name: first/last bar, bar count, a digest of the closes, so a
moved verdict can be told apart from re-based data). summary.json also
carries a free-form "variants" block (each variant's verdict and R per
slot-month) the reader above ignores.

THE SCOREBOARD (22 Dec 2026, game plan phase 3; REPORT ONLY). Nothing below
is stamped on a row, read by a trade path or judged by the register:
  * CLOSES PLUS OPEN ROWS. Beside every rules-closes figure the pack prints
    the same cohort with its open rows added: each rules close at its
    realised R, each open row at booked + open R (book_r), with the standard
    error of the mean. Closes alone leave the runners out. An open row is a
    mark, not a result; hand closes stay out, as in every rules figure.
  * THREE WAYS. Each cycle in total R, in dollars as sized (R x the row's own
    risk_usd, the book's one R-to-dollars rule) and in dollars at an equal
    risk a trade (config.VIVEK_PACK_EQUAL_RISK_PCT of the position notional),
    per currency, never added.
  * ENTRY STAMPS. Mean R by `score`, by the third of its run a fill ranked in
    (`rank` / `rank_of`) and by `trigger_bar_forming` per cell; a cut under
    config.VIVEK_PACK_MIN_N rows says "too few to read".
  * ASSUMED TABLES. config.VIVEK_ASSUMED_BROKER_MIN_FEE (a minimum commission
    per fill) and config.VIVEK_ASSUMED_TICK_SIZE (price steps) are UNVERIFIED
    guesses, no broker is chosen. From them the pack prints R net of the fee
    shortfall (the minimum less the commission the book already charged, per
    fill) and what whole units and tick rounding do to a row's size, stop and
    TP1. The shortfall in R and the share whole units keep depend on the
    size of the position, and the book holds rows from before the resizes:
    whole units are read on the rows held at today's notional only, and a
    fee line says how many of its rows were held at another size
    (other_size()). A tick in R does not depend on the size.
  * RE-ENTRIES. A symbol bought again within the cooldown window of its own
    close, by the first trade's exit, with the second trade's result.
  * THE REPLAY'S CYCLE. One line under the checkpoints header: the summary's
    run.cycle_tag against config.VIVEK_BOT_CYCLE_TAG ("!!" when they differ).
  * FILL AND CLOSE STAMPS, read when a row carries them (the paper-book run
    writes them, from new fills and closes on; the pack only reads, and a
    section with none says "no stamped rows yet"):
      resting_stop {"hit": "YYYY-MM-DD" | null, "px", "r"}  a row closed
          before TP1: the first daily bar after the fill bar whose low
          reached the ORIGINAL stop, filled at the stop or at that bar's open
          when it gapped through; r before costs (resting_value takes the
          row's own cost_r off). Since 29 Dec 2026 a rules close that DID
          reach TP1 carries it too, with "tp1": true, "tp1_day" and
          "tp1_bar" (true = the TP1 bar itself traded at or under the stop:
          counted as not touched): the same three read over the bars before
          the TP1 bar only. Those rows are in WHERE THE STOP IS FILLED and
          the scoreboard, never in the before-TP1 table.
  * WHERE THE STOP IS FILLED (29 Dec 2026, the decision doc's "Where a stop
    gets filled"; report only, NOT a register line). One read of the
    resting-order R less the booked R over the rules closes of rows opened
    from config.VIVEK_PACK_RESTING_FROM that carry fill_bar and the stamp:
    TOO EARLY / NO READ / SHOWS A SAVING / NOT SHOWN (stop_fill_read; the
    numbers are config.VIVEK_PACK_RESTING_*, the date is handed in as the
    deadline line's is).
      stop_bar {"date", "open", "low"}   the exit day's bar on a stop or
          trail exit: the gap / scan-lag split for every market (used only
          when its date is the row's exit_date; the ASX archive is the
          fallback)
      fill_bar {"date", "open"}, post_bell true, next_open {"date", "open"}
          the paper fill against that day's open, and an after-the-bell fill
          against the next session's open
      sma_window   the bars in the average the level was read from
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:          # runnable as `python scripts/decision_pack.py`
    sys.path.insert(0, ROOT)
from scanner import config  # noqa: E402  (stdlib-only constants)
from scanner.config import MARKET_HOLIDAYS  # noqa: E402  (stdlib-only)
from scanner.time_stop import time_stop_due  # noqa: E402  (stdlib-only: the one definition)
from scripts import alert_edge_report as aer  # noqa: E402  (stdlib-only: the rosters' statistics)

MARKETS = ("asx", "nasdaq", "crypto")
REPLAY_SUMMARY = "data/research/decision_replay/summary.json"   # NEXT100 #6, schema above

# The ONE definition of a rules exit (NEXT100 #9): config.VIVEK_BOT_RULES_EXITS,
# which the site reads from bot_rules.json (journal.js / app.js / status.js
# MECHANICAL_EXITS are its offline fallbacks; parity pinned by the tests).
# Anything else -- "manual", or no reason at all -- was a hand close. Config's
# list is APPEND-ONLY (tests/test_rules_exits.py), so the frozen checkpoints
# below never lose a reason they counted.
MECHANICAL_EXITS = config.VIVEK_BOT_RULES_EXITS

# The hc4-1 cycle as it was defined when the pack was written. Frozen here
# (not read from config) so a later rule change cannot silently redefine the
# cohort the checkpoints judge; the test pins it to config while config's
# cycle tag still says hc4-1.
HC41 = {
    "tag": "hc4-1",
    "grades": ("A+", "A"),
    "cells": {"1W": ("reclaim", "break"), "3D": ("reclaim",), "1D": ("break",)},
    "levels": ("weekly", "3d"),
    "max_hold_days": 28,
    "start": "2026-09-21",
    # rows opened before this carry grade "A+" even when the take was an A
    # (vivek_bot recorded a hard-coded "A+" until 2026-09-24)
    "grade_label_fixed": "2026-09-24",
}

# The hc4-2 cycle (owner approved items 2, 3, 4, 6 and 7 of the hc4-2
# proposal on 2026-11-02). Same grades, cells, levels and time stop as hc4-1;
# the changes are in how a row is graded and filled (see the doc). Frozen here
# for the same reason HC41 is; the test pins it to config while it runs.
# d14_*: the day-14 what-if (PR-16) -- the stamp day and the best-R floor.
HC42 = {
    "tag": "hc4-2",
    "grades": ("A+", "A"),
    "cells": {"1W": ("reclaim", "break"), "3D": ("reclaim",), "1D": ("break",)},
    "levels": ("weekly", "3d"),
    "max_hold_days": 28,
    "start": "2026-11-02",
    "d14_days": 14,
    "d14_mfe_floor": 0.5,
}

# FROZEN 2026-10-14. kind:
#   "live"    -- judged on the cycle's own rows, as the rules closed them
#   "replay"  -- judged on the decision_replay run's report
#   "rosters" -- judged on data/edge_rosters.json forward returns
#   "forward" -- judged on an Ignition backtest file's forward bucket
#   "shadow"  -- judged on the book's day-14 stamps (hc4-2 on): the what-if
#                cut set beside the rules' own result, per market
# A live line is read once, on the day the cohort's min_n-th rules close
# lands, over every close up to that day. It trips when the average R is <=
# line (and, where `versus` is set, also <= the versus cohort's average over
# the same days minus `gap`); it clears when the average is >= pass. Anything
# else waits for the one second read (`then`).
# "read": "entry" (hc4-2's lines, set 3 Nov 2026, NEXT100 #5) reads the
# line's first min_n ENTRIES instead, each at its time-stop horizon (see
# horizon_value), on the day the last of them gets there; a versus cohort is
# its entries up to the cohort's last entry date. No "read" = close order.
# "veto" (PR-1, set 3 Nov 2026): the replay-veto read; a first-read trip
# holds for one FINAL re-read at then.min_n with then.line.
PREREG = (
    {"id": "PR-0", "item": "cycle", "kind": "live", "cohort": "all",
     "min_n": 40, "line": -0.25, "pass": 0.00,
     "then": {"min_n": 80, "line": -0.25},
     "action": "owner review of the whole rule set before any further change"},
    {"id": "PR-1", "item": "#2", "kind": "live", "cohort": "cell:3D reclaim",
     "min_n": 20, "line": -0.30, "pass": 0.00,
     "then": {"min_n": 40, "line": -0.15},
     # set 3 Nov 2026 (NEXT100 #5, owner-approved): the replay-veto read. The
     # first read tripped (-0.433R over 21); the replay has the cohort at or
     # over min_avg, so the trip HOLDS for one final re-read at then.min_n
     # closes with then.line -- no second veto.
     "veto": {"read_on": "2026-11-03", "replay_avg": 0.054, "replay_n": 689,
              "min_avg": 0.05, "source": "3 Nov decision replay, hc4-2 code"},
     "action": "drop 3D reclaim from the entry cells for new entries"},
    {"id": "PR-2", "item": "#1", "kind": "live", "cohort": "market:asx",
     "versus": "market:nasdaq", "gap": 0.30, "min_n": 15, "line": -0.30,
     "then": {"min_n": 30, "line": -0.30},
     "action": "stop NEW ASX entries; open ASX positions run to their exits"},
    {"id": "PR-3", "item": "#3", "kind": "live", "cohort": "grade:A",
     "versus": "grade:A+", "gap": 0.30, "min_n": 15, "line": -0.30,
     "then": {"min_n": 30, "line": -0.30},
     "action": "bot back to A+ only"},
    {"id": "PR-4", "item": "#4", "kind": "replay", "min_gain": 0.05,
     "action": "weekly-level only, if it beats weekly+3d by >= +0.05R/trade "
               "in ASX and NASDAQ separately and in both halves"},
    {"id": "PR-5", "item": "#137/#153", "kind": "replay", "min_gain": 0.10,
     "min_n": 200,
     "action": "arm 1W/3D on completed candles only, if completed beats "
               "forming by >= +0.10R/trade with >= 200 trades in each arm"},
    {"id": "PR-6", "item": "#36", "kind": "rosters", "since": "2026-09-21",
     "read_on": "2026-10-27", "min_n": 40, "gap_pp": 1.0, "horizon": "20",
     "action": "demote the High-conviction badge to a plain tag (display only)"},
    {"id": "PR-7", "item": "#32", "kind": "replay", "min_gain": 0.03,
     "action": "change the 28-day time stop, only if 21/42/off beats 28 by "
               ">= +0.03R/trade in ASX and NASDAQ separately"},
    {"id": "PR-8", "item": "#47", "kind": "forward", "min_n": 30,
     "action": "drop Ignition's 3x volume rule if, on >= 30 forward trades "
               "in a market, the no-volume-rule variant does at least as well"},
    # -- hc4-2, FROZEN 2026-11-02 (owner approved item 7: the draft in the
    # hc4-2 proposal, written before the cycle's first entry). An entry with
    # no "cycle" key judges hc4-1; these judge hc4-2's rows. "shadow" is
    # judged on the day-14 stamps (`d14`) the book writes from hc4-2 on.
    {"id": "PR-9", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "all",
     "min_n": 40, "line": -0.25, "pass": 0.00,
     "then": {"min_n": 80, "line": -0.25},
     "action": "owner review of the whole rule set before any further change"},
    {"id": "PR-10", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:1W reclaim",
     "min_n": 20, "line": -0.30, "pass": 0.00,
     "then": {"min_n": 40, "line": -0.15},
     "action": "drop 1W reclaim from the entry cells for new entries"},
    {"id": "PR-11", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:1W break",
     "min_n": 20, "line": -0.30, "pass": 0.00,
     "then": {"min_n": 40, "line": -0.15},
     "action": "drop 1W break from the entry cells for new entries"},
    {"id": "PR-12", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:3D reclaim",
     "min_n": 20, "line": -0.30, "pass": 0.00,
     "then": {"min_n": 40, "line": -0.15},
     "action": "drop 3D reclaim from the entry cells for new entries"},
    {"id": "PR-13", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:1D break",
     "min_n": 20, "line": -0.30, "pass": 0.00,
     "then": {"min_n": 40, "line": -0.15},
     "action": "drop 1D break from the entry cells for new entries"},
    {"id": "PR-14", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "market:asx",
     "versus": "market:nasdaq", "gap": 0.30, "min_n": 15, "line": -0.30,
     "then": {"min_n": 30, "line": -0.30},
     "action": "stop NEW ASX entries; open ASX positions run to their exits"},
    {"id": "PR-15", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "grade:A",
     "versus": "grade:A+", "gap": 0.30, "min_n": 15, "line": -0.30,
     "then": {"min_n": 30, "line": -0.30},
     "action": "bot back to A+ only"},
    {"id": "PR-16", "item": "#4", "cycle": "hc4-2", "kind": "shadow", "min_n": 40,
     "min_gain": 0.05, "day": 14, "floor": 0.5,
     "action": "propose a day-14 cut for the next cycle (exit a pre-TP1 trade whose "
               "best R by day 14 is under +0.5R), if it beats the rules by >= "
               "+0.05R/trade in ASX and NASDAQ separately"},
    # -- hc4-4, FROZEN 2026-12-24 (owner approved his number 18: the five
    # lines drafted on 22 Dec for hc4-3, "with the tighter go line"; moved to
    # hc4-4 because hc4-3 ended on his order before it had entries to read).
    # Every line reads hc4-4 ENTRIES at their day-29 horizon, as PR-9 does,
    # and carries "se": "week": the error printed beside it is the one taken
    # from entry weeks (aer.clustered_se). New shapes, each read by the code
    # below and by journal.js:
    #   cohort "cells:a|b"   -- two setups pooled (PR-19)
    #   "deadline" + "deadline_min_n" (PR-19) -- the first read is min_n
    #       entries, or the entries dated up to the deadline when that comes
    #       sooner; under deadline_min_n of them by then is NO READ ("cannot
    #       be read live, decide from the replay")
    #   no "line" + "pair": "week" (PR-20) -- trips on the gap alone, against
    #       the versus entries of the cohort's own ISO entry weeks
    #   kind "go" (PR-21) -- the GO line: evaluate_go
    {"id": "PR-17", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week",
     "cohort": "all", "min_n": 40, "line": -0.25,
     "then": {"min_n": 80, "line": -0.15},
     "action": "owner review of the whole rule set before any further change"},
    {"id": "PR-18", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week",
     "cohort": "cell:1W reclaim", "min_n": 30, "line": -0.30,
     "then": {"min_n": 60, "line": -0.15},
     "action": "drop 1W reclaim from the entry cells for new entries"},
    {"id": "PR-19", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week",
     "cohort": "cells:1W break|1D break", "min_n": 15, "line": -0.30,
     "deadline": "2027-03-31", "deadline_min_n": 10,
     "action": "drop 1W break and 1D break from the entry cells for new entries"},
    {"id": "PR-20", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week",
     "cohort": "market:asx", "versus": "market:nasdaq", "pair": "week", "gap": 0.30, "min_n": 15,
     "action": "stop NEW ASX entries; open ASX positions run to their exits"},
    {"id": "PR-21", "item": "hc4-4", "cycle": "hc4-4", "kind": "go", "read": "entry", "se": "week",
     "cohort": "all", "min_n": 150, "min_weeks": 20, "se_mult": 2.5,
     "market_min_n": 40, "market_floor": -0.10, "max_n": 300,
     "action": "not passed by 300 entries: the rule set is replaced, not tuned"},
)

# What came of the checkpoints decided off the book: a log, not the register.
OFF_BOOK_READS = {
    "PR-4": "the 14 Oct replay did not pass it; the 3 Nov replay at live slots has weekly "
            "level only ahead in both markets and both halves, no ruling yet",
    "PR-5": "not read, the replay never got the completed-candle label it needs",
    "PR-6": "read 2026-10-27, TRIPPED; the badge became the plain Bot cell tag on 2 Nov",
    "PR-7": "the 14 Oct replay did not pass it; the 3 Nov replay at live slots has 42 days "
            "and no time stop ahead in both markets, no ruling yet",
    "PR-8": "waiting for 30 forward trades in one market",
}


# -- loading ---------------------------------------------------------------

def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_book(root=ROOT):
    """(closed, open) rows across every market's canonical book file."""
    closed, opn = [], []
    for m in MARKETS:
        p = os.path.join(root, "journal", f"vivek_bot_book.{m}.json")
        if not os.path.exists(p):
            continue
        b = _load(p)
        for r in b.get("closed") or []:
            closed.append(dict(r, market=r.get("market") or m))
        for r in b.get("open") or []:
            opn.append(dict(r, market=r.get("market") or m))
    return closed, opn


# -- small helpers ---------------------------------------------------------

def r_of(row):
    v = row.get("realized_r")
    return v if isinstance(v, (int, float)) and v == v else 0.0


def is_rules(row):
    return str(row.get("exit_reason") or "").strip().lower() in MECHANICAL_EXITS


def cell(row):
    return f"{row.get('timeframe')} {row.get('entry_type')}"


def stats(rows, value=r_of):
    vals = [value(r) for r in rows]
    n = len(vals)
    if not n:
        return {"n": 0, "total": 0.0, "avg": None, "wins": 0, "win_pct": None}
    tot = 0.0
    for v in vals:            # left to right, as journal.js prStats does (Python
        tot += v              # 3.12's sum() compensates, which can move a 3rd decimal)
    wins = sum(1 for v in vals if v > 0)
    return {"n": n, "total": round(tot, 2), "avg": round(tot / n, 3),
            "wins": wins, "win_pct": round(100.0 * wins / n)}


def r_text(v, places=2):
    """'+0.34R'. A figure that rounds to nothing prints +0.00R, not -0.00R."""
    return f"{round(v, places) + 0.0:+.{places}f}R"


def fmt(s):
    if not s["n"]:
        return "n=0"
    return (f"n={s['n']:<3} {r_text(s['total']):>8}  avg {r_text(s['avg'], 3)}  "
            f"win {s['win_pct']}%")


def cycle_name(tag):
    """A row opened before the first cycle carries no tag."""
    return f"cycle {tag}" if tag else "before cycles"


def counts(c):
    """{'stop': 4, 'time': 19} as 'time 19, stop 4'."""
    return ", ".join(f"{k} {n}" for k, n in sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0]))))


def plural(n, word):
    """'1 row' / '6 rows'."""
    return f"{n} {word}{'' if n == 1 else 's'}"


def group(rows, key):
    out = defaultdict(list)
    for r in rows:
        out[key(r)].append(r)
    return dict(out)


def cycle_rules_closes(closed, tag):
    return [r for r in closed if r.get("cycle") == tag and is_rules(r)]


def hc41_rules_closes(closed):
    return cycle_rules_closes(closed, HC41["tag"])


def cycle_of(pr):
    """The cycle a register entry judges: hc4-1 unless it names one."""
    return pr.get("cycle", HC41["tag"])


def select(rows, spec):
    """Rows matching a cohort spec: all / cell:<tf type> / market:<m> / grade:<g>.

    Grade cohorts use only rows opened on/after the grade-label fix, because
    an A take opened before it is recorded as A+."""
    if spec == "all":
        return list(rows)
    kind, _, val = spec.partition(":")
    if kind == "cell":
        return [r for r in rows if cell(r) == val]
    if kind == "cells":                      # several setups pooled: "cells:1W break|1D break"
        vals = val.split("|")
        return [r for r in rows if cell(r) in vals]
    if kind == "market":
        return [r for r in rows if r.get("market") == val]
    if kind == "grade":
        return [r for r in rows if r.get("grade") == val
                and str(r.get("entry_date") or "") >= HC41["grade_label_fixed"]]
    raise ValueError(f"unknown cohort {spec!r}")


# -- the pre-registered live checkpoints -----------------------------------

def _exit_day(row):
    return str(row.get("exit_date") or "")


def _read(rows, n):
    """The rows a read at `n` closes sees: every close up to and including
    the day the n-th one landed. None until there are n closes.

    A checkpoint is read ONCE at its n (and once more at its second n), never
    as a rolling number: checking an average every day until it happens to
    cross a line would make the line meaningless. Pinning the read to the day
    the n-th close landed also makes the verdict the same whenever the script
    is run."""
    dated = sorted(rows, key=lambda r: (_exit_day(r), str(r.get("symbol") or "")))
    if len(dated) < n:
        return None
    cutoff = _exit_day(dated[n - 1])
    return [r for r in dated if _exit_day(r) <= cutoff], cutoff


def _trips(pr, pool, rows, cutoff, line):
    s = stats(rows)
    if s["avg"] is None or s["avg"] > line:
        return False, s, None
    if not pr.get("versus"):
        return True, s, None
    vs = stats([r for r in select(pool, pr["versus"]) if _exit_day(r) <= cutoff])
    return vs["avg"] is not None and s["avg"] <= vs["avg"] - pr["gap"], s, vs


def read_mode(pr):
    """How a live line is read: "close" (the day its n-th rules close lands;
    hc4-1's lines) or "entry" (its first n entries at their horizon; hc4-2's,
    set 3 Nov 2026)."""
    return pr.get("read", "close")


def _entry_day(row):
    return str(row.get("entry_date") or "")


HAND = "hand"   # horizon_value: closed by hand before its horizon


def horizon_value(row, is_open):
    """What one entry counts in an entry-cohort read (NEXT100 #5): (R, day)
    once it has reached its horizon, None while it has not, or HAND when it
    was closed by hand before it (it leaves the cohort). The horizon is the
    time stop's day: a row the book stamped there (`horizon`, written on the
    first in-session run a still-open runner is held past max_hold days)
    counts the stamp's R on the stamp's day; a row closed by the rules before
    it counts its realised R on its exit day."""
    h = row.get("horizon")
    # a stamp counts only with a finite R AND an ISO day (a stamp with no day
    # would date the read nowhere); anything else is treated as no stamp
    if (isinstance(h, dict) and isinstance(h.get("r"), (int, float))
            and not isinstance(h["r"], bool) and math.isfinite(h["r"])
            and isinstance(h.get("day"), str) and len(h["day"]) >= 10):
        return h["r"], h["day"]
    if is_open:
        return None
    if not is_rules(row):
        return HAND
    return r_of(row), _exit_day(row)


def horizon_entries(tag, closed, opn=()):
    """Every entry of cycle `tag` an entry-cohort read sees, as (row, value)
    in entry order -- entry_date, then opened_at, then symbol -- closed rows
    before open ones on a full tie. Rows closed by hand before their horizon
    are left out."""
    out = []
    for rows, is_open in ((closed, False), (opn, True)):
        for r in rows or ():
            if r.get("cycle") != tag:
                continue
            v = horizon_value(r, is_open)
            if v != HAND:
                out.append((r, v))
    out.sort(key=lambda e: (_entry_day(e[0]), str(e[0].get("opened_at") or ""),
                            str(e[0].get("symbol") or "")))
    return out


def _close_reader(pr, closed):
    """(now, read) for a close-order line: read(n, line) is the read at the
    day the n-th rules close landed, None before it."""
    pool = cycle_rules_closes(closed, cycle_of(pr))
    rows = select(pool, pr["cohort"])
    now = stats(rows)

    def read(n, line):
        got = _read(rows, n)
        if got is None:
            return None
        rows_n, cutoff = got
        tripped, s, vs = _trips(pr, pool, rows_n, cutoff, line)
        return {"tripped": tripped, "s": s, "vs": vs, "day": cutoff,
                "rows": rows_n, "value": r_of, "at": n, "line": line}
    return {"n": now["n"], "avg": now["avg"]}, read


def _entry_cohort(pr, entries, n):
    """(cohort, versus rows) an entry-cohort read at n waits for: the line's
    first n entries and, once those are in, every `versus` entry dated up to
    the last of them."""
    cohort = select(entries, pr["cohort"])[:n]
    if len(cohort) < n or not pr.get("versus"):
        return cohort, []
    if pr.get("pair") == "week":
        # paired by entry week (PR-20): the versus entries of the ISO weeks the
        # cohort's own entries were taken in, so both sides saw the same market
        weeks = {iso_week(_entry_day(r)) for r in cohort}
        return cohort, [r for r in select(entries, pr["versus"]) if iso_week(_entry_day(r)) in weeks]
    last = _entry_day(cohort[-1])
    return cohort, [r for r in select(entries, pr["versus"]) if _entry_day(r) <= last]


def _entry_reader(pr, closed, opn):
    """(now, read) for an entry-cohort line: read(n, line) reads the line's
    first n entries once every one of them -- and every versus entry beside
    them (_entry_cohort) -- has its horizon value, on the latest of their
    horizon days; None before that."""
    ents = horizon_entries(cycle_of(pr), closed, opn)
    val = {id(r): v for r, v in ents if v is not None}
    entries = [r for r, _ in ents]
    rows = select(entries, pr["cohort"])

    def value(r):
        return val[id(r)][0]

    def read(n, line):
        cohort, vs_rows = _entry_cohort(pr, entries, n)
        if len(cohort) < n or any(id(r) not in val for r in cohort + vs_rows):
            return None
        day = max(val[id(r)][1] for r in cohort + vs_rows)
        s = stats(cohort, value)
        tripped, vs = False, None
        # no line (PR-20): the gap to the versus cohort alone decides
        if s["avg"] is not None and (line is None or s["avg"] <= line):
            if not pr.get("versus"):
                tripped = True
            else:
                vs = stats(vs_rows, value)
                tripped = vs["avg"] is not None and s["avg"] <= vs["avg"] - pr["gap"]
        return {"tripped": tripped, "s": s, "vs": vs, "day": day,
                "rows": cohort, "value": value, "at": n, "line": line}
    valued = [r for r in rows if id(r) in val]
    return {"n": len(valued), "avg": stats(valued, value)["avg"], "entries": len(rows),
            "rows": rows}, read


def vetoes(pr):
    """True when the entry carries a replay-veto read at or over its line."""
    v = pr.get("veto")
    return isinstance(v, dict) and v["replay_avg"] >= v["min_avg"]


def veto_reason(pr, unit, final):
    """The words evaluate() puts beside a vetoed line (journal.js
    prVetoReason prints the same string)."""
    v, then = pr["veto"], pr["then"]
    if final:
        return (f"final re-read at {then['min_n']} {unit} after the replay veto "
                f"(line {then['line']:+.2f}R; no second veto)")
    return (f"replay veto: {v['source']} (read {v['read_on']}) has the cohort at "
            f"{v['replay_avg']:+.3f}R a trade over {v['replay_n']}, at or over "
            f"{v['min_avg']:+.2f}R, so the trip holds for one final re-read at "
            f"{then['min_n']} {unit} with the line at {then['line']:+.2f}R")


def utc_today():
    """The UTC date, ISO. Read ONLY by a line with a `deadline` (PR-19), and
    only to ask whether that day has passed; every test injects its own."""
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


NO_READ_REASON = "cannot be read live, decide from the replay"


def deadline_n(pr, rows, today):
    """How many entries a `deadline` line's first read takes (PR-19: "15
    entries, or 31 Mar 2027 if sooner"): min_n when that many of the line's
    entries are dated on or before the deadline (or while the deadline has not
    passed: the read then simply waits for them); otherwise, once `today` is
    past the deadline, the entries dated up to it -- or None when they are
    under deadline_min_n, which is NO READ."""
    by = sum(1 for r in rows if _entry_day(r) <= pr["deadline"])
    if by >= pr["min_n"] or today <= pr["deadline"]:
        return pr["min_n"], by
    return (by if by >= pr["deadline_min_n"] else None), by


def _evaluate(pr, closed, opn=(), today=None):
    """evaluate() plus the reads behind its verdict, in order (the first,
    then the second or the veto's re-read once it has landed)."""
    entry = read_mode(pr) == "entry"
    now, read = _entry_reader(pr, closed, opn) if entry else _close_reader(pr, closed)
    out = {"id": pr["id"], "n": now["n"], "avg": now["avg"], "min_n": pr["min_n"]}
    if entry:
        out["entries"] = now["entries"]
    n1 = pr["min_n"]
    if "deadline" in pr:
        n1, by = deadline_n(pr, now["rows"], today or utc_today())
        if n1 is None:
            out.update(verdict="NO READ", by_deadline=by, reason=NO_READ_REASON)
            return out, []
    first = read(n1, pr.get("line"))
    if first is None:
        out["verdict"] = "NOT DUE"
        return out, []

    def put(rd):
        out.update(read_on=rd["day"], read_n=rd["s"]["n"], read_avg=rd["s"]["avg"],
                   versus_avg=rd["vs"]["avg"] if rd["vs"] else None)
    put(first)
    then = pr.get("then")
    if first["tripped"]:
        if not vetoes(pr):
            out["verdict"] = "TRIPPED"
            return out, [first]
        # the replay veto: the trip holds for ONE final re-read (no second veto)
        unit = "entries" if entry else "closes"
        second = read(then["min_n"], then["line"])
        if second is None:
            out.update(verdict="HOLD", reason=veto_reason(pr, unit, False))
            return out, [first]
        put(second)
        out.update(verdict="TRIPPED" if second["tripped"] else "CLEAR",
                   reason=veto_reason(pr, unit, True))
        return out, [first, second]
    if "pass" in pr and first["s"]["avg"] >= pr["pass"]:
        out["verdict"] = "CLEAR"
        return out, [first]
    second = read(then["min_n"], then["line"]) if then else None
    if then is None:
        out["verdict"] = "CLEAR"
    elif second is None:
        out["verdict"] = "HOLD"
    else:
        put(second)
        out["verdict"] = "TRIPPED" if second["tripped"] else "CLEAR"
        return out, [first, second]
    return out, [first]


def evaluate(pr, closed, opn=(), today=None):
    """Verdict for one live PREREG entry: NOT DUE, TRIPPED, CLEAR or HOLD
    (between the lines at the first read waiting for the second, or a trip
    held by the replay veto for its re-read); a `deadline` line can also read
    NO READ. Close-order lines read only the rules closes in `closed`;
    entry-cohort lines also read `opn`. `today` (ISO) is read only by a
    `deadline` line; None = the UTC date."""
    return _evaluate(pr, closed, opn, today)[0]


# -- the GO line (PR-21, frozen 24 Dec 2026) ---------------------------------

def week_groups(rows, value):
    """value(row) of every row, one list per ISO entry week, in the rows' own
    order: the clusters aer.clustered_se takes."""
    by = {}
    for r in rows:
        by.setdefault(iso_week(_entry_day(r)), []).append(float(value(r)))   # floats: sum() compensates
    return list(by.values())


def week_se(rows, value):
    """The week-clustered SE of the rows' mean (aer.clustered_se, its one
    home), or None when it has none (under two entry weeks)."""
    se = aer.clustered_se(week_groups(rows, value))
    return se if math.isfinite(se) else None


def _evaluate_go(pr, closed, opn=(), today=None):
    """(verdict, the reads behind it) for the GO line (kind "go"): NOT DUE, PASS, HOLD or NOT PASSED.

    Read at most twice, never rolling. The FIRST read is the cycle's first n
    entries at their horizon, n the smallest count from min_n up to max_n at
    which those entries span min_weeks ISO entry weeks (max_n itself when they
    never do). It PASSES when the average R at the book's own fills, less
    se_mult week-clustered standard errors, is above 0 (both rounded to three
    places together), the entries span min_weeks weeks, and no market with
    market_min_n or more of them averages under market_floor. Not passed, it
    HOLDs for ONE final read at max_n entries: PASS, or NOT PASSED -- "the
    rule set is replaced, not tuned". `today` is accepted for evaluate()'s
    signature and not read."""
    ents = horizon_entries(cycle_of(pr), closed, opn)
    val = {id(r): v for r, v in ents if v is not None}
    rows = select([r for r, _ in ents], pr["cohort"])

    def value(r):
        return val[id(r)][0]

    def weeks_of(rs):
        return len({iso_week(_entry_day(r)) for r in rs})
    out = {"id": pr["id"], "n": sum(1 for r in rows if id(r) in val), "entries": len(rows),
           "weeks": weeks_of(rows), "min_n": pr["min_n"]}

    def read(n):
        cohort = rows[:n]
        if len(cohort) < n or any(id(r) not in val for r in cohort):
            return None
        s, se = stats(cohort, value), week_se(cohort, value)
        tot = 0.0
        for r in cohort:              # left to right, as stats() adds
            tot += value(r)
        lower = round(tot / n - pr["se_mult"] * se, 3) if se is not None else None
        by = {}
        for m in MARKETS:
            ms = stats([r for r in cohort if r.get("market") == m], value)
            by[m] = {"n": ms["n"], "avg": ms["avg"]}
        under = [m for m in MARKETS
                 if by[m]["n"] >= pr["market_min_n"] and by[m]["avg"] < pr["market_floor"]]
        weeks = weeks_of(cohort)
        return {"passed": weeks >= pr["min_weeks"] and lower is not None and lower > 0 and not under,
                "day": max(val[id(r)][1] for r in cohort), "s": s, "rows": cohort, "value": value,
                "se": round(se, 3) if se is not None else None, "lower": lower, "weeks": weeks,
                "by_market": by, "under": under, "at": n}

    def put(rd):
        out.update(read_on=rd["day"], read_n=rd["s"]["n"], read_avg=rd["s"]["avg"], read_se=rd["se"],
                   read_weeks=rd["weeks"], lower=rd["lower"], by_market=rd["by_market"],
                   under=rd["under"])
    n1 = next((n for n in range(pr["min_n"], min(len(rows), pr["max_n"]) + 1)
               if weeks_of(rows[:n]) >= pr["min_weeks"]), None)
    if n1 is None and len(rows) >= pr["max_n"]:
        n1 = pr["max_n"]
    first = read(n1) if n1 is not None else None
    if first is None:
        out["verdict"] = "NOT DUE"
        return out, []
    put(first)
    if first["passed"]:
        out["verdict"] = "PASS"
        return out, [first]
    if n1 == pr["max_n"]:
        out["verdict"] = "NOT PASSED"
        return out, [first]
    final = read(pr["max_n"])
    if final is None:
        out["verdict"] = "HOLD"
        return out, [first]
    put(final)
    out["verdict"] = "PASS" if final["passed"] else "NOT PASSED"
    return out, [first, final]


def evaluate_go(pr, closed, opn=(), today=None):
    """The GO line's verdict (see _evaluate_go)."""
    return _evaluate_go(pr, closed, opn, today)[0]


def judge(pr, closed, opn=(), today=None):
    """The verdict of any book-judged entry (live, go or shadow)."""
    if pr["kind"] == "go":
        return evaluate_go(pr, closed, opn, today)
    if pr["kind"] == "shadow":
        return evaluate_shadow(pr, closed, opn)
    return evaluate(pr, closed, opn, today)


# what a line still waits for: words only, the verdict stays evaluate()'s

def next_read(pr, verdict):
    """The read a line is waiting for, as {min_n, line}; None once it is done."""
    return {"NOT DUE": pr, "HOLD": pr.get("then")}.get(verdict)


def versus_name(pr):
    return pr["versus"].partition(":")[2]


def entry_wait(pr, closed, opn, n):
    """How far an entry-cohort read at n has got. No average: stop-outs get to
    the end first, so a cohort read half way always looks worse than it is."""
    ents = horizon_entries(cycle_of(pr), closed, opn)
    ahead = {id(r) for r, v in ents if v is None}
    cohort, vs_rows = _entry_cohort(pr, [r for r, _ in ents], n)

    def there(rows):
        return sum(1 for r in rows if id(r) not in ahead)
    text = (f"{len(cohort)} of the first {n} entries in, {there(cohort)} at their "
            f"day-{_hold_days({'cycle': cycle_of(pr)}) + 1} horizon")
    if vs_rows:
        text += (f" (and {there(vs_rows)} of the {len(vs_rows)} {versus_name(pr)} entries over the same "
                 f"{'weeks' if pr.get('pair') == 'week' else 'days'})")
    if len(cohort) == n:
        # a runner is read on the day its time stop would have fallen due
        text += ", the last due " + max(due_day(dict(r, tp1_hit=None)) or ""
                                        for r in cohort + vs_rows if id(r) in ahead)
    return text


def out_of_reach(pr, verdict, closed, opn):
    """The words beside a line whose cycle ended with too few rows for the read
    it waits for (journal.js prOutOfReach prints the same string); None for
    any other line."""
    due, tag = next_read(pr, verdict), cycle_of(pr)
    if due is None or tag == config.VIVEK_BOT_CYCLE_TAG:
        return None
    if read_mode(pr) == "entry":
        unit, rows = "entries", [r for r, _ in horizon_entries(tag, closed, opn)]
    else:
        unit = "closes"
        rows = cycle_rules_closes(closed, tag) + [r for r in opn if r.get("cycle") == tag]
    most = len(select(rows, pr.get("cohort", "all")))
    if not rows or most >= due["min_n"]:      # no rows at all: a cycle yet to start
        return None
    return (f"at most {most} of the {due['min_n']} {unit} its next read needs: {tag} has ended, "
            f"so the verdict stays {verdict}")


SHADOW_MARKETS = ("asx", "nasdaq")


def whatif_d14(row, floor):
    """The day-14 cut's R for one closed row (hc4-2 item 4). The cut applies
    when the book stamped the row at day 14 (`d14`), TP1 had not been hit by
    then, and the best R so far was under `floor`: it exits at the stamp's R
    less the row's own round-trip cost (`cost_r`). Every other row keeps the
    rules' result -- a trade stopped before day 14 is not a trade the cut
    would have touched."""
    d = row.get("d14")
    if (isinstance(d, dict) and not d.get("tp1_hit")
            and isinstance(d.get("mfe_r"), (int, float)) and d["mfe_r"] < floor
            and isinstance(d.get("r"), (int, float))):
        return round(d["r"] - float(row.get("cost_r") or 0), 4)
    return r_of(row)


def evaluate_shadow(pr, closed, opn=()):
    """Verdict for a "shadow" entry (PR-16): read ONCE on the day the cycle's
    min_n-th rules close lands, over every rules close up to that day. It
    trips -- the cut is proposed -- when the cut's average beats the rules'
    by min_gain or more in the ASX and NASDAQ separately; otherwise CLEAR.
    `opn` is accepted for evaluate()'s signature and not read: the shadow
    stays a close-order read (NEXT100 #5 left PR-16 unchanged)."""
    pool = cycle_rules_closes(closed, cycle_of(pr))
    out = {"id": pr["id"], "n": len(pool), "min_n": pr["min_n"]}
    first = _read(pool, pr["min_n"])
    if first is None:
        out["verdict"] = "NOT DUE"
        return out
    read, cutoff = first
    by = {}
    for m in SHADOW_MARKETS:
        rows = [r for r in read if r.get("market") == m]
        rules = stats(rows)
        cut = stats(rows, value=lambda r: whatif_d14(r, pr["floor"]))
        gain = (round(cut["avg"] - rules["avg"], 3)
                if rules["avg"] is not None and cut["avg"] is not None else None)
        by[m] = {"n": rules["n"], "rules_avg": rules["avg"], "cut_avg": cut["avg"], "gain": gain}
    passed = all(by[m]["gain"] is not None and by[m]["gain"] >= pr["min_gain"]
                 for m in SHADOW_MARKETS)
    out.update(read_on=cutoff, read_n=len(read), by_market=by,
               verdict="TRIPPED" if passed else "CLEAR")
    return out


# -- how sure a read is (NEXT100 #6) ----------------------------------------

def iso_week(day):
    """'2026-W40' for an ISO date, None for anything else."""
    try:
        y, w, _ = dt.date.fromisoformat(str(day or "")[:10]).isocalendar()
    except ValueError:
        return None
    return f"{y}-W{w:02d}"


def read_spread(rows, value=r_of):
    """The standard error of a read's mean R (sample SD / sqrt n; None
    under two rows) and the distinct ISO weeks its entries span. The frozen
    lines do not move: this only says how much a read could be noise, and
    whether it is one window's verdict."""
    vals = [value(r) for r in rows]
    se = round(statistics.stdev(vals) / math.sqrt(len(vals)), 3) if len(vals) > 1 else None
    weeks = sorted({w for w in (iso_week(_entry_day(r)) for r in rows) if w})
    return {"n": len(vals), "se": se, "weeks": weeks}


def load_replay_summary(root=ROOT):
    """The committed decision-replay summary (schema 1, the module
    docstring), or None while it is absent. ValueError when the file is
    there but is not schema 1."""
    p = os.path.join(root, *REPLAY_SUMMARY.split("/"))
    if not os.path.exists(p):
        return None
    doc = _load(p)
    if not (isinstance(doc, dict) and doc.get("schema") == 1 and isinstance(doc.get("trades"), list)):
        raise ValueError(f"{REPLAY_SUMMARY} is not a schema-1 replay summary")
    return doc


def replay_cohort(trades, spec):
    """The replay trades a live cohort spec names (all / cell / market / grade)."""
    if spec == "all":
        return [t for t in trades if isinstance(t, dict)]
    kind, _, val = spec.partition(":")
    if kind == "cells":
        vals = val.split("|")
        return [t for t in trades if isinstance(t, dict) and t.get("cell") in vals]
    key = {"cell": "cell", "market": "m", "grade": "grade"}.get(kind)
    if key is None:
        raise ValueError(f"unknown cohort {spec!r}")
    return [t for t in trades if isinstance(t, dict) and t.get(key) == val]


def replay_same_weeks(summary, spec, weeks):
    """The replay's figure for a live read's cohort entered in the same ISO
    weeks: n, average R and its standard error over the CLOSED trades (exit
    set, a finite r), and how many of those weeks' trades were still open."""
    wk = set(weeks)
    rows = [t for t in replay_cohort(summary.get("trades") or [], spec)
            if iso_week(t.get("entry")) in wk]
    done = [t for t in rows if t.get("exit")]
    vals = [float(t["r"]) for t in done
            if isinstance(t.get("r"), (int, float)) and not isinstance(t["r"], bool)
            and math.isfinite(t["r"])]
    n = len(vals)
    return {"n": n, "avg": round(sum(vals) / n, 3) if n else None,
            "se": round(statistics.stdev(vals) / math.sqrt(n), 3) if n > 1 else None,
            "open": len(rows) - len(done)}


def spread_text(rd, spec, replay, by_week=False):
    """One line of #6 beside a read: its SE, its ISO entry weeks, and the
    replay's same-cohort, same-weeks figure (or why there is none)."""
    sp = read_spread(rd["rows"], rd["value"])
    wk = sp["weeks"]
    span = ", ".join(wk) if len(wk) <= 4 else f"{wk[0]} .. {wk[-1]}"
    se = "-" if sp["se"] is None else f"{sp['se']:.3f}R"
    if by_week:      # hc4-4's lines: the error taken from entry weeks, beside the row one
        wse = week_se(rd["rows"], rd["value"])
        se += f", by entry week {'-' if wse is None else f'{wse:.3f}R'}"
    text = f"se {se}, {len(wk)} ISO entry week{'' if len(wk) == 1 else 's'} ({span or '-'})"
    if isinstance(replay, str):
        return f"{text}; replay same weeks: {replay}"
    f = replay_same_weeks(replay, spec, wk)
    if not f["n"]:
        fig = "no closed replay trade of this cohort entered in those weeks"
    else:
        fse = "-" if f["se"] is None else f"{f['se']:.3f}R"
        fig = f"n={f['n']} avg {f['avg']:+.3f}R (se {fse})"
    if f["open"]:
        fig += f", {f['open']} still open in the replay (left out)"
    if 0 < f["n"] < aer.MIN_N:
        fig += ", too few to read"
    return f"{text}; replay same weeks: {fig}"


# -- report sections -------------------------------------------------------

def cycles_in(closed, opn=()):
    """Every cycle tag the book carries (None = before cycles), in print order."""
    return sorted({r.get("cycle") for r in closed} | {r.get("cycle") for r in opn}, key=str)


def headline(closed, opn=()):
    """The book's record: every close, the rules' closes, the hand closes, and
    `with_open` -- the rules' closes plus the open rows (closes_plus_open) --
    over the whole book and per cycle. A cycle with open rows and no close
    yet is listed too."""
    rules = [r for r in closed if is_rules(r)]
    hand = [r for r in closed if not is_rules(r)]

    def of(rows, c):
        return [r for r in rows if r.get("cycle") == c]
    return {"all": stats(closed), "rules": stats(rules), "hand": stats(hand),
            "with_open": spread(closes_plus_open(closed, opn), book_r),
            "by_cycle": {c: {"rules": stats(of(rules, c)), "hand": stats(of(hand, c)),
                             "with_open": spread(closes_plus_open(of(closed, c), of(opn, c)), book_r)}
                         for c in cycles_in(closed, opn)}}


def unreal_of(row):
    """The open part of an open row at today's mark (unreal_r; 0 if unpriced)."""
    v = row.get("unreal_r")
    return v if isinstance(v, (int, float)) and v == v else 0.0


def open_r(row):
    """An OPEN row's R at today's mark: what it has booked (realized_r: a
    runner's TP legs, less the entry cost) plus its open part (unreal_r,
    already scaled to the fraction still held). NEXT100 #4: the pack used to
    read unreal_r alone and missed the runners' booked R."""
    return r_of(row) + unreal_of(row)


# -- closes plus open rows (22 Dec 2026, report only) -------------------------
# A rules-closes figure leaves the runners out: the quick losers close first
# and the winners are still open. The "closes plus open rows" figure beside it
# counts every rules close at its realised R and every open row at booked +
# open R (open_r). An open row's part is a MARK, not a result, and it has not
# paid its closing costs yet. Hand closes stay out, as in every rules figure.

def book_r(row):
    """What one row counts in a "closes plus open rows" figure: an open row
    (status "open") at booked + open R, any other row at its realised R."""
    return open_r(row) if row.get("status") == "open" else r_of(row)


def closes_plus_open(closed, opn):
    """The rows behind a "closes plus open rows" figure: every rules close in
    `closed`, then every row of `opn`. book_r values them."""
    return [r for r in closed if is_rules(r)] + list(opn)


def spread(rows, value=r_of):
    """n, total R, mean R and the standard error of that mean (sample SD /
    sqrt n; None under two rows) of `value` over `rows`."""
    vals = [value(r) for r in rows]
    n = len(vals)
    if not n:
        return {"n": 0, "total": 0.0, "avg": None, "se": None}
    tot = 0.0
    for v in vals:            # left to right, as stats() adds
        tot += v
    se = round(statistics.stdev(vals) / math.sqrt(n), 3) if n > 1 else None
    return {"n": n, "total": round(tot, 2), "avg": round(tot / n, 3), "se": se}


def avg_se(s):
    """'-0.119R (se 0.065R)' for a spread(); '-' for an empty one. A single
    row has no standard error: 'se -'."""
    if not s["n"]:
        return "-"
    se = "-" if s["se"] is None else f"{s['se']:.3f}R"
    return f"{r_text(s['avg'], 3)} (se {se})"


def fig(s, min_n=0, total=False):
    """A spread() in words: 'n=108 avg -0.043R (se 0.076R)' -- with the total
    R after n when asked -- 'n=0' for no rows, and ', too few to read' when
    there are fewer than `min_n` of them."""
    if not s["n"]:
        return "n=0"
    tot = f" {r_text(s['total']):>8} " if total else ""
    few = ", too few to read" if s["n"] < min_n else ""
    return f"n={s['n']:<3}{tot} avg {avg_se(s)}{few}"


def _hold_days(row):
    """The frozen time-stop length of the row's cycle (HC41 / HC42)."""
    return (HC42 if row.get("cycle") == HC42["tag"] else HC41)["max_hold_days"]


def due_day(row):
    """The engine's time-stop day for an open row, ISO, or None (past TP1,
    no entry date): scanner.time_stop.time_stop_due, the ONE definition --
    day max_hold + 1, a stock's weekend or exchange closure rolled to the
    next session."""
    d = time_stop_due(row, _hold_days(row))
    return d.isoformat() if d else None


def projected_closes(opn):
    """A what-if, never a verdict: every open hc4-1 row that has not reached
    TP1 closes at TODAY's mark (booked + open) on the day its time stop falls
    due. Stops, trails and new entries before then are ignored, so this only
    says which way a checkpoint is leaning, not where it will land."""
    out = []
    for r in opn:
        if r.get("cycle") != HC41["tag"]:
            continue
        d = due_day(r)
        if d is None:
            continue
        out.append(dict(r, status="closed", exit_reason="time", exit_date=d,
                        realized_r=open_r(r)))
    return out


def time_stop_schedule(opn, tag=HC41["tag"]):
    """Days the time stop falls due for a cycle's open rows that have not
    reached TP1 (a runner past TP1 is exempt), as [(day, n)]."""
    due = Counter(d for d in (due_day(r) for r in opn if r.get("cycle") == tag) if d)
    return sorted(due.items())


# The day the owner ruled the bot off shut markets. A fill or a rules exit the
# book dates on a listed closure AFTER it is a fault (the session gate should
# have held it); on or before it, it is history kept as taken.
SHUT_DAY_RULING = "2026-12-22"


def holiday_stops(opn):
    """Open pre-TP1 rows whose time stop MOVED off a full-day closure of their
    market (MARKET_HOLIDAYS): day max_hold + 1 -- or the weekend roll from it
    -- landed on a shut market, where the engine books nothing, so the stop
    goes at the next session. Report only: [{"day": the session it moved to,
    "market", "symbol", "cycle", "holiday": the first closure's name, "shut":
    [(closure day, name), ...]}] by day."""
    out = []
    for r in opn:
        d = due_day(r)
        if not d:
            continue
        table = MARKET_HOLIDAYS.get(r.get("market")) or {}
        day = dt.date.fromisoformat(str(r.get("entry_date"))[:10]) + dt.timedelta(days=_hold_days(r) + 1)
        shut = []
        while day.isoformat() < d:
            if day.isoformat() in table:
                shut.append((day.isoformat(), table[day.isoformat()]))
            day += dt.timedelta(days=1)
        if shut:
            out.append({"day": d, "market": r.get("market"), "symbol": r.get("symbol"),
                        "cycle": r.get("cycle"), "holiday": shut[0][1], "shut": shut})
    return sorted(out, key=lambda x: (x["day"], str(x["market"]), str(x["symbol"])))


def closure_name(name):
    """A closure's short name ("Boxing Day", never the table's "(observed; ...)"
    note). The DATE being listed is what shuts the market, so a day with no
    usable name still gets a word (as vivek_run.shut_all_day and the check-in
    script do) and never ends the pack with a traceback."""
    return str(name or "").split(" (")[0] or "unnamed"


def closures_of(moved, dated=False):
    """The closures a GROUP of moved time stops rolled past: the union of its
    rows' own, in date order. Two rows landing on one session can come off
    different closures -- on the ASX a Thursday entry rolls off Christmas Day
    and Boxing Day, the Friday entry beside it off Boxing Day alone -- so a
    line labelled from its first row is wrong for the other. Names without
    the table's "(observed; ...)" note; `dated` adds each closure's day. Two
    days listed under ONE name are named once (the caller's plural counts the
    days, never the names)."""
    seen = sorted({(day, closure_name(name)) for x in moved for day, name in x["shut"]})
    parts = list(dict.fromkeys(f"{name} {day}" if dated else name for day, name in seen))
    return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)


def shut_day_bookings(rows):
    """Audit: what the book booked on a full-day closure of the row's own
    market -- a fill (`entry_date`) or an exit leg (`exits[].date`; a closed
    row with no legs counts its `exit_date`). The rows are kept as taken and
    never edited. {(market, day): {"opened": [symbols], "exits": ["SYMBOL
    reason", ...], "fault": bool}}; `fault` = the day is after
    SHUT_DAY_RULING and the booking is the rules' own (a fill, or an exit in
    MECHANICAL_EXITS or a target leg), which the session gate should have
    held. A hand close on a shut day is the owner's act, never a fault."""
    out = {}

    def slot(market, day):
        return out.setdefault((market, day), {"opened": [], "exits": [], "fault": False})

    for r in rows:
        market, sym = r.get("market"), str(r.get("symbol"))
        shut = MARKET_HOLIDAYS.get(market) or {}
        entered = str(r.get("entry_date") or "")[:10]
        if entered in shut:
            s = slot(market, entered)
            s["opened"].append(sym)
            s["fault"] = s["fault"] or entered > SHUT_DAY_RULING
        legs = [(str(e.get("date") or "")[:10], str(e.get("reason") or "").strip().lower())
                for e in (r.get("exits") or []) if isinstance(e, dict)]
        if not legs and r.get("status") == "closed":
            legs = [(str(r.get("exit_date") or "")[:10], str(r.get("exit_reason") or "").strip().lower())]
        for day, reason in legs:
            if day in shut:
                s = slot(market, day)
                s["exits"].append(f"{sym} {reason or 'hand'}")
                rules = reason in MECHANICAL_EXITS or reason.startswith("tp")
                s["fault"] = s["fault"] or (rules and day > SHUT_DAY_RULING)
    return {k: {"opened": sorted(v["opened"]), "exits": sorted(v["exits"]), "fault": v["fault"]}
            for k, v in sorted(out.items())}


def mae_report(closed, opn, deep=-0.5):
    hit = [r for r in closed if isinstance(r.get("mae_r"), (int, float)) and r["mae_r"] <= deep]
    still = [r for r in opn if isinstance(r.get("mae_r"), (int, float)) and r["mae_r"] <= deep]
    return {"closed": len(hit), "won": sum(1 for r in hit if r_of(r) > 0),
            "by_exit": dict(Counter(str(r.get("exit_reason")) for r in hit)),
            "open": len(still),
            "open_now_positive": sum(1 for r in still if open_r(r) > 0)}


def review_label(row):
    if "review" not in row:
        return "absent"
    return "flagged" if row["review"] else "clean"


def review_report(closed, opn):
    """R stats per review label, with the money at risk and made in each
    market's own currency: {"AUD": .., "USD": ..}, never added together."""
    out = {}
    for name, rows, val in (("closed", closed, r_of), ("open", opn, open_r)):
        out[name] = {}
        for k, v in group(rows, review_label).items():
            by_cur = sorted(group(v, lambda r: config.MARKETS[r["market"]].currency).items())
            out[name][k] = dict(
                stats(v, val),
                risk={c: round(sum(r.get("risk_usd") or 0 for r in rs)) for c, rs in by_cur},
                pnl={c: round(sum(val(r) * (r.get("risk_usd") or 0) for r in rs)) for c, rs in by_cur})
    return out


def money_text(by_cur):
    """{"AUD": -5205, "USD": 340} as '-A$5,205 / US$340'."""
    sign = {"AUD": "A$", "USD": "US$"}
    return " / ".join(f"{'-' if v < 0 else ''}{sign[c]}{abs(v):,}" for c, v in by_cur.items())


def p12_readout(closed):
    """P12 (docs/archive/PROPOSALS_2026-09-04.md): trail/target questions on rules closes."""
    rules = [r for r in closed if is_rules(r)]
    tp1 = [r for r in rules if r.get("tp1_hit")]
    big = [r for r in rules if (r.get("mfe_r") or 0) >= 1.0]
    return {"rules_closes": len(rules),
            "mfe_ge_1r": len(big),
            "mfe_ge_1r_exit_le_0p2r": [r["symbol"] for r in big if r_of(r) <= 0.2],
            "tp1_hits": len(tp1),
            "tp1_avg_mfe": round(statistics.mean(r.get("mfe_r") or 0 for r in tp1), 2) if tp1 else None,
            "tp1_avg_r": round(statistics.mean(r_of(r) for r in tp1), 2) if tp1 else None,
            "tp1_symbols": [r["symbol"] for r in tp1]}


def archive_after(root, row, sessions=28):
    """What the completed-bar archive says happened after a close: the first
    of (original stop, the next target the trade had not hit) touched in the
    next `sessions` bars, and the last close in R (None until the session
    after the exit is archived). ASX only (the archive covers the ASX). None
    if absent."""
    a = _archive(root, row.get("market", ""), row.get("symbol"))
    if not a:
        return None
    days, bars = a
    j = bisect.bisect_left(days, row.get("exit_date") or "")
    if j >= len(days):
        return None
    # the archive is dividend-adjusted: rescale to the price actually traded
    scale = (row["exit_price"] / bars[j][4]) if days[j] == row.get("exit_date") and bars[j][4] else 1.0
    entry, risk = row["entry"], row["risk"]
    stop0 = entry - risk
    up = next((k for k in ("tp1", "tp2", "tp3") if not row.get(f"{k}_hit")), None)
    fut = bars[j + 1:j + 1 + sessions]
    first = None
    for b in fut:
        if b[3] * scale <= stop0:
            first = ("orig_stop", b[0])
            break
        if up and b[2] * scale >= row[up]:
            first = (up, b[0])
            break
    last_r = round((fut[-1][4] * scale - entry) / risk, 2) if fut else None
    return {"sessions": len(fut), "first": first, "last_r": last_r}


def after_text(a):
    """archive_after()'s answer in words."""
    first = "no level touched"
    if a["first"]:
        level, day = a["first"]
        first = f"{'original stop' if level == 'orig_stop' else level.upper()} touched {day}"
    return (f"{first}, last close {r_text(a['last_r'])} "
            f"({a['sessions']} session{'' if a['sessions'] == 1 else 's'})")


def _archive(root, market, symbol):
    p = os.path.join(root, "data", "history", market, f"{symbol}.json")
    if not os.path.exists(p):
        return None
    bars = _load(p).get("bars") or []
    return [b[0] for b in bars], bars


# -- the owner's "20 more" (2 Nov): report-only readouts -------------------

def _open_on(root, row):
    """The exit day's OPEN from the completed-bar archive, in the prices the
    book traded: the archive is dividend-adjusted, so it is rescaled by the
    mark the book carried into that session (day_marks[exit day], the prior
    close as traded) over the archive's prior close. None without the bar,
    the prior bar, or a plausible scale (a split is not a dividend)."""
    a = _archive(root, row.get("market", ""), row.get("symbol"))
    if not a:
        return None
    days, bars = a
    j = bisect.bisect_left(days, row.get("exit_date") or "")
    if j >= len(days) or days[j] != row.get("exit_date") or j == 0:
        return None
    o, prev_close = bars[j][1], bars[j - 1][4]
    if not (isinstance(o, (int, float)) and o > 0 and isinstance(prev_close, (int, float))
            and prev_close > 0):
        return None
    carried = (row.get("day_marks") or {}).get(row.get("exit_date"))
    scale = (carried / prev_close) if isinstance(carried, (int, float)) and carried > 0 else 1.0
    if not 0.8 <= scale <= 1.25:
        return None
    return o * scale


def _num(v):
    """True for a finite int or float (never a bool)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pos(v):
    """True for a finite number above zero. NaN-safe: a NaN is not a number here."""
    return _num(v) and v > 0


def _stamped_open(row):
    """The exit day's OPEN from the row's own `stop_bar` stamp ({"date",
    "open", "low"}: the daily bar of a stop or trail exit, in the prices the
    book traded), or None -- no stamp, a bar that is not the exit day's, or
    an open that is not a positive number."""
    b = row.get("stop_bar")
    if not isinstance(b, dict) or not row.get("exit_date"):
        return None
    if str(b.get("date") or "")[:10] != str(row.get("exit_date"))[:10]:
        return None
    return float(b["open"]) if _pos(b.get("open")) else None


STOP_EXITS = ("stop",)               # a full stop-out before TP1
TRAIL_EXITS = ("trail", "target")    # the trailed stop after TP1 / after TP3


def stop_audit(root, closed, reasons=STOP_EXITS):
    """#4 How far past its stop each stop-out filled, in R, and why. The book
    fills a stop at the scan that sees it (hourly, on ~15-min-delayed data);
    a resting stop order would fill AT the stop, or at the open when the bar
    gapped through it. Where the exit day's bar is known the distance splits
    into the GAP (stop to the open, unavoidable) and the LAG (resting fill to
    the actual fill: what a resting stop would have saved). The bar is the
    row's own `stop_bar` stamp when it carries one (any market; `stamped`
    counts those), else the completed-bar archive (ASX only). `reasons` picks
    the exits: STOP_EXITS, or TRAIL_EXITS for the trailed stop after TP1
    (measured past the stop as it stood at the exit, per unit held)."""
    out = {}
    for mk in MARKETS:
        rows = [r for r in closed if r.get("market") == mk and r.get("exit_reason") in reasons]
        slips, gaps, lags, exit_r = [], [], [], []
        stamped = 0
        for r in rows:
            try:
                entry, risk, px = float(r["entry"]), float(r["risk"]), float(r["exit_price"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (risk > 0 and px > 0):
                continue
            long_ = r.get("direction", "long") != "short"
            sign = 1.0 if long_ else -1.0
            stop = r.get("stop")
            stop = float(stop) if isinstance(stop, (int, float)) and stop > 0 else entry - sign * risk
            slips.append(sign * (stop - px) / risk)
            exit_r.append(r_of(r))
            o = _stamped_open(r)
            if o is not None:
                stamped += 1
            else:
                o = _open_on(root, r)
            if o is None:
                continue
            rest = min(o, stop) if long_ else max(o, stop)
            gaps.append(sign * (stop - rest) / risk)
            lags.append(sign * (rest - px) / risk)
        if slips:
            out[mk] = {"n": len(slips), "avg_exit_r": round(sum(exit_r) / len(exit_r), 3),
                       "slip_total": round(sum(slips), 2), "slip_avg": round(sum(slips) / len(slips), 3),
                       "with_bar": len(gaps), "stamped": stamped, "gap_total": round(sum(gaps), 2),
                       "lag_total": round(sum(lags), 2)}
    return out


def mae_cut_whatif(closed, cut=-0.5, tag=None):
    """#5 What-if, never a verdict: every rules close whose recorded MAE
    reached `cut` R is booked at `cut` less its own costs instead. Before
    slippage (a stop-like cut fills past its level too), and MAE is folded
    from scan marks only, so an intrabar dip a scan never saw is missed."""
    rows = [r for r in closed if is_rules(r) and (tag is None or r.get("cycle") == tag)]

    def hit(r):
        m = r.get("mae_r")
        return isinstance(m, (int, float)) and m == m and m <= cut

    def cut_r(r):
        return round(cut - float(r.get("cost_r") or 0.0), 4)

    def block(rs):
        h = [r for r in rs if hit(r)]
        return {"n": len(rs), "hit": len(h), "winners_cut": sum(1 for r in h if r_of(r) > 0),
                "rules_total": round(sum(r_of(r) for r in rs), 2),
                "cut_total": round(sum(cut_r(r) if hit(r) else r_of(r) for r in rs), 2)}

    out = block(rows)
    out["by_market"] = {mk: block([r for r in rows if r.get("market") == mk])
                        for mk in MARKETS if any(r.get("market") == mk for r in rows)}
    return out


def _held(row, end):
    try:
        return max(0, (dt.date.fromisoformat(str(end)[:10])
                       - dt.date.fromisoformat(str(row["entry_date"])[:10])).days)
    except (KeyError, TypeError, ValueError):
        return 0


def r_per_slot_month(rows, today=None):
    """R per slot-month: R earned per position-slot held for a month (30.4375
    days), the decision replay's pass metric. A closed row holds its slot
    entry to exit; an open row (``today`` given) to today, at its mark --
    booked plus open (open_r)."""
    tot = days = 0.0
    for r in rows:
        if r.get("status") == "open":
            if today is None:
                continue
            tot += open_r(r)
            days += _held(r, today)
        else:
            tot += r_of(r)
            days += _held(r, r.get("exit_date"))
    sm = days / 30.4375
    return {"n": len(rows), "slot_months": round(sm, 2),
            "r_per_slot_month": round(tot / sm, 4) if sm > 0 else None}


def book_today(opn, closed):
    """The book's own latest market day (deterministic, not the wall clock)."""
    days = [str(r.get("last_mark_day") or "")[:10] for r in opn]
    days += [str(r.get("exit_date") or "")[:10] for r in closed]
    days = [d for d in days if d]
    return max(days) if days else None


def hand_close_counterfactual(root, closed):
    """What the rules would have done with each ASX hand close, replayed on
    the completed-bar archive from the day after the hand exit: the row's
    stop at the time (stop-first inside a bar), the TP ladder (TP1 moves the
    stop to entry, TP2 to TP1), and the 28-day time stop before TP1. A trade
    the archive runs out on is marked at its last archived close ("open").
    ASX only: the archive holds no NASDAQ or crypto bars."""
    out = []
    for r in closed:
        if is_rules(r) or r.get("market") != "asx":
            continue
        a = _archive(root, "asx", r.get("symbol"))
        if not a:
            continue
        days, bars = a
        j = bisect.bisect_left(days, r.get("exit_date") or "")
        if j >= len(days) or days[j] != r.get("exit_date") or not bars[j][4]:
            continue
        scale = r["exit_price"] / bars[j][4]
        entry, risk = r["entry"], r["risk"]
        if not risk or risk <= 0:
            continue
        scale_out = r.get("scale") or [0.25, 0.5, 0.15]
        tps = [r["tp1"], r["tp2"], r["tp3"]]
        hit = [bool(r.get("tp1_hit")), bool(r.get("tp2_hit")), bool(r.get("tp3_hit"))]
        stop = r["stop"]
        legs = [e for e in r.get("exits") or [] if str(e.get("reason", "")).startswith("tp")]
        booked = sum(e["pct"] for e in legs)
        gross = sum(e["pct"] * (e["price"] - entry) / risk for e in legs)
        d0 = dt.date.fromisoformat(r["entry_date"])
        how = "open"
        for b in bars[j + 1:]:
            o, hi, lo, c = (x * scale for x in b[1:5])
            if lo <= stop:
                gross += (1 - booked) * (min(o, stop) - entry) / risk
                how = "stop"
                break
            for k in range(3):
                if not hit[k] and hi >= tps[k]:
                    hit[k] = True
                    booked += scale_out[k]
                    gross += scale_out[k] * (tps[k] - entry) / risk
                    if k == 0:
                        stop = max(stop, entry)
                    elif k == 1:
                        stop = max(stop, tps[0])
            if not hit[0] and (dt.date.fromisoformat(b[0]) - d0).days > HC41["max_hold_days"]:
                gross += (1 - booked) * (c - entry) / risk
                how = "time"
                break
        else:
            gross += (1 - booked) * (bars[-1][4] * scale - entry) / risk
        out.append({"symbol": r["symbol"], "exit_date": r["exit_date"],
                    "hand_r": round(r_of(r), 2), "rules_r": round(gross, 2), "how": how})
    return out


BAR_FINAL_FIX = "2026-10-05"


def stamp_check(root, cutoff=BAR_FINAL_FIX, tol=0.005):
    """#30: do the ASX forward-return stamps in the two edge ledgers agree
    with the completed-bar archive? A stamp is 'early' when the bar it reads
    is dated before `cutoff`."""
    res = {}
    cache = {}
    for name in ("edge_rosters.json", "alert_forward_returns.json"):
        entries = aer.load_rosters(os.path.join(root, "data", name))
        if not entries:
            continue
        c = Counter()
        for e in entries:
            if e.get("market") != "asx":
                continue
            sym = e.get("ticker")
            if sym not in cache:
                cache[sym] = _archive(root, "asx", sym)
            a = cache[sym]
            if not a:
                c["no_archive"] += 1
                continue
            days, bars = a
            bi = bisect.bisect_left(days, e.get("base_day") or "")
            for h in ("1", "5", "10", "20"):
                v = (e.get("fwd") or {}).get(h)
                if v is None:
                    continue
                i = bi + int(h)
                if bi >= len(days) or i >= len(days) or not bars[bi][4]:
                    c["uncheckable"] += 1
                    continue
                when = "early" if days[i] < cutoff else "late"
                c[when] += 1
                if abs(v - (bars[i][4] / bars[bi][4] - 1)) > tol:
                    c[f"{when}_differ"] += 1
        res[name] = c
    return res


def backtest_replica(root=ROOT, name="vivek_backtest_longonly.json"):
    """The hc4-1 entry rule replayed on a committed backtest's trades."""
    p = os.path.join(root, "public", "data", name)
    if not os.path.exists(p):
        return None
    trades = _load(p).get("trades") or []
    rep = [t for t in trades
           if t.get("direction") == "long"
           and t.get("grade") in HC41["grades"]
           and t.get("entry_type") in HC41["cells"].get(t.get("timeframe"), ())
           and t.get("level_tf") in HC41["levels"]]
    def held(t):
        try:
            return (dt.date.fromisoformat(t["exit_date"]) - dt.date.fromisoformat(t["entry_date"])).days
        except (KeyError, TypeError, ValueError):
            return None
    deep = [t for t in rep if (t.get("mae_r") or 0) <= -0.5]
    won = [t for t in deep if r_of(t) > 0]
    holds = [h for h in (held(t) for t in won) if h is not None]
    stocks = [t for t in rep if t.get("market") != "crypto"]
    return {"n": len(rep), "all": stats(rep),
            "by_market": {k: stats(v) for k, v in group(rep, lambda t: t["market"]).items()},
            "by_grade": {k: stats(v) for k, v in group(rep, lambda t: t["grade"]).items()},
            "by_cell": {k: stats(v) for k, v in group(rep, cell).items()},
            "by_level": {k: stats(v) for k, v in group(rep, lambda t: t["level_tf"]).items()},
            "stocks_by_grade": {k: stats(v) for k, v in group(stocks, lambda t: t["grade"]).items()},
            "stocks_by_cell": {k: stats(v) for k, v in group(stocks, cell).items()},
            "deep_mae": len(deep), "deep_mae_won": len(won),
            "deep_won_hold_median_days": statistics.median(holds) if holds else None,
            "deep_won_held_over_28d": sum(1 for h in holds if h > HC41["max_hold_days"])}


def _roster_longs(root):
    """The A+ rosters' long rows, less the ones the edge report leaves out of
    every statistic (its clean(): weekend copies, wrong-token crypto rows)."""
    rows = aer.load_rosters(os.path.join(root, "data", "edge_rosters.json"))
    prices = aer.crypto_prices(os.path.join(root, "public", "data", "crypto_prices.json"))
    return [e for e in aer.clean(rows, prices)[0] if e.get("side") == "long"]


def _roster_stats(longs, h):
    """The return h sessions on, first sighting per name (aer.cohort_stats)."""
    rows = [e for e in longs if (e.get("fwd") or {}).get(h) is not None]
    return aer.cohort_stats([e["fwd"][h] for e in aer.dedup_first(rows)])


def hc_checkpoint(root=ROOT, since="2026-09-21"):
    """PR-6 / #36: High-conviction vs other A+ longs, first sighting per name."""
    longs = [e for e in _roster_longs(root) if (e.get("base_day") or "") >= since]
    return {h: {"hc": _roster_stats([e for e in longs if e.get("hiconv")], h),
                "other": _roster_stats([e for e in longs if not e.get("hiconv")], h)}
            for h in ("5", "10", "20")}


def roster_market_20(root=ROOT):
    """#1: A+ long 20-session returns by market, first sighting per name. Names
    with a multi-lens alignment are in it; the edge report's "plain A+" leaves
    them out, so the two figures differ."""
    longs = _roster_longs(root)
    return {m: _roster_stats([e for e in longs if e["market"] == m], "20") for m in MARKETS}


# -- the honest scoreboard (game plan phase 3, 2026-12-22): report only ------
# Every figure below is computed at read time from the rows as they stand.
# Nothing is stamped, nothing decides anything, and the frozen register above
# is neither read nor moved. The ASSUMED tables (a broker's minimum fee, an
# exchange's ticks) are unverified guesses in scanner.config: no broker is
# chosen.

CUR_SIGN = {"AUD": "A$", "USD": "US$"}


def currency_of(market):
    """'AUD' / 'USD' for a market the config knows, else None."""
    mc = config.MARKETS.get(market)
    return mc.currency if mc else None


def risk_of(row):
    """The dollars one R is worth on this row (`risk_usd`, in the market's own
    currency), or None when it is not a positive finite number."""
    v = row.get("risk_usd")
    return float(v) if _pos(v) else None


def cost_of(row):
    """The row's own round-trip cost in R (`cost_r`; 0 when absent or not a number)."""
    c = row.get("cost_r")
    return float(c) if _num(c) else 0.0


# #51 each cycle three ways --------------------------------------------------

def equal_risk():
    """What every trade risks in the "equal risk" figure: config's
    VIVEK_PACK_EQUAL_RISK_PCT % of the position notional, in the market's own
    currency. None when sizing is not fixed-notional (no notional to take a
    share of)."""
    v = config.VIVEK_BOT_POSITION_NOTIONAL * config.VIVEK_PACK_EQUAL_RISK_PCT / 100.0
    return v if v > 0 else None


def other_size(row):
    """True for a row held at another notional than today's (a closed row
    keeps the size it was really held at across the book's resizes)."""
    n, target = row.get("notional"), config.VIVEK_BOT_POSITION_NOTIONAL
    return _num(n) and target > 0 and abs(n - target) > 0.01 * target


def three_ways(rows, value=book_r):
    """One cohort three ways. `r`: its total R. `sized`: dollars AS SIZED, R x
    the row's own risk_usd (the book's one R-to-dollars rule). `equal`:
    dollars at an EQUAL RISK a trade, R x equal_risk(). Under fixed-notional
    sizing a wide stop risks more dollars than a tight one, so the two differ
    by how the results fell across stop widths; `mean_risk`, the average
    risk_usd as sized, says how far apart the two scales are. Dollars are per
    currency ({"AUD": .., "USD": ..}) and never added. `unsized` rows (no
    usable risk_usd or currency) are in the R and in neither dollar figure;
    `other_size` counts rows held at another notional than today's."""
    eq = equal_risk()
    by_cur = defaultdict(list)
    unsized = 0
    for r in rows:
        risk, cur = risk_of(r), currency_of(r.get("market"))
        if risk is None or cur not in CUR_SIGN:
            unsized += 1
            continue
        by_cur[cur].append((value(r), risk))
    out = {"n": len(rows), "r": spread(rows, value)["total"], "unsized": unsized,
           "other_size": sum(1 for r in rows if other_size(r)),
           "sized": {}, "equal": {}, "mean_risk": {}}
    for cur, pairs in sorted(by_cur.items()):
        out["sized"][cur] = round(sum(v * risk for v, risk in pairs))
        out["mean_risk"][cur] = round(sum(risk for _, risk in pairs) / len(pairs))
        if eq is not None:
            out["equal"][cur] = round(sum(v for v, _ in pairs) * eq)
    return out


# #52 / #32 does the order the bot fills in carry information? ---------------

def rank_third(row):
    """'top' / 'middle' / 'bottom': the third of its run's slot seekers a fill
    ranked in, from (rank - 1) / rank_of -- so rank 1 is always the top third
    and a run with one seeker has only a top. None without the stamp."""
    rank, of = row.get("rank"), row.get("rank_of")
    if not (_num(rank) and _num(of) and 1 <= rank <= of):
        return None
    if 3 * (rank - 1) < of:
        return "top"
    return "middle" if 3 * (rank - 1) < 2 * of else "bottom"


def entry_quality(rows, value=book_r):
    """Mean R (a spread() each) by `score`, by rank_third and, per cell, by
    `trigger_bar_forming` (the weekly / 3-day bar the trigger fired on was
    still forming at the fill), over the rows that carry each stamp -- fills
    since 3 Nov 2026. `stamped` counts rows with any of them, `ranked` /
    `rank1` the rows with a rank and those that were first of their run."""
    scored = [r for r in rows if _num(r.get("score"))]
    ranked = [(t, r) for t, r in ((rank_third(r), r) for r in rows) if t]
    formed = [r for r in rows if isinstance(r.get("trigger_bar_forming"), bool)]
    stamped = {id(r) for r in scored} | {id(r) for _, r in ranked} | {id(r) for r in formed}
    return {"stamped": len(stamped), "ranked": len(ranked),
            "rank1": sum(1 for _, r in ranked if r["rank"] == 1),
            "score": [(k, spread(v, value)) for k, v in
                      sorted(group(scored, lambda r: r["score"]).items(), reverse=True)],
            "rank": [(t, spread([r for x, r in ranked if x == t], value))
                     for t in ("top", "middle", "bottom")],
            "forming": [(c, spread([r for r in v if r["trigger_bar_forming"]], value),
                         spread([r for r in v if not r["trigger_bar_forming"]], value))
                        for c, v in sorted(group(formed, cell).items())]}


# #7 R net of an ASSUMED broker minimum fee ----------------------------------

def min_fee(market):
    """The ASSUMED minimum commission one fill pays on `market`, in its own
    currency (config.VIVEK_ASSUMED_BROKER_MIN_FEE: unverified, no broker is
    chosen). 0.0 = none assumed."""
    v = config.VIVEK_ASSUMED_BROKER_MIN_FEE.get(market)
    return float(v) if _pos(v) else 0.0


def fills_of(row):
    """Fills a row has made so far: its entry and one per exit leg."""
    return 1 + sum(1 for e in row.get("exits") or [] if isinstance(e, dict))


def fee_drag_r(row):
    """The R one row gives up to the ASSUMED minimum fee beyond what the book
    already charged it. Per fill -- the entry and each exit leg -- the
    shortfall is the minimum less the commission the book's cost model
    charges on that fill's value (config.VIVEK_COMMISSION_BPS), never under
    0; the row's shortfalls over its risk_usd are the drag. 0.0 where no
    minimum is assumed; None when the row cannot be priced (no usable
    risk_usd, entry or units)."""
    mk = row.get("market")
    fee = min_fee(mk)
    if not fee:
        return 0.0
    risk, entry, units = risk_of(row), row.get("entry"), row.get("units")
    if risk is None or not _pos(entry) or not _pos(units):
        return None
    bps = config.VIVEK_COMMISSION_BPS.get(mk, config.VIVEK_COMMISSION_BPS["default"])
    comm = bps / 10_000.0 if config.VIVEK_COSTS_ENABLED else 0.0
    short = max(0.0, fee - comm * entry * units)
    for e in row.get("exits") or []:
        if not isinstance(e, dict):
            continue
        px = e["price"] if _pos(e.get("price")) else entry
        pct = e["pct"] if _pos(e.get("pct")) else 0.0
        short += max(0.0, fee - comm * px * units * pct)
    return short / risk


def fee_report(rows, value=book_r):
    """One cohort against the assumed minimum fee: `booked` (a spread() of
    the R as the book has it), `net` (the same rows less fee_drag_r), the
    average drag and fills a trade, and the `unpriced` rows left out of all
    of them. An open row has paid for its fills so far; its closing fill is
    still to come. `other_size` counts the priced rows held at another
    notional than today's (other_size()): a fixed fee is a larger share of 1R
    on a smaller position (the risk-% rows of June-July 2026 put ASX's
    all-cycles shortfall at 0.073R a trade on 22 Dec 2026, against 0.038R and
    0.027R for the two cycles held at 2,500), so a cohort that mixes sizes is
    not the figure for today's."""
    priced = [(r, d) for r, d in ((r, fee_drag_r(r)) for r in rows) if d is not None]
    keep = [r for r, _ in priced]
    drag = {id(r): d for r, d in priced}
    n = len(keep)
    return {"n": n, "unpriced": len(rows) - n,
            "other_size": sum(1 for r in keep if other_size(r)),
            "booked": spread(keep, value),
            "net": spread(keep, lambda r: value(r) - drag[id(r)]),
            "drag_avg": round(sum(d for _, d in priced) / n, 3) if n else None,
            "fills_avg": round(sum(fills_of(r) for r in keep) / n, 1) if n else None}


def fee_text(f):
    """fee_report() in words."""
    if not f["n"]:
        return "n=0" + (f" ({f['unpriced']} cannot be priced)" if f["unpriced"] else "")
    left = f"; {f['unpriced']} left out, cannot be priced" if f["unpriced"] else ""
    if f["other_size"]:
        left += f"; {f['other_size']} held at another size"
    return (f"n={f['n']:<3} booked {r_text(f['booked']['avg'], 3)} -> net {avg_se(f['net'])}; "
            f"the fee shortfall {f['drag_avg']:.3f}R a trade over {f['fills_avg']:.1f} fills{left}")


# #8 whole shares and exchange ticks -----------------------------------------

def tick_of(market, price):
    """The ASSUMED tick at `price` on `market` (config.VIVEK_ASSUMED_TICK_SIZE:
    ascending (price below, tick) steps, None = and above), or None when the
    market has no schedule or the price is not a positive number."""
    if not _pos(price):
        return None
    for below, tick in config.VIVEK_ASSUMED_TICK_SIZE.get(market) or ():
        if below is None or price < below:
            return tick
    return None


def tick_floor(market, price):
    """`price` rounded DOWN to its assumed tick, or None without a schedule.
    A price within float noise of a tick IS that tick: book prices are
    float32-derived, so 0.395 is stored as 0.39500001 or 0.39499998."""
    tick = tick_of(market, price)
    if tick is None:
        return None
    return round(math.floor((price + price * 2e-7 + 1e-9) / tick) * tick, 8)


def row_shape(row):
    """One LONG row against whole shares and the assumed ticks, from the row
    as it stands (nothing is stamped). None when its market has no tick
    schedule or it lacks a usable entry, risk or units; else
      units  -- the units as booked (fractional)
      whole  -- the whole units they round down to
      kept   -- whole / units: the share of the booked position that buys
      tick_r -- one tick at the entry price, in R
      stop_r -- how much further away (R) the ORIGINAL stop, entry - risk,
                sits once rounded DOWN a tick (never tighter by accident)
      tp1_r  -- how much nearer (R) TP1 sits once rounded DOWN a tick
    stop_r / tp1_r are None when that price is missing."""
    mk, entry, risk, units = row.get("market"), row.get("entry"), row.get("risk"), row.get("units")
    if row.get("direction", "long") != "long" or not (_pos(entry) and _pos(risk) and _pos(units)):
        return None
    tick = tick_of(mk, entry)
    if tick is None:
        return None

    def moved(price):
        low = tick_floor(mk, price)
        return None if low is None else max(0.0, (price - low) / risk)
    whole = math.floor(units + 1e-9)
    return {"units": units, "whole": whole, "kept": whole / units, "tick_r": tick / risk,
            "stop_r": moved(entry - risk), "tp1_r": moved(row.get("tp1"))}


def shape_report(rows):
    """row_shape over one market's rows. WHOLE UNITS are read on the rows held
    at today's notional only (`sized` of them): how many have fractional
    units, what share of the position whole units buy (`kept_avg` /
    `kept_min`, None when no row is held at today's size) and the symbols
    that buy no whole unit at all (`zero`). What whole units keep depends on
    the size of the position, and older rows were held at other sizes:
    `other_size` counts them (other_size(): the risk-% rows of June-July 2026
    at a few hundred dollars each, the closes from before the resizes at
    5,000) and they are left out of those figures. Read with them, a July
    2026 TSLA row held at US$210 printed "buy no whole unit: TSLA", while the
    September row at 2,500 holds 6.66 units. TICKS do not depend on the size,
    so every row is read: what one tick is worth in R (`coarse`: (R, symbol)
    for rows where it is config.VIVEK_PACK_COARSE_TICK_R or more, largest
    first) and how far tick rounding moves the stop and TP1. None when no row
    can be read; `skipped` counts the rows that could not."""
    shapes = [(r, s) for r, s in ((r, row_shape(r)) for r in rows) if s]
    if not shapes:
        return None

    def col(key):
        return [s[key] for _, s in shapes if s[key] is not None]

    def avg_max(key):
        vals = col(key)
        return (sum(vals) / len(vals), max(vals)) if vals else (None, None)
    sized = [(r, s) for r, s in shapes if not other_size(r)]
    kept, ticks = [s["kept"] for _, s in sized], col("tick_r")
    return {"n": len(shapes), "skipped": len(rows) - len(shapes),
            "sized": len(sized), "other_size": len(shapes) - len(sized),
            "fractional": sum(1 for _, s in sized if abs(s["units"] - s["whole"]) > 1e-9),
            "kept_avg": sum(kept) / len(kept) if kept else None,
            "kept_min": min(kept) if kept else None,
            "zero": sorted({str(r.get("symbol")) for r, s in sized if s["whole"] == 0}),
            "tick_med": statistics.median(ticks), "tick_max": max(ticks),
            "coarse": sorted(((s["tick_r"], str(r.get("symbol"))) for r, s in shapes
                              if s["tick_r"] >= config.VIVEK_PACK_COARSE_TICK_R), reverse=True),
            "stop": avg_max("stop_r"), "tp1": avg_max("tp1_r")}


# #47 the re-entry record ----------------------------------------------------

def _days_between(a, b):
    """Calendar days from ISO day `a` to ISO day `b`; None if either is not a day."""
    try:
        return (dt.date.fromisoformat(str(b or "")[:10]) - dt.date.fromisoformat(str(a or "")[:10])).days
    except ValueError:
        return None


def exit_word(row):
    """A closed row's exit as the pack names it: its rules reason, or 'hand'."""
    return str(row.get("exit_reason")).strip().lower() if is_rules(row) else "hand"


def reentries(closed, opn, window=None):
    """Every row whose market + symbol had been closed within `window`
    calendar days before its entry. The default window is the re-entry
    cooldown, config.VIVEK_BOT_REENTRY_COOLDOWN_DAYS -- which only follows a
    stop-out, so after any other exit the bot may buy the name again at once.
    A pair is an entry and the close of that symbol just before it: [{"gap":
    days, "first": the closed row, "second": the row that bought again}], in
    the second's entry order."""
    window = config.VIVEK_BOT_REENTRY_COOLDOWN_DAYS if window is None else window
    out = []
    for rows in group(list(closed) + list(opn), lambda r: (r.get("market"), r.get("symbol"))).values():
        rows = sorted(rows, key=lambda r: (_entry_day(r), str(r.get("opened_at") or "")))
        for a, b in zip(rows, rows[1:]):
            if a.get("status") == "open":
                continue
            gap = _days_between(a.get("exit_date"), b.get("entry_date"))
            if gap is not None and 0 <= gap <= window:
                out.append({"gap": gap, "first": a, "second": b})
    out.sort(key=lambda p: (_entry_day(p["second"]), str(p["second"].get("market")),
                            str(p["second"].get("symbol"))))
    return out


def reentry_summary(pairs):
    """reentries() by the FIRST trade's exit (exit_word): how many, how many
    came within a day, the first trades' spread(), and the second trades'
    result -- its rules closes and open rows as one book_r spread
    (`second_open` of them still open), a second closed by hand counted
    apart (`second_hand`)."""
    out = {}
    for word, ps in sorted(group(pairs, lambda p: exit_word(p["first"])).items()):
        seconds = [p["second"] for p in ps]
        live = [r for r in seconds if r.get("status") == "open" or is_rules(r)]
        out[word] = {"n": len(ps), "within_a_day": sum(1 for p in ps if p["gap"] <= 1),
                     "first": spread([p["first"] for p in ps]),
                     "second": spread(live, book_r),
                     "second_open": sum(1 for r in live if r.get("status") == "open"),
                     "second_hand": len(seconds) - len(live)}
    return out


def gap_words(days):
    return {0: "the same day", 1: "the next day"}.get(days, f"{days} days later")


def result_words(row):
    """How a row stands, in words: 'open, +0.12R at the mark', 'time -0.07R'
    or 'closed by hand +0.30R'."""
    if row.get("status") == "open":
        return f"open, {r_text(open_r(row))} at the mark"
    if is_rules(row):
        return f"{exit_word(row)} {r_text(r_of(row))}"
    return f"closed by hand {r_text(r_of(row))}"


# #113 whose rules the committed replay summary ran --------------------------

def replay_cycle_note(summary, live=None):
    """(warn, words) on whose rules the committed replay summary ran: its
    run.cycle_tag against the live cycle (config.VIVEK_BOT_CYCLE_TAG). `warn`
    is True when they differ -- every "replay same weeks" figure then judges
    another cycle's rules -- and when the summary names no cycle at all."""
    live = config.VIVEK_BOT_CYCLE_TAG if live is None else live
    run = summary.get("run") if isinstance(summary.get("run"), dict) else {}
    tag = run.get("cycle_tag")
    when = str(summary.get("generated_at") or "")[:10] or "an unknown day"
    if not (isinstance(tag, str) and tag):
        return True, (f"replay summary of {when} names no cycle (run.cycle_tag): it cannot be "
                      f"checked against the live cycle {live or 'none'}")
    if tag != live:
        return True, (f"!! replay summary of {when} ran cycle {tag}'s rules and the live cycle is "
                      f"{live or 'none'}: its same-weeks figures and variant verdicts are not this "
                      f"cycle's (run decision_replay.yml again)")
    return False, f"replay summary of {when}: cycle {tag}'s rules, the live cycle"


# the fill and close stamps another lane writes (read when a row carries them)

def resting_value(row):
    """What a row closed before TP1 counts under a RESTING stop order, from
    its `resting_stop` stamp ({"hit": day or null, "px", "r"}: the first
    daily bar after the fill bar whose low reached the ORIGINAL stop, filled
    at the stop, or at that bar's open when it gapped through; r before
    costs). Reached: the stamp's R less the row's own cost_r. Not reached:
    the book's own result stands. None: no stamp, or one that cannot be
    read."""
    s = row.get("resting_stop")
    if not isinstance(s, dict):
        return None
    if s.get("hit") is None:
        return r_of(row)
    if not (isinstance(s["hit"], str) and len(s["hit"]) >= 10 and _num(s.get("r"))):
        return None
    return round(s["r"] - cost_of(row), 4)


def resting_stop_report(closed):
    """The book's stops against resting stop orders, per market, over the
    closed rows that carry `resting_stop`: how many the order would have
    reached (`hit`); of those, the ones the book stopped too (`both`: the
    difference is the scan's lag and how the gap was filled) and the ones
    the book carried on with (`missed`: an intrabar touch no hourly scan
    saw), each as {"n", "book", "rest"} average R; and both totals over all
    of the market's stamped rows. `unreadable` stamps are left out, and so
    are the `bare` rows: closed before TP1 by the rules since the stamps
    shipped (they carry `closed_at`) with none, because their bars cannot
    say whether the order filled earlier (vivek_run._resting_stop) -- most
    often an earlier touch no dividend check could prove, so touches are
    undercounted."""
    out = {}
    for mk in MARKETS:
        stamped = [(r, resting_value(r)) for r in closed
                   if r.get("market") == mk and isinstance(r.get("resting_stop"), dict)
                   and not r["resting_stop"].get("tp1")]      # before TP1 only (stop_fill_read has all)
        rows = [(r, v) for r, v in stamped if v is not None]
        if not stamped:
            continue
        hit = [(r, v) for r, v in rows if r["resting_stop"].get("hit") is not None]
        bare = sum(1 for r in closed if r.get("market") == mk and r.get("closed_at")
                   and r.get("exit_reason") in ("stop", "time") and not r.get("tp1_hit")
                   and not isinstance(r.get("resting_stop"), dict))

        def pair(ps):
            n = len(ps)
            return {"n": n, "book": round(sum(r_of(r) for r, _ in ps) / n, 3) if n else None,
                    "rest": round(sum(v for _, v in ps) / n, 3) if n else None}
        out[mk] = {"n": len(rows), "unreadable": len(stamped) - len(rows), "hit": len(hit), "bare": bare,
                   "both": pair([(r, v) for r, v in hit if r.get("exit_reason") == "stop"]),
                   "missed": pair([(r, v) for r, v in hit if r.get("exit_reason") != "stop"]),
                   "book_total": round(sum(r_of(r) for r, _ in rows), 2),
                   "rest_total": round(sum(v for _, v in rows), 2)}
    return out


# where the stop is filled (29 Dec 2026): the one read of the widened stamp ----

def stop_fill_rows(closed):
    """The closes the read is made of, oldest exit first (exit_date, then
    closed_at, then symbol), and how many more were left out: every RULES
    close of a row opened on or after config.VIVEK_PACK_RESTING_FROM that
    carries `fill_bar` and a readable `resting_stop` stamp. `bare` counts the
    rules closes from that day on with no fill_bar, no stamp or one that
    cannot be read: their bars could not say, so they are not observations."""
    since = config.VIVEK_PACK_RESTING_FROM
    pool = [r for r in closed if is_rules(r) and _entry_day(r) >= since]
    rows = [r for r in pool if isinstance(r.get("fill_bar"), dict)
            and len(_exit_day(r)) >= 10 and resting_value(r) is not None]
    rows.sort(key=lambda r: (_exit_day(r), str(r.get("closed_at") or ""), str(r.get("symbol") or "")))
    return rows, len(pool) - len(rows)


def stop_fill_diff(row):
    """The resting-order R less the R booked for one close. Both sides carry
    the row's own cost_r (resting_value), so it is the difference before
    costs; 0 where the resting order was never filled."""
    return round(resting_value(row) - r_of(row), 4)


def stop_fill_read(closed, today):
    """WHERE THE STOP IS FILLED: the one read written down on 29 Dec 2026.

    The closes are stop_fill_rows(). ONE read: of the first
    VIVEK_PACK_RESTING_READ_N of them once that many have exited on or before
    VIVEK_PACK_RESTING_DEADLINE; else, once `today` (ISO) is past that day,
    of those that exited by it, or NO READ when they are under
    VIVEK_PACK_RESTING_MIN_N; else TOO EARLY. A read is SHOWS A SAVING when
    the average difference is above zero by VIVEK_PACK_RESTING_ERRORS
    week-clustered errors or more (exit ISO weeks; aer.clustered_se) AND
    above zero in both halves of the closes by exit date (the first n // 2,
    then the rest); anything else is NOT SHOWN. `so_far` describes every
    close to date whatever the verdict; `markets` is description only."""
    rows, bare = stop_fill_rows(closed)
    by = [r for r in rows if _exit_day(r) <= config.VIVEK_PACK_RESTING_DEADLINE]
    need = config.VIVEK_PACK_RESTING_READ_N

    def measure(rs):
        n = len(rs)
        if not n:
            return {"n": 0, "avg": None, "se": None, "weeks": 0}
        weeks = {}
        for r in rs:
            weeks.setdefault(iso_week(_exit_day(r)), []).append(float(stop_fill_diff(r)))
        se = aer.clustered_se(list(weeks.values()))
        return {"n": n, "avg": sum(stop_fill_diff(r) for r in rs) / n,
                "se": se if math.isfinite(se) else None, "weeks": len(weeks)}

    out = {"n": len(rows), "by_deadline": len(by), "bare": bare, "so_far": measure(rows),
           "tp1": sum(1 for r in rows if r["resting_stop"].get("tp1")),
           "tp1_bar": sum(1 for r in rows if r["resting_stop"].get("tp1_bar") is True),
           "filled": sum(1 for r in rows if r["resting_stop"].get("hit") is not None),
           "markets": {mk: measure([r for r in rows if r.get("market") == mk]) for mk in MARKETS}}
    if len(by) >= need:
        cohort = by[:need]
    elif today <= config.VIVEK_PACK_RESTING_DEADLINE:
        out["verdict"] = "TOO EARLY"
        return out
    elif len(by) < config.VIVEK_PACK_RESTING_MIN_N:
        out["verdict"] = "NO READ"
        return out
    else:
        cohort = by
    half = len(cohort) // 2
    read = measure(cohort)
    read.update(first=measure(cohort[:half]), second=measure(cohort[half:]),
                on=_exit_day(cohort[-1]) if len(by) >= need else config.VIVEK_PACK_RESTING_DEADLINE)
    clear = (read["se"] is not None and read["avg"] > 0
             and read["avg"] >= config.VIVEK_PACK_RESTING_ERRORS * read["se"])
    halves = all(h["n"] and h["avg"] > 0 for h in (read["first"], read["second"]))
    read["errors"] = (read["avg"] / read["se"]) if read["se"] else None
    out.update(read=read, verdict="SHOWS A SAVING" if clear and halves else "NOT SHOWN")
    return out


def stop_fill_lines(v):
    """stop_fill_read() as the section's lines."""
    def m(s):
        if not s["n"]:
            return "n=0"
        se = "-" if s["se"] is None else f"{s['se']:.3f}R"
        return (f"n={s['n']:<3} avg {r_text(s['avg'], 3)} (error by exit week {se}, "
                f"{plural(s['weeks'], 'week')})")
    need, low = config.VIVEK_PACK_RESTING_READ_N, config.VIVEK_PACK_RESTING_MIN_N
    day, errs = config.VIVEK_PACK_RESTING_DEADLINE, config.VIVEK_PACK_RESTING_ERRORS
    lines = [f"  the closes: rules closes of rows opened from {config.VIVEK_PACK_RESTING_FROM} that "
             f"carry fill_bar and the resting_stop stamp: {v['n']} ({v['tp1']} reached target 1; "
             f"the resting order filled on {v['filled']})"]
    if v["bare"]:
        lines.append(f"  left out: {v['bare']} more rules {'close' if v['bare'] == 1 else 'closes'} "
                     f"from that day with no fill_bar or no readable stamp (not known, never "
                     f"\"not reached\"; a close past target 1 whose bars no longer hold the "
                     f"fill bar's open, a dividend since, is left out whether or not they "
                     f"touched the stop)")
    lines.append(f"  touched on the target-1 bar itself (the order cannot be told from daily bars: "
                 f"counted as not touched): {v['tp1_bar']}")
    if v["verdict"] == "TOO EARLY":
        lines.append(f"  TOO EARLY: {v['by_deadline']} of {need} closes; one read, on the {need}th "
                     f"or on {day} if sooner (under {low} by then is NO READ)")
    elif v["verdict"] == "NO READ":
        lines.append(f"  NO READ: {v['by_deadline']} closes by {day}, under the {low} a read needs")
    else:
        r = v["read"]
        errors = "no error can be taken" if r["errors"] is None else f"{r['errors']:.2f} errors"
        lines.append(f"  {v['verdict']}: R saved a trade by where the stop is filled, read once on "
                     f"{r['on']}: {m(r)}, {errors} (needs {errs:g} and above zero in both halves)")
        lines.append(f"    first half by exit date {m(r['first'])} | second half {m(r['second'])}")
    if v["n"]:
        lines.append(f"  so far, description only (resting-order R less booked R, before costs): "
                     f"{m(v['so_far'])}")
        for mk, s in v["markets"].items():
            if s["n"]:
                lines.append(f"    {mk:7} {m(s)}")
    lines.append("  it says nothing about which shares to buy; acting on it is a rule change for a "
                 "later cycle and his call")
    return lines


def fill_bar_report(rows):
    """The paper fill against the daily bar it landed in, per market, over
    LONG rows (open or closed) with a usable entry and risk:
      `vs_open`  a spread() of (fill - that bar's open) / risk over the rows
                 carrying `fill_bar` ({"date", "open"}); + = filled above
                 the day's open
      `bell`     rows flagged `post_bell` (booked after the regular close);
                 `waiting` of them have no `next_open` yet
      `vs_next`  a spread() of (next session's open - fill) / risk over the
                 `bell` rows carrying `next_open` ({"date", "open"}); + =
                 the next session opened above the paper fill
      `under_stop` / `past_tp1`  of those, how many opened at or under the
                 original stop, or at or past TP1 (a fill the don't-chase
                 guard refuses)."""
    out = {}
    for mk in MARKETS:
        mine = [r for r in rows if r.get("market") == mk and r.get("direction", "long") == "long"
                and _pos(r.get("entry")) and _pos(r.get("risk"))]

        def bar(r, key):
            b = r.get(key)
            return b["open"] if isinstance(b, dict) and _pos(b.get("open")) else None
        filled = [r for r in mine if bar(r, "fill_bar") is not None]
        bell = [r for r in mine if r.get("post_bell") is True]
        nxt = [r for r in bell if bar(r, "next_open") is not None]
        if not (filled or bell):
            continue
        out[mk] = {"vs_open": spread(filled, lambda r: (r["entry"] - bar(r, "fill_bar")) / r["risk"]),
                   "bell": len(bell), "waiting": len(bell) - len(nxt),
                   "vs_next": spread(nxt, lambda r: (bar(r, "next_open") - r["entry"]) / r["risk"]),
                   "under_stop": sum(1 for r in nxt if bar(r, "next_open") <= r["entry"] - r["risk"]),
                   "past_tp1": sum(1 for r in nxt if _pos(r.get("tp1")) and bar(r, "next_open") >= r["tp1"])}
    return out


def level_window_report(rows, value=book_r):
    """Rows carrying `sma_window` (the bars in the average their level was
    read from at the fill): a full config.VIVEK_SMA against a shorter
    history, each a spread()."""
    stamped = [r for r in rows if _pos(r.get("sma_window"))]
    return {"n": len(stamped),
            "full": spread([r for r in stamped if r["sma_window"] >= config.VIVEK_SMA], value),
            "short": spread([r for r in stamped if r["sma_window"] < config.VIVEK_SMA], value)}


# book R / resting-stop R / R net of assumed fees, side by side ---------------

def scoreboard(rows):
    """One cohort of rules closes and open rows three ways, each a spread():
      `book`     as the book has it (book_r)
      `resting`  every row carrying a readable `resting_stop` stamp counted
                 at resting_value, the rest as booked; None while no row in
                 the cohort is stamped (`stamped` counts them)
      `net`      book_r less the ASSUMED minimum-fee shortfall (fee_drag_r),
                 over the rows that can be priced (`unpriced` are left out)
      `both`     resting and net together; None while nothing is stamped."""
    rest = {id(r): v for r, v in ((r, resting_value(r)) for r in rows
                                  if r.get("status") != "open") if v is not None}

    def rested(r):
        return rest.get(id(r), book_r(r))
    priced = [(r, d) for r, d in ((r, fee_drag_r(r)) for r in rows) if d is not None]
    drag = {id(r): d for r, d in priced}
    keep = [r for r, _ in priced]
    return {"n": len(rows), "book": spread(rows, book_r), "stamped": len(rest),
            "resting": spread(rows, rested) if rest else None,
            "net": spread(keep, lambda r: book_r(r) - drag[id(r)]),
            "both": spread(keep, lambda r: rested(r) - drag[id(r)]) if rest else None,
            "unpriced": len(rows) - len(keep)}


def scoreboard_text(b):
    """scoreboard() as one line."""
    if b["resting"] is None:
        rest = "resting stop: no stamped rows yet"
    else:
        rest = f"resting stop {avg_se(b['resting'])}, {b['stamped']} stamped"
    net = f"net of assumed fees {avg_se(b['net'])}"
    if b["unpriced"]:
        net += f", {b['unpriced']} left out (cannot be priced)"
    both = "" if b["both"] is None else f" | both {avg_se(b['both'])}"
    return f"n={b['n']:<3} book {avg_se(b['book'])} | {rest} | {net}{both}"


def fee_words(market):
    """'A$6' / 'US$1' for a market's assumed minimum fee, 'none' for 0."""
    fee = min_fee(market)
    return f"{CUR_SIGN.get(currency_of(market), '')}{fee:g}" if fee else "none"


def tick_words(market):
    """A market's assumed tick schedule in words, or 'not modelled'."""
    steps = config.VIVEK_ASSUMED_TICK_SIZE.get(market)
    if not steps:
        return "not modelled"
    return ", ".join(f"{tick:g} above" if below is None else f"{tick:g} under {below:.2f}"
                     for below, tick in steps) if len(steps) > 1 else f"{steps[0][1]:g}"


# -- printing --------------------------------------------------------------

def line_text(line):
    """'line -0.25R', or the words for a line that trips on the gap alone."""
    return "gap only, no line" if line is None else f"line {line:+.2f}R"


def main(argv=None, root=ROOT, out=sys.stdout, today=None):
    closed, opn = load_book(root)
    w = lambda s="": out.write(s + "\n")  # noqa: E731
    # the day a dated read asks about, kept before `today` is reused below for the book's own day
    asked = today or utc_today()

    w("# Decision pack numbers (scripts/decision_pack.py)")
    w(f"book: {len(closed)} closed, {len(opn)} open")
    w(f"open rows at today's marks (#4: booked + open): booked "
      f"{r_text(sum(r_of(r) for r in opn))} + open {r_text(sum(unreal_of(r) for r in opn))} "
      f"= {r_text(sum(open_r(r) for r in opn))}")
    h = headline(closed, opn)
    w(f"all closes    {fmt(h['all'])}")
    w(f"rules closes  {fmt(h['rules'])}")
    w(f"hand closes   {fmt(h['hand'])}")
    w(f"closes + open {fig(h['with_open'], total=True)}  (the rules closes plus every open row "
      f"at booked + open R: a mark, not a result)")
    for c, v in h["by_cycle"].items():
        w(f"  {cycle_name(c):13} rules {fmt(v['rules'])} | hand {fmt(v['hand'])} | closes + open "
          f"{fig(v['with_open'])}")
    cf = hand_close_counterfactual(root, closed)
    if cf:
        w(f"ASX hand closes the archive can replay: {len(cf)}; taken by hand "
          f"{r_text(sum(x['hand_r'] for x in cf))}, rules would have made "
          f"{r_text(sum(x['rules_r'] for x in cf))} ({counts(Counter(x['how'] for x in cf))})")

    def schedule(tag):
        cum = len(cycle_rules_closes(closed, tag))
        w(f"time stops due ({tag}, pre-TP1; scanner.time_stop's day, a stock's weekend "
          f"or exchange closure rolled to the next session):")
        for d, n in time_stop_schedule(opn, tag):
            cum += n
            shut = [x for x in holiday_stops(opn) if x["day"] == d and x["cycle"] == tag]
            # plural by the closures' own count, never read back off the label
            # (a closure's name may itself contain " and ")
            flag = "".join(f"  ({len(g)} moved here off the {mk.upper()} {closures_of(g)} "
                           f"closure{'s' if len({day for x in g for day, _ in x['shut']}) > 1 else ''})"
                           for mk, g in sorted(group(shut, lambda x: x["market"]).items()))
            w(f"  {d} {n:2}  -> {cum} {tag} closes if nothing stops out first{flag}")
        if not time_stop_schedule(opn, tag):
            w("  none: no open row is short of TP1")

    w("")
    w("## hc4-1 (rules closes only)")
    hc = [r for r in closed + opn if r.get("cycle") == HC41["tag"]]
    hcc = hc41_rules_closes(closed)
    w(f"rows {len(hc)}: closed {sum(1 for r in hc if r.get('status') == 'closed')} "
      f"(rules {len(hcc)}), open {sum(1 for r in hc if r.get('status') == 'open')}")

    def with_open(rows):
        """' | closes + open n=.. avg ..R (se ..R)' for one cut of a cycle's rows."""
        o = [r for r in rows if r.get("status") == "open"]
        c = [r for r in rows if r.get("status") == "closed"]
        return f" | closes + open {fig(spread(closes_plus_open(c, o), book_r))}"
    w(f"  all                 closed {fmt(stats(hcc))}{with_open(hc)}")
    for label, key in (("cell", cell), ("market", lambda r: r.get("market")),
                       ("grade", lambda r: r.get("grade")), ("level", lambda r: r.get("level_tf"))):
        g = group(hc, key)
        for k in sorted(g, key=str):
            o = [r for r in g[k] if r.get("status") == "open"]
            c = [r for r in g[k] if r.get("status") == "closed" and is_rules(r)]
            w(f"  {label:6} {str(k):12} open {len(o):2} at {r_text(sum(open_r(r) for r in o)):>7} "
              f"(booked {r_text(sum(r_of(r) for r in o)):>6}) | closed {fmt(stats(c))}{with_open(g[k])}")
    schedule(HC41["tag"])

    w("")
    w(f"## hc4-2 (rules closes only; the cycle since {HC42['start']})")
    h2 = [r for r in closed + opn if r.get("cycle") == HC42["tag"]]
    h2c = cycle_rules_closes(closed, HC42["tag"])
    w(f"rows {len(h2)}: closed {sum(1 for r in h2 if r.get('status') == 'closed')} "
      f"(rules {len(h2c)}), open {sum(1 for r in h2 if r.get('status') == 'open')}")
    w(f"  all                 closed {fmt(stats(h2c))}{with_open(h2)}")
    for label, key in (("cell", cell), ("market", lambda r: r.get("market"))):
        g = group(h2, key)
        for k in sorted(g, key=str):
            o = [r for r in g[k] if r.get("status") == "open"]
            c = [r for r in g[k] if r.get("status") == "closed" and is_rules(r)]
            w(f"  {label:6} {str(k):12} open {len(o):2} at {r_text(sum(open_r(r) for r in o)):>7} "
              f"| closed {fmt(stats(c))}{with_open(g[k])}")
    stamped = [r for r in h2 if isinstance(r.get("d14"), dict)]
    w(f"day-14 stamps (#4, report only): {len(stamped)} rows; on closed rules closes the "
      f"cut would apply to {sum(1 for r in h2c if whatif_d14(r, HC42['d14_mfe_floor']) != r_of(r))}")
    w(f"horizon stamps (NEXT100 #5, what an entry-cohort read counts for a runner): "
      f"{sum(1 for r in h2 if isinstance(r.get('horizon'), dict))} rows")
    if any(r.get("status") == "open" for r in h2):
        schedule(HC42["tag"])

    w("")
    w(f"## Market holidays (scanner.config.MARKET_HOLIDAYS; the bot books nothing on a shut "
      f"market, owner ruling {SHUT_DAY_RULING})")
    shut = holiday_stops(opn)
    if shut:
        for (d, mk), g in sorted(group(shut, lambda x: (x["day"], x["market"])).items()):
            w(f"  time stop moved to the next session: {d} {mk}, off {closures_of(g, dated=True)}: {len(g)} "
              f"({', '.join(str(x['symbol']) for x in g)})")
    else:
        w("  no open row's time stop is moved by a market holiday")
    booked = shut_day_bookings(closed + opn)
    if booked:
        for (mk, d), b in booked.items():
            parts = ([f"opened {len(b['opened'])} ({', '.join(b['opened'])})"] if b["opened"] else []) \
                + ([f"exits {len(b['exits'])} ({', '.join(b['exits'])})"] if b["exits"] else [])
            w(f"  {'!! FAULT, after the ruling' if b['fault'] else 'kept as taken'}: booked on a shut "
              f"market, {mk} {d} {closure_name((MARKET_HOLIDAYS.get(mk) or {}).get(d))}: {'; '.join(parts)}")
    else:
        w("  audit: nothing in the book is dated on a market holiday")

    try:
        replay = load_replay_summary(root)
    except ValueError as exc:
        replay = f"unreadable ({exc})"
    if replay is None:
        replay = "no committed replay summary yet"

    def reads_text(pr, reads, indent):
        for i, rd in enumerate(reads):
            word = "entries" if read_mode(pr) == "entry" else "closes"
            label = "first read" if i == 0 else "re-read"
            vs = ""
            if rd["vs"] and rd["vs"]["avg"] is not None:
                vs = (f" vs {versus_name(pr)} {rd['vs']['avg']:+.3f}R over {rd['vs']['n']} (gap "
                      f"{rd['vs']['avg'] - rd['s']['avg']:.3f}R, a trip needs {pr['gap']:.2f}R)")
            w(f"{indent}{label} {rd['day']} at {rd['at']} {word} ({line_text(rd['line'])}): "
              f"n={rd['s']['n']} avg {rd['s']['avg']:+.3f}R{vs} | "
              f"{spread_text(rd, pr['cohort'], replay, pr.get('se') == 'week')}")

    def remarks(pr, v):
        note = out_of_reach(pr, v["verdict"], closed, opn)
        trip = f"the response written down: {pr['action']}" if v["verdict"] == "TRIPPED" else None
        for line in (v.get("reason"), note, trip):
            if line:
                w(f"        {line}")

    w("")
    w("## Pre-registered checkpoints (hc4-1 frozen 2026-10-14, hc4-2 frozen 2026-11-02; "
      "PR-1's veto and hc4-2's entry-cohort reads set 2026-11-03; hc4-4 frozen 2026-12-24)")
    if isinstance(replay, dict):
        w(f"  {replay_cycle_note(replay)[1]}")
    for pr in PREREG:
        tag = cycle_of(pr)
        if pr["kind"] == "live":
            v, reads = _evaluate(pr, closed, opn, today)
            due = next_read(pr, v["verdict"])
            if v["verdict"] == "NO READ":
                state = (f"{v['by_deadline']} entries by {pr['deadline']}, under the "
                         f"{pr['deadline_min_n']} a read needs")
            elif read_mode(pr) == "entry" and due:
                n_due = due["min_n"]
                if "deadline" in pr and due is pr:
                    n_due = deadline_n(pr, select([r for r, _ in horizon_entries(tag, closed, opn)],
                                                  pr["cohort"]), today or utc_today())[0]
                state = (f"{entry_wait(pr, closed, opn, n_due)}; {line_text(due.get('line'))}, "
                         f"read once all are")
                if "deadline" in pr:
                    state += (f" (or the entries by {pr['deadline']} if that comes sooner; under "
                              f"{pr['deadline_min_n']} by then: {NO_READ_REASON})")
            else:
                avg = f"{v['avg']:+.3f}R" if v["avg"] is not None else "-"
                state = (f"entries {v['entries']}/{v['min_n']}" if read_mode(pr) == "entry"
                         else f"n={v['n']}/{v['min_n']} avg {avg}") + f"  {line_text(pr.get('line'))}"
                if v.get("read_on"):
                    vs = f" vs {v['versus_avg']:+.3f}R" if v.get("versus_avg") is not None else ""
                    state += f"  read {v['read_on']}: n={v['read_n']} avg {v['read_avg']:+.3f}R{vs}"
            w(f"  {pr['id']:5} {tag} {pr['item']:5} {pr['cohort']:16} {state}  -> {v['verdict']}")
            remarks(pr, v)
            reads_text(pr, reads, "        ")
        elif pr["kind"] == "go":
            v, reads = _evaluate_go(pr, closed, opn, today)
            bar = (f"PASS needs avg R less {pr['se_mult']:g} entry-week SE above 0 and no market with "
                   f"{pr['market_min_n']}+ entries under {pr['market_floor']:+.2f}R")
            w(f"  {pr['id']:5} {tag} {pr['item']:5} GO line          entries {v['entries']}/{pr['min_n']} "
              f"({v['n']} at their horizon) over {v['weeks']}/{pr['min_weeks']} entry weeks; {bar}; "
              f"final read at {pr['max_n']}  -> {v['verdict']}")
            if v["verdict"] == "NOT PASSED":
                w(f"        the response written down: {pr['action']}")
            for i, rd in enumerate(reads):
                low = "-" if rd["lower"] is None else f"{rd['lower']:+.3f}R"
                se = "-" if rd["se"] is None else f"{rd['se']:.3f}R"
                mk = ", ".join(f"{m} {b['avg']:+.3f}R over {b['n']}" for m, b in rd["by_market"].items()
                               if b["n"])
                w(f"        {'first read' if i == 0 else 'final read'} {rd['day']} at {rd['at']} entries: "
                  f"avg {rd['s']['avg']:+.3f}R, entry-week se {se}, {rd['weeks']} entry weeks, avg less "
                  f"{pr['se_mult']:g} se {low} | {mk}"
                  + (f" | under the market floor: {', '.join(rd['under'])}" if rd["under"] else ""))
        elif pr["kind"] == "shadow":
            v = evaluate_shadow(pr, closed)
            read = ""
            if v.get("read_on"):
                read = "  read " + v["read_on"] + ": " + "; ".join(
                    f"{m} n={b['n']} rules {b['rules_avg'] if b['rules_avg'] is not None else '-'}"
                    f" cut {b['cut_avg'] if b['cut_avg'] is not None else '-'}"
                    for m, b in v["by_market"].items())
            w(f"  {pr['id']:5} {tag} {pr['item']:5} day-14 cut (shadow) n={v['n']}/{v['min_n']}"
              f"{read}  -> {v['verdict']}")
            remarks(pr, v)
        else:
            w(f"  {pr['id']:5} {tag} {pr['item']:9} {pr['kind']}, off the book: {OFF_BOOK_READS[pr['id']]}")
            w(f"        the response written down: {pr['action']}")
    proj = projected_closes(opn)
    if proj:
        w("  what-if, hc4-1 (open rows close at today's marks, booked + open, on their "
          "time-stop day):")
        for pr in PREREG:
            if pr["kind"] == "live" and cycle_of(pr) == HC41["tag"]:
                v, reads = _evaluate(pr, closed + proj)
                read = (f"read {v['read_on']}: n={v['read_n']} avg {v['read_avg']:+.3f}R"
                        if v.get("read_on") else f"n={v['n']}/{v['min_n']}")
                w(f"    {pr['id']} {read} -> {v['verdict']}")
                reads_text(pr, reads, "      ")
    else:
        w("  what-if, hc4-1: nothing left to project, no open row is short of TP1")

    w("")
    w("## Live book by market / cell / level (all cycles)")
    for label, key in (("market", lambda r: r.get("market")), ("cell", cell),
                       ("level", lambda r: r.get("level_tf"))):
        g, go = group(closed, key), group(opn, key)
        for k in sorted(set(g) | set(go), key=str):
            both = spread(closes_plus_open(g.get(k, []), go.get(k, [])), book_r)
            w(f"  {label:6} {k or 'none':12} all {fmt(stats(g.get(k, [])))} | rules "
              f"{fmt(stats([r for r in g.get(k, []) if is_rules(r)]))} | closes + open {fig(both)}")

    w("")
    w("## #34 MAE: closes that were ever -0.5R or worse")
    m = mae_report(closed, opn)
    w(f"  closed {m['closed']}, won {m['won']}, by exit: {counts(m['by_exit']) or '-'}; "
      f"open {m['open']} (now positive {m['open_now_positive']})")

    w("")
    w("## Stops: how far past the stop they filled (2 Nov list #4)")

    def stop_lines(audit, indent):
        for mk, a in audit.items():
            line = (f"{indent}{mk:7} n={a['n']:<3} avg exit {r_text(a['avg_exit_r'], 3)} | past the stop "
                    f"{r_text(a['slip_total'])} (avg {r_text(a['slip_avg'], 3)})")
            if a["with_bar"]:
                src = f" ({a['stamped']} from the row's own stop_bar stamp)" if a["stamped"] else ""
                line += (f" | {a['with_bar']} with the day's bar{src}: gap {r_text(a['gap_total'])}, "
                         f"scan lag {r_text(a['lag_total'])} (what a resting stop would save)")
            else:
                line += (" | no bar for the exit day: no stop_bar stamp on the row and no archived bar "
                         "(the archive is ASX only)")
            w(line)
    stop_lines(stop_audit(root, closed), "  ")
    trailed = stop_audit(root, closed, TRAIL_EXITS)
    if trailed:
        w("  the trailed stop after TP1 (trail and target exits; past the stop as it stood at the "
          "exit, per unit still held):")
        stop_lines(trailed, "    ")
    if not any(isinstance(r.get("stop_bar"), dict) for r in closed):
        w("  stop_bar stamps (the exit day's bar on the row, any market): no stamped rows yet")

    w("")
    w("## What-if: cut at -0.5R adverse (2 Nov list #5; report only, before slippage)")
    for label, tag in (("all cycles", None), (HC41["tag"], HC41["tag"]), (HC42["tag"], HC42["tag"])):
        m = mae_cut_whatif(closed, tag=tag)
        w(f"  {label:10} rules n={m['n']:<3} reached -0.5R {m['hit']:<3} (winners among them "
          f"{m['winners_cut']}) | rules {r_text(m['rules_total'])} -> cut {r_text(m['cut_total'])}")
        for mk, b in m["by_market"].items():
            w(f"    {mk:7} n={b['n']:<3} hit {b['hit']:<3} | {r_text(b['rules_total'])} -> "
              f"{r_text(b['cut_total'])}")

    w("")
    today = book_today(opn, closed)
    w(f"## R per slot-month (2 Nov list #6; the replay's pass metric; book day {today})")
    for tag in sorted({r.get("cycle") for r in closed} | {r.get("cycle") for r in opn}, key=str):
        cr = [r for r in closed if r.get("cycle") == tag and is_rules(r)]
        op = [r for r in opn if r.get("cycle") == tag]
        a, b = r_per_slot_month(cr), r_per_slot_month(cr + op, today)
        if not (a["n"] or b["n"]):
            continue
        ra = "-" if a["r_per_slot_month"] is None else f"{a['r_per_slot_month']:+.4f}"
        rb = "-" if b["r_per_slot_month"] is None else f"{b['r_per_slot_month']:+.4f}"
        w(f"  {cycle_name(tag):13} rules closes n={a['n']:<3} {ra} R/slot-month | with "
          f"{len(op)} open at today's marks {rb}")
    h1 = [r for r in closed if r.get("cycle") == HC41["tag"] and is_rules(r)]
    for mk, rows in sorted(group(h1, lambda r: r.get("market")).items(), key=lambda kv: str(kv[0])):
        v = r_per_slot_month(rows)["r_per_slot_month"]
        w(f"    {HC41['tag']} {str(mk):7} n={len(rows):<3} "
          f"{'-' if v is None else f'{v:+.4f}'} R/slot-month")

    def of_cycle(tag):
        return ([r for r in closed if r.get("cycle") == tag], [r for r in opn if r.get("cycle") == tag])

    live = config.VIVEK_BOT_CYCLE_TAG
    tags = cycles_in(closed, opn)
    tags_live = tags + ([live] if live and live not in tags else [])

    def tag_name(tag):
        return cycle_name(tag) + (" (live)" if tag and tag == live else "")
    few = config.VIVEK_PACK_MIN_N

    w("")
    w("## Scoreboard: book R / resting-stop R / R net of ASSUMED fees (rules closes + open rows; "
      "report only)")
    w(f"  the fee is an ASSUMED minimum per fill and UNVERIFIED, no broker is chosen: "
      f"{', '.join(f'{mk} {fee_words(mk)}' for mk in MARKETS)}; an open row is a mark, not a result, "
      f"and has not paid its closing fill")
    for tag in tags_live:
        c, o = of_cycle(tag)
        rows = closes_plus_open(c, o)
        if not rows:
            w(f"  {tag_name(tag)}: no rows yet")
            continue
        for mk in ("all",) + MARKETS:
            rs = rows if mk == "all" else [r for r in rows if r.get("market") == mk]
            if rs:
                w(f"  {tag_name(tag):20} {mk:7} {scoreboard_text(scoreboard(rs))}")

    w("")
    w("## Each cycle three ways: total R, dollars as sized, dollars at equal risk (#51; report only)")
    eq = equal_risk()
    w("  as sized = R x the row's own risk_usd, the way the book and the journal count dollars; "
      + (f"equal risk = R x {eq:,.0f} a trade in the market's own currency "
         f"({config.VIVEK_PACK_EQUAL_RISK_PCT:g}% of the {config.VIVEK_BOT_POSITION_NOTIONAL:,} position)"
         if eq is not None else "equal risk: not shown, sizing is not fixed-notional")
      + "; A$ and US$ are never added")
    for tag in tags:
        c, o = of_cycle(tag)
        for label, rows in (("rules closes ", closes_plus_open(c, [])),
                            ("closes + open", closes_plus_open(c, o))):
            if not rows or (label == "closes + open" and not o):
                continue
            t = three_ways(rows)
            line = (f"  {cycle_name(tag):13} {label} n={t['n']:<3} {r_text(t['r']):>8} | as sized "
                    f"{money_text(t['sized']) or '-'}")
            if t["equal"]:
                line += f" | equal risk {money_text(t['equal'])}"
            line += f" | mean risk as sized {money_text(t['mean_risk']) or '-'}"
            if t["other_size"]:
                line += f" | {t['other_size']} held at another size"
            if t["unsized"]:
                line += f" | {t['unsized']} with no usable risk_usd, in the R only"
            w(line)

    w("")
    w("## Entry stamps: mean R by score, by rank and by forming trigger bar (#52, #32; report only)")
    w(f"  rules closes + open rows carrying the stamps (fills since 2026-11-03); a cut under "
      f"n={few} is too few to read; rank = the fill's place among its run's slot seekers")
    quality = [(tag, entry_quality(closes_plus_open(*of_cycle(tag)))) for tag in tags_live]
    for tag, q in quality:
        if not q["stamped"]:
            if tag and tag == live:
                w(f"  {tag_name(tag)}: no stamped rows yet")
            continue
        w(f"  {tag_name(tag)}: {plural(q['stamped'], 'stamped row')}")
        for score, sp in q["score"]:
            w(f"    score {score:<12g} {fig(sp, few)}")
        for third, sp in q["rank"]:
            if sp["n"]:
                w(f"    rank  {third + ' third':12} {fig(sp, few)}")
        if q["ranked"]:
            w(f"    first of its run (rank 1): {q['rank1']} of {q['ranked']} ranked fills")
        for name, forming, done in q["forming"]:
            w(f"    {name:12} trigger bar still forming {fig(forming, few)} | completed {fig(done, few)}")

    w("")
    w("## R net of an ASSUMED broker minimum fee (#7; UNVERIFIED, no broker is chosen; report only)")
    bps = config.VIVEK_COMMISSION_BPS
    assumed = ", ".join(f"{mk} {fee_words(mk)}" for mk in MARKETS)
    charged = ", ".join(f"{mk} {bps.get(mk, bps['default']):g} bps" for mk in MARKETS)
    w(f"  assumed minimum per fill: {assumed}. The book already charges a commission on each "
      f"fill's value ({charged}), so only the shortfall under the minimum comes off, per fill "
      f"(the entry and each exit leg); an open row's closing fill is still to come")
    for mk in MARKETS:
        if not min_fee(mk):
            continue
        mc = [r for r in closed if r.get("market") == mk]
        mo = [r for r in opn if r.get("market") == mk]
        cuts = [("all cycles", mc, mo)] + [
            (cycle_name(tag), [r for r in mc if r.get("cycle") == tag],
             [r for r in mo if r.get("cycle") == tag]) for tag in tags]
        for name, c, o in cuts:
            rules = closes_plus_open(c, [])
            if rules:
                w(f"  {mk:7} {name:13} rules closes  {fee_text(fee_report(rules))}")
            if o:
                w(f"  {mk:7} {name:13} closes + open {fee_text(fee_report(closes_plus_open(c, o)))}")

    w("")
    w("## Whole shares and ASSUMED exchange ticks (#8; UNVERIFIED; read from each row, nothing "
      "is stamped)")
    w(f"  assumed ticks: {'; '.join(f'{mk} {tick_words(mk)}' for mk in MARKETS)}. The paper book "
      f"buys fractional units at any price; a real order is whole units at a tick")
    coarse_r = config.VIVEK_PACK_COARSE_TICK_R
    for mk in MARKETS:
        sh = shape_report([r for r in closed + opn if r.get("market") == mk])
        if not sh:
            continue
        # whole units are read at today's size only (shape_report says why)
        size = f"today's {config.VIVEK_BOT_POSITION_NOTIONAL:,}"
        if not sh["sized"]:
            whole = (f"whole units: no row is held at {size} ({plural(sh['other_size'], 'row')} at "
                     f"another size, not read for them)")
        else:
            whole = f"fractional units {sh['fractional']}"
            if sh["other_size"]:
                whole += (f" of the {sh['sized']} held at {size} ({plural(sh['other_size'], 'row')} at "
                          f"another size left out of the whole-unit figures)")
            whole += (f" | whole units keep {100 * sh['kept_avg']:.1f}% of the position on average, "
                      f"{100 * sh['kept_min']:.1f}% at the least | buy no whole unit: "
                      f"{', '.join(sh['zero']) or 'none'}")
        w(f"  {mk:7} n={sh['n']:<3} {whole}"
          + (f" | {plural(sh['skipped'], 'row')} cannot be read" if sh["skipped"] else ""))
        names = ", ".join(f"{sym} {r_text(v)[1:]}" for v, sym in sh["coarse"][:8])
        more = f" and {len(sh['coarse']) - 8} more" if len(sh["coarse"]) > 8 else ""
        w(f"          one tick at the entry is {sh['tick_med']:.3f}R at the median, "
          f"{sh['tick_max']:.3f}R at the most; {coarse_r:g}R or more on {plural(len(sh['coarse']), 'row')}"
          + (f" ({names}{more})" if names else ""))
        (sa, sm), (ta, tm) = sh["stop"], sh["tp1"]
        if sa is not None and ta is not None:
            w(f"          the original stop rounded down a tick sits {sa:.3f}R further away on average "
              f"({sm:.3f}R at the most); TP1 rounded down a tick {ta:.3f}R nearer ({tm:.3f}R at the most)")

    w("")
    window = config.VIVEK_BOT_REENTRY_COOLDOWN_DAYS
    w(f"## Re-entries: the same symbol bought again within {window} days of its close (#47; "
      f"report only)")
    w(f"  the {window}-day re-entry cooldown follows a stop-out before TP1 only: after a time "
      f"stop, a trailed stop or a hand close the bot may buy the name again at once")
    pairs = reentries(closed, opn)
    if not pairs:
        w("  none in the book")
    for word, v in reentry_summary(pairs).items():
        second = fig(v["second"])
        if v["second_open"]:
            second += f", {v['second_open']} of them still open at the mark"
        if v["second_hand"]:
            second += f"; {v['second_hand']} more closed by hand, left out"
        w(f"  {'after a ' + word + ' close':19} n={v['n']:<3} ({v['within_a_day']} within a day) | "
          f"the first trades {fig(v['first'])} | bought again: {second}")
    for pair in pairs:
        a, b = pair["first"], pair["second"]
        w(f"    {b.get('entry_date')} {str(b.get('market')):6} {str(b.get('symbol')):6} "
          f"{exit_word(a)} {r_text(r_of(a))}, bought again {gap_words(pair['gap'])} "
          f"({b.get('cycle') or 'before cycles'}, {cell(b)}): {result_words(b)}")

    w("")
    w("## Fill and close stamps (report only: read when a row carries them, written from new "
      "fills and closes on)")
    w("  resting stop (the first daily bar after the fill bar whose low reached the original "
      "stop: filled at the stop, or at that bar's open when it gapped through; rows closed "
      "before TP1):")
    rest = resting_stop_report(closed)
    if not rest:
        w("    no stamped rows yet")
    for mk, v in rest.items():
        parts = [f"    {mk:7} n={v['n']:<3} stamped closes: a resting stop was reached on {v['hit']}"]
        if v["both"]["n"]:
            parts.append(f"the book stopped {v['both']['n']} of them too, at avg "
                         f"{r_text(v['both']['book'], 3)} against {r_text(v['both']['rest'], 3)} resting")
        if v["missed"]["n"]:
            parts.append(f"the book carried on with {v['missed']['n']} (they closed at avg "
                         f"{r_text(v['missed']['book'], 3)}; resting {r_text(v['missed']['rest'], 3)})")
        parts.append(f"all {v['n']}: book {r_text(v['book_total'])}, resting stop "
                     f"{r_text(v['rest_total'])}")
        if v["unreadable"]:
            parts.append(f"{plural(v['unreadable'], 'stamp')} cannot be read")
        if v["bare"]:
            parts.append(f"{v['bare']} more closed before TP1 with no stamp (their bars cannot say "
                         f"whether the order filled earlier): left out, so touches are undercounted")
        w(" | ".join(parts))
    w("  fill bar (the paper fill against that day's open; a fill booked after the bell against "
      "the next session's open; in R of the row's own risk):")
    bars = fill_bar_report(closed + opn)
    if not bars:
        w("    no stamped rows yet")
    for mk, v in bars.items():
        line = f"    {mk:7} fill less the day's open {fig(v['vs_open'])} | booked after the bell {v['bell']}"
        if v["bell"]:
            line += (f"; the next session's open less the fill {fig(v['vs_next'])}, of which at or "
                     f"under the stop {v['under_stop']}, at or past TP1 {v['past_tp1']}")
            if v["waiting"]:
                line += f"; {v['waiting']} with no next open stamped yet"
        w(line)
    w(f"  level window (the bars in the average the level was read from at the fill; a full "
      f"window is {config.VIVEK_SMA}):")
    lw = level_window_report(closes_plus_open(closed, opn))
    if not lw["n"]:
        w("    no stamped rows yet")
    else:
        w(f"    rules closes + open, a full window {fig(lw['full'], few)} | fewer bars "
          f"{fig(lw['short'], few)}")

    w("")
    w("## Where the stop is filled (report only, one read: the resting-order R less the R booked; "
      "the decision doc, 29 Dec 2026)")
    for ln in stop_fill_lines(stop_fill_read(closed, asked)):
        w(ln)

    w("")
    w("## #35 review flags")
    rv = review_report(closed, opn)
    for side in ("closed", "open"):
        for k, v in sorted(rv[side].items()):
            w(f"  {side:6} {k:8} {fmt(v)}  risk {money_text(v['risk'])}  P&L {money_text(v['pnl'])}")

    w("")
    w("## #32 time-stop exits")
    t = [r for r in closed if str(r.get("exit_reason")) == "time"]
    w(f"  {fmt(stats(t))}")
    for mk, rows in sorted(group(t, lambda r: r["market"]).items()):
        w(f"  {mk:6} {fmt(stats(rows))}")
    after = [(r, a) for r, a in ((r, archive_after(root, r)) for r in t) if a and a["last_r"] is not None]
    if after:
        got = Counter(a["first"][0] if a["first"] else None for _, a in after)
        w(f"  up to 28 sessions after the exit, for the {len(after)} the ASX archive can follow: "
          f"{got['tp1']} touched TP1 first, {got['orig_stop']} the original stop, {got[None]} neither")
    for r, a in after:
        w(f"  {r['market']:6} {r['symbol']:6} {r.get('exit_date')} {r_text(r_of(r))} | {after_text(a)}")

    w("")
    w("## #33 P12 readout")
    p = p12_readout(closed)
    w(f"  rules closes {p['rules_closes']}; MFE >= 1R: {p['mfe_ge_1r']}, of which exited "
      f"<= +0.2R: {', '.join(p['mfe_ge_1r_exit_le_0p2r']) or 'none'}")
    if p["tp1_hits"]:
        w(f"  TP1 hit: {p['tp1_hits']} ({', '.join(p['tp1_symbols'])}), avg MFE "
          f"{r_text(p['tp1_avg_mfe'])}, avg realised {r_text(p['tp1_avg_r'])}")
    for r in [r for r in closed if is_rules(r) and r.get("tp1_hit")]:
        a = archive_after(root, r)
        if a and a["last_r"] is not None:
            w(f"  after the runner's exit {r['symbol']}: {after_text(a)}")

    w("")
    w("## Backtest replica of hc4-1 (vivek_backtest_longonly.json, no time stop)")
    b = backtest_replica(root)
    if b:
        w(f"  all {fmt(b['all'])}")
        for part in ("by_market", "by_grade", "by_cell", "by_level", "stocks_by_grade", "stocks_by_cell"):
            for k, v in sorted(b[part].items()):
                w(f"  {part:15} {k:12} {fmt(v)}")
        w(f"  MAE <= -0.5R: {b['deep_mae']}, still won {b['deep_mae_won']}; those winners held "
          f"median {b['deep_won_hold_median_days']} days, {b['deep_won_held_over_28d']} over 28 days")

    w("")
    w("## #36 High conviction vs other A+ longs (rosters since 2026-09-21)")
    for hz, v in hc_checkpoint(root).items():
        w(aer.fmt(v["hc"], f"  {hz:>2} sessions  high conviction"))
        w(aer.fmt(v["other"], f"  {hz:>2} sessions  other A+ longs "))
    # not the edge report's "plain A+", which leaves out names aligned that day
    w("## #1 A+ long rosters (aligned names included), 20 sessions, by market")
    for k, v in roster_market_20(root).items():
        w(aer.fmt(v, f"  {k:6}"))

    w("")
    w("## #30 ASX ledger stamps vs the completed-bar archive (differ = > 0.5pp)")
    for name, c in stamp_check(root).items():
        w(f"  {name:28} bars before {BAR_FINAL_FIX}: {c['early_differ']} of {c['early']} differ; "
          f"since: {c['late_differ']} of {c['late']}; no bar to check {c['uncheckable']}, "
          f"no archive {c['no_archive']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
