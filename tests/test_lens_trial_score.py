"""The marking half of the four-way test (scanner/lens_trial_score.py, 23 Dec 2026): who a trade is
compared with, what each side made, the bar and the twelve verdicts. Made-up prices only; nothing reaches the
network and no test asks what day it is. The pass mark it is held to is in docs/DECISIONS_2026-10-14.md,
"the other three screens take the same exam"; the last test here reads that section number by number.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import pathlib
import pickle
import re
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
import pytest

from scanner import config
from scanner import lens_trial_score as ls

from tests import made_up_market

pytestmark = pytest.mark.risk
ROOT = pathlib.Path(__file__).resolve().parents[1]
LIMIT = 4.0


@dataclass
class Bars:
    """One share's daily bars, in the shape the rules half makes them."""
    ticker: str
    market: str
    day: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741 - the contract's name
    c: np.ndarray
    v: np.ndarray


def _bars(ticker: str, frame: pd.DataFrame, mk: str = "asx") -> Bars:
    day = frame.index.values.astype("datetime64[D]").astype(np.int64)
    return Bars(ticker, mk, day, *(np.array(frame[k], dtype=float) for k in ("Open", "High", "Low", "Close", "Volume")))


def _only(b: Bars, keep) -> Bars:
    """The same share with only these of its bars."""
    return replace(b, **{k: getattr(b, k)[keep] for k in ("day", "o", "h", "l", "c", "v")})


def _days(first: str, n: int) -> np.ndarray:
    return pd.bdate_range(first, periods=n).values.astype("datetime64[D]").astype(np.int64)


def _on(day: str) -> int:
    return int(np.datetime64(day, "D").astype(np.int64))


def _any_time(b: Bars) -> np.ndarray:
    return np.ones(len(b.day), dtype=bool)


def _old_enough(b: Bars) -> np.ndarray:
    return (np.arange(len(b.day)) >= config.LENS_TRIAL_MIN_SESSIONS - 1) & (b.v > 0)


def _dates(monkeypatch, first: str, late: str) -> None:
    monkeypatch.setattr(config, "LENS_TRIAL_FROM", first)
    monkeypatch.setattr(config, "LENS_TRIAL_LATE_FROM", late)


def _trade(b: Bars, i: int, legs: list, who: str = "momentum", row: str = "judged",
           worst: dict | None = None) -> dict:
    """A trade signalled on bar i and bought at the next open. ``legs`` = (bar, kind, share), or with a price of
    its own inside the day (bar, "in", share, price)."""
    out = []
    for at, kind, part, *own in legs:
        price = own[0] if own else (b.o if kind == "open" else b.c)[at]
        out.append([int(b.day[at]), kind, float(price), part, "rule"])
    return {"who": who, "row": row, "mk": b.market, "sym": b.ticker, "sig": int(b.day[i]), "day": int(b.day[i + 1]),
            "px": float(b.o[i + 1]), "stop": None, "legs": out,
            "worst": [(worst or {}).get(k, leg[2]) for k, leg in enumerate(out)]}


def _random_trades(m: ls.Market, shares: list, n: int, rng, who="momentum", row="judged", hold=(1, 60)) -> list[dict]:
    """About n trades that know nothing: any name on any day it could be bought, held any time, sold in up to three
    parts."""
    by = {b.ticker: b for b in shares}
    ok = m.could_buy["judged"][:-1] & m.traded[1:]
    ok[: m.first - 1] = False
    d, j = np.nonzero(ok[:-1])
    out = []
    for q in rng.choice(len(d), n, replace=False):
        b = by[m.tickers[j[q]]]
        i = int(np.searchsorted(b.day, m.sessions[d[q]]))
        parts = [[1.0], [0.5, 0.5], [0.25, 0.5, 0.25]][rng.integers(3)]
        ats = np.sort(np.minimum(i + 1 + rng.integers(hold[0], hold[1] + 1, len(parts)), len(b.day) - 1))
        legs = []
        for at, part in zip(ats, parts):
            kind = ls.KINDS[rng.integers(3)] if at > i + 1 else "close"
            legs.append((int(at), kind, part, *([rng.uniform(b.l[at], b.h[at])] if kind == "in" else [])))
        out.append(_trade(b, i, legs, who, row))
    keep, free = [], {}                                                   # one open trade a share at a time
    for t in sorted(out, key=lambda t: (t["sym"], t["sig"], t["legs"][-1][0])):
        if t["sig"] >= free.get(t["sym"], 0):
            keep.append(t)
            free[t["sym"]] = t["legs"][-1][0]
    return keep


def _made_up(n: int, days: int, seed: int, mk: str = "asx") -> tuple[list, Bars, np.ndarray]:
    frames, fund = made_up_market.market(n, days, seed)
    shares = [_bars(k, f, mk) for k, f in frames.items()]
    return shares, _bars("FUND", fund, mk), np.unique(np.concatenate([b.day for b in shares]))


def _cell(answer: dict, who: str, place: str = "asx", part: str = "cells") -> dict:
    return next(c for c in answer[part] if (c["who"], c["place"]) == (who, place))


# ── twelve shares, worked out by hand ────────────────────────────────────────
#
# 14 sessions, 15 January to 3 February 2021. Share A is signalled on session 8 (Wed 27 January) and bought
# at the open of session 9. January ends with session 10. Places below: 0 = the least of the twelve.
#
#        jumpy  dollars  distance from A, squared      year   and with it
#   A      5       5
#   B      4       6     1 + 1 = 2                      11     2 + 36 = 38
#   C      6       4     1 + 1 = 2                       0     2 + 25 = 27
#   D      7       7     4 + 4 = 8                       6     8 +  1 =  9
#   E      3       2     4 + 9 = 13                      4    13 +  1 = 14
#   F      2       8     9 + 9 = 18                      1    18 + 16 = 34
#   G      8       3     9 + 4 = 13                      7    13 +  4 = 17
#   H      1       1    16 + 16 = 32                     8    32 +  9 = 41
#   I      9       9    16 + 16 = 32                     3    32 +  4 = 36
#   J      0      10    25 + 25 = 50                     2    50 +  9 = 59
#   K     10       0    25 + 25 = 50                     9    50 + 16 = 66
#   L     11      11    36 + 36 = 72                    10    72 + 25 = 97
#
# Eleven others, a third of them rounded down is three: B, C and D; with the past year D, E and G.

PLACES = {"A": (5, 5, 5), "B": (4, 6, 11), "C": (6, 4, 0), "D": (7, 7, 6), "E": (3, 2, 4), "F": (2, 8, 1),
          "G": (8, 3, 7), "H": (1, 1, 8), "I": (9, 9, 3), "J": (0, 10, 2), "K": (10, 0, 9), "L": (11, 11, 10)}
#: (open, close) of sessions 9 to 13; every other share stands still at its last close
AFTER = {"A": [(100, 104), (104, 110), (112, 108), (108, 91), (91, 91)],
         "B": [(100, 101), (101, 102), (104, 103), (103, 106), (106, 106)],
         "C": [(50, 50), (50, 51), (52, 53), (53, 55), (55, 55)],
         "D": [(200, 202), (202, 190), (196, 180), (180, 170), (170, 170)]}
LAST = {"A": 98.0, "B": 98.0, "C": 49.0, "D": 205.0}
FUND = [(396, 396)] * 9 + [(400, 402), (402, 404), (408, 400), (400, 396), (396, 396)]


def _hand(monkeypatch) -> tuple[list, Bars, np.ndarray]:
    _dates(monkeypatch, "2021-01-28", "2021-02-01")                       # early years = January, late = February
    for name, value in {"ALIKE_MIN": 3, "JUMPY_SESSIONS": 4, "JUMPY_MIN": 4, "DOLLAR_SESSIONS": 2,
                        "YEAR_SESSIONS": 8, "BEST_TRADES": 1, "MIN_MONTHS": 2}.items():
        monkeypatch.setattr(config, f"LENS_TRIAL_{name}", value)
    day, shares = _days("2021-01-15", 14), []
    for name, (jumpy, dollars, year) in PLACES.items():
        p = LAST.get(name, 10.0)
        up = p * (1 + (jumpy + 1) / 200)                                  # swaps between p and p + 0.5% to 6%
        close = [p / (1 + (year - 5) / 50), p, p, p, p, up, p, up, p]     # session 0 sets the year, -10% to +12%
        opens, closes = zip(*AFTER.get(name, [(p, p)] * 5))
        o, c = np.array([*close, *opens], dtype=float), np.array([*close, *closes], dtype=float)
        v = (dollars + 1) * 1e6 / c
        shares.append(Bars(name, "asx", day, o, np.maximum(o, c), np.minimum(o, c), c, v))
    shares[0].l[12] = 90.0
    fo, fc = np.array(FUND, dtype=float).T
    return shares, Bars("FUND", "asx", day, fo, fo, fc, fc, np.ones(14)), day


def _names(exam: ls.Exam, i: int = 0, mk: str = "asx", year: bool = False) -> list[str]:
    s = exam.sheets[mk]
    alike = s.alike_year if year else s.alike
    return [s.m.tickers[j] for j in alike.names[i][: alike.n[i]]]


def test_twelve_shares_by_hand_every_figure(monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    m = ls.build("asx", shares, fund, day, _any_time)
    # half sold at the open of session 11 (Mon 1 February) at 112, half inside session 12 at a stop of 95; low 90
    a = _trade(shares[0], 8, [(11, "open", 0.5), (12, "in", 0.5, 95.0)], worst={1: 90.0})
    exam = ls.prepare({"asx": m}, [a])
    assert _names(exam) == ["B", "C", "D"] and _names(exam, year=True) == ["D", "E", "G"]

    # what 1 put in at the open of session 9 is worth
    own_jan, own_end = 1.10, 0.5 * 1.12 + 0.5 * 0.95                      # 1.035: +3.5%
    b_c_d = {"jan": (102 / 100 + 51 / 50 + 190 / 200) / 3,               # at January's last close
             "open": (104 / 100 + 52 / 50 + 196 / 200) / 3,              # at the open the first half was sold at
             "close": (106 / 100 + 55 / 50 + 170 / 200) / 3}             # at the close of the day the stop was hit
    assert b_c_d == pytest.approx({"jan": 0.9966666667, "open": 1.02, "close": 1.0033333333})
    alike_end = 0.5 * b_c_d["open"] + 0.5 * b_c_d["close"]                # +1.1667%
    lead_jan = (own_jan - 1) - (b_c_d["jan"] - 1)                         # +10.3333%
    lead_feb = (own_end - own_jan) - (alike_end - b_c_d["jan"])           # -6.5% against +1.5%: -8%
    assert (lead_jan, lead_feb) == pytest.approx((0.1033333333, -0.08))

    answer = ls.mark(exam)
    cell = _cell(answer, "momentum")
    assert answer["months"] == ["2021-01", "2021-02"] and answer["late_from"] == 1
    assert cell["months"]["lead"] == pytest.approx([lead_jan, lead_feb], abs=1e-12)
    lead = cell["lead"]
    # two months: the error of their sum is the gap between them
    assert (lead["early"], lead["late"], lead["per_trade"], lead["error"]) == pytest.approx(
        (lead_jan, lead_feb, 0.0233333333, 0.1833333333))
    assert (lead["t"], lead["low"], lead["high"]) == pytest.approx((0.1272727273, -0.3433333333, 0.39))
    assert cell["smallest_seen"] == pytest.approx((cell["bar"] + 0.84) * 0.1833333333)
    assert cell["verdict"] == "NOT SHOWN" and cell["checks"] == {
        "beats_luck": False, "both_halves": False, "beats_the_fund": False, "same_past_year": True,
        "same_jumpiness": False, "no_wrong_prices": False}
    assert cell["months_held"] == 2, "bought in January and sold in February"

    # check 5: B, C and D on the money that was in A each morning. They closed at 1.0066667, 0.9966667, 0.9966667 and
    # 1.0033333, and opened session 11 at 1.02; A was worth 1, 1.04, 1.10 and 1.08 those mornings
    by_january = 1 * 0.0066667 + 1.04 * (0.9966667 / 1.0066667 - 1)       # -0.36645%
    first_half = by_january + 1.10 * (1.02 / 0.9966667 - 1)               # sold at the open of session 11: +2.20880%
    other_half = by_january + 1.10 * 0 + 1.08 * (1.0033333 / 0.9966667 - 1)      # and at the close of 12: +0.35596%
    # A share in place p swings by 1 + (p + 1) / 200 and back, so its usual move is in proportion to that less one over
    # it: A 1.03 - 1 / 1.03 = 0.0591262; B, C and D 0.0493902, 0.0688164 and 0.0784615, 0.0655560 on average. A moves
    # 0.901919 times as much, so that much of each dollar is set against it: 3.5% - 0.901919 x 1.28238%
    assert cell["scaled"]["per_trade"] == pytest.approx(0.035 - 0.901919 * (first_half + other_half) / 2, abs=1e-7)
    assert cell["scaled"]["per_trade"] == pytest.approx(0.0234339, abs=1e-7)
    assert cell["months"]["scaled"] == pytest.approx([0.1033051, -0.0798711], abs=1e-7)
    # check 6: no wrong price was held, so the figures it reads are the same ones
    assert cell["clean"] == {"left_out": 0, "trades": 1, **{k: cell[k] for k in ("lead", "fund", "year", "scaled")}}

    # check 4: D, E and G, of which E and G stood still
    d_e_g = {"jan": (0.95 + 2) / 3, "open": (0.98 + 2) / 3, "close": (0.85 + 2) / 3}
    assert cell["months"]["year"] == pytest.approx([
        own_jan - d_e_g["jan"],
        own_end - own_jan - (0.5 * d_e_g["open"] + 0.5 * d_e_g["close"] - d_e_g["jan"])], abs=1e-12)
    assert cell["year"]["per_trade"] == pytest.approx(0.0633333333) and cell["year_trades"] == 1

    # the fund: +1% by January's end, sold at 408 and 396 against 400 paid; the trade pays its fees, the fund none.
    # A fee: 5 bps slippage of the fill, plus A$6 on A$2,500 = 24 bps, which beats a 2 bps commission every time
    buy = 0.0005 + 0.0024
    sales = 0.0005 * 0.56 + 0.0024 + 0.0005 * 0.475 + 0.0024
    assert cell["months"]["fund"] == pytest.approx(
        [0.10 - buy - 0.01, (own_end - own_jan) - sales - (0.5 * 1.02 + 0.5 * 0.99 - 1.01)], abs=1e-12)
    assert cell["fund"]["per_trade"] == pytest.approx(0.0217825)
    fund_fees = buy + 0.0005 * 0.51 + 0.0024 + 0.0005 * 0.495 + 0.0024
    assert cell["fund_pays"]["per_trade"] == pytest.approx(0.0217825 + fund_fees)
    # the stop at the day's low: 90 instead of 95 on the second half
    assert cell["worst"]["per_trade"] == pytest.approx(0.0233333333 - 0.025)
    assert cell["worst_fund"]["per_trade"] == pytest.approx(0.0217825 - 0.025 + 0.0005 * 0.0125 * 2)

    # how long, how much money: sessions 9 and 10 with all of it, 11 and 12 with half; five sessions in the test,
    # 28 January to 3 February, seven days
    money = cell["money"]
    assert (money["days_held"], money["at_once"], money["dollars"]) == pytest.approx((4, 4 / 5, 2500 * 3 / 5))
    a_year = 365.25 / 7
    made = {"own": 0.035 - buy - sales, "alike": alike_end - 1 - buy - sales, "fund": 0.005}
    assert money["a_year"] == pytest.approx({k: 2500 * x * a_year for k, x in made.items()})
    assert money["a_year_share"] == pytest.approx({k: x * a_year * 5 / 3 for k, x in made.items()})

    # timing: the fund's 0.5% on this money, less what its average night and its average session would have made of it
    night = (400 / 396 - 1 + 0 + 408 / 404 - 1 + 0 + 0) / 5
    session = (402 / 400 - 1 + 404 / 402 - 1 + 400 / 408 - 1 + 396 / 400 - 1 + 0) / 5
    through_10 = night * 402 / 400 + session * (1 + 402 / 400)            # one night and two sessions, all of it
    then_half = night * 404 / 400 / 2                                     # the night the first half was sold after ...
    other_half = (night * (404 / 400 + 1) + session * (408 / 400 + 1)) / 2     # ... the other half two of each
    assert cell["timing"]["per_trade"] == pytest.approx(0.005 - through_10 - then_half - other_half, abs=1e-12)
    assert cell["timing"]["early"] == pytest.approx(0.01 - through_10, abs=1e-12)

    # how alike: the swings of A and of B, C and D on the day of the signal, and the dollars, averaged by size
    swing = lambda place: np.std([x for x in (1 + (place + 1) / 200, 1 / (1 + (place + 1) / 200)) * 2], ddof=1)
    like = cell["likeness"]
    assert like["jumpy"] == pytest.approx([swing(5), np.mean([swing(4), swing(6), swing(7)]),
                                           np.mean([swing(7), swing(3), swing(8)])])
    assert like["dollars"] == pytest.approx([6e6, (7 * 5 * 8) ** (1 / 3) * 1e6, (8 * 3 * 4) ** (1 / 3) * 1e6])
    assert like["year"] == pytest.approx([0, (0.12 - 0.10 + 0.02) / 3, (0.02 - 0.02 + 0.04) / 3])

    # one trade bought in 2021, and nothing is left once the best trade is taken away
    assert cell["by_year"] == [pytest.approx({
        "year": 2021, "trades": 1, "lead": 0.0233333333, "fund": 0.0217825, "lead_booked": 0.0233333333,
        "fund_booked": 0.0217825})]
    assert cell["without_best"]["per_trade"] is None and [t["sym"] for t in cell["without_best"]["best"]] == ["A"]
    # both places are the same place when only one market came; nobody else traded
    assert _cell(answer, "momentum", "both")["lead"] == lead
    assert _cell(answer, "ignition")["trades"] == 0 and _cell(answer, "ignition")["verdict"] == "TOO FEW"


def test_in_a_market_that_only_rises_holding_the_winners_is_no_lead_in_check_5(monkeypatch):
    """Every share gains 0.2% a day, give or take 3%, and nobody picks. A trade is held for 100 sessions unless it falls
    10% first, so the ones still held have risen: more money at work in the same rise. Check 1 takes that for a lead of
    more than 1% a trade (1.3% over 40 such markets, error 0.1); in check 5 the similar shares have the same money at
    work, and nothing is left (0.04%)."""
    _dates(monkeypatch, "2021-01-01", "2022-01-01")
    day, f, leads = _days("2020-01-06", 1000), np.full(1000, 100.0), []
    for seed in range(6):
        c = 10 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.002 - 0.00045, 0.03, (1000, 60)), axis=0))
        o = np.vstack([c[:1], c[:-1]])
        shares = [Bars(f"S{j:02d}", "asx", day, *(x[:, j] for x in (o, np.maximum(o, c), np.minimum(o, c), c)),
                       np.full(1000, 1e6)) for j in range(60)]
        trades = []
        for b in shares:
            i = 260
            while i < 890:
                fell = np.flatnonzero(b.c[i + 1:i + 101] < 0.9 * b.o[i + 1])
                last = i + 1 + (int(fell[0]) if len(fell) else 99)
                trades.append(_trade(b, i, [(last, "close", 1.0)]))
                i = last + 1
        m = ls.build("asx", shares, Bars("FUND", "asx", day, f, f, f, f, f), day, _any_time)
        table = {k: np.array(x) for k, x in ls.per_trade(ls.prepare({"asx": m}, trades)).items() if k != "who"}
        on_its_money = table["alike_scaled"] * table["alike_jumpy"] / table["jumpy"]
        leads.append([(table["own"] - x).mean() for x in (table["alike"], on_its_money)])
    check_1, check_5 = np.mean(leads, axis=0)
    assert check_1 > 0.01 and abs(check_5) < 0.004, leads


def test_a_share_that_moves_more_than_its_similar_shares_has_more_money_set_against_it(monkeypatch):
    """D is nearest to A and I (8 away each), then to B and C (10 each; B is the first ticker). It fell 15%, they
    fell 9%, stood still and rose 6%: 1% down on average. Check 5's jumpiness is the one of the day of the signal:
    these four go their own ways from the next day on."""
    shares, fund, day = _hand(monkeypatch)
    m = ls.build("asx", shares, fund, day, _any_time)
    exam = ls.prepare({"asx": m}, [_trade(shares[3], 8, [(12, "close", 1.0)])])
    assert _names(exam) == ["A", "B", "I"]
    cell = _cell(ls.mark(exam), "momentum")
    # D's usual move is in proportion to 1.04 - 1 / 1.04 = 0.0784615, theirs to 0.0591262, 0.0493902 and 1.05 - 1 / 1.05
    # = 0.0976190, on average 0.0687118: 1.141893 times. By the end of January D was down 5% and they were up 4%
    assert cell["lead"]["per_trade"] == pytest.approx(-0.14)
    # their closes 1.0166667, 1.04, 1.0366667 and 0.99, on the 1, 1.01, 0.95 and 0.90 that D was worth those mornings
    january = 1 * 0.0166667 + 1.01 * (1.04 / 1.0166667 - 1)               # +3.98470%
    february = 0.95 * (1.0366667 / 1.04 - 1) + 0.90 * (0.99 / 1.0366667 - 1)     # -4.35593%
    assert (january, february) == pytest.approx((0.0398470, -0.0435593), abs=1e-7)
    assert cell["months"]["scaled"] == pytest.approx([-0.05 - 1.141893 * january, -0.10 - 1.141893 * february], abs=1e-7)
    assert cell["scaled"]["per_trade"] == pytest.approx(-0.1457609, abs=1e-7)


def test_the_months_a_contestant_held_something_in(monkeypatch):
    """From the month of the buy to the month of the last sale, each month once, also when nothing moved in it."""
    shares, fund, day = _hand(monkeypatch)
    m = ls.build("asx", shares, fund, day, _any_time)
    january, both = _trade(shares[0], 8, [(10, "close", 1.0)]), _trade(shares[1], 8, [(9, "open", 0.5), (11, "open", 0.5)])
    february = _trade(shares[2], 10, [(12, "close", 1.0)])
    still = _trade(shares[4], 8, [(11, "open", 1.0)])                     # E never moved
    for trades, held in (([january], 1), ([february], 1), ([january, february], 2), ([both], 2), ([still], 2),
                         ([january, both, february, still], 2), ([], 0)):
        cell = _cell(ls.mark(ls.prepare({"asx": m}, trades)), "momentum")
        assert (cell["months_held"], cell["verdict"] == "TOO FEW") == (held, held < 2)


def test_a_trade_sold_at_a_close_or_still_open_and_the_commission_when_it_is_the_larger(monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    monkeypatch.setitem(config.VIVEK_COMMISSION_BPS, "asx", 50.0)         # 0.5% of the fill beats A$6 on A$2,500
    m = ls.build("asx", shares, fund, day, _any_time)
    trade = _trade(shares[0], 8, [(12, "close", 1.0)], who="ignition")
    cell = _cell(ls.mark(ls.prepare({"asx": m}, [trade])), "ignition")
    close_12 = (106 / 100 + 55 / 50 + 170 / 200) / 3
    assert cell["lead"]["per_trade"] == pytest.approx(0.91 - close_12)
    assert cell["lead"]["early"] == pytest.approx(0.1033333333)           # January does not know how it was sold
    assert cell["fund"]["per_trade"] == pytest.approx((0.91 - 1) - 0.0055 * (1 + 0.91) - (396 / 400 - 1))
    assert cell["worst"] == cell["lead"], "nothing was stopped"
    # and one that was over before the month was: the whole of it is January's
    trade = _trade(shares[0], 8, [(10, "close", 1.0)], who="ignition")
    cell = _cell(ls.mark(ls.prepare({"asx": m}, [trade])), "ignition")
    assert cell["months"]["lead"] == pytest.approx([0.1033333333, 0])
    assert cell["months"]["fund"] == pytest.approx([0.10 - 0.0055 * (1 + 1.10) - 0.01, 0])


def test_a_sale_inside_the_day_of_the_buy_is_measured_from_the_price_paid(monkeypatch):
    """Stopped out the same day: the share had opened away from its close before, and that gap is nobody's."""
    shares, fund, day = _hand(monkeypatch)
    a = shares[0]
    assert a.o[11] != a.c[10]
    a.l[11] = 100.0
    m = ls.build("asx", shares, fund, day, _any_time)
    sheet = ls.prepare({"asx": m}, [_trade(a, 10, [(11, "in", 1.0, 104.0)], worst={0: 100.0})]).sheets["asx"]
    assert sheet.worth.tolist() == pytest.approx([104.0 / a.o[11]])
    assert sheet.worst.tolist() == pytest.approx([100.0 / a.o[11]])


# ── who a trade is compared with ─────────────────────────────────────────────

def _slow_choice(m: ls.Market, shares: list, t: dict, year: bool = False) -> list[str]:
    """The similar shares of one trade in pandas, one share at a time, from the pass mark's own words."""
    rows, sig, buy = [], t["sig"], t["day"]
    late = np.searchsorted(m.sessions, sig) >= 252
    for b in shares:
        i = int(np.searchsorted(b.day, sig, side="right"))
        day, c = b.day[:i], b.c[:i]
        move = pd.Series(c, index=day).pct_change().reindex(m.sessions[m.sessions <= sig]).iloc[-250:]
        then = np.flatnonzero(b.day <= m.sessions[max(np.searchsorted(m.sessions, sig) - 252, 0)])
        rows.append({"sym": b.ticker, "jumpy": move.std() if move.count() >= 200 else np.nan,
                     "dollars": (c * b.v[:i])[-20:].mean() if i else np.nan,
                     "year": c[-1] / c[then[-1]] - 1 if len(then) and i and late else np.nan,
                     "ok": i >= 250 and day[-1] == sig and b.v[i - 1] > 0 and buy in b.day
                     and b.v[b.day == buy][0] > 0})
    f = pd.DataFrame(rows).set_index("sym").sort_index()
    by = ["jumpy", "dollars", "year"] if year else ["jumpy", "dollars"]
    f = f[f["ok"] & f[by].notna().all(axis=1)]
    place = (f[by].rank() - 1) / (len(f) - 1)
    far = (((place - place.loc[t["sym"]]) ** 2).sum(axis=1) ** 0.5).drop(t["sym"]).round(12)
    return sorted(far.sort_values(kind="stable").index[: min(20, len(far) // 3)])


@pytest.fixture(scope="module")
def three_years():
    """90 shares over 1,000 sessions, some of them young, halted or thin; the test starts in the second year."""
    with pytest.MonkeyPatch.context() as mp:
        _dates(mp, "2024-07-01", "2025-07-01")
        shares, fund, days = _made_up(90, 1000, 11)
        rng = np.random.default_rng(4)
        for b in shares[::9]:                                             # some have days without a bar at all
            gone = np.sort(rng.choice(np.arange(5, len(b.day) - 5), 40, replace=False))
            for k in ("day", "o", "h", "l", "c", "v"):
                setattr(b, k, np.delete(getattr(b, k), gone))
        m = ls.build("asx", shares, fund, days, _old_enough)
        trades = _random_trades(m, shares, 250, rng, hold=(0, 130))
    return shares, fund, days, m, trades                                  # the dates are back: ask for ``dates`` too


@pytest.fixture()
def dates(monkeypatch):
    _dates(monkeypatch, "2024-07-01", "2025-07-01")


def test_the_similar_shares_are_the_nearest_ones_and_the_choice_can_be_made_another_way(three_years, dates):
    shares, fund, days, m, trades = three_years
    few, seen = shares[:50], set()                                        # a third of these is under twenty
    for shares, m in ((shares, m), (few, ls.build("asx", few, fund, days, _old_enough))):
        names = {b.ticker for b in shares}
        exam = ls.prepare({"asx": m}, [t for t in trades if t["sym"] in names])
        s = exam.sheets["asx"]
        for i in range(0, len(s.trades), 4):
            t = s.trades[i]
            assert sorted(_names(exam, i)) == _slow_choice(m, shares, t), t
            assert sorted(_names(exam, i, year=True)) == _slow_choice(m, shares, t, year=True), t
            assert t["sym"] not in _names(exam, i) and t["sym"] not in _names(exam, i, year=True)
            seen.add(int(s.alike.n[i]))
    assert 10 <= min(seen) < 17 and max(seen) == 20, "a third of the names, never more than twenty"


def test_nothing_after_the_buy_is_known_when_the_similar_shares_are_picked(three_years, dates):
    shares, fund, days, m, trades = three_years
    t = min(trades, key=lambda t: abs(t["sig"] - int(days[700])))
    d = int(np.searchsorted(days, t["sig"]))
    later = []
    for k, b in enumerate(shares):                                        # another future for every share
        after = b.day > days[d + 1]
        c = np.where(after, b.c * (1 + 0.3 * (k % 5)), b.c)
        later.append(replace(b, o=np.where(after, c, b.o), c=c, v=np.where(after, b.v * (1 + k % 7), b.v)))
    b = next(b for b in shares if b.ticker == t["sym"])                   # sold the day it was bought
    t = _trade(b, int(np.searchsorted(b.day, t["sig"])), [(int(np.searchsorted(b.day, t["day"])), "close", 1.0)])
    names = _names(ls.prepare({"asx": m}, [t]))
    assert len(names) >= 10
    assert _names(ls.prepare({"asx": ls.build("asx", later, fund, days, _old_enough)}, [t])) == names


def test_a_trade_that_is_over_is_marked_the_same_whatever_comes_after(three_years, dates):
    shares, fund, days, m, trades = three_years
    cut = 640
    over = [t for t in trades if t["legs"][-1][0] <= days[cut]]
    known = [_only(b, b.day <= days[cut]) for b in shares]
    then = ls.build("asx", known, _only(fund, fund.day <= days[cut]), days[: cut + 1], _old_enough)
    now, back_then = (ls.per_trade(ls.prepare({"asx": x}, over)) for x in (m, then))
    for what in ("sym", "own", "alike", "fund", "fees", "worst", "year_lead", "similar"):
        assert back_then[what] == now[what], what
    assert len(now["own"]) > 30 and set(now["similar"]) != {0}


def test_the_order_shares_and_trades_come_in_changes_nothing(three_years, dates, monkeypatch):
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 300)
    shares, fund, days, m, trades = three_years
    a = ls.prepare({"asx": m}, trades)
    b = ls.prepare({"asx": ls.build("asx", shares[::-1], fund, days, _old_enough)}, trades[::-1])
    assert json.dumps(ls.mark(a)) == json.dumps(ls.mark(b))
    assert ls.blind_run(a, 3) == ls.blind_run(b, 3)


def test_equal_shares_share_their_place_and_ties_go_to_the_first_ticker():
    assert ls._places(np.array([3.0, 1.0, 3.0, 7.0])).tolist() == [3, 0, 3, 6]     # twice 1.5, 0, 1.5 and 3
    # five shares that differ in dollars only; the middle one's two neighbours each side are equally far
    table = np.array([[1.0] * 7, [1.0] * 7])
    m = ls.Market.__new__(ls.Market)
    m.key, m.tickers, m._lists = "asx", list("abcdefg"), {}
    m.jumpy, m.dollars, m.year = table, np.array([[1.0, 2, 3, 4, 5, 6, 7]] * 2), table
    m.could_buy, m.wrong, m.traded = {"judged": table > 0}, table < 0, table > 0
    m.wrong_open = table < 0
    m.Ko = np.ones((3, 8))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "LENS_TRIAL_ALIKE_MIN", 1)
        mp.setattr(config, "LENS_TRIAL_ALIKE_MAX_SHARE", 0.5)             # three of the six others
        got = ls._similar(m, np.zeros(1, dtype=int), np.zeros(1, dtype=int), np.array([3]))
        assert got.names[0][:3].tolist() == [1, 2, 4], "c and e are nearest, then b before f"
        # one that is not on the list itself is put in where it belongs: d between c and e, so the same three
        m.wrong, m._lists = m.wrong.copy(), {}
        m.wrong[0, 3] = True
        got = ls._similar(m, np.zeros(1, dtype=int), np.zeros(1, dtype=int), np.array([3]))
        assert got.names[0][:3].tolist() == [1, 2, 4] and got.n.tolist() == [3]


def test_twenty_never_more_than_a_third_and_under_ten_is_none():
    assert [ls._how_many(n) for n in (0, 29, 30, 32, 33, 59, 60, 61, 1700)] == [0, 0, 10, 10, 11, 19, 20, 20, 20]


def test_a_trade_with_too_few_to_compare_is_left_out_of_everything_and_counted(monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    trades = [_trade(shares[0], 8, [(12, "close", 1.0)])]
    monkeypatch.setattr(config, "LENS_TRIAL_ALIKE_MIN", 4)                # there are three
    exam = ls.prepare({"asx": ls.build("asx", shares, fund, day, _any_time)}, trades)
    answer = ls.mark(exam)
    assert answer["left_out"] == [{"who": "momentum", "row": "judged", "mk": "asx", "sym": "A", "bought": "2021-01-28",
                                   "why": "too few similar shares"}]
    cell = _cell(answer, "momentum")
    assert cell["trades"] == 0 and cell["lead"]["per_trade"] is None and cell["months"]["fund"] == [0, 0]
    # a share whose own jumpiness cannot be told is no better off
    monkeypatch.setattr(config, "LENS_TRIAL_ALIKE_MIN", 3)
    shares[0] = replace(shares[0], **{k: np.delete(getattr(shares[0], k), 6) for k in ("day", "o", "h", "l", "c", "v")})
    m = ls.build("asx", shares, fund, day, _any_time)
    assert np.isnan(m.jumpy[8, 0]) and not np.isnan(m.jumpy[8, 1])
    left = ls.prepare({"asx": m}, [_trade(shares[0], 7, [(11, "close", 1.0)])]).left_out
    assert [x["why"] for x in left] == ["too little history to rank it"]


def test_a_trade_with_no_past_year_yet_is_marked_but_has_no_say_in_check_4(monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    shares[0] = _only(shares[0], day > day[0])                            # A is a session short of a year
    m = ls.build("asx", shares, fund, day, _any_time)
    young, older = _trade(shares[0], 7, [(11, "close", 1.0)]), _trade(shares[1], 8, [(12, "close", 1.0)])
    cell = _cell(ls.mark(ls.prepare({"asx": m}, [young])), "momentum")
    assert cell["trades"] == 1 and cell["lead"]["per_trade"] == pytest.approx(0.91 - (1.06 + 1.10 + 0.85) / 3)
    assert cell["year_trades"] == 0 and cell["months"]["year"] == [0, 0] and cell["year"]["per_trade"] is None
    assert cell["checks"]["same_past_year"] is False
    # beside one that has a past year, check 4 is that one's alone
    alone = _cell(ls.mark(ls.prepare({"asx": m}, [older])), "momentum")
    both = _cell(ls.mark(ls.prepare({"asx": m}, [young, older])), "momentum")
    assert (both["trades"], both["year_trades"], both["year"]) == (2, 1, alone["year"])
    assert (both["clean"]["trades"], both["clean"]["year"]) == (2, alone["year"]), "check 6 divides by the same one"


def test_a_share_with_days_missing_has_a_past_year_once_it_has_252_prices_before_the_signal(monkeypatch):
    """A year is 8 sessions here. A was listed 8 sessions before session 8 but has no price on session 3, so there
    it has 7 prices before the signal: no past year yet. A session later it has 8."""
    shares, fund, day = _hand(monkeypatch)
    shares[0] = _only(shares[0], day != day[3])
    year = ls.build("asx", shares, fund, day, _any_time).year
    assert np.isnan(year[8, 0]) and np.isfinite(year[9, 0]) and np.isfinite(year[8, 1])


def test_the_shares_offered_are_the_ones_that_row_could_buy_and_that_trade_the_next_day(monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    not_b = lambda b: np.full(len(b.day), b.ticker != "B")
    a = lambda **kw: _trade(shares[0], 8, [(12, "close", 1.0)], **kw)
    m = ls.build("asx", shares, fund, day, {"judged": not_b, "own_floors": _any_time})
    exam = ls.prepare({"asx": m}, [a(), a(who="ignition", row="own_floors"), a(who="phasemap", row="watch")])
    chosen = {(t["who"], t["row"]): _names(exam, i) for i, t in enumerate(exam.sheets["asx"].trades)}
    assert chosen["ignition", "own_floors"] == ["B", "C", "D"]
    assert "B" not in chosen["momentum", "judged"] and chosen["phasemap", "watch"] == chosen["momentum", "judged"]
    # C does not trade on the day of the buy, so nobody could have bought it at that open
    shares[2].v[9] = 0
    assert "C" not in _names(ls.prepare({"asx": ls.build("asx", shares, fund, day, _any_time)}, [a()]))
    # the printed rows are marked the same way and get no verdict
    answer = ls.mark(exam)
    own = _cell(answer, "ignition", part="printed")
    assert own["row"] == "own_floors" and own["trades"] == 1 and "verdict" not in own and "bar" not in own
    assert [(c["who"], c["row"]) for c in answer["printed"][::2]] == [
        ("phasemap", "watch"), ("momentum", "rule_b"), ("ignition", "own_floors")]
    assert len(answer["cells"]) == 8 and {c["row"] for c in answer["cells"]} == {"judged"}


# ── every day of every trade ─────────────────────────────────────────────────

def _worths(b: Bars, sessions: np.ndarray) -> dict:
    """{day: (worth at the open, at the close, the worth at the bar before, that bar's close)}, bar by bar."""
    back = lambda x: min(max(x, 1 / LIMIT), LIMIT)
    bar, k, last = {}, None, None
    for i, day in enumerate(b.day.tolist()):
        ko, kc = (b.o[i], b.c[i]) if k is None else (k * back(b.o[i] / last), k * back(b.c[i] / last))
        bar[day] = (ko, kc, k, last)
        k, last = kc, b.c[i]
    out, k = {}, None
    for day in sessions.tolist():
        out[day] = bar.get(day, (k, k, None, None))
        k = out[day][1]
    return out


def _walk(t: dict, names: list[str], W: dict) -> tuple[dict, dict]:
    """One trade a day at a time: ({day: its gain}, {day: its similar shares' gain}), 1 = the money put in."""
    own, base = W[t["sym"]], W[t["sym"]][t["day"]][0]
    left, bank, bank_a, before, before_a, gain, gain_a = 1.0, 0.0, 0.0, 1.0, 1.0, {}, {}
    part_of = lambda day, at: sum(W[n][day][at] / W[n][t["day"]][0] for n in names) / len(names)
    for day in [x for x in own if t["day"] <= x <= t["legs"][-1][0]]:
        for _d, kind, price, part, _why in [leg for leg in t["legs"] if leg[0] == day]:
            ko, kc, k, last = own[day]
            if kind == "in":
                move = price / t["px"] if day == t["day"] else price / last
                move = min(max(move, 1 / LIMIT), LIMIT)
                worth = move if day == t["day"] else k * move / base
            else:
                worth = (ko if kind == "open" else kc) / base
            bank, bank_a = bank + part * worth, bank_a + part * part_of(day, 0 if kind == "open" else 1)
            left -= part
        now, now_a = bank + left * own[day][1] / base, bank_a + left * part_of(day, 1)
        gain[day], gain_a[day], before, before_a = now - before, now_a - before_a, now, now_a
    return gain, gain_a


def _on_its_money(t: dict, names: list[str], W: dict) -> dict:
    """{day: what its similar shares made on the money that was in the trade that morning}, a day at a time."""
    own, base = W[t["sym"]], W[t["sym"]][t["day"]][0]
    left, mine, theirs, gain = 1.0, 1.0, 1.0, {}
    part_of = lambda day, at: sum(W[n][day][at] / W[n][t["day"]][0] for n in names) / len(names)
    for day in [x for x in own if t["day"] <= x <= t["legs"][-1][0]]:
        gain[day] = 0.0
        for _d, kind, _price, part, _why in [leg for leg in t["legs"] if leg[0] == day]:
            gain[day] += part * mine * (part_of(day, 0 if kind == "open" else 1) / theirs - 1)
            left -= part
        gain[day] += left * mine * (part_of(day, 1) / theirs - 1)
        mine, theirs = own[day][1] / base, part_of(day, 1)
    return gain


def test_a_price_from_a_day_the_market_was_shut_is_part_of_the_next_move(three_years):
    """The pass mark, change 11: it fills nothing, but it stays one of the share's prices."""
    shares, fund, days, m, _t = three_years
    b, j = shares[3], m.tickers.index(shares[3].ticker)
    i = next(i for i in range(500, 520) if b.day[i + 1] == b.day[i] + 3)                  # a Friday
    extra = lambda x, v: np.insert(x, i + 1, v)
    shut = replace(b, day=extra(b.day, b.day[i] + 1), v=extra(b.v, 0.0), **{k: extra(getattr(b, k), b.c[i] * 1.5) for k in "ohlc"})
    without = lambda x, day: replace(x, **{k: getattr(x, k)[x.day != day] for k in ("day", "o", "h", "l", "c", "v")})
    jumpy = lambda x: ls.build("asx", [x if y is b else y for y in shares], fund, days, _old_enough).jumpy[:, j]
    at = int(np.searchsorted(m.sessions, b.day[i]))
    assert np.allclose(jumpy(shut), m.jumpy[:, j], rtol=1e-9, equal_nan=True), "up and back over one weekend is one move"
    # without a bar on the Monday the way back is Tuesday's move, not lost
    monday = int(b.day[i + 1])
    a, z = jumpy(without(shut, monday)), jumpy(without(b, monday))
    assert np.allclose(a, z, rtol=1e-9, equal_nan=True) and np.isfinite(a[at + 2])


def test_the_days_of_a_trade_add_up_to_its_result_and_to_the_months(three_years, dates):
    shares, fund, days, _m, _t = three_years
    shares = [replace(b, o=b.o.copy(), h=b.h.copy(), l=b.l.copy(), c=b.c.copy()) for b in shares]
    odd = shares[3], shares[4]
    odd[0].c[700] *= 20                                                   # one bad close and back
    for x in (odd[1].o, odd[1].h, odd[1].l, odd[1].c):
        x[640:] *= 100                                                    # a split nobody adjusted for
    m = ls.build("asx", shares, fund, days, _old_enough)
    trades = _random_trades(m, shares, 220, np.random.default_rng(8), hold=(0, 130))
    trades = [t for t in trades if t["sym"] not in (odd[0].ticker, odd[1].ticker)]
    trades += [_trade(odd[0], 690, [(695, "open", 0.4), (702, "open", 0.3), (720, "close", 0.3)]),
               _trade(odd[0], 698, [(700, "close", 1.0)], who="phasemap"),
               _trade(odd[1], 600, [(639, "close", 0.25), (641, "open", 0.25), (642, "in", 0.5, odd[1].c[642])])]
    exam = ls.prepare({"asx": m}, trades)
    s, (months, total) = exam.sheets["asx"], ls._booked(exam, "asx")
    W = {b.ticker: _worths(b, days) for b in (*shares, fund)}
    booked = {side: np.zeros((len(ls.GROUPS), exam.n_months)) for side in ("own", "alike", "fund", "alike_scaled")}
    straight = 0
    for i, t in enumerate(s.trades):
        walked = dict(zip(("own", "alike"), _walk(t, _names(exam, i), W)))
        walked["fund"] = _walk(t, [fund.ticker], W)[1]                    # the fund is bought and sold as they are
        move = total["jumpy"][i] / total["alike_jumpy"][i]                # check 5: as jumpy, and as much money
        walked["alike_scaled"] = {day: move * x for day, x in _on_its_money(t, _names(exam, i), W).items()}
        for side, gains in walked.items():
            assert sum(gains.values()) == pytest.approx(total[side][i], abs=1e-12), (side, t)
            for day, x in gains.items():
                on = dt.date(1970, 1, 1) + dt.timedelta(days=day)
                booked[side][s.group[i], (on.year - 2024) * 12 + on.month - 7] += x
        if t["sym"] not in (odd[0].ticker, odd[1].ticker):                # no wrong price: exactly price over price
            straight_up = sum(part * (p / t["px"] - 1) for _d, _k, p, part, _w in t["legs"])
            assert total["own"][i] == pytest.approx(straight_up, abs=1e-12)
            straight += 1
    for side in booked:
        assert booked[side] == pytest.approx(months[side], abs=1e-11), side
    assert straight > 140 and s.ends[0].size > 150, "trades that were held over month ends"
    assert (np.abs(booked["own"]) > 0).any(axis=0).sum() > 24


# ── wrong prices ─────────────────────────────────────────────────────────────

@pytest.fixture()
def odd(monkeypatch):
    """40 quiet shares over 820 sessions. On session 400 S10 closes at 20 times its price for one day, and S20 is
    multiplied by 100 for good, as when a split is missed. (the market, its shares, its days)"""
    _dates(monkeypatch, "2022-03-01", "2023-01-01")
    day, rng, shares = _days("2021-01-04", 820), np.random.default_rng(5), []
    for j in range(40):
        c = 20 * np.exp(np.cumsum(rng.normal(0, 0.004 + 0.0005 * j, 820)))
        o = np.r_[c[0], c[:-1]]
        shares.append(Bars(f"S{j:02d}", "asx", day, o, np.maximum(o, c), np.minimum(o, c), c,
                           np.full(820, 1e6 * (1 + (7 * j) % 40))))
    shares[10].c[400] *= 20
    for x in (shares[20].o, shares[20].h, shares[20].l, shares[20].c):
        x[400:] *= 100
    f = np.full(820, 100.0)
    return ls.build("asx", shares, Bars("FUND", "asx", day, f, f, f, f, f), day, _any_time), shares, day


def test_a_wrong_price_is_counted_as_four_times(odd):
    m, shares, _day = odd
    spike, split = shares[10].c, shares[20].c
    assert spike[400] / spike[399] > 19 and spike[401] / spike[400] < 0.06 and split[400] / split[399] > 99
    # up four times and down four times: back exactly where it was, and from there on its own moves
    assert (m.K[400, 10] / m.K[399, 10], m.K[401, 10] / m.K[399, 10]) == pytest.approx((4, 1))
    assert m.K[401:, 10] / m.K[401, 10] == pytest.approx(spike[401:] / spike[401], abs=1e-12)
    # four times once, at the open already, and from there on its own moves
    assert (m.Ko[400, 20] / m.K[399, 20], m.K[400, 20] / m.K[399, 20]) == pytest.approx((4, 4))
    assert m.K[400:, 20] / m.K[400, 20] == pytest.approx(split[400:] / split[400], abs=1e-12)
    # nobody else is touched, and a move of just under four times is a move
    assert m.K[:, 11] == pytest.approx(shares[11].c, abs=1e-12) and not m.wrong[:, 11].any()
    just_under = np.array([1.0, 3.99, 1.0])
    assert ls._walk(just_under, just_under)[0].tolist() == pytest.approx([1, 3.99, 1])
    assert not ls._times(just_under, just_under).any()


def test_a_share_with_a_wrong_price_is_nobodys_similar_share_for_250_sessions(odd):
    m, shares, day = odd
    assert np.flatnonzero(m.wrong[:, 20]).tolist() == list(range(400, 650))
    assert np.flatnonzero(m.wrong[:, 10]).tolist() == list(range(400, 651)), "there on one day and back on the next"
    assert not np.delete(m.wrong, [10, 20], axis=1).any()
    # S9 to S21 are its neighbours on other days; a wrong price makes it look like the jumpiest of all, near S38 and S39
    trades = [_trade(shares[j], d, [(d + 4, "close", 1.0)])
              for d in range(302, 780, 4) for j in (9, 11, 19, 21, 38, 39)]
    exam = ls.prepare({"asx": m}, trades)
    signalled = np.array([np.searchsorted(day, t["sig"]) for t in exam.sheets["asx"].trades])
    for name, back in (("S10", 651), ("S20", 650)):
        used = signalled[[name in _names(exam, i) for i in range(len(signalled))]]
        assert (used < 400).any() and (used >= back).any(), name
        assert not ((used >= 400) & (used < back)).any(), name


def test_a_trade_in_a_share_with_a_recent_wrong_price_is_left_out_and_counted(odd):
    """S20 has one on session 400: it would pass for the jumpiest share of all until session 649."""
    m, shares, day = odd
    trades = [_trade(shares[20], d, [(d + 4, "close", 1.0)]) for d in (390, 400, 520, 649)]
    trades += [_trade(shares[21], 520, [(524, "close", 1.0)]),
               _trade(shares[20], 650, [(654, "close", 1.0)], who="ignition")]
    exam = ls.prepare({"asx": m}, trades)
    kept = [(t["sym"], int(np.searchsorted(day, t["sig"]))) for t in exam.sheets["asx"].trades]
    assert kept == [("S20", 390), ("S21", 520), ("S20", 650)]
    assert [(x["sym"], x["bought"], x["why"]) for x in exam.left_out] == [
        ("S20", ls._iso(day[d + 1]), "a recent wrong price") for d in (400, 520, 649)]


def test_a_share_that_opens_at_a_wrong_price_on_the_day_of_the_buy_is_nobodys_similar_share(odd):
    m, shares, _day = odd
    # S20 opens 100 times up on session 400; S10 opens right that day and closes wrong
    trades = [_trade(shares[j], d, [(d + 4, "close", 1.0)], who=who) for d, who in ((398, "momentum"), (399, "phasemap"))
              for j in (9, 11, 19, 21)]
    exam = ls.prepare({"asx": m}, trades)
    used = {(t["who"], t["sym"]): _names(exam, i) for i, t in enumerate(exam.sheets["asx"].trades)}
    for sym, name in (("S19", "S20"), ("S21", "S20"), ("S09", "S10"), ("S11", "S10")):
        assert name in used["momentum", sym], "the day before it still is"
        assert (name in used["phasemap", sym]) == (name == "S10"), (sym, name)


def test_a_trade_on_a_day_that_opens_at_a_wrong_price_stops_the_marking(odd):
    """The rules never make one, so one that turns up was made by other rules."""
    m, shares, _day = odd
    split, spike = shares[20], shares[10]                                 # wrong opens: S20 on 400, S10 on 401
    fine = [_trade(split, 398, [(401, "open", 0.5), (402, "close", 0.5)]),
            _trade(split, 398, [(400, "close", 1.0)]),                    # the bars could end there: marked at the last price
            _trade(spike, 398, [(400, "open", 1.0)], who="phasemap"),
            _trade(spike, 401, [(405, "close", 1.0)], who="ignition")]
    for t in fine:
        ls.prepare({"asx": m}, [t])
    for t, words in ((_trade(split, 399, [(405, "close", 1.0)]), "were bought at a wrong price"),
                     (_trade(spike, 400, [(405, "close", 1.0)]), "were bought at a wrong price"),
                     (_trade(split, 398, [(400, "open", 1.0)]), "were sold on a day that opened at a wrong price"),
                     (_trade(split, 398, [(400, "in", 1.0, split.c[400])]), "were sold on a day that opened at a wrong price"),
                     (_trade(spike, 398, [(401, "open", 1.0)]), "were sold on a day that opened at a wrong price")):
        with pytest.raises(ValueError, match=words):
            ls.prepare({"asx": m}, [t])


def test_the_plain_rule_neither_buys_nor_sells_at_a_wrong_open(monkeypatch):
    """One share held, ranked by the change from 6 to 2 sessions ago. A heads November's list, B December's and
    January's, C February's."""
    for name, value in {"STRONGEST_N": 1, "STRONGEST_FROM": 6, "STRONGEST_TO": 2, "WRONG_SESSIONS": 5}.items():
        monkeypatch.setattr(config, f"LENS_TRIAL_{name}", value)
    _dates(monkeypatch, "2020-12-01", "2021-03-01")
    day = _days("2020-11-02", 95)
    nov, dec, jan, feb = (int(np.searchsorted(day, _on(k))) for k in ("2020-11-30", "2020-12-31", "2021-01-29",
                                                                       "2021-02-26"))
    shares = {}
    for name, ats in {"A": [nov], "B": [dec, jan], "C": [feb]}.items():
        c = 10 * np.cumprod([1.2 if i + 4 in ats else 1.0 for i in range(95)])
        shares[name] = Bars(name, "asx", day, c.copy(), c.copy(), c.copy(), c, np.full(95, 1e6))
    f, B = np.full(95, 100.0), shares["B"]
    marked = lambda: {t["sym"]: (t["sig"], t["legs"][0][:2]) for t in ls.strongest_trades(
        ls.build("asx", list(shares.values()), Bars("FUND", "asx", day, f, f, f, f, f), day, _any_time))}
    line = lambda sig, sold: (int(day[sig]), [int(day[sold]), "open"])
    assert marked() == {"A": line(nov, dec + 1), "B": line(dec, feb + 1), "C": (int(day[feb]), [int(day[94]), "close"])}
    # A opens at a fifth on the day it goes, and closes right: the next open will do
    shares["A"].o[dec + 1] /= 5
    # B opens at five times its price on the day after December's list: not bought that month, but after January's
    B.o[dec + 1] *= 5
    # and on the day it goes it is wrong all day, so the next open, back again, is no price either
    for x in (B.o, B.h, B.l, B.c):
        x[feb + 1] *= 5
    got = marked()
    assert (got["A"], got["B"]) == (line(nov, dec + 2), line(jan, feb + 3))


def test_the_plain_rule_leaves_a_share_with_a_wrong_price_alone_for_250_sessions(odd, monkeypatch):
    """S20 has risen by 300% on paper, so it would head every list from the 21st session after it to the 251st."""
    monkeypatch.setattr(config, "LENS_TRIAL_STRONGEST_N", 3)
    m, _shares, day = odd
    got = [t for t in ls.strongest_trades(m) if t["sym"] == "S20"]
    held = [(np.searchsorted(day, t["sig"]), np.searchsorted(day, t["legs"][0][0])) for t in got]
    assert all(end <= 420 or start >= 650 for start, end in held), held
    month_ends = np.flatnonzero(np.diff(m.month))
    assert ((month_ends > 421) & (month_ends < 650)).sum() >= 9, "nine lists it could have headed"
    monkeypatch.setattr(config, "LENS_TRIAL_WRONG_SESSIONS", 1)           # without the rule it heads them
    m = ls.build("asx", _shares, Bars("FUND", "asx", day, *[np.full(820, 100.0)] * 5), day, _any_time)
    held = [(np.searchsorted(day, t["sig"]), np.searchsorted(day, t["legs"][0][0]))
            for t in ls.strongest_trades(m) if t["sym"] == "S20"]
    assert any(end - start > 180 for start, end in held), held


def test_both_sides_count_a_wrong_price_as_four_times_and_the_trade_is_listed(odd):
    m, shares, day = odd
    spike, split, other = shares[10], shares[20], shares[21]
    trades = [_trade(split, 390, [(410, "close", 1.0)], who="phasemap"),
              _trade(spike, 390, [(420, "close", 1.0)], who="phasemap"),
              _trade(spike, 390, [(400, "open", 1.0)], who="ignition"),   # out before that day's bad close
              _trade(other, 390, [(410, "close", 1.0)], who="momentum")]
    exam = ls.prepare({"asx": m}, trades)
    table = ls.per_trade(exam)
    made = {(w, s): x for w, s, x in zip(table["who"], table["sym"], table["own"])}
    s20 = split.c[399] / split.o[391] * 4 * split.c[410] / split.c[400]
    assert made["phasemap", "S20"] == pytest.approx(s20 - 1) and s20 < 5
    assert made["phasemap", "S10"] == pytest.approx(spike.c[399] / spike.o[391] * spike.c[420] / spike.c[401] - 1)
    assert made["ignition", "S10"] == pytest.approx(spike.o[400] / spike.o[391] - 1)

    # the other side: S20 is among S21's similar shares, and it makes the same four times there
    i = table["who"].index("momentum")
    names = _names(exam, i)
    assert "S20" in names and len(names) == 13
    each = {b.ticker: b.c[410] / b.o[391] for b in shares}
    each |= {"S20": s20, "S10": spike.c[399] / spike.o[391] * spike.c[410] / spike.c[401]}
    assert table["alike"][i] == pytest.approx(np.mean([each[n] for n in names]) - 1)

    answer = ls.mark(exam)
    listed = {(x["who"], x["sym"]): x for x in answer["wrong_prices"]}
    assert set(listed) == {("phasemap", "S20"), ("phasemap", "S10")}
    assert listed["phasemap", "S20"] == {
        "who": "phasemap", "row": "judged", "mk": "asx", "sym": "S20", "bought": ls._iso(day[391]),
        "moves": [{"day": ls._iso(day[400]), "times": pytest.approx(split.c[400] / split.c[399])}]}
    assert listed["phasemap", "S10"]["moves"] == [
        {"day": ls._iso(day[400]), "times": pytest.approx(spike.c[400] / spike.c[399])},
        {"day": ls._iso(day[401]), "times": pytest.approx(spike.c[401] / spike.c[400])}]
    assert _cell(answer, "momentum")["likeness"]["similar_wrong"] == 1, "S20 on the other side of the trade in S21"


def _rebuilt(shares, day):
    return ls.build("asx", shares, Bars("FUND", "asx", day, *[np.full(820, 100.0)] * 5), day, _any_time)


def test_a_sale_inside_a_day_is_held_back_and_listed_like_any_other_move(odd):
    """A crash to a tenth inside one day, for good: the stop on the way down is a price like any other."""
    _m, shares, day = odd
    b, before = shares[11], shares[11].c[404]
    for x in (b.o, b.h, b.l, b.c):
        x[406:] /= 10
    b.l[405], b.c[405] = b.l[405] / 10, b.c[405] / 10
    m, crash = _rebuilt(shares, day), b.c[405] / before
    assert m.wrong[405, 11] and not m.wrong_open[405, 11]
    for level, counted in ((0.2, 0.25), (0.3, 0.3)):                      # five times down is cut to four, 3.3 is not
        trade = _trade(b, 390, [(400, "open", 0.5), (405, "in", 0.5, level * before)])
        exam = ls.prepare({"asx": m}, [trade])
        made = 0.5 * b.o[400] / b.o[391] + 0.5 * counted * before / b.o[391] - 1
        assert ls.per_trade(exam)["own"] == [pytest.approx(made, abs=1e-12)]
        assert [x["moves"] for x in ls.mark(exam)["wrong_prices"]] == [
            [{"day": ls._iso(day[405]), "times": pytest.approx(crash)}]]


@pytest.mark.parametrize("side, times", [("h", 10.0), ("l", 0.1), ("h", 0.1), ("l", 10.0)])
def test_a_wrong_high_or_low_alone_is_a_wrong_price_that_moves_nothing(odd, side, times):
    _m, shares, day = odd
    b = shares[11]
    fair = _rebuilt(shares, day)
    getattr(b, side)[405] = times * b.c[404]
    m = _rebuilt(shares, day)
    assert np.flatnonzero(m.wrong[:, 11]).tolist() == list(range(405, 655)), "nobody's similar share for 250 sessions"
    assert not m.wrong_open[:, 11].any() and np.array_equal(m.K, fair.K) and np.array_equal(m.Ko, fair.Ko)
    moves = [{"day": ls._iso(day[405]), "times": pytest.approx(times)}]
    for legs, listed in (([(420, "close", 1.0)], [moves]), ([(405, "close", 1.0)], [moves]),
                         ([(405, "open", 1.0)], []),                      # gone at that day's open
                         ([(404, "close", 1.0)], [])):
        trade = _trade(b, 390, legs)
        exam = ls.prepare({"asx": m}, [trade])
        assert ls.per_trade(exam)["own"] == ls.per_trade(ls.prepare({"asx": fair}, [trade]))["own"]
        assert [x["moves"] for x in ls.mark(exam)["wrong_prices"]] == listed, legs
    assert [x["moves"] for x in ls.mark(ls.prepare({"asx": m}, [
        _trade(b, 404, [(410, "close", 1.0)])]))["wrong_prices"]] == [moves], "bought at that day's open"
    # no order fills at such a price, so a sale at one was made by other rules
    with pytest.raises(ValueError, match="at a price that day never saw"):
        ls.prepare({"asx": m}, [_trade(b, 390, [(405, "in", 1.0, (1 + times) / 2 * b.c[404])])])


# ── the plain rule ───────────────────────────────────────────────────────────

def test_the_plain_rule_buys_keeps_and_sells_by_hand(monkeypatch):
    """Two shares held, ranked by the change from 6 to 2 sessions ago. Lists on 30 November (too early to count),
    31 December, 29 January and 26 February; March never ends."""
    for name, value in {"STRONGEST_N": 2, "STRONGEST_FROM": 6, "STRONGEST_TO": 2}.items():
        monkeypatch.setattr(config, f"LENS_TRIAL_{name}", value)
    _dates(monkeypatch, "2021-01-01", "2021-03-01")
    day = _days("2020-11-02", 95)
    nov, dec, jan, feb, fri = (int(np.searchsorted(day, _on(k))) for k in (
        "2020-11-30", "2020-12-31", "2021-01-29", "2021-02-26", "2021-03-05"))
    # how much a share jumps, on which session: only what falls 5 to 2 sessions before a list counts for it
    jumps = {"A": {dec - 4: 1.10, jan - 4: 1.07, feb - 4: 1.01},
             "B": {dec - 5: 1.08, jan - 2: 1.09, feb - 3: 1.10},
             "C": {dec - 4: 1.06, dec - 1: 1.50, jan - 4: 1.05, feb - 4: 1.09},      # dec - 1: too late for the list
             "D": {dec - 6: 1.50, jan - 6: 1.50, feb - 6: 1.50},                     # too early for it
             "E": {dec - 4: 1.40},                                                   # not enough bars in December
             "F": {dec - 4: 1.60, jan - 4: 1.60, feb - 4: 1.60},                     # could never be bought
             "G": {dec - 4: 4.50, jan - 4: 1.60, feb - 4: 1.60},                     # a wrong price in December
             "H": {nov - 4: 1.30}}                                                   # the strongest in November
    shares = {}
    for name, moves in jumps.items():
        c = 10 * np.cumprod([moves.get(i, 1.0) for i in range(95)])
        o = c * 0.99
        shares[name] = Bars(name, "asx", day, o, c, o, c, np.full(95, 1e6))
    shares["B"].v[dec + 1] = 0                                            # no trade in B the day after December's list
    shares["A"].v[[feb + 1, feb + 2]] = 0                                 # and none in A for two days after February's
    shares["B"] = _only(shares["B"], day <= day[fri])                     # B's bars end on 5 March
    shares["E"] = _only(shares["E"], (np.arange(95) >= dec - 7) & ~np.isin(np.arange(95), [dec - 3, dec - 2]))
    assert (shares["E"].day <= day[dec]).sum() == 6, "one bar short of the seven it needs"
    f = np.full(95, 100.0)
    m = ls.build("asx", list(shares.values()), Bars("FUND", "asx", day, f, f, f, f, f), day,
                 lambda b: np.full(len(b.day), b.ticker != "F"))
    got = {t["sym"]: t for t in ls.strongest_trades(m)}
    # December: A and B head the list, B does not trade. January: B and A, A is kept. February: B and C, A goes
    assert set(got) == {"A", "B", "C"}

    def line(sym: str, sig: int, sold: int, kind: str, why: str) -> dict:
        b = shares[sym]
        bought, out = (int(np.searchsorted(b.day, day[i])) for i in (sig + 1, sold))
        price = float((b.o if kind == "open" else b.c)[out])
        return {"who": "strongest", "row": "judged", "mk": "asx", "sym": sym, "sig": int(day[sig]),
                "day": int(day[sig + 1]), "px": float(b.o[bought]), "stop": None,
                "legs": [[int(day[sold]), kind, price, 1.0, why]], "worst": [price]}

    assert got["A"] == line("A", dec, feb + 3, "open", "rule"), "sold at the first open it trades again"
    assert got["B"] == line("B", jan, fri, "close", "end"), "still held when its bars end"
    assert got["C"] == line("C", feb, 94, "close", "end")
    json.dumps(list(got.values()))
    # 30 of them, ranked over the year but for its last month, is the pass mark's own size: read off config
    monkeypatch.setattr(config, "LENS_TRIAL_STRONGEST_N", 1)
    assert {t["sym"] for t in ls.strongest_trades(m)} == {"A", "B"}


def test_the_plain_rule_never_looks_ahead(three_years, dates):
    shares, fund, days, m, _trades = three_years
    whole = ls.strongest_trades(m)
    for cut in (420, 640):
        short = [_only(b, b.day <= days[cut]) for b in shares]
        part = ls.strongest_trades(ls.build("asx", short, fund, days[: cut + 1], _old_enough))
        known = [t for t in whole if t["day"] <= days[cut]]
        assert {(t["sym"], t["day"], t["px"]) for t in part} == {(t["sym"], t["day"], t["px"]) for t in known}
        sold = lambda trades: [t for t in trades if t["legs"][0][4] == "rule" and t["legs"][0][0] <= days[cut]]
        assert sold(part) == sold(known)
        assert len(known) > 30


# ── the bar and the six checks ──────────────────────────────────────────────

def _empty_months(rng, kind: str, uneven: float) -> np.ndarray:
    """Twelve cells x 96 months with nothing in them: four contestants on two markets, and the two together."""
    size = (4, 2, 96)
    if kind == "fat tails":
        x = rng.standard_t(3, size) / 3 ** 0.5
    elif kind == "a few bad months":
        x = -(rng.lognormal(0, 0.9, size) - np.exp(0.405))
    else:
        x = rng.standard_normal(size)
    x = x * rng.lognormal(0, uneven, size)
    return np.stack([x.sum(axis=1), x[:, 0], x[:, 1]], axis=1).reshape(12, 96)


def _verdict(lead: np.ndarray, bar: float) -> str:
    by = {"lead": lead, "fund": np.ones(96), "year": np.ones(96), "scaled": lead, "held": np.ones(96)}
    return ls.judge(by, by, False, bar)["verdict"]


@pytest.mark.parametrize("kind, uneven, flat", [("alike", 0.0, None), ("alike", 0.8, None), ("fat tails", 0.5, None),
                                                ("a few bad months", 0.0, 0.2), ("a few bad months", 0.8, 0.2)])
def test_with_nothing_in_the_months_about_one_test_in_twenty_lets_anyone_through(kind, uneven, flat, monkeypatch):
    """300 whole tests of each shape, each passed or not by the module's own bar and checks (3 and 4 handed over as
    met, 5 and 6 as no harder than 1 and 2, which only makes it easier). 5% of 300 is 15, give or take 4."""
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 600)
    rng = np.random.default_rng([7, len(kind), int(10 * uneven)])
    passed = by_a_flat_bar = 0
    for _ in range(300):
        cells = _empty_months(rng, kind, uneven)
        bar = ls.luck_bar(cells, rng)["bar"]
        passed += any(_verdict(c, bar) == "PASS" for c in cells)
        by_a_flat_bar += any(_verdict(c, 2.5) == "PASS" for c in cells)
    assert passed / 300 < 0.09
    if flat:                                                              # why 2.5 alone was not enough
        assert by_a_flat_bar / 300 > flat


def test_the_bar_is_the_luckiest_of_the_twelve_in_one_history_of_twenty(monkeypatch):
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 500)
    x = _empty_months(np.random.default_rng(3), "a few bad months", 0.5)
    x[5] = 0                                                              # a contestant without a trade says nothing
    again = lambda y: ls.luck_bar(y, np.random.default_rng(9))
    draws = np.random.default_rng(9).integers(0, 96, (500, 96))

    def slowly(x: np.ndarray) -> float:
        """One history at a time: the same months for every line, each line's own lead taken out first. A line whose
        months are all alike in a history has no error to count in, so it says nothing there."""
        lines, best = [y - y.mean() for y in x if y.any()], []
        for months in draws:
            best.append(max(y[months].mean() / (y[months].std(ddof=1) / 96 ** 0.5) for y in lines
                            if len(set(y[months].tolist())) > 1))
        return float(np.quantile(best, 0.95))

    got = again(x)
    assert got["luck"] == pytest.approx(slowly(x), abs=1e-9) and got["bar"] == got["luck"] > 2.5
    assert again(x + 7 * (x != 0))["luck"] == pytest.approx(got["luck"], abs=1e-6), "a real lead is not luck"
    assert again(-x)["bar"] == 2.5 > again(-x)["luck"], "a few very good months: luck gets less far, the bar stays"
    assert again(np.zeros((12, 96))) == {"bar": 2.5, "luck": None}
    # one that lost twice and never traded again is redrawn without either loss 1 time in 8: that is no lucky history
    x[5, [10, 40]] = -1
    assert again(x)["luck"] == pytest.approx(slowly(x), abs=1e-9) and again(x)["bar"] < 5


def test_a_contestant_too_few_to_judge_has_no_say_in_the_bar(monkeypatch):
    """One bad month and three that are next to nothing. Redraw the months without the bad one and those three look
    like the surest thing there ever was: that contestant alone had pushed everybody's bar past 40."""
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 500)
    lines, held = _empty_months(np.random.default_rng(3), "alike", 0.0), np.ones((12, 96), dtype=int)
    lines[5], held[5] = 0, 0
    lines[5, [10, 20, 30, 40]], held[5, [10, 20, 30, 40]] = [-1, 0.001, 0.001, 0.001], 1
    bar = lambda lines, held: ls._bar(list(zip(lines, held)), np.random.default_rng(9))["bar"]
    others = np.arange(12) != 5
    assert ls.luck_bar(lines, np.random.default_rng(9))["bar"] > 40
    assert bar(lines, held) == bar(lines[others], held[others]) < 3.5
    held[5, :23] = 1                                                      # 10 and 20 are two of these: 25 months in all
    assert bar(lines, held) > 40, "24 months or more have their say"
    held[5, [30, 40]] = 0
    assert (held[5] > 0).sum() == 23 and bar(lines, held) < 3.5
    assert ls._bar([(lines[5], 0 * held[5])] * 12, np.random.default_rng(9)) == {"bar": 2.5, "luck": None}


def test_a_pass_needs_all_six_and_the_plain_rule_five():
    good = np.tile([1.0, 3.0], 48)                                        # an average of 2, an error of about 0.1
    t = float(ls._errors(good))
    assert t == pytest.approx(2 / (good.std(ddof=1) / 96 ** 0.5)) and t > 19
    fine = {**dict.fromkeys(("lead", "fund", "year", "scaled"), good), "held": np.ones(96)}
    six = ["beats_luck", "both_halves", "beats_the_fund", "same_past_year", "same_jumpiness", "no_wrong_prices"]
    assert ls.judge(fine, fine, False, 2.5) == {"verdict": "PASS", "checks": dict.fromkeys(six, True)}
    early_only, late_only = good.copy(), good.copy()
    early_only[48:] = np.tile([-0.1, 0.05], 24)                           # January 2023 is month 48
    late_only[:48] = np.tile([-0.1, 0.05], 24)
    weak = good - 1.9                                                     # above zero, and one error clear of it
    assert 0.9 < ls._errors(weak) < 1.1
    for change, bar, failed in (
            ({"lead": weak}, 2.5, ["beats_luck"]), ({"lead": early_only}, 2.5, ["both_halves"]),
            ({"lead": late_only}, 2.5, ["both_halves"]), ({"fund": early_only}, 2.5, ["beats_the_fund"]),
            ({"fund": late_only}, 2.5, ["beats_the_fund"]), ({"year": -good}, 2.5, ["same_past_year"]),
            ({"year": 0 * good}, 2.5, ["same_past_year"]), ({"scaled": weak}, 2.5, ["same_jumpiness"]),
            ({"scaled": 0 * good}, 2.5, ["same_jumpiness"]), ({}, t + 0.01, ["beats_luck", "same_jumpiness"])):
        by = {**fine, **change}
        got = ls.judge(by, by, False, bar)
        assert got["verdict"] == "NOT SHOWN"
        assert [k for k, ok in got["checks"].items() if not ok] == [*failed, "no_wrong_prices"], change
        # a pass that hangs on the trades with a wrong price: check 6 alone turns it down
        got = ls.judge(fine, by, False, bar)
        assert got["verdict"] == "NOT SHOWN"
        assert [k for k, ok in got["checks"].items() if not ok] == [*(failed if not change else []), "no_wrong_prices"]
    assert ls.judge(fine, fine, False, t)["verdict"] == "PASS", "at the bar is enough"
    falls = {**fine, "year": -good}
    assert ls.judge(falls, falls, True, 2.5) == {"verdict": "PASS", "checks": {
        k: True for k in six if k != "same_past_year"}}
    assert ls.judge({**fine, "scaled": weak}, fine, True, 2.5)["verdict"] == "NOT SHOWN", "check 5 is for all four"
    # too few months: no pass, whatever the figures say
    for months, verdict in ((23, "TOO FEW"), (24, "PASS")):
        held = np.where(np.arange(96) < months, 7, 0)
        got = ls.judge({**fine, "held": held}, fine, False, 2.5)
        assert (got["verdict"], all(got["checks"].values())) == (verdict, True)


def test_check_6_leaves_out_the_trades_with_a_wrong_price_and_keeps_the_bar(odd, monkeypatch):
    """A lead that is one share's hundredfold day: +300% on paper. Without it nothing is left."""
    m, shares, _day = odd
    monkeypatch.setattr(config, "LENS_TRIAL_MIN_MONTHS", 5)
    monkeypatch.setattr(ls, "luck_bar", lambda months, rng: {"bar": 0.5, "luck": 0.5})     # few trades, a low bar
    plenty = [_trade(shares[j], d, [(d + 20, "close", 1.0)]) for d in (330, 420, 560, 620) for j in range(25, 40)]
    table = ls.per_trade(ls.prepare({"asx": m}, plenty))
    lead = {(sym, day): a - b for sym, day, a, b in zip(table["sym"], table["bought"], table["own"], table["alike"])}
    lead = [lead[t["sym"], ls._iso(t["day"])] for t in plenty]
    losers = [t for t, x in zip(plenty, lead) if x < 0 and t["sig"] < m.sessions[518]]      # 2022
    winners = [t for t, x in zip(plenty, lead) if x > 0.02 and t["sig"] > m.sessions[518]]  # 2023
    honest = [*losers[:3], *winners[:6]]
    marked = lambda trades: _cell(ls.mark(ls.prepare({"asx": m}, trades)), "momentum")
    whole, without = marked([*honest, _trade(shares[20], 390, [(410, "close", 1.0)])]), marked(honest)
    assert whole["clean"] == {"left_out": 1, "trades": 9, **{k: without[k] for k in ("lead", "fund", "year", "scaled")}}
    assert whole["trades"] == 10 and whole["lead"]["early"] > 2.5 > 0 > without["lead"]["early"]
    assert whole["checks"] == {"beats_luck": True, "both_halves": True, "beats_the_fund": True, "same_past_year": True,
                               "same_jumpiness": True, "no_wrong_prices": False} and whole["verdict"] == "NOT SHOWN"
    assert without["checks"]["both_halves"] is False and without["clean"]["left_out"] == 0
    both = _cell(ls.mark(ls.prepare({"asx": m}, [*honest, _trade(shares[20], 390, [(410, "close", 1.0)])])),
                 "momentum", "both")
    assert both["clean"] == whole["clean"], "in every place it traded in"


# ── contestants that know nothing, and one that knows something ──────────────

def test_names_and_days_drawn_at_random_lead_by_nothing_and_their_error_is_the_right_size(dates):
    """About 130 contestants of 350 trades each that know nothing, in six markets. How many of its own errors each one leads by should
    be spread like a bell curve of width 1 around 0; much wider and the marking would hand out passes."""
    t = []
    for seed in range(21, 27):                                            # one market's contestants share its luck
        shares, fund, days = _made_up(150, 900, seed)
        m, rng = ls.build("asx", shares, fund, days, _old_enough), np.random.default_rng(seed)
        for _ in range(3):
            trades = [x for who, row in ls.GROUPS for x in _random_trades(m, shares, 380, rng, who, row, hold=(0, 50))]
            exam = ls.prepare({"asx": m}, trades)
            months = ls._booked(exam, "asx")[0]
            t += ls._errors(months["own"] - months["alike"]).tolist()
    assert len(t) == 126 and np.isfinite(t).all()
    assert abs(np.mean(t)) < 0.33 and 0.8 < np.std(t) < 1.2, (np.mean(t), np.std(t))


def test_a_small_edge_planted_in_the_shares_bought_comes_out_at_its_own_size(dates):
    """Ten shares of 260 get 0.4% a day extra, but only on the days they are held: 8.3% a trade."""
    shares, fund, days = _made_up(260, 900, 41)
    picked = [b.ticker for b in shares if len(b.day) == len(days)][:10]
    rng, bought, better = np.random.default_rng(6), [], []
    for b in shares:
        extra = np.ones(len(b.day))
        if b.ticker in picked:
            for i in range(400 + int(rng.integers(20)), 860, 30):         # held 20 sessions, then 10 without
                if b.v[i] and b.v[i + 1]:                                 # not halted on either day
                    bought.append((b.ticker, i))
                    extra[i + 1: i + 21] = 1.004
        up = np.cumprod(extra)
        better.append(replace(b, o=b.o * np.r_[1.0, up[:-1]], h=b.h * up, l=b.l * np.r_[1.0, up[:-1]], c=b.c * up))

    def marked(bars: list) -> tuple[dict, float]:
        by = {b.ticker: b for b in bars}
        trades = [_trade(by[name], i, [(i + 20, "close", 1.0)]) for name, i in bought]
        cell = _cell(ls.mark(ls.prepare({"asx": ls.build("asx", bars, fund, days, _old_enough)}, trades)), "momentum")
        return cell, float(np.mean([t["legs"][0][2] / t["px"] - 1 for t in trades]))

    (before, made), (after, made_more) = marked(shares), marked(better)
    planted = made_more - made
    assert len(bought) > 140 and planted == pytest.approx(1.004 ** 20 - 1, rel=0.03)
    # the shares bought are now and then in one another's similar shares, which takes a little of it back
    assert after["lead"]["per_trade"] - before["lead"]["per_trade"] == pytest.approx(planted, rel=0.05)
    assert abs(before["lead"]["t"]) < 2.5 and not before["checks"]["beats_luck"]
    assert after["lead"]["t"] > 4 and after["checks"]["beats_luck"] and after["checks"]["both_halves"]
    assert after["lead"]["low"] < planted < after["lead"]["high"]


# ── the blind contestants ────────────────────────────────────────────────────

def test_a_blind_run_keeps_the_days_and_draws_the_names(three_years, dates, monkeypatch):
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 300)
    _shares, _fund, _days_, m, trades = three_years
    trades = [{**t, "who": ls.WHO[i % 3]} for i, t in enumerate(trades)] + ls.strongest_trades(m)
    exam = ls.prepare({"asx": m}, trades)
    seen, book = [], ls._book
    monkeypatch.setattr(ls, "_book", lambda s, *a, **kw: seen.append(s) or book(s, *a, **kw))
    one, again, two = (ls.blind_run(exam, k) for k in (1, 1, 2))
    assert one == again and one["k"] == 1 and one["cells"] != two["cells"], "run k is run k, whoever runs it"
    s, real = seen[0], exam.sheets["asx"]
    assert (s.own != seen[2].own).mean() > 0.9
    # the same days, the same portions, the same contestants
    for part in ("d", "of", "x", "part", "group", "at_open"):
        assert (getattr(s, part) == getattr(real, part)).all(), part
    pools = [set(m.compared("judged", int(d))[0].tolist()) for d in s.d]
    assert all(j in pool and j != own for j, pool, own in zip(s.own, pools, real.own)), "anyone buyable but itself"
    assert len(set(s.own.tolist())) > 60, "drawn from all of them"
    for i in range(0, len(s.of), 7):                                      # sold at an open, or else at the day's close
        j, e = s.own[s.of[i]], s.d[s.of[i]] + 1
        assert s.worth[i] == pytest.approx((m.Ko if s.at_open[i] else m.K)[s.x[i], j] / m.Ko[e, j])
    # each blind name is compared with shares like itself
    fresh = ls._similar(m, s.rows, s.d, s.own)
    assert (s.alike.names == fresh.names).all() and (s.alike.names != real.alike.names).any()
    # its own months make its own bar, and the first check alone decides
    assert len(one["cells"]) == 8 and one["bar"] >= 2.5
    months = book(s, exam.n_months)[0]
    assert (months["held"][:3] == book(exam.judged("asx"), exam.n_months)[0]["held"][:3]).all(), "held as long"
    for c in (c for c in one["cells"] if c["place"] == "asx"):
        lead = (months["own"] - months["alike"])[ls.WHO.index(c["who"])]
        assert (c["t"], c["lead"]) == pytest.approx((ls._errors(lead), lead.sum()))
    monkeypatch.setattr(ls, "luck_bar", lambda months, rng: {"bar": 0.0, "luck": 0.0})
    low = ls.blind_run(exam, 1)
    assert low["passes"] == [[c["who"], c["place"]] for c in one["cells"] if c["t"] >= 0] != []


def test_a_blind_run_of_too_few_months_cannot_pass_and_has_no_say_in_the_bar(three_years, dates, monkeypatch):
    _shares, _fund, _days_, m, trades = three_years
    thin = sorted(trades, key=lambda t: t["legs"][-1][0] - t["day"])[-3:]                  # three trades of a few months
    exam = ls.prepare({"asx": m}, [{**t, "who": "ignition"} for t in thin] + [t for t in trades if t not in thin])
    held = {c["who"]: c["months_held"] for c in ls.mark(exam)["cells"]}
    assert 0 < held["ignition"] < 24 <= held["momentum"]
    asked = []
    monkeypatch.setattr(ls, "luck_bar", lambda months, rng: asked.append(len(months)) or {"bar": -99.0, "luck": None})
    assert {tuple(p) for p in ls.blind_run(exam, 1)["passes"]} == {("momentum", "both"), ("momentum", "asx")}
    assert _cell(ls.mark(exam), "ignition")["verdict"] == "TOO FEW"
    assert asked == [2, 2], "momentum in both places, and nobody else"


def test_an_exam_can_be_handed_to_another_process(three_years, dates, monkeypatch):
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 100)
    _shares, _fund, _days_, m, trades = three_years
    exam = ls.prepare({"asx": m}, trades)
    assert ls.blind_run(pickle.loads(pickle.dumps(exam)), 4) == ls.blind_run(exam, 4)


def test_more_than_five_of_the_forty_blind_runs_passing_means_the_marking_is_wrong():
    runs = [{"k": k, "passes": [["momentum", "asx"]] if k < 5 else [], "cells": [
        {"who": "momentum", "place": "asx", "t": 1.0 if k % 2 else -1.0},
        {"who": "ignition", "place": "asx", "t": 0.5 if k < 20 else None}]} for k in range(40)]
    got = ls.blind_verdict(runs)
    assert {k: got[k] for k in ("runs", "asked", "passed", "most", "ok")} == {
        "runs": 40, "asked": 40, "passed": 5, "most": 5, "ok": True}
    # and does it lean: 20 of -1, 20 of 1 and 20 of a half
    assert (got["errors_mean"], got["errors_spread"]) == pytest.approx((1 / 6, np.std([-1, 1, 0.5] * 20, ddof=1)))
    assert got["leans"] == [
        {"who": "momentum", "place": "asx", "runs": 40, "errors_mean": 0.0,
         "errors_spread": pytest.approx((40 / 39) ** 0.5)},
        {"who": "ignition", "place": "asx", "runs": 20, "errors_mean": 0.5, "errors_spread": 0.0}]
    runs[5]["passes"] = [["strongest", "both"], ["strongest", "asx"]]     # one run more, wherever it passed
    assert ls.blind_verdict(runs)["ok"] is False and ls.blind_verdict(runs)["passed"] == 6
    assert ls.blind_verdict(runs[6:])["ok"] is False, "34 runs do not answer for 40"
    assert ls.blind_verdict([runs[7]] * 40)["ok"] is False, "nor does one run forty times"


# ── the answer as a whole ────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def two_markets():
    """The whole answer for two markets, all seven rows, 300 or so trades in each row."""
    with pytest.MonkeyPatch.context() as mp:
        _dates(mp, "2024-07-01", "2025-07-01")
        markets, trades = {}, []
        for mk, seed in (("asx", 31), ("nasdaq", 32)):
            shares, fund, days = _made_up(110, 900, seed, mk)
            m = markets[mk] = ls.build(mk, shares, fund, days, _old_enough)
            for who, row in ls.GROUPS:
                trades += ls.strongest_trades(m) if who == ls.PLAIN else _random_trades(
                    m, shares, 300, np.random.default_rng([seed, len(who), len(row)]), who, row)
        exam = ls.prepare(markets, trades)
        return exam, ls.mark(exam), ls.per_trade(exam)


def test_the_twelve_cells_share_one_bar_and_the_printed_rows_have_no_say_in_it(two_markets, dates):
    _exam, answer, table = two_markets
    json.dumps(answer, allow_nan=False)
    json.dumps(table, allow_nan=False)
    twelve = [(who, place) for who in ls.WHO for place in ("both", "asx", "nasdaq")]
    assert [(c["who"], c["place"]) for c in answer["cells"]] == twelve
    assert {c["bar"] for c in answer["cells"]} == {answer["bar"]} and answer["bar"] == max(answer["luck"], 2.5)
    held = {}                                                             # each month between a buy and its last sale
    for mk, s in _exam.sheets.items():
        for t in s.trades:
            first, last = (np.datetime64(day, "D").astype("datetime64[M]") for day in (t["day"], t["legs"][-1][0]))
            for place in ("both", mk):
                held.setdefault((t["who"], t["row"], place), set()).update(
                    range(int(first.astype(int)), int(last.astype(int)) + 1))
    for c in answer["cells"] + answer["printed"]:
        assert c["months_held"] == len(held[c["who"], c["row"], c["place"]])
    assert min(c["months_held"] for c in answer["cells"]) >= 24, "nobody is left out of this bar"
    months = np.array([c["months"]["lead"] for c in answer["cells"]])
    assert ls.luck_bar(months, np.random.default_rng(config.LENS_TRIAL_SEED))["luck"] == answer["luck"]
    for c in answer["cells"]:
        by = {**{k: np.array(x) for k, x in c["months"].items()}, "held": np.ones(30)}
        assert c["clean"]["left_out"] == 0, "made-up prices hold no wrong one"
        got = ls.judge(by, by, c["who"] == ls.PLAIN, answer["bar"])
        assert got == {k: c[k] for k in ("checks", "verdict")}
        assert c["smallest_seen"] == pytest.approx((answer["bar"] + 0.84) * c["lead"]["error"])
    assert ["same_past_year" in c["checks"] for c in answer["cells"]] == [True] * 9 + [False] * 3
    assert len(answer["printed"]) == 9 and not any("verdict" in c or "bar" in c for c in answer["printed"])


def test_the_cells_can_be_recounted_from_the_table_of_trades(two_markets, dates):
    exam, answer, table = two_markets
    f = pd.DataFrame(table)
    f["lead"], f["after"] = f["own"] - f["alike"], f["own"] - f["fees"] - f["fund"]
    f["low"], f["even"] = f["worst"] - f["alike"], f["own"] - f["alike_scaled"]
    column = {"lead": "lead", "fund": "after", "worst": "low", "year": "year_lead", "scaled": "even", "timing": "timing"}
    for c in answer["cells"] + answer["printed"]:
        mine = f[(f["who"] == c["who"]) & (f["row"] == c["row"]) & ((f["mk"] == c["place"]) | (c["place"] == "both"))]
        assert len(mine) == c["trades"] > 100
        for line, name in column.items():
            assert c[line]["per_trade"] == pytest.approx(mine[name].mean(), abs=1e-12), (c["who"], c["place"], line)
        assert sum(y["trades"] for y in c["by_year"]) == c["trades"], "every trade has its year"
        for line in ("lead", "fund"):
            assert sum(y[f"{line}_booked"] for y in c["by_year"]) == pytest.approx(sum(c["months"][line]), abs=1e-9)
        assert c["lead"]["early"] + c["lead"]["late"] == pytest.approx(mine["lead"].sum(), abs=1e-9)
        best = mine["lead"].sort_values(ascending=False)
        assert [t["lead"] for t in c["without_best"]["best"]] == pytest.approx(best[:5].tolist(), abs=1e-12)
        assert c["without_best"]["per_trade"] == pytest.approx(best[5:].mean(), abs=1e-12)
    # both markets are the two added up, month by month
    for who in ls.WHO:
        both, asx, nasdaq = (_cell(answer, who, place) for place in ("both", "asx", "nasdaq"))
        added = np.add(asx["months"]["lead"], nasdaq["months"]["lead"])
        assert both["months"]["lead"] == pytest.approx(added, abs=1e-12)
        assert both["money"]["dollars"] == pytest.approx(asx["money"]["dollars"] + nasdaq["money"]["dollars"])
    blind = {(c["who"], c["place"]): c["lead"] for c in ls.blind_run(exam, 0)["cells"]}
    assert len(blind) == 12
    for who in ls.WHO:
        assert blind[who, "both"] == pytest.approx(blind[who, "asx"] + blind[who, "nasdaq"], abs=1e-9)


# ── a trade that does not fit the bars ───────────────────────────────────────

@pytest.mark.parametrize("change, words", [
    ({"sym": "ZZZ"}, "no bars for"),
    ({"mk": "nasdaq"}, "a market that was not built"),
    ({"who": "somebody"}, "nobody in this test"),
    ({"sig": _on("2021-01-24")}, "no such signal session"),
    ({"sig": _on("2021-01-26")}, "not bought on the session after"),
    ({"px": 100.5}, "not bought at that day's open"),
    ({"legs": [], "worst": []}, "not sold in full"),
    ({"legs": [[_on("2021-02-02"), "close", 91.0, 0.5, "rule"]], "worst": [91.0]}, "not sold in full"),
    ({"legs": [[_on("2021-02-01"), "open", 112.0, 1.5, "x"], [_on("2021-02-02"), "close", 91.0, -0.5, "x"]],
      "worst": [112.0, 91.0]}, "no part of the trade"),
    ({"legs": [[_on("2021-02-02"), "later", 91.0, 1.0, "rule"]]}, "not one of"),
    ({"legs": [[_on("2021-01-31"), "close", 108.0, 1.0, "rule"]]}, "no bar on the day of a sale"),
    ({"legs": [[_on("2021-01-27"), "close", 98.0, 1.0, "rule"]]}, "no bar on the day of a sale"),
    ({"legs": [[_on("2021-02-02"), "close", 91.0, 0.5, "x"], [_on("2021-02-01"), "close", 108.0, 0.5, "x"]],
      "worst": [91.0, 108.0]}, "not in the order sold"),
    ({"legs": [[_on("2021-02-02"), "close", 91.5, 1.0, "rule"]]}, "not sold at that day's open or close"),
    ({"legs": [[_on("2021-02-02"), "in", 109.0, 1.0, "tp1"]]}, "a price that day never saw"),
    ({"worst": [89.0]}, "outside that day's range"),
    ({"worst": [95.0]}, "outside that day's range"),
    ({"worst": []}, "without its worst price"),
])
def test_a_trade_that_does_not_fit_the_bars_stops_the_marking(change, words, monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    m = ls.build("asx", shares, fund, day, _any_time)
    good = _trade(shares[0], 8, [(12, "close", 1.0)])
    assert len(ls.prepare({"asx": m}, [good]).sheets["asx"].trades) == 1
    with pytest.raises(ValueError, match=re.escape(words)):
        ls.prepare({"asx": m}, [{**good, **change}])


def test_one_open_trade_a_share_and_only_what_could_be_bought(monkeypatch):
    shares, fund, day = _hand(monkeypatch)
    m = ls.build("asx", shares, fund, day, _any_time)
    first, second = _trade(shares[0], 8, [(10, "close", 1.0)]), _trade(shares[0], 10, [(12, "close", 1.0)])
    assert len(ls.prepare({"asx": m}, [first, second]).sheets["asx"].trades) == 2, "sold that day, bought the next"
    early = _trade(shares[0], 9, [(12, "close", 1.0)])
    with pytest.raises(ValueError, match="while the same share was still held"):
        ls.prepare({"asx": m}, [early, first])
    ls.prepare({"asx": m}, [first, {**early, "who": "phasemap"}])          # another contestant may hold it too
    with pytest.raises(ValueError, match="is in twice"):
        ls.prepare({"asx": m}, [first, dict(first)])
    with pytest.raises(ValueError, match="before 2021-01-28"):
        ls.prepare({"asx": m}, [_trade(shares[0], 7, [(10, "close", 1.0)])])
    never = ls.build("asx", shares, fund, day, lambda b: np.full(len(b.day), b.ticker != "A"))
    with pytest.raises(ValueError, match="could not be bought at that close"):
        ls.prepare({"asx": never}, [first])
    # and the bars themselves
    with pytest.raises(ValueError, match="listed twice"):
        ls.build("asx", [*shares, shares[0]], fund, day, _any_time)
    with pytest.raises(ValueError, match="days in order"):
        ls.build("asx", shares, fund, day[::-1], _any_time)
    with pytest.raises(ValueError, match="no price before"):
        ls.build("asx", shares, _only(fund, day >= day[9]), day, _any_time)
    with pytest.raises(ValueError, match="answers to"):
        ls.build("asx", shares, fund, day, lambda b: np.ones(3, dtype=bool))


# ── the pass mark, and who may read what ─────────────────────────────────────

#: Constants the pass mark gives no number for: what they were before any price was run, and why.
NOT_IN_IT = {
    "SEED": (20261223, "any number would do, as long as it is always the same one"),
    "CATCH_ERRORS": (0.84, "printed only: where 8 in 10 of a bell curve lies"),
}


def test_every_number_in_config_is_the_one_the_pass_mark_states():
    """Each sentence is built from config and must stand in the decision record word for word, so that neither the
    number nor the sentence can move alone."""
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    law = text.split("\n## 23 Dec 2026: the other three screens take the same exam\n", 1)[1].split("\n## ", 1)[0]
    law = " ".join(law.replace("*", "").split())
    c, word = config, {4.0: "four", 5: "five", 0.05: "1 history out of 20", 1 / 3: "a third", "10y": "Ten years",
               0.25: "a quarter", 2.0: "two"}
    first, late = dt.date.fromisoformat(c.LENS_TRIAL_FROM), dt.date.fromisoformat(c.LENS_TRIAL_LATE_FROM)
    assert (late.month, late.day) == (1, 1)
    fund, fee, limit = c.LENS_TRIAL_FUND, c.VIVEK_ASSUMED_BROKER_MIN_FEE, word[c.LENS_TRIAL_DAY_LIMIT]
    said = {
        ("MARKETS",):
            f"{' and '.join(m.upper() for m in c.LENS_TRIAL_MARKETS)} together, "
            f"{', '.join(m.upper() + ' alone' for m in c.LENS_TRIAL_MARKETS)}.",
        ("PERIOD", "FROM"):
            f"{word[c.LENS_TRIAL_PERIOD]} of daily prices. Buys count from {first.day} {first:%B %Y}",
        ("LATE_FROM",):
            f"Early years are {first.year} to {late.year - 1}, late years {late.year} to now.",
        ("MIN_SESSIONS", "(the bot's) stops"):
            f"at least {c.LENS_TRIAL_MIN_SESSIONS} sessions of prices, and a stop {c.VIVEK_BOT_MIN_STOP_PCT:g}% to "
            f"{c.VIVEK_BOT_MAX_STOP_PCT:g}% below the price paid",
        ("FUND",):
            f"{fund['asx'].removesuffix('.AX')} (ASX) or {fund['nasdaq']} (NASDAQ), dividends in",
        ("ALIKE_N",):
            f"the average of the {c.LENS_TRIAL_ALIKE_N} nearest shares, not 50.",
        ("MIN_MONTHS",):
            f"held something in fewer than {c.LENS_TRIAL_MIN_MONTHS} of the 96 months in a place cannot pass there, and "
            "has no say in the bar.",
        ("SESSION_SHARE",):
            f"A session is a day on which at least {word[c.LENS_TRIAL_SESSION_SHARE]} of the market's listed shares trade.",
        ("YEAR_SESSIONS",):
            f"Condition 4's past year is {c.LENS_TRIAL_YEAR_SESSIONS} sessions.",
        ("(no past year yet)", "YEAR_SESSIONS"):
            f"Condition 4 leaves out a share with fewer than {c.LENS_TRIAL_YEAR_SESSIONS} sessions of prices before the "
            "signal, as a similar share and as the one bought: it has no past year yet.",
        ("RANGE_ERRORS",):
            f"The range printed beside an answer is {word[c.LENS_TRIAL_RANGE_ERRORS]} errors either way.",
        ("(a wrong price)",):
            f"A wrong price is any of a day's four prices (open, high, low, close) more than {limit} times away from the "
            f"close before. One such day keeps a share out of the test for {c.LENS_TRIAL_WRONG_SESSIONS} sessions: off the "
            "plain rule's list, out of the similar shares, and a trade that a screen signals in it is left out and counted, "
            "because nobody can say how much that share really moves. Condition 6 leaves out every trade that held one.",
        ("JUMPY_MIN",):
            f"How much a share moves in a day takes at least {c.LENS_TRIAL_JUMPY_MIN} daily moves in its last "
            f"{c.LENS_TRIAL_JUMPY_SESSIONS} sessions.",
        ("(who waits)",):
            "Only the trade itself waits. A similar share with a wrong price on the day of a sale is sold that day",
        ("(the scale, and one bar)",):
            "Condition 5 scales by the usual move of the share bought over the average of its similar shares' usual moves. "
            "Conditions 5 and 6 are held to condition 1's bar.",
        ("(too few, counted once)",):
            f"The {c.LENS_TRIAL_MIN_MONTHS} months are counted once, on all the trades.",
        ("(a wrong open)", "DAY_LIMIT"):
            f"When a share opens more than {limit} times away from its close before, up or down, nothing is bought or sold "
            "in it that day.",
        ("(a wrong high or low)",):
            "the higher or the lower of its open and close stands in for it.",
        ("(the similar shares of that day)",):
            "A share that opens at a wrong price on the day of the buy is not a similar share for that trade.",
        ("(condition 5)",):
            "once with the money in the similar shares scaled so that they move as much as the share bought (its usual move "
            "in a day over theirs, both known on the day of the signal).",
        ("(condition 6)",):
            "A pass has to stand, by all the other conditions, with every trade that held a wrong price left out.",
        ("(the six)",):
            "only if all six hold there: (1) it leads its similar shares by the bar or more; (2) in the early years and in "
            "the late ones; (3) after its fees it leads the index fund in both; (4) it still leads similar shares with the "
            "same past year (the three screens only); (5) condition 1 holds again at the same jumpiness and with the same "
            "money at work; (6) all of that holds without the trades that held a wrong price.",
        ("(the same money)",):
            "in condition 5 the money in the similar shares is also kept, every morning, as large as what the trade is worth "
            "then.",
        ("ALIKE_MAX_SHARE", "ALIKE_MIN"):
            f"Never more than {word[c.LENS_TRIAL_ALIKE_MAX_SHARE]} of that day's names; a trade with fewer than "
            f"{c.LENS_TRIAL_ALIKE_MIN} to compare with is left out and counted.",
        ("JUMPY_SESSIONS", "DOLLAR_SESSIONS"):
            f"how much they move in a day (over {c.LENS_TRIAL_JUMPY_SESSIONS} sessions) and by dollars traded (over "
            f"{c.LENS_TRIAL_DOLLAR_SESSIONS})",
        ("STRONGEST_FROM", "STRONGEST_TO", "STRONGEST_N"):
            f"their change from {c.LENS_TRIAL_STRONGEST_FROM} to {c.LENS_TRIAL_STRONGEST_TO} sessions ago and hold the "
            f"top {c.LENS_TRIAL_STRONGEST_N}.",
        ("DAY_LIMIT",):
            f"A one-day move bigger than {limit} times up or down is taken as a wrong price and counted as {limit} "
            "times, on both sides.",
        ("WRONG_SESSIONS",):
            f"A share with one in its last {c.LENS_TRIAL_WRONG_SESSIONS} sessions is neither picked by the plain rule "
            "nor used as a similar share.",
        ("MIN_ERRORS",):
            f"at least {c.LENS_TRIAL_MIN_ERRORS:g} times its own error",
        ("LUCK_DRAWS",):
            f"redraws whole months {c.LENS_TRIAL_LUCK_DRAWS:,} times (the same months for all twelve)",
        ("LUCK_SHARE",):
            f"the luckiest of the twelve gets in {word[c.LENS_TRIAL_LUCK_SHARE]}. If that is above "
            f"{c.LENS_TRIAL_MIN_ERRORS:g}, that is the bar",
        ("BEST_TRADES",):
            f"how much of the result came from the {word[c.LENS_TRIAL_BEST_TRADES]} best trades",
        ("BLIND_RUNS",):
            f"{c.LENS_TRIAL_BLIND_RUNS} blind runs go through the same marking",
        ("(what a blind run is marked on)",):
            "Blind runs are marked on the first condition alone, the lead over the similar shares.",
        ("BLIND_MAX_PASSES",):
            f"If more than {c.LENS_TRIAL_BLIND_MAX_PASSES} of the {c.LENS_TRIAL_BLIND_RUNS} pass anywhere, the marking "
            "is wrong",
        ("(the bot's) size",):
            f"${c.VIVEK_BOT_POSITION_NOTIONAL:,.0f} a trade, one open trade per share",
        ("(assumed) broker minimum",):
            f"an assumed broker minimum of A${fee['asx']:g} or US${fee['nasdaq']:g} a fill",
    }
    for names, sentence in said.items():
        assert sentence in law, (names, sentence)
    covered = {n for names in said for n in names if not n.startswith("(")}
    ours = {n.removeprefix("LENS_TRIAL_") for n in dir(config) if n.startswith("LENS_TRIAL_")}
    # how the run is cut into pieces is the command line's business
    # ... and the small-shares exam of 28 December has its own pass mark (tests/test_small_trial.py)
    assert {n for n in ours if not n.startswith(("PIECE", "SMALL_"))} <= covered | set(NOT_IN_IT), "a number without its sentence"
    for name, (chosen, _why) in NOT_IN_IT.items():
        assert getattr(c, f"LENS_TRIAL_{name}", chosen) == chosen, f"{name} has moved since before the first price"
    assert "Four contestants in three places is twelve chances to be lucky" in law
    assert (len(ls.WHO), len(c.LENS_TRIAL_MARKETS) + 1) == (4, 3)
    months = np.datetime64("2026-12", "M") - np.datetime64(c.LENS_TRIAL_FROM, "M") + 1
    assert int(months.astype(int)) == 96, "the months the 24 are counted out of"


def test_the_marking_reads_config_and_nothing_else_and_no_trade_path_reads_the_marking():
    tree = ast.parse((ROOT / "scanner" / "lens_trial_score.py").read_text(encoding="utf-8"))
    seen = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    seen |= {"." * n.level + (n.module or a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
             for a in n.names}
    assert seen == {"numpy", ".config", "dataclasses", "__future__"}
    files = [f for base in ("scanner", "phasemap", "scripts") for f in (ROOT / base).rglob("*.py")]
    readers = {f.name for f in files if "lens_trial_score" in f.read_text(encoding="utf-8")}
    assert {name for name in readers if not name.startswith("lens_trial")} <= {
        "config.py", "insider_trial.py"}, "a comment there, and the other exam (tests/test_insider_trial.py fences it)"
