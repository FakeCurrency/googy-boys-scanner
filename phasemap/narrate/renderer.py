"""Narration renderer — fills template slots from computed record fields only.

render(record) -> str. The optional `stats` argument is the market's weekly
backtest file; run.load_stats passes None when it is missing, too small or from
another ruleset, and the {stats} slot then renders empty (guardrail: no
performance claim the backtest did not measure).
"""

import math

from phasemap.config import CONFIG, PRICE_SIG_FIGS
from phasemap.narrate.templates import (DISCLAIMER, NEXT_EVIDENCE,
                                        SOURCE_NAMES, TEMPLATES)


def fmt_price(x: float) -> str:
    if x is None:
        return "?"
    if x < 0.10:
        # >= 3 significant figures below a cent (REFINE200 #132): a fixed
        # 4 dp read FLOKI's equal highs as "0.0000-0.0000" and printed RSR's
        # 0.00158-0.00162 band as the single price "0.0016-0.0016"
        mag = math.floor(math.log10(abs(x))) if x else 0
        return f"{x:.{max(4, 2 - mag)}f}"
    if x < 2.00:
        return f"{x:.3f}"
    return f"{x:.2f}"


def _decimals(text: str) -> int:
    return len(text.partition(".")[2])


def fmt_edges(low: float, high: float) -> tuple:
    """Both edges of a band as they are printed (1.4.1; PM.fmtEdges in
    phasemap-shared.js is the same rule over the page's own fmtPrice, and both
    run tests/fixtures/phasemap_band_cases.json).

    Each edge is fmt_price's, with three exceptions. An edge floored at one
    published price step (a band that would have started at or under zero)
    prints as itself with no trailing zeros ("0.00000001", not
    "0.0000000100"). Two edges that print alike while the
    published prices are further apart get more decimals until they differ.
    And a band no wider than one published price is that one price: both
    edges come back the same and fmt_band prints it once."""
    a, b = fmt_price(low), fmt_price(high)
    if low is None or high is None or not (math.isfinite(low) and math.isfinite(high)):
        return a, b
    ref = max(abs(low), abs(high))
    if not ref > 0:
        return a, b
    pdp = max(CONFIG.price_decimals, PRICE_SIG_FIGS - 1 - math.floor(math.log10(ref)))
    step = 10.0 ** -pdp
    if 0 < low <= 1.5 * step and high > 2.5 * step:
        # the floor price itself, plain decimals, no trailing zeros
        d = min(20, 11 - math.floor(math.log10(low)))
        return f"{low:.{d}f}".rstrip("0"), b
    if a != b:
        return a, b
    if round((high - low) / step) > 1:
        for d in range(_decimals(a) + 1, pdp + 1):
            a2, b2 = f"{low:.{d}f}", f"{high:.{d}f}"
            if a2 != b2:
                return a2, b2
    return a, a


def fmt_band(low: float, high: float) -> str:
    a, b = fmt_edges(low, high)
    return a if a == b else f"{a}–{b}"


def fmt_pct(x: float) -> str:
    return f"{x * 100:.1f}"


def _sources_text(zone: dict) -> str:
    names = [SOURCE_NAMES.get(s, s.replace("_", " ")) for s in zone.get("sources", [])]
    if not names:
        return "liquidity objective"
    return " + ".join(names)


def _zone_by_id(record: dict, zid: str) -> dict:
    for z in record.get("zones", []):
        if z["id"] == zid:
            return z
    return None


# The stats artefact stores the market code upper-cased ("CRYPTO"), which
# rendered "on the CRYPTO" (REFINE200 #195).
MARKET_PHRASE = {"ASX": "on the ASX", "NASDAQ": "on NASDAQ", "CRYPTO": "in crypto"}


def sessions(n) -> str:
    """'1 session' / '3 sessions' — the live cards said '1 sessions'."""
    if not isinstance(n, int):
        return f"{n} sessions"
    return f"{n} session" if n == 1 else f"{n} sessions"


def _stats_text(stats: dict) -> str:
    """Empty without a stats file — never hardcode a claim."""
    if not stats:
        return ""
    market = str(stats.get("market", ""))
    where = MARKET_PHRASE.get(market.upper(), f"on {market}")
    return (" Historically this pattern closed through its first target zone within "
            f"{stats['window_sessions']} sessions {stats['hit_rate_pct']}% of the "
            f"time {where}.")


def _names(ids: list) -> str:
    ids = [i.upper() for i in ids]
    return ids[0] if len(ids) == 1 else ", ".join(ids[:-1]) + " and " + ids[-1]


def _targets(record: dict) -> tuple:
    """(every mapped target, those still ahead of price), nearest first.

    CONSUMED is behind; so is a zone the last close is already beyond. Price can
    gap over a band no wick ever touches, which the engine leaves UNTESTED: on
    21 Dec 2026 eleven live cards named one as the next draw (APP closed at
    491.71 with 'First draw is the 272.33–304.26 zone')."""
    close = record.get("metrics", {}).get("close")
    bull = record["direction"] == "bullish"

    def passed(z):
        return close is not None and (close > z["high"] if bull else close < z["low"])
    mapped = [z for z in record.get("zones", []) if z["type"] == "TARGET"]
    return mapped, [z for z in mapped if z["status"] != "CONSUMED" and not passed(z)]


def _draw_slots(mapped: list, live: list) -> dict:
    """The draw clause names the first LIVE target (REFINE200 #195): 78 of 193
    live RUNNING/DISPLACED cards called an already-CONSUMED T1 the 'First draw'
    while their own WANTED NEXT line pointed at T2/T3."""
    if not live:
        return {"draw_clause": ("Every mapped target zone is already consumed"
                                if mapped else "No target zone is mapped beyond price"),
                "t2_clause": ""}
    d = live[0]
    consumed = [z["id"] for z in mapped[:mapped.index(d)]]
    zone = f"the {fmt_band(d['low'], d['high'])} zone ({_sources_text(d)})"
    if consumed:
        verb = "is" if len(consumed) == 1 else "are"
        clause = f"{_names(consumed)} {verb} already consumed; the next draw is {zone}"
    else:
        clause = f"First draw is {zone}"
    t2 = ""
    if len(live) > 1:
        n = live[1]
        t2 = f"; beyond that, {fmt_band(n['low'], n['high'])} ({_sources_text(n)})"
    return {"draw_clause": clause, "t2_clause": t2}


def _shared_slots(record: dict) -> dict:
    """What both the narration and the 'wanted next' line can name."""
    m = record.get("metrics", {})
    slots = {
        "tr_mult": f"{CONFIG.displacement_tr_mult:g}",
        "bars_remaining_sessions": sessions(m.get("bars_remaining", "?")),
        "stalled_expiry": CONFIG.stalled_expiry_bars,
    }
    if "cluster_low" in m:
        # text about resting orders, not a zone: always two prices (1.4.0 record)
        slots["cluster_low"] = fmt_price(m["cluster_low"])
        slots["cluster_high"] = fmt_price(m["cluster_high"])
    inv_hard = _zone_by_id(record, "inv_hard")
    if inv_hard:
        slots["inv_hard_floor"], slots["inv_hard_ceiling"] = fmt_edges(
            inv_hard["low"], inv_hard["high"])
        slots["inv_hard_band"] = fmt_band(inv_hard["low"], inv_hard["high"])
    inv_soft = _zone_by_id(record, "inv_soft")
    if inv_soft:
        slots["inv_soft_band"] = fmt_band(inv_soft["low"], inv_soft["high"])
    return slots


def render(record: dict, stats: dict = None) -> str:
    template = TEMPLATES[(record["state"], record["direction"])]
    m = record.get("metrics", {})

    mapped, live = _targets(record)
    # The {stats} claim is about reaching the FIRST target — once T1 is
    # behind price it describes something that already happened (REFINE200 #195).
    t1_open = not mapped or mapped[0] in live
    slots = _shared_slots(record) | {
        "ticker": record["ticker"],
        "stats": _stats_text(stats) if t1_open else "",
        "sweep_date": m.get("sweep_date", "?"),
        "displacement_date": m.get("displacement_date", "?"),
        "bars_in_box_sessions": sessions(m.get("bars_in_box", "?")),
    }
    if "box_height_pct" in m:
        slots["box_height_pct"] = fmt_pct(m["box_height_pct"])

    demand = _zone_by_id(record, "demand") or _zone_by_id(record, "supply")
    if demand:
        slots["demand_band"] = fmt_band(demand["low"], demand["high"])

    slots.update(_draw_slots(mapped, live))
    if mapped:
        slots["t_final_band"] = fmt_band(mapped[-1]["low"], mapped[-1]["high"])

    text = template.format(**slots)
    return f"{text} {DISCLAIMER}"


def render_next(record: dict) -> str:
    """The 'what completes the picture' line — the evidence the state machine
    is waiting for. Computed slots only, like everything else."""
    state = record["state"]
    mapped, live = _targets(record)
    if mapped and not live and state in ("DISPLACED", "RUNNING"):
        state = "COMPLETE"            # nothing mapped is left ahead of price
    template = NEXT_EVIDENCE[(state, record["direction"])]
    slots = _shared_slots(record) | {"window": CONFIG.displacement_window_bars}
    if live:
        d = live[0]
        slots["next_target"] = f"the {fmt_band(d['low'], d['high'])} zone ({d['id'].upper()})"
    return template.format(**slots)
