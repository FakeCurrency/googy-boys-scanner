"""VIVEK engine — 5.0Trading.Bull-style setups built around the 200 SMA.

5.0's edge, distilled into mechanical rules:
  * The 200 SMA on the higher timeframes (Weekly, H4) is THE level. Trades are
    reactions at it — a bounce off it as support, a rejection at it as
    resistance, or a break-and-retest.
  * Direction follows the reaction: long when price holds the 200 SMA from above,
    short when it's rejected from below.
  * Every trade defines Entry, SL and TP1/TP2/TP3 up front, with structured
    scale-outs and an SL that only ever moves in the trade's favour.

Data note: the daily scan pipeline gives daily bars. We compute a true Weekly
200 SMA (resampled from a long daily history) and use the Daily 200 SMA as the
"higher-timeframe-below-weekly" proxy for 5.0's H4 level. A real H4 200 SMA needs
intraday infrastructure and is a future upgrade (see ROADMAP); the rules and
grading below are written so that swap is a drop-in.

Grading: A+ (clear Weekly/H4 200 SMA reaction + strong structure) · A (good
interaction + solid structure) · B+ (some relevance, weaker structure) · WATCH
(near the level but missing a clean reaction or structure).
"""

import numpy as np
import pandas as pd

from . import config
from .grading import grade_from_points
from .indicators import atr as calc_atr, pivot_highs, pivot_lows, sma


def _weekly_sma200(df: pd.DataFrame) -> tuple[float | None, int]:
    """Weekly 200 SMA from a daily frame (resampled W-FRI). Returns (value, n_weeks)."""
    try:
        wk = df["Close"].resample("W-FRI").last().dropna()
    except Exception:
        return None, 0
    n = len(wk)
    if n < config.VIVEK_MIN_WEEKLY_BARS:
        return None, n
    window = min(config.VIVEK_SMA, n)         # use full 200 when available, else best effort
    return float(sma(wk, window).iloc[-1]), n


def _structure(df: pd.DataFrame, direction: str) -> float:
    """0..1 structure score: are recent swings stacking in the trade's favour?

    Long wants higher lows (and ideally higher highs); short wants lower highs.
    """
    pw = config.VIVEK_PIVOT_WINDOW
    lows = pivot_lows(df, pw).dropna().tail(3).tolist()
    highs = pivot_highs(df, pw).dropna().tail(3).tolist()
    score = 0.0
    if direction == "long":
        if len(lows) >= 2 and lows[-1] > lows[0]:
            score += 0.6
        if len(highs) >= 2 and highs[-1] >= highs[0]:
            score += 0.4
    else:
        if len(highs) >= 2 and highs[-1] < highs[0]:
            score += 0.6
        if len(lows) >= 2 and lows[-1] <= lows[0]:
            score += 0.4
    return round(score, 2)


def evaluate(df: pd.DataFrame, h4_sma: float | None = None,
             resampled: dict | None = None) -> dict | None:
    """Find a 200 SMA reaction. Returns a signal dict or None if no setup.

    `h4_sma` is the TRUE 4H 200-SMA, and it is optional and defaults to None on
    purpose: None reproduces today's behaviour exactly, where the "h4" level is
    the DAILY 200 as a stand-in (see the levels list below). Passing a real one
    changes which level can be in play, and therefore the direction, the score,
    the grade and which names reach the deck -- a trade decision, and the
    owner's. The parameter exists so that decision can be MEASURED against the
    real engine (scripts/h4_level_ab.py) instead of a re-typed copy of it, and
    so that turning it on later is one caller passing one number rather than a
    rewrite of this function.

    `resampled` (REFINE200 #97, perf only): pass a dict and the 3-Day frame
    this call builds is left in it under "3D", so `build_plans(df, sig,
    resampled=...)` on the SAME frame reuses it instead of resampling again.
    Nothing it returns changes.
    """
    if df is None or len(df) < config.VIVEK_MIN_HISTORY:
        return None

    close = df["Close"]
    price = float(close.iloc[-1])
    if not np.isfinite(price) or price <= 0:
        return None

    daily_sma = float(sma(close, config.VIVEK_SMA).iloc[-1])      # H4 proxy
    weekly_sma, n_weeks = _weekly_sma200(df)
    if not np.isfinite(daily_sma) or daily_sma <= 0:
        return None

    atr = float(calc_atr(df, 14).iloc[-1])
    pw = config.VIVEK_PIVOT_WINDOW
    recent = df.tail(max(2 * pw + 1, 12))
    swing_low = float(recent["Low"].min())
    swing_high = float(recent["High"].max())

    # 3-Day 200 SMA (2026-07-02, the XMR gap): a name can sit exactly AT the
    # 3D-200 while being far from both the Weekly and Daily 200s — previously
    # invisible. Same epoch-anchored resample the 3-Day plan/chart uses.
    sma_3d = None
    if getattr(config, "VIVEK_INCLUDE_3D_LEVEL", False):
        d3 = _resample_3day_ohlc(df)
        if resampled is not None:
            resampled["3D"] = d3
        if d3 is not None and len(d3) >= config.VIVEK_SMA:
            v = float(sma(d3["Close"], config.VIVEK_SMA).iloc[-1])
            if np.isfinite(v) and v > 0:
                sma_3d = v

    # Evaluate each higher-timeframe 200 SMA level; keep the strongest "in play".
    levels = []
    if weekly_sma:
        levels.append(("weekly", weekly_sma))
    if sma_3d:
        levels.append(("3d", sma_3d))
    # The H4 level. `h4_sma` is None in every production path today, so this is
    # the Daily-200 stand-in it has always been; the A/B harness passes a real
    # 4H 200-SMA to measure what switching would do.
    if h4_sma is not None and np.isfinite(h4_sma) and h4_sma > 0:
        levels.append(("h4", float(h4_sma)))
    else:
        levels.append(("h4", daily_sma))   # Daily-200 proxy for the H4 200 SMA

    best = None
    for tf, lvl in levels:
        dist = (price - lvl) / price                  # >0: price above the level
        adist = abs(dist)
        if adist > config.VIVEK_NEAR_TOL:
            continue                                  # not in play
        at_level = adist <= config.VIVEK_AT_LEVEL_TOL

        # Direction + reaction type from how price is sitting relative to the level.
        if price >= lvl:
            direction = "long"                        # holding the level as support
            touched = swing_low <= lvl * (1 + config.VIVEK_AT_LEVEL_TOL)
            reaction = "bounce" if (touched and price > swing_low) else "hold"
        else:
            direction = "short"                       # rejected by the level as resistance
            touched = swing_high >= lvl * (1 - config.VIVEK_AT_LEVEL_TOL)
            reaction = "reject" if (touched and price < swing_high) else "fade"

        struct = _structure(df, direction)
        cand = {
            "tf": tf, "level": lvl, "dist_pct": round(dist * 100, 2),
            "at_level": at_level, "direction": direction, "reaction": reaction,
            "structure": struct,
        }
        # Rank: weekly beats 3d beats h4; then "at level"; then reaction
        # quality; then structure.
        cand["_rank"] = (
            {"weekly": 2, "3d": 1.5}.get(tf, 1)
            + (2 if at_level else 0)
            + (2 if reaction in ("bounce", "reject") else 0)
            + struct
        )
        if best is None or cand["_rank"] > best["_rank"]:
            best = cand

    if best is None:
        return None

    # Confluence bonus: both the Weekly AND Daily 200 SMA near price together.
    # #148 (hc4-2, owner-approved 2026-11-02): this used to test only that the
    # two averages sat within VIVEK_NEAR_TOL of EACH OTHER, so both could be
    # far from the price and still score the point (29 of 49 rows on 14 Oct
    # had one average more than 4% away, 9 had both). Each must now be within
    # VIVEK_NEAR_TOL of the price, which is what the point says it means.
    confluence = w_h4_confluence(price, weekly_sma, daily_sma)

    return {
        "close": price,
        "weekly_sma200": round(weekly_sma, 8) if weekly_sma else None,
        "daily_sma200": round(daily_sma, 8),
        "weekly_bars": n_weeks,
        "atr": round(atr, 8),
        "swing_low": round(swing_low, 8),
        "swing_high": round(swing_high, 8),
        "level_tf": best["tf"],
        "level": round(best["level"], 8),
        "dist_pct": best["dist_pct"],
        "at_level": best["at_level"],
        "direction": best["direction"],
        "reaction": best["reaction"],
        "structure": best["structure"],
        "confluence": confluence,
        "uptrend": best["direction"] == "long",   # for frontend filters that read `uptrend`
    }


def w_h4_confluence(price: float, weekly_sma: float | None, daily_sma: float | None) -> bool:
    """The W+H4 scoring point (#148, hc4-2): the Weekly AND the Daily 200 SMA
    both within VIVEK_NEAR_TOL of the price. (It once tested only that the two
    averages were near EACH OTHER.) NaN-safe: a missing or non-finite average
    scores nothing."""
    tol = config.VIVEK_NEAR_TOL
    try:
        p, w, d = float(price), float(weekly_sma or 0), float(daily_sma or 0)
    except (TypeError, ValueError):
        return False
    if not (p > 0 and w > 0 and d > 0):
        return False
    return abs(p - w) / p <= tol and abs(p - d) / p <= tol


def score_and_grade(sig: dict) -> tuple[int, str | None, list[str]]:
    """Score out of VIVEK_SCORE_MAX, then map to A+/A/B+/WATCH."""
    pts = 0
    fired: list[str] = []

    # 1) Which 200 SMA is in play (the heart of the setup).
    if sig["level_tf"] == "weekly":
        pts += 4
        fired.append("WEEKLY 200 SMA")
    elif sig["level_tf"] == "3d":
        pts += 3
        fired.append("3D 200 SMA")
    else:
        pts += 3
        fired.append("H4 200 SMA")

    # 2) Right at the level vs merely near it (near-only adds nothing — that's
    #    what separates a WATCH from a tradeable grade).
    if sig["at_level"]:
        pts += 2
        fired.append("AT THE LEVEL")

    # 3) Reaction quality — a clean bounce/reject is what makes it actionable.
    if sig["reaction"] in ("bounce", "reject"):
        pts += 2
        fired.append("CLEAN REACTION")

    # 4) Structure stacking in the trade's favour.
    if sig["structure"] >= 0.8:
        pts += 2
        fired.append("STRONG STRUCTURE")
    elif sig["structure"] >= 0.5:
        pts += 1
        fired.append("OK STRUCTURE")

    # 5) Weekly + H4 confluence.
    if sig.get("confluence"):
        pts += 1
        fired.append("W+H4 CONFLUENCE")

    pts = min(pts, config.VIVEK_SCORE_MAX)
    grade = grade_from_points(pts, config.VIVEK_GRADE_CUTOFFS)
    return pts, grade, fired


def _structural_targets(df: pd.DataFrame, direction: str, entry: float, risk: float) -> list[float]:
    """Up to three REAL targets from prior structure, ordered away from entry.

    Longs aim at prior resistance (pivot highs above entry); shorts at prior
    support (pivot lows below entry). Targets must sit between MIN_R and MAX_R
    of risk away, and clustered pivots are merged so the three TPs are distinct.
    Returns [] when there's no usable structure (caller falls back to R-multiples).

    The `risk` guard is `not (risk > 0)` for the same reason `_build_levels`'s is
    (TOP100 #63) — but here it is DEPTH ONLY, and saying so matters more than the
    line: the sole production caller already refuses a non-positive risk before it
    gets here, so nothing reaches this with NaN today. It is written this way so
    the helper stays correct if it ever acquires a second caller, not because a
    path exists. Note the fallback would be worse than the bug it guards: []
    means "no structure, use R-multiples", and R-multiples off a NaN risk are NaN
    targets rather than no plan.
    """
    if not (risk > 0):
        return []
    pw = config.VIVEK_PIVOT_WINDOW
    look = df.tail(config.VIVEK_TARGET_LOOKBACK)
    lo = entry + config.VIVEK_TP_MIN_R * risk
    hi = entry + config.VIVEK_TP_MAX_R * risk
    if direction == "long":
        piv = pivot_highs(look, pw).dropna().tolist()
        cands = sorted(p for p in piv if lo <= p <= hi)
    else:
        lo = entry - config.VIVEK_TP_MAX_R * risk
        hi = entry - config.VIVEK_TP_MIN_R * risk
        piv = pivot_lows(look, pw).dropna().tolist()
        cands = sorted((p for p in piv if lo <= p <= hi), reverse=True)

    picked: list[float] = []
    for p in cands:
        if all(abs(p - q) >= config.VIVEK_TP_CLUSTER_R * risk for q in picked):
            picked.append(float(p))
        if len(picked) == 3:
            break
    return picked


def _build_levels(df: pd.DataFrame, direction: str, entry: float, level: float,
                  swing_low: float, swing_high: float, atr: float) -> dict:
    """The shared SL + TP1/TP2/TP3 construction, given a known entry.

    TPs land on real prior structure where it exists; any remaining slots fall
    back to R-multiples placed strictly beyond the last target so ordering holds.
    R:R is measured to the ACTUAL TP2, so it genuinely varies between setups.
    Returns {} (caller treats as "no plan") when the stop gives non-positive risk.

    TOP100 #63 — "non-positive" now means "not positive", which is not the same
    test and is the whole item. ``risk <= 0`` is False for NaN, so a plan whose
    risk was Not-a-Number was BUILT and published. NaN gets in easily: ``atr``
    is ``max(atr, entry * 0.001)`` and Python's ``max`` propagates NaN (it keeps
    the first argument because ``x > nan`` is False), and ``swing_low`` is a
    rolling min that is NaN over an all-missing window.

    What a NaN-risk plan then does downstream is the reason this is worth the
    token: every gate that should catch it is written as a ``>`` or a ``<``, and
    every one of those is False against NaN, so it passes all of them. ``rr``
    is NaN so ``gate_grade``'s R:R floor does not bite; the bot's ``wide_stop``
    and ``stop_too_tight`` tests both read ``stop_pct = NaN`` and both pass;
    ``size_position``'s ``stop_dist <= 0`` guard passes and books
    ``risk_usd = units * NaN = NaN``. That NaN then lands in the book, and a
    NaN inside a sum makes every later comparison False — which **disarms the
    daily and weekly loss guards for the entire book**, silently, off one bad
    ATR bar. A corrupt row does not merely mis-price itself; it turns off the
    thing that limits the damage.

    Writing it as ``not (risk > 0)`` rather than adding an ``isfinite`` call is
    deliberate: the positive test is the property the caller actually needs, and
    it cannot be satisfied by NaN, by None-turned-nan, or by anything else that
    is not a real positive number. **This can only ever REMOVE a plan, never add
    one** — the docstring above has always promised no plan unless risk is
    positive, so this is the contract being enforced rather than tightened. It
    is still a change to which plans exist and is flagged as such (TOP100 #63);
    reverting is one token.
    """
    atr = max(atr, entry * 0.001)
    buf = atr * config.VIVEK_ATR_STOP_MULT

    if direction == "long":
        stop = min(swing_low, level) - buf
        risk = entry - stop
        scale = config.VIVEK_TP_SCALE_LONG
        sign = 1
    else:
        stop = max(swing_high, level) + buf
        risk = stop - entry
        scale = config.VIVEK_TP_SCALE_SHORT
        sign = -1

    if not (risk > 0):          # TOP100 #63 — NaN fails this; `risk <= 0` did not.
        return {}

    struct = _structural_targets(df, direction, entry, risk)
    tps: list[float] = []
    basis: list[str] = []
    for i in range(3):
        if i < len(struct):
            tps.append(struct[i])
            basis.append("structural")
            continue
        # Fallback R-multiple, forced strictly beyond the previous TP.
        cand = entry + sign * risk * config.VIVEK_TP_R[i]
        if tps:
            min_next = tps[-1] + sign * risk * 0.5
            cand = max(cand, min_next) if direction == "long" else min(cand, min_next)
        tps.append(cand)
        basis.append("measured")

    # A short's price can't go below zero, so a far R-multiple fallback must not
    # imply a negative target. Floor short TPs at a small fraction of entry while
    # keeping them strictly descending.
    if direction == "short":
        floor = entry * config.VIVEK_SHORT_TP_FLOOR
        eps = entry * 0.001
        tps = [max(tps[i], floor + (2 - i) * eps) for i in range(3)]

    rr = round(abs(tps[1] - entry) / risk, 2)   # headline R:R to the ACTUAL TP2

    def rnd(v):
        return round(float(v), 8)

    return {
        "entry": rnd(entry),
        "stop": rnd(stop),
        "tp1": rnd(tps[0]), "tp2": rnd(tps[1]), "tp3": rnd(tps[2]),
        "risk": rnd(risk),
        "rr": rr,
        "direction": direction,
        "scale": scale,                      # fraction booked at TP1/TP2/TP3
        "target": rnd(tps[1]),               # generic field for shared row code
        "trail": rnd(entry),                 # SL→BE after TP1 (5.0 rule)
        "tp_basis": basis,                   # per-TP: "structural" vs "measured"
        "target_basis": basis[1],            # how the headline target was set
        "structural_tps": sum(1 for b in basis if b == "structural"),
    }


def compute_levels(df: pd.DataFrame, sig: dict) -> dict:
    """Entry (= last close), SL, TP1/TP2/TP3 for a signal. Kept for callers/tests
    that want the detection-price plan; the live scan uses build_tf_plan (which
    sets the entry from the fired trigger instead)."""
    lv = _build_levels(df, sig["direction"], sig["close"], sig["level"],
                       sig["swing_low"], sig["swing_high"], sig["atr"])
    return lv or {"rr": 0}


# One aggregation spec for every OHLCV resample. A single `.agg` pass is the
# SAME arithmetic as five per-column resamples (first/max/min/last/sum, NaN
# skipped, an empty bin's sum 0) and is pinned bit-identical to them by
# tests/test_vivek_resample_perf.py -- it builds the bins once instead of five
# times: W-FRI 37ms -> 8ms on a 5-year frame, ~10s of an ASX scan (#97).
_OHLCV_AGG = {"Open": "first", "High": "max", "Low": "min", "Close": "last",
              "Volume": "sum"}


# The resample rule of each higher-timeframe PLAN frame -- the one table
# _resample_weekly_ohlc / _resample_3day_ohlc and the completed-bin test read,
# so "which bin is this daily bar in" is always answered by the same resample.
_HTF_RESAMPLE = {"1W": ("W-FRI", {}), "3D": ("72h", {"origin": "epoch"})}


def _resample_weekly_ohlc(df: pd.DataFrame) -> pd.DataFrame | None:
    """Daily OHLCV -> a true Weekly (W-FRI) OHLCV frame, for the Weekly plan."""
    try:
        rule, kw = _HTF_RESAMPLE["1W"]
        wk = df.resample(rule, **kw).agg(_OHLCV_AGG).dropna()
        return wk if len(wk) else None
    except Exception:
        return None


def _resample_4h_ohlc(df: pd.DataFrame) -> pd.DataFrame | None:
    """HOURLY OHLCV -> a 4-hour OHLCV frame, for the 4H plan (owner, 2026-09-19).

    Takes 1h bars because Yahoo has no 4h interval; the chart buckets the same
    way (public/js/chart.js bucketBars(intraday, 4*3600)), so the candles a
    reader sees and the plan they read are built from the same arithmetic.

    Epoch-anchored buckets, NOT session-anchored: `resample("4h")` cuts on
    00:00/04:00/08:00/... UTC exactly as the chart's `t - t % (4*3600)` does.
    Anchoring to each market's open would produce prettier candles and would
    NOT match the chart, and two 4H series that disagree about where a bar
    starts is the one outcome worth avoiding here.

    THE INDEX IS CONVERTED TO UTC FIRST (REFINE200 #106). yfinance hands
    intraday bars back in the EXCHANGE's zone, and pandas anchors "4h" bins
    on local midnight of the first day: ASX bins fell on 21/01/05Z (AEDT) or
    22/02/06Z (AEST) while the chart's fell on 20/00/04Z, so the 4H plan was
    built from different bars than the 4H candles drawn under it (NASDAQ
    matched only under EDT). In UTC the bins are the chart's, in every DST
    regime. Display only: nothing but the chart's 4H toggle reads this."""
    try:
        idx = getattr(df, "index", None)
        if getattr(idx, "tz", None) is not None:
            df = df.tz_convert("UTC")
        h4 = df.resample("4h").agg(_OHLCV_AGG).dropna()
        return h4 if len(h4) else None
    except Exception:
        return None


def build_h4_plan(df_1h: pd.DataFrame, direction: str) -> dict | None:
    """A real 4H plan from hourly bars, or None if the frame is unusable.

    DISPLAY ONLY, and that fence is the whole design. It is built AFTER scoring
    and grading, attached to the published row's `plans` under "4H", and read by
    nothing else: `gate_tf` in scan.py still considers only ("1W", "3D", "1D"),
    so arming, the headline plan, the grade and therefore which names appear are
    all untouched by it. The engine's own "h4" LEVEL in evaluate() is still the
    Daily-200 proxy -- changing THAT changes scores, and it is the owner's call.
    """
    if df_1h is None or len(df_1h) < config.VIVEK_MIN_TF_BARS:
        return None
    h4 = _resample_4h_ohlc(df_1h)
    if h4 is None or len(h4) < config.VIVEK_MIN_TF_BARS:
        return None
    return build_tf_plan(h4, direction, stamp_time=True)


def _resample_3day_ohlc(df: pd.DataFrame) -> pd.DataFrame | None:
    """Daily OHLCV -> a 3-Day OHLCV frame for the 3-Day plan.

    Bins are EPOCH-anchored 3-calendar-day buckets so they're identical to the
    chart's bucketBars(daily, 3·86400) — the plan, the 3-Day candles and the
    markers therefore line up exactly (same as the Weekly plan aligning with the
    chart's W-FRI resample)."""
    try:
        # "72h" (a tick-like freq) so origin="epoch" actually takes effect — a
        # plain "3D" silently ignores the origin and anchors to the data start.
        rule, kw = _HTF_RESAMPLE["3D"]
        d3 = df.resample(rule, **kw).agg(_OHLCV_AGG).dropna()
        return d3 if len(d3) else None
    except Exception:
        return None


def detect_trigger(frame: pd.DataFrame, direction: str, level: float) -> dict | None:
    """Has a mechanical entry trigger fired on the LAST bar of `frame`?

    Three triggers, checked in VIVEK_TRIGGER_PRIORITY order (first match wins):
      * reclaim — price pierced the 200 SMA within the lookback and the last bar
        closed back through it (a bounce reclaim / rejection close-through).
      * retest  — the last bar tagged the level and closed back the right side of
        it on calm (<= average) volume — a retest that held.
      * break   — the last bar closed beyond the most recent minor swing pivot
        with >= BREAK_VOL_MULT x average volume — a break of small structure.

    Returns {type, entry, bar} (bar = integer index of the trigger bar) or None
    when the setup is merely WATCHING. `entry` is the trigger price, NOT just the
    close — a retest enters at the level, a break enters at the broken pivot.
    """
    n = len(frame)
    if n < 3:
        return None
    high = frame["High"].to_numpy(dtype=float)
    low = frame["Low"].to_numpy(dtype=float)
    close = frame["Close"].to_numpy(dtype=float)
    vol = frame["Volume"].to_numpy(dtype=float)
    last = n - 1
    lc = close[last]
    is_long = direction == "long"
    k = min(config.VIVEK_TRIGGER_LOOKBACK, n - 1)
    avg_vol = float(np.nanmean(vol[-20:])) if n >= 5 else float(np.nanmean(vol) or 0.0)
    at_tol = level * config.VIVEK_AT_LEVEL_TOL

    candidates: dict[str, dict] = {}

    # reclaim — pierced the level recently and the last bar is the FIRST close
    # back through it. Without the first-close condition a single touch kept
    # the setup "armed reclaim" for ~6 consecutive daily scans, with the entry
    # drifting to each new close (up to ~4% off the true trigger) — the bot
    # then bought the most whipsaw-prone bar, not the reclaim itself. It reads
    # only the last two bars of `frame` (last and last-1) -- causal only if the
    # frame's last bar is COMPLETE. scan.py trims a forming DAILY bar; the 1W
    # (W-FRI) and 3D (72h) frames from _resample_*_ohlc include a still-forming
    # final bin, so on those this fires on a partial candle unless
    # build_plans drops it (VIVEK_HTF_COMPLETED_BINS, audit 2026-12-02 B1/PR-5).
    if is_long:
        pierced = any(low[i] <= level for i in range(last - k, last + 1))
        if pierced and lc > level and close[last - 1] <= level:
            candidates["reclaim"] = {"type": "reclaim", "entry": float(lc), "bar": last}
    else:
        pierced = any(high[i] >= level for i in range(last - k, last + 1))
        if pierced and lc < level and close[last - 1] >= level:
            candidates["reclaim"] = {"type": "reclaim", "entry": float(lc), "bar": last}

    # retest — last bar tagged the level and held, on calm volume. Enter at the level.
    if is_long:
        held = low[last] <= level + at_tol and lc > level
    else:
        held = high[last] >= level - at_tol and lc < level
    if held and avg_vol > 0 and vol[last] <= avg_vol * config.VIVEK_RETEST_VOL_MULT:
        candidates["retest"] = {"type": "retest", "entry": float(level), "bar": last}

    # break — last bar closed beyond the most recent minor pivot with volume.
    piv_fn = pivot_highs if is_long else pivot_lows
    piv = piv_fn(frame, config.VIVEK_PIVOT_WINDOW).dropna()
    if len(piv):
        brk = float(piv.iloc[-1])
        broke = (lc > brk) if is_long else (lc < brk)
        if broke and config.VIVEK_BREAK_FRESH_PIVOT:
            # Audit 2026-12-02 item 4 / B3 (hc4-3 candidate): the break must be
            # the FIRST close beyond this pivot since it formed -- the break
            # twin of the reclaim's first-close guard. A pivot already closed
            # through is CONSUMED and cannot re-arm weeks later with a stale
            # entry; a new break needs a newer pivot. Pivot detection itself is
            # unchanged (a pivot is only confirmed VIVEK_PIVOT_WINDOW bars
            # later); positions come from the same function on a positional
            # index so a duplicated date label cannot misplace the pivot bar.
            pos = piv_fn(frame.reset_index(drop=True), config.VIVEK_PIVOT_WINDOW).dropna()
            p = int(pos.index[-1])
            between = close[p + 1:last]
            if is_long:
                broke = not bool(np.any(between > brk))
            else:
                broke = not bool(np.any(between < brk))
        if broke and avg_vol > 0 and vol[last] >= avg_vol * config.VIVEK_BREAK_VOL_MULT:
            candidates["break"] = {"type": "break", "entry": brk, "bar": last}

    for name in config.VIVEK_TRIGGER_PRIORITY:
        if name in candidates:
            return candidates[name]
    return None


def _recent_reaction_bar(frame: pd.DataFrame, direction: str, level: float) -> int | None:
    """Index of the most recent bar that reacted AT the level (within AT_LEVEL_TOL)."""
    n = len(frame)
    low = frame["Low"].to_numpy(dtype=float)
    high = frame["High"].to_numpy(dtype=float)
    for i in range(n - 1, max(-1, n - 60) - 1, -1):
        near = (abs(low[i] - level) / level <= config.VIVEK_AT_LEVEL_TOL) if direction == "long" \
            else (abs(high[i] - level) / level <= config.VIVEK_AT_LEVEL_TOL)
        if near:
            return i
    return None


def build_tf_plan(frame: pd.DataFrame, direction: str, stamp_time: bool = False,
                  arm: bool = True) -> dict | None:
    """A full timeframe plan for `frame`: the 200 SMA level, structural SL/TPs,
    and the trigger state — all from ONE place (Python), so the row, chart and
    bot read identical numbers. Returns None when the frame is too short.

    TOP100 #72 — the level is NOT always a 200 SMA, and now it says so.
    ``w = min(VIVEK_SMA, n)`` with ``VIVEK_MIN_TF_BARS = 30`` means a plan can be
    built on a **30**-period average and published into a field the row, the
    chart and the bot all read as "the 200 SMA". Weekly is where this actually
    bites: five years of daily bars is only ~260 weeks, so a name listed three
    years ago resamples to ~156 and its "weekly 200 SMA" is a 3-year average.
    Two names side by side on the same page, same label, different indicator.

    ``sma_window`` has carried the real number since the beginning and NOTHING
    read it — grepped across ``.py``, ``.js`` and ``.html``, it appeared at this
    line and nowhere else. So the fix is to SURFACE it, not to delete an unused
    field: ``sma_proxy`` is the boolean a badge or a filter can act on, and it
    is derived here rather than recomputed by each reader against its own copy
    of 200.

    Deliberately NOT a gate. Refusing short-history plans would change which
    trades get taken, and the shorter average is often the honest best effort —
    a two-year-old listing has no 200-week history and never will until it ages.
    The defect was never the fallback; it was the fallback being silent.
    """
    n = len(frame)
    if n < config.VIVEK_MIN_TF_BARS:
        return None
    close = frame["Close"]
    w = min(config.VIVEK_SMA, n)
    level = float(sma(close, w).iloc[-1])
    if not np.isfinite(level) or level <= 0:
        return None
    atr = float(calc_atr(frame, 14).iloc[-1])
    pw = config.VIVEK_PIVOT_WINDOW
    recent = frame.tail(max(2 * pw + 1, 12))
    swing_low = float(recent["Low"].min())
    swing_high = float(recent["High"].max())

    # arm=False (only _htf_plan under VIVEK_HTF_COMPLETED_BINS, for a completed
    # bin whose trigger was already offered on an earlier daily bar) reports
    # the plan as WATCHING; the default leaves every other caller unchanged.
    trigger = detect_trigger(frame, direction, level) if arm else None
    entry = trigger["entry"] if trigger else float(close.iloc[-1])
    lv = _build_levels(frame, direction, entry, level, swing_low, swing_high, atr)
    if not lv:
        return None

    def _date(i):
        try:
            return frame.index[i].strftime("%Y-%m-%d")
        except Exception:
            return None

    def _ts(i):
        # Epoch seconds of the bar's start (REFINE200 #106). An intraday plan
        # has several bars a day, so the date alone put the chart's 4H
        # reaction/trigger marker -- and REPLAY's start -- on the FIRST bar of
        # that date. Only intraday plans carry it (stamp_time).
        try:
            t = pd.Timestamp(frame.index[i])
            t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
            return int(t.timestamp())
        except Exception:
            return None

    react_i = _recent_reaction_bar(frame, direction, level)
    stamps = {}
    if stamp_time:
        stamps = {"trigger_ts": _ts(trigger["bar"]) if trigger else None,
                  "reaction_ts": _ts(react_i) if react_i is not None else None}
    return {
        **lv,
        "level": round(level, 8),
        "swing_high": round(swing_high, 8),
        "swing_low": round(swing_low, 8),
        "sma_window": w,                                  # < 200 on short histories
        "sma_proxy": bool(w < config.VIVEK_SMA),           # TOP100 #72 — say so
        "armed": trigger is not None,
        "entry_trigger": trigger["type"] if trigger else None,
        "trigger_bar": _date(trigger["bar"]) if trigger else None,
        "reaction_bar": _date(react_i) if react_i is not None else None,
        **stamps,
        "bars": n,
    }


def _bins_spanned(stamps, tf: str) -> int:
    """How many distinct `tf` bins the timestamps fall in (same rule as the
    plan frame, so a tz-aware index is binned exactly as the plan is)."""
    rule, kw = _HTF_RESAMPLE[tf]
    s = pd.Series(1.0, index=pd.DatetimeIndex(list(stamps)))
    return int((s.resample(rule, **kw).count() > 0).sum())


def _bin_complete_at(ts, tf: str) -> bool:
    """Is the bin holding daily bar `ts` complete when `ts` is the LAST daily
    bar? Yes iff the next CALENDAR day falls in a later bin. DateOffset keeps
    the wall time across a DST change (a fixed 24h would not)."""
    t = pd.Timestamp(ts)
    return _bins_spanned([t, t + pd.DateOffset(days=1)], tf) == 2


def _final_bin_complete(daily: pd.DataFrame, htf: pd.DataFrame | None,
                        tf: str) -> bool | None:
    """Is the FINAL bin of `htf` (resampled from `daily`) complete? Decided
    from the DATA alone, never the wall clock (audit 2026-12-02 B1/PR-5): the
    bin is complete iff the day after the last daily bar re-bins into a later
    bin under the plan frame's own resample rule -- so a tz-aware index (bins
    labelled off midnight) is judged as it is binned, not by label arithmetic.
    The live scan and the replay -- which calls this on df.iloc[:j+1] -- agree
    bar for bar.

    The daily frame reaching here has already lost a forming DAILY bar
    (scan.py, VIVEK_DROP_FORMING_BAR). A bin whose last calendar day has no
    trading bar (a Friday holiday; a 3D bin ending on a weekend) reads as
    forming until the next bin's first bar arrives -- late, never early.
    None when it cannot be told."""
    if tf not in _HTF_RESAMPLE or htf is None or not len(htf) \
            or daily is None or not len(daily):
        return None
    try:
        return bool(_bin_complete_at(daily.index[-1], tf))
    except Exception:
        return None


def _completion_is_new(daily: pd.DataFrame, tf: str) -> bool:
    """With the forming final bin dropped, is the bin now LAST in the plan
    frame being seen complete for the FIRST time on this daily bar? True iff
    the forming bin holds only the last daily bar AND the bar before it did
    not already show its own bin complete (e.g. a Friday close). So a
    completed-bin trigger is offered on exactly one daily bar: the bin's last
    day, or -- after a Friday holiday / a 3D bin ending on a weekend -- the
    next bin's first bar."""
    if daily is None or len(daily) < 2:
        return False
    try:
        a, b = daily.index[-2], daily.index[-1]
        return _bins_spanned([a, b], tf) == 2 and not _bin_complete_at(a, tf)
    except Exception:
        return False


def _htf_plan(daily: pd.DataFrame, htf: pd.DataFrame | None, tf: str,
              direction: str) -> dict | None:
    """A 1W / 3D plan, with `bar_complete` (report only) on it. With
    VIVEK_HTF_COMPLETED_BINS a forming final bin is dropped first, so the
    level, trigger and SL/TPs read completed candles only and every plan says
    bar_complete true; the completed bin's trigger is ARMED only on the one
    daily bar its completion is first seen (the reclaim's first-close guard,
    one level up): without that a completed week stayed "armed" at its own
    close for the whole next week while price drifted (audit repair,
    2026-12-02). Off, the frame is used as it always was and the field says
    honestly whether its final (trigger) bin was complete."""
    if htf is None:
        return None
    complete = _final_bin_complete(daily, htf, tf)
    arm = True
    if config.VIVEK_HTF_COMPLETED_BINS:
        if complete is False:
            htf = htf.iloc[:-1]
            if not len(htf):
                return None
            complete = True
            arm = _completion_is_new(daily, tf)
    plan = build_tf_plan(htf, direction, arm=arm)
    if plan and complete is not None:
        plan["bar_complete"] = complete
    return plan


def build_plans(df: pd.DataFrame, sig: dict, resampled: dict | None = None) -> dict:
    """Per-timeframe plans for a signal's direction. The Daily plan is the row/bot
    headline; the 3-Day and Weekly plans each get their OWN 200-SMA reaction so
    the chart's 3D and W toggles surface real setups (not a Daily reference).

    `resampled`: the dict `evaluate(df, resampled=...)` filled for this SAME
    frame -- its 3-Day frame is reused rather than rebuilt (#97)."""
    direction = sig["direction"]
    plans: dict[str, dict] = {}
    p1d = build_tf_plan(df, direction)
    if p1d:
        plans["1D"] = p1d
    if resampled is not None and "3D" in resampled:
        d3 = resampled["3D"]
    else:
        d3 = _resample_3day_ohlc(df)
    # 1W / 3D go through _htf_plan (audit 2026-12-02 B1/PR-5): the PLAN frame
    # may drop a forming final bin; `d3` itself is not modified, so
    # evaluate()'s 3D scoring level (shared via `resampled`) is unchanged.
    if d3 is not None:
        p3d = _htf_plan(df, d3, "3D", direction)
        if p3d:
            plans["3D"] = p3d
    wk = _resample_weekly_ohlc(df)
    if wk is not None:
        p1w = _htf_plan(df, wk, "1W", direction)
        if p1w:
            plans["1W"] = p1w
    return plans


def build_markers(plans: dict) -> dict:
    """Chart markers per timeframe, derived from the plans so the chart no longer
    computes its own. At most two per TF (the reaction at the level + the trigger
    bar) — deliberately minimal to keep the chart readable."""
    out: dict[str, list] = {}
    for tf, p in plans.items():
        ms = []
        if p.get("reaction_bar"):
            ms.append({"date": p["reaction_bar"], "kind": "reaction"})
            if p.get("reaction_ts") is not None:
                ms[-1]["ts"] = p["reaction_ts"]       # intraday: the exact bar (#106)
        if p.get("trigger_bar"):
            ms.append({"date": p["trigger_bar"], "kind": "trigger", "label": p.get("entry_trigger")})
            if p.get("trigger_ts") is not None:
                ms[-1]["ts"] = p["trigger_ts"]
        out[tf] = ms
    return out


_CELL_LEVEL_KEYS = ("entry", "stop", "tp1", "tp2", "tp3")


def first_cell_tf(plans: dict, cells: dict | None) -> str | None:
    """The timeframe of the plan the bot walks to (#7, hc4-2, owner-approved
    2026-11-02): the FIRST plan, in the cell table's order (1W, 3D, 1D), that
    is armed, carries a complete level set and whose trigger the cell lists --
    exactly the walk vivek_bot._pick_plan makes. None when no plan qualifies.

    scan.py and vivek_backtest.py grade a row on THIS plan when there is one,
    so a 1W retest (no cell) with a poor R:R no longer marks the row down
    while the bot would trade the armed 3D reclaim underneath it; without
    one, they fall back to the first armed plan of any trigger, as before."""
    for tf, triggers in (cells or {}).items():
        p = (plans or {}).get(tf) or {}
        if (p.get("armed") and all(p.get(k) is not None for k in _CELL_LEVEL_KEYS)
                and p.get("entry_trigger") in set(triggers or ())):
            return tf
    return None


def gate_grade(grade: str | None, sig: dict, rr: float, armed: bool = True) -> tuple[str | None, list[str]]:
    """Apply 5.0's hard requirements the raw structural score can't see.

    A tradeable grade (A+/A) needs BOTH a fired trigger (ARMED — not price merely
    sitting near the SMA) AND enough room to TP2. Otherwise the setup is demoted
    to B+ (WATCHING) with a chip explaining why. This keeps the A+/A list short
    and genuinely actionable.
    """
    if grade not in ("A+", "A"):
        return grade, []
    notes: list[str] = []
    if not armed:
        grade = "B+"
        notes.append("WATCHING (no trigger)")
    if rr < config.VIVEK_MIN_TRADEABLE_RR:
        grade = "B+"
        notes.append(f"LOW R:R ({rr:.1f})")
    return grade, notes


def apply_grade_hysteresis(score: int, raw_grade: str | None, prev_grade: str | None,
                           cutoffs: list | None = None, margin: int | None = None,
                           prev_dir: str | None = None, cur_dir: str | None = None,
                           held_runs: int = 0,
                           max_runs: int | None = None) -> tuple[str | None, int]:
    """Hold a setup's PREVIOUS (higher) grade across scans unless its score has
    clearly dropped — i.e. more than `margin` points below that grade's cutoff.

    This only smooths SCORE-boundary wobble (the A+↔A flip-flop from tiny
    scan-to-scan data differences); it is applied BEFORE gate_grade, so a genuine
    state change (un-armed, or R:R falling below the minimum) still demotes the
    setup. Promotions are never held back. A no-op when there's no prior grade.

    Two hard bounds (2026-07 — the ratchet fix):
      * A hold never survives a LONG<->SHORT direction flip: the previous badge
        described the OPPOSITE trade.
      * A hold may renew at most `max_runs` consecutive scans. prev_grade comes
        from the published (already-held) output, so an unbounded hold let a
        7-scorer stay A+ forever — silently lowering the bot's A+ bar.

    Returns (grade, held_runs) — persist held_runs on the row and feed it back.
    """
    cutoffs = config.VIVEK_GRADE_CUTOFFS if cutoffs is None else cutoffs
    margin = config.VIVEK_GRADE_HYSTERESIS if margin is None else margin
    max_runs = (getattr(config, "VIVEK_GRADE_HYSTERESIS_MAX_RUNS", 3)
                if max_runs is None else max_runs)
    if not prev_grade or prev_grade == raw_grade or margin <= 0:
        return raw_grade, 0
    if prev_dir and cur_dir and prev_dir != cur_dir:
        return raw_grade, 0                      # flipped sides — fresh grade
    rank = {g: i for i, (g, _) in enumerate(cutoffs)}   # A+ = 0 (best)
    cut = dict(cutoffs)
    if prev_grade not in rank or raw_grade not in rank:
        return raw_grade, 0
    # Only a demotion (raw is a worse tier than prev) is eligible to be held,
    # only while the score is within `margin` of the previous grade's cutoff,
    # and only for max_runs consecutive scans.
    if (rank[raw_grade] > rank[prev_grade] and score >= cut[prev_grade] - margin
            and held_runs < max_runs):
        return prev_grade, held_runs + 1
    return raw_grade, 0


# Entry-type categories — how price is interacting with the 200 SMA. Used by the
# dashboard's filter chips so the user can sort setups by the trade trigger and
# read overall market behaviour around the level. A setup can match more than one.
ENTRY_TYPES = ["reclaim", "retest", "break"]
ENTRY_TYPE_LABELS = {
    "reclaim": "Close back above 200 SMA after rejection",
    "retest":  "Retest with confirmation",
    "break":   "Break of small structure near 200 SMA",
}


def entry_types(sig: dict) -> list[str]:
    """Classify a 200-SMA interaction into one or more entry types (heuristic).

    * reclaim — a clean reaction at the level: price was pushed to the 200 SMA and
      closed back through it (bounce off support / rejection at resistance).
    * retest  — price is sitting right AT the level and holding, with confirming
      structure (a retest that held).
    * break   — recent swings are stacking strongly in the trade's direction near
      the level (a break of small structure / momentum entry).
    """
    react = sig.get("reaction")
    at = bool(sig.get("at_level"))
    struct = sig.get("structure", 0) or 0
    types: list[str] = []
    if react in ("bounce", "reject"):
        types.append("reclaim")
    if at and struct >= 0.5:
        types.append("retest")
    if struct >= 0.8:
        types.append("break")
    if not types:                      # every setup is near the level — default to retest
        types.append("retest")
    return types


def build_detail(df: pd.DataFrame, sig: dict, lv: dict) -> dict:
    """Detail payload for the VIVEK ticker view."""
    return {
        "setup_type": "vivek",
        "level_tf": sig["level_tf"],
        "level": sig["level"],
        "weekly_sma200": sig["weekly_sma200"],
        "daily_sma200": sig["daily_sma200"],
        "dist_pct": sig["dist_pct"],
        "at_level": sig["at_level"],
        "reaction": sig["reaction"],
        "structure": sig["structure"],
        "confluence": sig["confluence"],
        "weekly_bars": sig["weekly_bars"],
        "atr": sig["atr"],
        "entry": lv.get("entry"), "stop": lv.get("stop"),
        "tp1": lv.get("tp1"), "tp2": lv.get("tp2"), "tp3": lv.get("tp3"),
        "scale": lv.get("scale"),
        "risk": lv.get("risk"),
        "tp_basis": lv.get("tp_basis"),
        "structural_tps": lv.get("structural_tps"),
        "rr": lv.get("rr"),
    }


def narrative(symbol: str, sig: dict, lv: dict, detail: dict, currency_symbol: str = "$") -> str:
    """Plain-English explanation of the setup and why it earned its grade."""
    cur = currency_symbol
    tf = {"weekly": "Weekly", "3d": "3-Day"}.get(sig["level_tf"], "H4 (daily proxy)")
    side = "long" if sig["direction"] == "long" else "short"
    react = {
        "bounce": "bouncing off", "hold": "holding above",
        "reject": "being rejected at", "fade": "fading below",
    }.get(sig["reaction"], "reacting at")
    conf = " with Weekly+H4 200 SMA confluence" if sig["confluence"] else ""
    struct = ("a clean structure" if sig["structure"] >= 0.8
              else "a workable structure" if sig["structure"] >= 0.5
              else "thin structure")
    sc = lv.get("scale") or []
    sc_txt = " / ".join(f"{int(round(x*100))}%" for x in sc) if sc else "—"
    n_struct = lv.get("structural_tps") or 0
    where = "prior resistance" if side == "long" else "prior support"
    tgt_txt = (f"targets set at {where} ({n_struct}/3 from real structure)"
               if n_struct else "targets set by R-multiples (no clear structure nearby)")
    return (
        f"{symbol} is {react} the {tf} 200 SMA ({cur}{sig['level']:.4f}), "
        f"{abs(sig['dist_pct']):.1f}% away{conf}, with {struct}. "
        f"A {side} reaction setup: enter {cur}{lv['entry']:.4f}, stop {cur}{lv['stop']:.4f} "
        f"(beyond the reaction); {tgt_txt}. Scale {sc_txt} into TP1 {cur}{lv['tp1']:.4f} / "
        f"TP2 {cur}{lv['tp2']:.4f} / TP3 {cur}{lv['tp3']:.4f}; move SL to break-even at TP1, "
        f"then below new support at TP2. {lv['rr']:.1f}R to TP2."
    )
