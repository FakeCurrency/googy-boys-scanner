"""Parity-mode VIVEK backtest + decision variants (simulation only).

Replays the LIVE bot lifecycle over history as ONE chronological book
across every market -- not the looser Insights walk-forward:

  * grades A/A+ (``VIVEK_BOT_GRADES``, grade_raw), long-only, funds excluded,
    and since hc4-3 the listed products the bot refuses
    (``VIVEK_BOT_EXCLUDE_PRODUCTS``; taken out of the draw, see
    ``vivek_backtest.sample_less_products``)
  * one plan per symbol via the bot's cell walk (``VIVEK_BOT_ENTRY_CELLS``:
    1W reclaim/break > 3D reclaim > 1D break; the trigger must sit in its cell)
  * the LEVEL gate (``VIVEK_BOT_LEVEL_TF_ALLOW``: weekly/3d, fail-closed)
  * live TP ladder + trail (same ``_mark`` / ``manage_position`` path)
  * pre-TP1 time-stop at ``VIVEK_BOT_MAX_HOLD_DAYS`` (28)
  * tradeability gates (min price, stop width) + ADV floor at the fill
  * global slot cap + one-per-symbol + per-market sector cap + stop cooldown
  * stamps ``level_tf``, ``entry_type``, ``hold_days``, ``mfe_r_at`` {5,10,14,21}
  * every stop is scored twice: the worst print (headline, as the 5.0
    backtest) and the house fill (``realized_r_house``, REFINE200 #146)

HOW (REFINE200 #150). Two phases. (1) Per symbol, every candidate bar is
evaluated ONCE and its armed plans recorded (``symbol_signals``) -- that does
not depend on any book, so it runs in parallel (``workers``). (2) ONE event
loop (``run_book``) walks every fill date of every market in order and asks the
book: a signal the book refuses leaves its symbol FLAT, so the next bar's
signal can still be taken -- what the live bot does on its next scan. The old
design replayed each symbol alone, one trade at a time, and applied the book
AFTERWARDS, so a trade the book rejected still held its symbol for its whole
life and hid every signal behind it (IS 150 such phantoms over 4,556
symbol-days, OOS 538 over 17,852) and re-entered within the stop cooldown only
for the book to refuse it.

hc4-2 (2 Nov) is mirrored too: a BREAK's R:R (and since hc4-4, 24 Dec, a
RECLAIM's: config.VIVEK_BOT_FILL_RECHECK_TRIGGERS) is re-measured from the fill
and refused under VIVEK_BOT_MIN_RR (``fill_rr``), one position per company
on a market (``dup_company``), and the sector cap counts GICS sectors (through
the bot's own ``_sector_key``). A day's candidates go in the live scan's order
(grade -> score -> R:R, scan.py) -- the replay used to take them weekly-first
and then alphabetically, which no live run ever did. The baseline also
shadow-runs every signal it refused for a full book once per episode, so
``ranking`` can say whether the bot's order picks the better trades.

Variants re-run phase 2 with ONE delta each -- entry filters and exit rules
alike, so a longer hold also blocks the entries it would really have blocked.
V13 to V17 (22 Dec 2026) are the ideas on the owner's decision list that had
never been replayed; like every variant they are simulation only, and with
their knobs at the defaults the baseline and V1 to V12 are what they were.
A variant PASSES only if R/slot-month improves overall, on ASX and NASDAQ and
on both time halves, the halves split at the BASELINE's median entry date
(REFINE200 #151). Live bot code is never imported for mutation -- only read.

CLI entry lives on ``python -m scanner.vivek_backtest --parity``.
"""

from __future__ import annotations

import datetime as dt
import heapq
import logging
import math
import os
import time
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config, replay_stats, vivek
from .broker.vivek_bot import _company_key, _is_fund_or_reit, _sector_key, size_position
from .exchange_data import period_days
from .replay_summary import exit_of
from .vivek_backtest import (
    EQUITY,
    LEVEL_TFS,
    _build_row,
    _candidate_mask,
    _force_close,
    _house_stop_fill,
    _mark_bar,
    _metrics,
    _sizing_basis,
    _turnover_series,
    cooldown_days,
    count_refused_products,
    data_source_caveat,
    fetch_market_frames,
    fx_rates,
    level_allow,
    level_ok,
    replay_params,
    sample_less_products,
)
from .vivek_journal import _close_remaining, _r_of, _snapshot, costs_for

log = logging.getLogger("vivek_parity")

MFE_DAYS = tuple(getattr(config, "VIVEK_PARITY_MFE_DAYS", (5, 10, 14, 21)))
# What a recorded signal keeps of each armed plan (everything _snapshot and
# the gates read). The rest of a plan (labels, notes) is display. sma_proxy:
# the plan's level stands on fewer than 200 of its own bars (V15 and the
# report's history table read it; the live rules do not).
_PLAN_KEYS = ("stop", "tp1", "tp2", "tp3", "scale", "entry", "rr", "entry_trigger",
              "trigger_bar", "structural_tps", "sma_proxy")
_EPOCH = dt.date(1970, 1, 1)


# ── rules ─────────────────────────────────────────────────────────────────────

Cells = tuple[tuple[str, tuple[str, ...]], ...]


@dataclass(frozen=True)
class ParityRules:
    """One complete lifecycle. Baseline mirrors live config; variants flip one knob."""
    name: str = "baseline"
    max_hold_days: int | None = None          # None → read live config; 0 → off
    early_cut_day: int | None = None          # calendar days; None = off
    early_cut_mfe: float | None = None        # cut if peak mfe_r still below this
    # V11: close pre-TP1 the first bar the adverse move reaches this many R
    mae_cut_r: float | None = None
    # None = the LIVE level gate (VIVEK_BOT_LEVEL_TF_ALLOW); () = gate off
    # (every level, as the config reads an empty allowlist); e.g. ("weekly",).
    level_tfs: tuple[str, ...] | None = None
    entry_types: tuple[str, ...] | None = None  # None = bot default (the cell table)
    grades: tuple[str, ...] | None = None       # None = config.VIVEK_BOT_GRADES
    cells: Cells | None = None                  # None = config.VIVEK_BOT_ENTRY_CELLS
    market_cells: tuple[tuple[str, Cells], ...] | None = None  # per-market cell override
    drop_markets: tuple[str, ...] = ()          # markets the variant does not trade
    # exit reasons that start the re-entry wait (live: a stop only). V12 adds
    # "time": the owner's untested idea of 22 Dec, replayed before it is used.
    cooldown_reasons: tuple[str, ...] = ("stop",)
    # V13: the whole position is sold, before or after TP1, at the first close
    # on or after this many calendar days. None = live (the pre-TP1 time stop).
    exit_all_day: int | None = None
    # V14: R:R is measured again at the fill on every setup. False = live (the
    # triggers in VIVEK_BOT_FILL_RECHECK_TRIGGERS only).
    fill_rr_every_setup: bool = False
    # V15: the cell walk passes over a plan whose level stands on fewer than
    # 200 of its own bars, as it passes over one no cell lists. False = live.
    full_history_only: bool = False
    # V16: the shares banked at TP1 / TP2 / TP3. None = the plan's own (live).
    tp_scale: tuple[float, ...] | None = None
    # V17: the stop set at the entry stands until TP2 is reached. False = live
    # (break-even once TP1 is booked).
    hold_stop_to_tp2: bool = False
    long_only: bool = True
    apply_adv_gate: bool = True
    apply_tradeability: bool = True

    def resolved_hold(self) -> int:
        if self.max_hold_days is None:
            return int(getattr(config, "VIVEK_BOT_MAX_HOLD_DAYS", 0) or 0)
        return int(self.max_hold_days or 0)

    def allowed_entry_types(self) -> set[str] | None:
        """Triggers a variant may take (any timeframe). None = the live cell
        table decides per timeframe (see _choose_plan)."""
        if self.entry_types is not None:
            return set(self.entry_types)
        return None

    def allowed_grades(self) -> tuple[str, ...]:
        if self.grades is not None:
            return tuple(self.grades)
        return tuple(getattr(config, "VIVEK_BOT_GRADES", ("A+",)) or ("A+",))

    def level_allow(self) -> tuple[str, ...]:
        if self.level_tfs is None:
            return level_allow()
        return tuple(str(x).strip().lower() for x in self.level_tfs)

    def cells_for(self, market: str) -> dict[str, tuple[str, ...]]:
        if self.market_cells is not None:
            per = dict(self.market_cells)
            if market in per:
                return dict(per[market])
        if self.cells is not None:
            return dict(self.cells)
        return _bot_cells()

    def trades_market(self, market: str) -> bool:
        return market not in (self.drop_markets or ())

    def kind(self) -> str:
        """"exit_rule" when the rules sell a position differently from live,
        "entry_rule" when they take other trades."""
        sells = (self.max_hold_days, self.early_cut_day, self.mae_cut_r,
                 self.exit_all_day, self.tp_scale)
        return "exit_rule" if self.hold_stop_to_tp2 or any(x is not None for x in sells) \
            else "entry_rule"


def baseline_rules() -> ParityRules:
    return ParityRules(name="baseline")


def _without_cell(cells: dict, tf: str, trigger: str) -> Cells:
    """The cell table with one (timeframe, trigger) cell removed (a timeframe
    left with no trigger drops out of the walk entirely)."""
    out = []
    for t, trigs in cells.items():
        keep = tuple(x for x in trigs if not (t == tf and x == trigger))
        if keep:
            out.append((t, keep))
    return tuple(out)


def variant_grid() -> list[ParityRules]:
    """One-delta variants. Names are stable keys in the decision pack.

    V1/V2 are exit rules (the time stop's own effect is V1 against the
    baseline); V3..V10 are entry rules. V5..V8 are the owner's 2026-10 decision
    questions: A+ only vs A/A+, the 3D reclaim cell (dropped from the live
    rules by hc4-3, so the variants put it BACK), drop ASX, and the 3D reclaim
    off the ASX only. V9..V11 are the next cycle's: no 1W break, the
    1D break on crypto only, and a cut at -0.5R adverse (an exit rule).
    V12..V17 are the owner's untested ideas of 22 Dec 2026: the wait after a
    time stop, out on day 14 whatever the trade did (V13, exit), the R:R
    check at every fill (V14, entry), no level on a short history (V15,
    entry), half banked at TP1 (V16, exit) and the entry stop kept until TP2
    (V17, exit)."""
    out: list[ParityRules] = []
    for d in getattr(config, "VIVEK_PARITY_V1_HOLD_DAYS", (42, 56, 0)):
        label = "off" if not d else f"{int(d)}d"
        out.append(ParityRules(name=f"V1_hold_{label}", max_hold_days=int(d)))
    for day, floor in getattr(config, "VIVEK_PARITY_V2_CUTS", ((10, 0.25), (10, 0.5), (14, 0.25), (14, 0.5))):
        out.append(ParityRules(
            name=f"V2_cut_d{int(day)}_mfe{floor:g}",
            early_cut_day=int(day),
            early_cut_mfe=float(floor),
        ))
    out.append(ParityRules(name="V3_weekly_level", level_tfs=("weekly",)))
    out.append(ParityRules(name="V4_break_only", entry_types=("break",)))
    out.append(ParityRules(name="V4_reclaim_break", entry_types=("reclaim", "break")))
    out.append(ParityRules(name="V5_aplus_only", grades=("A+",)))
    # hc4-3 (2026-12-22) dropped the 3D reclaim from the LIVE rules, so V6 and
    # V8 are read the other way round: the cell put back (hc4-2's table, walked
    # 1W > 3D > 1D), everywhere and off the ASX only. They show what the drop
    # costs or saves; the old "no 3D reclaim" names would now equal the baseline.
    with_3dr = _with_3d_reclaim(_bot_cells())
    out.append(ParityRules(name="V6_with_3d_reclaim", cells=with_3dr))
    out.append(ParityRules(name="V7_no_asx", drop_markets=("asx",)))
    out.append(ParityRules(name="V8_3d_reclaim_off_asx_only",
                           market_cells=(("nasdaq", with_3dr), ("crypto", with_3dr))))
    # The owner's "20 more" (2 Nov), next-cycle candidates #10, #11 and #5:
    # the one cell that loses across markets in the 10-year backtest, the 1D
    # break on stocks (negative there, positive on crypto), and an adverse cut.
    out.append(ParityRules(name="V9_no_1w_break", cells=_without_cell(_bot_cells(), "1W", "break")))
    no_1db = _without_cell(_bot_cells(), "1D", "break")
    out.append(ParityRules(name="V10_1d_break_crypto_only",
                           market_cells=(("asx", no_1db), ("nasdaq", no_1db))))
    for cut in getattr(config, "VIVEK_PARITY_MAE_CUTS", (0.5,)):
        out.append(ParityRules(name=f"V11_cut_mae{float(cut):g}", mae_cut_r=float(cut)))
    # 22 Dec 2026, "Replay first": the re-entry wait after a TIME stop as well
    # (live: 10 of 113 time stops were re-bought inside 7 days). Not a live rule.
    out.append(ParityRules(name="V12_wait_after_time_stop", cooldown_reasons=("stop", "time")))
    # 22 Dec 2026, the game plan's phase 4. None of these is a live rule.
    for day in config.VIVEK_PARITY_EXIT_ALL_DAYS:
        out.append(ParityRules(name=f"V13_exit_all_day{int(day)}", exit_all_day=int(day)))
    out.append(ParityRules(name="V14_min_rr_every_fill", fill_rr_every_setup=True))
    out.append(ParityRules(name="V15_full_history_level", full_history_only=True))
    out.append(ParityRules(name="V16_half_at_tp1",
                           tp_scale=tuple(config.VIVEK_PARITY_HALF_AT_TP1_SCALE)))
    out.append(ParityRules(name="V17_stop_holds_to_tp2", hold_stop_to_tp2=True))
    return out


# ── entry detection + management ──────────────────────────────────────────────

def _with_3d_reclaim(cells: dict) -> Cells:
    """`cells` with the 3D reclaim cell back in hc4-2's walk order (1W, 3D, 1D)."""
    out = {tf: tuple(v) for tf, v in cells.items()}
    out["3D"] = tuple(dict.fromkeys((*out.get("3D", ()), "reclaim")))
    order = ("1W", "3D", "1D")
    return tuple((tf, out[tf]) for tf in sorted(out, key=lambda t: order.index(t) if t in order else len(order)))


def _bot_cells() -> dict:
    cells = getattr(config, "VIVEK_BOT_ENTRY_CELLS", None)
    return {tf: tuple(trigs or ()) for tf, trigs in cells.items()} \
        if isinstance(cells, dict) and cells else {}


def _cell_of(tr: dict) -> str:
    return f"{tr.get('timeframe')} {tr.get('entry_type')}"


def _choose_plan(plans: dict, cells: dict, allowed: set[str] | None = None,
                 full_history: bool = False) -> tuple[str | None, dict | None]:
    """Mirror vivek_bot._pick_plan without importing private botside mutation
    surface: walk the CELL table (1W > 3D > 1D) and take the first armed,
    complete plan whose trigger the cell allows. `allowed`, when given by a
    variant, replaces the cell's trigger set on every timeframe.
    `full_history` (V15) passes over a plan whose level is not known to stand
    on a full 200 of its own bars; the walk goes on to the next one."""
    for tf, triggers in cells.items():
        p = plans.get(tf)
        if not p or not p.get("armed", True):
            continue
        if full_history and p.get("sma_proxy") is not False:
            continue
        if any(p.get(k) is None for k in ("stop", "tp1", "tp2", "tp3")):
            continue
        ok = set(allowed) if allowed is not None else set(triggers or ())
        if p.get("entry_trigger") not in ok:
            continue
        return tf, p
    return None, None


def _adv_series(df: pd.DataFrame, market: str) -> np.ndarray:
    """The 20-bar average dollar volume ending at each bar (NaN where unknown)."""
    try:
        if getattr(config.MARKETS[market], "volume_is_usd", False):
            dv = df["Volume"].astype(float)
        else:
            dv = df["Close"].astype(float) * df["Volume"].astype(float)
        out = dv.rolling(20, min_periods=1).mean().to_numpy(dtype=float)
    except Exception:
        return np.full(len(df), np.nan)
    out = np.where(out > 0, out, np.nan)
    if len(out):
        out[0] = np.nan
    return out


def _tradeability_ok(entry: float, stop: float, market: str) -> str | None:
    """Return skip code or None. Same thresholds as vivek_bot evaluate/plan."""
    if entry <= 0:
        return "bad_entry"
    pct = abs(entry - stop) / entry * 100.0
    hi = float(getattr(config, "VIVEK_BOT_MAX_STOP_PCT", 0) or 0)
    if hi > 0 and pct > hi:
        return "wide_stop"
    lo = float(getattr(config, "VIVEK_BOT_MIN_STOP_PCT", 0) or 0)
    if lo > 0 and pct < lo:
        return "stop_too_tight"
    floors = getattr(config, "VIVEK_BOT_MIN_PRICE", None) or {}
    floor = float(floors.get(market, floors.get("default", 0)) or 0)
    if floor > 0 and entry < floor:
        return "min_price"
    return None


def _adv_ok(adv: float | None, notional: float, market: str) -> str | None:
    if adv is None or adv <= 0:
        return None  # fail-open, same as live
    floors = getattr(config, "VIVEK_BOT_MIN_ADV", None) or {}
    min_adv = float(floors.get(market, floors.get("default", 0)) or 0)
    if min_adv > 0 and adv < min_adv:
        return "illiquid"
    max_pct = float(getattr(config, "VIVEK_BOT_MAX_NOTIONAL_PCT_ADV", 0) or 0)
    if max_pct > 0 and notional > adv * (max_pct / 100.0):
        return "size_vs_adv"
    return None


def _stamp_mfe_checkpoints(tr: dict, held: int, close: float | None = None) -> None:
    """Stamp peak MFE and day-close mark-to-market R at calendar checkpoints."""
    mfe = tr.get("mfe_r") or 0.0
    bucket = tr.setdefault("mfe_r_at", {})
    close_bucket = tr.setdefault("close_r_at", {})
    close_r = None
    if close is not None and tr.get("risk"):
        is_long = tr.get("direction") == "long"
        try:
            close_r = _r_of(float(close), float(tr["entry"]), float(tr["risk"]), is_long)
        except Exception:
            close_r = None
    for d in MFE_DAYS:
        key = str(d)
        if held >= d and key not in bucket:
            bucket[key] = round(float(mfe), 4)
        if held >= d and key not in close_bucket and close_r is not None:
            close_bucket[key] = round(float(close_r), 4)


def _held_days(tr: dict, day: str) -> int:
    try:
        return (dt.date.fromisoformat(day) - dt.date.fromisoformat(tr["entry_date"])).days
    except Exception:
        return 0


def _mae_cut(tr: dict, high: float, low: float, day: str, costs, rules: ParityRules,
             open_) -> bool:
    """V11: a pre-TP1 trade closes the first bar its adverse move reaches
    ``rules.mae_cut_r`` R. Adverse side first, as every stop here; the
    headline fills at the bar's worst print, the house twin at the cut level
    (or the open when the bar gapped through it) -- the stop conventions."""
    if not rules.mae_cut_r or tr["status"] != "open" or tr.get("tp1_hit"):
        return False
    risk = float(tr.get("risk") or 0)
    if not (risk > 0):
        return False
    is_long = tr["direction"] == "long"
    cut = float(rules.mae_cut_r)
    level = tr["entry"] - cut * risk if is_long else tr["entry"] + cut * risk
    if not ((low <= level) if is_long else (high >= level)):
        return False
    gross_at = tr.get("gross_r", tr.get("realized_r", 0.0)) or 0.0
    _close_remaining(tr, low if is_long else high, day, "mae_cut", costs)
    _house_stop_fill(tr, level, gross_at, open_, costs)
    return True


def _keep_entry_stop(tr: dict) -> None:
    """V17: between TP1 and TP2 the stop goes back to where the entry set it.

    The shared marking code moves it to break-even when it books TP1
    (vivek_bot.manage_position). This runs after the bar has been marked, so
    nothing inside a bar changes: the bar's low met the stop the trade carried
    INTO the bar before any target was looked at, and the next bar's low meets
    the stop put back here. Once TP2 is reached the stop is live's (TP1)."""
    if tr["status"] == "open" and tr.get("tp1_hit") and not tr.get("tp2_hit"):
        tr["stop"] = tr["initial_stop"]


def _parity_bar(tr: dict, high: float, low: float, close: float, day: str,
                costs, is_last: bool, rules: ParityRules, open_) -> None:
    if _mae_cut(tr, high, low, day, costs, rules, open_):
        return
    _mark_bar(tr, open_, high, low, day, costs)
    if rules.hold_stop_to_tp2:
        _keep_entry_stop(tr)

    held = _held_days(tr, day)
    if tr["status"] == "open":
        _stamp_mfe_checkpoints(tr, held, close)

    # V13: out on day N, before or after TP1. A stop or a target inside this
    # bar has already been booked above; what is left goes at the close, under
    # the time stop's own reason (so, like the time stop, it starts no wait).
    if tr["status"] == "open" and rules.exit_all_day is not None and held >= rules.exit_all_day:
        _close_remaining(tr, close, day, "time", costs)
        return

    # Early momentum cut (variant V2) — pre-TP1 only.
    if (tr["status"] == "open" and rules.early_cut_day and rules.early_cut_mfe is not None
            and not tr.get("tp1_hit") and held >= rules.early_cut_day):
        peak = float(tr.get("mfe_r") or 0.0)
        if peak < float(rules.early_cut_mfe):
            _close_remaining(tr, close, day, "early_cut", costs)
            return

    # Live time-stop: held > MAX_HOLD and still pre-TP1.
    max_hold = rules.resolved_hold()
    if (tr["status"] == "open" and max_hold > 0 and not tr.get("tp1_hit")
            and held > max_hold):
        _close_remaining(tr, close, day, "time", costs)
        return

    if tr["status"] == "open" and is_last:
        _force_close(tr, close, day, costs)


def _manage_parity_bar(tr: dict, high: float, low: float, close: float, day: str,
                       costs, is_last: bool, rules: ParityRules, open_: float | None = None) -> None:
    """Stop-first intrabar mark, then time-stop / early-cut, then eod force.
    ``open_`` feeds only the house-fill twin of a stop exit (REFINE200 #146);
    a time stop, a cut or the end of data is one fill under both rules."""
    if tr["status"] != "open":
        return
    _parity_bar(tr, high, low, close, day, costs, is_last, rules, open_)
    if tr["status"] == "closed":
        tr.setdefault("realized_r_house", tr.get("realized_r"))


# ── phase 1: every signal, per symbol (book-independent) ─────────────────────

@dataclass
class SymbolSeries:
    """One symbol's bars + every armed A/A+ signal it ever printed."""
    market: str
    symbol: str
    name: str
    sector: str
    days: np.ndarray                       # int64 days since 1970-01-01, one per bar
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    adv: np.ndarray                        # 20d ADV ending at each bar (NaN = unknown)
    signals: list = field(default_factory=list)   # [(bar j, record)]
    evaluated: int = 0                     # engine calls it took (runtime accounting)

    def iso(self, k: int) -> str:
        return (_EPOCH + dt.timedelta(days=int(self.days[k]))).isoformat()


def _iso_to_int(day: str) -> int:
    return (dt.date.fromisoformat(day) - _EPOCH).days


def symbol_signals(df: pd.DataFrame, market: str, symbol: str, name: str,
                   sector: str) -> SymbolSeries | None:
    """Phase 1. Evaluate the engine on EVERY candidate bar (liquid, near a 200
    SMA) and record each armed, complete plan of an A/A+ row -- independent
    of whether the symbol is held, because in the book that depends on every
    other symbol. A signal on the last bar is skipped (no next open to fill)."""
    if df is None or len(df) < config.VIVEK_MIN_HISTORY + 5:
        return None
    df = df[~df.index.duplicated(keep="last")].sort_index()
    n = len(df)
    days = np.array([(ts.date() - _EPOCH).days for ts in df.index], dtype=np.int64)
    s = SymbolSeries(market=market, symbol=symbol, name=name, sector=sector or "", days=days,
                     o=df["Open"].to_numpy(dtype=float), h=df["High"].to_numpy(dtype=float),
                     l=df["Low"].to_numpy(dtype=float), c=df["Close"].to_numpy(dtype=float),
                     adv=_adv_series(df, market))
    cand = _candidate_mask(df)
    turnover = _turnover_series(df, market)
    liq_min = config.MARKETS[market].liquidity_min
    for j in range(config.VIVEK_MIN_HISTORY, n - 1):
        if not (cand[j] and not (turnover[j] < liq_min)):
            continue
        s.evaluated += 1
        try:
            sig = vivek.evaluate(df.iloc[: j + 1])
        except Exception:
            sig = None
        if sig is None:
            continue
        row, plans, grade = _build_row(sig, df.iloc[: j + 1], symbol, name, sector)
        if not row or grade not in ("A+", "A") or not plans:
            continue
        armed = {tf: {k: p.get(k) for k in _PLAN_KEYS}
                 for tf, p in plans.items()
                 if p and p.get("armed")
                 and all(p.get(k) is not None for k in ("stop", "tp1", "tp2", "tp3"))}
        if not armed:
            continue
        s.signals.append((j, {"grade": grade, "dir": row["dir"], "level_tf": row.get("level_tf"),
                              "entry_types": list(row.get("entry_types") or []),
                              "score": row.get("score"), "rr": row.get("rr"),
                              "plans": armed}))
    return s


def _series_job(job: tuple):
    """Process-pool entry: (series | None, error text | None)."""
    df, market, symbol, name, sector = job
    try:
        return symbol_signals(df, market, symbol, name, sector), None
    except Exception as e:                     # one bad frame never costs the run
        return None, f"{symbol}: {type(e).__name__}: {e}"


def default_workers() -> int:
    return max(1, os.cpu_count() or 1)


def collect_series(market: str, frames: dict, meta: dict, workers: int = 1) -> list[SymbolSeries]:
    """Phase 1 over a market's frames, in parallel when ``workers`` > 1.

    Each symbol is independent, so this is the one place the replay can use
    more than one core -- it is also where nearly all of its time goes
    (``vivek.evaluate`` on every candidate bar). ``spawn`` rather than
    ``fork``: the download leaves threads behind, and forking a threaded
    process can deadlock. Results come back in input order either way."""
    jobs = [(df, market, (meta.get(yf) or {}).get("symbol", yf),
             (meta.get(yf) or {}).get("name", yf), (meta.get(yf) or {}).get("sector", ""))
            for yf, df in frames.items()]
    out: list[SymbolSeries] = []
    t0 = time.time()
    step = max(1, len(jobs) // 10)

    def take(k: int, res) -> None:
        series, err = res
        if err:
            log.warning("[parity] %s %s", market, err)
        elif series is not None:
            out.append(series)
        if (k + 1) % step == 0 or k + 1 == len(jobs):
            log.info("[parity] %s signals %d/%d symbols (%.1f min)", market, k + 1, len(jobs),
                     (time.time() - t0) / 60)

    if workers > 1 and len(jobs) > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as ex:
            for k, res in enumerate(ex.map(_series_job, jobs, chunksize=2)):
                take(k, res)
    else:
        for k, job in enumerate(jobs):
            take(k, _series_job(job))
    return out


# ── phase 2: one chronological book across every market ──────────────────────

_GRADE_RANK = {"A+": 0, "A": 1, "B+": 2, "WATCH": 3}     # scan.py _VIVEK_RANK


def _rank_key(rec: dict, tf: str) -> tuple:
    """A day's candidates in the live scan's order: grade, then score, then
    R:R (scan.py sorts its rows so and vivek_bot.decide walks them
    best-first). A record without the key (an older fixture) falls back to
    weekly-first, as the replay used to order every tie."""
    def num(v) -> float:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        return f if math.isfinite(f) else 0.0
    return (_GRADE_RANK.get(rec.get("grade"), 9), -num(rec.get("score")), -num(rec.get("rr")),
            0 if tf == "1W" else 1)


def _events(series: list[SymbolSeries], rules: ParityRules) -> list[tuple]:
    """Every fill this rule set would ATTEMPT, sorted the way the book sees
    them: fill date, then the live scan's order (``_rank_key``), then
    symbol. The detection-time filters (grade, side, level gate, cell
    walk, R:R, tradeability on the plan's own levels) are applied here --
    they are the replay's old `continue`s, and none of them reads the book."""
    min_rr = float(getattr(config, "VIVEK_BOT_MIN_RR", 1.5) or 1.5)
    grades = set(rules.allowed_grades())
    allow = rules.level_allow()
    allowed = rules.allowed_entry_types()
    out = []
    for si, s in enumerate(series):
        if not rules.trades_market(s.market):
            continue
        cells = rules.cells_for(s.market)
        for j, rec in s.signals:
            if rec["grade"] not in grades or (rules.long_only and rec["dir"] == "SHORT"):
                continue
            if not level_ok(rec, allow):
                continue
            tf, plan = _choose_plan(rec["plans"], cells, allowed, rules.full_history_only)
            if plan is None or float(plan.get("rr") or 0) < min_rr:
                continue
            if rules.apply_tradeability and _tradeability_ok(
                    float(plan.get("entry") or s.c[j]), float(plan["stop"]), s.market):
                continue
            out.append((int(s.days[j + 1]), _rank_key(rec, tf), s.symbol, s.market,
                        si, j, tf))
    out.sort()
    return out


def _open_at_fill(s: SymbolSeries, j: int, rec: dict, tf: str,
                  rules: ParityRules) -> tuple[dict | None, str | None]:
    """The trade the signal on bar j opens at bar j+1's open, or the gate that
    refused it there (the same checks, in the same order, as the old replay)."""
    plan = rec["plans"][tf]
    if rules.tp_scale is not None:                  # V16: the same levels, other shares
        plan = {**plan, "scale": list(rules.tp_scale)}
    k = j + 1
    if not np.isfinite(s.o[k]):
        return None, "no_open"
    row = {"symbol": s.symbol, "name": s.name, "sector": s.sector, "dir": rec["dir"],
           "grade": rec["grade"], "entry_types": rec["entry_types"], "level_tf": rec["level_tf"]}
    tr = _snapshot(row, tf, {**plan, "armed": True}, s.market, float(s.o[k]), s.iso(k))
    if tr is None:
        return None, "no_chase"
    if rules.apply_tradeability:
        code = _tradeability_ok(tr["entry"], tr["stop"], s.market)
        if code:
            return None, code
    # hc4-2 #152, as vivek_run._ticket_to_position: a break's R:R re-measured
    # from the fill; under the floor the fill is refused. V14 asks it of every
    # setup.
    if rules.fill_rr_every_setup or plan.get("entry_trigger") in tuple(
            getattr(config, "VIVEK_BOT_FILL_RECHECK_TRIGGERS", ()) or ()):
        if float(tr.get("rr") or 0) < float(getattr(config, "VIVEK_BOT_MIN_RR", 1.5) or 1.5):
            return None, "fill_rr"
    adv = None if not np.isfinite(s.adv[j]) else float(s.adv[j])   # known at the prior close
    if rules.apply_adv_gate:
        sz = size_position(EQUITY, tr["entry"], tr["stop"])
        code = _adv_ok(adv, float(sz.get("notional") or 0), s.market)
        if code:
            return None, code
    tr["market"] = s.market
    tr["level_tf"] = rec["level_tf"]
    tr["initial_stop"] = tr["stop"]
    tr["adv_usd"] = adv
    tr["signal_date"] = s.iso(j)
    tr["structural_tps"] = plan.get("structural_tps")
    tr["sma_proxy"] = plan.get("sma_proxy")         # the history table's two facts
    tr["first_bar"] = s.iso(0)
    tr["mfe_r_at"] = {}
    tr["close_r_at"] = {}
    return tr, None


def _run_trade(tr: dict, s: SymbolSeries, k0: int, rules: ParityRules) -> dict:
    """Manage an opened trade bar by bar until it closes (or the data ends)."""
    costs = costs_for(s.market)
    n = len(s.days)
    for k in range(k0, n):
        _manage_parity_bar(tr, float(s.h[k]), float(s.l[k]), float(s.c[k]), s.iso(k), costs,
                           is_last=(k == n - 1), rules=rules, open_=float(s.o[k]))
        if tr["status"] == "closed":
            _stamp_mfe_checkpoints(tr, tr.get("hold_days") or 0, float(s.c[k]))
            break
    tr["cell"] = _cell_of(tr)
    return tr


def run_book(series: list[SymbolSeries], rules: ParityRules | None = None, *,
             max_total: int | None = None, max_sector: int | None = None,
             cooldown: int | None = None, shadow: bool = False) -> dict:
    """Phase 2: walk every attempted fill in date order through ONE book.

    ``max_total`` (default the live global cap) and ``max_sector`` (default
    the live per-market cap; 0 = off) bound the book; ``math.inf`` / 0 give
    the UNCONSTRAINED population (one position per symbol and the cooldown
    still apply -- they are not capacity). A position frees its slot for
    fills dated AFTER its exit (the old sims' rule). A held symbol's further
    signals are not looked at, as live. A stop-out blocks the symbol for
    ``cooldown`` days counted to the SIGNAL bar (the live
    ``_cooldown_symbols`` window). A second listed line of a company already
    held on the same market is refused (``dup_company``, hc4-2 #12) when the
    live switch is on.
    With ``shadow`` a signal refused for a FULL book is still played out on
    its own, once per symbol until that shadow trade ends, and returned as
    ``shadow_book_full`` -- it never touches the book. Returns the taken
    trades and the counts."""
    rules = rules or baseline_rules()
    if max_total is None:
        max_total = int(getattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 0) or config.VIVEK_BOT_MAX_POSITIONS)
    if max_sector is None:
        max_sector = int(getattr(config, "VIVEK_BOT_MAX_PER_SECTOR", 0) or 0)
    cool = cooldown_days() if cooldown is None else int(cooldown or 0)
    by_j = [{j: rec for j, rec in s.signals} for s in series]

    heap: list[tuple] = []                    # (exit day, seq, key, market, sector key, reason)
    held: set[str] = set()
    one_co = bool(getattr(config, "VIVEK_BOT_ONE_PER_COMPANY", False))
    company_of: dict[str, str] = {}
    held_companies: Counter = Counter()
    shadows: list[dict] = []
    shadow_until: dict[str, int] = {}
    sector_count: Counter = Counter()
    cool_until: dict[str, int] = {}
    taken: list[dict] = []
    skips: Counter = Counter()
    gated: Counter = Counter()
    peak = 0
    for seq, (fill_day, _rank, sym, mk, si, j, tf) in enumerate(_events(series, rules)):
        while heap and heap[0][0] < fill_day:
            ex_day, _, key, mkk, sk, reason = heapq.heappop(heap)
            held.discard(key)
            co = company_of.pop(key, "")
            if co:
                held_companies[(mkk, co)] -= 1
            if sk:
                sector_count[(mkk, sk)] -= 1
            if cool and reason in rules.cooldown_reasons:
                cool_until[key] = max(cool_until.get(key, -1), ex_day + cool)
        key = f"{mk}:{sym}"
        if key in held:
            continue                          # holding it: the bot never looks again
        s = series[si]
        co = _company_key(s.name, sym, mk) if one_co else ""
        if co and held_companies[(mk, co)] > 0:
            skips["dup_company"] += 1         # hc4-2 #12, before the cooldown as live
            continue
        if cool_until.get(key, -1) >= int(s.days[j]):
            skips["cooldown"] += 1
            continue
        tr, code = _open_at_fill(s, j, by_j[si][j], tf, rules)
        if tr is None:
            gated[code] += 1
            continue
        if len(held) >= max_total:
            skips["book_full"] += 1
            if shadow and shadow_until.get(key, -1) < fill_day:
                sh = _run_trade(tr, s, j + 1, rules)
                shadows.append(sh)
                shadow_until[key] = (_iso_to_int(sh["exit_date"]) if sh.get("exit_date")
                                     else fill_day)
            continue
        sk = _sector_key(sym, s.sector, mk)
        if max_sector and sk and sector_count[(mk, sk)] >= max_sector:
            skips["sector_cap"] += 1
            continue
        _run_trade(tr, s, j + 1, rules)
        taken.append(tr)
        held.add(key)
        if co:
            company_of[key] = co
            held_companies[(mk, co)] += 1
        if sk:
            sector_count[(mk, sk)] += 1
        heapq.heappush(heap, (_iso_to_int(tr["exit_date"]), seq, key, mk, sk, tr.get("exit_reason")))
        peak = max(peak, len(held))
    out = {"taken": taken, "skipped": dict(skips), "gated": dict(gated), "peak_open": peak,
           "max_open_total": max_total, "max_per_sector": max_sector, "cooldown_days": cool,
           "newest_bars": newest_bars(series)}
    if shadow:
        out["shadow_book_full"] = shadows
    return out


def _slim_parity(tr: dict) -> dict:
    """The published record: enough to recompute every metric by hand.
    ``stop`` is the INITIAL stop and ``exit`` the exit price (REFINE200 #138);
    ``realized_r_house`` the house-fill twin of ``realized_r`` (#146)."""
    keys = ("symbol", "market", "timeframe", "level_tf", "entry_type", "cell", "grade",
            "direction", "entry", "stop", "stop_final", "risk", "exit", "signal_date",
            "entry_date", "exit_date", "exit_reason", "closed_by", "realized_r", "realized_r_house",
            "gross_r", "cost_r", "mae_r", "mfe_r", "hold_days", "mfe_r_at", "close_r_at",
            "sector", "tp1_hit", "tp2_hit", "tp3_hit", "adv_usd", "taken",
            # the ladder, so a committed trade can be re-managed from its entry
            "tp1", "tp2", "tp3", "scale",
            # what the history table is counted from
            "sma_proxy", "first_bar")
    src = {"stop": ("initial_stop", "stop"), "stop_final": ("stop",),
           "exit": ("exit_price",)}
    out = {k: next((tr[s] for s in src.get(k, (k,)) if tr.get(s) is not None), None) for k in keys}
    if out["cell"] is None and tr.get("timeframe"):
        out["cell"] = _cell_of(tr)
    return out


def _portfolio_block(eligible: list[dict], taken: list[dict], skipped: dict, gated: dict,
                     peak_open: int, max_total, max_sector: int, cooldown: int,
                     rules: ParityRules) -> dict:
    slot_months, r_psm = _slot_month_stats(taken)
    _, r_psm_house = _slot_month_stats(taken, "realized_r_house")
    return {
        "params": {
            "max_open_total": max_total,
            "max_per_sector": max_sector,
            "cooldown_days": cooldown,
            "long_only": rules.long_only,
            "grades": list(rules.allowed_grades()),
            "level_tf_allow": list(rules.level_allow()),
            "entry_cells": {tf: list(ets) for tf, ets in
                            (dict(rules.cells) if rules.cells is not None else _bot_cells()).items()},
            "market_cells": {mk: {tf: list(ets) for tf, ets in cells}
                             for mk, cells in (rules.market_cells or ())},
            "drop_markets": list(rules.drop_markets),
            "simulated": ["time_stop", "tp_ladder_trail", "one_per_symbol",
                          "global_slot_cap", "sector_cap", "cooldown",
                          "min_price", "stop_width", "adv_gates",
                          "grade_gate", "long_only", "entry_cells", "level_gate",
                          "cell_walk_one_plan", "chronological_book",
                          "fill_rr_recheck", "one_per_company", "live_rank_order"],
        },
        "eligible": _metrics(eligible),
        "portfolio": _metrics(taken),
        "taken": len(taken),
        "skipped": dict(skipped),
        "gated": dict(gated),
        "peak_open": peak_open,
        "slot_months": slot_months,
        "r_per_slot_month": r_psm,
        "r_per_slot_month_house": r_psm_house,
        # NEXT100 #15: beside every R/slot-month, the sum of realised R and
        # the per-market average R reweighted to the live book's market mix.
        "total_r": replay_stats.total_r(taken),
        "live_mix_r": replay_stats.live_mix_r(taken, live_mix()),
    }


_LIVE_MIX: dict | None = None


def live_mix() -> dict:
    """The live book's market mix, read once per process (replay_stats)."""
    global _LIVE_MIX
    if _LIVE_MIX is None:
        _LIVE_MIX = replay_stats.live_market_mix()
    return _LIVE_MIX


def _slot_month_stats(trades: list[dict], r_key: str = "realized_r") -> tuple[float, float | None]:
    """Integrate concurrent open slots over calendar days → slot-months; R / that.
    ``r_key="realized_r_house"`` reads the same book at the house stop fill."""
    if not trades:
        return 0.0, None
    events: list[tuple[dt.date, int]] = []  # (date, delta)
    total_r = 0.0
    for t in trades:
        try:
            e = dt.date.fromisoformat(t["entry_date"])
            x = dt.date.fromisoformat(t["exit_date"])
        except Exception:
            continue
        if x < e:
            continue
        events.append((e, +1))
        events.append((x, -1))  # free on exit day (not occupying next)
        total_r += float(t.get(r_key) if t.get(r_key) is not None else (t.get("realized_r") or 0.0))
    if not events:
        return 0.0, None
    events.sort(key=lambda z: (z[0], z[1]))  # exits (-1) before entries (+1) on same day
    open_n = 0
    slot_days = 0
    prev = events[0][0]
    i = 0
    while i < len(events):
        d = events[i][0]
        gap = (d - prev).days
        if gap > 0 and open_n > 0:
            slot_days += open_n * gap
        while i < len(events) and events[i][0] == d:
            open_n += events[i][1]
            i += 1
        prev = d
    slot_months = round(slot_days / 30.4375, 4)
    r_psm = round(total_r / slot_months, 4) if slot_months > 0 else None
    return slot_months, r_psm


# ── aggregation / halves / pass criteria ──────────────────────────────────────

def _split_date(trades: list[dict]) -> str | None:
    """The median entry date of `trades` -- the one date both sides of a
    variant comparison are split at."""
    dates = sorted(t["entry_date"] for t in trades if t.get("entry_date"))
    return dates[len(dates) // 2] if dates else None


def _time_half(trades: list[dict], split: str | None = None) -> tuple[list[dict], list[dict]]:
    """(entered before `split`, entered on/after it). `split` defaults to the
    list's OWN median -- pass the baseline's to compare two lists (#151)."""
    dated = [t for t in trades if t.get("entry_date")]
    if split is None:
        split = _split_date(dated)
    if split is None:
        return [], []
    return ([t for t in dated if t["entry_date"] < split],
            [t for t in dated if t["entry_date"] >= split])


def _cohort_stats(trades: list[dict]) -> dict:
    m = _metrics(trades)
    sm, rpsm = _slot_month_stats(trades)
    m = dict(m)
    m["slot_months"] = sm
    m["r_per_slot_month"] = rpsm
    # exit mix — the live book's smoking gun
    reasons = Counter(exit_of(t) for t in trades)
    m["exit_reasons"] = dict(reasons)
    holds = [t["hold_days"] for t in trades if t.get("hold_days") is not None]
    m["avg_hold_days"] = round(sum(holds) / len(holds), 1) if holds else None
    return m


def _quarter(day: str) -> str:
    return f"{day[:4]}Q{(int(day[5:7]) - 1) // 3 + 1}"


def report_by_slices(trades: list[dict], split: str | None = None) -> dict:
    by_mkt = {mk: _cohort_stats([t for t in trades if t.get("market") == mk])
              for mk in sorted({t.get("market") for t in trades if t.get("market")})}
    cells = sorted({_cell_of(t) for t in trades if t.get("timeframe")})
    split = split or _split_date(trades)
    h1, h2 = _time_half(trades, split)
    # A cell's expectancy quarter by quarter: the evidence a kill threshold
    # on one cell (e.g. 3D reclaim) has to be read against.
    by_cell_quarter: dict = {}
    for t in trades:
        if t.get("timeframe") and t.get("entry_date"):
            by_cell_quarter.setdefault(_cell_of(t), {}).setdefault(
                _quarter(t["entry_date"]), []).append(t)
    return {
        "overall": _cohort_stats(trades),
        "by_market": by_mkt,
        "by_level_tf": {k: _cohort_stats(v) for k, v in
                        ((lt, [t for t in trades if t.get("level_tf") == lt])
                         for lt in LEVEL_TFS)},
        "by_entry_type": {k: _cohort_stats(v) for k, v in
                          ((et, [t for t in trades if t.get("entry_type") == et])
                           for et in sorted({t.get("entry_type") for t in trades if t.get("entry_type")}))},
        "by_cell": {c: _cohort_stats([t for t in trades if _cell_of(t) == c]) for c in cells},
        "by_grade": {g: _cohort_stats([t for t in trades if t.get("grade") == g])
                     for g in ("A+", "A")},
        "by_market_cell": {mk: {c: _cohort_stats([t for t in trades if t.get("market") == mk
                                                  and _cell_of(t) == c]) for c in cells}
                           for mk in by_mkt},
        # The replay veto reads a cell on STOCKS (docs/DECISIONS_2026-10-14.md).
        "by_stocks_cell": {c: _cohort_stats([t for t in trades if t.get("market") in ("asx", "nasdaq")
                                             and _cell_of(t) == c]) for c in cells},
        "by_cell_quarter": {c: {q: {k: m[k] for k in ("n", "expectancy_r", "total_r",
                                                       "expectancy_r_house")}
                                    for q, m in ((q, _metrics(v)) for q, v in sorted(qs.items()))}
                            for c, qs in sorted(by_cell_quarter.items())},
        "by_exit_reason": {k: _cohort_stats(v) for k, v in
                           ((r, [t for t in trades if exit_of(t) == r])
                            for r in sorted({exit_of(t) for t in trades if exit_of(t)}))},
        "time_half": {"first": _cohort_stats(h1), "second": _cohort_stats(h2),
                      "split_entry_date": split},
    }


def newest_bars(series: list[SymbolSeries]) -> dict[str, str]:
    """{market: the newest bar any of its names has, traded or not}."""
    last: dict[str, int] = {}
    for s in series:
        if len(s.days):
            last[s.market] = max(last.get(s.market, 0), int(s.days[-1]))
    return {mk: (_EPOCH + dt.timedelta(days=d)).isoformat() for mk, d in sorted(last.items())}


def download_starts(newest: dict[str, str], period: str | None) -> dict[str, str]:
    """{market: about the day its download begins}: its newest bar less the
    period the run asked for (``period_days`` counts a year as 366 days, so it
    is a few days early). Never read off the names' own first bars: most
    shares are older than the download and share its first day, but most coins
    are not, and over ten years the commonest first day among them is just
    some day when a few were listed. Empty when the period names no start
    ("max" cuts nobody's history)."""
    back = period_days(period)
    if not back:
        return {}
    return {mk: (dt.date.fromisoformat(day) - dt.timedelta(days=back)).isoformat()
            for mk, day in sorted(newest.items())}


def _cut_by_download(t: dict, starts: dict[str, str]) -> bool:
    """Do this name's bars begin with the download? Then it is taken to have been
    listed before it, and a short average is the download's doing, not its age."""
    if not t.get("first_bar") or not starts.get(t.get("market")):
        return False
    late = _iso_to_int(t["first_bar"]) - _iso_to_int(starts[t["market"]])
    return late <= int(config.VIVEK_PARITY_DOWNLOAD_START_DAYS)


def history_block(trades: list[dict], starts: dict[str, str]) -> dict:
    """Trades by what their plan's level stood on: a full 200 of the plan's own
    bars, or a short history (``sma_proxy``), overall, per market and for the
    weekly setups alone (a daily plan always has its 200 bars, so "full" holds
    every daily trade and only the weekly cut compares like with like).

    The short group is two things. A replay reads each name from its first
    downloaded bar, so a weekly level is short for the first 200 weeks of the
    download whatever the company's age (``cut_by_download``), while the live
    scan reads VIVEK_DATA_PERIOD back from every day and stands on more bars
    there. Only the rest (``young``) is what a full-history rule would refuse
    live for certain. The entry dates are carried because the first group sits
    in the early years by construction."""

    def cohort(ts: list[dict]) -> dict:
        days = sorted(t["entry_date"] for t in ts if t.get("entry_date"))
        return {**_cohort_stats(ts), "first_entry": days[0] if days else None,
                "last_entry": days[-1] if days else None}

    def split(ts: list[dict]) -> dict:
        short = [t for t in ts if t.get("sma_proxy") is True]
        cut = [t for t in short if _cut_by_download(t, starts)]
        return {"full": cohort([t for t in ts if t.get("sma_proxy") is False]),
                "short": cohort(short), "cut_by_download": cohort(cut),
                "young": cohort([t for t in short if not _cut_by_download(t, starts)]),
                "not_recorded": sum(1 for t in ts if t.get("sma_proxy") is None)}

    return {"overall": split(trades),
            "by_market": {mk: split([t for t in trades if t.get("market") == mk])
                          for mk in sorted({t.get("market") for t in trades if t.get("market")})},
            "weekly_setups": split([t for t in trades if t.get("timeframe") == "1W"])}


def variant_passes(baseline_taken: list[dict], variant_taken: list[dict],
                   skip_markets: tuple[str, ...] = ()) -> dict:
    """PASS only if R/slot-month improves overall, on ASX+NASDAQ and on both
    time halves. The halves are split at the BASELINE's median entry date for
    BOTH lists (REFINE200 #151: each list used to split at its own median, so
    a variant that filters entries compared a different calendar window --
    V3_weekly_level split at 2023-12-14 against the baseline's 2024-04-10).
    A market in `skip_markets` (one the variant does not trade) is reported
    and not gated: its R/slot-month is None by construction."""
    pass_mkts = tuple(getattr(config, "VIVEK_PARITY_PASS_MARKETS", ("asx", "nasdaq")))

    def rpsm(trs, pred=None):
        sub = [t for t in trs if pred is None or pred(t)]
        _, v = _slot_month_stats(sub)
        return v

    def check(b, v) -> dict:
        return {"baseline": b, "variant": v,
                "delta": None if b is None or v is None else round(v - b, 4),
                "pass": b is not None and v is not None and v > b}

    checks = {"overall": check(rpsm(baseline_taken), rpsm(variant_taken))}
    ok = checks["overall"]["pass"]
    for mk in pass_mkts:
        c = check(rpsm(baseline_taken, lambda t, m=mk: t.get("market") == m),
                  rpsm(variant_taken, lambda t, m=mk: t.get("market") == m))
        if mk in skip_markets:
            c.update({"pass": None, "note": "the variant does not trade this market"})
        elif not c["pass"]:
            ok = False
        checks[f"market:{mk}"] = c
    split = _split_date(baseline_taken)
    bh1, bh2 = _time_half(baseline_taken, split)
    vh1, vh2 = _time_half(variant_taken, split)
    for label, bt_, vt in (("half:first", bh1, vh1), ("half:second", bh2, vh2)):
        checks[label] = check(rpsm(bt_), rpsm(vt))
        if not checks[label]["pass"]:
            ok = False
    return {"pass": bool(ok), "checks": checks, "split_entry_date": split}


# ── driver ────────────────────────────────────────────────────────────────────

def ranking_block(taken: list[dict], shadows: list[dict]) -> dict:
    """Does the bot's order pick the better trades? (the owner's "20 more" #8)

    ``shadows`` are signals the baseline refused for a FULL book, each played
    out on its own (``run_book(shadow=True)``). On a CONTESTED day -- one that
    both filled a slot and turned a signal away for want of one -- the taken
    and the refused compete for the same slots, ranked by the live order
    (grade -> score -> R:R): if the refused do as well, the order adds nothing."""
    days_taken = {t.get("entry_date") for t in taken}
    days_skipped = {t.get("entry_date") for t in shadows}
    contested = (days_taken & days_skipped) - {None}
    return {
        "taken": _metrics(taken),
        "skipped_book_full": _metrics(shadows),
        "contested_days": len(contested),
        "contested_taken": _metrics([t for t in taken if t.get("entry_date") in contested]),
        "contested_skipped": _metrics([t for t in shadows if t.get("entry_date") in contested]),
        "note": ("a refused signal is shadowed once per symbol until its shadow trade ends; "
                 "book_full counts are a lower bound under --limit, so read the contested "
                 "split, not the totals"),
    }


def market_names(mk: str, limit: int | None,
                 exclude_symbols: set[str] | None = None) -> tuple[list[dict], dict]:
    """The names one market replays -- funds, exclusions and listed products
    out, blank sectors filled -- and the coverage facts known before a price is
    asked for. The full-size replay calls this ONCE per market with no limit and
    hands every piece the same list (scanner/replay_pieces.py)."""
    from .universe import load_universe

    uni_all = load_universe(mk, full=True)
    if getattr(config, "VIVEK_BOT_EXCLUDE_FUNDS", True):
        uni_all = [u for u in uni_all
                   if not _is_fund_or_reit({"name": u.get("name"), "sector": u.get("sector")})]
    excl = {str(s).upper() for s in (exclude_symbols or set())}
    # hc4-3: the listed products the live bot refuses are not replayed. They
    # are counted out of the universe here and taken out of the DRAW below --
    # never out of the list the draw strides over (sample_less_products says
    # why). Every count is 0, and every number as before, with the switch off.
    listed = len(uni_all)
    uni_before = listed - count_refused_products(uni_all, mk)
    if excl:
        uni_all = [u for u in uni_all if str(u.get("symbol") or "").upper() not in excl]
        log.info("[parity] %s - excluded %d in-sample symbols (%d remain)",
                 mk, listed - len(uni_all), len(uni_all) - count_refused_products(uni_all, mk))
    uni, product_rule = sample_less_products(uni_all, limit, market=mk)
    universe = len(uni_all) - (product_rule["universe_removed"] if product_rule else 0)
    if product_rule:
        log.info("[parity] %s - product rule: %d names out of the universe, %d of the %d drawn",
                 mk, product_rule["universe_removed"], product_rule["draw_removed"],
                 product_rule["drawn"])
    # NEXT100 #20: the NASDAQ directory carries no sectors; fill blanks from
    # the committed sources so the per-market sector cap binds as live.
    facts = {
        "symbols": len(uni), "universe": universe,
        "universe_before_exclude": uni_before,
        "excluded": len(excl),
        "sampled_pct": round(100 * len(uni) / max(universe, 1), 1),
        "sectors": replay_stats.fill_sectors(mk, uni),
        "sampled_symbols": [u.get("symbol") for u in uni],
    }
    if product_rule:
        facts["product_rule"] = product_rule      # absent = the rule is off
    return uni, facts


def price_and_signal(mk: str, uni: list[dict], period: str,
                     workers: int = 1) -> tuple[list[SymbolSeries], dict]:
    """Price ``uni`` through data.fetch and run phase 1 over it: the series and
    what was counted on the way (a piece of the full-size replay adds its counts
    to the others')."""
    frames, sources = fetch_market_frames(mk, uni, period)
    meta = {u["yf"]: u for u in uni}
    t0 = time.time()
    series = collect_series(mk, frames, meta, workers)
    log.info("[parity] %s - %d symbols, %d signals, %d engine calls in %.1f min",
             mk, len(series), sum(len(s.signals) for s in series),
             sum(s.evaluated for s in series), (time.time() - t0) / 60)
    return series, {
        "priced": len(frames),
        "replayed": len(series),
        "signals": sum(len(s.signals) for s in series),
        "engine_calls": sum(s.evaluated for s in series),
        "phase1_minutes": round((time.time() - t0) / 60, 2),
        "data_sources": sources,
    }


def coverage_entry(facts: dict, counts: dict) -> dict:
    """One market's coverage: ``market_names``' facts and ``price_and_signal``'s
    counts, in the key order every report has carried."""
    order = ("symbols", "universe", "universe_before_exclude", "excluded", "sampled_pct",
             "priced", "replayed", "signals", "engine_calls", "phase1_minutes", "data_sources",
             "sectors", "sampled_symbols", "product_rule")
    both = {**facts, **counts}
    return {k: both[k] for k in order if k in both}


def load_market_series(mk: str, limit: int | None, period: str,
                       exclude_symbols: set[str] | None = None,
                       workers: int = 1) -> tuple[list[SymbolSeries], dict]:
    """Sample a market, price it through data.fetch, run phase 1."""
    uni, facts = market_names(mk, limit, exclude_symbols)
    log.info("[parity] %s - downloading %d of %d eligible (%s); sectors %d/%d named",
             mk, len(uni), facts["universe"], period, facts["sectors"]["named"],
             facts["sectors"]["total"])
    series, counts = price_and_signal(mk, uni, period, workers)
    return series, coverage_entry(facts, counts)


def _published_trades(eligible: list[dict], taken: list[dict]) -> list[dict]:
    """Every unconstrained trade with a `taken` flag, plus any book trade the
    unconstrained run never made (the book's own timing can differ)."""
    def ident(t: dict) -> tuple:
        return (t.get("market"), t.get("symbol"), t.get("entry_date"), t.get("timeframe"))

    taken_ids = {ident(t) for t in taken}
    out = []
    seen = set()
    for t in eligible:
        p = _slim_parity(t)
        p["taken"] = ident(t) in taken_ids
        out.append(p)
        seen.add(ident(t))
    for t in taken:
        if ident(t) not in seen:
            p = _slim_parity(t)
            p["taken"] = True
            out.append(p)
    return out


def _caveats() -> list[str]:
    grid = variant_grid()
    return [
        "Survivorship bias - today's universe excludes delisted names.",
        data_source_caveat(),
        "Intrabar fills assume the stop fills before the target within a bar. "
        "Stop fill: the headline (realized_r, expectancy_r) books a stop at the "
        "bar's worst print; *_house re-prices the same exits at the stop, or at "
        "the open when the bar gapped through it (the owner's house rule).",
        "Parity mode mirrors the live lifecycle (hc4-4): grades A/A+ (grade_raw, "
        "graded on the bot's cell plan), long-only, the live entry-cell walk (one plan "
        "per symbol), the weekly/3d LEVEL gate (fail-closed), the 28d pre-TP1 "
        "time stop, ADV + tradeability gates at the fill, R:R re-checked at the "
        "fill for the triggers in VIVEK_BOT_FILL_RECHECK_TRIGGERS (breaks, and "
        "reclaims since hc4-4), one position per company on a market, the 7-day "
        "stop cooldown, the global slot cap and the per-market GICS sector cap, run "
        "as ONE chronological book across markets (a refused signal leaves its "
        "symbol free for the next one), each day's candidates in the live "
        "scan's order (grade, score, R:R). The earnings buffer and the "
        "daily/weekly loss guards are NOT replayed.",
        "hc4-4's bar rules are not replayed and need not be: the replay already "
        "fills every entry at the NEXT bar's open (so no fill is booked at a close "
        "after the bell, item 12a) and trades only on a name's own daily bars (a "
        "fill or an exit always has the name's bar for its day, items 13 and 14; "
        "the two-session escape of item 14 never arises, because a share with no "
        "bars simply has no exit day in the replay until its bars resume).",
        *(["Listed products (hc4-3): a name the live bot refuses as a preferred line, "
           "note, warrant or listed investment company (its own matcher, switch "
           "VIVEK_BOT_EXCLUDE_PRODUCTS), or by symbol on its market (hc4-4, "
           "VIVEK_BOT_REFUSE_SYMBOLS), is not replayed. The draw is made as before the "
           "rule and those names are then taken out of it, so a market's sample is "
           "smaller by the product names the draw landed on and the rule moves no other "
           "name (a directory that gains or loses a listing still re-draws the sample); "
           "coverage[market].product_rule holds the counts, and symbols, universe and "
           "the slot scale's share count what is left."]
          if config.VIVEK_BOT_EXCLUDE_PRODUCTS else []),
        "ranking: a signal refused for a full book is shadow-played once per "
        "symbol; the contested-day split compares it with the trades the same "
        "days filled. It never enters the book.",
        "Slot contention scales with the universe: a run that samples part of "
        "a market sees only coverage[market].sampled_pct of its signals, so "
        "with VIVEK_PARITY_SLOT_SCALE 'universe' the books run at the live caps "
        "scaled to the pooled sample share (never under VIVEK_PARITY_SLOT_SCALE_MIN "
        "slots in total, 1 per sector per market) and the unscaled book_full count "
        "prints beside it; 'none' leaves "
        "book_full a LOWER bound unless --limit 0. Read R/trade and R/slot-month "
        "by cell and market; total R and the live-mix R (per-market average R "
        "reweighted to the live book's market mix) sit beside every R/slot-month.",
        "Replication: a variant that passes the grid is re-run with the baseline "
        "on a second sample sharing no name with the first (the even stride over "
        "the names the first draw left) at the same caps; its verdict reads "
        "PASS (replicated) or PASS (not replicated), and only a replicated pass "
        "can be the best variant. A run with no disjoint name anywhere (--limit 0) "
        "is not replicated and the label stays PASS; a second sample under "
        "VIVEK_PARITY_REPLICATE_MIN_SHARE of the first draw's names is marked thin.",
        "R units are primary. Dollar columns inherit the live sizing mode "
        f"({_sizing_basis().get('sizing_mode')}) and are secondary.",
        "Variant PASS requires R/slot-month improvement overall, on ASX AND "
        "NASDAQ, and on both time halves split at the BASELINE's median entry "
        "date. Crypto is reported but not a pass gate; a market a variant does "
        "not trade is reported, not gated. Every variant re-runs the book.",
        "When it buys: a signal is read at the close of one bar and filled at "
        "the OPEN of that name's next bar, so this replay already buys at the next "
        "session's open. It therefore cannot price two things the live book does: a "
        "fill booked in the 15 minutes after the bell (live books it at that session's "
        "last price; the replay never buys at a close) and a fill on a day the name has not "
        "traded (live has booked the last close; the replay waits for the name's "
        "next bar). It reads one bar a day, so it cannot set a fill at the first "
        "scan of a session against the open either. A day the vendor fills in with "
        "a zero-volume bar at the last close still counts as a bar.",
        "History (the full-200 table and V15): a plan's level is short when it stands "
        "on fewer than 200 of the plan's own bars. The replay reads each name from its "
        "first downloaded bar, so for the first 200 weeks of the download EVERY weekly "
        "level is short, whatever the company's age, and so is the weekly level the "
        f"level gate looks at; the live scan reads {config.VIVEK_DATA_PERIOD} back from "
        "every day, so an old name's is full there. The replay's weekly trades of those "
        "years are therefore mostly not the ones live would have seen (22 Dec 2026, 12 "
        "ASX names with their first two years of bars taken away: 1 of 10 trades stayed "
        "the same), and V15, which refuses them all, mixes its rule with the calendar: "
        "what it would refuse live is the 'name is young' row of the table.",
        f"Variants: this grid tries {len(grid)}, and the more are tried the more pass by "
        "luck, so a pass counts only once it repeats (see Replication). The placebo column "
        "drops trades at random and leaves their slots empty. Where the variant's slots "
        "were filled by other names it prints 'says nothing' and the entries only one of "
        "the two books holds (out: live's, in: the variant's). When those are many, most "
        "of a gain can come from trades the rule never touched: which names get a slot "
        "moves a full-size book by about 15R in ten years on its own. The 90% band is the "
        "figure to read for the variants that sell differently "
        f"({', '.join(r.name for r in grid if r.kind() == 'exit_rule')}). In V17 a trade stopped at its "
        "entry stop after TP1 reads as a trail exit, as live labels a stop between TP1 "
        "and TP3, so it starts no re-entry wait.",
    ]


def build_parity_report(baseline_trades: list[dict], coverage: dict,
                        params: dict, variant_results: dict | None = None,
                        *, book: dict) -> dict:
    """The decision pack. `baseline_trades` is the UNCONSTRAINED population;
    `book` the baseline ``run_book`` result."""
    rules = baseline_rules()
    taken = book["taken"]
    port = _portfolio_block(baseline_trades, taken, book["skipped"], book["gated"],
                            book["peak_open"], book["max_open_total"],
                            book["max_per_sector"], book["cooldown_days"], rules)
    published = _published_trades(baseline_trades, taken)
    split = _split_date(taken)
    starts = download_starts(book.get("newest_bars") or {}, params.get("period"))
    report = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "parity",
        "status": "complete",
        "currency": config.REPORT_CURRENCY,
        "fx": fx_rates(),
        "params": params,
        "coverage": coverage,
        "baseline": {
            "rules": {
                "max_hold_days": rules.resolved_hold(),
                "grades": list(rules.allowed_grades()),
                "long_only": True,
                "level_tf_allow": list(rules.level_allow()),
                "entry_cells": {tf: list(ets) for tf, ets in _bot_cells().items()},
                "max_open_total": int(getattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 0)
                                      or config.VIVEK_BOT_MAX_POSITIONS),
                "max_per_sector": int(getattr(config, "VIVEK_BOT_MAX_PER_SECTOR", 0) or 0),
                "cooldown_days": cooldown_days(),
            },
            "all_signals": report_by_slices(baseline_trades, split),
            "portfolio": port,
            "portfolio_slices": report_by_slices(taken, split),
            "history": {"download_starts": starts, "book": history_block(taken, starts),
                        "all_signals": history_block(baseline_trades, starts)},
            "ranking": (ranking_block(taken, book["shadow_book_full"])
                        if "shadow_book_full" in book else None),
        },
        "variants": variant_results or {},
        "trades": published,
        "caveats": _caveats(),
    }
    return report


def run_variant_books(series: list[SymbolSeries], base_taken: list[dict], *,
                      max_total: int | None = None, max_sector: int | None = None) -> dict:
    """Each one-delta variant re-runs the whole book (phase 2 only) at the
    baseline's caps (NEXT100 #15: the scaled ones when the slot scale is on).
    ``stats`` (NEXT100 #17, scanner/replay_noise.py): the paired month-bootstrap
    band, P(no gain) and the placebo pass rate beside each verdict."""
    from . import replay_noise
    results = {}
    split = _split_date(base_taken)
    for rules in variant_grid():
        t0 = time.time()
        book = run_book(series, rules, max_total=max_total, max_sector=max_sector)
        taken = book["taken"]
        port = _portfolio_block([], taken, book["skipped"], book["gated"], book["peak_open"],
                                book["max_open_total"], book["max_per_sector"],
                                book["cooldown_days"], rules)
        port.pop("eligible", None)
        results[rules.name] = {
            "delta": _delta_desc(rules),
            "kind": rules.kind(),
            "portfolio": port,
            "slices": report_by_slices(taken, split),
            "verdict": variant_passes(base_taken, taken, skip_markets=tuple(rules.drop_markets)),
            "stats": replay_noise.variant_stats(base_taken, taken, tuple(rules.drop_markets),
                                                name=rules.name),
        }
        log.info("[parity] variant %s: %d taken (%.1fs)", rules.name, len(taken), time.time() - t0)
    return results


def _delta_desc(rules: ParityRules) -> str:
    if rules.name.startswith("V1_"):
        h = rules.resolved_hold()
        return f"time-stop {h}d" if h else "time-stop off"
    if rules.name.startswith("V2_"):
        return f"early cut day {rules.early_cut_day} if mfe_r < {rules.early_cut_mfe}"
    if rules.name.startswith("V3_"):
        return f"level_tf in {rules.level_tfs}"
    if rules.name.startswith("V4_"):
        return f"entry_types {rules.entry_types}"
    if rules.name.startswith("V5_"):
        return f"grades {rules.grades}"
    if rules.name.startswith(("V6_", "V9_")):
        return "cells " + ", ".join(f"{tf} {'/'.join(t)}" for tf, t in (rules.cells or ()))
    if rules.name.startswith("V7_"):
        return f"markets except {', '.join(rules.drop_markets)}"
    if rules.name.startswith(("V8_", "V10_")):
        return "; ".join(f"{mk} cells " + ", ".join(f"{tf} {'/'.join(t)}" for tf, t in cells)
                         for mk, cells in (rules.market_cells or ()))
    if rules.name.startswith("V11_"):
        return f"cut pre-TP1 at -{rules.mae_cut_r:g}R adverse"
    if rules.name.startswith("V12_"):
        return f"{cooldown_days()}-day wait after a {' or a '.join(rules.cooldown_reasons)} exit (live: a stop)"
    if rules.name.startswith("V13_"):
        return f"all sold at the first close on or after day {rules.exit_all_day}, before or after TP1"
    if rules.name.startswith("V14_"):
        return (f"R:R under {float(config.VIVEK_BOT_MIN_RR):g} at the fill refused on every setup "
                f"(live: {', '.join(config.VIVEK_BOT_FILL_RECHECK_TRIGGERS) or 'none'} only)")
    if rules.name.startswith("V15_"):
        return f"no plan whose level stands on fewer than {config.VIVEK_SMA} of its own bars"
    if rules.name.startswith("V16_"):
        return (f"bank {_shares(rules.tp_scale)} at TP1/TP2/TP3 (live "
                f"{_shares(config.VIVEK_TP_SCALE_LONG)}), {100 * (1 - sum(rules.tp_scale)):g}% runs on")
    if rules.name.startswith("V17_"):
        return "after TP1 the entry stop stands until TP2 (live: break-even at TP1)"
    return rules.name


def _shares(scale) -> str:
    return "/".join(f"{100 * x:g}" for x in scale) + "%"


def best_variant(variant_results: dict) -> dict:
    """Pick the single best PASSING variant by overall R/slot-month delta; else none."""
    best = None
    for name, vr in variant_results.items():
        v = vr.get("verdict") or {}
        if not v.get("pass"):
            continue
        if v.get("replicated") is False:          # NEXT100 #18: a pass the second sample refused
            continue
        if v.get("halves_passed") not in (None, 2):   # the full-size replay: one half refused it
            continue
        delta = (v.get("checks") or {}).get("overall", {}).get("delta")
        if delta is None:
            continue
        if best is None or delta > best["delta"]:
            best = {"name": name, "delta": delta, "delta_desc": vr.get("delta"),
                    "verdict": v}
    return best or {"name": None, "delta": None,
                    "reason": ("no variant passed ASX+NASDAQ+both-halves gate"
                               + (" and replicated on a disjoint sample"
                                  if any((vr.get("verdict") or {}).get("replicated") is False
                                         for vr in variant_results.values()) else "")
                               + (" and passed again on both halves of the list"
                                  if any((vr.get("verdict") or {}).get("halves_passed") in (0, 1)
                                         for vr in variant_results.values()) else ""))}


def load_exclude_map(path) -> dict[str, set[str]]:
    """Load {market: [symbols]} exclusion file written by a prior parity run."""
    import json
    from pathlib import Path
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "by_market" in raw:
        raw = raw["by_market"]
    out: dict[str, set[str]] = {}
    for mk, syms in (raw or {}).items():
        out[str(mk)] = {str(s).upper() for s in (syms or [])}
    return out


def sample_symbol_map(coverage: dict) -> dict[str, list[str]]:
    return {mk: list(cov.get("sampled_symbols") or [])
            for mk, cov in (coverage or {}).items()}


def drawn_symbol_map(coverage: dict) -> dict[str, list[str]]:
    """{market: every name its draw LANDED on}: the sampled names plus the
    product names the rule then took out of the draw (hc4-3). This, never
    ``sample_symbol_map``, is what a later disjoint draw must leave out: a
    product left in lengthens the list that draw strides over, and an even
    stride re-spaces on any change of length (on the 22 Dec 2026 caches it
    swapped 206 of the 277 ordinary names in NASDAQ's second draw). The two
    maps are equal while the rule is off."""
    return {mk: names + list(((coverage.get(mk) or {}).get("product_rule") or {})
                             .get("draw_removed_symbols") or [])
            for mk, names in sample_symbol_map(coverage).items()}


def products_removed(coverage: dict) -> dict[str, dict]:
    """{market: the product_rule block} for every market whose load applied
    the bot's listed-product rule (hc4-3); {} when none did (the switch off)."""
    return {mk: dict(cov["product_rule"]) for mk, cov in (coverage or {}).items()
            if isinstance(cov, dict) and cov.get("product_rule")}


def product_rule_lines(coverage: dict) -> list[str]:
    """The header line that tells this run's figures from a run made before
    the product rule: how many names it took out, per market. Nothing when
    the rule is off. Prints the coverage's own counts; computes none."""
    rows = products_removed(coverage)
    if not rows:
        return []
    per = "; ".join(f"{mk} {r.get('universe_removed')} of the universe, "
                    f"{r.get('draw_removed')} of the {r.get('drawn')} drawn"
                    for mk, r in sorted(rows.items()))
    return ["- product rule (`VIVEK_BOT_EXCLUDE_PRODUCTS` on): names the bot refuses as listed "
            "products (preferred lines, notes, warrants, listed investment companies, and since "
            "hc4-4 the names on its per-market refuse list) are not "
            f"replayed -- {per}. They leave the draw after it is made, so the rule moved no "
            "other name in or out (nor in the replication's second draw); 'sampled' and the "
            "universe above count what is left. These are still not the last run's names: a "
            "listing added or dropped re-draws a sample by itself. A replay whose header has "
            "no such line still held the products."]


def run_parity(markets: list[str], limit: int | None, period: str,
               run_variants: bool = True,
               exclude_map: dict[str, set[str]] | None = None,
               tag: str = "parity", workers: int = 1,
               summary_dir: str | os.PathLike | None = None,
               loaded: dict[str, tuple[list[SymbolSeries], dict]] | None = None,
               halves: bool = False) -> dict:
    """The replay: phase 1 per market, one book, every variant, one report.

    ``loaded`` ({market: (series, coverage)}) hands in a phase 1 already done --
    the full-size replay's pieces, pooled -- and then nothing is listed, priced
    or evaluated here. ``halves`` adds the two-halves check for a run that drew
    every name (scanner/replay_halves.py). Both off = the run as it always was."""
    t0 = time.time()
    series: list[SymbolSeries] = []
    series_by_market: dict[str, list[SymbolSeries]] = {}   # NEXT100 #14: the inputs pin
    coverage: dict = {}
    exclude_map = exclude_map or {}
    for mk in markets:
        ss, cov = (loaded[mk] if loaded is not None
                   else load_market_series(mk, limit, period, exclude_map.get(mk), workers))
        series += ss
        series_by_market[mk] = ss
        coverage[mk] = cov
    rules = baseline_rules()
    t1 = time.time()
    # NEXT100 #15: the books run at the caps scaled to the sample's share of
    # the live universe; the unscaled baseline runs once for the side-by-side.
    scale = replay_stats.slot_scale(coverage)
    caps = {"max_total": scale["max_open_total"], "max_sector": scale["max_per_sector"]}
    book = run_book(series, rules, shadow=True, **caps)
    if (scale["max_open_total"], scale["max_per_sector"]) != (
            scale["live"]["max_open_total"], scale["live"]["max_per_sector"]):
        unscaled = run_book(series, rules)
        scale["unscaled"] = {"taken": len(unscaled["taken"]),
                             "book_full": unscaled["skipped"].get("book_full", 0),
                             "sector_cap": unscaled["skipped"].get("sector_cap", 0),
                             "peak_open": unscaled["peak_open"]}
    eligible = run_book(series, rules, max_total=math.inf, max_sector=0)["taken"]
    params = {
        "mode": tag,
        "markets": list(markets),
        "limit": limit,
        "period": period,
        "exclude_funds": True,
        # hc4-3: the bot's listed-product rule, and what it took out of this
        # run per market (params are copied whole into the committed summary).
        "exclude_products": bool(config.VIVEK_BOT_EXCLUDE_PRODUCTS),
        "products_removed": products_removed(coverage),
        "long_only": True,
        "grades": list(rules.allowed_grades()),
        "level_tf_allow": list(rules.level_allow()),
        "time_stop_days": rules.resolved_hold(),
        "mfe_days": list(MFE_DAYS),
        "excluded_counts": {mk: len(exclude_map.get(mk) or []) for mk in markets},
        "workers": workers,
        **_sizing_basis(),
        **replay_params(),
    }
    variant_results = (run_variant_books(series, book["taken"], max_total=caps["max_total"],
                                         max_sector=caps["max_sector"]) if run_variants else {})
    replication = {}
    if variant_results:
        from . import replay_replicate                 # NEXT100 #18, lazy: it imports this module
        # The second draw leaves out all the first one landed on, the products
        # the rule removed included, so it too only LOSES names to the rule.
        landed = drawn_symbol_map(coverage)
        leave_out = {mk: set(exclude_map.get(mk) or ()) | {str(s).upper() for s in landed.get(mk) or ()}
                     for mk in markets}
        replication = replay_replicate.replicate_passes(
            markets, limit, period, leave_out, workers, variant_results, coverage,
            {"max_open_total": caps["max_total"], "max_per_sector": caps["max_sector"]})
    halves_block = None
    if halves:                                         # lazy: it imports this module
        from . import replay_halves
        halves_block = replay_halves.check_halves(series, coverage, caps, variant_results)
    report = build_parity_report(eligible, coverage, params, variant_results, book=book)
    from . import replay_noise                   # NEXT100 #16: versus.random_timing + bands
    replay_noise.attach(report, series, book["taken"], rules)
    from . import replay_fair                    # another share the same day; the same share later
    report["versus"]["fair"] = replay_fair.fair_opponents(series, book["taken"], rules)
    report["mode"] = tag
    report["baseline"]["slot_scale"] = scale
    report["live_mix"] = live_mix()
    report["replication"] = replication
    if halves_block is not None:
        report["halves"] = halves_block
        report["caveats"].append(replay_halves.CAVEAT)
    report["best_variant"] = best_variant(variant_results) if variant_results else {}
    report["sampled_symbols"] = sample_symbol_map(coverage)
    report["runtime_minutes"] = {"total": round((time.time() - t0) / 60, 2),
                                 "phase1": round((t1 - t0) / 60, 2),
                                 "books": round((time.time() - t1) / 60, 2)}
    if summary_dir:
        # NEXT100 #14: the slim committed summary + the pinned inputs. Only
        # when asked (the CLI's --summary-dir); existing callers write nothing.
        # GUARDED: a writer fault must not throw away a 70-minute-to-5-hour
        # replay's report, tables and step summary (the CLI writes those
        # after this returns). It is logged as a run annotation and the
        # workflow's upload step (if-no-files-found: error) carries the red.
        from .replay_summary import write_summary
        try:
            write_summary(report, series_by_market, summary_dir)
        except Exception as exc:   # noqa: BLE001 - the report must still land
            log.error("::error::decision replay summary NOT written (%s: %s); "
                      "the report, tables and step summary still follow",
                      type(exc).__name__, exc)
    return report


# ── output ────────────────────────────────────────────────────────────────────

def _fmt_r(v) -> str:
    return "-" if v is None else f"{v:+.3f}"


def _cell_txt(m: dict | None) -> str:
    """'n / expR (house)' for a table cell."""
    if not m or not m.get("n"):
        return "-"
    return f"{m['n']} / {_fmt_r(m.get('expectancy_r'))} ({_fmt_r(m.get('expectancy_r_house'))})"


def summary_markdown(report: dict) -> str:
    """The decision pack as markdown (the workflow's step summary). Prints only
    the report's own numbers; nothing here computes a statistic."""
    b = report.get("baseline") or {}
    port = b.get("portfolio") or {}
    p = report.get("params") or {}
    cov = report.get("coverage") or {}
    variants = report.get("variants") or {}
    lines = [f"## VIVEK decision replay (parity, {getattr(config, 'VIVEK_BOT_CYCLE_TAG', '')})", ""]
    lines.append(f"- markets {', '.join(p.get('markets') or [])}; limit {p.get('limit') or 'all'} "
                 f"per market; period {p.get('period')}; workers {p.get('workers')}")
    for mk, c in cov.items():
        src = (c.get("data_sources") or {}).get("by_source")
        sec = c.get("sectors") or {}
        sec_txt = (f"; sectors {sec.get('named')}/{sec.get('total')} named"
                   + (f" (filled {', '.join(f'{k} {v}' for k, v in sorted((sec.get('filled') or {}).items()))})"
                      if sec.get("filled") else "")) if sec else ""
        lines.append(f"- {mk}: {c.get('replayed')} replayed of {c.get('symbols')} sampled "
                     f"({c.get('sampled_pct')}% of {c.get('universe')}); "
                     f"{c.get('signals')} signal bars; sources {src}{sec_txt}")
    lines += product_rule_lines(cov)
    if report.get("pieces"):
        from .replay_pieces import pieces_lines
        lines += pieces_lines(report["pieces"])
    rt = report.get("runtime_minutes") or {}
    if rt:
        lines.append(f"- runtime {rt.get('total')} min (signals {rt.get('phase1')}, "
                     f"books {rt.get('books')})")
    lines += slot_scale_lines(b.get("slot_scale") or {}, port, report.get("live_mix") or {})
    lines += ["", "Cells read `n / expectancy R (house-fill R)`; R/slot-month is the "
              "pass metric. The headline R is the worst-print stop fill.", ""]

    if report.get("halves"):                     # "are the live rules any good" comes first
        from .replay_halves import halves_lines
        lines += halves_lines(report)

    names = ["baseline", *variants]

    def book_of(name):
        return b if name == "baseline" else variants[name]

    def slices(name, key):
        sl = b.get("portfolio_slices") if name == "baseline" else (variants[name].get("slices"))
        return (sl or {}).get(key) or {}

    lines += ["### Overall (book)", "",
              "| rule | delta | taken | expR | expR house | win% | R/slot-month | dR/sm vs base | total R | live-mix R | peak | book_full | sector_cap | verdict | 90% band dR/sm | P(no gain) | placebo pass |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    from . import replay_noise                   # NEXT100 #17: the three cells per variant
    base_rpsm = port.get("r_per_slot_month")
    for name in names:
        bk = book_of(name)
        pt = bk.get("portfolio") or {}
        m = pt.get("portfolio") or {}
        rpsm = pt.get("r_per_slot_month")
        d = None if rpsm is None or base_rpsm is None else rpsm - base_rpsm
        ver = "-" if name == "baseline" else _verdict_label(bk.get("verdict"))
        skipped = pt.get("skipped") or {}
        lines.append(f"| {name} | {bk.get('delta', 'live rules')} | {pt.get('taken')} | "
                     f"{_fmt_r(m.get('expectancy_r'))} | {_fmt_r(m.get('expectancy_r_house'))} | "
                     f"{m.get('win_rate')} | {_fmt_r(rpsm)} | {_fmt_r(d)} | "
                     f"{_fmt_r(pt.get('total_r'))} | {_fmt_r(pt.get('live_mix_r'))} | {pt.get('peak_open')} | "
                     f"{skipped.get('book_full', 0)} | {skipped.get('sector_cap', 0)} | {ver} | "
                     f"{replay_noise.stats_cells(bk.get('stats')) if name != 'baseline' else '- | - | -'} |")
    lines += ["", f"Baseline R/slot-month at the house stop fill (a resting stop): "
              f"{_fmt_r(port.get('r_per_slot_month_house'))} (worst print {_fmt_r(base_rpsm)})."]
    lines += replay_noise.versus_markdown(report)
    from .replay_fair import fair_lines
    lines += fair_lines(report)
    mkts = sorted(cov)
    cells = sorted({c for name in names for c in slices(name, "by_cell")})
    for title, key, cols in (("By market (book)", "by_market", mkts),
                             ("By cell (book)", "by_cell", cells),
                             ("By grade (book)", "by_grade", ["A+", "A"])):
        lines += ["", f"### {title}", "", "| rule | " + " | ".join(cols) + " |",
                  "|---|" + "---|" * len(cols)]
        for name in names:
            sl = slices(name, key)
            lines.append(f"| {name} | " + " | ".join(_cell_txt(sl.get(c)) for c in cols) + " |")
    mc = slices("baseline", "by_market_cell")
    lines += ["", "### Baseline book: market x cell", "", "| market | " + " | ".join(cells) + " |",
              "|---|" + "---|" * len(cells)]
    for mk in mkts:
        lines.append(f"| {mk} | " + " | ".join(_cell_txt((mc.get(mk) or {}).get(c)) for c in cells) + " |")
    sc = slices("baseline", "by_stocks_cell")
    if sc:
        lines.append("| stocks (asx+nasdaq) | " + " | ".join(_cell_txt(sc.get(c)) for c in cells) + " |")
    allsig = (b.get("all_signals") or {}).get("by_cell") or {}
    lines += ["", "### Every signal the rules would take (no slot cap), by cell", "",
              "| cell | n / expR (house) | R/slot-month |", "|---|---|---|"]
    for c in sorted(allsig):
        lines.append(f"| {c} | {_cell_txt(allsig[c])} | {_fmt_r(allsig[c].get('r_per_slot_month'))} |")
    lines += history_lines(b.get("history") or {})
    er = slices("baseline", "by_exit_reason")
    if er:
        lines += ["", "### Baseline book by exit reason", "", "| exit | n / expR (house) |", "|---|---|"]
        for k in sorted(er):
            lines.append(f"| {k} | {_cell_txt(er[k])} |")
    rk = b.get("ranking") or {}
    if rk:
        lines += ["", "### Does the bot's order pick the better trades?", "",
                  f"{rk.get('contested_days')} contested days (a slot filled AND a signal "
                  "refused for a full book on the same day).", "",
                  "| group | n / expR (house) | win% |", "|---|---|---|"]
        for label, key in (("taken, all days", "taken"), ("refused for a full book, all days",
                                                         "skipped_book_full"),
                           ("taken, contested days", "contested_taken"),
                           ("refused, contested days", "contested_skipped")):
            m = rk.get(key) or {}
            lines.append(f"| {label} | {_cell_txt(m)} | {m.get('win_rate', '-')} |")
    lines += replication_lines(report.get("replication") or {})
    bv = report.get("best_variant") or {}
    lines += ["", f"Best passing variant: {bv.get('name') or 'none'}"
              + (f" ({bv.get('delta_desc')}, dR/slot-month {_fmt_r(bv.get('delta'))})"
                 if bv.get("name") else f" -- {bv.get('reason', '')}"), ""]
    lines += ["### Caveats", ""] + [f"- {c}" for c in report.get("caveats") or []] + [""]
    return "\n".join(lines)


def _verdict_label(verdict: dict | None) -> str:
    from .replay_replicate import verdict_label
    return verdict_label(verdict)


def _pct(x) -> str:
    return "-" if x is None else f"{100 * float(x):.1f}%"


def history_lines(history: dict) -> list[str]:
    """The live rules' trades by what their level stood on (``history_block``),
    in the book and for every signal. Prints the block's own figures."""
    if not history:
        return []
    book, every = history.get("book") or {}, history.get("all_signals") or {}
    starts = ", ".join(f"{mk} {d}" for mk, d in sorted((history.get("download_starts") or {}).items()))

    def cells(c: dict | None) -> str:
        c = c or {}
        when = f"{c['first_entry']} to {c['last_entry']}" if c.get("first_entry") else "-"
        return f"{_cell_txt(c)} | {_fmt_r(c.get('r_per_slot_month'))} | {when}"

    out = ["", "### Did the level stand on a full 200 bars? (live rules)", "",
           "A plan's level is the average of its own last 200 bars (weeks, for a weekly plan), or "
           "of as many as there are. This run reads each name from its first downloaded bar "
           f"(the download begins about: {starts or 'not known'}), so in the early years an old company looks "
           f"short too, where the live scan, reading {config.VIVEK_DATA_PERIOD} back from every day, "
           "stands on more bars. The short group is therefore split: only the young names are "
           "sure to be refused live by a full-history rule. Read the entry dates before the gap, "
           "and the last rows first: a daily plan always has its 200 bars, so only the weekly "
           "setups compare like with like.", "",
           "| trades | level stands on | book: n / expR (house) | R/slot-month | entries | "
           "every signal: n / expR (house) | R/slot-month | entries |",
           "|---|---|---|---|---|---|---|---|"]
    mkts = sorted(set(book.get("by_market") or {}) | set(every.get("by_market") or {}))
    for label, bk, ev in [("all", book.get("overall"), every.get("overall"))] + [
            (mk, (book.get("by_market") or {}).get(mk), (every.get("by_market") or {}).get(mk))
            for mk in mkts] + [("1W setups only", book.get("weekly_setups"), every.get("weekly_setups"))]:
        for words, key in (("a full 200", "full"), ("a short history", "short"),
                           ("short: the download starts too late", "cut_by_download"),
                           ("short: the name is young", "young")):
            out.append(f"| {label} | {words} | {cells((bk or {}).get(key))} | {cells((ev or {}).get(key))} |")
    missing = (every.get("overall") or {}).get("not_recorded") or 0
    if missing:
        out += ["", f"{missing} trades carry no record of it and are in neither group."]
    return out


def slot_scale_lines(scale: dict, port: dict, mix: dict) -> list[str]:
    """NEXT100 #15: the caps the books ran at beside the live ones, both
    book_full counts, and the live mix the live-mix R is weighted to."""
    if not scale and not mix:
        return []
    out = []
    if scale:
        live = scale.get("live") or {}
        by = scale.get("by_market") or {}
        shares = ", ".join(f"{mk} {_pct(v.get('share'))} ({v.get('symbols')}/{v.get('universe')})"
                           for mk, v in sorted(by.items()))
        skipped = port.get("skipped") or {}
        line = (f"- slot scale `{scale.get('mode')}`: sample share {_pct(scale.get('share'))} "
                f"({shares}) -> caps {scale.get('max_open_total')} total / "
                f"{scale.get('max_per_sector')} per sector per market "
                f"(live {live.get('max_open_total')} / {live.get('max_per_sector')}); "
                f"book_full {skipped.get('book_full', 0)}, sector_cap {skipped.get('sector_cap', 0)}, "
                f"taken {port.get('taken')}, peak {port.get('peak_open')}")
        un = scale.get("unscaled")
        if un:
            line += (f"; at the live caps: book_full {un.get('book_full')}, sector_cap "
                     f"{un.get('sector_cap')}, taken {un.get('taken')}, peak {un.get('peak_open')}")
        fl = scale.get("floors")
        if fl:                                         # the floors are a design choice: say so
            hit = [{"max_open_total": "total", "max_per_sector": "per-sector"}.get(k, k)
                   for k in scale.get("floored") or []]
            line += f"; floors {fl.get('max_open_total')} total / {fl.get('max_per_sector')} per sector"
            if hit:
                line += f" (the {' and '.join(hit)} floor binds)"
        if scale.get("note"):
            line += f"; {scale['note']}"
        out.append(line)
    if mix:
        w = ", ".join(f"{mk} {_pct(v)}" for mk, v in sorted((mix.get("weights") or {}).items()))
        line = (f"- live mix (entries tagged {'/'.join(mix.get('cycles') or [])}, n={mix.get('n')}, "
                f"source {mix.get('source')}): {w}; the live-mix R column reweights each book's "
                "per-market average R to it")
        if mix.get("note"):
            line += f"; {mix['note']}"
        out.append(line)
    return out


def replication_lines(rep: dict) -> list[str]:
    """NEXT100 #18: the disjoint second sample's read of every passing variant."""
    if not rep:
        return []
    out = ["", "### Replication (a second sample sharing no name with the first)", ""]
    ran = bool(rep.get("ran"))
    if not ran:
        out.append(f"- not run: {rep.get('reason')}")
    for mk, s in sorted((rep.get("sample") or {}).items()):
        txt = (f"- {mk}: {s.get('symbols')} names of {s.get('universe')}, "
               f"overlap dropped {s.get('overlap_dropped')}"
               + (f"; {s['note']}" if s.get("note") else ""))
        if s.get("replayed") is not None:
            txt += f"; {s.get('replayed')} replayed, {s.get('signals')} signal bars"
        out.append(txt)
    if not ran:
        return out
    caps = rep.get("caps") or {}
    out.append(f"- caps {caps.get('max_total')} total / {caps.get('max_sector')} per sector per market; "
               f"{rep.get('minutes')} min")
    if rep.get("thin"):
        out.append(f"- thin second sample: {rep['thin'].get('note')}")
    out += ["", "| variant | verdict | first sample R/slot-month base -> variant | "
            "second sample base -> variant | second: asx | nasdaq | half 1 | half 2 |",
            "|---|---|---|---|---|---|---|---|"]

    def flag(c) -> str:
        p = (c or {}).get("pass")
        return "n/a" if p is None else ("pass" if p else "fail")

    for name, v in (rep.get("variants") or {}).items():
        f, s = v.get("first") or {}, v.get("second") or {}
        ch = s.get("checks") or {}
        ov = ch.get("overall") or {}
        out.append(f"| {name} | {v.get('label')} | {_fmt_r(f.get('baseline'))} -> {_fmt_r(f.get('variant'))} "
                   f"({f.get('taken')} taken) | {_fmt_r(ov.get('baseline'))} -> {_fmt_r(ov.get('variant'))} "
                   f"({s.get('baseline_taken')} -> {s.get('taken')} taken) | "
                   f"{flag(ch.get('market:asx'))} | {flag(ch.get('market:nasdaq'))} | "
                   f"{flag(ch.get('half:first'))} | {flag(ch.get('half:second'))} |")
    return out


def print_parity(report: dict) -> None:
    b = report.get("baseline") or {}
    port = b.get("portfolio") or {}
    pm = port.get("portfolio") or {}
    print("\n=== VIVEK PARITY BACKTEST ===")
    print("params:", report.get("params"))
    print("coverage:", {mk: {k: v for k, v in c.items() if k != "sampled_symbols"}
                        for mk, c in (report.get("coverage") or {}).items()})
    print(f"\nPORTFOLIO n={pm.get('n')}  expR={pm.get('expectancy_r')}  "
          f"house={pm.get('expectancy_r_house')}  "
          f"totR={pm.get('total_r')}  win={pm.get('win_rate')}%  "
          f"R/slot-month={port.get('r_per_slot_month')}  "
          f"house R/slot-month={port.get('r_per_slot_month_house')}  "
          f"slot-months={port.get('slot_months')}  "
          f"taken={port.get('taken')} peak_open={port.get('peak_open')}")
    print("skips:", port.get("skipped"), " gated:", port.get("gated"))
    slices = b.get("portfolio_slices") or {}
    er = (slices.get("by_exit_reason") or {})
    if er:
        print("\nBY EXIT REASON (portfolio taken)")
        for k, m in er.items():
            if m.get("n"):
                print(f"  {k:<12} n={m['n']:<4} expR {m.get('expectancy_r'):+}  "
                      f"totR {m.get('total_r'):+}")
    print("\nVARIANTS")
    for name, vr in (report.get("variants") or {}).items():
        v = vr.get("verdict") or {}
        flag = "PASS" if v.get("pass") else "fail"
        d = (v.get("checks") or {}).get("overall", {})
        print(f"  [{flag}] {name:<28} {vr.get('delta')}  "
              f"R/sm {d.get('baseline')} -> {d.get('variant')}  delta={d.get('delta')}")
    bv = report.get("best_variant") or {}
    print("\nBEST:", bv)
    # Every table again, in the log: a cloud session reads job logs for 90
    # days but cannot download the artifact, and the step summary page is not
    # in the API at all (the 14 Oct by-cell figure was stranded exactly so).
    print("\n" + summary_markdown(report))
