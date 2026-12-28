"""The small end of the ASX takes the same exam (28 Dec 2026, "Judge number 2").

The pass mark is docs/DECISIONS_2026-10-14.md, "the small end of the ASX takes the
same exam", pushed before the test was built. What is pinned here: its numbers are
config's, Specs' cards are the ones its own replay finds, a small share is what the
pass mark says it is, and the exam of 23 December is not moved by any of it.
SIMULATION ONLY: no trade path reads any of this.
"""

from __future__ import annotations

import pathlib

import numpy as np
import pandas as pd
import pytest

from scanner import config, lens_trial as lt, lens_trial_rules as R, spec_backtest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _law() -> str:
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    law = text.split("\n## 28 Dec 2026: the small end of the ASX takes the same exam\n", 1)[1].split("\n## ", 1)[0]
    return " ".join(law.replace("*", "").split())


def test_every_number_is_the_one_the_pass_mark_states():
    law, c = _law(), config
    least, most = c.LENS_TRIAL_SMALL_DOLLARS
    for sentence in (
            f"an average of A${least:,.0f} to under A${most:,.0f} traded a day over the last "
            f"{c.LENS_TRIAL_DOLLAR_SESSIONS} sessions",
            f"A${most:,.0f} is the bot's own floor",
            "The ASX alone",
            f"sold at the open after {c.LENS_TRIAL_SMALL_SPECS_HOLD} daily prices held",
            f"hold the {c.LENS_TRIAL_STRONGEST_N} small shares that rose most from {c.LENS_TRIAL_STRONGEST_FROM} to "
            f"{c.LENS_TRIAL_STRONGEST_TO} sessions ago",
            "Three contestants in one place is three chances to be lucky",
            f"{c.LENS_TRIAL_BLIND_RUNS} blind runs marked first, and more than {c.LENS_TRIAL_BLIND_MAX_PASSES} passing",
            f"under {c.LENS_TRIAL_MIN_MONTHS} months with something held",
            f"the average of the {c.LENS_TRIAL_ALIKE_N} nearest small shares",
            f"A${c.VIVEK_BOT_POSITION_NOTIONAL:,.0f} a trade",
            f"a stop {c.VIVEK_BOT_MIN_STOP_PCT:g}% to {c.VIVEK_BOT_MAX_STOP_PCT:g}% under the price paid",
            f"{c.LENS_TRIAL_MIN_SESSIONS} sessions of prices"):
        assert sentence in law, sentence
    assert c.LENS_TRIAL_SMALL_MARKETS == ("asx",)
    assert most == c.VIVEK_BOT_MIN_ADV["asx"], "the band ends where the bot's own floor begins"
    assert c.VIVEK_BOT_POSITION_NOTIONAL / least == pytest.approx(1 / 20), "a twentieth of a usual day"
    # Specs' run of days and its longest wait are its own replay's
    assert c.LENS_TRIAL_SMALL_SPECS_STREAK == spec_backtest.DEDUPE_BARS
    assert c.LENS_TRIAL_SMALL_SPECS_HOLD == spec_backtest.TRACK_BARS
    assert c.LENS_TRIAL_SMALL_TICKS is c.VIVEK_ASSUMED_TICK_SIZE["asx"]


def test_who_sits_it():
    groups, judged = lt.groups_of("small")
    assert groups[:judged] == (("specs", "judged"), ("ignition", "judged"), ("strongest", "judged"))
    assert set(groups[judged:]) == {("specs", "grade_b"), ("specs", "any_turnover")}
    assert {(who, row) for who, (_, rows) in R.SMALL_SCREENS.items() for row in rows} | {("strongest", "judged")} == set(groups)
    assert lt.markets_of("small") == ("asx",) and lt.markets_of("four") == tuple(config.LENS_TRIAL_MARKETS)
    assert lt.exam_of({}) == "four", "a list made before 28 December is the four-way test's"


def _penny(seed: int, days: int = 900) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    r, v = rng.normal(0.0003, 0.045, days), rng.lognormal(0, 0.6, days)
    spike = rng.random(days) < 0.02
    v, r = np.where(spike, v * rng.uniform(4, 12, days), v), np.where(spike, np.abs(r) + 0.08, r)
    c = 0.12 * np.exp(np.cumsum(r))
    o = np.r_[c[0], c[:-1]] * np.exp(rng.normal(0, 0.01, days))
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.02, "Low": np.minimum(o, c) * 0.98, "Close": c,
                         "Volume": v * 1e6}, index=pd.bdate_range("2019-01-01", periods=days))


def test_specs_cards_are_the_ones_its_own_replay_finds():
    """Same days, same grade, same stop and target as scanner/spec_backtest.py, which the page's evidence is built
    with: the exam must not judge a Specs of its own making."""
    cards = 0
    for seed in range(12):
        frame = _penny(seed)
        b = R.bars_of("PNY.AX", "asx", frame)
        ours: dict = {}
        for s in R.specs_signals(b, R._frame(b)):
            ours.setdefault((str(b.day[s.i].astype("datetime64[D]")), s.stop, s.targets), set()).add(s.row)
            assert (s.scale, s.done, s.hold) == ((1.0,), s.targets[0], config.LENS_TRIAL_SMALL_SPECS_HOLD)
        theirs = {(s["date"], float(s["stop"]), (float(s["target"]),)):
                  {"judged", "any_turnover"} if s["grade"] in ("A+", "A") else {"grade_b"}
                  for s in spec_backtest.replay_ticker("PNY.AX", frame.rename_axis("Date").reset_index(), "asx")
                  if s["grade"] in ("A+", "A", "B")}
        assert ours == theirs
        cards += len(ours)
    assert cards >= 12, "the made-up shares must give the screen something to find"


@pytest.mark.parametrize("dollars, judged, any_turnover", [
    (49_000, False, False), (50_000, True, True), (249_000, True, True), (250_000, False, True), (5e6, False, True)])
def test_a_small_share_is_one_inside_the_band(dollars, judged, any_turnover):
    days = 300
    price = 0.02                                             # no price floor: the bot's is 5 cents
    b = R.Bars("S.AX", "asx", "", "", np.arange(days, dtype=np.int64), *(np.full(days, price),) * 4,
               np.full(days, dollars / price))
    can = R.can_buy_of("asx", "small")
    assert (bool(can["judged"](b)[-1]), bool(can["grade_b"](b)[-1]), bool(can["any_turnover"](b)[-1])) == (
        judged, judged, any_turnover)
    assert not can["judged"](b)[config.LENS_TRIAL_MIN_SESSIONS - 2], "250 sessions of prices first"
    four = R.can_buy_of("asx", "four")
    assert set(four) == {"judged", "own_floors"} and four["judged"] is R.buyable, "the exam of 23 December is as it was"
