"""The two halves of the list: the second look at a replay that drew EVERY name
(22 Dec 2026). SIMULATION ONLY.

A 300-name replay checks a passing variant on a second sample that shares no
name with the first (``replay_replicate``). A run that drew the whole list has
no second sample left, so its passes would stand unchecked. Here the list
itself is cut in two: a name is in half A or half B by a digest of its own
market and ticker, which no other name and no later listing can change. Each
half is its own book at half the caps, so it is as crowded as the whole one,
and two things are read on it:

  * the live rules by themselves -- average R, R per slot-month and the two Ps
    against random entry days -- because "are the rules any good" is the first
    question, and an answer that holds in one half only is not an answer;
  * every variant that passed the grid on the whole list, scored by the same
    gate (``vivek_parity.variant_passes``) against that half's own baseline.

The verdict then reads "PASS (both halves)", "PASS (one half only)" or "PASS
(neither half)", and ``best_variant`` may only pick the first kind.

What it cannot show. Both halves are parts of the list the pass was found on,
so "both halves" says the gain is spread over the names; it is not a repeat on
names the run never saw. And they are two sets of NAMES over the same years, so
they share the weather: a rule that only worked in one market regime passes in
both. The time halves inside ``variant_passes`` are the check on that. How often
luck earns the words, measured on 1,600 made-up variants that change nothing on
average (1,400 trades each; the R of 3 trades in 10 drawn again, or 1 trade in
10 left out): 15% passed on the whole list, 2.6% read "PASS (both halves)".
"""

from __future__ import annotations

import hashlib
import logging
import time

from . import config, replay_stats
from . import vivek_parity as vp

log = logging.getLogger("vivek.replay_halves")

HALVES = ("A", "B")
CAVEAT = ("The two halves stand in for the second sample described above, which a run over every "
          "name cannot have: each name is put in half A or B by a digest of its own market and "
          "ticker, and the live rules and every passing variant are run on each half at half the "
          "caps. A verdict reads PASS (both halves), PASS (one half only) or PASS (neither half); "
          "only the first can be the best variant. PASS (both halves) is not proof: both halves are "
          "parts of the list the pass was found on, over the same years. On made-up trades a change "
          "that did nothing earned it about 1 time in 40, so with about 20 variants a run expect one "
          "by luck every second run or so.")


def half_of(market: str, symbol: str) -> str:
    """"A" or "B" for one name, the same one for ever: the last bit of a digest
    of the name itself, so nothing else on the list can move it."""
    key = f"{market}:{str(symbol).upper()}".encode("utf-8")
    return HALVES[hashlib.sha256(key).digest()[-1] & 1]


def split_halves(series: list) -> dict[str, list]:
    """{"A": [series], "B": [series]}, each in the order it came."""
    out: dict[str, list] = {h: [] for h in HALVES}
    for s in series:
        out[half_of(s.market, s.symbol)].append(s)
    return out


def half_caps(caps: dict) -> dict:
    """Half of the caps the whole run used, in whole slots (rounded as
    ``slot_scale`` rounds) and never under the floors it keeps; 0 stays off."""
    total, sector = int(caps.get("max_total") or 0), int(caps.get("max_sector") or 0)
    return {"max_total": max(int(config.VIVEK_PARITY_SLOT_SCALE_MIN or 0),
                             replay_stats._half_up(total / 2)),
            "max_sector": max(1, replay_stats._half_up(sector / 2)) if sector else 0}


def _drew_everything(coverage: dict) -> bool:
    return bool(coverage) and all(
        int(c.get("universe") or 0) > 0 and int(c.get("symbols") or 0) >= int(c["universe"])
        for c in coverage.values())


def _row(taken: list[dict], random_block: dict | None) -> dict:
    """The figures one table row prints: the trades' own, and the random days'.
    No trade, no average: ``_metrics`` answers 0.0 there, which reads as a result."""
    m = vp._metrics(taken) if taken else {}
    real_vs = random_block or {}
    rnd = real_vs.get("random") or {}
    return {"taken": len(taken),
            "expectancy_r": m.get("expectancy_r"), "expectancy_r_house": m.get("expectancy_r_house"),
            "r_per_slot_month": vp._slot_month_stats(taken)[1],
            "r_per_slot_month_house": vp._slot_month_stats(taken, "realized_r_house")[1],
            "random_mean_r": rnd.get("mean_r"), "random_mean_r_house": rnd.get("mean_r_house"),
            "p_value": real_vs.get("p_value"), "p_by_month": real_vs.get("p_by_month")}


def _baseline_half(series: list, taken: list[dict], rules) -> dict:
    from . import replay_noise                       # lazy: it imports vivek_parity too
    rt = replay_noise.random_timing(series, taken, rules)
    markets = sorted({s.market for s in series})
    return {"names": len(series), **_row(taken, rt["overall"]),
            "by_market": {mk: {"names": sum(1 for s in series if s.market == mk),
                               **_row([t for t in taken if t.get("market") == mk],
                                      rt["by_market"].get(mk))}
                          for mk in markets}}


def check_halves(series: list, coverage: dict, caps: dict, variant_results: dict) -> dict:
    """Run the live rules and every passing variant on each half of the list.

    ``caps`` = {max_total, max_sector}, the whole run's. Stamps
    ``verdict["halves_passed"]`` (0, 1 or 2) and ``verdict["label"]`` on each
    passing variant in ``variant_results`` and returns the block the report
    carries. A run that drew only a sample is left alone: its second sample
    (``replay_replicate``) is the stronger check."""
    from .replay_replicate import passing_variants, verdict_label

    if not _drew_everything(coverage):
        return {"ran": False, "reason": "this run drew a sample, not every name: the second "
                                        "sample above is its check"}
    t0 = time.time()
    halves = split_halves(series)
    kw = half_caps(caps)
    rules = vp.baseline_rules()
    base: dict[str, list] = {}
    baseline = {}
    for h in HALVES:
        base[h] = vp.run_book(halves[h], rules, **kw)["taken"]
        baseline[h] = _baseline_half(halves[h], base[h], rules)
        log.info("[parity] half %s: %d names, %d taken by the live rules", h, len(halves[h]),
                 len(base[h]))
    names = passing_variants(variant_results)
    grid = {r.name: r for r in vp.variant_grid()}
    out_variants = {}
    for name in names:
        rec: dict = {}
        for h in HALVES:
            taken = vp.run_book(halves[h], grid[name], **kw)["taken"]
            v = vp.variant_passes(base[h], taken, skip_markets=tuple(grid[name].drop_markets))
            rec[h] = {"pass": bool(v["pass"]), "taken": len(taken),
                      "baseline_taken": len(base[h]), "checks": v["checks"]}
        verdict = variant_results[name]["verdict"]
        verdict["halves_passed"] = sum(rec[h]["pass"] for h in HALVES)
        verdict["label"] = verdict_label(verdict)
        out_variants[name] = {"label": verdict["label"], **rec}
        log.info("[parity] halves %s: %s", name, verdict["label"])
    return {"ran": True, "split_by": "last bit of sha256('<market>:<SYMBOL>')",
            "whole_caps": {k: caps.get(k) for k in ("max_total", "max_sector")}, "caps": kw,
            "baseline": baseline, "passing": names, "variants": out_variants,
            "minutes": round((time.time() - t0) / 60, 2)}


# ── printing (the report's own numbers; nothing here computes one) ─────────────

def _beat_luck(r: dict) -> bool:
    """A better average than the random days AND both Ps at or under
    ``VIVEK_PARITY_HALVES_MAX_P``: a better average alone is a coin toss, and
    few random books as good is not enough while the real trades of one month
    win and lose together (``replay_noise._p_by_month``)."""
    real, rnd, p, by_month = (r.get(k) for k in ("expectancy_r", "random_mean_r", "p_value", "p_by_month"))
    return (None not in (real, rnd, p, by_month) and real > rnd
            and max(p, by_month) <= float(config.VIVEK_PARITY_HALVES_MAX_P))


def _made_money(r: dict) -> bool:
    return (r.get("expectancy_r") or 0) > 0


def _held(rows: dict, test) -> str:
    """"both halves", "half A only", "half B only" or "neither half"."""
    yes = [h for h in HALVES if test(rows[h])]
    return ("both halves" if len(yes) == 2 else f"half {yes[0]} only" if yes else "neither half")


def halves_lines(report: dict) -> list[str]:
    """The section of the step summary and the log."""
    block = report.get("halves") or {}
    out = ["### Are the live rules any good? The whole list, then each half of it", ""]
    if not block.get("ran"):
        return out + [f"- not run: {block.get('reason')}", ""]
    fmt, p2 = vp._fmt_r, (lambda v: "-" if v is None else f"{v:.2f}")
    whole, caps, base = block["whole_caps"], block["caps"], block["baseline"]
    port = (report.get("baseline") or {}).get("portfolio") or {}
    timing = (report.get("versus") or {}).get("random_timing") or {}
    out += [f"Each name sits in half A or B by a digest of its own market and ticker, so the split "
            f"never moves. Each half is its own book at {caps['max_total']} slots / "
            f"{caps['max_sector']} per sector per market, half the whole list's "
            f"{whole['max_total']} / {whole['max_sector']}. Random days = the same names bought on "
            f"random days with the same exits. P = the share of the {timing.get('draws_per_trade')} "
            "random books that did as well or better, so small is good. P by month asks the same with "
            "each entry month's trades kept together, which is how they win and lose: read the larger.",
            "", "| list | names replayed | trades | average R (house) | R/slot-month (house) | "
            "random days average R (house) | P | P by month |", "|---|---|---|---|---|---|---|---|"]

    def line(label: str, r: dict) -> str:
        return (f"| {label} | {r.get('names')} | {r.get('taken')} | {fmt(r.get('expectancy_r'))} "
                f"({fmt(r.get('expectancy_r_house'))}) | {fmt(r.get('r_per_slot_month'))} "
                f"({fmt(r.get('r_per_slot_month_house'))}) | {fmt(r.get('random_mean_r'))} "
                f"({fmt(r.get('random_mean_r_house'))}) | {p2(r.get('p_value'))} | "
                f"{p2(r.get('p_by_month'))} |")

    rt = timing.get("overall") or {}
    pm, rnd = port.get("portfolio") or {}, rt.get("random") or {}
    every = {
        "names": sum(base[h]["names"] for h in HALVES), "taken": port.get("taken"),
        "expectancy_r": pm.get("expectancy_r"), "expectancy_r_house": pm.get("expectancy_r_house"),
        "r_per_slot_month": port.get("r_per_slot_month"),
        "r_per_slot_month_house": port.get("r_per_slot_month_house"),
        "random_mean_r": rnd.get("mean_r"), "random_mean_r_house": rnd.get("mean_r_house"),
        "p_value": rt.get("p_value"), "p_by_month": rt.get("p_by_month")}
    out.append(line("whole list", every))
    for h in HALVES:
        out.append(line(f"half {h}", base[h]))
    for h in HALVES:
        out += [line(f"half {h}, {mk}", r) for mk, r in sorted(base[h]["by_market"].items())]
    yes = {True: "yes", False: "no"}
    band = (((report.get("baseline") or {}).get("stats") or {}).get("bootstrap") or {}).get("r_per_slot_month") or {}
    unsure = ("" if not _made_money(every) or band.get("p5") is None or band["p5"] > 0 else
              f" (but it could be none: the 90% band of its R/slot-month is {fmt(band['p5'])}..{fmt(band['p95'])})")
    out += ["", "In plain words, did the live rules:", "",
            f"- make money (average R above zero)? Whole list: {yes[_made_money(every)]}{unsure}. Halves: "
            f"{_held(base, _made_money)}.",
            f"- beat random days by more than luck (a better average, and both Ps at or under "
            f"{float(config.VIVEK_PARITY_HALVES_MAX_P):.2f})? Whole list: {yes[_beat_luck(every)]}. "
            f"Halves: {_held(base, _beat_luck)}.", ""]
    if not block.get("variants"):
        gate = tuple(config.VIVEK_PARITY_PASS_MARKETS)
        none_can = ("" if set(gate) <= set(report.get("coverage") or {}) else
                    f" None can on this run: a pass needs a gain on {' and '.join(gate)}, and not "
                    "all of them were replayed.")
        return out + ["No variant passed on the whole list, so there was none to check on the "
                      f"halves.{none_can}", ""]
    out += ["| variant that passed on the whole list | verdict | half A R/slot-month live rules -> "
            "variant | half B live rules -> variant | A: asx, nasdaq, first years, last years | "
            "B: asx, nasdaq, first years, last years |", "|---|---|---|---|---|---|"]

    def flags(checks: dict) -> str:
        def one(key):
            p = (checks.get(key) or {}).get("pass")
            return "n/a" if p is None else ("pass" if p else "fail")
        return ", ".join(one(k) for k in ("market:asx", "market:nasdaq", "half:first", "half:second"))

    def change(r: dict) -> str:
        c = r["checks"].get("overall") or {}
        return (f"{fmt(c.get('baseline'))} -> {fmt(c.get('variant'))} "
                f"({r['baseline_taken']} -> {r['taken']} trades)")

    for name, v in block["variants"].items():
        out.append(f"| {name} | {v['label']} | {change(v['A'])} | {change(v['B'])} | "
                   f"{flags(v['A']['checks'])} | {flags(v['B']['checks'])} |")
    return out + [""]
