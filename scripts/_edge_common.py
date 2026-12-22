"""What the edge-ledger scripts share (alert_returns.py, edge_rosters.py,
alert_edge_report.py): the weekend roll, the sector lookup and the reader of
the roster's monthly shards.

STDLIB ONLY: decision_pack.py runs with no `pip install` and imports
alert_edge_report.py, which imports this. Nothing here may import
alert_returns.py, which reaches numpy and yfinance.
"""

from __future__ import annotations

import csv
import datetime as dt
import glob
import json
import os

from scanner import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def session_market(market) -> bool:
    """A market with a session (config.VIVEK_JOURNAL_SESSION), i.e. one that
    is shut at the weekend. Crypto and unknown markets trade every day."""
    return config.VIVEK_JOURNAL_SESSION.get(market) is not None


def base_day_for(day, market):
    """The session whose close is an alert's base. A Saturday/Sunday alert on
    a stock market (the nightly PhaseMap -> confluence pass) rolls FORWARD to
    Monday - the bar stamp() always measured it from - so it files as the one
    row it is, not a weekend copy of Monday's (REFINE200 #140)."""
    if not session_market(market):
        return day
    try:
        d = dt.date.fromisoformat(str(day)[:10])
    except ValueError:
        return day
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d.isoformat()


def load_sectors() -> dict:
    """(market, sym) -> sector, from the ASX universe (full GICS coverage) and
    the NASDAQ sector cache. Day-independent, so safe to backfill any entry."""
    sec = {}
    try:
        with open(os.path.join(ROOT, "data_universe", "asx_tickers.csv"), encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("symbol") and (r.get("sector") or "").strip():
                    sec[("asx", r["symbol"])] = r["sector"].strip()
    except OSError:
        pass
    try:
        with open(os.path.join(ROOT, "data", "sector_map.json"), encoding="utf-8") as fh:
            for k, v in json.load(fh).items():
                mkt, sym = k.split(":", 1)
                s = (v.get("sector") or "").strip()
                if s:
                    sec.setdefault((mkt, sym), s)
    except (OSError, ValueError):
        pass
    return sec


def read_shards(path: str) -> tuple[list, list]:
    """(rows, bad) from the monthly shards of the ledger at `path`, i.e. every
    <path without .json>/<YYYY-MM>.json, oldest month first. `bad` is
    [(shard path, error name)]: a report names it and reads on, a writer must
    refuse."""
    rows, bad = [], []
    for sp in sorted(glob.glob(os.path.join(os.path.splitext(path)[0], "*.json"))):
        try:
            with open(sp, encoding="utf-8") as fh:
                got = json.load(fh)["entries"]
            if not isinstance(got, list):
                raise ValueError("entries is not a list")
        except (OSError, ValueError, KeyError, TypeError) as e:
            bad.append((sp, e.__class__.__name__))
            continue
        rows.extend(got)
    return rows, bad
