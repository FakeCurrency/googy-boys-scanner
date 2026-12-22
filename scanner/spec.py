"""Specs scanner — speculative volume-spike breakouts from a base.

The setup Vivek circled on JGH / EOS / PGO / BET: a beaten-down or sideways
small-cap that suddenly trades on a big VOLUME SPIKE and breaks out of its base
while the short SMAs (9/26/43) turn up, aimed at catching the move *as it
ignites* rather than after.

Volume spike + base + breakout are mandatory; the grade reflects how strong the
spike/breakout are. Uses the user's own indicators (SMA 9/26/43/200, RSI 14,
Vol 20). The trade levels were inherited from the retired Reversals scanner;
they moved in here when that module was deleted as dead code (2026-10-14,
REFINE200 #119), byte-for-byte in behaviour.
"""

import numpy as np
import pandas as pd

from . import config
from .grading import grade_from_points
from .indicators import pivot_highs, rsi, sma


def evaluate(df: pd.DataFrame, max_price: float | None = None) -> dict | None:
    if df is None or len(df) < config.SPEC_MIN_HISTORY:
        return None
    close, high, vol = df["Close"], df["High"], df["Volume"]
    c = float(close.iloc[-1])
    if not np.isfinite(c) or c <= 0:
        return None
    # specs only: cheap, speculative names (skip the big/expensive stocks)
    if max_price is not None and c > max_price:
        return None

    s9, s26, s43, s200 = (sma(close, n) for n in (9, 26, 43, 200))
    s9l, s26l, s43l, s200l = (float(s.iloc[-1]) for s in (s9, s26, s43, s200))
    if not all(np.isfinite(v) and v > 0 for v in (s9l, s26l, s43l, s200l)):
        return None

    # ---- volume spike (the defining feature) -----------------------------
    vol20 = float(vol.iloc[-config.SPEC_VOL_LOOKBACK - 1:-1].mean())
    recent = vol.iloc[-config.SPEC_VOL_RECENT:]
    if vol20 <= 0:
        return None
    spike_ratio = float(recent.max()) / vol20
    if spike_ratio < config.SPEC_VOL_SPIKE:          # MANDATORY
        return None

    # ---- base / beaten-down context (room to run) ------------------------
    hi_win = float(high.iloc[-config.SPEC_BASE_HIGH_LOOKBACK:].max())
    off_high = (hi_win - c) / hi_win if hi_win > 0 else 0.0
    below200 = bool((close.iloc[-config.SPEC_BELOW200_LOOKBACK:]
                     < s200.iloc[-config.SPEC_BELOW200_LOOKBACK:]).any())
    if not (off_high >= config.SPEC_OFF_HIGH or below200):   # MANDATORY
        return None

    # ---- price action: breakout out of the base -------------------------
    a, b = config.SPEC_BREAKOUT_BASE
    base_high = float(high.iloc[-a:-b].max())
    breakout = bool(c >= base_high * config.SPEC_BREAKOUT_TOL)
    if not breakout:                                  # MANDATORY
        return None
    # momentum must be turning up, and price has reclaimed the mid SMA
    s9_rising = s9l > float(s9.iloc[-config.SPEC_SLOPE_BARS - 1])
    if not (c > s26l and s9_rising):                  # MANDATORY
        return None
    # not already chased far above the 9-SMA
    if c > s9l * (1 + config.SPEC_MAX_EXT):           # MANDATORY (skip the latecomers)
        return None

    new_high_long = bool(c >= float(high.iloc[-config.SPEC_NEWHIGH_LONG:-b].max()) * config.SPEC_BREAKOUT_TOL)

    # ---- FRESH 9-over-26 cross (bonus) -----------------------------------
    # Above now, and at or under it on at least one of the previous
    # SPEC_CROSS_LOOKBACK bars (owner, 2026-12-22: the bonus used to pay any
    # name whose 9 sat above its 26, however long ago it crossed).
    prior = (s9 > s26).iloc[-config.SPEC_CROSS_LOOKBACK - 1:-1]
    reclaim = bool(s9l > s26l and len(prior) and not prior.all())

    # ---- RSI turning up, not exhausted ----------------------------------
    rsi_ = rsi(close, config.SPEC_RSI_PERIOD)
    rsi_ma = sma(rsi_, config.SPEC_RSI_MA)
    rsil, rsimal = float(rsi_.iloc[-1]), float(rsi_ma.iloc[-1])
    lo, hi = config.SPEC_RSI_BAND
    rsi_up = rsil > float(rsi_.iloc[-3])
    rsi_sig = bool(rsil > rsimal and rsi_up and lo <= rsil <= hi)

    return {
        "close": c,
        "sma": {9: s9l, 26: s26l, 43: s43l, 200: s200l},
        "spike_ratio": spike_ratio, "off_high": off_high,
        # Bars back from the last one to the spike, the newest if two tie. It
        # is an earlier day three times in four, so the words give its date.
        "spike_ago": int(recent.iloc[::-1].argmax()),
        "new_high_long": new_high_long, "reclaim": reclaim, "rsi_sig": rsi_sig,
    }


def score_and_grade(sig: dict) -> tuple[int, str | None, list[str]]:
    """Grade reflects how *strong* the spike + breakout are (max = SPEC_SCORE_MAX).

    volume   up to 4   (3x→2, 5x→+1, 8x→+1)
    breakout up to 3   (broke the base→2, also at its 3-month high→+1)
    reclaim       2    (the 9-SMA crossed above the 26 recently)
    base     up to 1   (deep base ≥60% off the high)
    rsi           1    (RSI turning up through its line)
    """
    points, fired = 0, []
    r = sig["spike_ratio"]
    vol_pts = 2 + (1 if r >= 5 else 0) + (1 if r >= 8 else 0)
    points += vol_pts
    fired.append("volume")

    bo_pts = 2 + (1 if sig["new_high_long"] else 0)
    points += bo_pts
    fired.append("breakout")

    if sig["reclaim"]:
        points += 2
        fired.append("reclaim")
    if sig["off_high"] >= 0.60:
        points += 1
        fired.append("base")
    if sig["rsi_sig"]:
        points += 1
        fired.append("rsi")

    return points, grade_from_points(points, config.SPEC_GRADE_CUTOFFS), fired


def published_grade(grade: str | None, rr: float) -> str | None:
    """The grade the SPECS page shows: an A+/A plan whose R:R is under
    config.MIN_TRADEABLE_RR is demoted to B (config.DEMOTE_LOW_RR).

    One helper, two readers (spec_run.build_row and the backtest's
    replay_ticker), so the evidence's "A+" cohort is the page's A+. The replay
    used to keep the raw points grade, so ~9 in 10 of its "A+" signals would
    have shown on the page as B (REFINE200 #181).
    """
    if config.DEMOTE_LOW_RR and grade in ("A+", "A") and rr < config.MIN_TRADEABLE_RR:
        return "B"
    return grade


def build_chips(fired: list[str], sig: dict) -> list[str]:
    chips: list[str] = []
    for key in fired:
        if key == "volume":
            chips.append(f"VOLUME {sig['spike_ratio']:.1f}× SPIKE")
        elif key == "breakout":
            chips.append("3-MONTH HIGH" if sig["new_high_long"] else "BASE BREAKOUT")
        elif key == "reclaim":
            chips.append("FRESH 9/26 CROSS")
        elif key == "base":
            chips.append(f"DEEP BASE -{sig['off_high'] * 100:.0f}% OFF HIGH")
        elif key == "rsi":
            chips.append("RSI TURNING UP")
    return chips


def compute_levels(df: pd.DataFrame, sig: dict) -> dict:
    close = sig["close"]
    entry = close                         # enter on the reclaim / breakout
    swing_low = float(df["Low"].iloc[-config.SPEC_STOP_LOOKBACK:].min())
    stop = swing_low * (1 - config.STOP_BUFFER)
    if stop >= entry:
        stop = min(sig["sma"][26], entry * config.SPEC_STOP_FALLBACK_PCT)
    risk = entry - stop

    # target: nearest meaningful resistance (>=10% up), else a 3R measured move.
    piv = pivot_highs(df.iloc[-config.RESIST_LOOKBACK:], config.PIVOT_WINDOW)
    above = piv[piv > close * 1.10]
    if len(above) > 0:
        target = float(above.min())
    else:
        target = entry + 3 * risk if risk > 0 else close * 1.3

    rr = (target - entry) / risk if risk > 0 else 0.0
    return {"entry": round(entry, 8), "stop": round(stop, 8), "target": round(target, 8),
            "rr": round(rr, 2)}


def spec_narrative(symbol: str, sig: dict, lv: dict, spike_day: str, cur: str) -> str:
    p = [f"{symbol} broke out of its base on a volume spike: {sig['spike_ratio']:.1f}× "
         f"its 20-day average on {spike_day}."]
    if sig["off_high"] >= config.SPEC_OFF_HIGH:
        p.append(f"It's coming off a base {sig['off_high'] * 100:.0f}% below the 1-year high, "
                 "so there's room to run.")
    if sig["new_high_long"]:
        p.append("Price is at or above its previous 3-month high.")
    if sig["reclaim"]:
        p.append("The 9-SMA has just crossed above the 26 — short-term momentum is turning up.")
    if sig["rsi_sig"]:
        p.append("RSI has turned up through its signal line.")
    p.append(f"Trade idea: entry {cur}{lv['entry']:.4f}, stop {cur}{lv['stop']:.4f}, "
             f"target {cur}{lv['target']:.4f} ({lv['rr']:.2f}:1) — then trail it.")
    return " ".join(p)
