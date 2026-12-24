"""The insider rule's exam (24 Dec 2026): its pass mark, held to the settings.

No network, no clock, no file but the repository's own."""
import datetime as dt
import json
import math
import pathlib
import statistics

from scanner import config

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORD = {2: "two", 21: "a month later (21 daily prices)"}


def _law() -> str:
    """The pass mark as one line of plain words."""
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    part = text.split("\n## 24 Dec 2026: the insider rule takes the same exam\n", 1)[1].split("\n## ", 1)[0]
    return " ".join(part.replace("*", "").split())


def test_every_number_in_config_is_the_one_the_pass_mark_states():
    """Each sentence is built from config and must stand in the decision record word for word, so that neither the
    number nor the sentence can move alone."""
    c, law = config, _law()
    last = dt.date.fromisoformat(c.INSIDER_TRIAL_TO)
    first = dt.date.fromisoformat(c.LENS_TRIAL_FROM)
    near, far = c.INSIDER_TRIAL_OTHER_HOLDS
    said = {
        ("BUYERS", "USD"): f"show {c.INSIDER_TRIAL_BUYERS} buyers or more and US${c.INSIDER_TRIAL_USD:,} or more in all.",
        ("BUYERS",): f"at least {WORD[c.INSIDER_TRIAL_BUYERS]} bosses of a US company",
        ("BEFORE_SESSIONS",): f"the forms of that session and of the {c.INSIDER_TRIAL_BEFORE_SESSIONS} before it",
        ("QUIET_SESSIONS",): f"gives none in the next {c.INSIDER_TRIAL_QUIET_SESSIONS} sessions, whether or not the share "
                             "could be bought.",
        ("HOLD",): f"Sold at the first open after {c.INSIDER_TRIAL_HOLD} daily prices, volume or none, the day of the buy "
                   "counted as the first.",
        ("HOLD", "(in one line)"): f"buy at the next open and sell {WORD[c.INSIDER_TRIAL_HOLD]}. No stop, no target.",
        ("PRICE_AWAY",): f"a price no more than {c.INSIDER_TRIAL_PRICE_AWAY:.0%} away from the close of that day",
        ("PRICE_DAYS",): f"the last close in the {c.INSIDER_TRIAL_PRICE_DAYS} calendar days before; with none there either "
                         "it does not fit.",
        ("TO", "(from)"): f"Signals, not buys, count from {first.day} {first:%B %Y} to {last.day} {last:%B %Y}",
        ("FUND", "(scanner)"): f"Its index fund is {c.INSIDER_TRIAL_FUND['scanner']}.",
        ("FUND", "(us)"): f"Its index fund is {c.INSIDER_TRIAL_FUND['us']}, the 500 biggest US companies.",
        ("OLD_LINES",): "the luckiest of all fourteen, the twelve of 23 December and these two, reaches in 1 redrawn "
                        f"history out of 20, and never under {c.LENS_TRIAL_MIN_ERRORS:g} errors.",
        ("BLIND_RUNS",): f"{c.INSIDER_TRIAL_BLIND_RUNS} blind runs go through it before any answer is read",
        ("BLIND_RUNS", "(half)"): f"In {c.INSIDER_TRIAL_BLIND_RUNS // 2} of them each name is drawn from all the shares "
                                  f"the {c.LENS_TRIAL_ALIKE_N} similar ones were picked from; in the other {c.INSIDER_TRIAL_BLIND_RUNS // 2} from "
                                  f"the {c.LENS_TRIAL_ALIKE_N} most like the real one",
        ("BLIND_MAX_PASSES",): f"more than {c.INSIDER_TRIAL_BLIND_MAX_PASSES} of the {c.INSIDER_TRIAL_BLIND_RUNS} pass on "
                               "either list",
        ("BLIND_MAX_LEAN",): f"average more than {c.INSIDER_TRIAL_BLIND_MAX_LEAN:g} above or below zero.",
        ("OTHER_HOLDS",): f"the same signals sold after {near} and after {far} daily prices",
        ("SMALL_SECOND_USD",): f"fewer than two buyers who paid US${c.INSIDER_TRIAL_SMALL_SECOND_USD:,}",
        ("(the days to the filing)",): f"was traded 0 to {c.SEC_CHECK_MAX_FILING_LAG_DAYS} calendar days before the filing "
                                       "day",
        ("(the stop beside it)",): f"an order resting {c.VIVEK_BOT_MAX_STOP_PCT:g}% under the price paid",
    }
    assert c.INSIDER_TRIAL_OLD_LINES == 12 and len(c.INSIDER_TRIAL_FUND) == 2     # "all fourteen"
    missing = {k: v for k, v in said.items() if v not in law}
    assert not missing, missing
    named = {n for key in said for n in key if not n.startswith("(")}
    have = {n.removeprefix("INSIDER_TRIAL_") for n in dir(c) if n.startswith("INSIDER_TRIAL_")}
    assert have == named, have ^ named


def test_the_twelve_old_lines_are_the_ones_the_run_of_23_december_printed():
    """Their figures as its answer table has them (the decision record, "What it said"): errors, by contestant and place."""
    old = json.loads((ROOT / "data" / "research" / "lens_trial" / "leads_2026-12-23.json").read_text(encoding="utf-8"))
    assert "51259261754" in old["what"] and len(old["lines"]) == config.INSIDER_TRIAL_OLD_LINES
    assert old["months"][0] == "2019-01" and old["months"][-1] == "2026-12" and len(old["months"]) == 96
    errors = {}
    for name, x in old["lines"].items():
        assert len(x) == 96, name
        errors[name] = round(statistics.mean(x) / (statistics.stdev(x) / math.sqrt(96)), 2)
    assert errors == {"PhaseMap both": -0.78, "PhaseMap ASX": 0.46, "PhaseMap NASDAQ": -1.10,
                      "Momentum both": -0.45, "Momentum ASX": -0.55, "Momentum NASDAQ": -0.29,
                      "Ignition both": -0.91, "Ignition ASX": -0.96, "Ignition NASDAQ": -0.53,
                      "Plain rule both": 0.33, "Plain rule ASX": -0.05, "Plain rule NASDAQ": 0.51}
