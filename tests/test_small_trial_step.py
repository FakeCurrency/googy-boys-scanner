"""Specs again, with the price step charged (28 Dec 2026, evening). SIMULATION ONLY, REPORT ONLY.

The law is docs/DECISIONS_2026-10-14.md, "28 Dec 2026, evening: Specs again, with the price step charged", pushed
before any of this was built. What is pinned here:

* the steps, their bands and the floor of a sale are the law's, at every edge;
* the charge on a buy, on each kind of sale and on the last price of a trade still open, worked out by hand from
  the stored prices alone (dollars and units, not the marking's own tables), and the similar shares of reading B
  likewise, each at its own price's step;
* readings A, B and C are the leads the answer has with the charge taken off, month by month;
* nothing that existed moves: the same report with the section taken out, line for line;
* ``remark`` marks the saved pieces of a run made by another commit with other settings, finds a piece's trades
  again where its calendar is not the market's, and still refuses what the pool refuses.

Made-up prices only; nothing reaches the network.
"""

from __future__ import annotations

import copy
import json
import pathlib
import re
import shutil

import numpy as np
import pandas as pd
import pytest

from scanner import config, lens_trial as lt, lens_trial_rules as R, lens_trial_score as S
from scanner.replay_pieces import Refused
from tests.test_small_trial_more import _world, made_up_market

ROOT = pathlib.Path(__file__).resolve().parents[1]
TICKS = config.LENS_TRIAL_SMALL_TICKS
SIZE = 2500.0
GROUPS, JUDGED = lt.groups_of("small")


def _law() -> str:
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    return " ".join(text.split("## 28 Dec 2026, evening: Specs again, with the price step charged")[1].split())


# -- the words and the numbers are the law's ----------------------------------

def test_the_steps_the_floor_and_every_printed_sentence_are_the_laws():
    law = _law()
    assert TICKS == ((0.10, 0.001), (2.00, 0.005), (None, 0.01))
    words = lt._steps_in_words(TICKS)
    assert words == "0.1c under 10c, 0.5c from 10c to under A$2, 1c from A$2" and words in law
    assert config.LENS_TRIAL_SMALL_STEP_FLOOR == 0.5 and "a share at one step is sold at half its price" in law
    for key, said in lt.STEP_WORDS.items():
        for sentence in said if isinstance(said, tuple) else (said,):
            assert sentence in law, key
    assert f"A buy is paid one step above its price. So A${config.VIVEK_BOT_POSITION_NOTIONAL:,.0f} buys fewer shares." in law
    assert "Specs' judged row only" in law and lt.STEP_LINE == ("specs", "judged")
    assert lt.REMARKED == ("small", "early"), "the two runs the law names: buys 2019 to 2026 and 2011 to 2018"
    assert "nothing here can pass, and no verdict word is printed" in law


@pytest.mark.parametrize("price, step", [
    (0.001, 0.001), (0.05, 0.001), (0.0999, 0.001), (0.09999999, 0.001),
    (0.10, 0.005), (0.1000001, 0.005), (0.5, 0.005), (1.995, 0.005), (1.9999999, 0.005),
    (2.0, 0.01), (2.01, 0.01), (37.5, 0.01)])
def test_the_step_is_read_off_the_price_and_a_price_on_a_line_is_in_the_band_above(price, step):
    assert float(S.step_of(price, TICKS)) == step
    assert float(S.paid_up(price, TICKS)) == pytest.approx(price + step, rel=1e-15)


@pytest.mark.parametrize("price, got", [
    (0.05, 0.049), (0.10, 0.095), (2.0, 1.99), (0.003, 0.002),
    (0.002, 0.001),             # one step less is exactly one step: not below it
    (0.001, 0.0005),            # a share at one step is sold at half its price
    (0.0015, 0.00075),          # one step less would be half a step, under one step: half its price
    (0.0019, 0.00095),
    (0.0004, 0.0002)])          # an adjusted price under one step: half of it, never nothing and never less than nothing
def test_a_sale_gets_one_step_less_and_never_less_than_half_its_price(price, got):
    assert float(S.sold_down(price, TICKS)) == pytest.approx(got, rel=1e-12)
    assert float(S.sold_down(price, TICKS)) > 0


def test_the_three_work_on_many_prices_at_once():
    prices = np.array([0.001, 0.0999, 0.10, 1.9999, 2.0])
    assert S.step_of(prices, TICKS).tolist() == [0.001, 0.001, 0.005, 0.005, 0.01]
    assert S.sold_down(prices, TICKS) == pytest.approx([0.0005, 0.0989, 0.095, 1.9949, 1.99], rel=1e-12)


# -- a small market, every figure worked out by hand ---------------------------
#
# 64 shares on 400 weekdays from 1 January 2018, at price levels on both sides of every line of the table. Six trades
# of Specs' judged row, bought on 29 January 2019:
#
#   P05   about 5c       half at a price inside day +3, a quarter at the open of day +30, the rest at a close
#   P0015 about 0.15c    one sale at a close: under two steps, so it gets half its price
#   EDGE2 bought at an open of exactly A$2.00 (step 1c), sold at an open of exactly A$1.995 (step 0.5c)
#   EDGE10 bought at exactly 10c (step 0.5c), sold inside a day at exactly 9.95c (step 0.1c)
#   P7    about A$7      still open when the prices end: its last close, one step down
#   ONE   bought at 0.2c, sold at a close of exactly 0.1c, one step: half its price
#
# Five other shares have no bar on two of P05's sale days, so their last close stands in there.

LEVELS = (0.0012, 0.0016, 0.004, 0.02, 0.05, 0.08, 0.0995, 0.1004, 0.12, 0.3, 0.9, 1.9, 1.997, 2.004, 2.6, 7.0)
BUY = 280                           # the bar every trade is signalled on (28 January 2019): bought at the next open


def _share(name: str, day: np.ndarray, o, h, low, c, v) -> R.Bars:
    return R.Bars(name, "asx", name, "Materials", day.copy(), *(np.array(x, dtype=float) for x in (o, h, low, c, v)))


def _tiny() -> tuple[dict, R.Bars, np.ndarray]:
    rng = np.random.default_rng(17)
    day = pd.bdate_range("2018-01-01", periods=400).values.astype("datetime64[D]").astype(np.int64)
    k, shares = len(day), {}
    for j in range(64):
        c = LEVELS[j % len(LEVELS)] * np.exp(np.cumsum(rng.normal(0, 0.004 + 0.0005 * (j % 9), k)))
        o = np.r_[c[0], c[:-1]] * np.exp(rng.normal(0, 0.002, k))
        shares[f"X{j:02d}"] = _share(f"X{j:02d}", day, o, np.maximum(o, c) * 1.01, np.minimum(o, c) * 0.99, c,
                                     rng.uniform(50_000, 240_000) * rng.lognormal(0, 0.3, k) / c)
    f = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.008, k)))
    fund = _share("STW.AX", day, np.r_[f[0], f[:-1]], f * 1.004, f * 0.996, f, np.full(k, 1e6))
    return shares, fund, day


def _set(b: R.Bars, i: int, o: float | None = None, c: float | None = None) -> None:
    """Give bar i an open or a close of exactly this, inside its own range."""
    if o is not None:
        b.o[i] = o
    if c is not None:
        b.c[i] = c
    b.h[i], b.l[i] = max(b.h[i], b.o[i], b.c[i]), min(b.l[i], b.o[i], b.c[i])


def _trade(b: R.Bars, legs: list, why: str = "rule") -> dict:
    out = []
    for at, kind, part, *own in legs:
        price = own[0] if own else (b.o if kind == "open" else b.c)[at]
        out.append([int(b.day[at]), kind, float(price), part, why])
    return {"who": "specs", "row": "judged", "mk": "asx", "sym": b.ticker, "sig": int(b.day[BUY]),
            "day": int(b.day[BUY + 1]), "px": float(b.o[BUY + 1]), "stop": None, "legs": out,
            "worst": [leg[2] for leg in out]}


@pytest.fixture(scope="module")
def tiny():
    shares, fund, day = _tiny()
    name = {"P05": "X04", "P0015": "X01", "EDGE2": "X12", "EDGE10": "X07", "P7": "X15", "ONE": "X00"}
    b = {k: shares[v] for k, v in name.items()}
    e, last = BUY + 1, len(day) - 1
    _set(b["EDGE2"], e, o=2.0)
    _set(b["EDGE2"], e + 12, o=1.995)
    _set(b["EDGE10"], e, o=0.10)
    b["EDGE10"].l[e + 5] = min(b["EDGE10"].l[e + 5], 0.0990)
    b["EDGE10"].h[e + 5] = max(b["EDGE10"].h[e + 5], 0.0999)
    _set(b["ONE"], e, o=0.002)
    for i in range(e, e + 8):                                    # down to one step in small moves, never a wrong price
        _set(b["ONE"], i + 1, o=0.002 - 0.000125 * (i - e), c=0.002 - 0.000125 * (i - e + 1))
    assert b["ONE"].c[e + 8] == pytest.approx(0.001)
    b["ONE"].c[e + 8] = 0.001
    inside = float(b["P05"].l[e + 3] * 0.3 + b["P05"].h[e + 3] * 0.7)
    trades = [_trade(b["P05"], [(e + 3, "in", 0.5, inside), (e + 30, "open", 0.25), (e + 45, "close", 0.25)]),
              _trade(b["P0015"], [(e + 10, "close", 1.0)]),
              _trade(b["EDGE2"], [(e + 12, "open", 1.0)]),
              _trade(b["EDGE10"], [(e + 5, "in", 1.0, 0.0995)]),
              _trade(b["P7"], [(last, "close", 1.0)], why="end"),
              _trade(b["ONE"], [(e + 8, "close", 1.0)])]
    for gone in ("X20", "X21", "X22", "X23", "X24"):             # no bar on two of P05's sale days
        s = shares[gone]
        keep = ~np.isin(np.arange(len(day)), [e + 3, e + 30])
        shares[gone] = _share(gone, s.day[keep], s.o[keep], s.h[keep], s.l[keep], s.c[keep], s.v[keep])
    everyone = lambda bars: np.ones(len(bars.day), dtype=bool)
    m = S.build("asx", list(shares.values()), fund, day, {"judged": everyone})
    exam = S.prepare({"asx": m}, trades, groups=GROUPS, n_judged=JUDGED)
    return {"shares": shares, "fund": fund, "day": day, "trades": trades, "m": m, "exam": exam, "name": name,
            "step": S.step_charged(exam, ("specs", "judged"), {"asx": TICKS})}


def _tick(price: float) -> float:
    """The law's table, typed again here."""
    return 0.001 if price < 0.10 else 0.005 if price < 2.0 else 0.01


def _sale(price: float) -> float:
    return price / 2 if price - _tick(price) < _tick(price) else price - _tick(price)


def _by_hand(trade: dict) -> tuple[float, float]:
    """(what the trade made of A$2,500 with nothing charged, and with one step charged on every fill), as a share
    of the money put in: whole dollars and units, from the trade's own prices."""
    units, fewer = SIZE / trade["px"], SIZE / (trade["px"] + _tick(trade["px"]))
    plain = sum(part * units * price for _day, _kind, price, part, _why in trade["legs"])
    charged = sum(part * fewer * _sale(price) for _day, _kind, price, part, _why in trade["legs"])
    return plain / SIZE - 1, charged / SIZE - 1


def _each(tiny: dict) -> dict:
    """The section's line a trade, by the trade's name in the table above."""
    each, back = tiny["step"]["each"], {v: k for k, v in tiny["name"].items()}
    return {back[sym]: {k: each[k][i] for k in each} for i, sym in enumerate(each["sym"])}


def test_every_trade_is_charged_as_the_law_words_it_worked_out_by_hand(tiny):
    each, trades = _each(tiny), {t["sym"]: t for t in tiny["trades"]}
    assert len(each) == 6 == tiny["step"]["trades"], "no trade added and none dropped"
    for name, sym in tiny["name"].items():
        plain, charged = _by_hand(trades[sym])
        assert each[name]["own"] == pytest.approx(plain, abs=1e-12), name
        assert each[name]["paid"] == pytest.approx(charged, abs=1e-12), name
        assert each[name]["cost"] == pytest.approx(plain - charged, abs=1e-12) and each[name]["cost"] > 0
    # the same again as figures anybody can check on paper
    t = trades[tiny["name"]["EDGE2"]]                            # A$2.00 is "from A$2": 1c. A$1.995 is under A$2: 0.5c
    assert (t["px"], t["legs"][0][2]) == (2.0, 1.995)
    assert each["EDGE2"]["paid"] == pytest.approx((2500 / 2.01) * 1.99 / 2500 - 1, abs=1e-12)
    assert each["EDGE2"]["own"] == pytest.approx(1.995 / 2.0 - 1, abs=1e-12)
    t = trades[tiny["name"]["EDGE10"]]                           # 10c is "from 10c": 0.5c. 9.95c is under 10c: 0.1c
    assert (t["px"], t["legs"][0][2], t["legs"][0][1]) == (0.10, 0.0995, "in")
    assert each["EDGE10"]["paid"] == pytest.approx((2500 / 0.105) * 0.0985 / 2500 - 1, abs=1e-12)
    t = trades[tiny["name"]["ONE"]]                              # bought at 0.2c + 0.1c; sold at one step: half of it
    assert (t["px"], t["legs"][0][2]) == (0.002, 0.001)
    assert each["ONE"]["paid"] == pytest.approx((2500 / 0.003) * 0.0005 / 2500 - 1, abs=1e-12)
    # fewer shares: A$2,500 at 0.2c is 1,250,000 of them, at 0.3c it is 833,333
    assert 2500 / 0.003 == pytest.approx(833_333.33, abs=0.01)
    t = trades[tiny["name"]["P0015"]]                            # under two steps at the sale: half its price
    assert 0.001 < t["legs"][0][2] < 0.002
    assert each["P0015"]["paid"] == pytest.approx(0.5 * t["legs"][0][2] / (t["px"] + 0.001) - 1, abs=1e-12)
    t = trades[tiny["name"]["P7"]]                               # still open when the prices end: sold all the same
    assert t["legs"][0][0] == int(tiny["day"][-1]) and t["legs"][0][4] == "end"
    assert each["P7"]["paid"] == pytest.approx((t["legs"][0][2] - 0.01) / (t["px"] + 0.01) - 1, abs=1e-12)
    t = trades[tiny["name"]["P05"]]                              # three sales, each one step down at its own price
    assert [leg[1] for leg in t["legs"]] == ["in", "open", "close"] and all(leg[2] < 0.10 for leg in t["legs"])
    assert each["P05"]["paid"] == pytest.approx(
        sum(part * (price - 0.001) for _d, _k, price, part, _w in t["legs"]) / (t["px"] + 0.001) - 1, abs=1e-12)
    fills = tiny["step"]["fills"]
    assert (fills["buys"], fills["sales"], fills["floored"]) == (6, 8, 2), "P0015 and ONE got half their price"
    assert sum(fills["by_step"].values()) == 14 and set(fills["by_step"]) == {"0.001", "0.005", "0.01"}


def _price_at(b: R.Bars, day: int, at_open: bool) -> float:
    """A share's stored price on a day: that day's open or close, or its last close before it when it has no bar."""
    i = int(np.searchsorted(b.day, day, side="right")) - 1
    return float(b.o[i] if at_open and b.day[i] == day else b.c[i])


def test_reading_b_charges_each_similar_share_at_its_own_prices_worked_out_by_hand(tiny):
    sheet, shares, each = tiny["exam"].sheets["asx"], tiny["shares"], _each(tiny)
    back = {v: k for k, v in tiny["name"].items()}
    seen_gone = seen_bands = 0
    for i, t in enumerate(sheet.trades):
        n = int(sheet.alike.n[i])
        names = [tiny["m"].tickers[j] for j in sheet.alike.names[i][:n]]
        assert n == 20 and t["sym"] not in names
        plain = charged = 0.0
        for other in names:
            b = shares[other]
            opened = _price_at(b, t["day"], True)
            assert opened == b.o[np.searchsorted(b.day, t["day"])], "a similar share trades on the day of the buy"
            units, fewer = SIZE / n / opened, SIZE / n / (opened + _tick(opened))
            for day, kind, _price, part, _why in t["legs"]:
                now = _price_at(b, day, kind == "open")           # inside a day or at its close: their close
                seen_gone += day not in b.day
                plain += part * units * now
                charged += part * fewer * _sale(now)
        seen_bands += len({_tick(_price_at(shares[o], t["day"], True)) for o in names}) > 1
        name = back[t["sym"]]
        assert each[name]["alike"] == pytest.approx(plain / SIZE - 1, abs=1e-12), name
        assert each[name]["alike_paid"] == pytest.approx(charged / SIZE - 1, abs=1e-12), name
        assert each[name]["alike_paid"] < each[name]["alike"]
    assert seen_gone >= 2, "a similar share with no bar on a sale day was among them: its last close stood in"
    assert seen_bands >= 3, "similar shares on both sides of a line of the table, each at its own step"
    step = tiny["step"]
    lead = lambda k: step[k]["per_trade"]
    assert lead("a") == pytest.approx(np.mean([e["paid"] - e["alike"] for e in each.values()]), abs=1e-12)
    assert lead("b") == pytest.approx(np.mean([e["paid"] - e["alike_paid"] for e in each.values()]), abs=1e-12)
    assert lead("before") == pytest.approx(np.mean([e["own"] - e["alike"] for e in each.values()]), abs=1e-12)
    assert lead("a") < lead("b") and lead("a") < lead("before"), "a cost can only take away"


def test_the_three_readings_by_month_add_up_and_each_fill_is_booked_to_its_own_month(tiny):
    step, exam = tiny["step"], tiny["exam"]
    each, n = step["each"], step["trades"]
    total = lambda k: float(np.sum(each[k]))
    for key, want in (("before", total("own") - total("alike")), ("a", total("paid") - total("alike")),
                      ("b", total("paid") - total("alike_paid")),
                      ("before_fund", total("own") - total("fees") - total("fund")),
                      ("c", total("paid") - total("fees") - total("fund"))):
        months = np.array(step[key]["months"])
        assert len(months) == exam.n_months
        assert months.sum() == pytest.approx(want, abs=1e-11), key
        assert step[key]["per_trade"] == pytest.approx(want / n, abs=1e-12)
        assert step[key]["early"] + step[key]["late"] == pytest.approx(want, abs=1e-11)
        spread = months.std(ddof=1) * np.sqrt(len(months))
        assert step[key]["error"] == pytest.approx(spread / n) and step[key]["t"] == pytest.approx(want / spread)
    # before the charge these are the answer's own months, to the last bit
    cell = next(c for c in S.mark(exam)["cells"] if (c["who"], c["row"], c["place"]) == ("specs", "judged", "asx"))
    assert step["before"]["months"] == cell["months"]["lead"] and step["before_fund"]["months"] == cell["months"]["fund"]
    assert step["before"]["per_trade"] == cell["lead"]["per_trade"] and step["before"]["t"] == cell["lead"]["t"]
    # the fees are as before: C is the fund's own lead less what the step took
    took = np.array(step["before_fund"]["months"]) - np.array(step["c"]["months"])
    assert took == pytest.approx(np.array(step["before"]["months"]) - np.array(step["a"]["months"]), abs=1e-12)
    # ... and that is booked by hand, month by month: the buy's step in the month of the buy (fewer shares from then
    # on, so every month end is worth less), each sale's step in the month of that sale
    month = lambda day: int((np.datetime64(int(day), "D").astype("datetime64[M]") - np.datetime64("2019-01", "M")).astype(int))
    want, shares = np.zeros(exam.n_months), tiny["shares"]
    for t in tiny["trades"]:
        b, keep = shares[t["sym"]], t["px"] / (t["px"] + _tick(t["px"]))
        left, at, plain_then, charged_then = 1.0, month(t["day"]), 1.0, 1.0
        for day, _kind, price, part, _why in t["legs"]:
            while at < month(day):                               # the month ends it was still held over
                first = (np.datetime64("2019-01", "M") + at + 1).astype("datetime64[D]").astype(np.int64)
                last = b.c[np.searchsorted(b.day, first) - 1] / t["px"]         # the month's last close
                want[at] += left * ((last - plain_then) - (last * keep - charged_then))
                plain_then, charged_then, at = last, last * keep, at + 1
            sold, got = price / t["px"], _sale(price) / t["px"] * keep
            want[at] += part * ((sold - plain_then) - (got - charged_then))
            left -= part
    assert took == pytest.approx(want, abs=1e-12)
    assert (took > 1e-9).sum() >= 4, "the charge falls in several months"
    cost = step["cost"]
    assert cost["average"] == pytest.approx(took.sum() / n) and cost["middle"] == pytest.approx(np.median(each["cost"]))
    assert step["steps_to_zero"] == pytest.approx(step["before"]["per_trade"] / cost["average"])
    assert step["a"]["per_trade"] == pytest.approx(step["before"]["per_trade"] - cost["average"], abs=1e-12)


def test_with_steps_of_nothing_every_reading_is_the_lead_before(tiny):
    free = S.step_charged(tiny["exam"], ("specs", "judged"), {"asx": ((None, 0.0),)})
    assert free["a"]["months"] == free["before"]["months"] == free["b"]["months"]
    assert free["c"]["months"] == free["before_fund"]["months"]
    assert free["cost"]["average"] == 0 and free["steps_to_zero"] is None and free["fills"]["floored"] == 0
    with pytest.raises(ValueError, match="no price steps are known"):
        S.step_charged(tiny["exam"], ("specs", "judged"), {"nasdaq": TICKS})


def test_charging_the_step_moves_nothing_the_marking_has(tiny):
    exam = S.prepare({"asx": tiny["m"]}, tiny["trades"], groups=GROUPS, n_judged=JUDGED)
    before, lines = json.dumps(S.mark(exam), sort_keys=True), json.dumps(S.per_trade(exam), sort_keys=True)
    blind = json.dumps(S.blind_run(exam, 3), sort_keys=True)
    S.step_charged(exam, ("specs", "judged"), {"asx": TICKS})
    assert json.dumps(S.mark(exam), sort_keys=True) == before
    assert json.dumps(S.per_trade(exam), sort_keys=True) == lines, "no new column in the line a trade"
    assert json.dumps(S.blind_run(exam, 3), sort_keys=True) == blind
    assert json.dumps(S.mark(S.prepare({"asx": tiny["m"]}, tiny["trades"], groups=GROUPS, n_judged=JUDGED)),
                      sort_keys=True) == before


# -- the report, and the saved pieces of an earlier run marked again -----------

def _frames(word: str, odd: bool = False) -> dict:
    """A made-up small market for one exam's years. ``odd``: on the day one of piece 1's shares is bought none of
    that piece's other names trades, so that day is a session of the market and not of piece 1."""
    first, last = ("2017-01-02", "2024-06-28") if word == "small" else ("2009-06-01", "2018-12-31")
    frames, fund = made_up_market(n=70, first=first, last=last, seed=11)
    frames = dict(frames)
    if odd:
        shares = [R.bars_of(t, "asx", f, t, "Materials") for t, f in frames.items()]
        days = R.sessions_of(shares)
        mine = list(frames)[0::2]
        found = [t for b in shares if b.ticker in mine for t in R.trades_of(b, days, exam=word)[0]]
        bought = next(t for t in found if (t["who"], t["row"]) == ("specs", "judged"))
        day = np.datetime64(int(bought["day"]), "D")
        for name in mine:
            if name != bought["sym"]:
                f = frames[name].copy()
                at = f.index.get_loc(day)
                f.iloc[at, :4], f.iloc[at, 4] = f["Close"].iloc[at - 1], 0.0
                frames[name] = f
    frames["STW.AX"] = fund
    return frames


@pytest.fixture
def saved(monkeypatch, tmp_path):
    """plan -> two pieces saved, by a pretend commit: (word, odd) -> (the list file, the pieces' folder)."""
    def make(word: str, odd: bool = False) -> tuple[pathlib.Path, pathlib.Path]:
        monkeypatch.setattr(config, "LENS_TRIAL_FROM", config.LENS_TRIAL_FROM)
        monkeypatch.setattr(config, "LENS_TRIAL_LATE_FROM", config.LENS_TRIAL_LATE_FROM)
        lt.put_in_force(word)
        _world(monkeypatch, _frames(word, odd), [])
        monkeypatch.setattr(config, "LENS_TRIAL_BLIND_RUNS", 2)
        doc, at = lt.make_list(2, word), tmp_path / word
        for k in (1, 2):
            lt.save_piece(at, lt.run_piece(doc, k))
        lt.atomic_write(at / "universe.json", json.dumps(doc))
        return at / "universe.json", at
    return make


def _elsewhere(monkeypatch, folder: pathlib.Path, digest: str = "0123456789abcdef") -> None:
    """Today's code is another commit, and the list and its pieces were made with other settings."""
    monkeypatch.setattr(lt.rp, "code_commit", lambda: "fff9999")
    for p in (folder / "universe.json", *sorted(folder.glob("piece-*.json"))):
        doc = json.loads(p.read_text())
        doc["settings"]["digest"] = digest
        p.write_text(json.dumps(doc))


def _same_but(rep: dict, *keys) -> dict:
    out = copy.deepcopy(rep)
    out.pop("made_at")
    for k in keys:
        out.pop(k, None)
    out["run"].pop("marked_again", None)
    out["run"]["settings"] = {**out["run"]["settings"], "digest": "-"}
    return out


SECTION = re.compile(r"\n## With one price step charged\n.*?(?=\n## )", re.S)


def test_the_report_gains_one_section_and_nothing_else_moves(saved, monkeypatch):
    universe, at = saved("small")
    doc = lt.read_list(universe)
    rep = lt.pooled_report(doc, at)
    step = rep["step"]
    assert step["line"] == ["specs", "judged"] and step["ticks"] == {"asx": [list(band) for band in TICKS]}
    cell = next(c for c in rep["answer"]["cells"] if (c["who"], c["row"]) == ("specs", "judged"))
    assert step["trades"] == cell["trades"] > 5
    assert step["before"]["months"] == cell["months"]["lead"] and step["before_fund"]["months"] == cell["months"]["fund"]
    assert step["a"]["per_trade"] < step["before"]["per_trade"] and step["c"]["per_trade"] < step["before_fund"]["per_trade"]
    assert set(step["each"]) == {"sym", "bought", "px", "own", "alike", "fees", "fund", "paid", "alike_paid", "cost"}
    assert all(len(v) == step["trades"] for v in step["each"].values())
    # the line a trade the report always had is the same line: per trade, what it made
    mine = [i for i, (who, row) in enumerate(zip(rep["trades"]["who"], rep["trades"]["row"])) if (who, row) == ("specs", "judged")]
    assert [rep["trades"]["own"][i] for i in mine] == step["each"]["own"]
    assert [rep["trades"]["sym"][i] for i in mine] == step["each"]["sym"]
    assert set(rep["trades"]) == {
        "who", "row", "mk", "sym", "bought", "own", "alike", "jumpy", "alike_jumpy", "alike_year_jumpy", "dollars",
        "alike_dollars", "alike_year_dollars", "year", "alike_year", "alike_year_year", "alike_scaled", "fund", "fees",
        "worst", "worst_fees", "fund_fees", "year_lead", "timing", "days", "money_days", "alike_wrong", "similar"}
    text = "\n".join(lt.report_lines(rep))
    assert text.isascii() and text.count("## With one price step charged") == 1
    # without the key the report is the one it was, line for line; with it, one section more and one sentence changed
    old = "\n".join(lt.report_lines({k: v for k, v in rep.items() if k != "step"}))
    assert "With one price step charged" not in old and old.count("Nothing in this report charges for it.") == 1
    only = lt._only_one_charges(rep)
    assert only == ("Only the section *With one price step charged* charges for it, and it charges the "
                    f"{step['trades']:,} trades of the answer table: the count in this sentence is of every buy found, "
                    "those the marking leaves out included.")
    assert text.count(only) == 1 and SECTION.sub("", text).replace(only, "Nothing in this report charges for it.") == old
    assert "Nothing in this report charges for it." not in text
    section = SECTION.search(text).group(0)
    assert text.index("## Stops sold at the day's low") < text.index(section) < text.index("## How alike")
    for word in ("PASS", "NOT SHOWN", "TOO FEW", "NO ANSWER", "Passed", "TURNED DOWN"):
        assert word not in section, "no verdict word is printed for these rows"
    pct = lambda x, sign=True: lt._pct(x, 2, sign)
    for said in (f"| before the charge | {pct(cell['lead']['per_trade'])} | {pct(cell['lead']['error'], False)} | "
                 f"{lt._num(cell['lead']['t'], 4)} |",
                 f"| A, Specs pays, similar shares do not | {pct(step['a']['per_trade'])} | {pct(step['a']['error'], False)} | "
                 f"{lt._num(step['a']['t'], 4)} |",
                 f"| B, both pay | {pct(step['b']['per_trade'])} |",
                 f"| C, Specs pays the step, the fund does not | {pct(step['c']['per_trade'])} | "
                 f"{lt._thousands(step['c']['early'])} | {lt._thousands(step['c']['late'])} |",
                 f"What the step cost: {pct(step['cost']['average'], False)}% of the money put in a trade on average, "
                 f"{pct(step['cost']['middle'], False)}% for the middle trade",
                 f"Reading A would be at zero at {lt._num(step['steps_to_zero'], 2, sign=False)} steps a side (the lead "
                 "before the charge divided by the cost of one step a side).",
                 "0.1c under 10c, 0.5c from 10c to under A$2, 1c from A$2",
                 f"the {step['trades']:,} trades of the answer table",
                 "| month | before the charge | A | B | fund, before | C |", *lt.STEP_WORDS["read"],
                 lt.STEP_WORDS["full"], lt.STEP_WORDS["adjusted"], lt.STEP_WORDS["sale"]):
        assert said in section, said
    assert len(re.findall(r"^\| 20\d\d-\d\d \|( -?\d+\.\d{6} \|){5}$", section, re.M)) == len(rep["answer"]["months"])
    # the exams that are not small or early have no such section
    assert lt.REMARKED == ("small", "early")
    assert "MARKED AGAIN" not in text and "marked_again" not in rep["run"]


@pytest.mark.parametrize("word, odd", [("small", False), ("early", True)])
def test_remark_marks_the_saved_pieces_of_another_commit_and_other_settings(word, odd, saved, monkeypatch, capsys):
    universe, at = saved(word, odd)
    first = lt.pooled_report(lt.read_list(universe), at)             # as the run itself pooled them
    assert ("found_again" in first) == odd
    _elsewhere(monkeypatch, at)
    doc = lt.read_list(universe)
    with pytest.raises(Refused) as e:                                # the pool will not have them ...
        lt.pooled_report(doc, at)
    assert len(e.value.problems) == 2 and "this code's commit is 'fff9999', the list's is 'abc1234'" in e.value.problems
    monkeypatch.setattr(config, "LENS_TRIAL_FROM", "2019-01-01")     # a new process: the exam's years not yet in force
    monkeypatch.setattr(config, "LENS_TRIAL_LATE_FROM", "2023-01-01")
    out = at.parent / f"{word}-again"
    assert lt.main(["remark", "--universe", str(universe), "--pieces", str(at), "--out", str(out)]) == 0
    said = capsys.readouterr().out
    assert (f"marking again, no download: exam {word}, 2 pieces made by commit abc1234 with settings 0123456789abcdef; "
            "this code is commit fff9999 with settings ") in said
    again = json.loads((out / "lens_trial.json").read_text())
    ours = lt.settings()["digest"]
    assert again["run"]["marked_again"] == {"commit": "fff9999", "settings": ours}
    assert again["run"]["commit"] == "abc1234" and again["run"]["settings"]["digest"] == "0123456789abcdef"
    # ... and marked again they give that run's own figures, every one, and the same charged step
    was = _null(json.loads(json.dumps(first, default=lt.rp._scalar)))
    assert _same_but(again) == _same_but(was), "the whole report but the note that it was marked again"
    assert again["blind"]["each"] == was["blind"]["each"] and again["trades"]["sym"] == was["trades"]["sym"]
    assert again["step"]["a"]["months"] == was["step"]["a"]["months"]
    assert again["step"]["b"]["months"] == was["step"]["b"]["months"]
    assert again["step"]["each"]["paid"] == was["step"]["each"]["paid"]
    if odd:
        assert again["run"]["markets"]["asx"]["found_again"] == [1] and "first_way" in again
        assert again["found_again"]["asx"]["trades"] == was["found_again"]["asx"]["trades"]
    text = (out / "report.md").read_text()
    assert text.isascii() and text.rstrip("\n") in said
    assert ("- **MARKED AGAIN**: no price was downloaded for this report. The saved pieces of an earlier run (made by "
            f"commit abc1234 with settings 0123456789abcdef) are marked again here by this code (commit fff9999, "
            f"settings {ours}).") in text
    assert text.index("MARKED AGAIN") < text.index("## In short") < text.index("## With one price step charged")
    if word == "early":
        assert text.startswith("# The small end of the ASX, buys 2011-01-01 to 2018-12-31\n")
        assert again["answer"]["months"][0] == "2011-01" and len(again["answer"]["months"]) == 96
        assert "| against the index fund, after fees | lead % a trade | before 2015-01 $k | from 2015-01 $k |" in text


def test_a_lead_that_rounds_to_nothing_keeps_its_sign_and_a_lead_under_zero_needs_no_step():
    """Two things the section must not say: a bare "0.00" over "reading B is at zero or under", and "at zero at
    -0.25 steps a side" where the lead before the charge was never above zero."""
    assert lt._pct_fine(0.0396) == "+3.96" and lt._pct_fine(-0.1294) == "-12.94" and lt._pct_fine(None) == "-"
    assert lt._pct_fine(0.0) == "0.00" and lt._pct_fine(float("nan")) == "-"
    assert lt._pct_fine(-0.000001) == "-0.0001" and lt._pct_fine(0.00000012) == "+0.00001"
    assert lt._pct_fine(-1e-12) == "0.000000", "past six places it is nothing"
    line = lambda x: {"per_trade": x, "error": 0.01, "t": x / 0.01, "early": x, "late": x, "months": [x, x]}
    step = {"line": ["specs", "judged"], "trades": 2, "ticks": {"asx": [list(band) for band in TICKS]}, "floor": 0.5,
            "fills": {"buys": 2, "sales": 2, "floored": 0, "by_step": {"0.001": 4}},
            "before": line(0.05), "a": line(-0.01), "b": line(-0.000001), "before_fund": line(0.02), "c": line(-0.03),
            "cost": {"average": 0.06, "middle": 0.05, "quarter": 0.04, "three_quarters": 0.07},
            "alike_cost": {"average": 0.03, "middle": 0.02}, "steps_to_zero": 0.05 / 0.06}
    rep = {"step": step, "answer": {"months": ["2019-01", "2019-02"], "late_from": 1}, "run": {}}
    text = "\n".join(lt._step_charged(rep))
    assert "| B, both pay | -0.0001 | 1.00 | -0.0001 |" in text and "reading B is at zero or under" in text
    assert "Reading A would be at zero at 0.83 steps a side" in text
    step["before"], step["steps_to_zero"] = line(-0.015), -0.015 / 0.06
    text = "\n".join(lt._step_charged(rep))
    assert "steps a side" not in text.split("What the step cost", 1)[1].split("In reading B", 1)[0]
    assert ("The lead before the charge is already at zero or under, so reading A is there with no step charged at "
            "all.") in text
    step["before"], step["steps_to_zero"] = line(0.0), 0.0
    assert "already at zero or under" in "\n".join(lt._step_charged(rep))


def _without_the_word(folder: pathlib.Path) -> None:
    """The pieces as the morning run of 28 Dec wrote them: the exam's word in the list alone, not in a piece's head."""
    for path in sorted(folder.glob("piece-*.json")):
        head = json.loads(path.read_text())
        assert head.pop("exam") in ("small", "early")
        path.write_text(json.dumps(head))


@pytest.mark.parametrize("word", ["small", "early"])
def test_remark_takes_pieces_whose_heads_do_not_carry_the_exams_word(word, saved, monkeypatch, tmp_path, capsys):
    """Run 52202714503 (the morning's, commit b99bb06) wrote "exam" into its list only; its pieces have no such key,
    and read as the four-way test's. Marked again they are of the list's own exam; the pool refuses them as ever, and
    a piece that NAMES another exam is refused by both."""
    universe, at = saved(word)
    doc = lt.read_list(universe)
    whole = lt.pooled_report(doc, at)
    bare = tmp_path / "bare"
    shutil.copytree(at, bare)
    _without_the_word(bare)
    assert all("exam" not in json.loads(p.read_text()) for p in bare.glob("piece-*.json"))
    want = [f"piece {k} of 2 sat the exam 'four', not {word!r}" for k in (1, 2)]
    assert refused_plain(doc, bare) == want, "the plain pool is as strict as it was"
    with pytest.raises(Refused) as e:
        lt.gather(doc, bare)
    assert e.value.problems == want
    _elsewhere(monkeypatch, bare)
    universe = bare / "universe.json"
    doc = lt.read_list(universe)
    again = lt.pooled_report(doc, bare, again=True)
    plain = lambda rep: _same_but(_null(json.loads(json.dumps(rep, default=lt.rp._scalar))))
    assert plain(again) == plain(whole), "every figure of the run's own report, the charged step included"
    assert again["step"]["trades"] == whole["step"]["trades"] > 0
    out = tmp_path / "out"
    assert lt.main(["remark", "--universe", str(universe), "--pieces", str(bare), "--out", str(out)]) == 0
    assert "MARKED AGAIN" in capsys.readouterr().out and (out / "report.md").exists()
    # a head that names another exam is still refused, marked again or not
    for other in ("four", "bands", "early" if word == "small" else "small"):
        head = json.loads((bare / "piece-02.json").read_text())
        (bare / "piece-02.json").write_text(json.dumps({**head, "exam": other}))
        with pytest.raises(Refused) as e:
            lt.pooled_report(doc, bare, again=True)
        assert e.value.problems == [f"piece 2 of 2 sat the exam {other!r}, not {word!r}"]


def _null(x):
    """A report as its file gives it back: a figure that is no number is written as null."""
    if isinstance(x, dict):
        return {k: _null(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_null(v) for v in x]
    return None if isinstance(x, float) and x != x else x


def test_remark_still_refuses_what_is_not_a_whole_run_of_small_or_early(saved, monkeypatch, tmp_path, capsys):
    universe, at = saved("small")
    _elsewhere(monkeypatch, at)
    doc = lt.read_list(universe)

    def refused(folder: pathlib.Path, list_doc: dict = doc) -> list[str]:
        with pytest.raises(Refused) as e:
            lt.pooled_report(list_doc, folder, again=True)
        return e.value.problems

    def copy_of(name: str) -> pathlib.Path:
        to = tmp_path / name
        shutil.copytree(at, to)
        return to

    lt.pooled_report(doc, at, again=True)                           # whole, it is marked
    gone = copy_of("gone")
    (gone / "piece-02.npz").unlink()
    assert refused(gone) == ["piece 2 of 2 is missing (piece-02.npz)"]
    twice = copy_of("twice")
    for end in ("json", "npz"):
        shutil.copy(twice / f"piece-01.{end}", twice / f"piece-02.{end}")
    assert "piece 2 of 2 says it is piece 1: the same piece twice" in refused(twice)
    torn = copy_of("torn")
    (torn / "piece-01.npz").write_bytes((torn / "piece-01.npz").read_bytes()[:-40])
    assert refused(torn)[0].startswith("piece 1 of 2 cannot be read (")
    stray = copy_of("stray")
    shutil.copy(stray / "piece-01.json", stray / "piece-03.json")
    assert "piece-03.json: not a piece of this run of 2" in refused(stray)
    # a piece of another list, and a piece that is not of the list's own commit or settings
    for key, value, why in (("listed_at", "2026-12-01T00:00:00Z", "was made for another list ("),
                            ("commit", "b99bb06", "ran on commit b99bb06, not abc1234"),
                            ("settings", {"digest": "f" * 16, "rulesets": {}}, "ran on other settings (")):
        other = copy_of(f"other-{key}")
        head = json.loads((other / "piece-02.json").read_text())
        head[key] = value
        (other / "piece-02.json").write_text(json.dumps(head))
        assert any(p.startswith(f"piece 2 of 2 {why}") for p in refused(other)), key
    # the list changed by hand
    edited = json.loads(universe.read_text())
    edited["markets"]["asx"]["names"].pop()
    (tmp_path / "edited.json").write_text(json.dumps(edited))
    assert lt.main(["remark", "--universe", str(tmp_path / "edited.json"), "--pieces", str(at), "--out", str(tmp_path / "o")]) == 2
    assert "the list file was changed after it was made" in capsys.readouterr().out
    # any other exam's pieces: only small and early are marked again
    for word in ("halt", "bands", "four", "halt-early"):
        (tmp_path / "word.json").write_text(json.dumps({**json.loads(universe.read_text()), "exam": word}))
        assert lt.main(["remark", "--universe", str(tmp_path / "word.json"), "--pieces", str(at), "--out", str(tmp_path / "o")]) == 2
        assert f"only the saved pieces of the exams small and early are marked again, and this list was made for the exam {word!r}" \
            in capsys.readouterr().out
        with pytest.raises(Refused) as e:
            lt.pooled_report({**doc, "exam": word}, at, again=True)
        assert e.value.problems == ["only the saved pieces of the exams small and early are marked again, and this "
                                    f"list was made for the exam {word!r}"]
    assert not (tmp_path / "o").exists(), "a refusal writes nothing"
    # and without the word "again" the pool is as strict as it was
    assert "this code's commit is 'fff9999', the list's is 'abc1234'" in refused_plain(doc, at)


def refused_plain(doc: dict, folder: pathlib.Path) -> list[str]:
    with pytest.raises(Refused) as e:
        lt.pool(doc, folder)
    return e.value.problems


def test_only_the_new_command_takes_another_commits_pieces():
    src = (ROOT / "scanner" / "lens_trial.py").read_text(encoding="utf-8")
    assert src.count("again=True") == 1, "pooled_report(..., again=True) is called by remark alone"
    assert "def _cmd_pool(a) -> None:\n    doc = read_list(a.universe)\n    put_in_force(exam_of(doc))\n    report = " \
           "pooled_report(doc, a.pieces, a.workers if a.workers > 0 else vp.default_workers())\n" in src
