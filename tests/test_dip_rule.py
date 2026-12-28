"""The index dip rule, part one -- the pins (29 Dec 2026).

scanner/dip_rule.py, scripts/dip_rule_check.py and dip_rule_check.yml mark one
published rule on SPY over 2008 to 2018, years that are in print. The law is
docs/DECISIONS_2026-10-14.md, "29 Dec 2026: the wide search, and the three things
he said yes to", section D. What is held here:

* every number in config.DIP_RULE_* to the record's own words;
* the rule on made-up bars, by hand: each way out, one position, warm-up, costs;
* the opponent (the same trades moved later) and P, by hand on a tiny series;
* the cut-off: no bar after it can change one character of the output;
* the answer: FAILED or NOT FAILED and no third on the rule (the record has no floor
  on the number of trades); COULD NOT CHECK only before anything is worked out;
* the kick file stays out of the tree until the record covers what it is silent on;
* no output of part one ever says the rule did anything better than not fail;
* the workflow reads only, commits nothing and is green on every answer;
* the fence, both ways: nothing that trades, grades or publishes reads it.

No test here reaches the network: every bar is made up.
"""
from __future__ import annotations

import ast
import inspect
import datetime as dt
import io
import json
import math
import pathlib
import re
import shlex
import subprocess

import numpy as np
import pandas as pd
import pytest
import yaml

from scanner import config, dip_rule, indicators
from scripts import dip_rule_check as drc
from tests.test_bare_python_jobs import bare_python_scripts

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE = ROOT / "scanner" / "dip_rule.py"
SCRIPT = ROOT / "scripts" / "dip_rule_check.py"
FOLDER = ROOT / ".github" / "workflows"
WF_NAME = "dip_rule_check.yml"
WF = (FOLDER / WF_NAME).read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]                 # PyYAML reads a bare `on:` as True
JOB = DOC["jobs"]["check"]
KICK = ".github/dip-rule-kick"
LINES = ("DIP RULE CHECK: FAILED", "DIP RULE CHECK: NOT FAILED", "DIP RULE CHECK: COULD NOT CHECK (",
         "DIP RULE CHECK: COULD NOT FETCH (")
# The word part one may never print, in any form: these years cannot do that.
GOOD_WORD = re.compile("pa" + "ss", re.IGNORECASE)
D = dt.date
FEW_SEED = 0


def _law() -> str:
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    part = text.split("### D. The index fund on a sharp dip in an uptrend", 1)[1]
    part = part.split("**Part two, the only one that counts", 1)[0]
    return " ".join(part.split())


def _bars(opens, closes, start=D(2020, 1, 1)) -> dip_rule.Bars:
    days = [start + dt.timedelta(days=i) for i in range(len(closes))]
    return dip_rule.Bars(days, np.asarray(opens, dtype=float), np.asarray(closes, dtype=float))


def _frame(closes, opens=None, start="2007-01-01", index=None) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    opens = np.r_[closes[0], closes[:-1]] if opens is None else np.asarray(opens, dtype=float)
    index = pd.bdate_range(start, periods=len(closes)) if index is None else index
    return pd.DataFrame({"Open": opens, "High": np.maximum(opens, closes), "Low": np.minimum(opens, closes),
                         "Close": closes, "Volume": 1.0}, index=index)


def _dipper(until="2018-12-31", start="2007-01-01") -> pd.DataFrame:
    """A made-up fund that drifts up, drops 3% every 15 to 35 sessions (no fixed beat,
    or a moved book would land on the next drop) and takes it back at once: the rule
    buys the morning after each drop. Every open is the close before it."""
    index = pd.bdate_range(start, until)
    rng = np.random.default_rng(7)
    closes, price, since, wait = [], 100.0, 0, 20
    for _ in range(len(index)):
        since += 1
        if since == wait:
            price *= 0.97
        elif since in (wait + 1, wait + 2):
            price *= 1.02
        else:
            price *= 1.0005
        if since == wait + 2:
            since, wait = 0, int(rng.integers(15, 36))
        closes.append(price)
    return _frame(closes, index=index)


def _random(seed=3, until="2018-12-31", start="2007-01-01") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(start, until)
    closes = 100.0 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, len(index))))
    opens = np.r_[100.0, closes[:-1]] * np.exp(rng.normal(0, 0.003, len(index)))
    return _frame(closes, opens, index=index)


# ── the numbers are the record's ─────────────────────────────────────────────

def test_every_number_is_the_decision_records_own():
    law = _law()
    c = config
    for want in (
        f"{c.DIP_RULE_SYMBOL}, daily bars, adjusted for dividends throughout",
        f"a close above the average of the last {c.DIP_RULE_TREND_CLOSES} closes",
        f"the {c.DIP_RULE_RSI_SESSIONS}-session RSI (Wilder's, the house RSI) under {c.DIP_RULE_RSI_UNDER}",
        "Buy at the next session's open",
        f"the first close above the average of the last {c.DIP_RULE_EXIT_CLOSES} closes",
        f"at the open after the {c.DIP_RULE_MAX_SESSIONS}th session held, whichever comes first",
        "One position, nothing added, no new signal while one is open",
        f"{c.DIP_RULE_COST_SIDE * 100:g}% a side",
        f"for 1 to {c.DIP_RULE_MOVES} sessions, each trade keeping its own length; {c.DIP_RULE_MOVES} books",
        f"the share of the {c.DIP_RULE_MOVES + 1} books (the real one counted) that average at least what the real one does",
        f"is not above zero, or P is over {c.DIP_RULE_MAX_P}",
        "every price after 31 Dec 2018 cut off before anything is looked for",
        "prices from 2007 for the averages; signals from 2 Jan 2008",
        "it can fail here and cannot pass",
        "Printed beside it, never judged: dollars against SPY held throughout, and the share of days in the market",
    ):
        assert want in law, want
    assert (c.DIP_RULE_BARS_FROM, c.DIP_RULE_SIGNALS_FROM, c.DIP_RULE_CUT_OFF) == ("2007-01-01", "2008-01-02", "2018-12-31")
    assert (c.DIP_RULE_TREND_CLOSES, c.DIP_RULE_RSI_SESSIONS, c.DIP_RULE_RSI_UNDER) == (200, 2, 10)
    assert (c.DIP_RULE_EXIT_CLOSES, c.DIP_RULE_MAX_SESSIONS, c.DIP_RULE_COST_SIDE) == (5, 10, 0.001)
    assert (c.DIP_RULE_MOVES, c.DIP_RULE_MAX_P, c.DIP_RULE_SYMBOL) == (60, 0.05, "SPY")


def test_the_record_has_no_floor_on_the_number_of_trades_and_neither_has_the_code():
    # Part one knows FAILED and NOT FAILED. A floor would be a third answer on the rule, given
    # after its figures were seen, with nothing in the record on what comes next.
    law = _law()
    assert "**FAILED** if" in law and "**NOT FAILED** otherwise" in law
    for word in ("COULD NOT", "too few", "at least 60 trades", "minimum"):
        assert word not in law, f"the record now says {word!r}: read it and bring the code into line"
    assert [name for name in dir(config) if name.startswith("DIP_RULE_") and "MIN" in name] == []
    src = MODULE.read_text(encoding="utf-8")
    assert "min_trades" not in src and "too few" not in src
    assert list(inspect.signature(dip_rule.verdict).parameters) == ["avg", "p", "max_p"]
    # the one place COULD NOT CHECK is said is before anything of the rule is worked out
    body = src.split("def check(", 1)[1].split("\ndef ", 1)[0]
    assert body.count("COULD_NOT_CHECK") == 1
    assert body.index("COULD_NOT_CHECK") < min(body.index(word) for word in ("signals(", "real_book(", "moved_book(", "verdict("))


def test_every_config_number_is_read_and_only_by_these_two_files():
    names = {n for n in dir(config) if n.startswith("DIP_RULE_")}
    read = set()
    for path in (MODULE, SCRIPT):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "config":
                assert node.attr.startswith("DIP_RULE_"), f"{path.name} reads config.{node.attr}"
                read.add(node.attr)
    assert read == names and len(names) == 15, sorted(names ^ read)
    # no number of the rule is typed a second time in the module
    body = MODULE.read_text(encoding="utf-8").split('"""', 2)[2]
    assert re.findall(r"(?<![\w.])(?:200|60|61|0\.05|0\.001)(?![\w.])", body) == []


# ── the signal ───────────────────────────────────────────────────────────────

SIGNAL_CLOSES = [10, 20, 30, 30.01, 30.02, 30.03, 30.04, 30.05, 30.06, 30.07, 30.08, 30.09, 29.3, 30.2, 30.3, 20, 19, 31, 30.99]

def test_a_signal_is_a_close_above_the_average_with_the_house_rsi_under_the_line(monkeypatch):
    assert dip_rule.rsi is indicators.rsi and dip_rule.sma is indicators.sma
    closes = SIGNAL_CLOSES
    bars = _bars(closes, closes)
    got = dip_rule.signals(bars, trend=12, rsi_sessions=2, rsi_under=10, from_day=bars.dates[0])
    strength = indicators.rsi(pd.Series(closes, dtype=float), 2)
    average = pd.Series(closes, dtype=float).rolling(12).mean()
    want = [bool(closes[i] > average[i] and strength[i] < 10) for i in range(len(closes))]
    assert got == want
    # i=12: a drop after a quiet rise, still above the average, RSI under 10: the one signal.
    # i=15, 16: RSI under 10 but the close is under its average. i=18: above the average, RSI not under 10.
    assert [i for i, s in enumerate(got) if s] == [12]
    assert strength[15] < 10 and strength[16] < 10 and closes[15] < average[15] and closes[16] < average[16]
    assert closes[18] > average[18] and strength[18] > 10
    # exactly on the line is not under it
    assert dip_rule.signals(bars, trend=12, rsi_sessions=2, rsi_under=float(strength[12]), from_day=bars.dates[0])[12] is False
    seen = []
    monkeypatch.setattr(dip_rule, "rsi", lambda series, n: seen.append(n) or indicators.rsi(series, n))
    dip_rule.signals(bars, trend=12, rsi_sessions=2, rsi_under=10, from_day=bars.dates[0])
    assert seen == [2]


def test_warm_up_a_dead_flat_price_and_days_before_the_first_are_no_signal():
    closes = SIGNAL_CLOSES
    bars = _bars(closes, closes)
    kw = dict(rsi_sessions=2, rsi_under=10)
    assert dip_rule.signals(bars, trend=12, from_day=bars.dates[0], **kw)[12] is True
    assert dip_rule.signals(bars, trend=13, from_day=bars.dates[12], **kw)[12] is True
    # the average does not exist yet at bar 12 when it needs 14 closes
    assert not any(dip_rule.signals(bars, trend=14, from_day=bars.dates[0], **kw))
    # the same close one day before the first day that counts
    assert not any(dip_rule.signals(bars, trend=12, from_day=bars.dates[13], **kw))
    # a price that never moves has no RSI at all (NaN): that is not "under 10"
    flat = _bars([10.0] * 9, [10.0] * 9)
    assert math.isnan(indicators.rsi(pd.Series(flat.close), 2).iloc[-1])
    assert not any(dip_rule.signals(flat, trend=3, from_day=flat.dates[0], **kw))
    # and an RSI that is NaN while the close IS above its average is still no signal
    rising_then_nan = _bars([1, 2, 3, 4], [1, 2, 3, 4])
    assert not any(dip_rule.signals(rising_then_nan, trend=2, rsi_sessions=2, rsi_under=float("nan"),
                                    from_day=rising_then_nan.dates[0]))


# ── the rule's own trades, by hand ───────────────────────────────────────────

RULE = dict(exit_closes=2, max_sessions=4, cost=0.0)


def _sig(n, *at):
    return [i in at for i in range(n)]


def test_sold_at_the_open_after_the_first_close_above_the_short_average():
    #        0    1    2    3    4    5    6
    closes = [10, 9, 8.5, 8.0, 9.0, 9.5, 9.6]
    opens = [10, 9.9, 8.9, 8.4, 8.1, 9.1, 9.4]
    bars = _bars(opens, closes)
    # signal at close 1: bought at open 2 (8.9). Close 2 (8.5) is under mean(9, 8.5); close 3 (8.0) under
    # mean(8.5, 8.0); close 4 (9.0) is above mean(8.0, 9.0) = 8.5: sold at open 5 (9.1). Three closes held.
    [t] = dip_rule.real_book(bars, _sig(7, 1), **RULE)
    assert (t.entry_i, t.exit_i, t.sessions, t.open_at_end) == (2, 5, 3, False)
    assert (t.entry_date, t.exit_date) == (bars.dates[2], bars.dates[5])
    assert (t.entry_px, t.exit_px) == (8.9, 9.1) and t.ret == pytest.approx(9.1 / 8.9 - 1)


def test_the_entry_days_own_close_can_be_the_way_out():
    closes = [10, 9, 9.5, 9.6, 9.7]
    opens = [10, 10, 8.8, 9.4, 9.6]
    [t] = dip_rule.real_book(_bars(opens, closes), _sig(5, 1), **RULE)
    # bought at open 2; close 2 (9.5) is above mean(9, 9.5): sold at open 3, one close held
    assert (t.entry_i, t.exit_i, t.sessions, t.entry_px, t.exit_px) == (2, 3, 1, 8.8, 9.4)


def test_sold_at_the_open_after_the_last_session_allowed_when_no_close_gets_above():
    closes = [10, 9.9, 9.8, 9.7, 9.6, 9.5, 9.4, 9.3, 9.2]
    opens = [c + 0.05 for c in closes]
    bars = _bars(opens, closes)
    [t] = dip_rule.real_book(bars, _sig(9, 1), **RULE)
    # bought at open 2; closes 2, 3, 4, 5 are the four sessions held; sold at open 6
    assert (t.entry_i, t.exit_i, t.sessions) == (2, 6, 4) and (t.entry_px, t.exit_px) == (opens[2], opens[6])
    # whichever comes FIRST: with five allowed, and the fourth close above its average, it is the close
    closes2 = [10, 9.9, 9.8, 9.7, 9.6, 9.9, 9.4, 9.3, 9.2]
    [t2] = dip_rule.real_book(_bars(opens, closes2), _sig(9, 1), exit_closes=2, max_sessions=5, cost=0.0)
    assert (t2.exit_i, t2.sessions) == (6, 4)
    [t3] = dip_rule.real_book(_bars(opens, closes2), _sig(9, 1), exit_closes=2, max_sessions=3, cost=0.0)
    assert (t3.exit_i, t3.sessions) == (5, 3)


def test_one_position_a_close_is_no_signal_while_one_is_open():
    closes = [10, 9.9, 9.8, 9.7, 9.6, 9.5, 9.4, 9.3, 9.2, 9.1, 9.0, 8.9, 8.8]
    opens = [c + 0.05 for c in closes]
    bars = _bars(opens, closes)
    # every close is a signal: one trade at a time, back to back, never two at once
    trades = dip_rule.real_book(bars, [True] * 13, **RULE)
    assert [(t.entry_i, t.exit_i) for t in trades] == [(1, 5), (6, 10), (11, 13)]
    for a, b in zip(trades, trades[1:]):
        assert b.entry_i > a.exit_i, "the next buy is after the sale, never on or before it"
    # the first trade is open through close 4 and sold at open 5. A signal at close 4 (still held) is
    # none; the first close that can be one is close 5, bought at open 6.
    assert [(t.entry_i, t.exit_i) for t in dip_rule.real_book(bars, _sig(13, 0, 2, 3, 4), **RULE)] == [(1, 5)]
    assert [(t.entry_i, t.exit_i) for t in dip_rule.real_book(bars, _sig(13, 0, 4, 5), **RULE)] == [(1, 5), (6, 10)]


def test_a_trade_still_open_at_the_last_bar_is_closed_at_the_last_close_and_flagged():
    closes = [10, 9.9, 9.8, 9.7, 9.6]
    opens = [c + 0.05 for c in closes]
    bars = _bars(opens, closes)
    [t] = dip_rule.real_book(bars, _sig(5, 2), **RULE)
    assert t.open_at_end and (t.entry_i, t.exit_i, t.sessions) == (3, 5, 2)
    assert (t.exit_px, t.exit_date) == (9.6, bars.dates[4])
    # a way out on the very last close has no next open either
    closes2 = [10, 9.9, 9.8, 9.7, 9.9]
    [t2] = dip_rule.real_book(_bars(opens, closes2), _sig(5, 2), **RULE)
    assert t2.open_at_end and t2.exit_px == 9.9 and t2.sessions == 2
    # a signal at the close before the last is bought at the last open and closed at the last close
    [t3] = dip_rule.real_book(bars, _sig(5, 3), **RULE)
    assert t3.open_at_end and (t3.entry_i, t3.sessions, t3.entry_px, t3.exit_px) == (4, 1, opens[4], 9.6)
    # a signal at the last close has no next open: no trade
    assert dip_rule.real_book(bars, _sig(5, 4), **RULE) == []
    assert dip_rule.real_book(bars, _sig(5), **RULE) == []


def test_the_cost_is_taken_on_the_way_in_and_on_the_way_out():
    closes = [10, 9, 9.5, 9.6, 9.7]
    opens = [10, 10, 8.0, 10.0, 9.6]
    [t] = dip_rule.real_book(_bars(opens, closes), _sig(5, 1), exit_closes=2, max_sessions=4, cost=0.001)
    assert t.ret == pytest.approx(10.0 * 0.999 / (8.0 * 1.001) - 1) and t.ret < 10.0 / 8.0 - 1
    [flat] = dip_rule.real_book(_bars([10, 10, 8.0, 8.0, 9.6], closes), _sig(5, 1), exit_closes=2, max_sessions=4, cost=0.001)
    assert flat.ret == pytest.approx(0.999 / 1.001 - 1) and flat.ret < 0, "a trade that goes nowhere loses both costs"


# ── the opponent and P, by hand ──────────────────────────────────────────────

def test_the_moved_books_and_p_by_hand_on_a_tiny_series():
    opens = [10, 20, 40, 50, 80, 100, 90, 60]
    closes = [11, 21, 41, 51, 81, 101, 91, 66]
    bars = _bars(opens, closes)
    a = dip_rule._trade(bars, 1, 3, 0.0)        # open 20 -> open 50
    b = dip_rule._trade(bars, 4, 5, 0.0)        # open 80 -> open 100
    assert (a.ret, b.ret, a.sessions, b.sessions) == (1.5, 0.25, 2, 1)
    real = dip_rule.mean([a.ret, b.ret])
    assert real == 0.875
    # one session later: 40 -> 80 and 100 -> 90, each as long as it was
    one, lost = dip_rule.moved_book(bars, [a, b], 1, 0.0)
    assert lost == 0 and [(t.entry_i, t.exit_i, t.sessions, t.ret) for t in one] == [(2, 4, 2, 1.0), (5, 6, 1, pytest.approx(-0.1))]
    # two later: 50 -> 100, 90 -> 60
    two, _ = dip_rule.moved_book(bars, [a, b], 2, 0.0)
    assert [t.ret for t in two] == [1.0, pytest.approx(60 / 90 - 1)] and not any(t.open_at_end for t in two)
    # three later: 80 -> 90; the second is bought at the last open (60) and its sale is past the last
    # bar, so it is closed at the last close (66) and flagged
    three, lost = dip_rule.moved_book(bars, [a, b], 3, 0.0)
    assert lost == 0 and [t.ret for t in three] == [pytest.approx(0.125), pytest.approx(0.1)]
    assert [t.open_at_end for t in three] == [False, True] and three[1].sessions == 1 and three[1].exit_date == bars.dates[7]
    # four later: 100 -> 60; the second's buy day is past the last bar: not in the book, counted
    four, lost = dip_rule.moved_book(bars, [a, b], 4, 0.0)
    assert lost == 1 and [(t.entry_i, t.exit_i, t.ret) for t in four] == [(5, 7, pytest.approx(-0.4))]
    # ten later: nothing can be bought
    assert dip_rule.moved_book(bars, [a, b], 10, 0.0) == ([], 2)
    avgs = [dip_rule.mean(t.ret for t in book) for book in (one, two, three, four)]
    assert avgs == [pytest.approx(0.45), pytest.approx((1.0 + 60 / 90 - 1) / 2), pytest.approx(0.1125), pytest.approx(-0.4)]
    assert dip_rule.p_value(real, avgs) == 1 / 5, "only the real book averages at least the real one"
    assert dip_rule.p_value(0.40, avgs) == 2 / 5 and dip_rule.p_value(-1.0, avgs) == 1.0
    assert dip_rule.p_value(0.45, [0.45, 0.44]) == 2 / 3, "a moved book level with the real one counts"
    # the costs move with the trades
    [costly], _ = dip_rule.moved_book(bars, [a], 1, 0.001)
    assert costly.ret == pytest.approx(80 * 0.999 / (40 * 1.001) - 1)


def test_a_book_that_cannot_be_averaged_counts_against_the_rule():
    nan = float("nan")
    assert math.isnan(dip_rule.mean([])) and math.isnan(dip_rule.median([]))
    assert dip_rule.median([3, 1, 2]) == 2 and dip_rule.median([4, 1, 2, 3]) == 2.5
    assert dip_rule.p_value(0.5, [nan, 0.1, 0.1]) == 2 / 4
    assert dip_rule.p_value(nan, [0.1, 0.2]) == 1.0, "a real average that is no number is beaten by every book"


# ── the answer ───────────────────────────────────────────────────────────────

def test_the_three_answers_and_a_nan_is_never_the_good_one():
    v = lambda n, avg, p: dip_rule.verdict(avg, p, max_p=0.05)  # noqa: E731
    assert v(100, 0.004, 0.02) == "NOT FAILED"
    assert v(100, 0.004, 0.05) == "NOT FAILED", "it fails when P is OVER the line"
    assert v(100, 0.004, 0.0500001) == "FAILED" and v(100, 0.004, 4 / 61) == "FAILED" and v(100, 0.004, 3 / 61) == "NOT FAILED"
    assert v(100, 0.0, 0.02) == "FAILED" and v(100, -0.001, 0.02) == "FAILED", "not above zero"
    assert v(100, float("nan"), 0.02) == "FAILED" and v(100, 0.004, float("nan")) == "FAILED"
    assert v(100, float("inf"), float("nan")) == "FAILED"
    for avg in (0.004, 0.0, -1.0, float("nan"), float("inf")):
        for p in (1 / 61, 0.05, 0.2, 1.0, float("nan")):
            assert dip_rule.verdict(avg, p, max_p=0.05) in ("FAILED", "NOT FAILED"), "the rule has two answers"
    assert dip_rule.ANSWERS == ("FAILED", "NOT FAILED", "COULD NOT CHECK")


def test_a_made_up_fund_that_always_bounces_is_not_failed_and_one_with_nothing_in_it_fails():
    good = dip_rule.check(_dipper())
    assert good["answer"] == "NOT FAILED" and good["reason"] == ""
    assert good["n_trades"] >= 60 and good["avg"] > 0 and good["p"] == 1 / 61
    assert good["books_at_least"] == 1 and len(good["moved_avgs"]) == 60 and good["moved_max"] < good["avg"]
    # every trade there: bought the morning after the drop, out after the second close back up
    assert {t["sessions"] for t in good["trades"]} == {2} and good["open_at_end"] == 0
    assert good["trades"][0]["ret"] == pytest.approx(1.02 * 1.02 * 0.999 / 1.001 - 1)
    assert good["share_in"] == pytest.approx(2 * good["n_trades"] / good["sessions_counted"]) and good["share_in"] < 0.2
    assert good["rule_usd"] == pytest.approx(10_000 * math.prod(1 + t["ret"] for t in good["trades"]))
    first = _dipper().loc["2008-01-02":]
    assert good["held_usd"] == pytest.approx(10_000 * first["Close"].iloc[-1] * 0.999 / (first["Open"].iloc[0] * 1.001))
    assert good["held_from"] == "2008-01-02" and good["first_bar"] == "2007-01-01" and good["last_bar"] == "2018-12-31"

    noise = dip_rule.check(_random())
    assert noise["answer"] == "FAILED" and noise["n_trades"] >= 60 and noise["p"] > 0.05
    assert noise["p"] == noise["books_at_least"] / 61
    assert noise["moved_min"] <= noise["moved_median"] <= noise["moved_max"]

    # a fund that only falls is never above its average: no trade, and no average above zero.
    # The record has no floor on the count, so that is FAILED, not a third answer.
    falling = dip_rule.check(_frame(100.0 * 0.9995 ** np.arange(3131), index=pd.bdate_range("2007-01-01", "2018-12-31")))
    assert falling["answer"] == "FAILED" and falling["n_trades"] == 0 and falling["reason"] == ""
    assert math.isnan(falling["avg"]) and falling["p"] == 1.0
    text = dip_rule.render(falling)
    assert text.splitlines()[-1] == "DIP RULE CHECK: FAILED" and "**FAILED.**" in text and "COULD NOT" not in text


def test_a_few_trades_are_still_one_of_the_two_answers_and_no_report_shows_figures_without_one():
    # 29 Dec review: under a floor of 60 a run of 54 trades printed its average and P under
    # "Judged" and then gave no answer. Now every report that shows a figure of the rule ends
    # in FAILED or NOT FAILED, and the one that ends in COULD NOT CHECK shows none.
    few = dip_rule.check(_random(seed=FEW_SEED))
    assert 0 < few["n_trades"] < 60, "a made-up fund on which the old floor gave no answer"
    assert few["answer"] in ("FAILED", "NOT FAILED") and few["reason"] == ""
    text = dip_rule.render(few)
    assert "## Judged" in text and "COULD NOT" not in text and "too few" not in text
    assert text.splitlines()[-1] == "DIP RULE CHECK: " + few["answer"]
    nothing = dip_rule.check(_random(until="2018-11-30"))
    text = dip_rule.render(nothing)
    assert nothing["answer"] == "COULD NOT CHECK" and "n_trades" not in nothing and "avg" not in nothing and "p" not in nothing
    for word in ("## Judged", "## Printed beside", "Average trade", "- P:", "moved books"):
        assert word not in text, word
    assert "Nothing of the rule was worked out, so no figure of it has been seen." in text
    assert text.splitlines()[-1].startswith("DIP RULE CHECK: COULD NOT CHECK (the bars end on 2018-11-30")


def test_the_real_book_and_the_moved_books_of_check_are_the_functions_above():
    frame = _random(seed=11)
    res = dip_rule.check(frame)
    bars, why = dip_rule.prepare(frame, first=D(2007, 1, 1), last=D(2018, 12, 31), edge_days=10)
    assert why == ""
    sig = dip_rule.signals(bars, trend=200, rsi_sessions=2, rsi_under=10, from_day=D(2008, 1, 2))
    trades = dip_rule.real_book(bars, sig, exit_closes=5, max_sessions=10, cost=0.001)
    assert [t.ret for t in trades] == [t["ret"] for t in res["trades"]] and res["signal_closes"] == sum(sig)
    assert all(t.entry_date >= D(2008, 1, 3) and 1 <= t.sessions <= 10 for t in trades)
    assert all(b.entry_i >= a.exit_i + 1 for a, b in zip(trades, trades[1:]))
    for k in (1, 7, 60):
        book, lost = dip_rule.moved_book(bars, trades, k, 0.001)
        assert res["moved_avgs"][k - 1] == dip_rule.mean(t.ret for t in book) and res["moved_dropped"][k - 1] == lost
    assert res["avg"] == dip_rule.mean(t.ret for t in trades) and res["median"] == dip_rule.median([t.ret for t in trades])
    assert res["share_up"] == sum(t.ret > 0 for t in trades) / len(trades)


# ── the cut-off ──────────────────────────────────────────────────────────────

def test_no_bar_after_the_cut_off_and_none_before_2007_can_change_any_output():
    for make in (_dipper, _random):
        inside = make()
        wide = make(until="2021-06-30", start="2004-03-01")
        wide.loc["2007-01-01":"2018-12-31", :] = inside.to_numpy()
        # wildly different prices outside the window, the same ones inside
        assert not np.allclose(wide.loc["2019-01-01":"2019-03-01", "Close"].to_numpy()[:3], inside["Close"].to_numpy()[-3:])
        a, b = dip_rule.check(inside), dip_rule.check(wide)
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
        assert dip_rule.render(a) == dip_rule.render(b)
        crash = wide.copy()
        crash.loc["2019-01-01":, ["Open", "Close"]] *= 0.01          # the fund loses 99% the day after
        assert dip_rule.render(dip_rule.check(crash)) == dip_rule.render(a)
        assert a["last_bar"] == "2018-12-31" and all(t["exit"] <= "2018-12-31" for t in a["trades"])


def test_the_cut_comes_before_the_averages_the_rsi_and_the_signals(monkeypatch):
    seen = []
    real_sma, real_rsi = indicators.sma, indicators.rsi
    monkeypatch.setattr(dip_rule, "sma", lambda s, n: seen.append(len(s)) or real_sma(s, n))
    monkeypatch.setattr(dip_rule, "rsi", lambda s, n: seen.append(len(s)) or real_rsi(s, n))
    inside = _random()
    dip_rule.check(_random(until="2021-06-30", start="2004-03-01"))
    assert seen and set(seen) == {len(inside)}, "every series the rule works on ends at the cut-off"


def test_bars_that_are_not_the_ones_asked_for_are_no_check():
    good = _random()
    kw = dict(first=D(2007, 1, 1), last=D(2018, 12, 31), edge_days=10)
    assert dip_rule.prepare(good, **kw)[0] is not None

    def why(frame):
        res = dip_rule.check(frame)
        assert res["answer"] == "COULD NOT CHECK" and res["trades"] == [] and "n_trades" not in res
        assert dip_rule.render(res).splitlines()[-1] == f"DIP RULE CHECK: COULD NOT CHECK ({res['reason']})"
        return res["reason"]

    assert why(None) == "no bars"
    assert why(good.drop(columns=["Open"])) == "the bars have no Open or no Close"
    assert "too late for the averages" in why(good.loc["2007-02-01":])
    assert "before the cut-off" in why(good.loc[:"2018-11-30"])
    assert why(good.loc["2019-01-01":]) == "no bar between the two days asked for"
    assert why(pd.concat([good.iloc[:50], good.iloc[40:]])) == "the bars are out of order or one day is there twice"
    assert why(good.iloc[::-1]) == "the bars are out of order or one day is there twice"
    for column, bad in (("Close", float("nan")), ("Close", 0.0), ("Open", -1.0), ("Open", float("inf"))):
        broken = good.copy()
        broken.iloc[1500, broken.columns.get_loc(column)] = bad
        assert why(broken) == f"a bar has no usable {column.lower()}"
    # a bad price outside the window is not the rule's business
    late = _random(until="2019-06-28")
    late.iloc[-1, late.columns.get_loc("Close")] = float("nan")
    assert dip_rule.check(late)["answer"] == "FAILED"
    # dates with a time zone, as a download may hand them over, read the same
    zoned = good.copy()
    zoned.index = zoned.index.tz_localize("America/New_York")
    assert dip_rule.render(dip_rule.check(zoned)) == dip_rule.render(dip_rule.check(good))


# ── what is printed ──────────────────────────────────────────────────────────

def _outputs(tmp_path) -> dict[str, str]:
    """Everything part one can print: each answer's report, figures and log."""
    out = {}
    cases = {"not_failed": _dipper, "failed": _random, "few": lambda: _random().loc[:"2018-11-30"],
             "none": lambda: None, "empty": lambda: _random().iloc[:0],
             "stopped": lambda: (_ for _ in ()).throw(RuntimeError("pass" + "word"))}
    for name, fetch in cases.items():
        said = []
        folder = tmp_path / name
        code = drc.main(["--report", str(folder / "r.md"), "--json", str(folder / "r.json"), "--bars-out", str(folder / "b.csv")],
                        fetch=fetch, out=said.append)
        assert code == 0, name
        out[name + ":log"] = "\n".join(said)
        out[name + ":md"] = (folder / "r.md").read_text(encoding="ascii")
        out[name + ":json"] = (folder / "r.json").read_text(encoding="ascii")
    return out


def test_no_output_of_part_one_ever_says_more_than_not_failed(tmp_path):
    out = _outputs(tmp_path)
    assert len(out) == 18
    for name, text in out.items():
        assert GOOD_WORD.findall(text) == [], name
        assert text.isascii(), name
    for path in (FOLDER / WF_NAME,):
        code = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
        assert GOOD_WORD.findall(code) == [], path.name
    # the one sentence that says why
    sentence = "These years are in print and can only fail the rule: a good figure here proves nothing."
    for name in ("not_failed", "failed"):
        assert out[name + ":md"].count(sentence) == 1 and sentence in out[name + ":log"]
    good = out["not_failed:md"]
    assert "**NOT FAILED.**" in good and "That starts part two, forward on paper from 1 Jan 2027, and says nothing else." in good
    assert "The rule is dropped, and not tried again with other numbers or on another fund." in out["failed:md"]
    for word in ("edge", "beat ", "beats", "works", "proven", "succe"):
        assert word not in good.lower(), word
    assert "It is never worded as beating the fund." in " ".join(good.split())
    # the download's own warnings name its rounds by that word: they are turned down
    src = SCRIPT.read_text(encoding="utf-8")
    assert 'chatter = logging.getLogger("scanner.data")' in src and "chatter.setLevel(logging.ERROR)" in src
    assert "type(exc).__name__" in src and "str(exc)" not in src and "{exc}" not in src


def test_the_last_line_is_one_of_four_and_every_trade_stands_before_it(tmp_path):
    out = _outputs(tmp_path)
    want = {"not_failed": "DIP RULE CHECK: NOT FAILED", "failed": "DIP RULE CHECK: FAILED",
            "few": "DIP RULE CHECK: COULD NOT CHECK (the bars end on 2018-11-30, before the cut-off)",
            "none": "DIP RULE CHECK: COULD NOT FETCH (no bars came back)",
            "empty": "DIP RULE CHECK: COULD NOT FETCH (no bars came back)",
            "stopped": "DIP RULE CHECK: COULD NOT FETCH (the download stopped: RuntimeError)"}
    for name, last in want.items():
        for kind in ("log", "md"):
            assert out[f"{name}:{kind}"].splitlines()[-1] == last, (name, kind)
        assert any(last.startswith(line) for line in LINES)
        assert json.loads(out[name + ":json"])["answer"] == last.split(": ", 1)[1].split(" (")[0]
    for name in ("not_failed", "failed"):
        figures = json.loads(out[name + ":json"])
        for kind in ("log", "md"):
            lines = out[f"{name}:{kind}"].splitlines()
            begin, end = lines.index("@@BEGIN"), lines.index("@@END")
            assert lines.count("@@BEGIN") == lines.count("@@END") == 1 and end > begin and lines[end + 1:] == ["```", "", want[name]]
            rows = lines[begin + 1:end]
            assert rows[0] == "entry,exit,sessions,return" and len(rows) - 1 == figures["n_trades"] >= 60
            for row, t in zip(rows[1:], figures["trades"]):
                assert row == f"{t['entry']},{t['exit']},{t['sessions']},{t['ret']:+.6f}" + (",open" if t["open_at_end"] else "")
        md = out[name + ":md"]
        beside = md.split("## Printed beside, never judged", 1)[1].split("## Every trade", 1)[0]
        for label in ("- Trades: ", "- Median trade after costs: ", "- Trades above zero: ", "- Sessions in the market: ",
                      "US$10,000 in the rule", "US$10,000 in SPY bought at the open of 2008-01-02 and held",
                      "- The 60 moved books' averages: lowest ", "median ", "highest "):
            assert label in beside, label
        judged = md.split("## Judged", 1)[1].split("## Printed beside", 1)[0]
        assert "- Average trade after costs (0.1% a side): " in judged and f"- P: {figures['p']:.3f} (" in judged
        assert "of the 61 books, the real one counted" in judged
    flagged = dip_rule.trade_lines({"trades": [{"entry": "2018-12-28", "exit": "2018-12-31", "sessions": 2, "ret": -0.01234567,
                                                "open_at_end": True}]})
    assert flagged == ["@@BEGIN", "entry,exit,sessions,return", "2018-12-28,2018-12-31,2,-0.012346,open", "@@END"]


def test_the_figures_file_has_no_nan_and_the_bars_the_rule_saw_are_saved(tmp_path):
    out = _outputs(tmp_path)
    for name, text in out.items():
        if name.endswith(":json"):
            assert "NaN" not in text and "Infinity" not in text
            json.loads(text, parse_constant=lambda c: pytest.fail(c))
    assert json.loads(out["few:json"])["trades"] == []
    saved = (tmp_path / "failed" / "b.csv").read_text().splitlines()
    frame = _random()
    assert saved[0] == "date,open,close" and len(saved) - 1 == len(frame) and "saved the 3131 bars the rule saw" in out["failed:log"]
    day, o, c = saved[-1].split(",")
    assert day == "2018-12-31" and float(o) == frame["Open"].iloc[-1] and float(c) == frame["Close"].iloc[-1]
    assert not (tmp_path / "none" / "b.csv").exists()
    assert drc._clean({"a": float("nan"), "b": [1.0, float("inf")], "c": "x"}) == {"a": None, "b": [1.0, None], "c": "x"}


def test_the_script_fetches_the_fund_through_the_scanners_own_download(monkeypatch):
    from scanner import data
    asked = []
    frame = _random()
    monkeypatch.setattr(data, "download", lambda tickers, period=None, **kw: asked.append((tickers, period, kw)) or {"SPY": frame})
    import logging
    chatter = logging.getLogger("scanner.data")
    before, during = chatter.level, []
    monkeypatch.setattr(data, "download", lambda tickers, period=None, **kw: (
        asked.append((tickers, period, kw)), during.append(chatter.level), {"SPY": frame})[2])
    assert drc.fetch_bars() is frame and asked == [(["SPY"], "max", {})]
    assert during == [logging.ERROR] and chatter.level == before, "turned down for the download, put back after it"
    monkeypatch.setattr(data, "download", lambda tickers, period=None, **kw: {})
    assert drc.fetch_bars() is None
    # prices adjusted for dividends is what that download asks Yahoo for when nothing else is said
    src = (ROOT / "scanner" / "data.py").read_text(encoding="utf-8")
    assert "ask = dict(auto_adjust=True) | ask" in src
    a = drc.parser().parse_args(["--report", "r", "--json", "j"])
    assert (a.report, a.json, a.bars_out) == ("r", "j", None)


def test_a_fault_in_the_marking_is_a_crash_never_an_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(dip_rule, "check", lambda frame: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        drc.main(["--report", str(tmp_path / "r.md"), "--json", str(tmp_path / "r.json")], fetch=_random, out=io.StringIO().write)


def test_these_files_print_ascii_only():
    for path in (MODULE, SCRIPT, FOLDER / WF_NAME):
        assert path.read_text(encoding="utf-8").isascii(), path.name


# ── the workflow ─────────────────────────────────────────────────────────────

def _runs() -> list[str]:
    return [s["run"] for s in JOB["steps"] if "run" in s]


def _step(name: str) -> dict:
    return next(s for s in JOB["steps"] if s.get("name") == name)


def test_it_reads_only_and_commits_nothing():
    assert DOC["permissions"] == {"contents": "read"} and set(DOC["jobs"]) == {"check"} and "permissions" not in JOB
    code = "\n".join(line for line in WF.splitlines() if not line.lstrip().startswith("#"))
    for banned in ("git add", "git commit", "git push", "contents: write", "assert_staged", "push_paths", "secrets."):
        assert banned not in code, banned
    group = str(DOC["concurrency"]["group"])
    assert group.startswith("dip-rule-check-") and "scan" not in group and DOC["concurrency"]["cancel-in-progress"] is False
    assert isinstance(JOB["timeout-minutes"], int) and 10 <= JOB["timeout-minutes"] <= 60
    guard = JOB["steps"][-1]
    assert guard["name"] == "Nothing under public/data moved" and guard["if"] == "always()"
    assert "git status --porcelain -- public/data" in guard["run"] and "exit 1" in guard["run"]
    assert all("env" not in s for s in JOB["steps"]) and "env" not in JOB and "env" not in DOC


def test_it_has_no_clock_so_the_watchdog_does_not_watch_it():
    assert "schedule" not in ON and "workflow_run" not in ON
    assert "dip_rule" not in str(config.WATCHDOG_RUNS)
    assert "no WATCHDOG_RUNS entry" in re.sub(r"\n# ", " ", WF.split("\nname:")[0])


def test_it_starts_by_hand_or_by_its_own_kick_file_on_main():
    assert set(ON) == {"push", "workflow_dispatch"} and ON["push"] == {"branches": ["main"], "paths": [KICK]}
    assert ON["workflow_dispatch"] is None, "the button asks nothing: no number of the rule can be moved from it"
    for wf in FOLDER.glob("*.yml"):
        if wf.name != WF_NAME:
            assert KICK not in wf.read_text(encoding="utf-8"), f"{wf.name} would fire with it"


def test_the_kick_file_stays_out_until_the_record_covers_what_it_is_silent_on():
    # A push to main that adds the kick file IS the record's "one run". So the file is not in
    # the commit that brings the code: merging that must run nothing. The kick is its own
    # later push, and only once section D says what happens to a moved trade whose buy day is
    # past the last bar (the code leaves it out of its book; the record did not say).
    kick = ROOT / KICK
    covered = re.search(r"(past|after|beyond) the last (bar|price|session)", " ".join(_law().split())) is not None
    tracked = subprocess.run(["git", "ls-files", "--", KICK], cwd=ROOT, capture_output=True, text=True)
    there = kick.exists() or (tracked.returncode == 0 and tracked.stdout.strip() != "")
    if not there:
        return
    assert covered, ("the kick file is in the tree, so the next push to main is the one run, and section D of the "
                     "record does not yet say what a moved trade past the last bar becomes: write that first")
    assert kick.exists()
    text = kick.read_text(encoding="utf-8")
    assert text.isascii() and GOOD_WORD.findall(text) == []
    assert "dip_rule_check.yml" in text and [line for line in text.splitlines() if line and not line.startswith("#")]


def test_the_job_installs_the_pinned_packages_and_runs_the_script_once_with_flags_it_takes():
    assert "scripts/dip_rule_check.py" not in bare_python_scripts(), "it needs pandas and the download: not a bare job"
    used = [s["uses"] for s in JOB["steps"] if "uses" in s]
    assert used == ["actions/checkout@v5", "actions/setup-python@v6", "actions/upload-artifact@v6"]
    assert _step("Install dependencies")["run"] == "pip install -r requirements.txt"
    folded = re.sub(r"\\\n\s*", " ", "\n".join(_runs()))
    found = re.findall(r"python3 scripts/dip_rule_check\.py ([^\n]*?) 2>&1 \| tee ", folded)
    assert len(found) == 1, "the script runs once, through tee"
    a = drc.parser().parse_args(shlex.split(found[0]))
    assert (a.report, a.json, a.bars_out) == ("$OUT/report/dip_rule_check.md", "$OUT/report/dip_rule_check.json",
                                             "$OUT/report/dip_rule_bars.csv")
    for run in _runs():
        assert "${{" not in run and "set -x" not in run
        assert subprocess.run(["bash", "-n"], input=run, text=True, capture_output=True).returncode == 0
        assert "| tee" not in run or "set -o pipefail" in run, "a tee'd crash must stay a crash"
        assert "public/data/" not in run and "journal/" not in run


def test_the_report_goes_to_the_summary_the_log_and_a_ninety_day_artifact():
    summary, upload = _step("Step summary"), _step("Upload the report")
    assert summary["if"] == upload["if"] == "always()"
    assert 'cat "$REPORT" >> "$GITHUB_STEP_SUMMARY"' in summary["run"] and "report/dip_rule_check.md" in summary["run"]
    assert upload["with"] == {"name": "dip-rule-check-${{ github.run_id }}", "path": "${{ runner.temp }}/dip-rule-check/report/",
                              "retention-days": 90, "if-no-files-found": "warn", "overwrite": True}
    run = _step("Download, mark, report")["run"]
    assert 'OUT="$RUNNER_TEMP/dip-rule-check"' in run and '| tee "$OUT/report/dip_rule_check.log"' in run


def test_the_step_is_green_on_every_answer_and_red_on_a_crash(tmp_path):
    """The step's own shell the way GitHub runs it (bash -e), with a python that answers or crashes."""
    step = _step("Download, mark, report")["run"]

    def run(body: str):
        (tmp_path / "python3").write_text("#!/bin/sh\n" + body)
        (tmp_path / "python3").chmod(0o755)
        return subprocess.run(["bash", "-e", "-c", step], cwd=tmp_path, capture_output=True, text=True,
                              env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path)})

    for last in ("DIP RULE CHECK: FAILED", "DIP RULE CHECK: NOT FAILED", "DIP RULE CHECK: COULD NOT CHECK (x)",
                 "DIP RULE CHECK: COULD NOT FETCH (no bars came back)"):
        ok = run(f'echo "$@"\necho "{last}"\nexit 0\n')
        assert ok.returncode == 0 and "--bars-out" in ok.stdout
        assert (tmp_path / "dip-rule-check" / "report" / "dip_rule_check.log").read_text().splitlines()[-1] == last
    crash = run("echo Traceback\nexit 1\n")
    assert crash.returncode == 1 and "Traceback" in crash.stdout


def test_the_summary_step_says_so_when_no_report_was_written(tmp_path):
    step = _step("Step summary")["run"]
    env = {"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    assert subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True).returncode == 0
    assert "no report was written" in (tmp_path / "summary").read_text()
    report = tmp_path / "dip-rule-check" / "report" / "dip_rule_check.md"
    report.parent.mkdir(parents=True)
    report.write_text("# Index dip rule\nDIP RULE CHECK: FAILED\n")
    assert subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True).returncode == 0
    assert (tmp_path / "summary").read_text().endswith("# Index dip rule\nDIP RULE CHECK: FAILED\n")


def test_the_header_and_the_script_name_the_same_four_last_lines():
    head = re.sub(r"\n#\s*", " ", WF.split("\nname:")[0])
    doc = " ".join(drc.__doc__.split())
    for last in LINES:
        assert last in head and last in doc, last
    for want in ("CUTS OFF EVERY BAR AFTER 31 DEC 2018", "THE RULE CAN FAIL HERE AND DO NOTHING ELSE", "IT CHANGES NOTHING",
                 "Only a crash of the script is a red run", "commits nothing"):
        assert want in head, want
    assert dip_rule.LABEL == "DIP RULE CHECK" and (dip_rule.BEGIN, dip_rule.END) == ("@@BEGIN", "@@END")
    assert dip_rule.last_line("FAILED") == LINES[0] and dip_rule.last_line("COULD NOT FETCH", "x") == LINES[3] + "x)"


# ── the fence, both ways ─────────────────────────────────────────────────────

def _imports(path: pathlib.Path) -> set[str]:
    """Every module a file imports, lazy ones included, as absolute dotted names."""
    pkg = ".".join(path.relative_to(ROOT).with_suffix("").parts[:-1])
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)]
                base = ".".join(parts + ([node.module] if node.module else []))
            out.add(base)
            out |= {f"{base}.{a.name}" for a in node.names}
    return out


_TOKEN = re.compile(r"dip_rule|DIP_RULE_|dip-rule", re.IGNORECASE)
OURS = {"scanner/dip_rule.py", "scripts/dip_rule_check.py", "scanner/config.py", "tests/test_dip_rule.py"}


def test_nothing_that_trades_grades_or_publishes_reads_or_names_it():
    protected = [*sorted((ROOT / "scanner" / "broker").rglob("*.py")),
                 *(ROOT / "scanner" / name for name in ("vivek.py", "scan.py", "run.py", "conviction.py", "confluence_alert.py")),
                 ROOT / "scripts" / "morning_plays.py"]
    assert len(protected) > 10 and all(p.exists() for p in protected)
    for path in protected:
        assert not any("dip_rule" in name for name in _imports(path)), path.name
        assert _TOKEN.findall(path.read_text(encoding="utf-8")) == [], path.name
    # and wider: no Python in the engines, the scripts or the site's functions names it at all
    for folder in ("scanner", "scripts", "phasemap", "functions", "public/js"):
        for path in sorted((ROOT / folder).rglob("*")):
            rel = path.relative_to(ROOT).as_posix()
            if path.suffix in (".py", ".js") and "__pycache__" not in path.parts and rel not in OURS:
                assert _TOKEN.findall(path.read_text(encoding="utf-8", errors="replace")) == [], rel
    for wf in FOLDER.glob("*.yml"):
        if wf.name != WF_NAME:
            assert _TOKEN.findall(wf.read_text(encoding="utf-8")) == [], wf.name
    # in config the numbers stand alone: nothing else there is worked out from them
    cfg = (ROOT / "scanner" / "config.py").read_text(encoding="utf-8")
    uses = [line for line in cfg.splitlines() if "DIP_RULE_" in line.split("#", 1)[0]]
    assert len(uses) == 15 and all(re.match(r"DIP_RULE_[A-Z_]+ = ", line) for line in uses)


def test_the_rule_reads_only_config_and_the_house_indicators_and_is_pure():
    scanner_side = {name for name in _imports(MODULE) if name.split(".")[0] in ("scanner", "scripts", "phasemap")}
    assert scanner_side == {"scanner", "scanner.config", "scanner.indicators", "scanner.indicators.rsi", "scanner.indicators.sma"}
    tops = {name.split(".")[0] for name in _imports(MODULE)}
    assert tops == {"__future__", "datetime", "math", "typing", "numpy", "pandas", "scanner"}
    assert {n.split(".")[0] for n in _imports(ROOT / "scanner" / "indicators.py")} == {"numpy", "pandas"}
    src = MODULE.read_text(encoding="utf-8").split('"""', 2)[2]
    for banned in (r"\bopen\(", r"print\(", r"\.now\(", r"\.today\(", r"\btime\.\w", r"\bos\.\w", "pathlib", "urllib", "requests",
                   "yfinance", "random", "logging", r"write_", r"read_"):
        assert re.findall(banned, src) == [], banned
    script_side = {name for name in _imports(SCRIPT) if name.split(".")[0] in ("scanner", "scripts", "phasemap")}
    assert script_side == {"scanner", "scanner.config", "scanner.dip_rule", "scanner.data"}
    script = SCRIPT.read_text(encoding="utf-8")
    for banned in ("public/data", "journal/", "broker", "vivek", "output.write_json", "subprocess", "urllib", "requests"):
        assert banned not in script, banned
