#!/usr/bin/env python3
"""Headline edge numbers as a small committed artefact (batch-100 WS-J) ->
public/data/edge_summary.json.

alert_edge_report.py is pinned READ-ONLY (a report that can write invites a
report that overwrites), so the machine-readable summary lives here: import
the report's own stat functions - never re-type the math - and publish the
dedup headline per horizon for the aligned cohort and the roster baseline,
split by side. A future surface can render it; today it makes the edge
numbers diffable day over day in git.

REFINE200 (2026-10-14), schema 2 - every key schema 1 had is still there:
  * `by_market` (#29, #38): the aligned and baseline blocks per market beside
    the pooled ones, each stat with its n (crypto's ~50 rows read as thin);
  * `excess` + `bench_n` per horizon (#28): signed (move - market benchmark)
    over the rows that carry a benchmark (stamped since 2026-10-14), and how
    many do;
  * `exclusions`: rows clean() kept out of every statistic (weekend
    duplicates of one base bar, legacy wrong-token crypto rows), counted;
  * `sectors` (#40): the 5-session dedup cohorts by GICS sector, labels
    folded for analysis only (config.EDGE_SECTOR_ALIASES).

2026-12-22, schema 3 - every key schema 2 had is still there, untouched:
  * `bot_setups`: the roster's A+ longs that sat in one of the bot's live
    cells on a level its gate allows (the report's bot_setups(): the tables
    are read from config, the facts off the roster row), pooled (`in_cell`),
    per cell (`by_cell`), per market (`by_market`) and beside the other A+
    longs that can tell (`other`: products too, in a cell or not). `rows` says
    how many rows can tell their cell and since when: before rows carried
    their plans, none can;
  * `weekly`: the aligned longs, the baseline A+ longs and the bot setups
    cut by ISO week - the same rows as the headline blocks, so
    weekly.baseline_aplus_long[h].long equals baseline_aplus[h].long - with
    one row per week under `by_week` (floats rounded to 6 places);
  * every stat in both blocks also carries `se_week` and `weeks`: the SE of
    the same mean with ISO weeks, not rows, as the independent draws.
Both blocks are shaped like the older ones ({horizon: {"long": ...,
"bench_n": ..., "excess": {"long": ...}}}), so one accessor reads either.

Prints EDGE_SUMMARY_UNCHANGED when the content (minus generated_at) matches
the committed file. ASCII prints; atomic write via scanner.output.write_json.
"""
import datetime as dt
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scanner import output                                          # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "alert_edge_report", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "alert_edge_report.py"))
aer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aer)

OUT = os.path.join(ROOT, "public", "data", "edge_summary.json")


def _clean(stats: dict) -> dict:
    """cohort_stats() output with NaN SE nulled - the payload must stay
    strictly finite (a bare NaN token kills response.json())."""
    out = {}
    for k, v in stats.items():
        out[k] = None if isinstance(v, float) and v != v else v
    return out


def cohort_block(entries, horizons) -> dict:
    block = {}
    for h in horizons:
        rows = [e for e in entries if (e.get("fwd") or {}).get(h) is not None]
        first = aer.dedup_first(rows)
        sg = [aer.signed(e["fwd"][h], e["side"]) for e in first]
        ex = {s: [aer.excess(e, h) for e in first if s in ("dedup", e["side"])]
              for s in ("dedup", "long", "short")}
        block[h] = {
            "dedup": _clean(aer.cohort_stats(sg)),
            "long": _clean(aer.cohort_stats(
                [aer.signed(e["fwd"][h], e["side"]) for e in first if e["side"] == "long"])),
            "short": _clean(aer.cohort_stats(
                [aer.signed(e["fwd"][h], e["side"]) for e in first if e["side"] == "short"])),
            "bench_n": sum(1 for v in ex["dedup"] if v is not None),
            "excess": {s: _clean(aer.cohort_stats(v)) for s, v in ex.items()},
        }
    return block


def sector_block(entries, h="5") -> dict:
    """{GICS sector: dedup stats} at one horizon (labels folded, analysis only)."""
    sectors = aer.load_sectors()
    first = aer.dedup_first([e for e in entries if (e.get("fwd") or {}).get(h) is not None])
    by: dict = {}
    for e in first:
        by.setdefault(aer.sector_of(e, sectors), []).append(aer.signed(e["fwd"][h], e["side"]))
    return {k: _clean(aer.cohort_stats(v)) for k, v in sorted(by.items())}


def _r6(v):
    """A per-week figure rounded for the file (None stays None)."""
    return None if v is None else round(v, 6)


def long_block(rows, by_week: bool = False) -> dict:
    """One long cohort per horizon, shaped like cohort_block ({"long": ...,
    "bench_n": ..., "excess": {"long": ...}}) so one accessor reads both.
    Each stat is the report's week_stats(): its cohort_stats() plus `se_week`
    and `weeks`. With by_week, one row per ISO week of the same rows."""
    block = {}
    for h in aer.HORIZONS:
        cut = aer.weekly(rows, h)
        block[h] = {"long": _clean(cut["all"]), "bench_n": cut["excess"]["n"],
                    "excess": {"long": _clean(cut["excess"])}}
        if by_week:
            block[h]["by_week"] = [
                {"week": wk, "n": s["n"], "mean": _r6(s.get("mean")), "win": _r6(s.get("win")),
                 "bench_n": x["n"], "excess": _r6(x.get("mean"))}
                for wk, s, x in cut["by_week"]]
    return block


def bot_setups_block(rosters) -> dict:
    """The bot's own setups among the roster's A+ longs (aer.bot_setups()),
    with what the cut can and cannot see said beside the numbers."""
    setups = aer.bot_setups(rosters)
    in_rows = [e for rows in setups["in"].values() for e in rows]
    told = in_rows + setups["other"]
    return {
        "cycle": aer.config.VIVEK_BOT_CYCLE_TAG or None,
        "cells": aer.bot_cell_names(),
        "levels": list(aer.bot_levels()),
        "rows": {"can_tell": len(told), "cannot_tell": len(setups["blind"]),
                 "since": min((str(e.get("base_day")) for e in told), default=None)},
        "in_cell": long_block(in_rows),
        "by_cell": {cell: long_block(rows) for cell, rows in setups["in"].items()},
        "by_market": {m: long_block([e for e in in_rows if e["market"] == m]) for m in aer.MARKETS},
        "other": long_block(setups["other"]),
    }


def build() -> dict:
    with open(aer.LEDGER, encoding="utf-8") as fh:
        aligned = json.load(fh)["entries"]
    rosters = aer.load_rosters()
    prices = aer.crypto_prices()
    aligned, ex_aligned = aer.clean(aligned, prices)
    rosters, ex_rosters = aer.clean(rosters, prices)
    aligned_days = {(e["market"], e["base_day"], e["ticker"]) for e in aligned}
    baseline = [e for e in rosters
                if (e["market"], e["base_day"], e["ticker"]) not in aligned_days]
    return {
        "schema_version": 3,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "note": ("Signed 5/10/20-session forward returns, deduped to first "
                 "alignment per name+side. aligned = multi-lens ledger; "
                 "baseline = plain grade_raw A+ rosters minus that day's "
                 "aligned names. Same plumbing both sides. excess = signed "
                 "(move - market benchmark) over the bench_n rows that carry "
                 "one (stamped since 2026-10-14). exclusions = rows kept out "
                 "of every statistic, counted. bot_setups = the roster's A+ "
                 "longs in one of the bot's live cells on a level its gate "
                 "allows (the tables as they stand now, on every row), over "
                 "the rows that carry their level and armed plans "
                 "(rows.can_tell): the setup at the session's closing scan, "
                 "not the bot's trade. other = every other A+ long that can "
                 "tell, all products among them. weekly = the long "
                 "cohorts by ISO week of the first sighting. se_week = the "
                 "SE of the same mean with weeks, not rows, as the draws."),
        "exclusions": {"aligned": ex_aligned, "baseline_aplus": ex_rosters},
        "aligned": cohort_block(aligned, aer.HORIZONS),
        "baseline_aplus": cohort_block(baseline, aer.HORIZONS),
        "by_market": {m: {"aligned": cohort_block([e for e in aligned if e["market"] == m], aer.HORIZONS),
                          "baseline_aplus": cohort_block([e for e in baseline if e["market"] == m],
                                                         aer.HORIZONS)}
                      for m in aer.MARKETS},
        "sectors": {"horizon": "5", "aligned": sector_block(aligned),
                    "baseline_aplus": sector_block(baseline)},
        "bot_setups": bot_setups_block(rosters),
        "weekly": {name: long_block(rows, by_week=True)
                   for name, rows in aer.long_cohorts(aligned, rosters).items()},
    }


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    payload = build()
    n5 = ((payload["aligned"].get("5") or {}).get("dedup") or {}).get("n", 0)
    b5 = ((payload["baseline_aplus"].get("5") or {}).get("dedup") or {}).get("n", 0)
    print(f"edge summary: aligned 5s dedup n={n5}, baseline n={b5}; excluded {payload['exclusions']}")
    try:
        with open(OUT, encoding="utf-8") as fh:
            prev = json.load(fh)
        strip = lambda d: {k: v for k, v in d.items() if k != "generated_at"}  # noqa: E731
        if strip(prev) == strip(payload):
            print("EDGE_SUMMARY_UNCHANGED")
            return 0
    except (OSError, ValueError):
        pass
    if "--dry-run" in argv:
        print("dry run - not writing")
        return 0
    output.write_json(OUT, payload, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
