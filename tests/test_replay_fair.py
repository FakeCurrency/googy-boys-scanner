"""The replay's two fairer opponents (scanner/replay_fair.py, 23 Dec 2026):
another share of the same market bought the SAME day, and the same share bought
LATER. Made-up prices only; nothing reaches the network.
"""

from __future__ import annotations

import pytest

from scanner import config
from scanner import replay_fair as rf
from scanner import replay_noise as rn
from scanner import vivek_parity as vp

from tests.test_decision_replay import W1R, _series

pytestmark = pytest.mark.risk

WARM, SIGNAL, BARS = config.VIVEK_MIN_HISTORY, 260, 420
DRAW = rn._draw_trade


def _name(sym: str, wobble: float = 1.0, signal: bool = False, n: int = BARS) -> vp.SymbolSeries:
    """A share that swaps between 100 and 100 + ``wobble`` every bar, inside its stop and first target."""
    s = _series(sym, signals=[(SIGNAL, W1R, "A+", "weekly")] if signal else (), n=n)
    s.c[1::2] += wobble
    return s


def _book(series: list) -> list[dict]:
    return vp.run_book(series)["taken"]


def _spied(monkeypatch, series: list, taken: list[dict], **kw) -> tuple[dict, list]:
    """(the result, [(symbol, signal bar)] of every draw it bought, in order)."""
    bought: list = []
    monkeypatch.setattr(rn, "_draw_trade", lambda tr, s, j, rules: bought.append((s.symbol, j)) or DRAW(tr, s, j, rules))
    return rf.fair_opponents(series, taken, **kw), bought


def test_the_same_day_buys_other_names_and_later_buys_the_same_one_after_the_signal(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_PARITY_FAIR_LATER_FROM", 100)
    monkeypatch.setattr(config, "VIVEK_PARITY_RANDOM_WINDOW_BARS", 124)
    others = [_name(f"N{i:02d}", 0.5 + 0.1 * i) for i in range(15)]
    ss = [_name("PICK", signal=True), *others]
    res, bought = _spied(monkeypatch, ss, _book(ss))
    n = config.VIVEK_PARITY_RANDOM_DRAWS
    assert len(bought) == 3 * n and all(res[k]["left_out"] == 0 for k in res)
    alike, anyone, later = bought[:n], bought[n:2 * n], bought[2 * n:]
    assert {j for _s, j in alike + anyone} == {SIGNAL} and "PICK" not in {s for s, _j in alike + anyone}
    # a third of the fifteen: the five whose daily moves are nearest the pick's own 1.0
    assert {s for s, _j in alike} == {"N03", "N04", "N05", "N06", "N07"} and len({s for s, _j in anyone}) > 7
    assert set(later) <= {("PICK", SIGNAL + k) for k in range(100, 125)} and len(set(later)) > 9


def test_nothing_after_the_signal_decides_who_the_opponents_are(monkeypatch):
    def run(after: float):
        ss = [_name("PICK", signal=True), *(_name(f"N{i:02d}", 0.5 + 0.1 * i) for i in range(12))]
        taken = _book(ss)
        for i, s in enumerate(ss):                       # another future for every name: jumpier, then unsold
            s.c[SIGNAL + 1::2] *= 1 + after * (i + 1)
            s.adv[SIGNAL + 1:] = 0.0 if after else 1e8
        return _spied(monkeypatch, ss, taken)[1]
    assert run(0.0) == run(0.02)


@pytest.mark.parametrize("spoil", ["thin", "cheap", "young", "no_next_open", "never_moved"])
def test_a_name_the_bot_could_not_have_bought_is_never_the_opponent(monkeypatch, spoil):
    bad = _name("BAD", n=SIGNAL + 1 if spoil == "no_next_open" else BARS)
    if spoil == "thin":
        bad.adv[:] = config.VIVEK_BOT_MIN_ADV["nasdaq"] - 1
    elif spoil == "cheap":
        for x in (bad.o, bad.h, bad.l, bad.c):
            x *= (config.VIVEK_BOT_MIN_PRICE["nasdaq"] * 0.9) / 101
    elif spoil == "young":
        bad.days = bad.days + (SIGNAL - WARM + 1)        # its bar for the signal day is WARM - 1
    elif spoil == "never_moved":
        bad.c[:] = 100.0
    ss = [_name("PICK", signal=True), bad, *(_name(f"N{i}") for i in range(5))]
    _res, bought = _spied(monkeypatch, ss, _book(ss))
    assert "BAD" not in {s for s, _j in bought} and {"N0", "N1"} <= {s for s, _j in bought}


def test_a_rule_that_only_rides_the_market_adds_nothing_and_one_that_knows_its_name_does():
    """Six months, one trade each. The whole market runs through its targets:
    the picks made money and beat nobody. Only the picks run: they beat both."""
    def six(everyone: bool) -> dict:
        ss = []
        for m in range(6):
            for i in range(6):
                s = _series(f"M{m}N{i}", n=640, signals=[(SIGNAL + 31 * m, W1R, "A+", "weekly")] if i == 0 else ())
                s.c[1::2] += 1.0
                if everyone or i == 0:
                    k = slice(SIGNAL + 31 * m + 2, SIGNAL + 31 * m + 4)
                    s.h[k], s.c[k] = 140.0, 135.0
                    s.o[k.stop:], s.h[k.stop:], s.l[k.stop:], s.c[k.stop:] = 100.0, 101.0, 99.0, 100.0
                ss.append(s)
        for m in range(6):                               # each month's own six names are the only ones trading
            for s in ss[6 * m: 6 * m + 6]:
                s.adv[: SIGNAL + 31 * m - 3] = s.adv[SIGNAL + 31 * m + 4:] = 0.0
        taken = _book(ss)
        assert len(taken) == 6 and all(t["realized_r"] > 0 for t in taken)
        return rf.fair_opponents(ss, taken)
    with_it, alone = six(True), six(False)
    a, b = with_it["alike"]["overall"], alone["alike"]["overall"]
    assert a["real_r"] == a["other_r"] > 0 and a["edge"] == 0.0 and a["p_by_month"] == 1.0
    assert b["n"] == 6 and b["edge"] > 1.0 and b["p_by_month"] == 0.0 and b["band"][0] > 0
    assert alone["later"]["overall"]["edge"] > 1.0       # bought later, the run is over


def test_a_trade_without_enough_others_or_later_days_is_left_out_and_said(monkeypatch):
    ss = [_name("PICK", signal=True, n=SIGNAL + 12), *(_name(f"N{i}") for i in range(4))]
    res = rf.fair_opponents(ss, _book(ss))
    assert {k: (v["left_out"], v["overall"]["n"]) for k, v in res.items()} == {
        "alike": (1, 0), "any": (1, 0), "later": (1, 0)}
    text = "\n".join(rf.fair_lines({"versus": {"fair": res}}))
    assert "Trades left out for want of other shares or later days" in text
    assert text.count("cannot tell") == 2 and "nan" not in text and "None" not in text


def test_the_draws_belong_to_the_trade_not_to_the_order_of_the_list(monkeypatch):
    ss = [_name("PICK", signal=True), *(_name(f"N{i:02d}", 0.5 + 0.1 * i) for i in range(12))]
    first, second = _spied(monkeypatch, ss, _book(ss))
    again, third = _spied(monkeypatch, ss[::-1], _book(ss))
    assert second == third and first == again


def test_the_section_prints_the_opponents_and_answers_in_words():
    def block(edge, p, jump=None):
        return {"n": 9, "real_r": 0.03, "real_r_house": 0.06, "other_r": 0.03 - edge, "other_r_house": 0.06 - edge,
                "edge": edge, "edge_house": edge, "band": [-0.01, 0.05], "p_by_month": p, "jumpiness_pct": jump}

    def report(alike, later):
        fair = {"alike": alike, "any": block(0.04, 0.0, [1.8, 2.7]), "later": later}
        return {"versus": {"fair": {k: {"draws_per_trade": 20, "left_out": 0, "overall": b, "by_market": {"asx": b}}
                                    for k, b in fair.items()}}}
    text = "\n".join(rf.fair_lines(report(block(0.005, 0.38, [1.8, 1.9]), block(0.05, 0.02))))
    assert "| the pick | another share about as jumpy, same day | overall | 9 | +0.030 (+0.060) | +0.025 (+0.055) | " \
           "+0.005 (+0.005) | -0.010..+0.050 | 0.38 | 1.8% / 1.9% |" in text
    assert "a share about as jumpy, bought the same day? no." in text and "the same share, bought later? yes." in text
    # a better average with a good P is needed, and a worse average is never a yes
    worse = "\n".join(rf.fair_lines(report(block(-0.01, 0.0), block(0.05, 0.11))))
    assert worse.count("? no.") == 2 and "? yes." not in worse
    assert rf.fair_lines({}) == [] and text.isascii()


def test_the_replays_report_carries_it(monkeypatch):
    ss = [_name("PICK", signal=True), *(_name(f"N{i}") for i in range(6))]
    cov = {"universe": 7, "symbols": 7, "status": "ok"}
    report = vp.run_parity(["nasdaq"], None, "10y", run_variants=False, loaded={"nasdaq": (ss, cov)})
    assert report["versus"]["fair"]["alike"]["overall"]["n"] == 1
    text = vp.summary_markdown(report)
    assert text.index("### Versus random timing") < text.index("### The pick and the day") < text.index("### By market")
