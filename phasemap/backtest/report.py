"""Backtest report + {stats} artefact writers.

Outputs, per market:
  phasemap/backtest/reports/<market>.md     — the human proof-of-edge record
  phasemap/backtest/stats/<market>.json     — feeds the narration {stats} slot
                                              (guardrail: only real M4 numbers
                                              ever reach a narration)
"""

import datetime
import json
import os
import zoneinfo

from phasemap.config import CONFIG, RANDOM_DAYS_PER_SIGNAL, RANDOM_DAYS_WITHIN, RULESET_VERSION
from phasemap.output.writer import atomic_write

SURVIVORSHIP_BANNER = (
    "> **LIMITATION — SURVIVORSHIP BIAS:** this run used the yfinance "
    "prototype feed, which has NO delisted-stock history. Every statistic "
    "below is computed on survivors only and is therefore optimistic. "
    "Only a provider with delisted data (Norgate/EODHD) would fix that.")


# How the replay counts a purchase, written into the public file so the Insights
# page can say it. "touch" = harness._entry: a signal is entered only if price
# trades back to its entry level. A file with no such field is from before
# 2026-12-23 and booked the signals that never came back at the signal's close.
FILL_RULE = "touch"


def _today() -> str:
    """Melbourne's date, like the nightly's run_date: the Sunday job usually
    lands after 13:00 UTC, which is already Monday here."""
    return datetime.datetime.now(zoneinfo.ZoneInfo(CONFIG.timezone)).date().isoformat()


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def _pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def fills(signals: list) -> dict:
    """filled + never_filled + waiting = every signal (harness._entry)."""
    return {"filled": sum(1 for s in signals if s.get("fill_price") is not None),
            "never_filled": sum(1 for s in signals if s.get("fill") == "none"),
            "waiting": sum(1 for s in signals if s.get("fill") == "waiting")}


def summarise(signals: list) -> dict:
    """fwd_* and mae are the filled signals' (the others have none); the T1
    hits and the stalls are every signal's."""
    n = len(signals)
    out = {"n": n, **fills(signals)}
    for h in CONFIG.fwd_return_bars:
        out[f"fwd_{h}"] = _mean([s.get(f"fwd_{h}") for s in signals])
    out["mae"] = _mean([s.get("mae") for s in signals])
    hits = sum(1 for s in signals if s.get("t1_hit"))
    out["t1_hit_pct"] = _pct(hits, n)
    tt = [s["time_to_t1"] for s in signals if s.get("time_to_t1") is not None]
    out["avg_bars_to_t1"] = round(sum(tt) / len(tt), 1) if tt else None
    out["stalled_pct"] = _pct(sum(1 for s in signals if s.get("stalled_bar") is not None), n)
    out["dead_pct"] = _pct(sum(1 for s in signals if s.get("dead_bar") is not None), n)
    return out


def cohorts(signals: list) -> dict:
    """The spec's split axes: tier, direction, liquidity band, price band,
    plus in-sample vs out-of-sample by signal date."""
    split = {}

    def add(name, pred):
        subset = [s for s in signals if pred(s)]
        if subset:
            split[name] = summarise(subset)

    add("tier A+", lambda s: s["tier"] == "A+")
    add("tier A", lambda s: s["tier"] == "A")
    add("long", lambda s: s["direction"] == "bullish")
    add("short", lambda s: s["direction"] == "bearish")
    add("liquid", lambda s: not s["illiquid"])
    add("illiquid", lambda s: s["illiquid"])
    add("price >= $1", lambda s: not s["cents"])
    add("cents (<$1)", lambda s: s["cents"])
    add("in-sample", lambda s: s["signal_date"] < CONFIG.oos_split_date)
    add("out-of-sample", lambda s: s["signal_date"] >= CONFIG.oos_split_date)
    return split


def stall_summary(signals: list) -> dict:
    stalled = [s for s in signals if s.get("stall_class")]
    return {
        "stalled": len(stalled),
        "saved_capital": sum(1 for s in stalled if s["stall_class"] == "saved_capital"),
        "cut_winner": sum(1 for s in stalled if s["stall_class"] == "cut_winner"),
        "neither": sum(1 for s in stalled if s["stall_class"] == "neither"),
    }


def _fwd_line(b: dict) -> str:
    return " · ".join(f"fwd {h}: " + ("—" if b.get(f"fwd_{h}") is None
                      else f"{b[f'fwd_{h}'] * 100:+.1f}%") for h in CONFIG.fwd_return_bars)


def tier_note(signals: list) -> str:
    """REFINE200 #200: `tier` is the tier the card wears from its first
    RUNNING session; the displacement-day card shows `card_tier`, because the
    engine first evaluates anchor context on the bar after displacement."""
    aplus = [s for s in signals if s.get("tier") == "A+"]
    shown = sum(1 for s in aplus if s.get("card_tier") == "A+")
    return (f"Tier = the tier a card wears from its first RUNNING session. "
            f"Anchor context (the A+ condition) is evaluated from the bar after "
            f"displacement, so the displacement-day card shows A or Watch: "
            f"{shown} of {len(aplus)} A+ signals showed A+ on that day's card.")


def _fmt_row(name, s):
    f = lambda v, suf="": ("—" if v is None else f"{v * 100:+.1f}%" if suf == "r"
                           else f"{v}{suf}")
    return (f"| {name} | {s['n']} | {s['filled']} | {s['never_filled']} "
            f"| {f(s.get('fwd_5'), 'r')} | {f(s.get('fwd_10'), 'r')} "
            f"| {f(s.get('fwd_20'), 'r')} | {f(s.get('t1_hit_pct'), '%')} "
            f"| {f(s.get('avg_bars_to_t1'))} | {f(s.get('mae'), 'r')} |")


def _r_row(name: str, s: dict) -> str:
    if not s or not s.get("trades"):
        return f"| {name} | 0 | — | — | — | — | — | — | — |"
    usd = s.get("net_usd")
    return (f"| {name} | {s['trades']} | {s['win_pct']}% | +{s['r_won']:.1f}R | "
            f"{s['r_lost']:.1f}R | **{s['net_r']:+.1f}R** | {s['expectancy_r']:+.3f}R | "
            f"{s['profit_factor'] if s['profit_factor'] is not None else '—'} | "
            f"{'—' if usd is None else f'${usd:+,.0f}'} |")


def r_summary(signals: list) -> dict:
    """The R model's cohorts (rmodel.py), $ at the shared flat notional."""
    from phasemap.backtest.rmodel import summary
    from scanner.config import LENS_BACKTEST_NOTIONAL
    return summary(signals, LENS_BACKTEST_NOTIONAL)


def r_section(signals: list) -> list:
    """The R model as a markdown table: what trading the signals earned,
    engine-native exits, house costs."""
    from scanner.config import LENS_BACKTEST_NOTIONAL
    r = r_summary(signals)
    out = [
        "## R model — what trading the signals earned",
        "",
        r["definition"][0].upper() + r["definition"][1:] + ". "
        f"Dollars at a flat ${LENS_BACKTEST_NOTIONAL:,.0f} per position.",
        "",
        "| cohort | trades | win | R won | R lost | net R | per trade | PF | net $ |",
        "|---|---|---|---|---|---|---|---|---|",
        _r_row("**long A+/A (headline)**", r["long_graded"]),
        _r_row("long A+/A, stop at the worst print", r["worst_print"]["long_graded"]),
        _r_row("long A+/A, engine-native close exits", r["engine_close"]["long_graded"]),
        _r_row("long A+/A, liquid only", r["long_graded_liquid"]),
        _r_row("short A+/A", r["short_graded"]),
    ]
    for k, v in r["by_tier"].items():
        out.append(_r_row(k.replace("_", " "), v))
    for k, v in r["by_exit"].items():
        out.append(_r_row(f"exit: {k}", v))
    if r["skipped"]:
        out += ["", "Not traded: " + ", ".join(f"{k} {v}" for k, v in sorted(r["skipped"].items()))]
    return out + [""]


def write_report(market: str, signals: list, rnd: dict, bh: dict, universe_size: int,
                 priced: int, period: str, out_dir: str = None) -> str:
    out_dir = out_dir or os.path.join(os.path.dirname(__file__), "reports")
    os.makedirs(out_dir, exist_ok=True)
    top = summarise(signals)
    grades = cohorts(signals)
    stall = stall_summary(signals)
    m = rnd.get("matched") or {}
    placed = m.get("filled", 0) + m.get("never_filled", 0)

    lines = [
        f"# PhaseMap backtest — {market.upper()}",
        "",
        f"Generated {_today()} · ruleset v{RULESET_VERSION} · universe {universe_size} "
        f"tickers ({priced} had data) · history period {period} · zero-lookahead replay through the "
        f"production SetupEngine.",
        "",
        SURVIVORSHIP_BANNER,
        "",
        "A **signal** is a displacement confirmation (state DISPLACED). Forward "
        "returns are measured from the FILL, counted from the session it filled: "
        "price has to trade back to the entry-zone midpoint within "
        f"{CONFIG.stats_window_bars} sessions, and the price paid is that level, or "
        "the session's open when it opened through it. **Never filled** = it did not "
        "come back, so there was no purchase and there is no return: those are the "
        "signals that ran away, and nobody knows on the day which ones they will be. "
        "MAE is the worst print against the price paid, to the end of the same "
        f"{CONFIG.stats_window_bars} sessions. n, the T1 hits and the stalls count every "
        f"signal, filled or not ({top['waiting']} of them still waiting when the data "
        "ends). \"T1 hit\" means the first "
        f"target zone was CONSUMED within {CONFIG.stats_window_bars} sessions "
        "before any hard invalidation.",
        "",
        tier_note(signals),
        "",
        "| cohort | n | filled | never filled | fwd 5 | fwd 10 | fwd 20 | T1 hit | bars→T1 | MAE |",
        "|---|---|---|---|---|---|---|---|---|---|",
        _fmt_row("ALL SIGNALS", top),
    ]
    for name, s in grades.items():
        lines.append(_fmt_row(name, s))
    lines += [
        "",
    ]
    lines += r_section(signals)
    lines += [
        "## Baselines (same tickers, same window)",
        f"- The signals' own orders put down again on random later days ({RANDOM_DAYS_PER_SIGNAL} a "
        f"signal, within {RANDOM_DAYS_WITHIN} sessions of it, seeded: same share, side and distance "
        f"from the close, filled by the same rule; {m.get('never_filled', 0)} of {placed} never "
        "filled), to compare with **ALL SIGNALS**, which pools longs with direction-signed shorts: "
        + _fwd_line(m),
        "- The long ones of those, to compare with the **long** cohort: "
        + _fwd_line(m.get("long") or {}),
        "- The short ones, to compare with the **short** cohort: "
        + _fwd_line(m.get("short") or {}),
        f"- Bought at the close of a random day, LONG only ({rnd['n']} samples, seeded), "
        "what these shares did by themselves: "
        + _fwd_line(rnd),
        f"- Buy & hold ({bh['n']} tickers): "
        + ("—" if bh.get("total_return") is None else f"{bh['total_return'] * 100:+.1f}%")
        + " mean total return over the replay window",
        "",
        "## The 50% rule, measured",
        f"- Signals that stalled (momentum zone touched): {stall['stalled']}",
        f"- Saved capital (hard floor broke first after the stall): {stall['saved_capital']}",
        f"- Cut a winner (T1 was still consumed first): {stall['cut_winner']}",
        f"- Neither within the tracking window: {stall['neither']}",
        "",
        f"In-sample = signals before {CONFIG.oos_split_date}; out-of-sample = after. "
        "If a cohort doesn't beat the baselines out-of-sample, the spec says cut "
        "it and note it here.",
        "",
    ]
    path = os.path.join(out_dir, f"{market}.md")
    atomic_write(path, "\n".join(lines))
    return path


def write_public_stats(market: str, signals: list, rnd: dict, bh: dict, universe_size: int,
                       priced: int, period: str, out_dir: str = None) -> str:
    """Machine-readable cohorts for the Insights page (public/data/...), so
    the site's findings track the LATEST replay instead of rotting; the weekly
    CI keeps it fresh."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out_dir = out_dir or os.path.join(root, "public", "data", "phasemap", "stats")
    os.makedirs(out_dir, exist_ok=True)
    payload = {
        "market": market.upper(),
        "generated": _today(),
        "ruleset_version": RULESET_VERSION,
        "universe": universe_size,
        "priced": priced,
        "period": period,
        "survivorship_bias": True,
        "fill_rule": FILL_RULE,
        **fills(signals),
        "all": summarise(signals),
        "cohorts": cohorts(signals),
        "stall": stall_summary(signals),
        "baselines": {"random": rnd, "buy_hold": bh},
        # additive (2026-09-23): the R model, see rmodel.py
        "r_model": r_summary(signals),
    }
    path = os.path.join(out_dir, f"{market}.json")
    atomic_write(path, json.dumps(payload, indent=1) + "\n")
    return path


def write_stats(market: str, signals: list, out_dir: str = None) -> str:
    """The {stats} artefact. Only A+/A signals feed the narration claim, and
    run.py refuses the file when the sample is too small or the ruleset moved."""
    out_dir = out_dir or os.path.join(os.path.dirname(__file__), "stats")
    os.makedirs(out_dir, exist_ok=True)
    graded = [s for s in signals if s["tier"] in ("A+", "A")]
    hits = sum(1 for s in graded if s.get("t1_hit"))
    stats = {
        "market": market.upper(),
        "ruleset_version": RULESET_VERSION,
        "generated": _today(),
        "window_sessions": CONFIG.stats_window_bars,
        "sample": len(graded),
        "hit_rate_pct": round(100 * hits / len(graded)) if graded else None,
        "survivorship_bias": True,   # yfinance prototype — no delisted history
    }
    path = os.path.join(out_dir, f"{market}.json")
    atomic_write(path, json.dumps(stats, indent=2) + "\n")     # the nightly may be reading it
    return path
