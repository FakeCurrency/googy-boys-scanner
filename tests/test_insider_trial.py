"""The insider rule's exam (24 Dec 2026): its pass mark held to the settings, every point of the small print on cases
worked out by hand (scanner/insider_rule.py), and the running of it in pieces (scanner/insider_trial.py).

No network, no clock, no file but the repository's own, and no real share price: tests/insider_made_up.py."""
import ast
import base64
import dataclasses
import datetime as dt
import gzip
import json
import math
import pathlib
import re
import shutil
import statistics

import numpy as np
import pandas as pd
import pytest

from scanner import config, universe
from scanner import insider_rule as rule
from scanner import insider_trial as it
from scanner import lens_trial as lt
from scanner import lens_trial_rules as rules
from scanner import lens_trial_score as score
from scanner import vivek_backtest as vb
from scanner import vivek_parity as vp
from tests import insider_made_up as made_up
from tests.test_ignition_fences import _clock_reads, _closure, _imports
from tests.test_lens_trial_rules import FENCED

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORD = {2: "two", 21: "a month later (21 daily prices)"}
#: Settings the pass mark does not name: they can stop a run whose lists came back cut short, never change an answer.
NOT_IN_IT = {"LISTED_MIN": {"nasdaq": 2_000, "other": 1_200}, "MATCHED_MIN": 0.50}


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
    assert have == named | set(NOT_IN_IT), have ^ named
    assert {n: getattr(c, f"INSIDER_TRIAL_{n}") for n in NOT_IN_IT} == NOT_IN_IT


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


# ── the small print, by hand ─────────────────────────────────────────────────
#
# One calendar for all of it: every weekday from Monday 1 January 2018. Session 0 is that Monday, and five sessions are
# a week. Session 270 is Monday 14 January 2019.

SESSIONS = pd.bdate_range("2018-01-01", "2026-12-18").to_numpy().astype("datetime64[D]").astype(np.int64)
AT = 270


def day(n: int) -> str:
    """Session n as a date."""
    return str(np.datetime64(int(SESSIONS[n]), "D"))


def share(ticker="AAA", cik=1, price=10.0, volume=1e6, drop=(), seen=None, n=len(SESSIONS)) -> rule.Share:
    """A share that stands at one price on every session but the ``drop``ped ones."""
    days = np.delete(SESSIONS[:n], list(drop))
    flat = np.full(len(days), float(price))
    bars = rules.Bars(ticker, "nasdaq", ticker, "", days, *(flat.copy() for _ in range(4)), np.full(len(days), float(volume)))
    return rule.Share(bars, cik, flat.copy() if seen is None else np.full(len(days), float(seen)))


def form(at, who, usd=60_000.0, price=10.0, cik=1, traded=None, lines=None, no=None, same=False) -> list:
    """A form filed on session ``at`` (or a date) by ``who`` (filer numbers). One line of ``usd`` dollars unless
    ``lines`` says otherwise; without a day of its own the trade was on the filing day. A millionth of a share more on
    every next form keeps two equal purchases from being copies, unless they are to be the ``same``."""
    filed = at if isinstance(at, str) else day(at)
    form.count += 1
    lines = lines or [[traded or filed, usd / price + (0 if same else form.count * 1e-6), price]]
    return [cik, filed, no or f"{form.count:010d}-19-000001", [[w, 1] for w in who], lines]


form.count = 0


def found(forms, shares=None) -> list:
    counted, _left = rule.counted_forms(forms, shares or [share()])
    return [(s.session, s.buyers, round(s.dollars, 2)) for s in rule.signals(counted, SESSIONS)]


def test_two_buyers_and_100000_dollars_give_a_signal_and_less_of_either_does_not():
    assert found([form(AT, [1]), form(AT, [2])]) == [(AT, 2, 120_000)]
    assert found([form(AT, [1], 500_000)]) == [], "one buyer, however rich"
    assert found([form(AT, [1], 50_000), form(AT, [2], 50_000)]) == [(AT, 2, 100_000)], "100,000 or more"
    assert found([form(AT, [1], 50_000), form(AT, [2], 49_999)]) == []
    # added up exactly, from the numbers as the forms print them: 100,000 is 100,000 whatever binary makes of it, and a
    # thousandth of a cent less is less
    two = [share("AAA", price=10.0), share("BBB", price=80.0)]
    bought = lambda *lines: found([form(AT, [i], lines=[[day(AT), n, p]]) for i, (n, p) in enumerate(lines)], two)
    assert 1_940 * 11.13 + 1_000 * 78.4078 < 100_000
    assert bought((1_940, 11.13), (1_000, 78.4078)) == [(AT, 2, 100_000)]
    assert bought((5_000, 10.0), (4_999.999999, 10.0)) == [], "US$99,999.99999"


def test_point_2_a_price_may_be_20_percent_from_the_close_people_saw_that_day():
    fits = lambda price, **k: rule.counted_forms([form(AT, [1], price=price, **k)], [share(price=10)])[1]["lines_used"]
    assert [fits(p) for p in (12.0, 12.01, 8.0, 7.99)] == [1, 0, 1, 0]
    # 0.60 is 20% above 0.50, whatever binary makes of such a pair
    low, high = next((c / 100, c * 1.2 / 100) for c in range(5, 5000, 5) if (c * 1.2 / 100) / (c / 100) - 1 > 0.2)
    assert rule.counted_forms([form(AT, [1], price=high)], [share(price=low)])[1]["lines_used"] == 1
    # what counts is the close people saw, not the one a later dividend or split took down
    half = share(price=5, seen=10)
    assert rule.counted_forms([form(AT, [1], price=10)], [half])[1]["lines_used"] == 1
    assert rule.counted_forms([form(AT, [1], price=5)], [half])[1]["lines_price_away"] == 1


def test_point_2_any_share_of_the_company_on_the_long_list_will_do():
    a, b, other = share("AAA", price=10), share("BBB", price=100), share("CCC", cik=2, price=50)
    prices = (10, 100, 50)
    used = [rule.counted_forms([form(AT, [1], price=p)], [a, b, other])[1]["lines_used"] for p in prices]
    assert used == [1, 1, 0], "50 is another company's price"


def test_point_2_without_a_price_that_day_the_last_close_of_the_5_calendar_days_before():
    monday = AT                                             # its sessions before: Friday (3 days), Thursday (4), Wednesday (5)
    assert dt.date.fromisoformat(day(monday)).weekday() == 0
    left = lambda gone: rule.counted_forms([form(monday, [1])], [share(drop=[monday - k for k in range(gone)])])[1]
    assert [left(n)["lines_used"] for n in (0, 1, 2, 3, 4)] == [1, 1, 1, 1, 0], "Wednesday is 5 days before, Tuesday 6"
    assert left(4)["lines_no_close"] == 1
    # a day with a bar on which nobody can tell what people saw is a day without a price
    s = share(price=5, seen=5)
    s.seen[AT], s.seen[AT - 1] = np.nan, 10.0
    assert rule.counted_forms([form(AT, [1], price=10)], [s])[1]["lines_used"] == 1
    # a trade on a Sunday is held against the Friday
    assert rule.close_seen(s, int(SESSIONS[AT]) - 1) == 10.0


def test_point_3_a_line_repeated_on_a_later_form_of_the_company_is_left_out():
    first, again = (form(AT + k, [1 + k], traded=day(AT - 1), same=True) for k in (0, 1))
    counted, left = rule.counted_forms([again, first], [share()])          # the order they come in says nothing
    assert [f.accession for f in counted] == [first[2]] and (left["lines_copies"], left["forms_no_line_left"]) == (1, 1)
    assert found([first, again]) == []
    # filed the same day: the lower form number is the earlier one
    low, high = form(AT, [1], no="0000000001-19-000009", same=True), form(AT, [2], no="0000000002-19-000001", same=True)
    assert [f.filers for f in rule.counted_forms([high, low], [share()])[0]] == [{1}]
    # another day, number or price is no copy, nor is the same line at another company
    for k in ({"traded": day(AT - 2)}, {"traded": day(AT - 1), "usd": 60_010.0}, {"traded": day(AT - 1), "price": 10.01}):
        assert rule.counted_forms([first, form(AT + 1, [2], same=True, **k)], [share()])[1]["lines_copies"] == 0, k
    assert rule.counted_forms([first, form(AT + 1, [2], cik=2, traded=day(AT - 1), same=True)], [share(), share("B", 2)])[1]["lines_copies"] == 0


def test_point_3_two_equal_lines_on_one_form_both_count_and_a_form_keeps_its_other_lines():
    line = [day(AT), 3_000.0, 10.0]
    counted, left = rule.counted_forms([form(AT, [1], lines=[line, line])], [share()])
    assert counted[0].dollars == 60_000 and left["lines_copies"] == 0
    counted, _ = rule.counted_forms([form(AT, [1], lines=[line]), form(AT, [2], lines=[line, [day(AT), 4_000.0, 10.0]])], [share()])
    assert [f.dollars for f in counted] == [30_000, 40_000]


def test_point_3_a_form_with_no_line_left_is_no_form_so_it_links_nobody():
    one, two = form(AT, [1], traded=day(AT - 1), same=True), form(AT, [2])
    link = form(AT + 1, [1, 2], traded=day(AT - 1), same=True)                         # a copy of the first, filed by both
    assert found([one, two, link]) == [(AT, 2, 120_000)]
    # ... on the signal's own day, before anything has been decided
    link = form(AT, [1, 2], traded=day(AT - 1), same=True, no="9999999999-19-000001")
    assert found([one, two, link]) == [(AT, 2, 120_000)]
    fresh = form(AT, [1, 2], 10_000)                                        # with a line of its own it does link them
    assert found([one, two, fresh]) == []


def test_point_4_forms_that_share_any_filer_are_one_buyer_also_through_a_third():
    paid = lambda *who: rule.buyers([rule.Form(1, 0, str(i), frozenset(w), 10.0 * (i + 1)) for i, w in enumerate(who)])
    assert paid([1], [2]) == [20, 10]
    assert paid([1, 7], [2, 7]) == [30], "both file with the same fund"
    assert paid([1], [2], [1, 2]) == [60], "the third form links the two"
    assert paid([1, 7], [1], [2, 7]) == [60], "and so does the first, with one in between that names neither fund nor 2"
    assert paid([1, 5], [2, 6], [3], [5, 6]) == [70, 30]
    assert paid([1, 2, 3]) == [10], "several people on one form are one buyer"
    # a link on a form outside the 6 sessions does not count
    assert found([form(AT - 6, [1, 2], 1_000), form(AT, [1]), form(AT, [2])]) == [(AT, 2, 120_000)]


def test_point_5_a_form_belongs_to_the_session_of_its_filing_day_or_the_last_before_it():
    saturday = str(np.datetime64(day(AT + 4)) + 1)
    assert dt.date.fromisoformat(saturday).weekday() == 5
    assert found([form(AT, [1]), form(saturday, [2], traded=day(AT + 4))]) == [(AT + 4, 2, 120_000)]


def test_point_5_the_forms_of_that_session_and_of_the_5_before_it():
    assert found([form(AT, [1]), form(AT + 5, [2])]) == [(AT + 5, 2, 120_000)]
    assert found([form(AT, [1]), form(AT + 6, [2])]) == []
    # the signal comes on the day the line is reached, with what was known then
    forms = [form(AT, [1], 40_000), form(AT + 1, [2], 40_000), form(AT + 3, [3], 40_000), form(AT + 4, [4], 900_000)]
    assert found(forms) == [(AT + 3, 3, 120_000)]


def test_point_6_quiet_for_60_sessions_in_which_forms_still_count():
    pair = [form(AT, [1]), form(AT, [2])]
    assert found([*pair, form(AT + 60, [3]), form(AT + 60, [4])]) == [(AT, 2, 120_000)]
    assert found([*pair, form(AT + 61, [3]), form(AT + 61, [4])]) == [(AT, 2, 120_000), (AT + 61, 2, 120_000)]
    # filed in the quiet time, they count in the 6 sessions of the first form after it
    assert found([*pair, form(AT + 57, [3]), form(AT + 60, [4]), form(AT + 62, [5], 1_000)]) == [
        (AT, 2, 120_000), (AT + 62, 3, 121_000)]
    assert found([*pair, form(AT + 57, [3]), form(AT + 60, [4])]) == [(AT, 2, 120_000)], "no form after it, no signal"
    # each company has its own quiet time
    other = [form(AT + 1, [1], cik=2), form(AT + 1, [2], cik=2)]
    assert found([*pair, *other], [share(), share("B", 2)]) == [(AT, 2, 120_000), (AT + 1, 2, 120_000)]


def test_point_7_signals_count_from_2019_to_the_end_of_september_2026_and_an_older_one_keeps_its_quiet_time():
    new_year = int(np.searchsorted(SESSIONS, rule.day_of("2019-01-01")))
    pair = lambda at, *who: [form(at, [who[0]]), form(at, [who[1]])]
    assert day(new_year) == "2019-01-01"
    assert found(pair(new_year, 1, 2)) == [(new_year, 2, 120_000)]
    assert found([*pair(new_year - 1, 1, 2), *pair(new_year + 59, 3, 4)]) == [], "neither: one is too old, one is in its quiet time"
    assert found([*pair(new_year - 1, 1, 2), *pair(new_year + 60, 3, 4)]) == [(new_year + 60, 2, 120_000)]
    end = int(np.searchsorted(SESSIONS, rule.day_of("2026-09-30")))
    assert found(pair(end, 1, 2)) == [(end, 2, 120_000)] and found(pair(end + 1, 1, 2)) == []


def test_signals_with_fewer_than_two_buyers_who_paid_10000_are_counted():
    signal = lambda *paid: rule.Found(1, 0, 0, sorted(paid, reverse=True))
    assert rule.small_seconds([signal(200_000, 9_999), signal(200_000, 10_000), signal(99_000, 5_000, 4_000)]) == 2


def test_point_8_the_share_with_the_most_dollars_over_its_own_last_20_prices():
    at = int(SESSIONS[AT])
    small, big = share("AAA", volume=1e6), share("BBB", volume=2e6)
    assert rule.pick([small, big], at) is big
    assert rule.pick([share("CCC"), share("BBB"), share("DDD")], at).bars.ticker == "BBB", "a tie goes to the first ticker"
    big.bars.v[: AT - 19] = 9e9                             # older than its last 20 prices
    big.bars.v[AT + 1:] = 9e9                               # and later than the signal's close
    big.bars.v[AT - 19: AT + 1] = 1e5
    assert rule.pick([small, big], at) is small
    big.bars.v[AT - 19] = 9e9                               # the first of its last 20
    assert rule.pick([small, big], at) is big
    young = rule.Share(rules.Bars("YYY", "nasdaq", "", "", *(getattr(big.bars, k)[AT - 18:] for k in ("day", "o", "h", "l", "c", "v"))),
                       1, big.seen[AT - 18:])
    assert rule.pick([small, young], at) is small and rule.pick([young], at) is None, "19 prices are too few"
    assert rule.pick([young], at + 1) is young


# ── buying and selling ───────────────────────────────────────────────────────

def signal(at=AT, cik=1) -> rule.Found:
    return rule.Found(cik, at, int(SESSIONS[at]), [60_000.0, 60_000.0])


def moving(**k) -> rule.Share:
    """A share whose open on session n is 10 + n / 1000 and whose close is 0.0005 more: every price says its own day."""
    s = share(**k)
    n = np.searchsorted(SESSIONS, s.bars.day)
    s.bars.o[:], s.bars.c[:] = 10 + n / 1000, 10.0005 + n / 1000
    s.bars.l[:], s.bars.h[:] = s.bars.o, s.bars.c
    return s


def traded(s, signals=None) -> tuple[dict, dict]:
    """({row: its trades}, the fates)."""
    trades, fates = rule.trades_of(signals or [signal()], [s], SESSIONS)
    return {row: [t for t in trades if t["row"] == row] for _who, row in rule.GROUPS}, fates


def test_point_9_bought_at_the_next_open_and_sold_at_the_first_open_after_21_daily_prices():
    by, fates = traded(moving())
    t = by["judged"][0]
    # signal on session 270, bought at the open of 271; that is its first price, 291 the 21st, sold at the open of 292
    assert (t["sig"], t["day"], t["px"]) == (SESSIONS[270], SESSIONS[271], pytest.approx(10.271))
    assert t["legs"] == [[SESSIONS[292], "open", pytest.approx(10.292), 1.0, "rule"]] and t["worst"] == [pytest.approx(10.292)]
    assert (t["who"], t["row"], t["mk"], t["sym"], t["stop"], t["cik"]) == ("insiders", "judged", "nasdaq", "AAA", None, 1)
    assert fates == {"judged": [("AAA", "")], "hold_60": [("AAA", "")], "hold_120": [("AAA", "")]}
    assert [by[f"hold_{n}"][0]["legs"][0][0] for n in (60, 120)] == [SESSIONS[271 + n] for n in (60, 120)]


def test_point_9_a_price_without_volume_counts_as_one_of_the_21_but_fills_nothing():
    s = moving()
    s.bars.v[275:280] = 0                                   # halted for a week in between: still 21 prices
    assert traded(s)[0]["judged"][0]["legs"][0][0] == SESSIONS[292]
    s.bars.v[292:294] = 0                                   # and again on the day it would be sold
    assert traded(s)[0]["judged"][0]["legs"][0][0] == SESSIONS[294]
    gaps = moving(drop=range(275, 280))                     # days with no price at all are not counted
    assert traded(gaps)[0]["judged"][0]["legs"][0][0] == SESSIONS[297]


def test_a_sale_waits_for_an_open_that_is_no_wrong_price():
    s = moving()
    s.bars.o[292] = 60.0                                    # six times its close before
    assert traded(s)[0]["judged"][0]["legs"][0][:2] == [SESSIONS[293], "open"]


def test_a_trade_the_prices_end_in_counts_at_its_last_close():
    t = traded(moving(n=285))[0]["judged"][0]
    assert t["legs"] == [[SESSIONS[284], "close", pytest.approx(10.2845), 1.0, "end"]]


def on_a_shut_day(s: rule.Share, after: int, close: float) -> rule.Share:
    """The share with one more price: on the Saturday after session ``after``, a Friday."""
    b, i = s.bars, int(np.searchsorted(s.bars.day, SESSIONS[after])) + 1
    assert SESSIONS[after + 1] - SESSIONS[after] == 3
    more = {k: np.insert(getattr(b, k), i, close) for k in ("o", "h", "l", "c")}
    return rule.Share(dataclasses.replace(b, day=np.insert(b.day, i, SESSIONS[after] + 1), v=np.insert(b.v, i, 1e6), **more),
                      s.cik, np.insert(s.seen, i, close))


def test_a_trade_still_open_counts_at_its_last_price_also_one_from_a_day_the_market_was_shut():
    """"It stays one of the share's prices", and "a trade still open at the end counts at its last price"."""
    s = on_a_shut_day(moving(n=285), 284, 12.0)
    t = traded(s)[0]["judged"][0]
    assert t["legs"] == [[SESSIONS[284] + 1, "close", 12.0, 1.0, "end"]]
    # one after the last session belongs to no session and is not read
    trades, _fates = rule.trades_of([signal()], [s], SESSIONS[:285])
    assert next(t for t in trades if t["row"] == "judged")["legs"] == [[SESSIONS[284], "close", pytest.approx(10.2845), 1.0, "end"]]


def test_every_reason_why_a_signal_buys_nothing():
    why = lambda s, at=AT: traded(s, [signal(at)])[1]["judged"][0]
    assert why(share(cik=2)) == (None, "no_share_on_list")
    young = share()
    young.bars = dataclasses.replace(young.bars, **{k: getattr(young.bars, k)[AT - 10:] for k in ("day", "o", "h", "l", "c", "v")})
    assert why(young) == (None, "few_prices")
    # a company whose share is on the list and has no price at all has fewer than 20 as well
    assert rule.trades_of([signal(cik=2)], [share()], SESSIONS, {1, 2})[1]["judged"] == [(None, "few_prices")]
    assert rule.trades_of([signal(cik=3)], [share()], SESSIONS, {1, 2})[1]["judged"] == [(None, "no_share_on_list")]
    assert why(share(price=0.5)) == ("AAA", "not_buyable"), "under the bot's price floor"
    assert why(share(volume=1e3)) == ("AAA", "not_buyable"), "under its turnover floor"
    assert why(share(drop=[AT])) == ("AAA", "not_buyable"), "no price on the day of the signal"
    assert why(share(), at=248) == ("AAA", "not_buyable") and why(share(), at=249) == ("AAA", ""), "250 prices"
    assert why(share(drop=[AT + 1])) == ("AAA", "no_trade_next_session")
    halted = share()
    halted.bars.v[AT + 1] = 0
    assert why(halted) == ("AAA", "no_trade_next_session")
    wrong = share()
    wrong.bars.o[AT + 1] = 41.0
    assert why(wrong) == ("AAA", "wrong_price")
    assert why(share(), at=len(SESSIONS) - 1) == ("AAA", "no_next_session")


def test_the_share_picked_is_the_only_one_tried():
    big, small = share("BIG", volume=5e6, drop=[AT + 1]), share("SML")
    trades, fates = rule.trades_of([signal()], [big, small], SESSIONS)
    assert trades == [] and fates["judged"] == [("BIG", "no_trade_next_session")]


def test_a_share_still_held_is_not_bought_again_and_each_row_has_its_own():
    signals = [signal(AT), signal(AT + 61), signal(AT + 122)]
    by, fates = traded(moving(), signals)
    assert [len(by[row]) for row in ("judged", "hold_60", "hold_120", "stop_25")] == [3, 3, 2, 3]
    assert [why for _, why in fates["hold_120"]] == ["", "trade_open", ""]
    # sold at the open of a day, it can be bought again on a signal of that day's close
    assert traded(moving(), [signal(AT), signal(AT + 21)])[1]["judged"][1] == ("AAA", "trade_open")
    assert traded(moving(), [signal(AT), signal(AT + 22)])[1]["judged"][1] == ("AAA", "")


def test_point_14_an_order_resting_25_percent_under_the_price_paid():
    s = share(price=20.0)
    assert traded(s)[0]["stop_25"][0]["legs"] == traded(s)[0]["judged"][0]["legs"], "never touched, the same trade"
    s.bars.l[280] = 14.0                                    # the level is 15: touched inside the day
    t = traded(s)[0]["stop_25"][0]
    assert t["legs"] == [[SESSIONS[280], "in", 15.0, 1.0, "stop"]] and (t["worst"], t["stop"]) == ([14.0], 15.0)
    s.bars.o[280], s.bars.l[280], s.bars.c[280:] = 13.0, 12.0, 13.0          # opened below it
    t = traded(s)[0]["stop_25"][0]
    assert t["legs"] == [[SESSIONS[280], "open", 13.0, 1.0, "stop"]] and t["worst"] == [12.0]
    assert traded(s)[0]["judged"][0]["legs"][0][0] == SESSIONS[292], "the judged trade has no stop"
    s = share(price=20.0)
    s.bars.l[271] = 14.0                                    # on the day of the buy itself
    assert traded(s)[0]["stop_25"][0]["legs"][0][:3] == [SESSIONS[271], "in", 15.0]


def test_what_was_left_out_adds_up():
    forms = [form(AT, [1]), form(AT, [2], price=100.0), form(AT, [3], cik=9), form(AT, [4], traded=day(AT)), form(AT, [5], 1_000)]
    forms[3][4] = [list(forms[0][4][0])]                    # a copy of the first
    _, left = rule.counted_forms(forms, [share()])
    assert left == {"forms": 5, "lines": 5, "lines_no_company": 1, "lines_no_close": 0, "lines_price_away": 1, "lines_copies": 1,
                    "lines_used": 2, "forms_no_company": 1, "forms_no_line_left": 2, "forms_used": 2, "companies": 2,
                    "companies_no_share": 1, "by_year": {"2019": {"lines_used": 2, "lines_price_away": 1, "lines_copies": 1}},
                    "misfits": []}


def test_a_split_still_in_the_closes_would_show_in_the_early_years(ran):
    s = share(price=10)
    s.seen[: AT + 100] = 20.0                               # a 1-for-2 consolidation that nobody undid, up to May 2019
    forms = [form(AT, [1], price=10), form(AT + 1, [2], price=20), form(AT + 300, [3], price=10), form(AT + 300, [4], traded="2017-12-29")]
    assert rule.counted_forms(forms, [s])[1]["by_year"] == {
        "2017": {"lines_no_close": 1}, "2019": {"lines_price_away": 1, "lines_used": 1}, "2020": {"lines_used": 1}}
    # and a company is named when nothing fits on the first three days its bosses bought
    named = lambda *at: rule.counted_forms([form(n, [i], price=10) for i, n in enumerate(at)], [s])[1]["misfits"]
    assert named(AT, AT + 1, AT + 2) == named(*range(AT + 300, AT + 310), AT, AT + 1, AT + 2) == ["AAA"]
    assert named(AT, AT, AT, AT + 1) == named(AT, AT + 1, AT + 300) == []
    # on the page the years add up to the steps above them
    left = ran["report"]["forms"]
    rows = _table(ran["md"], "### The check against the close, by the year of the purchase")
    total = lambda column: sum(int(r[column].replace(",", "")) for r in rows)
    assert [r["bought in"] for r in rows] == [str(y) for y in range(2018, 2027)]
    assert total("lines") == left["lines"] - left["lines_no_company"]
    assert (total("no close"), total("too far")) == (left["lines_no_close"], left["lines_price_away"]) and left["lines_price_away"] > 100
    assert all(float(r["too far %"]) == pytest.approx(100 * int(r["too far"]) / (int(r["lines"].replace(",", "")) - int(r["no close"])), abs=0.051)
               for r in rows)


# ── running it in pieces ─────────────────────────────────────────────────────

BLIND = 12
SMALL = {"LENS_TRIAL_ALIKE_MIN": 5, "LENS_TRIAL_LUCK_DRAWS": 300, "INSIDER_TRIAL_BLIND_RUNS": BLIND,
         "INSIDER_TRIAL_BLIND_MAX_LEAN": 5.0}            # twelve runs average anything
AS_SET = {name: getattr(config, name) for name in SMALL}


@pytest.fixture(scope="module")
def frames():
    return made_up.market(150)


def _world(frames, put, at: pathlib.Path) -> pathlib.Path:
    """The made-up market in place of every download, small numbers where a small market needs them."""
    made_up.replaced(frames, put)
    for name, value in SMALL.items():
        put(config, name, value)
    put(it, "utc_now_iso", lambda: "2026-12-24T04:00:00Z")
    made_up.write_lines(at / "lines.json.gz", made_up.lines_doc(frames))
    return at


@pytest.fixture
def world(monkeypatch, frames, tmp_path):
    return _world(frames, monkeypatch.setattr, tmp_path)


def run(at: pathlib.Path, pieces: int = 8, name: str = "r", workers: str = "1") -> dict:
    """plan, every piece and pool through the command line: {the three files, the pieces' folder}."""
    home = at / name
    home.mkdir()
    lines, listed = str(at / "lines.json.gz"), str(home / "universe.json")
    assert it.main(["plan", "--lines", lines, "--out", listed, "--pieces", str(pieces), "--github-output", str(home / "gh")]) == 0
    for k in reversed(range(1, pieces + 1)):
        assert it.main(["piece", "--universe", listed, "--piece", str(k), "--out", str(home / "pieces"), "--workers", "0"]) == 0
    assert it.main(["pool", "--universe", listed, "--lines", lines, "--pieces", str(home / "pieces"), "--out", str(home / "out"),
                    "--workers", workers, "--summary-md", str(home / "page.md")]) == 0
    out = home / "out"
    return {"report": json.loads((out / "insider_trial.json").read_text()), "marks": json.loads((out / "marks.json").read_text()),
            "md": (out / "insider_trial.md").read_text(encoding="ascii"), "home": home}


@pytest.fixture(scope="module")
def ran(frames, tmp_path_factory):
    """One whole run, for every test that only reads what came out."""
    with pytest.MonkeyPatch.context() as m:
        return run(_world(frames, m.setattr, tmp_path_factory.mktemp("ran")))


def refused(fn, *a) -> str:
    with pytest.raises(it.Refused) as e:
        fn(*a)
    return "; ".join(e.value.problems)


def _table(md: str, heading: str) -> list[dict]:
    rows = [line for line in md.split(f"\n{heading}\n", 1)[1].split("\n#", 1)[0].splitlines() if line.startswith("|")]
    first = rows[: next((i for i, r in enumerate(rows[2:], 2) if r.startswith("|---")), len(rows) + 1) - 1]
    cut = lambda line: [c.strip() for c in line.strip("|").split("|")]
    return [dict(zip(cut(first[0]), cut(line))) for line in first[2:]]


def test_a_run_in_8_pieces_is_the_run_in_16_figure_for_figure(world, monkeypatch):
    a, b = run(world, 8, "a"), run(world, 16, "b")
    assert a["marks"] == b["marks"]
    for r in (a, b):
        for k in ("pieces", "minutes", "longest", "bars_end"):
            r["report"]["run"].pop(k)
    assert a["report"] == b["report"]


def test_the_blind_runs_over_two_processes_are_those_of_one(world, monkeypatch):
    for name, was in AS_SET.items():                        # a second process reads the settings afresh
        monkeypatch.setattr(config, name, was)
    exams = _exams(world)
    one, two = (list(lt._each(lt._blind_job, range(3), n, lt._hold, (it.blind_run, exams))) for n in (1, 2))
    lt._hold()
    assert one == two


def _exams(at: pathlib.Path) -> dict:
    lines, sha = it.read_lines(at / "lines.json.gz")
    doc = it.make_list(lines, sha, 8)
    for k in range(1, 9):
        it.save_piece(at / "p", it.run_piece(doc, k))
    return {key: s.exam for key, s in it.sit(doc, lines, it.pool(doc, at / "p"))[2].items()}


def test_marks_json_is_what_the_two_copies_agreed_to_write(ran):
    m, long = ran["marks"], ran["marks"]["lists"]["us"]
    assert list(m) == ["copy", "lists"] and m["copy"] == "first" and list(m["lists"]) == ["scanner", "us"]
    for x in m["lists"].values():
        assert list(x) == ["signals", "trades", "months", "clean", "bar", "checks", "verdict"]
        assert list(x["months"]) == list(x["clean"]) == ["lead", "fund", "year", "scaled", "held"]
        assert {len(v) for part in ("months", "clean") for v in x[part].values()} == {96}
        assert all(type(n) is int for n in x["months"]["held"])
        assert list(x["checks"]) == ["beats_luck", "both_halves", "beats_the_fund", "same_past_year", "same_jumpiness", "no_wrong_prices"]
        assert x["verdict"] in ("PASS", "NOT SHOWN", "TOO FEW") and x["bar"] >= 2.5
        assert x["signals"] == sorted(x["signals"], key=lambda s: (s[1], s[0]))
        assert x["trades"] == sorted(x["trades"], key=lambda t: (t["signal"], t["sym"]))
        # every trade is a signal with nothing against it, and the other way round
        assert {(s[0], s[1], s[4]) for s in x["signals"] if not s[5]} == {(t["cik"], t["signal"], t["sym"]) for t in x["trades"]}
        assert {s[5] for s in x["signals"]} <= {"", *it._WHY}
        for t in x["trades"]:
            assert list(t) == ["cik", "sym", "signal", "buy", "paid", "sale", "price", "how", "own", "alike", "scaled", "year", "fund",
                               "fees", "similar", "wrong"]
            assert t["how"] in ("open", "close") and t["similar"] == sorted(t["similar"]) and t["sym"] not in t["similar"]
    assert [s[:4] for s in long["signals"]] == [s[:4] for s in m["lists"]["scanner"]["signals"]], "one signal, two lists"
    assert len(long["trades"]) > 60 and any(s[5] == "no_share_on_list" for s in m["lists"]["scanner"]["signals"])


def test_a_trades_figures_come_out_of_the_prices_with_a_pencil(ran, frames):
    """Paid, sold, the similar shares, the fund and the fees, straight from the made-up bars and the bot's own costs."""
    size = config.VIVEK_BOT_POSITION_NOTIONAL
    slip, commission = config.VIVEK_SLIPPAGE_BPS["nasdaq"] / 1e4, config.VIVEK_COMMISSION_BPS["nasdaq"] / 1e4
    fee = lambda worth: slip * worth + max(commission * worth, config.VIVEK_ASSUMED_BROKER_MIN_FEE["nasdaq"] / size)
    checked = 0
    for key, fund in config.INSIDER_TRIAL_FUND.items():
        for t in ran["marks"]["lists"][key]["trades"]:
            where = "Open" if t["how"] == "open" else "Close"
            gain = lambda name: frames[name].loc[t["sale"], where] / frames[name].loc[t["buy"], "Open"] - 1  # noqa: B023
            if "N0001" in (t["sym"], *t["similar"]) or not all(t["sale"] in frames[s].index for s in t["similar"]):
                continue
            assert t["paid"] == pytest.approx(frames[t["sym"]].loc[t["buy"], "Open"])
            assert t["own"] == pytest.approx(gain(t["sym"])) and t["fund"] == pytest.approx(gain(fund))
            assert t["alike"] == pytest.approx(np.mean([gain(s) for s in t["similar"]]))
            assert t["fees"] == pytest.approx(fee(1.0) + fee(1.0 + t["own"]))
            checked += 1
    assert checked > 60


def test_the_months_add_up_to_the_trades_and_the_checks_can_be_redone_from_the_page(ran, monkeypatch):
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", SMALL["LENS_TRIAL_LUCK_DRAWS"])
    late = 48
    for key, name in it._LIST.items():
        x, rows = ran["marks"]["lists"][key], _table(ran["md"], f"### {name}")
        assert len(rows) == 96 and rows[0]["month"] == "2019-01" and rows[late]["month"] == "2023-01"
        page = {k: np.array([float(r[title]) for r in rows]) for k, title in (
            ("lead", "over similar shares"), ("fund", "over the fund"), ("year", "same past year"), ("scaled", "same swing and money"))}
        whole = {"lead": lambda t: t["own"] - t["alike"], "fund": lambda t: t["own"] - t["fees"] - t["fund"],
                 "year": lambda t: 0.0 if t["year"] is None else t["own"] - t["year"], "scaled": lambda t: t["own"] - t["scaled"]}
        for k, one in whole.items():
            assert np.allclose(page[k], x["months"][k], atol=1e-6)
            assert sum(x["months"][k]) == pytest.approx(sum(map(one, x["trades"])), abs=1e-9), (key, k)
        errors = lambda v: v.mean() / (v.std(ddof=1) / np.sqrt(96))
        both = lambda v: bool(v[:late].sum() > 0 and v[late:].sum() > 0)
        assert [x["checks"][k] for k in ("beats_luck", "both_halves", "beats_the_fund", "same_past_year", "same_jumpiness")] == [
            bool(errors(page["lead"]) >= x["bar"]), both(page["lead"]), both(page["fund"]), bool(page["year"].sum() > 0),
            bool(errors(page["scaled"]) >= x["bar"])]
    # the bar comes back from the page as well: the twelve old lines and the first column of both tables
    old = json.loads(it.OLD_LINES.read_text())["lines"].values()
    mine = [[float(r["over similar shares"]) for r in _table(ran["md"], f"### {name}")] for name in it._LIST.values()]
    held = [sum(int(r["held"]) > 0 for r in _table(ran["md"], f"### {name}")) for name in it._LIST.values()]
    lines = np.array([*old, *(m for m, n in zip(mine, held) if n >= config.LENS_TRIAL_MIN_MONTHS)])
    again = score.luck_bar(lines, np.random.default_rng(config.LENS_TRIAL_SEED))
    assert again["bar"] == pytest.approx(ran["marks"]["lists"]["us"]["bar"], rel=1e-3)
    assert len({x["bar"] for x in ran["marks"]["lists"].values()}) == 1, "one bar for both"


def test_a_trade_that_held_a_wrong_price_is_listed_and_condition_6_is_asked_without_it(ran, frames, tmp_path, monkeypatch):
    """One false day put in the middle of a trade of the whole run: all four prices ten times too high."""
    t = next(t for t in ran["marks"]["lists"]["us"]["trades"] if t["how"] == "open" and t["sym"] != "N0001")
    days = frames[t["sym"]].index
    k = days.get_loc(t["buy"]) + 5
    false = {**frames, t["sym"]: frames[t["sym"]].copy()}
    false[t["sym"]].iloc[k, :4] *= 10.0
    got = run(_world(false, monkeypatch.setattr, tmp_path))
    x = got["marks"]["lists"]["us"]
    now = next(q for q in x["trades"] if (q["sym"], q["signal"]) == (t["sym"], t["signal"]))
    # the false day, and the day after it, when the price is back at a tenth
    assert now["wrong"] == [str(days[k].date()), str(days[k + 1].date())]
    assert [q["wrong"] for q in x["trades"] if q is not now] == [[]] * (len(x["trades"]) - 1)
    for part, lead in (("lead", "alike"), ("scaled", "scaled")):
        assert sum(x["months"][part]) - sum(x["clean"][part]) == pytest.approx(now["own"] - now[lead])
    assert sum(x["months"]["held"]) > sum(x["clean"]["held"])
    without = {r["list"]: r for r in _table(got["md"], "### Without them (check 6)")}
    assert without["All US shares"]["left out"] == "1"
    assert [r["share"] for r in _table(got["md"], "## Wrong prices")] == [t["sym"]] * 2


def test_a_share_without_a_price_and_one_whose_last_price_is_from_a_day_the_market_was_shut(ran, frames, tmp_path, monkeypatch):
    """Two rare cases the second copy of the exam read otherwise, through the whole run."""
    first, *_, last, _qqq, _spy = frames                    # company 1000 owns both, and the last one is not on the short list
    t = next(t for t in ran["marks"]["lists"]["us"]["trades"] if t["how"] == "open" and t["sym"] not in ("N0001", first, last)
             and pd.Timestamp(t["buy"]).weekday() < 3)
    days = frames[t["sym"]].index
    k = next(i for i in range(days.get_loc(t["buy"]) + 1, len(days)) if days[i + 1] - days[i] == pd.Timedelta(days=3))     # a Friday
    short = frames[t["sym"]].iloc[: k + 2].copy()
    short.index = [*days[: k + 1], days[k] + pd.Timedelta(days=1)]
    short.iloc[-1, :4] = float(short["Close"].iloc[-2]) * 1.5
    at = _world(frames, monkeypatch.setattr, tmp_path)
    prices = {**frames, t["sym"]: short, last: frames[first]}
    monkeypatch.setattr(vb, "fetch_market_frames", lambda mk, uni, period: (
        {u["yf"]: prices[u["yf"]].copy() for u in uni if u["yf"] != first}, {"mode": "made up"}))
    monkeypatch.setattr(made_up.data, "download_seen", lambda tickers, period: {n: made_up.seen_of(n, prices[n]) for n in tickers})
    lists = run(at)["marks"]["lists"]
    assert {(s[4], s[5]) for s in lists["scanner"]["signals"] if s[0] == 1000} == {(None, "few_prices")}
    now = next(q for q in lists["us"]["trades"] if (q["sym"], q["signal"]) == (t["sym"], t["signal"]))
    assert (now["how"], now["price"], now["sale"]) == ("close", float(short["Close"].iloc[-1]), str(days[k + 1].date()))
    assert now["own"] == pytest.approx(now["price"] / now["paid"] - 1)


def test_the_bar_hears_all_fourteen_lines_but_not_one_that_is_too_few_to_judge(monkeypatch):
    seen = []
    monkeypatch.setattr(score, "luck_bar", lambda lines, rng: seen.append(lines) or {"bar": 2.5, "luck": 1.0})
    lead, enough, few = np.arange(96.0), np.r_[np.ones(24), np.zeros(72)], np.r_[np.ones(23), np.zeros(73)]
    it._bar([(lead, enough), (-lead, enough)], None)
    it._bar([(lead, few), (-lead, enough)], None)
    old = it.old_lines()[2]
    assert [x.shape for x in seen] == [(14, 96), (13, 96)]
    assert (seen[0][:12] == old).all() and (seen[0][12] == lead).all() and (seen[1][12] == -lead).all()
    # the answer itself hands over both of its lists: the old lines alone nearly always make the bar, so no figure would tell

    class Asked(Exception):
        pass

    def stop(*_a):
        raise Asked
    monkeypatch.setattr(score, "_by_place", lambda exam: {it.MK: {"lead": [exam], "held": [enough]}})
    monkeypatch.setattr(score, "mark", stop)
    with pytest.raises(Asked):
        it.answer({"scanner": it.Side(lead, [], {}, 0), "us": it.Side(-lead, [], {}, 0)}, True)
    assert seen[2].shape == (14, 96) and (seen[2][12] == lead).all() and (seen[2][13] == -lead).all()


def test_blind_names_are_never_the_real_one_and_half_the_runs_draw_from_the_20(world, monkeypatch):
    exam = _exams(world)["us"]
    s, picked = exam.judged("nasdaq"), {}
    real, names, beside = score._similar, [], []

    def similar(m, rows, d, own, by_year=False, never=None):
        names.append(own)
        beside.append(real(m, rows, d, own, never=never))
        return beside[-1]
    monkeypatch.setattr(score, "_similar", similar)
    for near in (False, True):
        lead, held = score.blind_leads(exam, np.random.default_rng(1), near)
        assert (held["nasdaq"][0] == score._by_place(exam)["nasdaq"]["held"][0]).all(), "the same days, so the same months held"
        picked[near] = names[-1]
        # a name out of the 20 is compared with shares picked afresh, the real one never among them: it would
        # trail a rule that works, and the check would throw a true edge out as a fault in the marking
        got = [set(beside[-1].names[i][: beside[-1].n[i]].tolist()) for i in range(len(s.d))]
        assert any(int(s.own[i]) in got[i] for i in range(len(s.d))) == (not near), near
        assert all(int(names[-1][i]) not in got[i] for i in range(len(s.d)))
        assert sum(map(len, got)) >= 19 * len(s.d) if near else True
    near, far = picked[True], picked[False]
    twenty = [set(s.alike.names[i][: s.alike.n[i]].tolist()) for i in range(len(s.d))]
    pool = [set(s.m.compared("judged", int(d))[0].tolist()) for d in s.d]
    assert all(near[i] in twenty[i] and near[i] != s.own[i] for i in range(len(s.d)))
    assert all(far[i] in pool[i] and far[i] != s.own[i] for i in range(len(s.d)))
    assert any(far[i] not in twenty[i] for i in range(len(s.d))) and len(set(near.tolist())) > 10
    for k, kind in ((0, "all"), (BLIND // 2 - 1, "all"), (BLIND // 2, "near"), (BLIND - 1, "near")):
        assert it.blind_run({"us": exam}, k)["kind"] == kind
        # and it does as it says: a name out of the 20 every time, or now and then one from outside them
        assert all(n in twenty[i] for i, n in enumerate(names[-1].tolist())) == (kind == "near")


def _told(t: dict, passes=(), runs=200) -> dict:
    """200 blind runs whose leads average ``t[list, kind]`` errors; the runs in ``passes`` pass on that list."""
    each = [{"k": k, "kind": it.KINDS[k >= 100], "cells": {
        key: {"t": t.get((key, it.KINDS[k >= 100]), 0.0) + (0.9 if k % 2 else -0.9), "pass": (key, k) in passes}
        for key in it._LIST}} for k in range(runs)]
    return it.blind_verdict(each)


def test_the_marking_is_wrong_with_9_passes_on_a_list_or_a_lean_over_half_an_error():
    ok = lambda *a, **k: _told(*a, **k)["ok"]
    assert ok({}) and not ok({}, runs=199), "a run missing says nothing yet"
    assert ok({}, {("us", k) for k in range(8)} | {("scanner", k) for k in range(8)}), "8 on each list is luck"
    assert not ok({}, {("us", k) for k in range(9)}) and not ok({}, {("scanner", k) for k in range(9)})
    for key in it._LIST:
        for kind in it.KINDS:
            assert ok({(key, kind): 0.5}) and ok({(key, kind): -0.5}), (key, kind)
            assert not ok({(key, kind): 0.51}) and not ok({(key, kind): -0.51}), (key, kind)
    verdict = _told({("us", "near"): 0.6})
    assert [x["ok"] for x in verdict["leans"]] == [True, True, True, False]


def test_when_the_blind_runs_fail_both_verdicts_read_no_answer_and_they_are_told_first(world, monkeypatch, capsys):
    monkeypatch.setattr(config, "INSIDER_TRIAL_BLIND_MAX_LEAN", 0.0)
    got = run(world)
    said = capsys.readouterr().out
    assert said.index("THE MARKING FAILED ITS OWN CHECK") < said.index("# The insider rule's exam")
    assert [x["cell"]["verdict"] for x in got["report"]["answer"]["lists"].values()] == ["NO ANSWER"] * 2
    assert {r["verdict"] for r in _table(got["md"], "## The answer")} == {"NO ANSWER"}
    assert got["md"].splitlines()[2].startswith("**NO ANSWER.**")
    assert not {x["verdict"] for x in got["marks"]["lists"].values()} & {"NO ANSWER"}, "the file for the second copy keeps the six"


ORDER = ["# The insider rule's exam", "## In short", "## What was run", "## Can the marking be trusted?", "## The answer",
         "## What could still be hiding", "## The money", "## Each year", "## Beside the answer, never judged", "## Without the best trades",
         "## How alike the similar shares were", "## Signals that made no trade", "## Wrong prices", "## Shares with something missing",
         "## What no figure here can tell", "## Every month, to redo the marking"]


def test_the_report_reads_top_to_bottom_in_plain_ascii(ran):
    md = ran["md"]
    assert [line for line in md.splitlines() if re.match("##? ", line)] == ORDER
    assert md.isascii() and "\u2014" not in md and "nan" not in md.lower().split() and "None," not in md
    assert (ran["home"] / "page.md").read_text() == md
    for part in re.split(r"\n##+ ", md)[1:]:
        if "\n|---" in part and not part.startswith(tuple(it._LIST.values())):
            assert "How to read it" in part, part[:40]
    answer = {r["list"]: r for r in _table(md, "## The answer")}
    for key, name in it._LIST.items():
        x = ran["marks"]["lists"][key]
        assert int(answer[name]["trades"].replace(",", "")) == len(x["trades"])
        lead = 100 * np.mean([t["own"] - t["alike"] for t in x["trades"]])
        assert float(answer[name]["lead %"]) == pytest.approx(lead, abs=0.0051)
        assert answer[name]["verdict"] == x["verdict"]
    rows = {r[""]: r for r in _table(md, "## Signals that made no trade")}
    for key, name in it._LIST.items():
        n = {k: int(r[name].replace(",", "")) for k, r in rows.items()}
        assert n["signals"] - n["trades marked"] == sum(v for k, v in n.items() if k not in ("signals", "trades marked"))
    printed = _table(md, "## Beside the answer, never judged")
    assert [r["what"] for r in printed] == 2 * list(it._ROWS.values()) and len(it._ROWS) == 3


def test_the_first_screen_gives_the_answer_its_range_and_says_when_it_counts(ran):
    first = ran["md"].split("\n## What was run\n")[0]
    for want in ("first of two copies of the exam. No answer counts until the second", "The exam is run once",
                 "Missing one turns it down", f"fewer than {config.LENS_TRIAL_MIN_MONTHS} of the 96 months"):
        assert want in first, want
    rows = {r["list"]: r for r in _table(ran["md"], "## In short")}
    for key, name in it._LIST.items():
        lead = ran["report"]["answer"]["lists"][key]["cell"]["lead"]
        assert rows[name]["most likely between %"] == f"{it._pct(lead['low'])} to {it._pct(lead['high'])}"


def test_a_piece_that_lost_most_of_the_closes_people_saw_is_named_before_the_answer(world, monkeypatch, capsys):
    """One piece of sixteen is 6% of the shares: counted over all of them it would never be seen."""
    real, lost = made_up.data.download_seen, {u["yf"] for u in _doc(world)["names"][2::8][5:]}
    monkeypatch.setattr(made_up.data, "download_seen", lambda tickers, period: {
        t: x for t, x in real(tickers, period).items() if t not in lost})
    got, said = run(world), capsys.readouterr().out
    line = "piece 3 got the closes people saw on the day for only 5 of the 19 shares it asked for"
    assert said.count(f"::warning::insider exam: {line}") == 2, "in the piece's own job and in the pool's"
    assert got["md"].splitlines()[2].startswith(f"- **CLOSES MISSING**: {line}.") and got["md"].count("**CLOSES MISSING**") == 1
    seen = got["report"]["run"]["seen"]
    assert seen["got"] > config.LENS_TRIAL_PIECE_MIN_PRICED * seen["asked"]
    assert said.strip().splitlines()[-1] == f"INSIDER EXAM, first copy: {it._said(got['report'])}", "the log ends in the answer"


def test_every_trade_is_in_the_log_and_comes_back_out(ran):
    lines = it.packed_marks(ran["marks"])
    assert all(line.isascii() and len(line) < 2100 for line in lines)
    back = {}
    for name in ("trades", "signals", "months"):
        head = next(line for line in lines if line.startswith(f"@@BEGIN {name} "))
        rows, _sha, parts = (part.split("=")[1] for part in head.split()[2:])
        cut = [line.split(" ", 2) for line in lines if line.startswith(f"@@{name} ")]
        assert [int(c[1]) for c in cut] == list(range(int(parts))) and f"@@END {name}" in lines
        text = gzip.decompress(base64.b64decode("".join(c[2] for c in cut))).decode("ascii").splitlines()
        back[name] = [dict(zip(text[0].split(","), row.split(","), strict=True)) for row in text[1:]]
        assert len(back[name]) == int(rows)
    every = [(key, t) for key, x in ran["marks"]["lists"].items() for t in x["trades"]]
    assert len(back["trades"]) == len(every)
    for row, (key, t) in zip(back["trades"], every):
        assert (row["list"], row["sym"], row["sale"], row["similar"].split()) == (key, t["sym"], t["sale"], t["similar"])
        assert float(row["own"]) == pytest.approx(t["own"], rel=1e-6)
    # condition 6 is asked of months that no table shows: they are here
    places = [(key, which, i) for key in it._LIST for which in ("months", "clean") for i in range(96)]
    for row, (key, which, i) in zip(back["months"], places, strict=True):
        x = ran["marks"]["lists"][key][which]
        assert (row["list"], row["which"], int(row["held"])) == (key, which, x["held"][i])
        assert all(float(row[k]) == pytest.approx(x[k][i], rel=1e-6, abs=1e-12) for k in ("lead", "fund", "year", "scaled"))


# ── what stops a run ─────────────────────────────────────────────────────────

def test_a_list_of_purchases_that_will_not_do_is_refused(world, frames):
    good, at = made_up.lines_doc(frames), world / "x.json.gz"
    says = lambda **k: refused(it.read_lines, made_up.write_lines(at, {**good, **k}))
    assert it.read_lines(made_up.write_lines(at, good))[0] == good
    assert "of this version" in says(kind="something-else") and "of this version" in says(schema=2)
    assert "2021q3 (it answered HTTP 404)" in says(whole=False, missing=[["2021q3", "it answered HTTP 404"]])
    for last in ("2026-08-31", "2026-06-30", "2025-09-30", None):
        assert "2026-09-30" in says(last_filing=last), last
    assert it.read_lines(made_up.write_lines(at, {**good, "last_filing": "2026-09-01"}))
    assert "0 forms" in says(forms=[])
    at.write_bytes(b"no gzip")
    assert "cannot be read" in refused(it.read_lines, at)
    assert "cannot be read" in refused(it.read_lines, world / "nothing")


def test_there_is_no_fallback_list(world, monkeypatch, frames):
    doc = made_up.lines_doc(frames)
    make = lambda: refused(it.make_list, doc, "sha", 8)
    nasdaq, other, names = universe._fetch_nasdaq_listed, universe.fetch_other_listed, vp.market_names
    with monkeypatch.context() as m:
        m.setattr(universe, "fetch_other_listed", lambda *a, **k: [])
        assert "other file gave 0 shares, under 5: run it again" in make()
    with monkeypatch.context() as m:
        m.setattr(universe, "_fetch_nasdaq_listed", lambda suffix, tiers="Q": [])
        assert "nasdaq file gave 0" in make()
    with monkeypatch.context() as m:                        # the bot's own read failed and it took an older list
        m.setattr(vp, "market_names", lambda mk, limit: (names(mk, limit)[0][1:], {}))
        assert "fallback list" in make()
    with monkeypatch.context() as m:
        m.setattr(it.rp, "code_commit", lambda: "")
        assert "which commit" in make()
    assert "company number" in refused(it.make_list, {**doc, "tickers": doc["tickers"][:3]}, "sha", 8)
    made = it.make_list(doc, "sha", 8)
    assert made["counts"] == {"nasdaq": 101, "other": 50, "refused": 1, "twice": 0, "us": 150, "scanner": 50, "with_company": 150,
                              "filed": 150}
    assert [nasdaq("")[0]["symbol"], other()[0]["symbol"]] == ["N0000", "Y0100"]


def test_the_list_says_whose_share_it_is_and_whether_a_form_was_filed(world, frames):
    doc = made_up.lines_doc(frames)
    doc["forms"] = [f for f in doc["forms"] if f[0] != 1002]
    doc["tickers"] = [t for t in doc["tickers"] if t[0] != "N0004"]
    names = {u["symbol"]: u for u in it.make_list(doc, "sha", 8)["names"]}
    assert names["N0000"] == {"symbol": "N0000", "yf": "N0000", "name": "N0000 Inc. - Common Stock", "sector": "", "cik": 1000,
                              "scanner": True, "filed": True}
    assert (names["N0001"]["scanner"], names["Y0149"]["scanner"], names["Y0149"]["cik"]) == (False, False, 1000)
    assert not names["N0002"]["filed"] and (names["N0004"]["cik"], names["N0004"]["filed"]) == (None, False)
    assert "NFUND" not in names


def test_the_pool_takes_only_whole_pieces_of_this_run_and_the_same_purchases(ran, world, capsys, frames):
    home = world / "home"
    shutil.copytree(ran["home"], home)
    args = lambda **k: [x for f, v in {"universe": home / "universe.json", "lines": world / "lines.json.gz", "pieces": home / "pieces",
                                       "out": home / "again", **k}.items() for x in (f"--{f}", str(v))]
    other = made_up.write_lines(world / "other.json.gz", made_up.lines_doc(frames, seed=10))
    assert it.main(["pool", *args(lines=other)]) == 2 and "not the file the names were listed with" in capsys.readouterr().out
    first = home / "pieces" / "piece-01.json"
    was = first.read_text()
    for change, says in (({"commit": "other"}, "ran on commit other"), ({"list": "x"}, "made for another list"),
                         ({"settings": {"digest": "x"}}, "other settings"), ({"kind": "lens-trial-piece"}, "not an insider exam's piece")):
        first.write_text(json.dumps({**json.loads(was), **change}))
        assert it.main(["pool", *args()]) == 2 and says in capsys.readouterr().out, says
    first.write_text(was)
    (home / "pieces" / "piece-05.npz").unlink()
    assert it.main(["pool", *args()]) == 2 and "piece 5 of 8 is missing (piece-05.npz)" in capsys.readouterr().out
    assert not (home / "again").exists()
    listed = json.loads((home / "universe.json").read_text())
    listed["names"][0]["cik"] = 5
    (home / "u2.json").write_text(json.dumps(listed))
    assert "changed after it was made" in refused(it.read_list, home / "u2.json")


# ── a piece ──────────────────────────────────────────────────────────────────

def _doc(world) -> dict:
    lines, sha = it.read_lines(world / "lines.json.gz")
    return it.make_list(lines, sha, 8)


def test_a_piece_comes_back_from_disk_to_the_last_bit_in_the_agreed_shape(world, frames):
    got = it.run_piece(_doc(world), 1)
    json_path, npz_path = it.save_piece(world / "p", got)
    words, z = json.loads(json_path.read_text()), np.load(npz_path)
    assert set(z.files) == {"bars", "day", "o", "h", "l", "c", "v", "seen"}
    assert z["day"].dtype == z["bars"].dtype == np.int64 and z["seen"].dtype == np.float64
    assert z["bars"].sum() == len(z["day"]) == len(z["seen"]) and len(z["bars"]) == len(words["shares"]) + 2
    assert words["shares"][0] == {"ticker": "N0000", "market": "nasdaq", "name": "N0000 Inc. - Common Stock", "sector": ""}
    assert [f["ticker"] for f in words["funds"]] == ["QQQ", "SPY"] and words["kind"] == "insider-trial-piece"
    back = it.load_piece(world / "p", 1)
    for a, b, s, t in zip(got["shares"] + got["funds"], back["shares"] + back["funds"], got["seen"], back["seen"], strict=True):
        assert a.ticker == b.ticker and np.array_equal(s, t, equal_nan=True)
        assert all(np.array_equal(getattr(a, k), getattr(b, k)) for k in ("day", "o", "h", "l", "c", "v"))
    assert np.isnan(back["seen"][-1]).all(), "nobody asks what people saw of a fund"
    assert it.run_piece(_doc(world), 2)["funds"] == []


def test_the_closes_people_saw_are_asked_only_for_companies_with_a_form_and_sit_on_their_own_days(world, monkeypatch, frames):
    doc, asked = _doc(world), []
    for u in doc["names"]:
        u["filed"] = u["symbol"] == made_up.SPLIT
    monkeypatch.setattr("scanner.data.download_seen", lambda tickers, period: asked.append((tickers, period)) or {
        t: made_up.seen_of(t, frames[t]).iloc[10:].tz_localize("America/New_York") for t in tickers})
    got = it.run_piece(doc, 4)
    assert asked == [([made_up.SPLIT], "10y")] and got["head"]["seen"] == {"asked": 1, "got": 1, "missing": []}
    i = [b.ticker for b in got["shares"]].index(made_up.SPLIT)
    b, seen = got["shares"][i], got["seen"][i]
    before = b.day < rule.day_of(made_up.SPLIT_DAY)
    assert np.isnan(seen[:10]).all() and np.allclose(seen[10:] / b.c[10:], np.where(before, 2.6, 1.3)[10:])
    assert all(np.isnan(s).all() for j, s in enumerate(got["seen"]) if j != i)
    # a reply cut short is not the same as one that came: with closes for only the last years the share is named
    monkeypatch.setattr("scanner.data.download_seen", lambda tickers, period: {t: made_up.seen_of(t, frames[t]).iloc[-500:] for t in tickers})
    assert it.run_piece(doc, 4)["head"]["seen"] == {"asked": 1, "got": 0, "missing": [made_up.SPLIT]}


def test_a_piece_without_prices_or_without_what_people_saw_is_refused(world, monkeypatch):
    doc = _doc(world)
    with monkeypatch.context() as m:
        m.setattr("scanner.data.download_seen", lambda tickers, period: {})
        assert "none of the closes people saw" in refused(it.run_piece, doc, 2)
    monkeypatch.setattr(it.vb, "fetch_market_frames", lambda mk, uni, period: ({}, {}))
    assert "no price at all" in refused(it.run_piece, doc, 2) and "index fund QQQ" in refused(it.run_piece, doc, 1)
    assert "no piece 9" in refused(it.run_piece, doc, 9)


def test_nothing_after_the_fourteen_lines_last_month_is_saved(world, monkeypatch, frames):
    """Run in January, the prices would carry a 97th month that the twelve old lines do not have."""
    doc = _doc(world)
    assert it.last_day() == rule.day_of("2026-12-31")
    monkeypatch.setattr(it.vb, "fetch_market_frames", lambda mk, uni, period: (
        {u["yf"]: frames[u["yf"]].set_axis(frames[u["yf"]].index + pd.Timedelta(days=28)) for u in uni}, {}))
    for g in (it.run_piece(doc, 1),):
        for b, seen in zip(g["shares"] + g["funds"], g["seen"]):
            assert b.day[-1] <= it.last_day() and len(seen) == len(b.day) < len(frames["QQQ"])


def test_prices_that_end_before_the_last_month_are_refused(world, monkeypatch, frames):
    doc = _doc(world)
    monkeypatch.setattr(it.vb, "fetch_market_frames", lambda mk, uni, period: (
        {u["yf"]: frames[u["yf"]].loc[:"2026-11-20"] for u in uni}, {}))
    for k in range(1, 9):
        it.save_piece(world / "short", it.run_piece(doc, k))
    got = it.pool(doc, world / "short")
    assert "the same 96 months" in refused(it.sit, doc, it.read_lines(world / "lines.json.gz")[0], got)


def test_both_lists_share_one_calendar_made_from_every_share_on_the_long_one(world):
    exams = _exams(world)
    a, b = (exams[k].sheets["nasdaq"].m for k in ("scanner", "us"))
    assert np.array_equal(a.sessions, b.sessions) and set(a.tickers) < set(b.tickers) and len(b.tickers) == 150
    assert not np.array_equal(a.fund, b.fund) and np.allclose(b.fund / b.fund[0], a.fund / a.fund[0]), "SPY is QQQ x 1.7 here"


# ── the borrowed marking ─────────────────────────────────────────────────────

def test_a_ready_bar_and_other_groups_leave_the_marking_of_23_december_alone():
    assert score.JUDGED == 4 and len(score.GROUPS) == 7 and ("insiders", "judged") not in score.GROUPS
    assert rule.GROUPS == tuple(("insiders", r) for r in ("judged", "hold_60", "hold_120", "stop_25"))
    empty = score.Exam({}, [], 96)
    assert empty.groups is score.GROUPS and empty.n_judged == score.JUDGED


def test_every_setting_the_exam_reads_moves_the_digest(monkeypatch):
    was = it.settings()
    for name, value in (("INSIDER_TRIAL_HOLD", 22), ("LENS_TRIAL_ALIKE_N", 19), ("SEC_CHECK_MAX_FILING_LAG_DAYS", 6),
                        ("VIVEK_BOT_MIN_ADV", {"nasdaq": 1.0}), ("VIVEK_SLIPPAGE_BPS", {"nasdaq": 1.0})):
        with monkeypatch.context() as m:
            m.setattr(config, name, value)
            assert it.settings() != was, name
    covered = {n for n in dir(config) if n.startswith(("INSIDER_TRIAL_", "LENS_TRIAL_", "SEC_CHECK_"))} | set(lt._BORROWED)
    for f in ("insider_rule.py", "insider_trial.py"):
        read = {n.attr for n in ast.walk(ast.parse((ROOT / "scanner" / f).read_text(encoding="utf-8")))
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "config"}
        assert read and read <= covered, sorted(read - covered)


# ── the fence ────────────────────────────────────────────────────────────────

def _ours(modules) -> list[str]:
    return sorted(m for m in modules if m.startswith("scanner.insider_"))


def test_nothing_that_trades_grades_or_publishes_can_reach_the_exam():
    assert _ours(_closure(FENCED)) == []
    files = [p for folder in ("scanner", "phasemap", "scripts") for p in sorted((ROOT / folder).rglob("*.py"))
             if not (p.parent.name == "scanner" and p.name.startswith("insider_"))]
    assert len(files) > 100 and [p.name for p in files if _ours(_imports(p))] == []
    assert _ours(_imports(ROOT / "scanner" / "insider_trial.py")) == ["scanner.insider_rule"], "the fence can see a way in"
    workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    assert [p.name for p in workflows if "scanner.insider_" in p.read_text(encoding="utf-8")] == ["insider_trial.yml"]
    asks = [p.name for p in files if "download_seen" in p.read_text(encoding="utf-8")]
    assert asks == ["data.py"], "only the exam asks for unadjusted closes"
    asks = [p.name for p in files if "fetch_other_listed" in p.read_text(encoding="utf-8")]
    assert asks == ["universe.py"], "no live list reads the second file"


def test_the_rule_needs_no_network_no_clock_no_file_and_no_bot():
    path = ROOT / "scanner" / "insider_rule.py"
    assert {m.split(".")[0] for m in _imports(path)} == {"__future__", "collections", "dataclasses", "fractions", "math", "numpy", "scanner"}
    fetch_write_or_trade = {"broker", "data", "exchange_data", "universe", "output", "run", "scan", "vivek", "vivek_journal",
                            "vivek_backtest", "vivek_parity"}
    assert [m for m in _closure([path]) if m.startswith("scanner.") and m.split(".")[1] in fetch_write_or_trade] == []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert _clock_reads(tree) == []
    assert not {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)} & {"open", "print"}
