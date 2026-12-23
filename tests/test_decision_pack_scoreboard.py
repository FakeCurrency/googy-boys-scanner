"""The decision pack's honest scoreboard (game plan phase 3, 2026-12-22).

REPORT ONLY, all of it: computed at read time from the rows as they stand,
nothing stamped, nothing read by a trade path, the frozen register untouched.

  * "closes plus open rows" beside every rules-closes figure (closes alone
    leave the runners out)
  * each cycle three ways: R, dollars as sized, dollars at equal risk
  * mean R by score, by rank third and by forming trigger bar
  * R net of an ASSUMED broker minimum fee, and what whole units and ASSUMED
    ticks do to a row (unverified tables in scanner.config; no broker chosen)
  * the re-entry record
  * whose rules the committed replay summary ran
  * the fill and close stamps another lane writes (resting_stop, stop_bar,
    fill_bar / post_bell / next_open, sma_window), read when a row has them

Every figure is checked on a small fixture book whose arithmetic is written
out beside it, so a wrong number fails here and not in front of the owner.
"""
from __future__ import annotations

import io
import json
import pathlib
import re
import statistics

import pytest

from scanner import config
from tests.test_decision_pack import SCRIPT, _book, _open, _row, dp
from tests.test_decision_pack_readouts import _archive, _stop

ROOT = pathlib.Path(__file__).resolve().parents[1]

FEES = {"asx": 6.0, "nasdaq": 1.0, "crypto": 0.0}
TICKS = {"asx": ((0.10, 0.001), (2.00, 0.005), (None, 0.01)), "nasdaq": ((None, 0.01),)}
BPS = {"asx": 2.0, "nasdaq": 1.0, "crypto": 6.0, "default": 2.0}


@pytest.fixture
def assumed(monkeypatch):
    """The tables as shipped, pinned for the arithmetic below (a test that
    asks what the shipped values ARE reads config itself)."""
    monkeypatch.setattr(dp.config, "VIVEK_ASSUMED_BROKER_MIN_FEE", dict(FEES))
    monkeypatch.setattr(dp.config, "VIVEK_ASSUMED_TICK_SIZE", dict(TICKS))
    monkeypatch.setattr(dp.config, "VIVEK_COMMISSION_BPS", dict(BPS))
    monkeypatch.setattr(dp.config, "VIVEK_COSTS_ENABLED", True)
    monkeypatch.setattr(dp.config, "VIVEK_BOT_POSITION_NOTIONAL", 2_500)
    monkeypatch.setattr(dp.config, "VIVEK_PACK_EQUAL_RISK_PCT", 10.0)
    monkeypatch.setattr(dp.config, "VIVEK_PACK_MIN_N", 20)
    monkeypatch.setattr(dp.config, "VIVEK_PACK_COARSE_TICK_R", 0.10)
    monkeypatch.setattr(dp.config, "VIVEK_BOT_REENTRY_COOLDOWN_DAYS", 7)
    monkeypatch.setattr(dp.config, "VIVEK_BOT_CYCLE_TAG", "hc4-3")


def _printed(root):
    buf = io.StringIO()
    assert dp.main([], root=str(root), out=buf) == 0
    return buf.getvalue()


def _line(text, start):
    """The one printed line starting with `start`."""
    (line,) = [ln for ln in text.splitlines() if ln.startswith(start)]
    return line


def _section(text, header):
    """The lines under the `## header...` line, up to the next section."""
    return text.split(f"\n## {header}", 1)[1].split("\n## ", 1)[0]


# -- closes plus open rows (#0, #12) -------------------------------------------

def test_an_open_row_counts_booked_plus_open_and_a_closed_row_its_realised_r():
    runner = _open("RUN", "2026-11-04", realized_r=0.4, unreal_r=0.5)
    assert dp.book_r(runner) == pytest.approx(0.9)
    # 112 closed rows in the live book still carry the unreal_r of their last
    # open day: a close counts its realised R and nothing else
    stale = _row("OLD", -1.0, "stop", unreal_r=0.7)
    assert dp.book_r(stale) == -1.0


def test_closes_plus_open_adds_the_open_rows_and_leaves_hand_closes_out():
    closed = [_row("A", -1.0, "stop"), _row("B", 0.5, "time"), _row("H", 3.0, "manual")]
    opn = [_open("RUN", "2026-11-04", realized_r=0.4, unreal_r=0.5)]
    rows = dp.closes_plus_open(closed, opn)
    assert [r["symbol"] for r in rows] == ["A", "B", "RUN"]
    s = dp.spread(rows, dp.book_r)
    assert (s["n"], s["total"], s["avg"]) == (3, 0.4, 0.133)
    # the standard error of the mean: SAMPLE sd / sqrt n
    assert s["se"] == round(statistics.stdev([-1.0, 0.5, 0.9]) / 3 ** 0.5, 3) == 0.578
    assert dp.spread(rows[:1])["se"] is None, "one row has no standard error"
    assert dp.spread([]) == {"n": 0, "total": 0.0, "avg": None, "se": None}
    assert dp.fig(s) == "n=3   avg +0.133R (se 0.578R)"
    assert dp.fig(dp.spread(rows[:1])) == "n=1   avg -1.000R (se -)"
    assert dp.fig(dp.spread([])) == "n=0"


def test_the_headline_carries_it_per_cycle_and_lists_a_cycle_with_only_open_rows():
    closed = [_row("A", -1.0, "stop"), _row("H", 3.0, "manual")]
    opn = [_open("NEW", "2026-12-22", unreal_r=0.25, cycle="hc4-3")]
    h = dp.headline(closed, opn)
    assert (h["with_open"]["n"], h["with_open"]["avg"]) == (2, -0.375)
    assert list(h["by_cycle"]) == ["hc4-1", "hc4-3"]
    new = h["by_cycle"]["hc4-3"]
    assert new["rules"]["n"] == 0 and new["hand"]["n"] == 0 and new["with_open"]["avg"] == 0.25
    assert h["by_cycle"]["hc4-1"]["with_open"]["n"] == 1, "the hand close is not in it"
    assert h["by_cycle"]["hc4-1"]["hand"]["n"] == 1
    # the closed rows alone: the rules closes, as before
    old = dp.headline(closed)
    assert old["with_open"]["n"] == old["rules"]["n"] == 1 and old["all"]["n"] == 2


def test_the_pack_prints_it_beside_every_rules_closes_figure(tmp_path):
    closed = [_row("A", -1.0, "stop"), _row("B", 0.5, "time"), _row("H", 3.0, "manual")]
    opn = [_open("RUN", "2026-10-01", realized_r=0.4, unreal_r=0.5, cycle="hc4-1",
                 timeframe="3D", tp1_hit=True),
           _open("NEW", "2026-12-22", unreal_r=0.25, cycle="hc4-3")]
    text = _printed(_book(tmp_path, closed, opn))
    tail = "| closes + open n=3   avg +0.133R (se 0.578R)"
    # the headline: the whole book, then each cycle
    assert re.search(r"^closes \+ open n=4\s+\+0\.65R\s+avg \+0\.163R \(se 0\.410R\)  \(the rules closes "
                     r"plus every open row at booked \+ open R: a mark, not a result\)$", text, re.M), text[:900]
    assert _line(text, "  cycle hc4-1   rules n=2 ").endswith(tail)
    assert _line(text, "  cycle hc4-3   rules n=0 | hand n=0 ").endswith("| closes + open n=1   avg +0.250R (se -)")
    # the hc4-1 section: the cycle, then every cut of it
    assert _line(text, "  all                 closed n=2 ").endswith(tail)
    for cut in ("  cell   3D reclaim   open  1 at  +0.90R (booked +0.40R) | closed n=2 ",
                "  market asx          open  1 at  +0.90R (booked +0.40R) | closed n=2 ",
                "  grade  A+           open  1 at ", "  level  3d           open  1 at "):
        assert _line(text, cut).endswith(tail), cut
    # the live book by market / cell / level: every cycle's rows
    live = _section(text, "Live book by market / cell / level")
    assert ("  market asx          all n=3     +2.50R  avg +0.833R  win 67% | rules n=2     -0.50R  "
            "avg -0.250R  win 50% | closes + open n=4   avg +0.163R (se 0.410R)") in live
    # a cell with open rows and no close yet is listed, not dropped
    assert "  cell   1W reclaim   all n=0 | rules n=0 | closes + open n=1   avg +0.250R (se -)" in live


# -- each cycle three ways (#51) -------------------------------------------------

def _three_ways_book():
    closed = [_row("A1", -1.0, "stop", risk_usd=400.0), _row("A2", 0.5, "time", risk_usd=100.0),
              _row("N1", -0.5, "stop", market="nasdaq", risk_usd=200.0),
              _row("X", 9.0, "time", risk_usd=None)]                       # no usable risk_usd
    opn = [_open("N2", "2026-11-04", market="nasdaq", realized_r=0.2, unreal_r=0.3,
                 risk_usd=300.0, cycle="hc4-1")]
    return closed, opn


def test_a_cycle_three_ways_keeps_each_currency_apart(assumed, monkeypatch):
    closed, opn = _three_ways_book()
    t = dp.three_ways(dp.closes_plus_open(closed, opn) + [_row("Y", 1.0, "time", risk_usd=float("nan"))])
    # -1.0 + 0.5 - 0.5 + 9.0 (X) + 0.5 (the open row, booked + open) + 1.0 (Y)
    assert (t["n"], t["r"], t["unsized"]) == (6, 9.5, 2), "X and Y are in the R and in no dollar figure"
    # as sized = R x the row's own risk_usd: A$ -1.0 x 400 + 0.5 x 100; US$ -0.5 x 200 + 0.5 x 300
    assert t["sized"] == {"AUD": -350, "USD": 50}
    # at an equal 10% of 2,500 = 250 a trade: A$ (-1.0 + 0.5) x 250; US$ (-0.5 + 0.5) x 250
    assert t["equal"] == {"AUD": -125, "USD": 0}
    assert t["mean_risk"] == {"AUD": 250, "USD": 250}
    assert dp.equal_risk() == 250.0
    # the equal-risk scale is config's, not a typed 250
    monkeypatch.setattr(dp.config, "VIVEK_PACK_EQUAL_RISK_PCT", 20.0)
    assert dp.three_ways(dp.closes_plus_open(closed, opn))["equal"] == {"AUD": -250, "USD": 0}
    # risk-% sizing has no notional to take a share of: no equal-risk figure
    monkeypatch.setattr(dp.config, "VIVEK_BOT_POSITION_NOTIONAL", 0)
    assert dp.equal_risk() is None and dp.three_ways(closed)["equal"] == {}


def test_a_row_held_at_another_notional_is_counted(assumed):
    rows = [_row("OLD", 0.1, "time", notional=5000.0), _row("NOW", 0.1, "time", notional=2500.4),
            _row("BARE", 0.1, "time")]
    assert [bool(dp.other_size(r)) for r in rows] == [True, False, False]
    assert dp.three_ways(rows)["other_size"] == 1


def test_the_pack_prints_each_cycle_three_ways(assumed, tmp_path):
    closed, opn = _three_ways_book()
    part = _section(_printed(_book(tmp_path, closed, opn)), "Each cycle three ways")
    assert "equal risk = R x 250 a trade in the market's own currency (10% of the 2,500 position)" in part
    assert "A$ and US$ are never added" in part
    # rules closes: -1.0 + 0.5 - 0.5 + 9.0 = +8.00R; US$ -0.5 x 200 as sized, -0.5 x 250 at equal risk
    assert ("  cycle hc4-1   rules closes  n=4     +8.00R | as sized -A$350 / -US$100 | equal risk "
            "-A$125 / -US$125 | mean risk as sized A$250 / US$200 | 1 with no usable risk_usd, in the R only") in part
    assert ("  cycle hc4-1   closes + open n=5     +8.50R | as sized -A$350 / US$50 | equal risk "
            "-A$125 / US$0 | mean risk as sized A$250 / US$250 | 1 with no usable risk_usd") in part


# -- entry stamps: score, rank, forming trigger bar (#52, #32) --------------------

@pytest.mark.parametrize("rank, of, third", [
    (1, 1, "top"), (1, 2, "top"), (2, 2, "middle"),
    (1, 3, "top"), (2, 3, "middle"), (3, 3, "bottom"),
    (3, 7, "top"), (4, 7, "middle"), (5, 7, "middle"), (6, 7, "bottom"), (7, 7, "bottom"),
    (0, 3, None), (4, 3, None), (None, 3, None), (1, None, None), (True, 3, None)])
def test_a_fill_ranks_in_a_third_of_its_runs_slot_seekers(rank, of, third):
    assert dp.rank_third({"rank": rank, "rank_of": of}) == third


def _stamped(sym, r, score, rank, of, forming, tf="1W", **kw):
    return _row(sym, r, "time", cycle="hc4-2", tf=tf, score=score, rank=rank, rank_of=of,
                trigger_bar_forming=forming, **kw)


def test_entry_quality_cuts_by_score_rank_and_forming_trigger_bar():
    rows = [_stamped("A", 1.0, 9, 1, 3, True), _stamped("B", -1.0, 9, 3, 3, False),
            _stamped("C", 0.5, 7, 2, 3, True, tf="3D"),
            _row("BARE", 5.0, "time", cycle="hc4-2"),                       # no stamp: in no cut
            dict(_stamped("OPEN", 0.1, 7, 1, 1, False), status="open", unreal_r=0.3)]
    q = dp.entry_quality(rows)
    assert (q["stamped"], q["ranked"], q["rank1"]) == (4, 4, 2)
    assert [(k, s["n"], s["avg"]) for k, s in q["score"]] == [(9, 2, 0.0), (7, 2, 0.45)]   # best score first
    assert [(k, s["n"], s["avg"]) for k, s in q["rank"]] == [
        ("top", 2, 0.7), ("middle", 1, 0.5), ("bottom", 1, -1.0)]         # the open row at 0.1 + 0.3
    assert [(c, f["n"], f["avg"], d["n"], d["avg"]) for c, f, d in q["forming"]] == [
        ("1W reclaim", 1, 1.0, 2, -0.3), ("3D reclaim", 1, 0.5, 0, None)]


def test_a_cut_under_the_minimum_says_too_few_to_read(assumed, monkeypatch, tmp_path):
    rows = [_stamped(f"S{i}", 0.1, 9, 1, 1, True) for i in range(20)]
    assert "too few" not in dp.fig(dp.spread(rows), 20)
    assert dp.fig(dp.spread(rows[:19]), 20).endswith("(se 0.000R), too few to read")
    closed = rows + [_stamped(f"T{i}", -0.2, 7, 2, 2, False) for i in range(3)]
    part = _section(_printed(_book(tmp_path, closed)), "Entry stamps")
    assert "a cut under n=20 is too few to read" in part
    assert "  cycle hc4-2: 23 stamped rows" in part
    assert "    score 9            n=20  avg +0.100R (se 0.000R)\n" in part
    assert "    score 7            n=3   avg -0.200R (se 0.000R), too few to read\n" in part
    assert "    rank  top third    n=20  avg +0.100R (se 0.000R)\n" in part
    assert "    rank  middle third n=3   avg -0.200R (se 0.000R), too few to read\n" in part
    assert "rank  bottom third" not in part, "an empty third is not printed"
    assert "    first of its run (rank 1): 20 of 23 ranked fills" in part
    assert ("    1W reclaim   trigger bar still forming n=20  avg +0.100R (se 0.000R) | completed "
            "n=3   avg -0.200R (se 0.000R), too few to read") in part
    # the live cycle has no fills yet: it says so rather than printing nothing
    assert "  cycle hc4-3 (live): no stamped rows yet" in part
    # the minimum is config's
    monkeypatch.setattr(dp.config, "VIVEK_PACK_MIN_N", 3)
    assert "too few to read\n" not in _section(_printed(_book(tmp_path, closed)), "Entry stamps")


# -- R net of an ASSUMED broker minimum fee (#7) ----------------------------------

def _filled(sym, r, legs, *, market="asx", entry=10.0, units=250.0, risk_usd=250.0, reason="stop", **kw):
    """Entry 10 x 250 units = 2,500; `legs` = (reason, price, pct) exits."""
    exits = [{"reason": why, "price": px, "pct": pct, "date": "2026-10-20"} for why, px, pct in legs]
    return _row(sym, r, reason, market=market, entry=entry, risk=1.0, units=units, risk_usd=risk_usd,
                exits=exits, **kw)


def test_the_assumed_minimum_fee_takes_only_the_shortfall_on_each_fill(assumed, monkeypatch):
    row = _filled("TWO", -0.5, [("tp1", 11.0, 0.25), ("stop", 9.5, 0.75)])
    # the book charged 2 bps of each fill's value; the minimum is A$6 a fill:
    #   entry 10 x 250          = 2,500    -> 0.50 charged, 5.50 short
    #   tp1   11 x 250 x 0.25   =   687.50 -> 0.1375,       5.8625 short
    #   stop  9.5 x 250 x 0.75  = 1,781.25 -> 0.35625,      5.64375 short
    assert dp.fills_of(row) == 3
    assert dp.fee_drag_r(row) == pytest.approx((5.5 + 5.8625 + 5.64375) / 250.0)
    # a fill whose commission already beats the minimum owes nothing more: never a rebate
    big = _filled("BIG", -1.0, [("stop", 9.0, 1.0)], units=10_000.0, risk_usd=10_000.0)
    assert dp.fee_drag_r(big) == 0.0
    # an open row has paid for the fills it has made: here the entry alone
    held = dict(_filled("HELD", 0.0, []), status="open", unreal_r=0.2)
    assert dp.fee_drag_r(held) == pytest.approx(5.5 / 250.0)
    # US$1 a fill against 1 bp: 0.75 short on the entry, 1 - 0.225 on the exit
    us = _filled("US", -1.0, [("stop", 90.0, 1.0)], market="nasdaq", entry=100.0, units=25.0)
    assert dp.fee_drag_r(us) == pytest.approx((0.75 + 0.775) / 250.0)
    # no minimum assumed on a percentage venue
    assert dp.fee_drag_r(_filled("COIN", -1.0, [("stop", 9.0, 1.0)], market="crypto")) == 0.0
    # a row that cannot be priced is None, never a free ride at 0
    for bad in (dict(row, risk_usd=0.0), dict(row, risk_usd=float("nan")), dict(row, units=None),
                dict(row, entry=None), _row("BARE", -1.0, "stop")):
        assert dp.fee_drag_r(bad) is None
    # with the book's own costs off, the whole minimum is the shortfall
    monkeypatch.setattr(dp.config, "VIVEK_COSTS_ENABLED", False)
    assert dp.fee_drag_r(held) == pytest.approx(6.0 / 250.0)


def test_the_fee_report_leaves_unpriced_rows_out_of_both_figures(assumed):
    rows = [_filled("TWO", -0.5, [("tp1", 11.0, 0.25), ("stop", 9.5, 0.75)]), _row("BARE", 2.0, "time")]
    f = dp.fee_report(rows)
    assert (f["n"], f["unpriced"]) == (1, 1)
    assert f["booked"]["avg"] == -0.5 and f["net"]["avg"] == -0.568        # -0.5 - 0.068025
    assert f["drag_avg"] == 0.068 and f["fills_avg"] == 3.0
    assert dp.fee_text(f) == ("n=1   booked -0.500R -> net -0.568R (se -); the fee shortfall 0.068R a "
                              "trade over 3.0 fills; 1 left out, cannot be priced")
    assert f["other_size"] == 0


def test_the_fee_report_says_when_a_cohort_mixes_position_sizes(assumed):
    """A fixed fee is a larger share of 1R on a smaller position: on 22 Dec
    2026 nine risk-% rows of June-July (A$35 at risk each, about 0.34R of
    assumed shortfall a trade) put ASX's all-cycles line at 0.073R a trade,
    twice what the rows held at today's 2,500 pay. The line now counts the
    rows held at another size; it leaves none of them out."""
    now = _filled("NOW", -1.0, [("stop", 9.0, 1.0)], notional=2500.0)                     # 11.05 short of 250
    tiny = _filled("TINY", -1.0, [("stop", 9.0, 1.0)], units=25.0, risk_usd=25.0, notional=250.0)
    assert dp.fee_drag_r(tiny) == pytest.approx((5.95 + 5.955) / 25.0)                    # 0.476R of a 1R loss
    f = dp.fee_report([now, tiny, _row("BARE", 2.0, "time", notional=5000.0)])
    assert (f["n"], f["unpriced"], f["other_size"]) == (2, 1, 1), "an unpriced row is in no figure"
    assert f["drag_avg"] == pytest.approx((11.05 / 250.0 + 11.905 / 25.0) / 2, abs=5e-4)
    assert dp.fee_text(f).endswith("the fee shortfall 0.260R a trade over 2.0 fills; 1 left out, cannot be "
                                   "priced; 1 held at another size")
    assert "another size" not in dp.fee_text(dp.fee_report([now]))


def test_the_pack_says_the_fee_is_assumed_and_unverified(assumed, tmp_path):
    closed = [_filled("TWO", -0.5, [("tp1", 11.0, 0.25), ("stop", 9.5, 0.75)]),
              _filled("COIN", -1.0, [("stop", 9.0, 1.0)], market="crypto")]
    opn = [dict(_filled("HELD", 0.0, []), status="open", unreal_r=0.2)]
    text = _printed(_book(tmp_path, closed, opn))
    part = _section(text, "R net of an ASSUMED broker minimum fee")
    assert part.startswith(" (#7; UNVERIFIED, no broker is chosen; report only)")
    assert "assumed minimum per fill: asx A$6, nasdaq US$1, crypto none." in part
    assert "(asx 2 bps, nasdaq 1 bps, crypto 6 bps)" in part
    assert ("  asx     cycle hc4-1   rules closes  n=1   booked -0.500R -> net -0.568R (se -); the fee "
            "shortfall 0.068R a trade over 3.0 fills") in part
    # closes + open: -0.5 and +0.2 booked; less 0.068025 and 0.022
    assert ("  asx     cycle hc4-1   closes + open n=2   booked -0.150R -> net -0.195R (se 0.373R); the "
            "fee shortfall 0.045R a trade over 2.0 fills") in part
    assert "crypto " not in part.split("\n", 2)[2], "no minimum assumed there: no lines"
    # ... and the side-by-side board carries the same net figure
    board = _section(text, "Scoreboard: book R / resting-stop R / R net of ASSUMED fees")
    assert "ASSUMED minimum per fill and UNVERIFIED, no broker is chosen: asx A$6, nasdaq US$1, crypto none" in board
    assert ("  cycle hc4-1          asx     n=2   book -0.150R (se 0.350R) | resting stop: no stamped "
            "rows yet | net of assumed fees -0.195R (se 0.373R)") in board
    assert ("  cycle hc4-1          crypto  n=1   book -1.000R (se -) | resting stop: no stamped rows "
            "yet | net of assumed fees -1.000R (se -)") in board
    assert "  cycle hc4-3 (live): no rows yet" in board


# -- whole shares and ASSUMED ticks (#8) ------------------------------------------

@pytest.mark.parametrize("market, price, tick", [
    ("asx", 0.05, 0.001), ("asx", 0.0999, 0.001), ("asx", 0.10, 0.005), ("asx", 1.995, 0.005),
    ("asx", 2.00, 0.01), ("asx", 38.36, 0.01), ("nasdaq", 0.50, 0.01), ("nasdaq", 427.79, 0.01),
    ("crypto", 64277.66, None), ("lse", 5.0, None),
    ("asx", None, None), ("asx", 0.0, None), ("asx", float("nan"), None)])
def test_the_assumed_tick_steps_by_price(assumed, market, price, tick):
    assert dp.tick_of(market, price) == tick


@pytest.mark.parametrize("market, price, floor", [
    ("asx", 0.3975, 0.395), ("asx", 0.0565, 0.056), ("nasdaq", 101.239, 101.23),
    ("asx", 0.39500001, 0.395),            # float32 noise above a tick is that tick
    ("asx", 0.39499998, 0.395),            # ... and below it: never a whole tick lower
    ("asx", 9.0, 9.0), ("crypto", 5.0, None)])
def test_a_price_rounds_down_to_its_tick_and_float_noise_is_not_a_tick(assumed, market, price, floor):
    assert dp.tick_floor(market, price) == floor


def _penny():
    """A 5c ASX name: one tick is 0.1c, the stop is 0.4c away."""
    return _row("PENNY", 0.0, "time", entry=0.05, risk=0.004, units=50000.5, tp1=0.0565)


def test_a_row_against_whole_units_and_ticks(assumed):
    s = dp.row_shape(_penny())
    assert s["whole"] == 50000 and s["kept"] == pytest.approx(50000 / 50000.5)
    assert dp.row_shape(dict(_penny(), units=23.9))["whole"] == 23, "whole units round DOWN"
    assert s["tick_r"] == pytest.approx(0.25), "one 0.1c tick is a quarter of a 0.4c stop"
    assert s["stop_r"] == pytest.approx(0.0, abs=1e-9), "the stop at 4.6c is already on a tick"
    assert s["tp1_r"] == pytest.approx(0.125), "TP1 5.65c rounds down to 5.6c: 0.05c of 0.4c nearer"
    # a stop off the tick is rounded DOWN, away from the entry: 4.55c -> 4.5c
    off = dp.row_shape(dict(_penny(), risk=0.0045))
    assert off["stop_r"] == pytest.approx(0.0005 / 0.0045)
    assert dp.row_shape(dict(_penny(), tp1=None))["tp1_r"] is None
    for bad in (dict(_penny(), direction="short"), dict(_penny(), market="crypto"),
                dict(_penny(), units=None), dict(_penny(), risk=0.0), dict(_penny(), entry=float("nan"))):
        assert dp.row_shape(bad) is None


def _shape_rows():
    return [_penny(),
            _row("NORM", 0.0, "time", entry=10.0, risk=1.0, units=250.75, tp1=11.503),   # buys 250, not 251
            _row("DEAR", 0.0, "manual", entry=4000.0, risk=400.0, units=0.5, tp1=4600.0)]


def test_the_shape_report_counts_fractions_coarse_ticks_and_rows_that_buy_nothing(assumed, monkeypatch):
    sh = dp.shape_report(_shape_rows() + [_row("BARE", 0.0, "time")])
    assert (sh["n"], sh["skipped"], sh["fractional"]) == (3, 1, 3)
    assert (sh["sized"], sh["other_size"]) == (3, 0), "no row names another notional: all are read"
    assert sh["zero"] == ["DEAR"] and sh["kept_min"] == 0.0
    assert sh["kept_avg"] == pytest.approx((50000 / 50000.5 + 250 / 250.75 + 0.0) / 3)
    assert sh["tick_med"] == pytest.approx(0.01) and sh["tick_max"] == pytest.approx(0.25)
    assert [(round(v, 3), sym) for v, sym in sh["coarse"]] == [(0.25, "PENNY")]
    assert sh["tp1"] == pytest.approx(((0.125 + 0.003 + 0.0) / 3, 0.125))
    assert dp.shape_report([_row("BARE", 0.0, "time")]) is None
    # the coarse line is config's
    monkeypatch.setattr(dp.config, "VIVEK_PACK_COARSE_TICK_R", 0.005)
    assert [sym for _, sym in dp.shape_report(_shape_rows())["coarse"]] == ["PENNY", "NORM"]


def test_the_pack_says_the_ticks_are_assumed_and_unverified(assumed, tmp_path):
    part = _section(_printed(_book(tmp_path, _shape_rows())), "Whole shares and ASSUMED exchange ticks")
    assert part.startswith(" (#8; UNVERIFIED; read from each row, nothing is stamped)")
    assert ("assumed ticks: asx 0.001 under 0.10, 0.005 under 2.00, 0.01 above; nasdaq 0.01; "
            "crypto not modelled.") in part
    assert ("  asx     n=3   fractional units 3 | whole units keep 66.6% of the position on average, "
            "0.0% at the least | buy no whole unit: DEAR") in part
    assert ("one tick at the entry is 0.010R at the median, 0.250R at the most; 0.1R or more on "
            "1 row (PENNY 0.25R)") in part
    assert ("the original stop rounded down a tick sits 0.000R further away on average (0.000R at the "
            "most); TP1 rounded down a tick 0.043R nearer (0.125R at the most)") in part
    assert "nasdaq  n=" not in part, "no row there: no line"


def _sized(sym, units, notional, **kw):
    """A nasdaq long at 400 with a 40 stop, held as `units` at `notional`."""
    return _row(sym, 0.1, "time", market="nasdaq", entry=400.0, risk=40.0, tp1=440.0,
                units=units, notional=notional, **kw)


def test_whole_units_are_read_at_todays_size_and_other_sizes_are_left_out(assumed, tmp_path):
    """What whole units keep depends on the size of the position. On 22 Dec
    2026 a July TSLA row held at US$210 (0.4997 units, risk-% sizing) printed
    "whole units keep ... 0.0% at the least | buy no whole unit: TSLA" for the
    whole NASDAQ book, whose rows at today's 2,500 all buy at least 4."""
    now = _sized("TSLA", 6.25, 2500.0)                  # buys 6 of 6.25: keeps 96%
    old = _sized("TSLA", 0.5, 200.0, cycle=None)        # a risk-% row: buys nothing
    big = _sized("BIG", 12.5, 5000.0)                   # from before the resize: buys 12 of 12.5
    sh = dp.shape_report([now, old, big])
    assert (sh["n"], sh["sized"], sh["other_size"], sh["fractional"]) == (3, 1, 2, 1)
    assert sh["zero"] == [], "the row that buys nothing was not held at today's size"
    assert sh["kept_avg"] == sh["kept_min"] == pytest.approx(6 / 6.25)
    # one tick in R does not depend on the size: every row is read (0.01 of a 40.00 stop)
    assert sh["tick_med"] == sh["tick_max"] == pytest.approx(0.01 / 40.0)
    assert sh["stop"] == pytest.approx((0.0, 0.0)) and sh["tp1"] == pytest.approx((0.0, 0.0))
    # a row inside 1% of today's notional is today's size; one with no notional is read as booked
    near = dp.shape_report([_sized("NEAR", 6.3, 2520.0), _sized("BARE", 6.25, None)])
    assert (near["sized"], near["other_size"]) == (2, 0)
    # no row at today's size: no whole-unit figure, never one borrowed from another size
    none = dp.shape_report([old, big])
    assert (none["sized"], none["other_size"], none["fractional"]) == (0, 2, 0)
    assert none["kept_avg"] is None and none["kept_min"] is None and none["zero"] == []
    # ... and the pack says which rows it read
    part = _section(_printed(_book(tmp_path, [now, old, big])), "Whole shares and ASSUMED exchange ticks")
    assert ("  nasdaq  n=3   fractional units 1 of the 1 held at today's 2,500 (2 rows at another size left "
            "out of the whole-unit figures) | whole units keep 96.0% of the position on average, 96.0% at "
            "the least | buy no whole unit: none\n") in part
    part = _section(_printed(_book(tmp_path, [old, big])), "Whole shares and ASSUMED exchange ticks")
    assert ("  nasdaq  n=2   whole units: no row is held at today's 2,500 (2 rows at another size, not read "
            "for them)\n") in part
    assert "one tick at the entry is 0.000R at the median" in part, "the tick lines still read both rows"


def test_whole_units_read_every_row_when_sizing_is_not_fixed_notional(assumed, monkeypatch):
    """Risk-% sizing (notional 0) has no size to compare a row with: every
    row is read as booked."""
    monkeypatch.setattr(dp.config, "VIVEK_BOT_POSITION_NOTIONAL", 0)
    sh = dp.shape_report([_sized("TSLA", 6.25, 2500.0), _sized("TSLA", 0.5, 200.0)])
    assert (sh["sized"], sh["other_size"], sh["zero"], sh["kept_min"]) == (2, 0, ["TSLA"], 0.0)


# -- the re-entry record (#47) ---------------------------------------------------

def _reentry_book():
    closed = [_row("AAA", 0.61, "time", entry_date="2026-09-18", exit_date="2026-10-16"),
              _row("AAA", -0.07, "time", entry_date="2026-10-16", exit_date="2026-11-13"),   # the same day
              _row("BBB", -0.3, "manual", entry_date="2026-09-01", exit_date="2026-10-01"),
              _row("CCC", 0.2, "time", entry_date="2026-09-01", exit_date="2026-10-01"),
              _row("CCC", 0.0, "time", entry_date="2026-10-09", exit_date="2026-11-06"),     # 8 days: out
              _row("DDD", -1.0, "stop", market="nasdaq", entry_date="2026-09-01", exit_date="2026-10-01"),
              _row("EEE", 0.1, "time", entry_date="2026-09-01", exit_date="2026-10-01"),
              _row("EEE", 0.9, "manual", entry_date="2026-10-02", exit_date="2026-10-05"),   # by hand
              _row("FFF", 0.1, "time", entry_date="2026-09-01", exit_date="2026-10-20"),
              _row("FFF", 0.2, "time", entry_date="2026-10-05", exit_date="2026-11-02")]     # before FFF closed
    opn = [_open("BBB", "2026-10-08", unreal_r=0.4),            # 7 days later: the window's last day
           _open("DDD", "2026-10-03", unreal_r=0.1)]            # asx DDD is not nasdaq DDD
    return closed, opn


def test_a_re_entry_is_the_same_symbol_bought_within_the_cooldown_of_its_close(assumed, monkeypatch):
    closed, opn = _reentry_book()
    pairs = dp.reentries(closed, opn)
    assert [(p["second"]["symbol"], p["gap"]) for p in pairs] == [("EEE", 1), ("BBB", 7), ("AAA", 0)]
    assert all(p["first"]["status"] == "closed" for p in pairs)
    s = dp.reentry_summary(pairs)
    assert list(s) == ["hand", "time"]
    assert (s["hand"]["n"], s["hand"]["within_a_day"], s["hand"]["first"]["avg"]) == (1, 0, -0.3)
    assert (s["hand"]["second"]["n"], s["hand"]["second"]["avg"], s["hand"]["second_open"]) == (1, 0.4, 1)
    # after a time stop: AAA again (a rules close) and EEE again (closed by hand: counted apart)
    assert (s["time"]["n"], s["time"]["within_a_day"], s["time"]["first"]["avg"]) == (2, 2, 0.355)
    assert (s["time"]["second"]["n"], s["time"]["second"]["avg"]) == (1, -0.07)
    assert (s["time"]["second_open"], s["time"]["second_hand"]) == (0, 1)
    # the window is the bot's own cooldown length
    monkeypatch.setattr(dp.config, "VIVEK_BOT_REENTRY_COOLDOWN_DAYS", 3)
    assert [p["second"]["symbol"] for p in dp.reentries(closed, opn)] == ["EEE", "AAA"]
    assert dp.reentries(closed, opn, window=0)[0]["second"]["symbol"] == "AAA"


def test_the_pack_prints_the_re_entry_record(assumed, tmp_path):
    closed, opn = _reentry_book()
    part = _section(_printed(_book(tmp_path, closed, opn)), "Re-entries: the same symbol bought again within 7 days")
    assert "the 7-day re-entry cooldown follows a stop-out before TP1 only" in part
    assert ("  after a hand close  n=1   (0 within a day) | the first trades n=1   avg -0.300R (se -) | "
            "bought again: n=1   avg +0.400R (se -), 1 of them still open at the mark") in part
    assert ("  after a time close  n=2   (2 within a day) | the first trades n=2   avg +0.355R (se 0.255R) | "
            "bought again: n=1   avg -0.070R (se -); 1 more closed by hand, left out") in part
    assert "    2026-10-16 asx    AAA    time +0.61R, bought again the same day (hc4-1, 3D reclaim): time -0.07R" in part
    assert ("    2026-10-08 asx    BBB    hand -0.30R, bought again 7 days later (hc4-2, 1W reclaim): "
            "open, +0.40R at the mark") in part
    assert ("    2026-10-02 asx    EEE    time +0.10R, bought again the next day (hc4-1, 3D reclaim): "
            "closed by hand +0.90R") in part
    assert "CCC" not in part and "DDD" not in part and "FFF" not in part
    assert "  none in the book" in _section(_printed(_book(tmp_path, closed[:1])), "Re-entries")


def test_the_re_entry_sentence_is_the_engines_own_cooldown_rule(assumed, tmp_path):
    """The section says in words which closes start the bot's re-entry
    cooldown. The rule itself is vivek_run._cooldown_symbols: a stop-out
    before TP1 (exit_reason "stop") and nothing else. A cycle that widens it
    fails here until the sentence is rewritten with it."""
    from scanner.broker import vivek_run
    reasons = ("stop", "time", "trail", "target", "manual", None)
    book = {"closed": [{"symbol": f"S{i}", "market": "asx", "exit_reason": why, "exit_date": "2026-12-08"}
                       for i, why in enumerate(reasons)]}
    assert vivek_run._cooldown_symbols(book, "asx", "2026-12-10") == {"S0"}, "only the stop-out waits"
    closed, opn = _reentry_book()
    part = _section(_printed(_book(tmp_path, closed, opn)), "Re-entries")
    assert ("  the 7-day re-entry cooldown follows a stop-out before TP1 only: after a time stop, a trailed "
            "stop or a hand close the bot may buy the name again at once\n") in part


# -- whose rules the committed replay summary ran (#113) ---------------------------

def _summary(root, **run):
    d = root / "data" / "research" / "decision_replay"
    d.mkdir(parents=True, exist_ok=True)
    (d / "summary.json").write_text(json.dumps(
        {"schema": 1, "generated_at": "2026-11-03T10:00:00Z", "run": run, "trades": []}), encoding="utf-8")


def test_a_replay_summary_from_another_cycle_is_flagged(assumed):
    doc = {"generated_at": "2026-11-03T10:00:00Z", "run": {"cycle_tag": "hc4-2"}}
    warn, words = dp.replay_cycle_note(doc)
    assert warn and words.startswith("!! replay summary of 2026-11-03 ran cycle hc4-2's rules and the "
                                     "live cycle is hc4-3:")
    assert dp.replay_cycle_note(dict(doc, run={"cycle_tag": "hc4-3"})) == (
        False, "replay summary of 2026-11-03: cycle hc4-3's rules, the live cycle")
    # a summary that names no cycle cannot be vouched for either
    for run in ({}, {"cycle_tag": ""}, {"cycle_tag": None}, None, "hc4-3"):
        warn, words = dp.replay_cycle_note(dict(doc, run=run))
        assert warn and "names no cycle (run.cycle_tag)" in words and "!!" not in words


def test_the_pack_prints_the_replay_cycle_line_under_the_checkpoints_header(assumed, tmp_path):
    root = _book(tmp_path, [_row("A", -1.0, "stop")])
    assert "replay summary of" not in _printed(root), "no committed summary: nothing to vouch for"
    _summary(root, cycle_tag="hc4-2")
    lines = _printed(root).splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("## Pre-registered checkpoints"))
    assert lines[i + 1].startswith("  !! replay summary of 2026-11-03 ran cycle hc4-2's rules and the "
                                   "live cycle is hc4-3:"), lines[i + 1]
    assert lines[i + 2].lstrip().startswith("PR-0 "), "the register follows, unmoved"
    _summary(root, cycle_tag="hc4-3")
    text = _printed(root)
    assert "\n  replay summary of 2026-11-03: cycle hc4-3's rules, the live cycle\n" in text
    assert "!! replay summary" not in text


# -- the fill and close stamps (read when a row carries them) ----------------------

def _rested():
    """Three asx closes carrying resting_stop, entry 10 / stop 9 (1R = 1):
    S  stopped by the book at 8.60 (-1.40R); the bar opened at 8.80, so a
       resting order filled there: -1.20R before costs
    T  a time close at +0.30R whose stop was never reached
    W  a time close at +0.40R whose stop WAS touched intraday on 5 Oct"""
    return [_stop("S", 8.6, cost_r=0.02, resting_stop={"hit": "2026-10-20", "px": 8.8, "r": -1.2}),
            _row("T", 0.3, "time", cost_r=0.02, resting_stop={"hit": None, "px": None, "r": None}),
            _row("W", 0.4, "time", cost_r=0.02, resting_stop={"hit": "2026-10-05", "px": 9.0, "r": -1.0})]


def test_a_resting_stop_counts_the_stamps_r_less_the_rows_own_costs():
    s, t, w = _rested()
    assert dp.resting_value(s) == pytest.approx(-1.22)
    assert dp.resting_value(t) == 0.3, "never reached: the book's own result stands"
    assert dp.resting_value(w) == pytest.approx(-1.02)
    assert dp.resting_value(_row("BARE", -1.0, "stop")) is None
    for bad in ({"hit": "2026-10-05", "px": 9.0, "r": None}, {"hit": "2026-10-05", "r": float("nan")},
                {"hit": True, "r": -1.0}, {"hit": "soon", "r": -1.0}):
        assert dp.resting_value(dict(s, resting_stop=bad)) is None, bad


def test_the_resting_stop_report_splits_the_stops_the_book_took_from_the_ones_it_missed():
    rows = _rested() + [dict(_rested()[0], symbol="BAD", resting_stop={"hit": "2026-10-20", "r": None}),
                        _row("BARE", -1.0, "stop")]
    v = dp.resting_stop_report(rows)["asx"]
    assert (v["n"], v["unreadable"], v["hit"]) == (3, 1, 2)
    assert v["both"] == {"n": 1, "book": -1.4, "rest": -1.22}        # the scan's lag: 0.18R
    assert v["missed"] == {"n": 1, "book": 0.4, "rest": -1.02}       # a wick no hourly scan saw
    assert (v["book_total"], v["rest_total"]) == (-0.7, -1.94)
    assert dp.resting_stop_report([_row("BARE", -1.0, "stop")]) == {}


def test_a_close_whose_bars_cannot_say_is_named_as_left_out(assumed, tmp_path):
    """Booked since the stamps shipped (closed_at), never at TP1, no stamp: it
    is in no figure of the readout, so the pack says how many there are. A row
    from before the stamps, a hand close and a trail are not such rows."""
    new = {"closed_at": "2026-12-23T00:12:00+00:00"}
    rows = _rested() + [_row("EARLY", -1.1, "stop", **new), _row("ALSO", -0.2, "time", **new),
                        _row("OLD", -1.0, "stop"), _row("HAND", 0.1, "manual", **new),
                        _row("TRAIL", 0.5, "trail", tp1_hit=True, **new)]
    v = dp.resting_stop_report(rows)["asx"]
    assert (v["n"], v["hit"], v["bare"], v["book_total"]) == (3, 2, 2, -0.7)
    part = _section(_printed(_book(tmp_path, rows)), "Fill and close stamps")
    assert ("| 2 more closed before TP1 with no stamp (their bars cannot say whether the order filled "
            "earlier): left out, so touches are undercounted") in part


def test_the_scoreboard_puts_book_resting_stop_and_net_of_fees_side_by_side(assumed):
    rows = [dict(r, entry=10.0, units=250.0, risk_usd=250.0) for r in _rested()]
    held = dict(_open("HELD", "2026-11-04", unreal_r=0.5, units=250.0, risk_usd=250.0), entry=10.0,
                resting_stop={"hit": "2026-11-05", "px": 9.0, "r": -1.0})    # an open row is never rested
    b = dp.scoreboard(rows + [held])
    assert (b["n"], b["stamped"], b["unpriced"]) == (4, 3, 0)
    assert b["book"]["total"] == pytest.approx(-1.4 + 0.3 + 0.4 + 0.5)
    assert b["resting"]["total"] == pytest.approx(-1.22 + 0.3 - 1.02 + 0.5)
    # every fixture row has made one fill so far that the fee can see: the entry, 5.50 short of A$6
    drag = 5.5 / 250.0
    assert b["net"]["avg"] == pytest.approx((-0.2) / 4 - drag, abs=1e-3)
    assert b["both"]["avg"] == pytest.approx((-1.44) / 4 - drag, abs=1e-3)
    # book -1.40 +0.30 +0.40 +0.50: mean -0.050, sample sd 0.9037, se 0.452
    # resting -1.22 +0.30 -1.02 +0.50: mean -0.360, sample sd 0.8851, se 0.443
    # the same 0.022R comes off every row, so the net figures keep those standard errors
    assert dp.scoreboard_text(b) == (
        "n=4   book -0.050R (se 0.452R) | resting stop -0.360R (se 0.443R), 3 stamped | "
        "net of assumed fees -0.072R (se 0.452R) | both -0.382R (se 0.443R)")
    # nothing stamped: it says so, and prints no combined figure
    bare = dp.scoreboard([dict(r, resting_stop=None) for r in rows])
    assert bare["resting"] is None and bare["both"] is None
    assert "| resting stop: no stamped rows yet | net of assumed fees " in dp.scoreboard_text(bare)
    assert "both" not in dp.scoreboard_text(bare)
    # a row with no units cannot be priced: left out of the net figure, and said
    assert "1 left out (cannot be priced)" in dp.scoreboard_text(dp.scoreboard(_rested()[:1]))


def test_the_stop_bar_stamp_splits_gap_from_scan_lag_on_any_market(tmp_path):
    bar = {"date": "2026-10-20", "open": 8.8, "low": 8.5}
    a = dp.stop_audit(str(tmp_path), [_stop("NAS", 8.6, market="nasdaq", stop_bar=bar),
                                      _stop("COIN", 8.6, market="crypto", stop_bar=dict(bar, open=9.4))])
    # opened at 8.80 through the 9.00 stop (0.20R of gap), filled at 8.60 by the scan (0.20R of lag)
    assert (a["nasdaq"]["with_bar"], a["nasdaq"]["stamped"]) == (1, 1)
    assert a["nasdaq"]["gap_total"] == pytest.approx(0.2) and a["nasdaq"]["lag_total"] == pytest.approx(0.2)
    # opened above the stop: no gap, all 0.40R of it lag
    assert a["crypto"]["gap_total"] == pytest.approx(0.0) and a["crypto"]["lag_total"] == pytest.approx(0.4)
    # a stamp that is not the exit day's bar, or has no usable open, is not used
    for bad in (dict(bar, date="2026-10-19"), dict(bar, open=0.0), dict(bar, open=None),
                dict(bar, open=float("nan")), dict(bar, open="8.8"), "2026-10-20", None):
        b = dp.stop_audit(str(tmp_path), [_stop("NAS", 8.6, market="nasdaq", stop_bar=bad)])["nasdaq"]
        assert (b["n"], b["with_bar"], b["stamped"]) == (1, 0, 0), bad


def test_the_rows_own_stamp_wins_over_the_archive_and_the_archive_is_the_fallback(tmp_path):
    # the archive's exit-day open is 8.80; the row's own stamp says 8.90, in traded prices
    _archive(tmp_path, "BOTH", [["2026-10-19", 9.5, 9.6, 9.4, 9.5, 1], ["2026-10-20", 8.8, 8.9, 8.5, 8.6, 1]])
    stamp = {"date": "2026-10-20", "open": 8.9, "low": 8.5}
    a = dp.stop_audit(str(tmp_path), [_stop("BOTH", 8.6, stop_bar=stamp)])["asx"]
    assert a["stamped"] == 1 and a["gap_total"] == pytest.approx(0.1) and a["lag_total"] == pytest.approx(0.3)
    b = dp.stop_audit(str(tmp_path), [_stop("BOTH", 8.6)])["asx"]
    assert b["stamped"] == 0 and b["with_bar"] == 1 and b["gap_total"] == pytest.approx(0.2)


def _trailed(sym="TR", **kw):
    """Past TP1: the stop trailed to the 10.00 entry, filled at 9.80."""
    return _row(sym, 0.1, "trail", market="nasdaq", exit_date="2026-10-20", entry=10.0, risk=1.0,
                stop=10.0, exit_price=9.8, **kw)


def test_a_trailed_stop_is_measured_past_the_stop_as_it_stood(tmp_path):
    row = _trailed(stop_bar={"date": "2026-10-20", "open": 9.9, "low": 9.7})
    assert dp.stop_audit(str(tmp_path), [row]) == {}, "a trail exit is not a stop-out before TP1"
    a = dp.stop_audit(str(tmp_path), [row, _stop("PLAIN", 8.6, market="nasdaq")], dp.TRAIL_EXITS)["nasdaq"]
    assert (a["n"], a["with_bar"], a["stamped"]) == (1, 1, 1)
    assert a["slip_total"] == pytest.approx(0.2)
    assert a["gap_total"] == pytest.approx(0.1) and a["lag_total"] == pytest.approx(0.1)
    assert dp.STOP_EXITS == ("stop",) and dp.TRAIL_EXITS == ("trail", "target")
    assert set(dp.STOP_EXITS + dp.TRAIL_EXITS) < set(config.VIVEK_BOT_RULES_EXITS)


def _fills():
    """nasdaq longs, entry 10 / stop 9 / TP1 11.5."""
    base = dict(market="nasdaq", entry=10.0, risk=1.0, tp1=11.5)

    def fill(sym, day_open=None, next_open=None, bell=False):
        row = dict(_open(sym, "2026-11-04"), **base)
        if day_open is not None:
            row["fill_bar"] = {"date": "2026-11-04", "open": day_open}
        if bell:
            row["post_bell"] = True
        if next_open is not None:
            row["next_open"] = {"date": "2026-11-05", "open": next_open}
        return row
    return [fill("F1", 9.8),                                   # filled 0.20R above the day's open
            fill("F2", 10.1, 10.4, bell=True),                 # next session opened 0.40R higher
            fill("F3", 10.0, 9.0, bell=True),                  # ... AT the 9.00 stop: counted
            fill("F4", None, 11.5, bell=True),                 # ... AT TP1: a fill the guard refuses
            fill("F5", None, None, bell=True),                 # not stamped yet
            dict(fill("SHORT", 9.0), direction="short"), dict(fill("NORISK", 9.0), risk=0.0)]


def test_the_fill_bar_report_reads_the_fill_against_the_day_and_the_next_open():
    v = dp.fill_bar_report(_fills())["nasdaq"]
    assert (v["vs_open"]["n"], v["vs_open"]["avg"]) == (3, 0.033)        # (+0.2 - 0.1 + 0.0) / 3
    assert (v["bell"], v["waiting"]) == (4, 1)
    assert (v["vs_next"]["n"], v["vs_next"]["avg"]) == (3, 0.3)          # (+0.4 - 1.0 + 1.5) / 3
    assert (v["under_stop"], v["past_tp1"]) == (1, 1)
    assert dp.fill_bar_report([dict(_open("BARE", "2026-11-04"), entry=10.0, risk=1.0)]) == {}
    # the flag is the stamp: a next_open on a row not flagged post_bell is not read
    unflagged = dict(_fills()[1], post_bell=False)
    assert dp.fill_bar_report([unflagged])["asx" if unflagged["market"] == "asx" else "nasdaq"]["bell"] == 0


def test_the_level_window_report_splits_a_full_average_from_a_short_one(monkeypatch):
    rows = [_row("A", 0.5, "time", sma_window=200), _row("B", -0.1, "time", sma_window=200),
            _row("C", -1.0, "stop", sma_window=150), _row("BARE", 9.0, "time"),
            _row("ZERO", 9.0, "time", sma_window=0)]
    lw = dp.level_window_report(rows)
    assert (lw["n"], lw["full"]["n"], lw["full"]["avg"], lw["short"]["n"], lw["short"]["avg"]) == (3, 2, 0.2, 1, -1.0)
    monkeypatch.setattr(dp.config, "VIVEK_SMA", 100)
    assert dp.level_window_report(rows)["full"]["n"] == 3, "a full window is config.VIVEK_SMA"


NO_STAMPS = ("  stop_bar stamps (the exit day's bar on the row, any market): no stamped rows yet",
             "    no stamped rows yet")


def test_the_pack_says_no_stamped_rows_yet_until_a_row_carries_them(assumed, tmp_path):
    text = _printed(_book(tmp_path, [_stop("PLAIN", 8.6, market="nasdaq"), _row("T", 0.3, "time")]))
    assert NO_STAMPS[0] in text
    part = _section(text, "Fill and close stamps")
    assert part.count(NO_STAMPS[1]) == 3, "the resting stop, the fill bar and the level window"
    assert ("no bar for the exit day: no stop_bar stamp on the row and no archived bar (the archive is "
            "ASX only)") in text


def test_the_pack_prints_every_stamp_readout_once_rows_carry_them(assumed, tmp_path):
    closed = _rested() + [
        dict(_stop("NAS", 8.6, market="nasdaq", stop_bar={"date": "2026-10-20", "open": 8.8, "low": 8.5}),
             sma_window=200),
        _trailed(stop_bar={"date": "2026-10-20", "open": 9.9, "low": 9.7}, sma_window=150),
        dict(_rested()[0], symbol="BAD", resting_stop={"hit": "2026-10-20", "r": None})]
    text = _printed(_book(tmp_path, closed, _fills()[:5]))
    assert NO_STAMPS[0] not in text and NO_STAMPS[1] not in text
    stops = _section(text, "Stops: how far past the stop they filled")
    assert ("  nasdaq  n=1   avg exit -1.400R | past the stop +0.40R (avg +0.400R) | 1 with the day's bar "
            "(1 from the row's own stop_bar stamp): gap +0.20R, scan lag +0.20R (what a resting stop "
            "would save)") in stops
    assert "  the trailed stop after TP1 (trail and target exits;" in stops
    assert ("    nasdaq  n=1   avg exit +0.100R | past the stop +0.20R (avg +0.200R) | 1 with the day's bar "
            "(1 from the row's own stop_bar stamp): gap +0.10R, scan lag +0.10R") in stops
    part = _section(text, "Fill and close stamps")
    assert ("    asx     n=3   stamped closes: a resting stop was reached on 2 | the book stopped 1 of them "
            "too, at avg -1.400R against -1.220R resting | the book carried on with 1 (they closed at avg "
            "+0.400R; resting -1.020R) | all 3: book -0.70R, resting stop -1.94R | 1 stamp cannot be read") in part
    assert ("    nasdaq  fill less the day's open n=3   avg +0.033R (se 0.088R) | booked after the bell 4; "
            "the next session's open less the fill n=3   avg +0.300R (se 0.723R), of which at or under the "
            "stop 1, at or past TP1 1; 1 with no next open stamped yet") in part
    assert ("    rules closes + open, a full window n=1   avg -1.400R (se -), too few to read | fewer bars "
            "n=1   avg +0.100R (se -), too few to read") in part
    board = _section(text, "Scoreboard: book R / resting-stop R / R net of ASSUMED fees")
    # asx hc4-1: S -1.40, T +0.30, W +0.40, BAD -1.40 (its stamp unreadable: as booked) -> rested
    # -1.22, +0.30, -1.02, -1.40; no fixture row has units, so the fee cannot be priced
    assert ("  cycle hc4-1          asx     n=4   book -0.525R (se 0.506R) | resting stop -0.835R (se 0.386R), "
            "3 stamped | net of assumed fees -, 4 left out (cannot be priced) | both -") in board


def test_nothing_in_the_new_sections_prints_as_a_raw_object_or_minus_nothing(assumed, tmp_path):
    closed = (_rested() + _reentry_book()[0] + _shape_rows() + _three_ways_book()[0]
              + [_stamped(f"S{i}", -0.0004, 9, 1, 1, True) for i in range(3)]
              + [_filled("TWO", -0.0004, [("tp1", 11.0, 0.25), ("stop", 9.5, 0.75)]),
                 _row("OLD", -0.9, "stop", cycle=None, level_tf=None, score=None, rank=None, rank_of=None,
                      trigger_bar_forming=None, resting_stop=None, stop_bar=None, fill_bar=None,
                      next_open=None, sma_window=None, units=None, risk_usd=None, notional=None)])
    opn = _fills()[:5] + _reentry_book()[1] + [dict(_filled("HELD", 0.0, []), status="open", unreal_r=-0.0004)]
    root = _book(tmp_path, closed, opn)
    _summary(root, cycle_tag="hc4-2")
    text = _printed(root)
    assert text.isascii()
    for raw in ("None", "{", "}", "['", "('", "nan", "inf"):
        assert raw not in text, (raw, [ln for ln in text.splitlines() if raw in ln][:3])
    # a figure that rounds to nothing prints +0.00R everywhere outside the register's own lines
    head, rest = text.split("\n## Pre-registered checkpoints", 1)
    for raw in ("-0.00R", "-0.000R"):
        for part in (head, rest.split("\n## ", 1)[1]):
            assert raw not in part, (raw, [ln for ln in part.splitlines() if raw in ln][:3])
    # no new line can be mistaken for a register line (the checkpoint tests find those by their id)
    new = text.split("\n## Scoreboard", 1)[1].split("\n## #35 review flags", 1)[0]
    assert not [ln for ln in new.splitlines() if ln.strip().startswith("PR-")]
    assert "the response written down:" not in new


# -- the real book: the sections are there and add up ------------------------------

HEADERS = ("## Scoreboard: book R / resting-stop R / R net of ASSUMED fees",
           "## Each cycle three ways: total R, dollars as sized, dollars at equal risk",
           "## Entry stamps: mean R by score, by rank and by forming trigger bar",
           "## R net of an ASSUMED broker minimum fee", "## Whole shares and ASSUMED exchange ticks",
           "## Re-entries: the same symbol bought again within", "## Fill and close stamps")


def test_the_real_checkout_prints_every_section_and_its_figures_agree():
    text = _printed(ROOT)
    assert text.isascii()
    for h in HEADERS:
        assert text.count(h) == 1, h
    closed, opn = dp.load_book(str(ROOT))
    h = dp.headline(closed, opn)
    # every row is a rules close, a hand close or open: nothing is counted twice or dropped
    assert h["with_open"]["n"] == h["rules"]["n"] + len(opn) == len(closed) + len(opn) - h["hand"]["n"]
    assert sum(v["with_open"]["n"] for v in h["by_cycle"].values()) == h["with_open"]["n"]
    assert f"closes + open n={h['with_open']['n']}" in text


# -- report only: the tables decide nothing ----------------------------------------

PACK_ONLY = ("VIVEK_PACK_MIN_N", "VIVEK_PACK_EQUAL_RISK_PCT", "VIVEK_ASSUMED_BROKER_MIN_FEE",
             "VIVEK_ASSUMED_TICK_SIZE", "VIVEK_PACK_COARSE_TICK_R")


def test_the_assumed_tables_are_what_was_written_down_and_say_assumed_in_their_names():
    assert config.VIVEK_ASSUMED_BROKER_MIN_FEE == FEES
    assert set(config.VIVEK_ASSUMED_BROKER_MIN_FEE) == set(dp.MARKETS), "every market: 0 = none assumed"
    assert config.VIVEK_ASSUMED_TICK_SIZE == TICKS
    for steps in config.VIVEK_ASSUMED_TICK_SIZE.values():
        bounds = [below for below, _ in steps]
        assert bounds[-1] is None and bounds[:-1] == sorted(bounds[:-1]), "ascending, then 'and above'"
        assert all(tick > 0 for _, tick in steps)
    assert (config.VIVEK_PACK_MIN_N, config.VIVEK_PACK_EQUAL_RISK_PCT, config.VIVEK_PACK_COARSE_TICK_R) == (20, 10.0, 0.10)
    # a guess must read as one wherever it is used
    for name in PACK_ONLY:
        assert "PACK" in name or "ASSUMED" in name
    src = (ROOT / "scanner" / "config.py").read_text(encoding="utf-8")
    block = src.split("# DECISION-PACK READOUTS", 1)[1].split("VIVEK_PACK_COARSE_TICK_R = ", 1)[0]
    assert "NO BROKER" in block and block.count("UNVERIFIED") >= 2 and "REPORT ONLY" in block


def test_nothing_but_the_pack_reads_the_pack_tables():
    """REPORT ONLY. No scan, bot, lens, Function, script or page reads one of
    these names, so none of them can move a trade, a grade, a gate, an exit or
    a size. A lane that wants to STAMP from them changes this fence on purpose."""
    pack = SCRIPT.read_text(encoding="utf-8")
    for name in PACK_ONLY:
        assert hasattr(config, name) and f"config.{name}" in pack, name
    allowed = {ROOT / "scanner" / "config.py", SCRIPT}
    readers = []
    for base, suffixes in (("scanner", (".py",)), ("phasemap", (".py",)), ("scripts", (".py", ".sh")),
                           ("functions", (".js",)), ("public/js", (".js",)), (".github/workflows", (".yml",))):
        for f in sorted((ROOT / base).rglob("*")):
            if f.suffix in suffixes and f not in allowed and "__pycache__" not in f.parts:
                text = f.read_text(encoding="utf-8", errors="replace")
                readers += [(str(f.relative_to(ROOT)), name) for name in PACK_ONLY if name in text]
    # 23 Dec 2026: the four-way test is report only too, and its pass mark charges the
    # assumed broker minimum: the marking reads it, the run names it in its settings digest.
    trial = {(f"scanner/{f}.py", "VIVEK_ASSUMED_BROKER_MIN_FEE") for f in ("lens_trial", "lens_trial_score")}
    assert [r for r in readers if r not in trial] == []


def test_the_register_and_the_frozen_cycles_are_untouched_by_the_scoreboard():
    """The new readouts sit beside the register; they never read or move it."""
    src = SCRIPT.read_text(encoding="utf-8")
    new = src.split("# -- the honest scoreboard", 1)[1].split("# -- printing", 1)[0]
    for frozen in ("PREREG", "HC41", "HC42", "OFF_BOOK_READS", "_evaluate(", "evaluate_shadow("):
        assert frozen not in new, frozen
