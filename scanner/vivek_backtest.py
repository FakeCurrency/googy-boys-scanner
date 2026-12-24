"""VIVEK 5.0 walk-forward backtester.

Replays the REAL engine over history rather than reimplementing the strategy:
for each symbol it walks the daily series bar-by-bar and, on every bar where
price is near a 200 SMA, runs the exact same ``vivek.evaluate`` /
``build_plans`` / grading the live scanner uses on a slice of history *up to and
including that bar* (so there is no look-ahead). When that produces an ARMED
A+/A setup it opens a paper trade at the NEXT bar's open and manages it forward
with the same 5.0 rules (scale at TP1/2/3, SL → break-even at TP1 → locked
structure at TP2) and the same fees + slippage R-drag the live bot/journal use.

Fills are pessimistic intrabar: within a bar the adverse extreme (the stop
side) is checked BEFORE the favourable extreme, so when a bar's range spans
both a stop and a target the stop is assumed to fill first -- and it fills AT
that extreme (the worst print), not at the stop. Every trade also carries
``realized_r_house``: the same exits with the stop filled the house way (at
the stop, or at the open of a bar that gapped through it). REFINE200 #146.

Backtestable timeframes: Daily (1D), 3-Day (3D) and Weekly (1W). 4H is not
backtestable server-side (no deep intraday history). Trades also carry the
LEVEL that produced the signal (level_tf: weekly / 3d / h4-proxy) so the
report can answer "does the 3D-200 level earn its keep?" separately from
"which plan timeframe manages best". Honest caveats: today's universe →
survivorship bias; yfinance data quality; A+ setups are rare so N is modest.

CLI:  python -m scanner.vivek_backtest --market all --limit 60 --period 10y
"""

import argparse
import datetime as dt
import json
import logging
import pathlib
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import config, conviction, output, vivek
from .broker.vivek_bot import size_position, _is_fund_or_reit, _is_listed_product, refused_symbol
from .vivek_journal import _snapshot, _mark, _close_remaining, _cost_r, _r_of, costs_for

log = logging.getLogger("vivek_backtest")

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_FILE = ROOT / "public" / "data" / "vivek_backtest.json"

EQUITY = config.VIVEK_BOT_ACCOUNT_EQUITY
TIMEFRAMES = ("1D", "3D", "1W")
LEVEL_TFS = ("weekly", "3d", "h4")     # which 200-SMA produced the signal


def _sizing_basis() -> dict:
    """Which of the two sizing models priced this report's dollar columns.

    ``_risk_usd`` calls ``size_position(EQUITY, ...)`` with no
    ``notional_target``, so the report silently inherits whichever mode config
    is in — and the two modes do not produce comparable dollars for the same
    trades. The 2026-07-26 report priced at risk-% off a $10,000 equity; the
    next one prices at a flat $5,000 per entry (owner decision, 2026-07-28).
    Same trades, ``total_usd`` moves by an order of magnitude, and until now
    nothing in the file recorded why.

    Worse than uninformative: under ``fixed_notional`` the equity drops out of
    the dollar column ENTIRELY. Units are ``notional / entry``, so EQUITY
    survives only in the leverage cap — which a fixed-notional position
    ($2,500 today) on a $150,000 book can never reach. ``equity`` alone
    therefore *reads* like the basis while having no effect on it, which is
    the failure mode worth naming: a number that looks like the answer to the
    question a reader is asking.

    ``vivek_bot`` already stamps ``sizing_mode`` onto every live book row
    (``tests/test_fixed_notional.py``). This is the same stamp on the report
    that is supposed to be that book's evidence.

    R-multiples are ratios and are unaffected by any of this, which is why the
    Insights page reads ``total_r`` and never the dollars.
    """
    notional = float(getattr(config, "VIVEK_BOT_POSITION_NOTIONAL", 0) or 0)
    return {"equity": EQUITY,
            "position_notional": notional,
            "sizing_mode": "fixed_notional" if notional > 0 else "risk_pct"}


def replay_params() -> dict:
    """How the replay fills and re-enters -- stamped on every report's params
    so a reader never has to infer the convention from the numbers."""
    return {"intrabar": "pessimistic (stop-first)",
            "stop_fill": STOP_FILL_NOTE,
            "reentry_cooldown_days": cooldown_days(),
            "crypto_data_source": str(getattr(config, "CRYPTO_DATA_SOURCE", "yahoo"))}


def data_source_caveat() -> str:
    """Where the bars came from (REFINE200 #154), in words."""
    if str(getattr(config, "CRYPTO_DATA_SOURCE", "yahoo")) == "exchange":
        crypto = ("crypto from exchange daily klines (data.fetch) with the live identity "
                  "check against CoinGecko's price -- a coin no source confirms is left out, "
                  "Yahoo only for coins no exchange lists")
    else:
        crypto = "crypto from Yahoo's aggregated <SYM>-USD series (no identity check)"
    return ("Data: stocks are yfinance daily bars (dividend-adjusted, occasional gaps); "
            + crypto + ". coverage[market].data_sources names the venues.")


# ── per-symbol replay ─────────────────────────────────────────────────────────

def _htf_sma_each_bar(close: pd.Series, rule: str, window: int, min_bars: int,
                      **resample_kw) -> np.ndarray:
    """The higher-timeframe SMA the ENGINE reads at every daily bar, causally.

    REFINE200 #147. ``vivek.evaluate(df.iloc[:j + 1])`` resamples ITS OWN
    slice, so at bar j its last higher-timeframe bar is the PARTIAL bucket
    that closes at ``close[j]``, and the SMA is the mean of the last
    ``min(window, n)`` bucket closes (``n`` = buckets up to and including that
    partial one; ``min_bars`` is the engine's minimum). That is computed here
    for every bar at once: completed buckets' closes come from strictly
    EARLIER bars, the partial one is the bar's own close, so no value reads a
    close after its bar. The mask this feeds used to resample the WHOLE
    series instead -- the 3D leg labelled each 72h bucket by its START and
    forward-filled it, so the first day of a bucket read the close two bars
    AHEAD, and the weekly leg needed a full 200 weeks where the engine
    proxies from ``VIVEK_MIN_WEEKLY_BARS`` (60). Bucket boundaries come from
    the same ``resample`` call the engine makes, so they cannot drift.
    """
    vals = close.to_numpy(dtype=float)
    n = len(vals)
    out = np.full(n, np.nan)
    if n == 0:
        return out
    rs = pd.Series(np.arange(n), index=close.index).resample(rule, **resample_kw)
    lo, hi = rs.min(), rs.max()
    last = close.resample(rule, **resample_kw).last()
    keep = (lo.notna() & last.notna()).to_numpy()          # the engine's .dropna()
    lo_k = lo.to_numpy()[keep].astype(int)
    hi_k = hi.to_numpy()[keep].astype(int)
    cum = np.concatenate([[0.0], np.cumsum(last.to_numpy(dtype=float)[keep])])
    for p in range(len(lo_k)):
        if p + 1 < min_bars:
            continue
        w = min(window, p + 1)
        prior = cum[p] - cum[p - (w - 1)]                 # the w-1 completed buckets before it
        out[lo_k[p]:hi_k[p] + 1] = (prior + vals[lo_k[p]:hi_k[p] + 1]) / w
    return out


def _candidate_mask(df: pd.DataFrame) -> np.ndarray:
    """Bars where price is near a 200 SMA (daily, weekly or 3-day) — the only
    place a reaction can exist. A superset of the engine's in-play test (the
    engine re-checks precisely), so it only saves work, never invents trades.

    Each level is the value the engine itself reads at that bar
    (``_htf_sma_each_bar``), including the weekly PROXY under 200 weeks
    (#72): REFINE200 #147 measured 18% of the ASX archive's near-weekly bars
    (and 32% of synthetic weekly-level signals) masked out by a mask that
    demanded a full 200 weeks, plus a 3D leg that peeked two bars ahead.
    The tolerance is still widened by 1.3x, purely as margin."""
    c = df["Close"].to_numpy(dtype=float)
    tol = config.VIVEK_NEAR_TOL * 1.3                      # widen so we never miss one
    with np.errstate(invalid="ignore", divide="ignore"):
        near = [np.abs(c - s) / c <= tol for s in _candidate_levels(df)]   # NaN -> False
    return near[0] | near[1] | near[2]


def _candidate_levels(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(daily, weekly, 3-day) 200-SMA at every bar, as the engine reads them."""
    close = df["Close"]
    dsma = close.rolling(config.VIVEK_SMA).mean().to_numpy()
    wsma = _htf_sma_each_bar(close, "W-FRI", config.VIVEK_SMA, config.VIVEK_MIN_WEEKLY_BARS)
    # 3-Day 200 SMA — epoch-anchored 72h buckets, identical to the engine's
    # _resample_3day_ohlc (which needs a full 200 of them).
    sma3 = _htf_sma_each_bar(close, "72h", config.VIVEK_SMA, config.VIVEK_SMA, origin="epoch")
    return dsma, wsma, sma3


def _turnover_series(df: pd.DataFrame, market: str) -> np.ndarray:
    """Rolling average turnover per bar — ``scan.py::_liquidity``, vectorised.

    TOP100 #59: the live scan drops any name whose average turnover over the
    last ``LIQUIDITY_LOOKBACK`` bars is under the market's ``liquidity_min``,
    and the backtest applied NO liquidity test at all. The gap is not a rounding
    error, it is the direction of the bias: the names it let through are the
    thin ones, which are exactly where the backtest's own fill model is most
    optimistic (it fills at the open, at the trigger price, in whatever size the
    sizer asks for). So the untested population inflated the published edge and
    could never have been traded.

    ``rolling(N).mean()`` at bar ``j`` is the mean of bars ``j-N+1 .. j``, which
    is precisely what ``_liquidity`` computes as ``.iloc[-N:].mean()`` on a
    slice ending at ``j`` — and the replay loop starts at ``VIVEK_MIN_HISTORY``
    (220) so the window is always full. ``min_periods=1`` is not slack, it is
    the parity detail: bare ``.mean()`` skips NaNs and divides by the count that
    survived, and rolling's default ``min_periods=window`` would instead return
    NaN for a window holding a single missing bar — turning a name the live scan
    passes into one the backtest silently drops. A whole-window NaN comes back
    NaN either way, and ``NaN < liq_min`` is False in both files, so a name with
    no volume data at all keeps passing exactly as it does live.
    """
    if getattr(config.MARKETS[market], "volume_is_usd", False):
        # Crypto: Yahoo "Volume" is already USD dollar-volume.
        s = df["Volume"]
    else:
        s = df["Close"] * df["Volume"]
    return s.rolling(config.LIQUIDITY_LOOKBACK, min_periods=1).mean().to_numpy()


def _build_row(sig: dict, df_slice: pd.DataFrame, symbol: str, name: str, sector: str):
    """Replicate scan.py's row build (grade + gate + plans), minus hysteresis.

    PARITY: the armed/R:R gate reads the best bot-relevant plan (1W > 3D > 1D),
    exactly like scan.py — a backtest gated differently from the live scan
    would invalidate the evidence.

    TOP100 #57 — the docstring above said that before the code did. The R:R
    survival test ran on ``lv`` (the DAILY plan) where scan.py runs it on
    ``hp = gate_plan or lv`` (the HEADLINE plan — the gated timeframe when
    armed), so a weekly- or 3D-armed setup whose 1D plan was missing or had
    rr <= 0 was dropped from the backtest and kept by the live scan. That is
    the population the bot preferentially trades: `pending` below only ever
    opens ARMED plans, and the gate order is 1W > 3D > 1D, so the discarded
    cohort was drawn from the TOP of the bot's own preference list. The
    published evidence was therefore silently missing trades the live system
    takes, while claiming parity in this docstring — the failure mode #57 is
    about is not the gate being wrong, it is the gate being wrong in the one
    file whose entire job is to say what the gate does.

    Two smaller things came with the shape: `float(... or 0)` instead of
    `.get("rr", 0)` (a plan carrying an explicit ``rr: None`` raised
    ``TypeError`` on ``None <= 0`` — and `_build_row` is called OUTSIDE
    replay's try/except, so that killed the whole symbol's replay rather than
    skipping one bar), and `gate_rr` now reads `hp` in both branches, which is
    what the old two-branch expression already computed once the 1D plan was
    known to be valid. Only the survival test's population moved.
    """
    points, grade, _ = vivek.score_and_grade(sig)
    if grade is None:
        return None, None, None
    plans = vivek.build_plans(df_slice, sig)
    lv = plans.get("1D")
    # #7 (hc4-2): the same gate as scan.py -- the bot's cell plan first.
    gate_tf = (vivek.first_cell_tf(plans, config.VIVEK_BOT_ENTRY_CELLS)
               or next((tf for tf in ("1W", "3D", "1D")
                        if (plans.get(tf) or {}).get("armed")), None))
    gate_plan = plans.get(gate_tf) if gate_tf else None
    armed = gate_plan is not None
    hp = gate_plan or lv
    if not hp or float(hp.get("rr") or 0) <= 0:
        return None, None, None
    gate_rr = float(hp.get("rr") or 0)
    grade, _notes = vivek.gate_grade(grade, gate_rr, armed)
    if grade is None:
        return None, None, None
    entry_types = ([gate_plan["entry_trigger"]] if armed and gate_plan.get("entry_trigger")
                   else vivek.entry_types(sig))
    # score + rr: the live scan's sort key (grade -> score -> R:R, scan.py),
    # which the parity replay uses to order a day's candidates like the bot.
    row = {"symbol": symbol, "name": name, "sector": sector,
           "dir": "LONG" if sig["direction"] == "long" else "SHORT",
           "grade": grade, "entry_types": entry_types,
           "level_tf": sig.get("level_tf"), "score": points, "rr": gate_rr}
    return row, plans, grade


def _force_close(tr: dict, price: float, day: str, costs) -> None:
    """Close any still-open remainder at `price` (end of data). `exit_reason`
    keeps the 5.0 label scanner/rmodel.py mirrors, so a runner reads "target" /
    "trail" after its best rung; `closed_by` = "eod" is what says the trade was
    still open and `price` is a mark."""
    _close_remaining(tr, price, day, "eod", costs,
                     "target" if tr.get("tp3_hit") else "trail" if tr.get("tp1_hit") else None)
    tr["closed_by"] = "eod"


STOP_FILL_NOTE = ("worst print: a stop fills at the bar's adverse extreme (a long's LOW), "
                  "not at the stop; realized_r_house / *_house re-price the same exits at "
                  "the stop, or at the open when the bar gapped through it")


def _house_stop_fill(tr: dict, stop_at: float, gross_at: float, open_, costs) -> None:
    """The SAME stop exit priced the house way (REFINE200 #146).

    ``_mark`` closes a hit stop at the price it was handed, and the replay
    hands it the bar's adverse EXTREME, so every stop -- including a
    break-even trail after TP1 -- fills at the worst print of the bar. A
    resting stop fills AT the stop, or at the open when the bar gapped
    through it (``rmodel.HOUSE_STOP_FILL``, the owner's 2026-09-24 house
    rule). Exit TIMING is identical under both (the stop is hit on the same
    bar either way), so only this one exit's price differs, and the R is
    rebuilt exactly as ``_mark`` / ``_apply_costs`` built the worst-print one:
    same 4-dp accumulation from the gross R the trade carried into the bar,
    same cost table. ``tests/test_backtest_fills.py`` pins it equal to
    ``rmodel.simulate_both``'s house leg."""
    is_long = tr["direction"] == "long"
    o = float(open_) if open_ is not None else float("nan")
    gapped = np.isfinite(o) and (o <= stop_at if is_long else o >= stop_at)
    fill = o if gapped else float(stop_at)
    last = tr["exits"][-1]
    gross = round(gross_at + last["pct"] * _r_of(fill, tr["entry"], tr["risk"], is_long), 4)
    exits = tr["exits"][:-1] + [{**last, "price": round(fill, 8)}]
    cost = (round(_cost_r({"entry": tr["entry"], "risk": tr["risk"], "exits": exits}, *costs), 4)
            if costs else 0.0)
    tr["exit_price_house"] = round(fill, 8)
    tr["realized_r_house"] = round(gross - cost, 4)


def _mark_bar(tr: dict, open_, high: float, low: float, day: str, costs) -> None:
    """One bar, stop side first (pessimistic), then any targets; a stop exit
    also records its house-fill twin."""
    is_long = tr["direction"] == "long"
    adverse, favourable = (low, high) if is_long else (high, low)
    stop_at, gross_at = tr["stop"], tr.get("gross_r", 0.0)
    _mark(tr, adverse, day, costs)                         # stop side first (pessimistic)
    if tr["status"] == "open":
        _mark(tr, favourable, day, costs)                 # then any targets
    elif tr.get("exits") and tr["exits"][-1].get("reason") == "stop":
        _house_stop_fill(tr, stop_at, gross_at, open_, costs)


def _manage_bar(tr: dict, high: float, low: float, close: float, day: str, costs, is_last: bool,
                open_: float | None = None) -> None:
    """``open_`` is the bar's open, read ONLY by the house-fill twin (a stop
    the bar gapped through fills there). Absent, a stop is taken as not
    gapped -- the worst-print path never reads it."""
    _mark_bar(tr, open_, high, low, day, costs)
    if tr["status"] == "open" and is_last:
        _force_close(tr, close, day, costs)
    if tr["status"] == "closed":                           # no stop involved: one fill
        tr.setdefault("realized_r_house", tr.get("realized_r"))


def drop_forming_bars(df: pd.DataFrame, market: str, now: dt.datetime) -> pd.DataFrame:
    """`df` up to the last day whose bar was final at `now` (config.BAR_FINAL; a
    crypto day ends at 00:00 UTC), so no replay trades a part-day bar. Every
    later bar goes, not only the last one: Coinbase served tomorrow's candle
    beside today's half-made one (25 Nov to 14 Dec 2026)."""
    zone, hh, mm = config.BAR_FINAL.get(market, ("UTC", 24, 0))
    local = now.astimezone(ZoneInfo(zone))
    final = (local.hour, local.minute) >= (hh, mm)
    return df[df.index.date < local.date() + dt.timedelta(days=int(final))]


def _add_days(day: str, n: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def cooldown_days() -> int:
    """The live bot's re-entry cooldown after a full stop-out (0 = off)."""
    return int(getattr(config, "VIVEK_BOT_REENTRY_COOLDOWN_DAYS", 0) or 0)


def replay_symbol(df: pd.DataFrame, market: str, symbol: str, name: str, sector: str,
                  long_only: bool = False, cooldown: int | None = None,
                  stats: dict | None = None) -> list[dict]:
    """Walk one symbol's daily history and return its closed backtest trades.

    REFINE200 #156 -- the live bot's stop cooldown applies HERE, in the replay
    every headline is aggregated from, not only in ``portfolio_sim``: after a
    full stop-out (``exit_reason == "stop"``) no new entry on the symbol is
    queued on a bar dated within ``cooldown`` days of that exit -- the live
    ``vivek_run._cooldown_symbols`` window (``exit_date >= day - N``), per
    SYMBOL like the live rule, not per timeframe. The replay used to free the
    slot and re-detect on the very bar it stopped out on, so a still-armed
    trigger re-entered at the next open: 102 of 1,457 published trades
    (mean -0.197R against -0.13R overall) were re-entries the bot forbids.
    ``cooldown=None`` reads the live config; ``0`` reproduces the old replay.
    The refused re-entries are counted in ``stats["cooldown_blocked"]`` (one
    per timeframe plan that would otherwise have been queued)."""
    cool = cooldown_days() if cooldown is None else int(cooldown or 0)
    if df is None or len(df) < config.VIVEK_MIN_HISTORY + 5:
        return []
    df = df[~df.index.duplicated(keep="last")].sort_index()
    n = len(df)
    idx = df.index
    o, h, l, c = df["Open"].to_numpy(), df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    cand = _candidate_mask(df)
    turnover = _turnover_series(df, market)
    liq_min = config.MARKETS[market].liquidity_min
    costs = costs_for(market)

    closed: list[dict] = []
    open_slots = {tf: None for tf in TIMEFRAMES}
    pending: list[tuple] = []                              # (tf, plan, row) → open at next bar's open
    cool_until = ""                                        # ISO day: no new entry through it

    for j in range(config.VIVEK_MIN_HISTORY, n):
        day = idx[j].date().isoformat()
        # 1) open queued entries at THIS bar's open
        for tf, plan, row in pending:
            if open_slots[tf] is None and np.isfinite(o[j]):
                tr = _snapshot(row, tf, plan, market, float(o[j]), day)
                if tr is not None:
                    tr["market"] = market
                    tr["level_tf"] = row.get("level_tf")
                    # REFINE200 #138: `stop` trails from here on; the plan's
                    # stop is what `risk` was measured against and is what
                    # the published record calls `stop`.
                    tr["initial_stop"] = tr["stop"]
                    # Carried so the HIGH CONVICTION cohort can be measured
                    # (2026-09-20). It lives on the plan and stopped there, so
                    # the one rule the deck actually promotes had no backtest
                    # slice of its own -- the number the badge's own tooltip
                    # cites ("the best-performing setup in the backtest") could
                    # not be recomputed from the report it claims to come from.
                    tr["structural_tps"] = plan.get("structural_tps")
                    open_slots[tf] = tr
        pending = []

        # 2) manage open trades on this bar (intrabar, stop-first)
        for tf in TIMEFRAMES:
            tr = open_slots[tf]
            if tr is None:
                continue
            _manage_bar(tr, float(h[j]), float(l[j]), float(c[j]), day, costs,
                        is_last=(j == n - 1), open_=float(o[j]))
            if tr["status"] == "closed":
                closed.append(tr)
                open_slots[tf] = None
                if cool and tr.get("exit_reason") == "stop":
                    cool_until = max(cool_until, _add_days(tr["exit_date"], cool))

        # 3) detect a new signal at this bar (uses its close), queue for next bar
        #    TOP100 #59 — the liquidity gate the live scan applies (scan.py:171).
        #    scan.py tests it AFTER `evaluate`; here it is tested BEFORE, purely
        #    to skip the expensive engine call on a bar that cannot produce a
        #    trade either way. The outcome is identical because turnover is a
        #    function of the frame alone: `evaluate` neither reads nor changes
        #    it, and a bar where `evaluate` would have THROWN was already a
        #    no-trade bar (the except below sets sig=None).
        #    `not (x < min)` rather than `x >= min` — they differ on NaN, and NaN
        #    is the real case (a name with no volume data). scan.py's `if
        #    turnover < liquidity_min: continue` PASSES a NaN; `>=` would have
        #    dropped it, which is a new divergence introduced by the fix for one.
        if (cand[j] and not (turnover[j] < liq_min)
                and any(open_slots[tf] is None for tf in TIMEFRAMES)):
            try:
                sig = vivek.evaluate(df.iloc[:j + 1])
            except Exception:
                sig = None
            if sig is not None:
                row, plans, grade = _build_row(sig, df.iloc[:j + 1], symbol, name, sector)
                if row and grade in ("A+", "A") and not (long_only and row["dir"] == "SHORT"):
                    cooling = bool(cool_until) and day <= cool_until
                    for tf in TIMEFRAMES:
                        p = plans.get(tf)
                        if p and p.get("armed") and open_slots[tf] is None:
                            if cooling:
                                if stats is not None:
                                    stats["cooldown_blocked"] = stats.get("cooldown_blocked", 0) + 1
                                continue
                            pending.append((tf, p, row))
    return closed


# ── aggregation ───────────────────────────────────────────────────────────────

def _risk_usd(tr: dict) -> float:
    """Report-currency dollars at risk, sized the way the live bot sizes one.

    The currency conversion (TOP100 #61, see ``fx_rates``) is applied HERE
    rather than in ``_dollars``, and that placement is the fix rather than a
    detail: ``_metrics`` multiplies this by ``mae_r`` as well, so converting one
    caller would have left the open-drawdown curve summing A$ troughs into a US$
    equity line. One conversion at the single point where a trade's local
    dollars are produced is the only version of this that cannot be half-done.

    TOP100 #69, and the reason the published dollar figures were not readable.
    This used to call ``size_position(EQUITY, tr["entry"], tr["stop"])`` — but
    ``stop`` TRAILS. ``vivek_journal._mark`` writes ``manage_position``'s moved
    stop back onto the trade (``vivek_journal.py:255``), so any trade that
    reached TP1 carries a BREAKEVEN stop, ``stop_dist`` is 0, and
    ``size_position`` returns ``risk_usd: 0.0`` — a documented, correct answer
    to a degenerate input, and the wrong question to have asked.

    The consequence, measured on the committed report rather than reasoned
    about: **842 of its 2,611 trades (32.3%) carry ``stop == entry``, every one
    of them a ``trail`` exit, and every one contributed exactly $0.00** to
    ``total_usd`` and to the drawdown curve. They are worth +113.51R between
    them. 47.9% of ALL winning trades were in that set. So the dollar column
    was not noisy or approximate — it counted the losers in full and roughly
    half the winners not at all, and ``max_dd_usd`` was a drawdown computed
    with the recoveries deleted. It is the one number on the page that looks
    like money, which is why it gets read first.

    ``entry -/+ risk`` reconstructs the ORIGINAL stop exactly: ``risk`` is
    ``abs(entry - stop)`` frozen at fill (``vivek_journal.py:184/196``) and is
    never rewritten afterwards. Same reasoning, and the same fix, as
    ``scripts/resize_book_notional.py`` — which had to solve this for the live
    book and left the note that made it findable here.
    """
    risk = tr.get("risk")
    if not risk or risk <= 0:
        # Pre-#69 records have no `risk` key. Fall back to the stored stop and
        # accept the old answer for them rather than inventing one — a merged
        # run mixing old and new slim records must not silently reprice history.
        local = size_position(EQUITY, tr["entry"], tr["stop"])["risk_usd"]
    else:
        entry = tr["entry"]
        orig_stop = entry - risk if str(tr.get("direction", "long")) == "long" else entry + risk
        local = size_position(EQUITY, entry, orig_stop)["risk_usd"]
    return local * _fx_of(tr.get("market"))


_FX: dict | None = None
_FX_PATH: pathlib.Path = OUT_FILE.parent / "fx.json"


def fx_rates() -> dict:
    """AUD→USD rate for the report, and where it came from. Memoised per process.

    TOP100 #61. Every dollar figure in this report was a SUM ACROSS MARKETS of
    numbers in two different currencies. ``_risk_usd`` sizes off the trade's own
    ``entry``, which is quoted in the market's currency, so an ASX trade's
    "usd" was A$ and a NASDAQ one's was US$ — added at face value, with the AUD
    leg overstated by 1/rate (~43% at 0.70). The R figures beside them were
    always right, because R divides by the position's own risk and the currency
    cancels; that asymmetry is why this survived so long, and it is the same one
    the live book hit on 2026-07-28 (dollar P&L moved $766 on a resize while R
    did not move at all).

    Reads the rate the SCAN already publishes rather than fetching one. That is
    not laziness about freshness — it is the only way this report and the
    journal page can be guaranteed to quote the same number, and two surfaces
    disagreeing about a conversion is worse than either being a few hours old.
    A backtest spans years anyway: a single spot rate is a convention for making
    the total addable, not a claim about what the trade was worth on the day.
    The report says so via ``source``, and ``fallback`` is a distinct value
    precisely so a reader can tell a real rate from a hard-coded one.

    Fails soft in both directions — an unreadable file and a nonsense rate land
    on the same fallback, because a mis-parsed 6969 would silently multiply the
    ASX leg by four thousand and that failure is not visibly wrong on a page.
    """
    global _FX
    if _FX is not None:
        return _FX
    rate, source = None, "fallback"
    try:
        rate = float(json.loads(_FX_PATH.read_text(encoding="utf-8")).get("audusd") or 0)
        if config.FX_AUDUSD_SANITY_MIN < rate < config.FX_AUDUSD_SANITY_MAX:
            source = "fx.json"
        else:
            rate = None
    except Exception:
        rate = None
    _FX = {"audusd": round(rate if rate else float(config.FX_AUDUSD_FALLBACK), 4),
           "source": source, "currency": config.REPORT_CURRENCY}
    return _FX


def set_fx_path(out_file: str | pathlib.Path) -> pathlib.Path:
    """Point ``fx_rates`` at the ``fx.json`` sitting beside ``out_file``.

    ``--out`` is a FILE path, so the rate lives in its PARENT — the scan writes
    ``fx.json`` into the same ``public/data`` directory it writes every report
    into, and the two travel together. Without this a run with a non-default
    ``--out`` reads the default location, finds nothing on a fresh checkout, and
    silently reports the FALLBACK rate while stamping the payload ``"USD"``. The
    numbers would be wrong by a few percent and nothing on the page would say so
    — which is the exact failure mode #61 exists to end, reintroduced one layer
    up.

    Clearing the memo is the load-bearing half rather than tidiness: ``fx_rates``
    caches on first call, so a path set after anything has already asked for a
    rate would be accepted and ignored. Returns the new path so a caller can log
    what it actually resolved to.
    """
    global _FX, _FX_PATH
    _FX_PATH = pathlib.Path(out_file).parent / "fx.json"
    _FX = None
    return _FX_PATH


def _fx_of(market: str | None) -> float:
    """Multiplier taking ``market``'s local dollars into the report currency.

    An UNKNOWN market returns 1.0 rather than raising. That is the conservative
    choice here only because the report currency is USD and every market this
    repo has ever had is USD except one: the cost of guessing wrong is a leg
    reported ~43% high, the cost of raising is no report at all, and a merged
    file carrying a market this build does not know about is a real case
    (streamed per-market runs are merged by a later process).
    """
    mk = config.MARKETS.get(str(market))
    if mk is None or getattr(mk, "currency", config.REPORT_CURRENCY) == config.REPORT_CURRENCY:
        return 1.0
    return float(fx_rates()["audusd"])


def _dollars(tr: dict) -> float:
    return (tr.get("realized_r") or 0.0) * _risk_usd(tr)


def _exit_order(trades: list[dict]) -> list[int]:
    """Indices ordered by exit date, with a MISSING date sorted LAST.

    ``key=lambda i: t[i].get("exit_date") or ""`` sorted a missing date to the
    FRONT, where it lands before every real trade and corrupts the cumulative
    curve from its first step — the one position on the curve where a wrong
    value does the most damage, since peak and trough are both measured from
    there. ``(date is None, date)`` moves the unknowns to the end without
    disturbing the order of everything that does have a date.
    """
    return sorted(range(len(trades)),
                  key=lambda i: (not trades[i].get("exit_date"),
                                 trades[i].get("exit_date") or ""))


def _house_metrics(trades: list[dict]) -> dict:
    """The house-fill column beside the worst-print headline (REFINE200 #146).

    None when ANY trade lacks ``realized_r_house`` (a record written before
    the column existed): a total over part of the population would read as
    the whole, and mixing in the worst-print R would understate the gap the
    column exists to show."""
    hs = [t.get("realized_r_house") for t in trades]
    n = len(hs)
    if not n:
        return {"win_rate_house": 0.0, "expectancy_r_house": 0.0, "total_r_house": 0.0}
    if any(h is None for h in hs):
        return {"win_rate_house": None, "expectancy_r_house": None, "total_r_house": None}
    return {"win_rate_house": round(100 * sum(1 for h in hs if h > 0) / n, 1),
            "expectancy_r_house": round(sum(hs) / n, 3),
            "total_r_house": round(sum(hs), 2)}


def _metrics(trades: list[dict]) -> dict:
    n = len(trades)
    if not n:
        return {"n": 0, "win_rate": 0.0, "avg_r": 0.0, "expectancy_r": 0.0,
                "profit_factor": None, "total_r": 0.0, "total_usd": 0.0,
                "max_dd_usd": 0.0, "max_dd_open_usd": 0.0, "mfe_zero_rate": 0.0,
                **_house_metrics([])}
    rs = [t.get("realized_r") or 0.0 for t in trades]
    ds = [_dollars(t) for t in trades]
    wins = [r for r in rs if r > 0]
    gross_win = sum(r for r in rs if r > 0)
    gross_loss = abs(sum(r for r in rs if r < 0))
    # Max drawdown on the cumulative $ curve, ordered by exit date.
    #
    # TOP100 #69, the headline half: this curve only ever moves AT AN EXIT, so a
    # position that bled for four months and then recovered to +0.2R shows as a
    # single upward step and no drawdown at all. That is not a small
    # understatement — it is the difference between a curve you could have sat
    # through and one you could not, which is the only question a drawdown
    # number is asked. `max_dd_open_usd` re-walks the same curve charging each
    # trade's worst OPEN moment (`mae_r`, which `_mark` already tracked and
    # `_SLIM_KEYS` was dropping) against the equity level it sits at.
    #
    # It is a SECOND number, not a replacement, and the docstring has to say
    # what it is not: MAE carries no timestamp, so each trade's trough is
    # charged at its exit slot rather than when it really happened, and
    # concurrent trades' troughs are therefore never summed. It understates a
    # simultaneous drawdown across many names and it is measured GROSS (MAE is
    # a price excursion; no exit costs are paid at a low that was never sold
    # into). What it does say honestly, and the realised figure cannot, is how
    # deep any single position dug before it came back.
    order = _exit_order(trades)
    cum = peak = dd = dd_open = 0.0
    for i in order:
        mae_usd = min(trades[i].get("mae_r") or 0.0, 0.0) * _risk_usd(trades[i])
        dd_open = min(dd_open, (cum + mae_usd) - peak)
        cum += ds[i]
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
        dd_open = min(dd_open, cum - peak)
    # batch-100 item 49: the WRONG-FROM-ENTRY rate. The live book's whole
    # rules-side bleed turned out to be stops whose MFE never cleared ~0 (the
    # trade was never right, so no exit tuning could have saved it) - this
    # publishes the same lens per bucket, so "is a pattern's loss an entry
    # problem or an exit problem" is answerable from the evidence file.
    # <= 0.01R: an excursion under a hundredth of a risk unit is noise, not
    # a favourable move.
    mfe_zero = sum(1 for t in trades if (t.get("mfe_r") or 0.0) <= 0.01)
    return {
        "n": n,
        "win_rate": round(100 * len(wins) / n, 1),
        "avg_r": round(sum(rs) / n, 3),
        "expectancy_r": round(sum(rs) / n, 3),
        # None (not inf): float("inf") serialises as bare `Infinity`, which is
        # not valid JSON and breaks the frontend's response.json()
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else None,
        "total_r": round(sum(rs), 2),
        "total_usd": round(sum(ds), 2),
        "max_dd_usd": round(dd, 2),
        "max_dd_open_usd": round(dd_open, 2),
        "mfe_zero_rate": round(mfe_zero / n, 3),
        **_house_metrics(trades),
    }


def _split(trades: list[dict], key, values=None) -> dict:
    vals = values or sorted({t.get(key) for t in trades if t.get(key) is not None})
    return {str(v): _metrics([t for t in trades if t.get(key) == v]) for v in vals}


def is_high_conviction(tr: dict) -> bool:
    """The deck's HIGH CONVICTION rule applied to a backtest trade — IMPORTED
    from scanner/conviction.py, never re-typed, so the cohort measures the rule
    the badge actually applies (owner ruling 2026-09-20: 1W reclaim / 1W break
    / 3D reclaim / 1D break, armed, grade A/A+).

    A backtest trade IS one timeframe's plan (the replay opens one position per
    timeframe), so it sits in at most one cell; the deck stacks the cells a
    ROW fires on. Same population, reached from the other end.
    """
    return conviction.trade_is_high_conviction(tr)


def level_allow() -> tuple[str, ...]:
    """The live bot's level gate, normalised exactly as
    ``vivek_run._apply_level_gate`` reads it. Empty = gate off."""
    return tuple(str(a).strip().lower()
                 for a in (getattr(config, "VIVEK_BOT_LEVEL_TF_ALLOW", ()) or ()))


def level_ok(tr: dict, allow: tuple[str, ...] | None = None) -> bool:
    """Would the live level gate keep this trade's row? FAIL-CLOSED like the
    live gate: a missing or blank ``level_tf`` is dropped while it is on."""
    allow = level_allow() if allow is None else allow
    return (not allow) or str(tr.get("level_tf") or "").strip().lower() in allow


def aggregate(trades: list[dict]) -> dict:
    # batch-100 items 47/48/50 (2026-08-20, ADDITIVE ONLY - nothing renamed or
    # removed, no consumer changes): the blended per-pattern numbers answer a
    # question nobody trades (the bot and the owner are long-only,
    # allow_shorts: false), while the long-only FILE answers it on a different
    # window. These blocks put long-only per-pattern/per-timeframe evidence
    # INSIDE the canonical weekly file, so the tint decision (edge-research
    # doc S5) can be made without choosing between two wrong files. The deck
    # still reads what it always read; pointing it here is Vivek's call.
    longs = [t for t in trades if t.get("direction") == "long"]
    shorts = [t for t in trades if t.get("direction") == "short"]
    return {
        "overall": _metrics(trades),
        "by_entry_type": _split(trades, "entry_type", config.VIVEK_TRIGGER_PRIORITY),
        "by_entry_type_long": _split(longs, "entry_type", config.VIVEK_TRIGGER_PRIORITY),
        "by_direction_entry_type": {
            "long": _split(longs, "entry_type", config.VIVEK_TRIGGER_PRIORITY),
            "short": _split(shorts, "entry_type", config.VIVEK_TRIGGER_PRIORITY),
        },
        "by_timeframe": _split(trades, "timeframe", list(TIMEFRAMES)),
        "by_timeframe_long": _split(longs, "timeframe", list(TIMEFRAMES)),
        "by_market": _split(trades, "market"),
        "by_grade": _split(trades, "grade", ["A+", "A"]),
        "by_direction": _split(trades, "direction", ["long", "short"]),
        "by_level_tf": _split(trades, "level_tf", list(LEVEL_TFS)),
        # HIGH CONVICTION vs everything else (2026-09-20, owner: "see whether
        # the high conviction status still has the edge"). Split LONG-only as
        # well, because that is how the morning digest ships it.
        "by_conviction": {
            "high": _metrics([t for t in trades if is_high_conviction(t)]),
            "rest": _metrics([t for t in trades if not is_high_conviction(t)]),
        },
        "by_conviction_long": {
            "high": _metrics([t for t in longs if is_high_conviction(t)]),
            "rest": _metrics([t for t in longs if not is_high_conviction(t)]),
        },
        # Which rule produced the cohort above, so a report written under the
        # old definition can never be read as evidence for the new one (the
        # system page prints this text beside the cohort row).
        "conviction_rule": conviction.RULE_TEXT,
        # The four cells one at a time, LONG only — the evidence the widened
        # rule rests on, kept live so the next run re-argues it.
        "by_conviction_cell_long": {
            cell: _metrics([t for t in longs if conviction.trade_cell(t) == cell])
            for cell in conviction.cell_names()
        },
        # REFINE200 #149: the same cells split by the bot's LEVEL gate
        # (VIVEK_BOT_LEVEL_TF_ALLOW). The cell rows above pool trades the bot
        # can take (a weekly/3d level) with ones it never can (the h4 proxy):
        # the published '1D break' mixed h4-level n=15 at +0.576R with
        # bot-takeable n=70 at -0.102R. `bot_level` is what the bot trades.
        "by_conviction_cell_long_level": {
            "allow": list(level_allow()),
            "bot_level": {cell: _metrics([t for t in longs if conviction.trade_cell(t) == cell
                                          and level_ok(t)])
                          for cell in conviction.cell_names()},
            "other_level": {cell: _metrics([t for t in longs if conviction.trade_cell(t) == cell
                                            and not level_ok(t)])
                            for cell in conviction.cell_names()},
        },
    }


# ── driver ────────────────────────────────────────────────────────────────────

# Slim trade record stored in the report — enough to recompute every metric and
# to MERGE markets together across separate (streamed) runs.
# `risk` and `mae_r` added by TOP100 #69. Both were already computed and
# maintained per bar by vivek_journal (`risk` frozen at fill, `mae_r` updated by
# `_mark`) and thrown away here, which is why two defects downstream had no
# data to be fixed with: `risk` is the ORIGINAL stop distance, without which
# `_risk_usd` had to size off the trailed stop and zeroed every breakeven-
# trailed winner; `mae_r` is the only trace of what happened BETWEEN entry and
# exit, without which a drawdown curve can only step at exits.
#
# REFINE200 #31: `mfe_r` joins them -- `_metrics`' mfe_zero_rate reads it, and
# without it every bucket of the published file read 1.0 ("never right from
# entry"), a number that looked like a finding. #138: `exit` is the EXIT PRICE
# (`_mark` writes `exit_price`; only the end-of-data close wrote `exit`, so 87%
# of published exits were null), `stop` is the INITIAL stop the trade was
# sized against (`entry -/+ risk`), and the trailed one is `stop_final`.
# #146: `realized_r_house` is the house-fill twin of `realized_r`.
_SLIM_KEYS = ("symbol", "market", "timeframe", "level_tf", "entry_type", "grade",
              "direction", "entry", "stop", "stop_final", "risk", "exit", "entry_date",
              "exit_date", "exit_reason", "realized_r", "realized_r_house", "gross_r",
              "cost_r", "mae_r", "mfe_r", "sector", "structural_tps")
# Published key -> the trade fields it is read from, first present wins.
_SLIM_FROM = {"stop": ("initial_stop", "stop"), "stop_final": ("stop",),
              "exit": ("exit_price",)}


def _slim(tr: dict) -> dict:
    return {k: next((tr[s] for s in _SLIM_FROM.get(k, (k,)) if tr.get(s) is not None), None)
            for k in _SLIM_KEYS}


def _sample(items: list[dict], limit: int | None) -> list[dict]:
    """Pick ``limit`` names spread evenly across ``items``, deterministically.

    TOP100 #58, the second half. Taking ``items[:limit]`` off an
    alphabetically-sorted directory is not a sample of the market, it is a
    sample of the letter A — on the ASX that is shells, tiny ETFs and
    numeric-prefixed codes, a population with its own liquidity and volatility
    profile, and the backtest was reporting its behaviour as the market's. An
    even stride over the same sorted list spans the alphabet instead. It is
    still not a random sample and this function does not pretend otherwise;
    what it buys is that the slice is no longer correlated with the one thing
    the sort key encodes.

    Deterministic on purpose — no RNG, no seed to remember. Two runs of the
    same universe pick the same names, so a change in the numbers is a change
    in the DATA or the ENGINE and never in who happened to be drawn. That
    matters more here than sampling purity: this report's job is to be
    comparable with last month's copy of itself.
    """
    n = len(items)
    if not limit or limit >= n:
        return items
    step = n / limit
    return [items[int(i * step)] for i in range(limit)]


def refused_as_product(u: dict, market: str | None = None) -> bool:
    """Would the live bot refuse this directory name as a LISTED PRODUCT?

    hc4-4 (owner, 24 Dec 2026): handed the ``market``, it also answers True
    for a name the bot refuses BY SYMBOL there (config.VIVEK_BOT_REFUSE_SYMBOLS:
    business development companies and property trusts listed as common
    stock), through the bot's own ``refused_symbol`` behind its own switch.
    Those go out of the DRAW with the products, never out of the list the draw
    strides over, so the list moves no other name. Without a market the
    answer is the name rule's alone.

    hc4-3 (owner, 22 Dec 2026): the bot skips a row whose name is a preferred
    line, a note, a warrant or a listed investment company while
    config.VIVEK_BOT_EXCLUDE_PRODUCTS is on. This is the bot's OWN matcher
    behind the bot's own switch, read at call time: no pattern is typed here,
    so a simulated universe cannot drift from the live rule. False for every
    name while the switch is off.
    """
    if market and refused_symbol(u.get("symbol"), market):
        return True
    return bool(config.VIVEK_BOT_EXCLUDE_PRODUCTS) and bool(
        _is_listed_product({"name": u.get("name"), "sector": u.get("sector")}))


def count_refused_products(items: list[dict], market: str | None = None) -> int:
    """How many of ``items`` the product rule refuses (0 with the switch off)."""
    return sum(1 for u in items if refused_as_product(u, market))


def sample_less_products(uni_all: list[dict], limit: int | None,
                         apply: bool = True, market: str | None = None
                         ) -> tuple[list[dict], dict | None]:
    """``_sample``'s draw over ``uni_all``, less the listed products the live
    bot refuses. Returns ``(names, rule)``.

    ``rule`` is None when the product rule does not apply (the switch is off,
    or the caller passed ``apply=False``); ``names`` is then
    ``_sample(uni_all, limit)`` itself -- the behaviour before hc4-3, to the
    name. When it applies:

      * the draw is made over ``uni_all`` exactly as before and the product
        names are taken out of it AFTERWARDS, never out of the list the draw
        strides over. ``_sample`` is an even stride, and a stride re-spaces
        on any change of length: on the universe caches committed on 22 Dec
        2026, filtering first would have swapped 166 of the ASX's 300 drawn
        names for the sake of 5 products and 224 of NASDAQ's 300 for 105,
        and lifted the decision replay's pooled sample share from 24.5% to
        25.4%, over the 25% line where its scaled per-sector cap rounds from
        1 to 2. Done this way the rule can only REMOVE names from a draw. It
        never moves another name in or out, and the order is kept
        (tests/test_replay_products.py). The directory's own changes still
        do: the NASDAQ list the 22 Dec replay read was 3 names shorter than
        those caches', and the two draws share 57 names. Two runs are not
        one sample;
      * so a draw comes back shorter than ``limit`` by the product names it
        landed on (20 of NASDAQ's 300 on those caches, none of the ASX's).
        That is deliberate, and it is counted: ``rule`` is
        {"universe_removed": product names in ``uni_all``, "drawn": the
        draw's size before the rule, "draw_removed": product names in the
        draw, "draw_removed_symbols": which}. A caller publishes it in its
        coverage entry and counts ``symbols`` and ``universe`` AFTER the
        rule, so the sample share reads tradeable names over tradeable names;
      * a SECOND draw that leaves the first one out must be handed those
        ``draw_removed_symbols`` too (``vivek_parity.drawn_symbol_map``), or
        its own stride runs over a longer list than before and re-spaces.
    """
    drawn = _sample(uni_all, limit)
    # hc4-4: the per-market refuse list rides with the product rule (its own
    # switch; `market` None = the name rule alone, as before).
    by_list = bool(market and config.VIVEK_BOT_REFUSE_LISTED
                   and (config.VIVEK_BOT_REFUSE_SYMBOLS or {}).get(market))
    if not (apply and (config.VIVEK_BOT_EXCLUDE_PRODUCTS or by_list)):
        return drawn, None
    kept = [u for u in drawn if not refused_as_product(u, market)]
    gone = [u for u in drawn if refused_as_product(u, market)]
    return kept, {"universe_removed": count_refused_products(uni_all, market),
                  "drawn": len(drawn), "draw_removed": len(gone),
                  "draw_removed_symbols": [u.get("symbol") for u in gone]}


def fetch_market_frames(mk: str, uni: list[dict], period: str) -> tuple[dict, dict]:
    """({yf: frame}, data_sources) for a replay, through the ONE entry point
    the live scan prices through (REFINE200 #154).

    ``data.fetch`` is ``download()`` exactly for stocks; for crypto (with
    ``CRYPTO_DATA_SOURCE = "exchange"``) it is the exchange klines plus the
    identity check against CoinGecko's price, so the replay measures the
    instrument the live scan trades, and its liquidity gate reads the same
    single-venue quote volume the live $3M floor does. Both replays used to
    call Yahoo-only ``download`` for crypto: aggregate volume, and for
    colliding tickers (AERO/JUP/ARB...) a different token. A coin no source
    confirms is left out, as it is live. ``data_sources`` is the compact half
    of fetch's report, published so a reader can see which venue priced what.
    """
    from . import data
    tickers = [u["yf"] for u in uni]
    asked = dt.datetime.now(dt.timezone.utc)
    frames, rep = data.fetch(mk, tickers, period=period, **data.identity_kwargs(mk, uni))
    src = {"mode": rep.get("mode"), "by_source": rep.get("by_source") or {},
           "yahoo_fallback": rep.get("yahoo_fallback", 0),
           "refused": len(rep.get("refused") or []),
           "identity_rejected": len(rep.get("identity_rejected") or {}),
           "stale_rejected": len(rep.get("stale_rejected") or {}),
           "unchecked": rep.get("unchecked", 0)}
    # Never a still-forming daily bar (2026-07-20 — parity with the scan's
    # VIVEK_DROP_FORMING_BAR / H3): it would seed a replay's last detect/manage
    # step with numbers that change until it closes. Stocks too: the 2 Dec 2026
    # run fetched the ASX ten minutes before its bar was final and closed 30
    # trades on it. Judged by the clock the fetch STARTED on: a replay runs for
    # minutes after it, and a bar can turn final while that goes on.
    return {t: drop_forming_bars(df, mk, asked) for t, df in frames.items()}, src


def run_market_trades(mk: str, limit: int | None, period: str,
                      exclude_funds: bool = True, long_only: bool = False) -> tuple[list[dict], dict]:
    """Backtest ONE market; return (slim trades, coverage entry)."""
    from .universe import load_universe

    # TOP100 #58 — was `full=False`, the BUNDLED CSV: 99 curated NASDAQ mega-caps
    # against the ~1,430 names the live scan actually walks, and the smaller
    # bundled ASX list against ~2,212. The live scan runs `full=True`, so the
    # backtest was evidence about a different, and much larger-cap, market than
    # the one being traded. Runtime is unchanged — `limit` still decides how many
    # frames get downloaded; only WHICH names, and out of what, has moved.
    uni_all = load_universe(mk, full=True)
    if exclude_funds:
        uni_all = [u for u in uni_all
                   if not _is_fund_or_reit({"name": u.get("name"), "sector": u.get("sector")})]
    # hc4-3: with the funds go the listed products the live bot refuses
    # (--include-funds keeps both). `universe` counts what is left.
    uni, product_rule = sample_less_products(uni_all, limit, apply=exclude_funds, market=mk)
    universe = len(uni_all) - (product_rule["universe_removed"] if product_rule else 0)
    log.info("[%s] downloading %d of %d tickers (%s) ...", mk, len(uni), universe, period)
    if product_rule:
        log.info("[%s] product rule: %d names out of the universe, %d of the %d drawn",
                 mk, product_rule["universe_removed"], product_rule["draw_removed"],
                 product_rule["drawn"])
    frames, sources = fetch_market_frames(mk, uni, period)
    meta = {u["yf"]: u for u in uni}
    trades: list[dict] = []
    stats: dict = {}
    for yf, df in frames.items():
        u = meta.get(yf, {})
        try:
            trades.extend(replay_symbol(df, mk, u.get("symbol", yf), u.get("name", yf),
                                        u.get("sector", ""), long_only=long_only, stats=stats))
        except Exception as e:
            log.warning("[%s] %s replay error: %s", mk, yf, e)
    log.info("[%s] %d trades from %d symbols", mk, len(trades), len(uni))
    # `universe` / `sampled_pct` are the half that makes `symbols` readable. A
    # bare "symbols: 60" invites the reading "the market has 60 names in it";
    # 60 of 1,987 is the same run described honestly, and it is the number a
    # reader needs before deciding what the expectancy below is worth.
    cov = {
        "symbols": len(uni), "universe": universe,
        "sampled_pct": round(100 * len(uni) / max(universe, 1), 1),
        "trades": len(trades),
        "priced": len(frames), "data_sources": sources,
        "cooldown_blocked": int(stats.get("cooldown_blocked", 0)),
        # This market's own run: _keep_last_good can carry it past the file's.
        "period": period,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if product_rule:
        cov["product_rule"] = product_rule      # absent = the rule did not apply
    return [_slim(t) for t in trades], cov


# ── portfolio-level simulation ───────────────────────────────────────────────
# The per-trade replay answers "does a signal have edge?"; this answers the
# question the bot actually lives with: does that edge SURVIVE slot contention
# once the book rules (slot cap, one/symbol, sector cap, cooldown) compete for
# capital? Chronological, per market, using the same rules as the live bot.
# The time stop and daily/weekly guards need intra-trade price paths the slim
# records don't carry, so they are NOT simulated (noted in the output).

def _stop_pct(tr: dict) -> float | None:
    """|entry − ORIGINAL stop| as a % of entry, or None when it is unknowable.

    Read ``risk``, never ``stop``. ``stop`` TRAILS (``vivek_journal._mark``
    writes the moved stop back onto the trade), so a trade that reached TP1
    carries a BREAKEVEN stop and ``abs(entry - stop)`` is 0 — which the gates
    below would read as a 0% stop and reject as ``stop_too_tight``. Every trade
    that trailed is a trade that went far enough to take TP1, i.e. a WINNER, so
    the fallback that looks reasonable would have deleted winners specifically
    and improved every metric it touched. ``risk`` is the distance frozen at
    fill and never rewritten, which is the number the live gate saw.

    Returns None rather than guessing for pre-#69 slim records that carry no
    ``risk`` at all. The caller does not gate those — the same treatment they
    got before #68 existed, so a merged run mixing old and new records reports
    the old population for the old half instead of silently culling its winners.
    """
    entry = tr.get("entry")
    risk = tr.get("risk")
    if not entry or entry <= 0 or not risk or risk <= 0:
        return None
    return abs(risk) / entry * 100.0


def _bot_gate(tr: dict) -> str | None:
    """Replay the live bot's pre-trade TRADEABILITY gates. Skip code, or None.

    TOP100 #68. ``not_simulated`` listed the time stop, the two loss guards and
    the ADV gates — and quietly omitted these three, which are not exotic: they
    are the reason a real book cannot take a $0.021 ASX micro-cap or a plan
    whose structural stop sits 95% from entry. The sim was therefore crediting
    the portfolio with trades the bot would have refused at the door, and doing
    it while publishing a list that read as exhaustive. An incomplete caveat is
    worse than none, because it is the thing a reader checks INSTEAD of reading
    the code.

    All three are computable from a slim record — they are functions of entry
    price and stop distance only — so the honest fix is to simulate them and
    shorten the list, not to lengthen it. What genuinely cannot be replayed
    stays out: the earnings buffer needs a historical calendar, the ADV gates
    need historical volume the slim record does not carry, and both guards need
    intra-trade price paths.

    Gate ORDER mirrors ``vivek_bot`` exactly — the two stop-distance tests in
    ``evaluate_setup``, then ``min_price`` in ``plan_trade`` — so a trade that
    fails two of them is attributed to the same one the live log would name.

    ``min_price`` reads ``entry`` where the live gate reads the row's scan-time
    ``price``. They are not the same field and the difference is deliberate: a
    slim record has no scan-time price, and the question the floor asks — "is
    this fillable at a price whose spread is not worth multiple R" — is a
    question about the price you TRANSACT at, which in this replay is the entry.
    """
    pct = _stop_pct(tr)
    if pct is not None:
        hi = float(getattr(config, "VIVEK_BOT_MAX_STOP_PCT", 0) or 0)
        if hi > 0 and pct > hi:
            return "wide_stop"
        lo = float(getattr(config, "VIVEK_BOT_MIN_STOP_PCT", 0) or 0)
        if lo > 0 and pct < lo:
            return "stop_too_tight"
    floors = getattr(config, "VIVEK_BOT_MIN_PRICE", None) or {}
    floor = float(floors.get(tr.get("market"), floors.get("default", 0)) or 0)
    entry = float(tr.get("entry") or 0)
    if floor > 0 and 0 < entry < floor:
        return "min_price"
    return None


def portfolio_sim(trades: list[dict]) -> dict:
    from collections import Counter
    from .broker.vivek_bot import _sector_key

    grades = tuple(getattr(config, "VIVEK_BOT_GRADES", ("A+",)) or ("A+",))
    long_only = not getattr(config, "VIVEK_BOT_ALLOW_SHORTS", True)
    _c = getattr(config, "VIVEK_BOT_ENTRY_CELLS", None)
    cells = dict(_c) if isinstance(_c, dict) and _c else {}
    # Slot count. The live book's binding constraint is now a GLOBAL cap shared
    # across markets (VIVEK_BOT_MAX_OPEN_TOTAL), but this sim runs one market at
    # a time and structurally cannot model cross-market contention. Using the
    # per-market cap (equal to the global one) would let each of 3 markets fill
    # a whole book and overstate how many trades the real book can carry, so the
    # sim gets that market's AVERAGE share of the shared cap instead. A market
    # that wins contention can hold more than this live; the sim is deliberately
    # the conservative reading, and it keeps these numbers comparable with the
    # published history from when the cap really was per-market.
    max_pos = config.VIVEK_BOT_MAX_POSITIONS
    _total_cap = int(getattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 0) or 0)
    if _total_cap:
        max_pos = min(max_pos, max(1, _total_cap // max(len(config.MARKETS), 1)))
    max_sector = int(getattr(config, "VIVEK_BOT_MAX_PER_SECTOR", 0) or 0)
    cooldown = cooldown_days()

    # TOP100 #68 — the tradeability gates run HERE, in the eligibility filter,
    # because that is where they run live: `evaluate_setup` and `plan_trade`
    # both reject before a slot is ever considered. So they shrink `eligible`
    # too, not just `portfolio` — `eligible` means "every signal the bot would
    # have been willing to take", and a 95%-stop plan was never one of those.
    gate_skips: Counter = Counter()
    ungated = 0
    level_gated = 0
    allow = level_allow()
    elig = []
    for t in trades:
        if (t.get("grade") not in grades
                or t.get("entry_type") not in set(cells.get(t.get("timeframe")) or ())
                or (long_only and t.get("direction") != "long")
                or not t.get("entry_date") or not t.get("exit_date")):
            continue
        # REFINE200 #149 -- the live LEVEL gate (vivek_run._apply_level_gate,
        # VIVEK_BOT_LEVEL_TF_ALLOW): only a row reacting at a weekly/3d level
        # reaches decide(), and a blank level_tf is dropped (fail-closed). The
        # sim claimed "the same rules as the live bot" while letting h4-level
        # trades fill its slots.
        if not level_ok(t, allow):
            level_gated += 1
            continue
        code = _bot_gate(t)
        if code:
            gate_skips[code] += 1
            continue
        if not t.get("risk"):
            # Counted, not hidden: a record with no `risk` skipped the two
            # stop-distance gates entirely (see `_stop_pct`). A non-zero number
            # here means part of this population is reported on the OLD rules.
            ungated += 1
        elig.append(t)
    if not elig:
        return {"note": "no bot-eligible trades with entry dates (re-run the "
                        "backtest to regenerate trades with entry_date)",
                "eligible": _metrics([]), "portfolio": _metrics([]),
                "level_gated": level_gated}

    walk = {tf: i for i, tf in enumerate(cells)}
    taken_all: list[dict] = []
    skips: Counter = Counter()
    peak_open = 0
    for mk in sorted({t["market"] for t in elig}):
        # Same-day ties go in the bot's own cell walk (VIVEK_BOT_ENTRY_CELLS).
        trs = sorted((t for t in elig if t["market"] == mk),
                     key=lambda t: (t["entry_date"], walk[t["timeframe"]], t["symbol"]))
        open_pos: list[dict] = []
        open_syms: set = set()
        sector_count: Counter = Counter()
        cooldown_until: dict = {}
        for t in trs:
            day = t["entry_date"]
            still = []
            for p in open_pos:                       # free slots exited BEFORE today
                if p["exit_date"] < day:
                    open_syms.discard(p["symbol"])
                    sk = _sector_key(p["symbol"], p.get("sector"), mk)
                    if sk:
                        sector_count[sk] -= 1
                    if cooldown and p.get("exit_reason") == "stop":
                        cooldown_until[p["symbol"]] = _add_days(p["exit_date"], cooldown)
                else:
                    still.append(p)
            open_pos = still
            sym, sk = t["symbol"], _sector_key(t["symbol"], t.get("sector"), mk)
            if sym in open_syms:
                skips["dup_symbol"] += 1
            elif cooldown_until.get(sym, "") >= day:
                skips["cooldown"] += 1
            elif len(open_pos) >= max_pos:
                skips["book_full"] += 1
            elif max_sector and sk and sector_count[sk] >= max_sector:
                skips["sector_cap"] += 1
            else:
                open_pos.append(t)
                open_syms.add(sym)
                if sk:
                    sector_count[sk] += 1
                taken_all.append(t)
                peak_open = max(peak_open, len(open_pos))

    return {
        "params": {"max_positions": max_pos, "max_per_sector": max_sector,
                   "cooldown_days": cooldown, "long_only": long_only,
                   "grades": list(grades),
                   "entry_cells": {tf: list(ets) for tf, ets in cells.items()},
                   "level_tf_allow": list(allow),
                   # Say what IS replayed, not only what is not — a bare
                   # "not_simulated" list invites the reader to assume
                   # everything absent from it was modelled, which is the
                   # assumption #68 was about.
                   "simulated_gates": ["level_gate", "min_price", "max_stop_pct", "min_stop_pct",
                                       "max_positions", "one_per_symbol",
                                       "max_per_sector (NASDAQ rows carry no sector)",
                                       "reentry_cooldown"],
                   "not_simulated": ["one_per_company", "fill_rr (a break's or a reclaim's R:R at the fill)",
                                     "time_stop", "daily_guard", "weekly_guard",
                                     "earnings_buffer (no historical calendar)",
                                     "adv_gates (no historical ADV)",
                                     "cross_market_contention (one market at a time)"]},
        "eligible": _metrics(elig),          # unconstrained: every bot-eligible signal
        "portfolio": _metrics(taken_all),    # what the book rules actually let through
        "taken": len(taken_all), "skipped": dict(skips), "peak_open": peak_open,
        # Rejected at the door by `_bot_gate`, before slot contention. Kept
        # apart from `skipped` on purpose: these are trades the bot would never
        # have wanted, `skipped` are trades it wanted and had no room for, and
        # summing them would answer neither question.
        "gated": dict(gate_skips), "gated_unknown_stop": ungated,
        # Rows the level gate drops before the bot ever sees them (counted
        # apart from `gated`: they are not trades the bot refused, they are
        # rows it is never shown).
        "level_gated": level_gated,
    }


def build_report(trades: list[dict], coverage: dict, params: dict, status: str) -> dict:
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status,                                  # "partial" while streaming, "complete" when done
        # TOP100 #61 — every `*_usd` figure below is in this currency, converted
        # at this rate. Published rather than assumed: a total that silently
        # changed units between report versions would be unreadable next to last
        # month's copy, which is the one comparison this file exists to support.
        "currency": config.REPORT_CURRENCY,
        "fx": fx_rates(),
        "params": params,
        "coverage": coverage,
        "results": aggregate(trades),
        "portfolio": portfolio_sim(trades),
        "trades": trades,
        "caveats": [
            "Survivorship bias — today's universe excludes delisted names.",
            data_source_caveat(),
            "Intrabar fills assume the stop fills before the target within a bar.",
            # REFINE200 #146 -- the FILL PRICE, not only the order: the
            # headline books a stop at the bar's worst print, which no
            # resting stop gets except on a gap.
            "Stop fill: " + STOP_FILL_NOTE + ". The headline (realized_r, "
            "expectancy_r, total_r) is the worst print; *_house is the owner's "
            "house rule (rmodel.HOUSE_STOP_FILL). Exit timing is identical "
            "under both, so the two columns describe one set of trades.",
            # REFINE200 #156
            "Re-entry cooldown: after a full stop-out no new entry on the "
            "symbol for params.reentry_cooldown_days (the live bot's rule), "
            "applied in the replay itself; coverage[market].cooldown_blocked "
            "counts the refused re-entries.",
            "A+ setups are rare, so trade counts (N) can be small and noisy.",
            "4H is not backtested (no deep intraday history).",
            "Dollar columns (total_usd, max_dd_usd) are priced under "
            "params.sizing_mode and are NOT comparable across runs that "
            "changed it — a switch between risk-% and fixed-notional moves "
            "them by an order of magnitude on identical trades. Read total_r "
            "and expectancy_r, which are ratios and carry across.",
            "Portfolio sim: the weekly/3d LEVEL gate, the slot/symbol/sector/"
            "cooldown caps and the price + stop-distance gates ARE replayed "
            "(NASDAQ rows carry no sector, so that cap never binds there); one "
            "position per company, a break's R:R at the fill, the time stop, the "
            "daily/weekly loss guards, the earnings buffer and the ADV gates "
            "are not (no company name, targets, intra-trade price paths, "
            "earnings calendar or historical volume in the slim records), and "
            "it runs one market at a time so cross-market slot contention is "
            "not modelled.",
        ],
    }


def _print(report: dict) -> None:
    r = report["results"]
    def line(label, m):
        pf = "inf" if m["profit_factor"] is None else f"{m['profit_factor']:.2f}"
        hs = m.get("expectancy_r_house")
        hs = "n/a" if hs is None else f"{hs:+.2f}R"
        print(f"  {label:<14} n={m['n']:<4} win {m['win_rate']:>5}%  "
              f"avgR {m['avg_r']:+.2f}  exp {m['expectancy_r']:+.2f}R (house {hs})  "
              f"PF {pf:<5} totR {m['total_r']:+.1f}  ${m['total_usd']:+.0f}  maxDD ${m['max_dd_usd']:.0f}")
    print("\n=== VIVEK 5.0 BACKTEST ===")
    # TOP100 #61 — the console is the surface with no schema, so the units have
    # to be said in words: every `$` below is a converted total, not a native
    # one. `source` is printed rather than only the rate because "0.66 fallback"
    # and "0.66 fx.json" are the same number meaning different things, and the
    # fallback case is the one where the ASX leg may be several percent out with
    # nothing else on screen to hint at it. ASCII only (project rule 9).
    fx = report.get("fx") or {}
    if fx:
        note = " (published rate)" if fx.get("source") == "fx.json" else " (FALLBACK - no fx.json read)"
        print(f"currency: all $ figures are {report.get('currency', '?')} "
              f"@ AUDUSD {fx.get('audusd')}{note}")
    print("params:", report["params"])
    print("coverage:", report["coverage"])
    print("\nOVERALL"); line("overall", r["overall"])
    for grp in ("by_entry_type", "by_timeframe", "by_level_tf", "by_market", "by_grade", "by_direction"):
        print(f"\n{grp.upper()}")
        for k, m in r[grp].items():
            if m["n"]:
                line(k, m)
    port = report.get("portfolio") or {}
    if port.get("portfolio", {}).get("n"):
        print("\nPORTFOLIO (bot book rules applied chronologically)")
        line("eligible", port["eligible"])
        line("portfolio", port["portfolio"])
        print(f"  taken {port['taken']} | peak open {port['peak_open']} | "
              f"skips {port['skipped'] or 'none'}")
    elif port.get("note"):
        print(f"\nPORTFOLIO: {port['note']}")


def _priced_share(cov: dict) -> float:
    return (cov.get("priced") or 0) / (cov.get("symbols") or 1)


def _keep_last_good(mk: str, trades: list[dict], cov: dict, prev: dict) -> tuple[list[dict], dict]:
    """(trades, coverage) to publish for one market. A replay priced on under
    LENS_BACKTEST_MIN_COVERAGE of its sample gives way to the one already
    published (`prev`), if that covered more of the names over the same
    period; its coverage entry then says `kept` and keeps its own run date."""
    if _priced_share(cov) >= config.LENS_BACKTEST_MIN_COVERAGE:
        return trades, cov
    old = (prev.get("coverage") or {}).get(mk) or {}
    period = old.get("period") or (prev.get("params") or {}).get("period")
    keep = period == cov["period"] and _priced_share(old) > _priced_share(cov)
    print(f"::warning::walk-forward [{mk}]: {cov['priced']} of {cov['symbols']} names had data "
          f"(floor {config.LENS_BACKTEST_MIN_COVERAGE:.0%}) - "
          + ("the last good replay is kept" if keep else "no better one to keep, published as measured"))
    if not keep:
        return trades, cov
    return [t for t in prev.get("trades", []) if t.get("market") == mk], {**old, "kept": True}


def main() -> None:
    ap = argparse.ArgumentParser(description="VIVEK 5.0 walk-forward backtest")
    ap.add_argument("--market", action="append", choices=[*config.MARKETS, "all"])
    ap.add_argument("--limit", type=int, default=60, help="max symbols per market (0 = all)")
    ap.add_argument("--period", default=None,
                    help="history period (e.g. 10y, max); default 10y, or "
                         "VIVEK_PARITY_DEFAULT_PERIOD with --parity")
    ap.add_argument("--include-funds", action="store_true",
                    help="don't exclude REITs/ETFs/funds, nor the listed products the bot refuses")
    ap.add_argument("--long-only", action="store_true", help="skip short setups (long-only system)")
    ap.add_argument("--merge", action="store_true",
                    help="merge this run's market(s) into the existing results file (streaming)")
    ap.add_argument("--status", choices=["partial", "complete"],
                    help="override the report status (default: auto)")
    ap.add_argument("--out", default=str(OUT_FILE))
    # Parity mode (n≥30 decision pack): exact live lifecycle + variant grid.
    # Simulation only — does not touch vivek_bot.py / the live book rules.
    ap.add_argument("--parity", action="store_true",
                    help="replay the LIVE bot lifecycle (A/A+ in the entry cells, level "
                         "gate, time stop, ADV, one chronological book across markets) "
                         "and run the variant grid; writes "
                         "data/research/vivek_backtest_parity.json by default")
    ap.add_argument("--workers", type=int, default=0,
                    help="with --parity: processes for the signal pass (0 = every CPU)")
    ap.add_argument("--summary-md", default=None,
                    help="with --parity: APPEND the decision pack as markdown to this "
                         "path (e.g. $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--no-variants", action="store_true",
                    help="with --parity: skip the variant grid (baseline only)")
    ap.add_argument("--exclude-from", default=None,
                    help="with --parity: JSON path of {market:[symbols]} to exclude "
                         "(for out-of-sample runs disjoint from a prior sample)")
    ap.add_argument("--sample-out", default=None,
                    help="with --parity: write the symbols this run's draw landed on as "
                         "JSON (for later --exclude-from)")
    ap.add_argument("--tag", default=None,
                    help="with --parity: mode/tag stamp on the report "
                         "(e.g. parity_oos)")
    ap.add_argument("--summary-dir", default=None,
                    help="with --parity: also write the slim committed summary "
                         "(summary.json + inputs.json, NEXT100 #14) into this "
                         "directory; absent = nothing extra is written")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # The replay drives vivek_bot.manage_position, which logs every TP hit at
    # INFO for the live book. Thousands of replayed trades (x every variant
    # book) would bury the run's own progress lines; this process is a replay.
    logging.getLogger("vivek_bot").setLevel(logging.WARNING)
    markets = list(config.MARKETS) if (not args.market or "all" in args.market) else args.market

    if args.parity:
        from . import vivek_parity as parity
        # Default out/period for parity differ from the Insights walk-forward.
        if args.out == str(OUT_FILE):
            default_name = (config.VIVEK_PARITY_OOS_OUT_FILE if args.exclude_from
                            else config.VIVEK_PARITY_OUT_FILE)
            out = ROOT / default_name
            # The default report is research (data/research/, REFINE200 #63),
            # which holds no fx.json: read the rate the scan publishes beside
            # the Insights report, never the fallback.
            fx_from = OUT_FILE
        else:
            out = pathlib.Path(args.out)
            fx_from = out
        # An explicit --period is honoured as given (an explicit "10y" used to
        # be read as "not given" and silently replaced by the 5y default).
        period = args.period or getattr(config, "VIVEK_PARITY_DEFAULT_PERIOD", "5y")
        workers = args.workers if args.workers > 0 else parity.default_workers()
        set_fx_path(fx_from)
        excl = parity.load_exclude_map(args.exclude_from) if args.exclude_from else None
        tag = args.tag or ("parity_oos" if args.exclude_from else "parity")
        report = parity.run_parity(markets, args.limit or None, period,
                                   run_variants=not args.no_variants,
                                   exclude_map=excl, tag=tag, workers=workers,
                                   summary_dir=args.summary_dir)
        out.parent.mkdir(parents=True, exist_ok=True)
        output.write_json(out, report)
        parity.print_parity(report)
        if args.summary_md:
            with open(args.summary_md, "a", encoding="utf-8") as fh:
                fh.write(parity.summary_markdown(report) + "\n")
        if args.sample_out:
            sample_path = pathlib.Path(args.sample_out)
            sample_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "generated_at": report.get("generated_at"),
                "tag": tag,
                "params": {"limit": args.limit or None, "period": period,
                           "markets": list(markets)},
                # what a later --exclude-from draw leaves out: every name this
                # draw landed on, the listed products it then removed included
                "by_market": parity.drawn_symbol_map(report.get("coverage") or {}),
            }
            output.write_json(sample_path, payload)
            print(f"wrote sample map {sample_path}")
        print(f"\nwrote {out}  (parity complete, markets: {sorted(report.get('coverage', {}))})")
        return

    args.period = args.period or "10y"
    out = pathlib.Path(args.out)
    # TOP100 #61 — before ANY report is built, so the memo cannot be primed from
    # the default location by a stray earlier call. See `set_fx_path`.
    set_fx_path(out)

    # The published report: --merge carries over its OTHER markets (a streamed
    # run), and a market that priced too few names keeps its own entry.
    prev, prior_trades, coverage = {}, [], {}
    if out.exists():
        try:
            prev = json.loads(out.read_text(encoding="utf-8"))
        except Exception as e:
            log.warning("could not read prior results (%s) - starting fresh", e)
    if args.merge:
        prior_trades = [t for t in prev.get("trades", []) if t.get("market") not in markets]
        coverage = {k: v for k, v in prev.get("coverage", {}).items() if k not in markets}

    new_trades = []
    for mk in markets:
        tr, cov = run_market_trades(mk, args.limit or None, args.period,
                                    not args.include_funds, args.long_only)
        tr, cov = _keep_last_good(mk, tr, cov, prev)
        new_trades += tr
        coverage[mk] = cov

    trades = prior_trades + new_trades
    done = set(coverage)
    status = args.status or ("complete" if done >= set(config.MARKETS) else "partial")
    params = {"markets": sorted(done), "limit": args.limit or None, "period": args.period,
              "exclude_funds": not args.include_funds, "long_only": args.long_only,
              # hc4-3: listed products go with the funds while the bot refuses them
              "exclude_products": bool(config.VIVEK_BOT_EXCLUDE_PRODUCTS) and not args.include_funds,
              **_sizing_basis(),
              **replay_params(), "timeframes": list(TIMEFRAMES)}
    report = build_report(trades, coverage, params, status)
    _print(report)
    out.parent.mkdir(parents=True, exist_ok=True)
    # TOP100 #62/#64 — was `out.write_text(json.dumps(report, indent=2))`, which
    # was non-atomic AND took the platform's locale encoding rather than utf-8.
    # This report is the Insights page's proof-of-edge source and the run before
    # it takes hours, so a truncated file here costs a week.
    output.write_json(out, report)
    print(f"\nwrote {out}  (status={status}, markets done: {sorted(done)})")


if __name__ == "__main__":
    main()
