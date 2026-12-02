"""Decision-pack ablation: the owner's unconfounded 4-row test of the 2026-12-02 pack.

hc4-3 candidate tooling (audit 2026-12-02, item 7). READ-ONLY: nothing here
writes outside ``--out`` / ``--json`` (and, with ``--source fetch``, a
temporary directory it deletes). ``--source archive`` (the default for ASX)
reads only committed bars; ``--source fetch`` prices the live universe through
``vivek_parity.load_market_series`` -> ``data.fetch`` (the CI path, and the
only one for NASDAQ: no NASDAQ history is committed).

Every behaviour change of the 2026-12-02 audit sits behind its own boolean in
scanner/config.py (the "Audit 2026-12-02" blocks). The ablation runs the SAME
engine paths over the SAME bars with the flags set per spawned process:

  Row 0  reference only: every audit flag OFF (today's main), close-only ruler.
  Row 1  honest baseline: VIVEK_BOT_INTRABAR_MARKS + INDICATOR_TV_SEED ON,
         VIVEK_BREAK_FRESH_PIVOT and VIVEK_HTF_COMPLETED_BINS OFF.
  Row 2  Row 1 + VIVEK_BREAK_FRESH_PIVOT.
  Row 3  Row 1 + VIVEK_HTF_COMPLETED_BINS.
  Row 4  Row 1 + both (the full pack).
  Rows 1-4 also hold VIVEK_FORMING_UNTIL_BAR_FINAL and VIVEK_BOT_HOLIDAY_GATE
  ON; neither can act on completed daily bars (no forming bar, no bar on a
  closed day), so they cannot move a number here.

THE YARDSTICK (the correction to the first diff report): that report's trades
section ran ``vivek_parity.run_book`` in BOTH arms, i.e. the replay's own OHLC
stop-first ``_mark_bar`` -- VIVEK_BOT_INTRABAR_MARKS only changes the LIVE
bot, so the owner's "close-only vs intrabar" difference was never in that row.
Here the book takes its EXITS from the live bot's own mark functions at daily
resolution (``run_book``'s ``trade_runner`` hook; selection, caps, cooldown,
one-per-company and slot release are run_book's own):

  * Row 0: ``vivek_journal._mark`` on each daily close (close-only).
  * Rows 1-4: ``init_ohlc_seen`` at the fill, ``_mark_intrabar`` on each daily
    bar (open first, stop before target on a tie, a gap fills at the open,
    a moved stop from the next date), then the close mark against
    ``bar_start_stop`` and vivek_run's ``_reset_seen_after_close_move``.
  * All rows: the live 28-calendar-day pre-TP1 time stop at the close
    (vivek_run ``_close_time_stop``); a trade still open when the data ends
    is closed at the last close (``_force_close``) and flagged ``eod_forced``:
    its R is a mark, and a runner past TP1 carries the label ``trail``, so
    the report counts these on their own line.
Fills are the replay's: the next open after the signal bar. The fill bar is
handled by config.VIVEK_BOT_INTRABAR_ENTRY_BAR ("whole_bar": its low is
tested against the stop; "post_fill": it counts as seen); Rows 1 and 4 are run
under both. The replay's own OHLC model is reported beside every row as a
reference table only.

Phase 1 (the engine on every candidate bar, nearly all the runtime) runs ONCE
per distinct signal configuration, in its own spawned pool; the books of every
row sharing it run in that pool afterwards.

Usage:
  python scripts/decision_pack_diff.py [--market asx|nasdaq] [--source archive|fetch]
         [--period 5y] [--limit 0] [--rows 0,1,2,3,4] [--workers N]
         [--out docs/DECISION_PACK_DIFF.md] [--json raw.json] [--archive DIR]
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import sys
import tempfile
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

AUDIT_TAG = "2026-12-02"
# The flags this tool was built against (discovery below must find each; a
# later flag in an audit block is picked up automatically).
KNOWN_FLAGS = ("INDICATOR_TV_SEED", "VIVEK_BREAK_FRESH_PIVOT", "VIVEK_HTF_COMPLETED_BINS",
               "VIVEK_BOT_INTRABAR_MARKS", "VIVEK_FORMING_UNTIL_BAR_FINAL",
               "VIVEK_BOT_HOLIDAY_GATE")
# Flags that cannot act on a completed daily bar (said in the report).
DAILY_INERT_FLAGS = ("VIVEK_FORMING_UNTIL_BAR_FINAL", "VIVEK_BOT_HOLIDAY_GATE")
# Flags that only change how a held trade is MARKED (never phase 1's signals).
BOOK_ONLY_FLAGS = ("VIVEK_BOT_INTRABAR_MARKS",)
_BASE_ON = ("VIVEK_BOT_INTRABAR_MARKS", "INDICATOR_TV_SEED") + DAILY_INERT_FLAGS
ROW_DEFS = {
    0: {"label": "legacy, every flag off (reference only)", "on": (), "ruler": "close_only"},
    1: {"label": "honest baseline", "on": _BASE_ON, "ruler": "intrabar"},
    2: {"label": "Row 1 + fresh pivot", "on": _BASE_ON + ("VIVEK_BREAK_FRESH_PIVOT",),
        "ruler": "intrabar"},
    3: {"label": "Row 1 + completed HTF bins", "on": _BASE_ON + ("VIVEK_HTF_COMPLETED_BINS",),
        "ruler": "intrabar"},
    4: {"label": "full pack (Row 1 + both)",
        "on": _BASE_ON + ("VIVEK_BREAK_FRESH_PIVOT", "VIVEK_HTF_COMPLETED_BINS"),
        "ruler": "intrabar"},
}
ALL_ROWS = tuple(ROW_DEFS)
ENTRY_BAR_ROWS = (1, 4)                  # run under both fill-bar settings
ENTRY_BARS = ("whole_bar", "post_fill")
BOOT_DRAWS = 2000
BOOT_SEED = 20261202
# "Materially changes" for the entry-bar comparison (stated in the report):
# the mean moves by at least this many R, or the rough 90% band excludes 0.
MATERIAL_R = 0.05
CELLS = (("1W", "reclaim"), ("1W", "break"), ("3D", "reclaim"), ("1D", "break"))
WARMUP_SPAN = 50          # warm-up window: bars N..N+50 from the series start
MATURE_FROM = 300         # mature window: bars >= 300
# MARKET_HOLIDAYS covers full-day closures from this date (config's comment).
HOLIDAY_TABLE_FROM = "2026-09-01"
# Fixed-date closures in every year (a sanity count over the whole sample).
FIXED_CLOSURES = ("12-25", "12-26", "01-01")
MARKETS = ("asx", "nasdaq")


# ── flags ─────────────────────────────────────────────────────────────────────

_FLAG_RE = re.compile(r"^([A-Z][A-Z0-9_]*)\s*=\s*(True|False)\s*(#.*)?$")


def discover_flags(config_path: pathlib.Path | None = None) -> list[str]:
    """Every boolean in scanner/config.py whose comment block (the contiguous
    comment lines right above it) names the audit date -- the audit flags.
    Read from the SOURCE so a flag's current value never decides membership."""
    path = config_path or (ROOT / "scanner" / "config.py")
    lines = path.read_text(encoding="utf-8").splitlines()
    out = []
    for i, line in enumerate(lines):
        m = _FLAG_RE.match(line)
        if not m:
            continue
        k, block = i - 1, []
        while k >= 0 and lines[k].lstrip().startswith("#"):
            block.append(lines[k])
            k -= 1
        if any(AUDIT_TAG in b for b in block) and m.group(1) not in out:
            out.append(m.group(1))
    return out


def arm_flags(value: bool, flags: list[str] | None = None) -> dict[str, bool]:
    return {f: bool(value) for f in (flags or discover_flags())}


def row_flags(row: int, flags: list[str] | None = None) -> dict[str, bool]:
    """The flag set of an ablation row. Row 0 = every audit flag OFF. Rows 1-4
    = ROW_DEFS' list ON, every other KNOWN flag OFF, and any audit flag added
    after this tool (not in KNOWN_FLAGS) ON in every row 1-4 -- held fixed, so
    it can never confound the four-row comparison (the report lists it)."""
    if row not in ROW_DEFS:
        raise ValueError(f"unknown row {row}")
    flags = list(flags or discover_flags())
    for f in KNOWN_FLAGS:
        if f not in flags:
            flags.append(f)
    on = set(ROW_DEFS[row]["on"])
    return {f: (False if row == 0 else (f in on if f in KNOWN_FLAGS else True)) for f in flags}


def signal_key(flags: dict[str, bool]) -> tuple:
    """Rows with the same key share ONE phase-1 pass (only book flags differ)."""
    return tuple(sorted((k, bool(v)) for k, v in flags.items() if k not in BOOK_ONLY_FLAGS))


def set_flags(flags: dict[str, bool]) -> None:
    """Assign the flags on scanner.config (the engine reads them at call time)."""
    from scanner import config
    for k, v in flags.items():
        setattr(config, k, bool(v))


@contextlib.contextmanager
def flags_set(flags: dict[str, bool]):
    """In-process arm (workers <= 1, and the tests): set, then restore."""
    from scanner import config
    old = {k: getattr(config, k) for k in flags if hasattr(config, k)}
    missing = [k for k in flags if not hasattr(config, k)]
    set_flags(flags)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(config, k, v)
        for k in missing:
            delattr(config, k)


def default_entry_bar() -> str:
    """config.VIVEK_BOT_INTRABAR_ENTRY_BAR, validated (ValueError on a value
    outside config.VIVEK_BOT_INTRABAR_ENTRY_BARS)."""
    from scanner import config
    return config.intrabar_entry_bar()


# ── data ──────────────────────────────────────────────────────────────────────

def _hash_key(symbol: str) -> str:
    return hashlib.sha1(symbol.encode("utf-8")).hexdigest()


def load_frame(path: str | pathlib.Path):
    """An archive file (or a frame this run fetched and pickled into its own
    temporary directory) as the engine's daily frame (DatetimeIndex, OHLCV,
    float64)."""
    import pandas as pd
    path = pathlib.Path(path)
    if path.suffix == ".pkl":
        f = pd.read_pickle(path)
        return f[["Open", "High", "Low", "Close", "Volume"]].astype("float64")
    d = json.loads(path.read_text(encoding="utf-8"))
    f = pd.DataFrame(d.get("bars") or [], columns=["Date", "Open", "High", "Low", "Close", "Volume"])
    f.index = pd.to_datetime(f.pop("Date"))
    f.index.name = None
    return f.astype("float64")


def select_sample(archive: pathlib.Path, limit: int | None,
                  universe: dict | None = None, market: str = "asx") -> tuple[list[dict], dict]:
    """The deterministic sample: archive names, splice_suspect files, funds and
    names outside the live universe skipped (counted), sorted by sha1(symbol),
    the first ``limit``.

    Off-universe names (ETFs such as A200/EX20/VAP) are never scanned live, and
    with no universe name the bot's fund matcher only sees the bare ticker and
    would let them through. ``universe`` None = read
    data/universe_cache/<market>.json; an empty dict (or an unreadable cache)
    disables the universe filter."""
    from scanner.broker.vivek_bot import _is_fund_or_reit
    if universe is None:
        universe = {}
        ucache = ROOT / "data" / "universe_cache" / f"{market}.json"
        try:
            for it in json.loads(ucache.read_text(encoding="utf-8")).get("items") or []:
                universe[str(it.get("symbol") or "").upper()] = it
        except Exception:
            universe = {}
    uni = universe
    files = sorted(archive.glob("*.json"))
    splice = funds = off_universe = 0
    eligible = []
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("splice_suspect"):
            splice += 1
            continue
        sym = str(d.get("symbol") or p.stem).upper()
        if uni and sym not in uni:
            off_universe += 1
            continue
        meta = uni.get(sym) or {}
        name, sector = meta.get("name") or sym, meta.get("sector") or ""
        if _is_fund_or_reit({"name": name, "sector": sector}):
            funds += 1
            continue
        eligible.append({"symbol": sym, "path": str(p), "name": name, "sector": sector,
                         "market": market})
    eligible.sort(key=lambda e: _hash_key(e["symbol"]))
    sample = eligible[:limit] if limit else eligible
    universe_n = sum(1 for u in uni.values()
                     if not _is_fund_or_reit({"name": u.get("name"), "sector": u.get("sector")}))
    return sample, {"source": "archive", "archive_files": len(files),
                    "splice_suspect_skipped": splice, "funds_skipped": funds,
                    "off_universe_skipped": off_universe, "eligible": len(eligible),
                    "sampled": len(sample), "live_universe": universe_n or len(eligible)}


def _safe_name(sym: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(sym)) or "x"


def fetch_sample(market: str, limit: int | None, period: str,
                 workdir: pathlib.Path) -> tuple[list[dict], dict]:
    """--source fetch: the live universe (funds/REITs out) priced through
    ``vivek_parity.load_market_series`` -> ``data.fetch``, sampled exactly as
    the decision replay samples it (its even stride, its sector fill). Phase 1
    is NOT run here: ``collect_series`` is intercepted for the call so the
    frames come back unevaluated (each row's flags must be set in its own
    process), and each frame is pickled into ``workdir`` for the row pools."""
    from scanner import vivek_parity as vp
    captured: dict = {}
    orig = vp.collect_series

    def _capture(mk, frames, meta, workers=1):
        captured["frames"], captured["meta"] = frames, meta
        return []

    vp.collect_series = _capture
    try:
        _series, info = vp.load_market_series(market, limit or None, period)
    finally:
        vp.collect_series = orig
    frames, meta = captured.get("frames") or {}, captured.get("meta") or {}
    workdir.mkdir(parents=True, exist_ok=True)
    items = []
    for yf, df in frames.items():
        if df is None or not len(df):
            continue
        m = meta.get(yf) or {}
        sym = str(m.get("symbol") or yf).upper()
        path = workdir / f"{_safe_name(sym)}.pkl"
        df.to_pickle(path)
        items.append({"symbol": sym, "path": str(path), "name": m.get("name") or sym,
                      "sector": m.get("sector") or "", "market": market})
    items.sort(key=lambda e: _hash_key(e["symbol"]))
    return items, {"source": "fetch", "period": period,
                   "archive_files": info.get("priced", len(items)),
                   "splice_suspect_skipped": 0, "funds_skipped": None,
                   "off_universe_skipped": 0, "eligible": info.get("universe", len(items)),
                   "sampled": info.get("symbols", len(items)),
                   "priced": info.get("priced", len(items)),
                   "live_universe": info.get("universe", len(items)),
                   "data_sources": info.get("data_sources"), "sectors": info.get("sectors")}


# ── the live mark model (the yardstick) ───────────────────────────────────────

@contextlib.contextmanager
def _entry_bar_set(value: str | None):
    """config.VIVEK_BOT_INTRABAR_ENTRY_BAR = ``value`` for the block (None =
    leave config alone); restored after. A value outside
    config.VIVEK_BOT_INTRABAR_ENTRY_BARS is refused."""
    from scanner import config
    if value is None:
        yield
        return
    if value not in config.VIVEK_BOT_INTRABAR_ENTRY_BARS:
        raise ValueError(f"entry bar must be one of {config.VIVEK_BOT_INTRABAR_ENTRY_BARS}, "
                         f"got {value!r}")
    old = config.VIVEK_BOT_INTRABAR_ENTRY_BAR
    config.VIVEK_BOT_INTRABAR_ENTRY_BAR = value
    try:
        yield
    finally:
        config.VIVEK_BOT_INTRABAR_ENTRY_BAR = old


def series_frame(s):
    """A SymbolSeries' bars as a daily OHLC frame (the journal's bar readers
    take a frame and read its last row)."""
    import pandas as pd
    idx = pd.DatetimeIndex([pd.Timestamp(s.iso(k)) for k in range(len(s.days))])
    return pd.DataFrame({"Open": s.o, "High": s.h, "Low": s.l, "Close": s.c}, index=idx)


def _last_close(s, k: int, k0: int, fallback: float) -> float:
    for q in range(k, k0 - 1, -1):
        c = float(s.c[q])
        if math.isfinite(c) and c > 0:
            return c
    return float(fallback)


def manage_live(tr: dict, s, k0: int, rules=None, *, model: str = "intrabar",
                entry_bar: str | None = None, frame=None, events: Counter | None = None) -> dict:
    """Manage an opened trade bar by bar with the LIVE bot's mark functions,
    one observation per day (the daily bar), until it closes or the data ends.
    Every rule is a CALL into vivek_journal / vivek_run, never a copy:

      model "close_only": ``_mark`` on each close (Row 0, today's main).
      model "intrabar": at the fill ``init_ohlc_seen`` (how much of the fill
        bar is seen = VIVEK_BOT_INTRABAR_ENTRY_BAR, ``entry_bar`` overriding);
        each bar ``_mark_intrabar`` (the fill bar's next look included), then
        ``_mark`` on the close against ``bar_start_stop`` and
        ``_reset_seen_after_close_move`` -- vivek_run's order. A bar the
        journal will not read (``intrabar_bar`` None) is close-only that day,
        as live. At daily resolution every bar is read whole on its own date,
        so vivek_run's prior-bar leg (0) has nothing left to read.
    Both: the live time stop (pre-TP1, held > VIVEK_BOT_MAX_HOLD_DAYS calendar
    days, at the close, ``_close_time_stop``); a non-finite close is an
    unpriced day (nothing marks); the last bar force-closes as the replay
    does (``_force_close``: a pre-TP1 trade is labelled ``eod``, a runner past
    TP1/TP3 ``trail``/``target``), and every such close is flagged
    ``eod_forced`` -- it is a MARK at the last close, not a realized exit.
    Mark-sanity is not modelled (adjusted daily bars)."""
    from scanner import config
    from scanner import vivek_parity as vp
    from scanner.broker.vivek_run import _close_time_stop, _reset_seen_after_close_move
    from scanner.vivek_backtest import _force_close
    from scanner.vivek_journal import (_mark, _mark_intrabar, bar_start_stop, costs_for,
                                       init_ohlc_seen, intrabar_bar)
    if model not in ("close_only", "intrabar"):
        raise ValueError(model)
    costs = costs_for(s.market)
    n = len(s.days)
    max_hold = int(config.VIVEK_BOT_MAX_HOLD_DAYS or 0)
    intrabar = model == "intrabar"
    if intrabar and frame is None:
        frame = series_frame(s)
    with _entry_bar_set(entry_bar if intrabar else None):
        for k in range(k0, n):
            day = s.iso(k)
            c = float(s.c[k])
            priced = math.isfinite(c) and c > 0
            if intrabar:
                fr = frame.iloc[k:k + 1]
                if k == k0:
                    init_ohlc_seen(tr, fr, day)
                bar = intrabar_bar(fr, day)
                if bar is not None and priced and tr["status"] == "open":
                    ev = _mark_intrabar(tr, bar, day, costs)
                    if ev and events is not None:
                        events[ev] += 1
            if tr["status"] == "open" and priced:
                if intrabar:
                    stop_before = tr["stop"]
                    _mark(tr, c, day, costs, stop=bar_start_stop(tr, day))
                    _reset_seen_after_close_move(tr, day, stop_before)
                else:
                    _mark(tr, c, day, costs)
            if (tr["status"] == "open" and priced and max_hold > 0 and not tr.get("tp1_hit")
                    and vp._held_days(tr, day) > max_hold):
                _close_time_stop(tr, c, day, costs)
            if tr["status"] == "open" and k == n - 1:
                tr["eod_forced"] = True
                _force_close(tr, _last_close(s, k, k0, tr["entry"]), day, costs)
            if tr["status"] != "open":
                break
    tr["cell"] = vp._cell_of(tr)
    tr.setdefault("realized_r_house", tr.get("realized_r"))
    return tr


def live_trade_runner(model: str, entry_bar: str | None = None, events: Counter | None = None):
    """A ``run_book(trade_runner=...)`` callable over ``manage_live``; one
    frame per symbol, built once."""
    frames: dict = {}

    def run(tr, s, k0, rules):
        fr = None
        if model == "intrabar":
            fr = frames.get(id(s))
            if fr is None:
                fr = frames[id(s)] = series_frame(s)
        return manage_live(tr, s, k0, rules, model=model, entry_bar=entry_bar, frame=fr,
                           events=events)
    return run


# ── metrics ───────────────────────────────────────────────────────────────────

_SLIM = ("symbol", "timeframe", "entry_type", "entry_date", "exit_date", "exit_reason",
         "entry", "stop", "initial_stop", "risk", "realized_r", "realized_r_house",
         "signal_date", "grade", "tp1_hit")


def eod_forced(t: dict) -> bool:
    """Still open when the data ended: force-closed at the last close by
    ``_force_close``, which labels a runner past TP1 ``trail`` (``target``
    after TP3), not ``eod`` -- so the reason alone undercounts these. Its
    ``eod`` exit leg (or manage_live's flag) is the tell; its R is a mark."""
    if t.get("eod_forced"):
        return True
    return any((e or {}).get("reason") == "eod" for e in (t.get("exits") or []))


def _slim(t: dict) -> dict:
    out = {k: t.get(k) for k in _SLIM}
    out["eod_forced"] = eod_forced(t)
    return out


def _hold(t: dict) -> int | None:
    try:
        return (dt.date.fromisoformat(t["exit_date"]) - dt.date.fromisoformat(t["entry_date"])).days
    except Exception:
        return None


def trade_stats(trades: list[dict], r_key: str = "realized_r") -> dict:
    n = len(trades)
    rs = [float(t.get(r_key) or 0.0) for t in trades]
    reasons = Counter(str(t.get("exit_reason") or "open") for t in trades)
    holds = [h for h in (_hold(t) for t in trades) if h is not None]
    # CLOSED TRADES ONLY: the same figures with every trade still open at the
    # end of data left out, so a realized record prints beside the
    # mark-inclusive one and neither is read as the other.
    crs = [float(t.get(r_key) or 0.0) for t in trades if not eod_forced(t)]
    cn = len(crs)
    closed = {"n": cn,
              "win_rate": round(sum(1 for r in crs if r > 0) / cn, 4) if cn else None,
              "mean_r": round(sum(crs) / cn, 4) if cn else None,
              "total_r": round(sum(crs), 3)}
    return {"n": n,
            "closed": closed,
            "win_rate": round(sum(1 for r in rs if r > 0) / n, 4) if n else None,
            "mean_r": round(sum(rs) / n, 4) if n else None,
            "total_r": round(sum(rs), 3),
            "exits": dict(sorted(reasons.items())),
            "eod_forced": sum(1 for t in trades if eod_forced(t)),
            "eod_forced_r": round(sum(float(t.get(r_key) or 0.0) for t in trades
                                      if eod_forced(t)), 3),
            "avg_hold_days": round(sum(holds) / len(holds), 2) if holds else None}


def max_drawdown(trades: list[dict], r_key: str = "realized_r") -> float:
    """Peak-to-trough of cumulative realized R, trades ordered by exit date
    then entry date (then symbol, for a stable order), starting from 0. A
    non-negative number of R (0 = the curve never fell below a prior peak)."""
    order = sorted(trades, key=lambda t: (str(t.get("exit_date") or ""),
                                          str(t.get("entry_date") or ""),
                                          str(t.get("symbol") or "")))
    cum = peak = dd = 0.0
    for t in order:
        cum += float(t.get(r_key) or 0.0)
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    return round(dd, 4)


def _mean(rs: list[float]) -> float | None:
    return (sum(rs) / len(rs)) if rs else None


def bootstrap_mean_ci(rs: list[float], draws: int = BOOT_DRAWS, seed: int = BOOT_SEED,
                      level: float = 0.90) -> list[float] | None:
    """Simple bootstrap band of the mean (trades resampled with replacement,
    deterministic seed). None under 2 trades."""
    import numpy as np
    a = np.asarray([float(x) for x in rs], dtype=float)
    if len(a) < 2:
        return None
    rng = np.random.default_rng(seed)
    means = a[rng.integers(0, len(a), size=(draws, len(a)))].mean(axis=1)
    lo, hi = (1 - level) / 2 * 100, (1 + level) / 2 * 100
    return [round(float(np.percentile(means, lo)), 4), round(float(np.percentile(means, hi)), 4)]


def bootstrap_diff_ci(base: list[float], other: list[float], draws: int = BOOT_DRAWS,
                      seed: int = BOOT_SEED, level: float = 0.90) -> list[float] | None:
    """A ROUGH band of mean(other) - mean(base): each side resampled on its
    own (paired by nothing -- the rows share most trades, so this band is
    wider than a paired one would be). Deterministic seed."""
    import numpy as np
    a = np.asarray([float(x) for x in base], dtype=float)
    b = np.asarray([float(x) for x in other], dtype=float)
    if len(a) < 2 or len(b) < 2:
        return None
    rng = np.random.default_rng(seed)
    ma = a[rng.integers(0, len(a), size=(draws, len(a)))].mean(axis=1)
    mb = b[rng.integers(0, len(b), size=(draws, len(b)))].mean(axis=1)
    d = mb - ma
    lo, hi = (1 - level) / 2 * 100, (1 + level) / 2 * 100
    return [round(float(np.percentile(d, lo)), 4), round(float(np.percentile(d, hi)), 4)]


def book_stats(trades: list[dict], r_key: str = "realized_r", draws: int = BOOT_DRAWS) -> dict:
    st = trade_stats(trades, r_key)
    st["max_dd_r"] = max_drawdown(trades, r_key)
    st["ci90_mean_r"] = bootstrap_mean_ci([t.get(r_key) or 0.0 for t in trades], draws)
    return st


def _r_list(taken: list[dict], key: str = "realized_r") -> list[float]:
    return [float(t.get(key) or 0.0) for t in taken]


# ── worker jobs (each runs in a config's process with its flags set) ──────────

def _init_arm(flags: dict) -> None:
    set_flags(flags)
    import logging
    logging.getLogger("vivek_parity").setLevel(logging.WARNING)


def _phase1_job(item: dict):
    from scanner import vivek_parity as vp
    try:
        df = load_frame(item["path"])
        s = vp.symbol_signals(df, item.get("market", "asx"), item["symbol"], item["name"],
                              item["sector"])
        return s, None, (str(df.index[0].date()), str(df.index[-1].date()), len(df)) if len(df) else None
    except Exception as e:      # one bad file never costs the run
        return None, f"{item['symbol']}: {type(e).__name__}: {e}", None


def _book_job(args):
    """One book: ``variant`` {"model": replay|close_only|intrabar, "entry_bar"}."""
    series, caps, variant = args
    from scanner import vivek_parity as vp
    t0 = time.time()
    events: Counter = Counter()
    runner = None
    if variant["model"] != "replay":
        runner = live_trade_runner(variant["model"], variant.get("entry_bar"), events)
    book = vp.run_book(series, vp.baseline_rules(), **caps, trade_runner=runner)
    return {"taken": [_slim(t) for t in book["taken"]], "skipped": book["skipped"],
            "gated": book["gated"], "peak_open": book["peak_open"],
            "events": dict(events), "runtime_s": round(time.time() - t0, 1)}


def _resim_job(args):
    series, taken = args
    return resim_live_models(series, taken)


def _indicator_job(item: dict):
    """Old vs new seeding on one series (flags otherwise as the config set them)."""
    import numpy as np
    from scanner import config, indicators, vivek
    try:
        df = load_frame(item["path"])
    except Exception as e:
        return None, f"{item['symbol']}: {e}"
    prev = config.INDICATOR_TV_SEED
    res = {}
    try:
        vals = {}
        plans = {}
        for seed in (False, True):
            config.INDICATOR_TV_SEED = seed
            vals[seed] = {
                "ATR14": indicators.atr(df, 14).to_numpy(dtype=float),
                "RSI14": indicators.rsi(df["Close"], 14).to_numpy(dtype=float),
                "EMA20": indicators.ema(df["Close"], 20).to_numpy(dtype=float),
            }
            p = {}
            try:
                p["1D"] = vivek.build_tf_plan(df, "long")
                wk = vivek._resample_weekly_ohlc(df)
                p["1W"] = vivek.build_tf_plan(wk, "long") if wk is not None else None
            except Exception:
                pass
            plans[seed] = p
    finally:
        config.INDICATOR_TV_SEED = prev
    periods = {"ATR14": 14, "RSI14": 14, "EMA20": 20}
    for k, per in periods.items():
        a, b = vals[False][k], vals[True][k]
        n = len(a)
        windows = {"warmup": np.arange(per, min(n, per + WARMUP_SPAN + 1)),
                   "mature": np.arange(MATURE_FROM, n)}
        res[k] = {}
        for w, idx in windows.items():
            if not len(idx):
                res[k][w] = {"abs": [], "rel": []}
                continue
            x, y = a[idx], b[idx]
            ok = np.isfinite(x) & np.isfinite(y)
            ad = np.abs(y[ok] - x[ok])
            den = np.abs(y[ok])
            with np.errstate(divide="ignore", invalid="ignore"):
                rd = np.where(den > 0, ad / den, np.nan)
            res[k][w] = {"abs": ad.tolist(), "rel": rd[np.isfinite(rd)].tolist()}
    dist = {}
    for tf in ("1D", "1W"):
        po, pn = (plans[False].get(tf), plans[True].get(tf))
        if not po or not pn:
            continue
        for leg in ("stop", "tp1", "tp2", "tp3"):
            try:
                do = abs(float(po[leg]) - float(po["entry"]))
                dn = abs(float(pn[leg]) - float(pn["entry"]))
            except (TypeError, ValueError, KeyError):
                continue
            if do > 0 and dn > 0:
                dist.setdefault(f"{tf} {leg}", []).append(abs(dn - do) / do)
    res["plan_dist"] = dist
    return res, None


def resim_live_models(series: list, taken: list[dict]) -> dict:
    """The SAME trades under three rulers: the replay's OHLC book (as taken),
    then each trade re-opened at the same fill (``_open_at_fill``) and managed
    by ``manage_live`` close-only and intrabar (config's entry-bar setting)."""
    from scanner import vivek_parity as vp
    by_sym = {s.symbol: s for s in series}
    rules = vp.baseline_rules()
    out = {"close_only": [], "intrabar": [], "replay": [], "events": Counter()}
    frames: dict = {}
    for t in taken:
        s = by_sym.get(t["symbol"])
        if s is None:
            continue
        rec_by_j = {j: rec for j, rec in s.signals}
        j = next((jj for jj in rec_by_j if s.iso(jj) == t.get("signal_date")), None)
        if j is None:
            continue
        out["replay"].append(_slim(t))
        for model in ("close_only", "intrabar"):
            tr, _code = vp._open_at_fill(s, j, rec_by_j[j], t["timeframe"], rules)
            if tr is None:
                continue
            fr = None
            if model == "intrabar":
                fr = frames.get(s.symbol)
                if fr is None:
                    fr = frames[s.symbol] = series_frame(s)
            manage_live(tr, s, j + 1, rules, model=model, frame=fr,
                        events=out["events"] if model == "intrabar" else None)
            out[model].append(_slim(tr))
    out["events"] = dict(out["events"])
    return out


# ── signal comparison ─────────────────────────────────────────────────────────

def flatten_signals(series: list) -> dict:
    """{(symbol, bar date, tf): plan summary} over every armed plan."""
    out = {}
    for s in series:
        for j, rec in s.signals:
            for tf, p in rec["plans"].items():
                out[(s.symbol, s.iso(j), tf)] = {
                    "trigger": p.get("entry_trigger"), "entry": p.get("entry"),
                    "stop": p.get("stop"), "tp1": p.get("tp1"), "grade": rec.get("grade")}
    return out


def signal_counts(series: list) -> dict:
    recs = sum(len(s.signals) for s in series)
    cells, trig = Counter(), Counter()
    for s in series:
        for _j, rec in s.signals:
            for tf, p in rec["plans"].items():
                cell = (tf, p.get("entry_trigger"))
                cells[f"{tf} {p.get('entry_trigger')}" if cell in CELLS else "other"] += 1
                trig[str(p.get("entry_trigger"))] += 1
    return {"signal_bars": recs, "armed_plans": sum(trig.values()),
            "cells": {**{f"{a} {b}": cells.get(f"{a} {b}", 0) for a, b in CELLS},
                      "other": cells.get("other", 0)},
            "triggers": dict(sorted(trig.items()))}


def _same(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is b
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)))
    except (TypeError, ValueError):
        return a == b


def signal_delta(main: dict, pack: dict) -> dict:
    mk, pk = set(main), set(pack)
    both = mk & pk
    moved_entry = sum(1 for k in both if not _same(main[k]["entry"], pack[k]["entry"]))
    moved_levels = sum(1 for k in both if _same(main[k]["entry"], pack[k]["entry"])
                       and not (_same(main[k]["stop"], pack[k]["stop"])
                                and _same(main[k]["tp1"], pack[k]["tp1"])))
    trig = sum(1 for k in both if main[k]["trigger"] != pack[k]["trigger"])
    by_tf = Counter()
    for k in mk - pk:
        by_tf[f"removed {k[2]} {main[k]['trigger']}"] += 1
    for k in pk - mk:
        by_tf[f"added {k[2]} {pack[k]['trigger']}"] += 1
    return {"removed": len(mk - pk), "added": len(pk - mk), "matched": len(both),
            "changed_entry": moved_entry, "changed_stop_or_tp1_only": moved_levels,
            "changed_trigger": trig, "by_cell": dict(sorted(by_tf.items()))}


def _canon(v):
    """Floats rounded to 6 dp (platform-stable), containers recursed."""
    if isinstance(v, float):
        return None if not math.isfinite(v) else round(v, 6)
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0]))}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    try:
        import numpy as np
        if isinstance(v, np.generic):
            return _canon(v.item())
    except Exception:
        pass
    return v


def arm_digest(series: list, taken: list[dict]) -> str:
    """sha256 of an arm's every recorded signal and every taken trade (slim,
    6 dp). Equal digests = the same signals and the same book. Hashes the
    ``_SLIM`` fields only (not the derived ``eod_forced`` report flag), so
    GOLDEN_MAIN pins the engine, not this tool's report columns."""
    sig = [[s.symbol, s.iso(j), rec] for s in sorted(series, key=lambda x: x.symbol)
           for j, rec in s.signals]
    tr = [{k: t.get(k) for k in _SLIM} for t in taken]
    blob = json.dumps(_canon({"signals": sig, "taken": tr}), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def arm_in_process(items: list[dict], flags: dict, caps: dict,
                   trade_runner=None) -> tuple[list, dict]:
    """One arm in THIS process (flags set, then restored): (series, book).
    ``trade_runner`` None = the replay's own OHLC book."""
    from scanner import vivek_parity as vp
    with flags_set(flags):
        series = [r[0] for r in (_phase1_job(it) for it in items) if r[0] is not None]
        book = vp.run_book(series, vp.baseline_rules(), **caps, trade_runner=trade_runner)
    return series, book


# ── the run ───────────────────────────────────────────────────────────────────

def _pctl(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    import numpy as np
    return float(np.percentile(np.asarray(xs, dtype=float), q))


def _indicator_summary(parts: list[dict]) -> dict:
    out = {}
    for k in ("ATR14", "RSI14", "EMA20"):
        out[k] = {}
        for w in ("warmup", "mature"):
            ab = [x for p in parts for x in p[k][w]["abs"]]
            rl = [x for p in parts for x in p[k][w]["rel"]]
            out[k][w] = {"n": len(ab), "max_abs": max(ab) if ab else None,
                         "p99_abs": _pctl(ab, 99), "max_rel": max(rl) if rl else None,
                         "p99_rel": _pctl(rl, 99)}
    dist = {}
    for p in parts:
        for key, xs in (p.get("plan_dist") or {}).items():
            dist.setdefault(key, []).extend(xs)
    out["plan_dist_last_bar"] = {k: {"n": len(v), "max_rel": max(v), "p99_rel": _pctl(v, 99)}
                                 for k, v in sorted(dist.items())}
    return out


def book_variants(row: int, entry_bars: bool = True) -> list[dict]:
    """The books one row runs: the replay's OHLC reference, the live ruler
    (Row 0 close-only; rows 1-4 intrabar under config's entry-bar setting),
    and for ENTRY_BAR_ROWS the other entry-bar setting too."""
    out = [{"key": "replay", "model": "replay"}]
    if ROW_DEFS[row]["ruler"] == "close_only":
        out.append({"key": "live", "model": "close_only"})
        return out
    dflt = default_entry_bar()
    out.append({"key": "live", "model": "intrabar", "entry_bar": dflt})
    if entry_bars and row in ENTRY_BAR_ROWS:
        for eb in ENTRY_BARS:
            if eb != dflt:
                out.append({"key": f"live_{eb}", "model": "intrabar", "entry_bar": eb})
    return out


def _run_config(rows: list[int], flags: dict, sample: list[dict], workers: int, caps: dict,
                entry_bars: bool, indicators: bool, resim_row: int | None) -> dict:
    """ONE phase-1 pass under ``flags`` (shared by every row in ``rows``),
    then each row's books, in one spawned pool (or in-process)."""
    t0 = time.time()
    jobs = [(r, v) for r in rows for v in book_variants(r, entry_bars)]
    ind, resim = [], None
    books: dict = {}
    if workers > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx,
                                 initializer=_init_arm, initargs=(flags,)) as ex:
            res = list(ex.map(_phase1_job, sample, chunksize=1))
            t1 = time.time()
            series = [r[0] for r in res if r[0] is not None]
            futs = [(r, v["key"], ex.submit(_book_job, (series, caps, v))) for r, v in jobs]
            ind_it = ex.map(_indicator_job, sample, chunksize=2) if indicators else None
            for r, key, f in futs:
                books.setdefault(r, {})[key] = f.result()
            if resim_row is not None and resim_row in books:
                resim = ex.submit(_resim_job,
                                  (series, books[resim_row]["replay"]["taken"])).result()
            ind = list(ind_it) if ind_it is not None else []
    else:
        with flags_set(flags):
            res = [_phase1_job(it) for it in sample]
            t1 = time.time()
            series = [r[0] for r in res if r[0] is not None]
            for r, v in jobs:
                books.setdefault(r, {})[v["key"]] = _book_job((series, caps, v))
            if resim_row is not None and resim_row in books:
                resim = _resim_job((series, books[resim_row]["replay"]["taken"]))
            ind = [_indicator_job(it) for it in sample] if indicators else []
    errors, spans = [], []
    for _s, err, span in res:
        if err:
            errors.append(err)
        if span:
            spans.append(span)
    ind_parts = []
    for part, err in ind:
        if err:
            errors.append(err)
        elif part:
            ind_parts.append(part)
    return {"series": series, "books": books, "errors": errors, "spans": spans,
            "indicator_parts": ind_parts, "resim": resim,
            "engine_calls": sum(s.evaluated for s in series),
            "phase1_s": round(t1 - t0, 1), "total_s": round(time.time() - t0, 1)}


def run_ablation(sample: list[dict], cov: dict, market: str = "asx", workers: int = 1,
                 rows: tuple | list = ALL_ROWS, flags: list[str] | None = None,
                 entry_bars: bool = True, draws: int = BOOT_DRAWS) -> dict:
    """The core: every requested row over the same sample. Returns raw numbers."""
    from scanner import config, replay_stats
    t0 = time.time()
    flags = list(flags or discover_flags())
    rows = sorted({int(r) for r in rows})
    for r in rows:
        if r not in ROW_DEFS:
            raise ValueError(f"unknown row {r}")
    scale = replay_stats.slot_scale({market: {"symbols": len(sample),
                                              "universe": cov["live_universe"]}})
    caps = {"max_total": scale["max_open_total"], "max_sector": scale["max_per_sector"]}
    groups: dict = {}
    for r in rows:
        groups.setdefault(signal_key(row_flags(r, flags)), []).append(r)
    per_row: dict = {}
    configs = []
    ref = None
    for _key, grp in groups.items():
        out = _run_config(grp, row_flags(grp[0], flags), sample, workers, caps, entry_bars,
                          indicators=ref is None, resim_row=1 if 1 in grp else None)
        configs.append({"rows": grp, "phase1_s": out["phase1_s"], "total_s": out["total_s"],
                        "engine_calls": out["engine_calls"]})
        for r in grp:
            per_row[r] = out
        if ref is None:
            ref = out
    # ── per-row numbers
    rows_out: dict = {}
    base_rs = {}
    if 1 in per_row:
        b1 = per_row[1]["books"][1]
        base_rs = {"live": _r_list(b1["live"]["taken"]), "replay": _r_list(b1["replay"]["taken"])}
    for r in rows:
        books = per_row[r]["books"][r]
        rf = row_flags(r, flags)
        ro: dict = {"label": ROW_DEFS[r]["label"], "ruler": ROW_DEFS[r]["ruler"], "flags": rf,
                    "flags_on": [k for k, v in rf.items() if v],      # config order
                    "signals": signal_counts(per_row[r]["series"]), "books": {}}
        for key, b in books.items():
            st = book_stats(b["taken"], draws=draws)
            if key == "replay":
                st["house"] = book_stats(b["taken"], "realized_r_house", draws=draws)
            ro["books"][key] = {"stats": st, "skipped": b["skipped"], "gated": b["gated"],
                                "peak_open": b["peak_open"], "events": b.get("events") or {},
                                "runtime_s": b.get("runtime_s")}
        for key in ("live", "replay"):
            if base_rs and r != 1:
                mine = _r_list(books[key]["taken"])
                ro["books"][key]["diff_vs_row1_ci90"] = bootstrap_diff_ci(base_rs[key], mine, draws)
                a, b = _mean(base_rs[key]), _mean(mine)
                ro["books"][key]["diff_vs_row1_mean"] = (None if a is None or b is None
                                                         else round(b - a, 4))
        ro["digest"] = arm_digest(per_row[r]["series"], books["replay"]["taken"])
        ro["engine_calls"] = per_row[r]["engine_calls"]
        rows_out[str(r)] = ro
    # ── the fill bar (rows 1 and 4, both settings)
    entry_cmp = {}
    dflt = default_entry_bar()
    for r in ENTRY_BAR_ROWS:
        if r not in per_row or not entry_bars:
            continue
        books = per_row[r]["books"][r]
        by_eb = {dflt: books["live"]}
        for eb in ENTRY_BARS:
            if f"live_{eb}" in books:
                by_eb[eb] = books[f"live_{eb}"]
        if not all(eb in by_eb for eb in ENTRY_BARS):
            continue
        wb, pf = by_eb["whole_bar"]["taken"], by_eb["post_fill"]["taken"]
        sw, sp = book_stats(wb, draws=draws), book_stats(pf, draws=draws)
        band = bootstrap_diff_ci(_r_list(wb), _r_list(pf), draws)
        dmean = (None if sw["mean_r"] is None or sp["mean_r"] is None
                 else round(sp["mean_r"] - sw["mean_r"], 4))
        material = bool((dmean is not None and abs(dmean) >= MATERIAL_R)
                        or (band is not None and (band[0] > 0 or band[1] < 0)))
        entry_cmp[str(r)] = {"whole_bar": sw, "post_fill": sp, "diff_mean_r": dmean,
                             "diff_ci90": band, "material": material,
                             "events": {"whole_bar": by_eb["whole_bar"].get("events") or {},
                                        "post_fill": by_eb["post_fill"].get("events") or {}}}
    # ── signals: each row vs Row 1, by symbol + bar + timeframe
    deltas = {}
    if 1 in per_row:
        f1 = flatten_signals(per_row[1]["series"])
        for r in rows:
            if r != 1:
                deltas[str(r)] = signal_delta(f1, flatten_signals(per_row[r]["series"]))
    # ── same trades, three rulers (Row 1's replay-book trades)
    resim = per_row[1]["resim"] if 1 in per_row else None
    same_trades = None
    if resim:
        same_trades = {"replay_ohlc": book_stats(resim["replay"], draws=draws),
                       "replay_ohlc_house": book_stats(resim["replay"], "realized_r_house",
                                                       draws=draws),
                       "close_only": book_stats(resim["close_only"], draws=draws),
                       "intrabar": book_stats(resim["intrabar"], draws=draws),
                       "intrabar_events": resim.get("events") or {}}
    # ── coverage + holidays from the first config's series
    holidays = set((config.MARKET_HOLIDAYS.get(market) or {}))
    hol_hits, in_window, fixed = Counter(), 0, 0
    lo_cov = HOLIDAY_TABLE_FROM
    hi_cov = str(getattr(config, "MARKET_HOLIDAYS_COVERED_THROUGH", "9999-12-31"))
    for s in ref["series"]:
        for k in range(len(s.days)):
            d = s.iso(k)
            if lo_cov <= d <= hi_cov:
                in_window += 1
            if d in holidays:
                hol_hits[d] += 1
            if d[5:] in FIXED_CLOSURES:
                fixed += 1
    starts = sorted(sp[0] for sp in ref["spans"])
    ends = sorted(sp[1] for sp in ref["spans"])
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    errors, seen_cfg = [], set()
    for c in per_row.values():
        if id(c) not in seen_cfg:
            seen_cfg.add(id(c))
            errors.extend(c["errors"])
    out = {
        "generated_at": now.isoformat(timespec="seconds"),
        "market": market,
        "flags": flags,
        "unknown_flags_held_on": [f for f in flags if f not in KNOWN_FLAGS],
        "rows_run": rows,
        "entry_bar_default": dflt,
        "coverage": {**cov, "replayed": len(ref["series"]),
                     "first_bar": starts[0] if starts else None,
                     "last_bar": ends[-1] if ends else None,
                     "median_bars": sorted(sp[2] for sp in ref["spans"])[len(ref["spans"]) // 2]
                     if ref["spans"] else None},
        "slot_scale": {"max_open_total": caps["max_total"], "max_per_sector": caps["max_sector"],
                       "share": scale.get("share")},
        "rows": rows_out,
        "entry_bar": entry_cmp,
        "signal_deltas_vs_row1": deltas,
        "same_trades": same_trades,
        "indicators": _indicator_summary(ref["indicator_parts"]),
        "holidays": {"sample_bar_dates_on_market_holidays": sum(hol_hits.values()),
                     "dates": sorted(hol_hits), "bars_in_holiday_table_window": in_window,
                     "table_from": lo_cov, "table_through": hi_cov,
                     "first_listed_asx_holiday": min(holidays) if holidays else None,
                     "upcoming_asx_holidays": upcoming_holidays(holidays, today),
                     "bars_on_fixed_closures_any_year": fixed},
        "errors": errors,
        "configs": configs,
        "runtime_s": {"total": round(time.time() - t0, 1)},
        "boot": {"draws": draws, "seed": BOOT_SEED, "level": 0.90},
        "sample_symbols": [it["symbol"] for it in sample],
        "caps": caps,
        "workers": workers,
    }
    out["_taken"] = {str(r): {k: b["taken"] for k, b in per_row[r]["books"][r].items()}
                     for r in rows}
    return out


# ── markdown ──────────────────────────────────────────────────────────────────

def _f(v, fmt="{:+.3f}") -> str:
    return "-" if v is None else fmt.format(v)


def _pc(v) -> str:
    return "-" if v is None else f"{100 * v:.1f}%"


def _band(b) -> str:
    return "-" if not b else f"[{b[0]:+.3f}, {b[1]:+.3f}]"


def _exits(st: dict, key: str) -> int:
    return int((st.get("exits") or {}).get(key, 0))


EOD_LINE = "still open at the end of data (marked, not realized; total R)"
CLOSED_LINE = "closed trades only (open marks out): trades / avg R / total R"


def _closed_txt(st: dict) -> str:
    c = st.get("closed") or {}
    return f"{int(c.get('n') or 0)} / {_f(c.get('mean_r'))} / {_f(c.get('total_r'), '{:+.2f}')}"


def _eod_txt(st: dict) -> str:
    return f"{int(st.get('eod_forced') or 0)} ({_f(st.get('eod_forced_r'), '{:+.2f}')})"


def upcoming_holidays(holidays, today: str, n: int = 3) -> list:
    """The first `n` listed closures on or after `today` (ISO dates), read
    from MARKET_HOLIDAYS rather than typed, so the report never goes stale."""
    return sorted(d for d in holidays if d >= today)[:n]


def holiday_sentence(h: dict, last_bar, market: str = "asx") -> str:
    """The bar-final / holiday text, every clause read from the data: "after
    the archive ends" only when the first listed closure IS after the last
    sample bar, and the "next" closures from the report's upcoming list."""
    mk = market.upper()
    first = h.get("first_listed_asx_holiday")
    hits = h.get("sample_bar_dates_on_market_holidays") or 0
    if first is None:
        where = f"the table lists no {mk} closure"
    elif last_bar and first > last_bar:
        where = f"its first {mk} closure is {first}, after the archive ends"
    else:
        where = (f"its first {mk} closure is {first}, inside the archive's span"
                 + (f"; sample bars on a listed closure: {', '.join(h.get('dates') or [])}"
                    if hits else ""))
    nxt = h.get("upcoming_asx_holidays") or []
    tail = (f" (next listed: {', '.join(nxt)})" if nxt
            else " (no listed closure ahead in the table)")
    closed = ("there are no bars on closed days" if not hits
              else f"{hits} sample bars fall on a listed closure (a data artefact to check)")
    b2 = ("a 16:00-16:40 Sydney scan reading the pre-auction print as final (the 16:10 hourly "
          "ASX job)" if market == "asx" else
          "a scan before the 16:30 New York bar-final time reading the forming bar as final")
    return (f"Not measurable in a daily-bar replay: every bar here is complete and {closed}. "
            f"Sample bar dates on MARKET_HOLIDAYS: {hits} (of "
            f"{h.get('bars_in_holiday_table_window')} sample bars inside the table's coverage "
            f"{h.get('table_from')} .. {h.get('table_through')}; {where}). "
            f"Sanity over every year: {h.get('bars_on_fixed_closures_any_year')} sample bars dated "
            f"25 Dec, 26 Dec or 1 Jan. Live, B2 stops {b2}; B4 stops fills, marks, stops and "
            f"time stops at the prior close on a holiday{tail}.")


_SHORT = {"INDICATOR_TV_SEED": "TV_SEED", "VIVEK_BREAK_FRESH_PIVOT": "FRESH_PIVOT",
          "VIVEK_HTF_COMPLETED_BINS": "HTF_BINS", "VIVEK_BOT_INTRABAR_MARKS": "INTRABAR",
          "VIVEK_FORMING_UNTIL_BAR_FINAL": "FORMING", "VIVEK_BOT_HOLIDAY_GATE": "HOLIDAY"}


def _flags_txt(on: list[str]) -> str:
    return " ".join(_SHORT.get(f, f) for f in on) or "none"


def _book_table(L: list, r: dict, rows: list[str], key: str, with_signals: bool) -> None:
    R = r["rows"]
    L.append("| | " + " | ".join(f"Row {x}" for x in rows) + " |")
    L.append("|---|" + "---:|" * len(rows))

    def line(label, fn):
        L.append(f"| {label} | " + " | ".join(fn(R[x]) for x in rows) + " |")

    def st(x):
        return x["books"][key]["stats"]

    line("flags on", lambda x: _flags_txt(x["flags_on"]))
    line("ruler", lambda x: ("replay OHLC" if key == "replay" else x["ruler"]))
    if with_signals:
        line("armed signal bars (A/A+, >=1 armed plan)", lambda x: str(x["signals"]["signal_bars"]))
        line("armed plans", lambda x: str(x["signals"]["armed_plans"]))
    line("trades", lambda x: str(st(x)["n"]))
    line("win rate", lambda x: _pc(st(x)["win_rate"]))
    line("avg R / trade", lambda x: _f(st(x)["mean_r"]))
    line("bootstrap 90% band of avg R", lambda x: _band(st(x)["ci90_mean_r"]))
    if key == "replay":
        line("avg R, house stop fill", lambda x: _f(st(x)["house"]["mean_r"]))
    line("total R", lambda x: _f(st(x)["total_r"], "{:+.2f}"))
    line("max drawdown (R)", lambda x: _f(st(x)["max_dd_r"], "{:.2f}"))
    line("avg hold (calendar days)", lambda x: _f(st(x)["avg_hold_days"], "{:.1f}"))
    reasons = sorted({k for x in rows for k in (st(R[x])["exits"] or {})})
    for k in reasons:
        line(f"exits: {k}", lambda x, k=k: str(_exits(st(x), k)))
    line(EOD_LINE, lambda x: _eod_txt(st(x)))
    line(CLOSED_LINE, lambda x: _closed_txt(st(x)))
    line("avg R minus Row 1", lambda x: _f(x["books"][key].get("diff_vs_row1_mean")))
    line("rough 90% band of that difference",
         lambda x: _band(x["books"][key].get("diff_vs_row1_ci90")))


def render_markdown(r: dict) -> str:
    cov, ind = r["coverage"], r["indicators"]
    mk = r.get("market", "asx")
    MK = mk.upper()
    rows = [str(x) for x in r["rows_run"]]
    R = r["rows"]
    L = []
    L.append(f"# Decision-pack ablation, {MK}: the four-row test of the 2026-12-02 pack "
             f"(hc4-3 candidates)")
    L.append("")
    if cov.get("source") == "fetch":
        sample_txt = (f"{cov['sampled']} {MK} names from the live universe (the decision "
                      f"replay's even-stride sample of {cov['eligible']} eligible, funds/REITs "
                      f"out), priced through data.fetch over {cov.get('period')}; "
                      f"{cov.get('priced')} priced")
    else:
        sample_txt = (f"{cov['sampled']} {MK} names from the committed archive (sha1-sorted, of "
                      f"{cov['eligible']} eligible live-universe names; "
                      f"{cov.get('splice_suspect_skipped', 0)} splice_suspect, "
                      f"{cov.get('funds_skipped')} funds and "
                      f"{cov.get('off_universe_skipped', 0)} off-universe (ETFs etc.) skipped)")
    L.append(f"Generated {r['generated_at']} by `scripts/decision_pack_diff.py`. Sample: "
             f"{sample_txt}; {cov['replayed']} replayed, bars {cov['first_bar']} .. "
             f"{cov['last_bar']} (median {cov['median_bars']} bars/name). Book caps at live "
             f"slot pressure: {r['slot_scale']['max_open_total']} open / "
             f"{r['slot_scale']['max_per_sector']} per sector (share {r['slot_scale']['share']}). "
             f"Runtime {r['runtime_s']['total']:.0f}s with {r['workers']} workers.")
    L.append("")
    L.append("Caveats: split/dividend ADJUSTED daily bars, and a SURVIVOR-BIASED sample (names "
             "delisted before the data began are absent); every fill is the replay's, at the "
             "NEXT OPEN after the signal bar; one observation per day, so the live bot's hourly "
             "marks are approximated by the daily bar. Bootstrap bands resample trades "
             f"({r['boot']['draws']} draws, seed {r['boot']['seed']}); the difference band "
             "resamples each row on its own (paired by nothing), so it is a ROUGH band, wider "
             "than a paired one. None of this is a verdict.")
    L.append("")
    L.append("**Correction to the first diff report.** Its trades section ran the replay's own "
             "OHLC stop-first book (`vivek_parity._mark_bar`) in BOTH arms: "
             "`VIVEK_BOT_INTRABAR_MARKS` changes only the LIVE bot, so the close-only vs "
             "intrabar difference was not in that row. Here the yardstick is explicit and the "
             "same across rows 1-4: the book's exits come from the live bot's own functions at "
             "daily resolution (Row 0: `vivek_journal._mark` on each close; rows 1-4: "
             "`init_ohlc_seen`, `_mark_intrabar` on each bar, then the close mark against "
             "`bar_start_stop`), the live 28-calendar-day pre-TP1 time stop at the close, and "
             "run_book's cooldown / one-per-company / sector / slot rules. The replay's OHLC "
             "model is kept as a reference table.")
    L.append("")
    L.append("Rows: 0 = every audit flag off (today's main; reference only: it differs from "
             "Row 1 in BOTH the ruler and the indicator seeding, so it is confounded by design); "
             "1 = honest baseline (INTRABAR + TV_SEED); 2 = 1 + FRESH_PIVOT; 3 = 1 + HTF_BINS; "
             "4 = 1 + both. Rows 1-4 also hold VIVEK_FORMING_UNTIL_BAR_FINAL and "
             "VIVEK_BOT_HOLIDAY_GATE on; neither can act on completed daily bars (no forming bar, "
             "no bar on a closed day), so they move nothing here."
             + (f" Audit flags added after this tool, held ON in rows 1-4: "
                f"{', '.join(r['unknown_flags_held_on'])}." if r.get("unknown_flags_held_on")
                else ""))
    L.append("")
    L.append(f"## 1. The ablation, live ruler (fill bar: `{r['entry_bar_default']}`)")
    L.append("")
    _book_table(L, r, rows, "live", with_signals=True)
    L.append("")
    L.append("End of data: a trade still open on the last bar is closed at the last close "
             "(`vivek_backtest._force_close`), so its R is a MARK, not a realized exit, and "
             "it is counted in the win rate, avg R, total R and drawdown above. "
             "`_force_close` labels a runner already past TP1 `trail` (`target` after TP3), "
             "so `exits: eod` counts only the pre-TP1 ones; the 'still open at the end of "
             "data' line counts them all. (The decision replay writes these as OPEN rows.) "
             "The 'closed trades only' line is the same book with those trades left out: "
             "read the two side by side, the mark-inclusive figure is not a realized one.")
    L.append("")
    L.append("Reading: Row 2 - Row 1 is the fresh-pivot rule alone, Row 3 - Row 1 the "
             "completed-HTF-bins rule alone, Row 4 - Row 1 both; every one of rows 1-4 is "
             "measured with the same live intrabar ruler, so the ruler cannot explain a "
             "difference between them.")
    L.append("")
    L.append("### Reference: the replay's own OHLC book on the same rows")
    L.append("")
    L.append("`run_book` with no hook: `_mark_bar` stop-first on the whole bar, a stop filling at "
             "the bar's worst print (a long's LOW; the house line re-prices it at the stop, or "
             "the open on a gap).")
    L.append("")
    _book_table(L, r, rows, "replay", with_signals=False)
    L.append("")
    L.append("## 2. The fill bar: whole_bar vs post_fill (rows 1 and 4)")
    L.append("")
    ec = r.get("entry_bar") or {}
    if not ec:
        L.append("Not run (rows 1/4 not requested, or --no-entry-bar).")
    else:
        cols = [(x, eb) for x in ec for eb in ENTRY_BARS]
        L.append("| | " + " | ".join(f"Row {x} {eb}" for x, eb in cols) + " |")
        L.append("|---|" + "---:|" * len(cols))
        for label, fn in (("trades", lambda s: str(s["n"])),
                          ("win rate", lambda s: _pc(s["win_rate"])),
                          ("avg R / trade", lambda s: _f(s["mean_r"])),
                          ("total R", lambda s: _f(s["total_r"], "{:+.2f}")),
                          ("max drawdown (R)", lambda s: _f(s["max_dd_r"], "{:.2f}")),
                          ("exits: stop", lambda s: str(_exits(s, "stop")))):
            L.append(f"| {label} | " + " | ".join(fn(ec[x][eb]) for x, eb in cols) + " |")
        L.append("")
        for x, c in ec.items():
            L.append(f"- Row {x}: post_fill minus whole_bar avg R {_f(c['diff_mean_r'])}, rough "
                     f"90% band {_band(c['diff_ci90'])} -> "
                     + ("MATERIAL" if c["material"] else "not material")
                     + f" (rule: |difference| >= {MATERIAL_R:.2f}R or the band excludes 0).")
    L.append("")
    L.append("## 3. Signals: each row vs Row 1 (replay phase 1, matched by symbol + bar + "
             "timeframe)")
    L.append("")
    sd = r.get("signal_deltas_vs_row1") or {}
    L.append("A level counts as moved past a 1e-9 relative tolerance; INDICATOR_TV_SEED (Row 0 vs "
             "Row 1) moves early-series ATR/RSI by small amounts (section 5), which can show here "
             "as stop/TP1 moves of no practical size.")
    L.append("")
    L.append("| | " + " | ".join(f"Row {x}" for x in rows) + " |")
    L.append("|---|" + "---:|" * len(rows))
    for c in R[rows[0]]["signals"]["cells"]:
        L.append(f"| cell {c} | " + " | ".join(str(R[x]["signals"]["cells"][c]) for x in rows)
                 + " |")
    for t in sorted({t for x in rows for t in R[x]["signals"]["triggers"]}):
        L.append(f"| trigger {t} | " + " | ".join(str(R[x]["signals"]["triggers"].get(t, 0))
                                                 for x in rows) + " |")
    L.append("")
    for x, d in sd.items():
        L.append(f"- Row {x} vs Row 1: {d['removed']} plans removed, {d['added']} added, "
                 f"{d['matched']} in both ({d['changed_entry']} with a moved entry, "
                 f"{d['changed_stop_or_tp1_only']} with only the stop/TP1 moved, "
                 f"{d['changed_trigger']} with a different trigger)"
                 + (": " + ", ".join(f"{k} {v}" for k, v in d["by_cell"].items())
                    if d["by_cell"] else "") + ".")
    L.append("")
    L.append("## 4. Same trades, three rulers (Row 1's replay-book trades)")
    L.append("")
    lm = r.get("same_trades")
    if not lm:
        L.append("Row 1 not run.")
    else:
        L.append("Each of Row 1's replay-book trades re-opened at the same fill and managed "
                 "close-only (`_mark` on each close) and intrabar (`manage_live`), beside the "
                 "replay's OHLC result: the RULER alone, on identical entries.")
        L.append("")
        L.append("| | replay OHLC | close-only daily | intrabar daily |")
        L.append("|---|---:|---:|---:|")
        ro, co, ib = lm["replay_ohlc"], lm["close_only"], lm["intrabar"]
        L.append(f"| trades | {ro['n']} | {co['n']} | {ib['n']} |")
        for k in sorted(set(ro["exits"]) | set(co["exits"]) | set(ib["exits"])):
            L.append(f"| exits: {k} | {_exits(ro, k)} | {_exits(co, k)} | {_exits(ib, k)} |")
        L.append(f"| {EOD_LINE} | {_eod_txt(ro)} | {_eod_txt(co)} | {_eod_txt(ib)} |")
        L.append(f"| {CLOSED_LINE} | {_closed_txt(ro)} | {_closed_txt(co)} | {_closed_txt(ib)} |")
        L.append(f"| win rate | {_pc(ro['win_rate'])} | {_pc(co['win_rate'])} | "
                 f"{_pc(ib['win_rate'])} |")
        L.append(f"| avg R | {_f(ro['mean_r'])} | {_f(co['mean_r'])} | {_f(ib['mean_r'])} |")
        L.append(f"| avg R, replay house stop fill | {_f(lm['replay_ohlc_house']['mean_r'])} | - | - |")
        L.append(f"| total R | {_f(ro['total_r'], '{:+.2f}')} | {_f(co['total_r'], '{:+.2f}')} | "
                 f"{_f(ib['total_r'], '{:+.2f}')} |")
        L.append(f"| max drawdown (R) | {_f(ro['max_dd_r'], '{:.2f}')} | "
                 f"{_f(co['max_dd_r'], '{:.2f}')} | {_f(ib['max_dd_r'], '{:.2f}')} |")
        ev = lm.get("intrabar_events") or {}
        L.append("")
        L.append("Intrabar events: " + (", ".join(f"{k} {v}" for k, v in sorted(ev.items()))
                                        or "none")
                 + " (gap_stop = the open gapped through the stop; stop = a new low at/through it).")
    L.append("")
    L.append("## 5. Indicator seeding (INDICATOR_TV_SEED), old vs new")
    L.append("")
    L.append(f"Warm-up = bars N..N+{WARMUP_SPAN} from each series start (N = the period); mature "
             f"= bars >= {MATURE_FROM}. Relative = |new-old| / |new|.")
    L.append("")
    L.append("| indicator | window | n | max abs | p99 abs | max rel | p99 rel |")
    L.append("|---|---|---:|---:|---:|---:|---:|")
    for k in ("ATR14", "RSI14", "EMA20"):
        for w in ("warmup", "mature"):
            x = ind[k][w]
            L.append(f"| {k} | {w} | {x['n']} | {_f(x['max_abs'], '{:.3g}')} | "
                     f"{_f(x['p99_abs'], '{:.3g}')} | {_pc(x['max_rel'])} | {_pc(x['p99_rel'])} |")
    pd_ = ind.get("plan_dist_last_bar") or {}
    if pd_:
        worst = max(pd_.items(), key=lambda kv: kv[1]["max_rel"])
        L.append("")
        L.append("Last-bar plan distances (|level - entry| on the daily and weekly plans, only "
                 "INDICATOR_TV_SEED toggled, n = names with both plans): max relative change "
                 + ", ".join(f"{k} {v['max_rel']:.2e}" for k, v in pd_.items())
                 + (f"; largest {worst[0]}." if worst[1]["max_rel"] > 0 else "."))
    h = r["holidays"]
    L.append("")
    L.append("## 6. Bar-final clock (B2) and holiday gate (B4)")
    L.append("")
    L.append(holiday_sentence(h, cov.get("last_bar"), mk))
    if r["errors"]:
        L.append("")
        L.append(f"Errors ({len(r['errors'])}): " + "; ".join(r["errors"][:5]))
    L.append("")
    L.append("## What this says")
    L.append("")
    if "1" in R:
        b1 = R["1"]["books"]["live"]["stats"]
        L.append(f"- Row 1 (honest baseline, live intrabar ruler): {b1['n']} trades, avg R "
                 f"{_f(b1['mean_r'])} (90% band {_band(b1['ci90_mean_r'])}), total R "
                 f"{_f(b1['total_r'], '{:+.2f}')}, max drawdown {_f(b1['max_dd_r'], '{:.2f}')}R.")
        c1 = b1.get("closed") or {}
        L.append(f"- Row 1, closed trades only (the {int(b1.get('eod_forced') or 0)} still-open "
                 f"marks out): {int(c1.get('n') or 0)} trades, avg R {_f(c1.get('mean_r'))}, "
                 f"total R {_f(c1.get('total_r'), '{:+.2f}')}.")
        for x in rows:
            if x in ("0", "1"):
                continue
            bx = R[x]["books"]["live"]
            L.append(f"- Row {x} ({R[x]['label']}): {bx['stats']['n']} trades, avg R "
                     f"{_f(bx['stats']['mean_r'])}, {_f(bx.get('diff_vs_row1_mean'))} vs Row 1 "
                     f"(rough band {_band(bx.get('diff_vs_row1_ci90'))}).")
    if "0" in R:
        b0 = R["0"]["books"]["live"]["stats"]
        L.append(f"- Row 0 (reference, close-only, every flag off): {b0['n']} trades, avg R "
                 f"{_f(b0['mean_r'])}; not an ablation step (ruler and seeding both differ).")
    L.append("- One sample, one market, adjusted survivor-biased bars, next-open fills: a band "
             "that straddles 0 is no evidence either way. B2/B4 cannot show in daily bars.")
    L.append("")
    return "\n".join(L)


def parse_rows(text: str | None) -> tuple:
    """'0,1,4' -> (0, 1, 4); blank = every row; an unknown row is an error."""
    if not text or not str(text).strip():
        return ALL_ROWS
    out = []
    for tok in str(text).replace(" ", "").split(","):
        if not tok:
            continue
        r = int(tok)
        if r not in ROW_DEFS:
            raise ValueError(f"--rows: unknown row {r} (0-4)")
        if r not in out:
            out.append(r)
    if not out:
        raise ValueError("--rows: empty")
    return tuple(sorted(out))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--market", choices=MARKETS, default="asx")
    ap.add_argument("--source", choices=("archive", "fetch"), default=None,
                    help="archive (committed bars; the ASX default) or fetch (data.fetch; "
                         "the NASDAQ default)")
    ap.add_argument("--period", default="5y", help="history depth for --source fetch")
    ap.add_argument("--limit", type=int, default=0, help="names (0 = every eligible name)")
    ap.add_argument("--rows", default="0,1,2,3,4", help="comma list of rows to run (0-4)")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--draws", type=int, default=BOOT_DRAWS)
    ap.add_argument("--no-entry-bar", action="store_true",
                    help="skip the second fill-bar setting on rows 1 and 4")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", default=None, help="also write the raw numbers here")
    ap.add_argument("--archive", default=None)
    a = ap.parse_args(argv)
    rows = parse_rows(a.rows)
    source = a.source or ("archive" if a.market == "asx" else "fetch")
    out_default = ROOT / "docs" / ("DECISION_PACK_DIFF.md" if a.market == "asx"
                          else f"DECISION_PACK_DIFF.{a.market}.md")
    outp = pathlib.Path(a.out) if a.out else out_default
    with tempfile.TemporaryDirectory(prefix="pack-diff-") as tmp:
        if source == "fetch":
            sample, cov = fetch_sample(a.market, a.limit or None, a.period, pathlib.Path(tmp))
        else:
            archive = pathlib.Path(a.archive) if a.archive else ROOT / "data" / "history" / a.market
            if not archive.is_dir():
                print(f"decision_pack_diff: no archive at {archive} - use --source fetch")
                return 2
            sample, cov = select_sample(archive, a.limit or None, market=a.market)
        if not sample:
            print("decision_pack_diff: empty sample - nothing to run")
            return 2
        r = run_ablation(sample, cov, a.market, max(1, a.workers), rows,
                         entry_bars=not a.no_entry_bar, draws=max(100, a.draws))
    md = render_markdown(r)
    from scanner.output import write_json
    tmpf = outp.with_suffix(outp.suffix + ".tmp")
    tmpf.write_text(md, encoding="utf-8")
    os.replace(tmpf, outp)
    if a.json:
        raw = {k: v for k, v in r.items() if k != "_taken"}
        raw["taken"] = r["_taken"]
        write_json(pathlib.Path(a.json), raw)
    print(f"decision_pack_diff: {a.market} {r['coverage']['replayed']} names, rows "
          f"{','.join(str(x) for x in r['rows_run'])}, {r['runtime_s']['total']:.0f}s -> {outp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
