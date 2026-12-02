"""Decision-pack diff: the MAIN-EQUIVALENT arm vs the PACK arm on the same bars.

hc4-3 candidate tooling (audit 2026-12-02, item 7). READ-ONLY and OFFLINE:
nothing here fetches, and nothing writes outside ``--out`` / ``--json``.

Every behaviour change of the 2026-12-02 audit sits behind its own boolean in
scanner/config.py (the "Audit 2026-12-02" blocks). This script runs the SAME
engine paths twice over the SAME committed bars:

  * MAIN arm -- every audit flag False (byte-for-byte today's main behaviour;
    tests/test_decision_pack_diff.py pins that against the pre-pack code);
  * PACK arm -- every audit flag True.

The flags are set by assigning ``scanner.config`` attributes inside each
worker PROCESS (spawn context, one pool per arm), so no cached state crosses
arms. Every flag is read at call time by the engine.

What it measures (ASX only -- ``data/history/asx`` is the one multi-year
corpus committed; adjusted daily bars, survivor-biased: names that delisted
before the archive started are absent):

  1. Signals: the decision replay's phase 1 (``vivek_parity.symbol_signals``,
     the live engine on every candidate bar) per arm -- armed A/A+ signal
     counts, per bot cell, per trigger type, and how many armed plans the pack
     removed / added / moved (matched by symbol + bar + timeframe).
  2. Trades: ``vivek_parity.run_book`` per arm at live slot pressure
     (``replay_stats.slot_scale``, as the decision replay runs).
  3. The LIVE mark model: the replay is already OHLC stop-first, so the pack
     arm's taken trades are re-simulated once with a close-only daily mark
     (main's live model, approximated: live marks hourly) and once with the
     new intrabar model (``vivek_journal._mark_intrabar`` + ``ohlc_seen``,
     one observation per day = the daily bar).
  4. Indicator seeding (INDICATOR_TV_SEED): ATR(14), RSI(14), EMA(20) old vs
     new on the warm-up window and the mature window, and the effect on the
     engine's ATR-based stop/TP distances at the last bar.
  5. Bar-final clock + holiday gate: invisible in a daily-bar replay; the
     report counts sample dates on MARKET_HOLIDAYS instead.

Usage:
  python scripts/decision_pack_diff.py [--limit 150] [--workers N]
         [--out DECISION_PACK_DIFF.md] [--json raw.json] [--archive DIR]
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
CELLS = (("1W", "reclaim"), ("1W", "break"), ("3D", "reclaim"), ("1D", "break"))
WARMUP_SPAN = 50          # warm-up window: bars N..N+50 from the series start
MATURE_FROM = 300         # mature window: bars >= 300
# MARKET_HOLIDAYS covers full-day closures from this date (config's comment).
HOLIDAY_TABLE_FROM = "2026-09-01"
# Fixed-date ASX closures in every year (a sanity count over the whole sample).
FIXED_CLOSURES = ("12-25", "12-26", "01-01")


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


# ── data ──────────────────────────────────────────────────────────────────────

def _hash_key(symbol: str) -> str:
    return hashlib.sha1(symbol.encode("utf-8")).hexdigest()


def load_frame(path: str | pathlib.Path):
    """An archive file as the engine's daily frame (DatetimeIndex, OHLCV)."""
    import pandas as pd
    d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    f = pd.DataFrame(d.get("bars") or [], columns=["Date", "Open", "High", "Low", "Close", "Volume"])
    f.index = pd.to_datetime(f.pop("Date"))
    f.index.name = None
    return f.astype("float64")


def select_sample(archive: pathlib.Path, limit: int | None,
                  universe: dict | None = None) -> tuple[list[dict], dict]:
    """The deterministic sample: archive names, splice_suspect files, funds and
    names outside the live ASX universe skipped (counted), sorted by
    sha1(symbol), the first ``limit``.

    Off-universe names (ETFs such as A200/EX20/VAP) are never scanned live, and
    with no universe name the bot's fund matcher only sees the bare ticker and
    would let them through. ``universe`` None = read data/universe_cache/asx.json;
    an empty dict (or an unreadable cache) disables the universe filter."""
    from scanner.broker.vivek_bot import _is_fund_or_reit
    if universe is None:
        universe = {}
        ucache = ROOT / "data" / "universe_cache" / "asx.json"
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
        eligible.append({"symbol": sym, "path": str(p), "name": name, "sector": sector})
    eligible.sort(key=lambda e: _hash_key(e["symbol"]))
    sample = eligible[:limit] if limit else eligible
    universe_n = sum(1 for u in uni.values()
                     if not _is_fund_or_reit({"name": u.get("name"), "sector": u.get("sector")}))
    return sample, {"archive_files": len(files), "splice_suspect_skipped": splice,
                    "funds_skipped": funds, "off_universe_skipped": off_universe, "eligible": len(eligible), "sampled": len(sample),
                    "live_universe": universe_n or len(eligible)}


# ── worker jobs (each runs in an arm's process with its flags set) ────────────

def _init_arm(flags: dict) -> None:
    set_flags(flags)
    import logging
    logging.getLogger("vivek_parity").setLevel(logging.WARNING)


def _phase1_job(item: dict):
    from scanner import vivek_parity as vp
    try:
        df = load_frame(item["path"])
        s = vp.symbol_signals(df, "asx", item["symbol"], item["name"], item["sector"])
        return s, None, (str(df.index[0].date()), str(df.index[-1].date()), len(df)) if len(df) else None
    except Exception as e:      # one bad file never costs the run
        return None, f"{item['symbol']}: {type(e).__name__}: {e}", None


def _book_job(args):
    series, caps, resim = args
    from scanner import vivek_parity as vp
    book = vp.run_book(series, vp.baseline_rules(), **caps)
    out = {"taken": [_slim(t) for t in book["taken"]], "skipped": book["skipped"],
           "gated": book["gated"], "peak_open": book["peak_open"],
           "max_open_total": book["max_open_total"], "max_per_sector": book["max_per_sector"]}
    if resim:
        out["live_model"] = resim_live_models(series, book["taken"])
    return out


def _indicator_job(item: dict):
    """Old vs new seeding on one series (flags otherwise as the arm set them)."""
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


# ── trade helpers ─────────────────────────────────────────────────────────────

_SLIM = ("symbol", "timeframe", "entry_type", "entry_date", "exit_date", "exit_reason",
         "entry", "stop", "initial_stop", "risk", "realized_r", "realized_r_house",
         "signal_date", "grade", "tp1_hit")


def _slim(t: dict) -> dict:
    return {k: t.get(k) for k in _SLIM}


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
    return {"n": n,
            "win_rate": round(sum(1 for r in rs if r > 0) / n, 4) if n else None,
            "mean_r": round(sum(rs) / n, 4) if n else None,
            "total_r": round(sum(rs), 3),
            "exits": dict(sorted(reasons.items())),
            "avg_hold_days": round(sum(holds) / len(holds), 2) if holds else None}


def _one_row_frame(day: str, o: float, h: float, l: float, c: float):
    import pandas as pd
    return pd.DataFrame({"Open": [o], "High": [h], "Low": [l], "Close": [c]},
                        index=pd.DatetimeIndex([pd.Timestamp(day)]))


def resim_live_models(series: list, taken: list[dict]) -> dict:
    """Re-simulate taken trades under the LIVE mark models, one observation
    per day (the daily bar): (a) close-only (``_mark`` on each close: main's
    live model at daily resolution) and (b) intrabar (``_mark_intrabar`` on
    the bar's new extremes, then the close mark). The fill is the replay's
    (next open, ``_open_at_fill``); the time stop is the live one (held >
    VIVEK_BOT_MAX_HOLD_DAYS calendar days, pre-TP1, at the close); the end of
    data force-closes at the last close as the replay does."""
    from scanner import config, vivek_parity as vp
    from scanner.vivek_backtest import _force_close
    from scanner.vivek_journal import (_close_remaining, _mark, _mark_intrabar, costs_for,
                                       init_ohlc_seen, intrabar_bar)
    by_sym = {s.symbol: s for s in series}
    rules = vp.baseline_rules()
    max_hold = int(config.VIVEK_BOT_MAX_HOLD_DAYS or 0)
    out = {"close_only": [], "intrabar": [], "replay": [], "events": Counter()}
    for t in taken:
        s = by_sym.get(t["symbol"])
        if s is None:
            continue
        rec_by_j = {j: rec for j, rec in s.signals}
        j = next((jj for jj in rec_by_j if s.iso(jj) == t.get("signal_date")), None)
        if j is None:
            continue
        out["replay"].append(_slim(t))
        costs = costs_for(s.market)
        n = len(s.days)
        for model in ("close_only", "intrabar"):
            tr, _code = vp._open_at_fill(s, j, rec_by_j[j], t["timeframe"], rules)
            if tr is None:
                continue
            k0 = j + 1
            for k in range(k0, n):
                day = s.iso(k)
                o, h, l, c = (float(s.o[k]), float(s.h[k]), float(s.l[k]), float(s.c[k]))
                if model == "intrabar":
                    frame = _one_row_frame(day, o, h, l, c)
                    if k == k0:
                        init_ohlc_seen(tr, frame, day)      # the fill bar counts as seen
                    else:
                        bar = intrabar_bar(frame, day)
                        if bar is not None:
                            ev = _mark_intrabar(tr, bar, day, costs)
                            if ev:
                                out["events"][ev] += 1
                if tr["status"] == "open" and math.isfinite(c) and c > 0:
                    _mark(tr, c, day, costs)
                if (tr["status"] == "open" and max_hold > 0 and not tr.get("tp1_hit")
                        and vp._held_days(tr, day) > max_hold):
                    _close_remaining(tr, c, day, "time", costs, exit_reason="time")
                if tr["status"] == "open" and k == n - 1:
                    _force_close(tr, c, day, costs)
                if tr["status"] != "open":
                    break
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
    6 dp). Equal digests = the same signals and the same book."""
    sig = [[s.symbol, s.iso(j), rec] for s in sorted(series, key=lambda x: x.symbol)
           for j, rec in s.signals]
    tr = [_slim(t) for t in taken]
    blob = json.dumps(_canon({"signals": sig, "taken": tr}), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def arm_in_process(items: list[dict], flags: dict, caps: dict) -> tuple[list, dict]:
    """One arm in THIS process (flags set, then restored): (series, book)."""
    from scanner import vivek_parity as vp
    with flags_set(flags):
        series = [r[0] for r in (_phase1_job(it) for it in items) if r[0] is not None]
        book = vp.run_book(series, vp.baseline_rules(), **caps)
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


def _run_arm(name: str, flags: dict, sample: list[dict], workers: int, caps: dict,
             resim: bool, indicators: bool) -> dict:
    t0 = time.time()
    errors, spans, series = [], [], []
    ind_parts = []
    if workers > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx,
                                 initializer=_init_arm, initargs=(flags,)) as ex:
            res = list(ex.map(_phase1_job, sample, chunksize=1))
            t1 = time.time()
            book = ex.submit(_book_job, ([r[0] for r in res if r[0] is not None], caps,
                                         resim)).result()
            if indicators:
                ind = list(ex.map(_indicator_job, sample, chunksize=2))
    else:
        with flags_set(flags):
            res = [_phase1_job(it) for it in sample]
            t1 = time.time()
            book = _book_job(([r[0] for r in res if r[0] is not None], caps, resim))
            ind = [_indicator_job(it) for it in sample] if indicators else []
    for s, err, span in res:
        if err:
            errors.append(err)
        if s is not None:
            series.append(s)
        if span:
            spans.append(span)
    if indicators:
        for part, err in ind:
            if err:
                errors.append(err)
            elif part:
                ind_parts.append(part)
    return {"name": name, "flags": flags, "series": series, "errors": errors, "spans": spans,
            "book": book, "indicator_parts": ind_parts,
            "engine_calls": sum(s.evaluated for s in series),
            "phase1_s": round(t1 - t0, 1), "total_s": round(time.time() - t0, 1)}


def run_diff(archive: pathlib.Path, limit: int | None, workers: int = 1,
             flags: list[str] | None = None) -> dict:
    """The core: both arms over the same sample. Returns the raw numbers."""
    from scanner import config, replay_stats
    t0 = time.time()
    flags = flags or discover_flags()
    sample, cov = select_sample(pathlib.Path(archive), limit)
    scale = replay_stats.slot_scale({"asx": {"symbols": len(sample),
                                             "universe": cov["live_universe"]}})
    caps = {"max_total": scale["max_open_total"], "max_sector": scale["max_per_sector"]}
    main = _run_arm("main", arm_flags(False, flags), sample, workers, caps, resim=False,
                    indicators=True)
    pack = _run_arm("pack", arm_flags(True, flags), sample, workers, caps, resim=True,
                    indicators=False)
    holidays = set((config.MARKET_HOLIDAYS.get("asx") or {}))
    hol_hits, in_window, fixed = Counter(), 0, 0
    lo_cov = HOLIDAY_TABLE_FROM
    hi_cov = str(getattr(config, "MARKET_HOLIDAYS_COVERED_THROUGH", "9999-12-31"))
    for s in main["series"]:
        for k in range(len(s.days)):
            d = s.iso(k)
            if lo_cov <= d <= hi_cov:
                in_window += 1
            if d in holidays:
                hol_hits[d] += 1
            if d[5:] in FIXED_CLOSURES:
                fixed += 1
    starts = sorted(sp[0] for sp in main["spans"])
    ends = sorted(sp[1] for sp in main["spans"])
    lm = pack["book"].get("live_model") or {}
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    out = {
        "generated_at": now.isoformat(timespec="seconds"),
        "flags": flags,
        "coverage": {**cov, "replayed": len(main["series"]),
                     "first_bar": starts[0] if starts else None,
                     "last_bar": ends[-1] if ends else None,
                     "median_bars": sorted(sp[2] for sp in main["spans"])[len(main["spans"]) // 2]
                     if main["spans"] else None},
        "slot_scale": {"max_open_total": caps["max_total"], "max_per_sector": caps["max_sector"],
                       "share": scale.get("share")},
        "signals": {"main": signal_counts(main["series"]), "pack": signal_counts(pack["series"]),
                    "delta": signal_delta(flatten_signals(main["series"]),
                                          flatten_signals(pack["series"]))},
        "trades": {a["name"]: {"stats": trade_stats(a["book"]["taken"]),
                               "stats_house": trade_stats(a["book"]["taken"], "realized_r_house"),
                               "skipped": a["book"]["skipped"], "gated": a["book"]["gated"],
                               "peak_open": a["book"]["peak_open"]}
                   for a in (main, pack)},
        "live_model": {"replay_ohlc": trade_stats(lm.get("replay") or []),
                       "replay_ohlc_house": trade_stats(lm.get("replay") or [], "realized_r_house"),
                       "close_only": trade_stats(lm.get("close_only") or []),
                       "intrabar": trade_stats(lm.get("intrabar") or []),
                       "intrabar_events": lm.get("events") or {}},
        "indicators": _indicator_summary(main["indicator_parts"]),
        "holidays": {"sample_bar_dates_on_market_holidays": sum(hol_hits.values()),
                     "dates": sorted(hol_hits), "bars_in_holiday_table_window": in_window,
                     "table_from": lo_cov, "table_through": hi_cov,
                     "first_listed_asx_holiday": min(holidays) if holidays else None,
                     "upcoming_asx_holidays": upcoming_holidays(holidays, today),
                     "bars_on_fixed_closures_any_year": fixed},
        "errors": main["errors"] + pack["errors"],
        "runtime_s": {"main_phase1": main["phase1_s"], "main_total": main["total_s"],
                      "pack_phase1": pack["phase1_s"], "pack_total": pack["total_s"],
                      "total": round(time.time() - t0, 1)},
        "engine_calls": {"main": main["engine_calls"], "pack": pack["engine_calls"]},
        "digest": {"main": arm_digest(main["series"], main["book"]["taken"]),
                   "pack": arm_digest(pack["series"], pack["book"]["taken"])},
        "sample_symbols": [it["symbol"] for it in sample],
        "caps": caps,
        "workers": workers,
    }
    out["_taken"] = {"main": main["book"]["taken"], "pack": pack["book"]["taken"]}
    return out


# ── markdown ──────────────────────────────────────────────────────────────────

def _f(v, fmt="{:+.3f}") -> str:
    return "-" if v is None else fmt.format(v)


def _pc(v) -> str:
    return "-" if v is None else f"{100 * v:.1f}%"


def _exits(st: dict, key: str) -> int:
    return int((st.get("exits") or {}).get(key, 0))


def upcoming_holidays(holidays, today: str, n: int = 3) -> list:
    """The first `n` listed closures on or after `today` (ISO dates), read
    from MARKET_HOLIDAYS rather than typed, so the report never goes stale."""
    return sorted(d for d in holidays if d >= today)[:n]


def holiday_sentence(h: dict, last_bar) -> str:
    """Section 5's text, every clause read from the data: "after the archive
    ends" only when the first listed closure IS after the last sample bar,
    and the "next" closures from the report's `upcoming_asx_holidays`."""
    first = h.get("first_listed_asx_holiday")
    hits = h.get("sample_bar_dates_on_market_holidays") or 0
    if first is None:
        where = "the table lists no ASX closure"
    elif last_bar and first > last_bar:
        where = f"its first ASX closure is {first}, after the archive ends"
    else:
        where = (f"its first ASX closure is {first}, inside the archive's span"
                 + (f"; sample bars on a listed closure: {', '.join(h.get('dates') or [])}"
                    if hits else ""))
    nxt = h.get("upcoming_asx_holidays") or []
    tail = (f" (next listed: {', '.join(nxt)})" if nxt
            else " (no listed closure ahead in the table)")
    closed = ("there are no bars on closed days" if not hits
              else f"{hits} sample bars fall on a listed closure (a data artefact to check)")
    return (f"Not measurable in a daily-bar replay: every bar here is complete and {closed}. "
            f"Sample bar dates on MARKET_HOLIDAYS: {hits} (of "
            f"{h.get('bars_in_holiday_table_window')} sample bars inside the table's coverage "
            f"{h.get('table_from')} .. {h.get('table_through')}; {where}). "
            f"Sanity over every year: {h.get('bars_on_fixed_closures_any_year')} sample bars dated "
            f"25 Dec, 26 Dec or 1 Jan. Live, B2 stops a "
            f"16:00-16:40 Sydney scan reading the pre-auction print as final (the 16:10 hourly "
            f"ASX job); B4 stops fills, marks, stops and time stops at the prior close on a "
            f"holiday{tail}.")


def render_markdown(r: dict) -> str:
    cov, sig, tr, lm, ind = r["coverage"], r["signals"], r["trades"], r["live_model"], r["indicators"]
    from scanner import config
    # the rules exits (config.VIVEK_BOT_RULES_EXITS, the one definition) + the
    # replay's end-of-data close
    exit_rows = tuple(config.VIVEK_BOT_RULES_EXITS) + ("eod",)
    L = []
    L.append("# Decision-pack diff: main-equivalent vs pack (audit 2026-12-02, hc4-3 candidates)")
    L.append("")
    L.append(f"Generated {r['generated_at']} by `scripts/decision_pack_diff.py`. "
             f"Sample: {cov['sampled']} ASX names (sha1-sorted, of {cov['eligible']} eligible; "
             f"{cov['splice_suspect_skipped']} splice_suspect, {cov['funds_skipped']} funds and "
             f"{cov.get('off_universe_skipped', 0)} off-universe (ETFs etc.) "
             f"skipped), {cov['replayed']} replayed, bars {cov['first_bar']} .. {cov['last_bar']} "
             f"(median {cov['median_bars']} bars/name). Book caps at live slot pressure: "
             f"{r['slot_scale']['max_open_total']} open / {r['slot_scale']['max_per_sector']} per "
             f"sector (share {r['slot_scale']['share']}). Runtime {r['runtime_s']['total']:.0f}s "
             f"with {r['workers']} workers (engine calls main {r['engine_calls']['main']}, "
             f"pack {r['engine_calls']['pack']}).")
    L.append("")
    L.append("Arms: MAIN = every audit flag False (" + ", ".join(f"`{f}`" for f in r["flags"])
             + "); PACK = all True. Same bars, same engine, flags set per spawned process.")
    L.append("")
    L.append("Caveats: ASX only (the one multi-year corpus committed); the archive is "
             "survivor-biased (names delisted before it began are absent) and split/dividend "
             "ADJUSTED, so old prices are not the prints traded; one daily observation per bar, "
             "so the bar-final clock (B2) and the holiday gate (B4) cannot show here; the replay "
             "fills at the next open.")
    L.append("")
    m, p, d = sig["main"], sig["pack"], sig["delta"]
    L.append("## 1. Signals (replay phase 1: armed A/A+ plans on every candidate bar)")
    L.append("")
    L.append("| | main | pack | delta |")
    L.append("|---|---:|---:|---:|")
    L.append(f"| signal bars (A/A+, >=1 armed plan) | {m['signal_bars']} | {p['signal_bars']} | "
             f"{p['signal_bars'] - m['signal_bars']:+d} |")
    L.append(f"| armed plans | {m['armed_plans']} | {p['armed_plans']} | "
             f"{p['armed_plans'] - m['armed_plans']:+d} |")
    for c in list(m["cells"]):
        L.append(f"| cell {c} | {m['cells'][c]} | {p['cells'][c]} | {p['cells'][c] - m['cells'][c]:+d} |")
    for t in sorted(set(m["triggers"]) | set(p["triggers"])):
        a, b = m["triggers"].get(t, 0), p["triggers"].get(t, 0)
        L.append(f"| trigger {t} | {a} | {b} | {b - a:+d} |")
    L.append("")
    L.append(f"Matched by symbol + bar + timeframe: {d['removed']} plans removed, {d['added']} "
             f"added, {d['matched']} in both ({d['changed_entry']} with a moved entry, "
             f"{d['changed_stop_or_tp1_only']} with only the stop/TP1 moved, "
             f"{d['changed_trigger']} with a different trigger).")
    if d["by_cell"]:
        L.append("By timeframe/trigger: " + ", ".join(f"{k} {v}" for k, v in d["by_cell"].items()) + ".")
    L.append("")
    L.append("## 2. Trades (run_book, the decision replay's OHLC stop-first book)")
    L.append("")
    L.append("| | main | pack | delta |")
    L.append("|---|---:|---:|---:|")
    a, b = tr["main"]["stats"], tr["pack"]["stats"]
    ah, bh = tr["main"]["stats_house"], tr["pack"]["stats_house"]

    def dl(x, y, fmt="{:+.3f}"):
        return "-" if x is None or y is None else fmt.format(y - x)

    L.append(f"| trades taken | {a['n']} | {b['n']} | {b['n'] - a['n']:+d} |")
    wr = (None if a["win_rate"] is None or b["win_rate"] is None
          else f"{100 * (b['win_rate'] - a['win_rate']):+.1f} pp")
    L.append(f"| win rate | {_pc(a['win_rate'])} | {_pc(b['win_rate'])} | {wr or '-'} |")
    L.append(f"| mean realized_r | {_f(a['mean_r'])} | {_f(b['mean_r'])} | {dl(a['mean_r'], b['mean_r'])} |")
    L.append(f"| mean realized_r_house | {_f(ah['mean_r'])} | {_f(bh['mean_r'])} | "
             f"{dl(ah['mean_r'], bh['mean_r'])} |")
    L.append(f"| total R | {_f(a['total_r'], '{:+.2f}')} | {_f(b['total_r'], '{:+.2f}')} | "
             f"{dl(a['total_r'], b['total_r'], '{:+.2f}')} |")
    for k in exit_rows:
        L.append(f"| exits: {k} | {_exits(a, k)} | {_exits(b, k)} | {_exits(b, k) - _exits(a, k):+d} |")
    L.append(f"| avg hold (calendar days) | {_f(a['avg_hold_days'], '{:.1f}')} | "
             f"{_f(b['avg_hold_days'], '{:.1f}')} | {dl(a['avg_hold_days'], b['avg_hold_days'], '{:+.1f}')} |")
    L.append("")
    L.append("## 3. The live mark model (pack arm's taken trades, re-simulated)")
    L.append("")
    L.append("Same fills (next open). Close-only = `_mark` on each daily close (main's live "
             "model at DAILY resolution; live runs hourly, so this approximates it). Intrabar = "
             "`_mark_intrabar` on each day's new extremes (`ohlc_seen`, fill bar counted as "
             "seen), then the close mark. Live time stop (pre-TP1, held > 28 calendar days, at "
             "the close); end of data closes at the last close.")
    L.append("")
    L.append("| | replay OHLC | close-only daily | intrabar daily |")
    L.append("|---|---:|---:|---:|")
    ro, co, ib = lm["replay_ohlc"], lm["close_only"], lm["intrabar"]
    L.append(f"| trades | {ro['n']} | {co['n']} | {ib['n']} |")
    for k in exit_rows:
        L.append(f"| exits: {k} | {_exits(ro, k)} | {_exits(co, k)} | {_exits(ib, k)} |")
    L.append(f"| win rate | {_pc(ro['win_rate'])} | {_pc(co['win_rate'])} | {_pc(ib['win_rate'])} |")
    L.append(f"| mean R | {_f(ro['mean_r'])} | {_f(co['mean_r'])} | {_f(ib['mean_r'])} |")
    L.append(f"| mean R, replay house stop fill | {_f(lm['replay_ohlc_house']['mean_r'])} | - | - |")
    L.append(f"| total R | {_f(ro['total_r'], '{:+.2f}')} | {_f(co['total_r'], '{:+.2f}')} | "
             f"{_f(ib['total_r'], '{:+.2f}')} |")
    L.append(f"| avg hold | {_f(ro['avg_hold_days'], '{:.1f}')} | {_f(co['avg_hold_days'], '{:.1f}')} | "
             f"{_f(ib['avg_hold_days'], '{:.1f}')} |")
    ev = lm.get("intrabar_events") or {}
    L.append("")
    L.append("Intrabar events: " + (", ".join(f"{k} {v}" for k, v in sorted(ev.items())) or "none")
             + " (gap_stop = the open gapped through the stop; stop = a new low at/through it).")
    L.append("")
    L.append("## 4. Indicator seeding (INDICATOR_TV_SEED), old vs new")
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
    L.append("## 5. Bar-final clock (B2) and holiday gate (B4)")
    L.append("")
    L.append(holiday_sentence(h, (r.get("coverage") or {}).get("last_bar")))
    if r["errors"]:
        L.append("")
        L.append(f"Errors ({len(r['errors'])}): " + "; ".join(r["errors"][:5]))
    L.append("")
    L.append("## What this says")
    L.append("")
    sd = p["armed_plans"] - m["armed_plans"]
    L.append(f"- Signals: the pack removes {d['removed']} and adds {d['added']} armed plans "
             f"(net {sd:+d} of {m['armed_plans']}) and moves the entry of {d['changed_entry']}; "
             f"this run does not split the change by flag.")
    L.append(f"- Book: {a['n']} -> {b['n']} trades, mean R {_f(a['mean_r'])} -> {_f(b['mean_r'])} "
             f"(house {_f(ah['mean_r'])} -> {_f(bh['mean_r'])}), total R "
             f"{_f(a['total_r'], '{:+.2f}')} -> {_f(b['total_r'], '{:+.2f}')}; one ASX sample, no "
             f"significance test or noise band, so this is not a verdict.")
    L.append(f"- Live marks, same trades: stop exits {_exits(co, 'stop')} close-only vs "
             f"{_exits(ib, 'stop')} intrabar, mean R {_f(co['mean_r'])} vs {_f(ib['mean_r'])} "
             f"(replay OHLC {_f(ro['mean_r'])} worst print, "
             f"{_f(lm['replay_ohlc_house']['mean_r'])} house fill). The gap is how far the close-only paper book "
             f"can read from a resting-stop simulation, at daily resolution.")
    L.append(f"- Seeding: warm-up ATR differs by up to {_pc(ind['ATR14']['warmup']['max_rel'])} "
             f"(RSI {_pc(ind['RSI14']['warmup']['max_rel'])}); from bar {MATURE_FROM} the largest "
             f"relative difference is {ind['ATR14']['mature']['max_rel'] or 0:.1e} (ATR), and the "
             f"engine needs >= 220 bars, so its plans read the mature window.")
    L.append("- B2/B4 cannot show in daily bars; they change what a live scan sees between "
             "16:00 and the bar-final time, and on exchange holidays.")
    L.append("")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--limit", type=int, default=150)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--out", default=str(ROOT / "DECISION_PACK_DIFF.md"))
    ap.add_argument("--json", default=None, help="also write the raw numbers here")
    ap.add_argument("--archive", default=str(ROOT / "data" / "history" / "asx"))
    a = ap.parse_args(argv)
    r = run_diff(pathlib.Path(a.archive), a.limit or None, max(1, a.workers))
    md = render_markdown(r)
    from scanner.output import write_json
    outp = pathlib.Path(a.out)
    tmp = outp.with_suffix(outp.suffix + ".tmp")
    tmp.write_text(md, encoding="utf-8")
    os.replace(tmp, outp)
    if a.json:
        raw = {k: v for k, v in r.items() if k != "_taken"}
        raw["taken"] = r["_taken"]
        write_json(pathlib.Path(a.json), raw)
    print(f"decision_pack_diff: {r['coverage']['replayed']} names, "
          f"{r['runtime_s']['total']:.0f}s -> {outp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
