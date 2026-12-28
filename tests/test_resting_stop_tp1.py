"""29 Dec 2026 -- "Where a stop gets filled" (the decision doc's section A).
REPORT ONLY: nothing here may change which trades are taken, how they are
managed or what the book saves beside the widened stamp.

  1 . THE STAMP, WIDENED. A rules close of a long that DID reach target 1
      gets `resting_stop` too, as {hit, px, r, tp1, tp1_day, tp1_bar}: the
      order rested at the stop AS TAKEN from the fill bar until the bar
      target 1 was booked on. Touched before that bar = filled (at the stop,
      or at the open on a gap); touched ON that bar = cannot be put in order,
      counted as not touched and flagged; no reliable target-1 date, or bars
      that cannot be trusted = NO key. Rows that never reached target 1 keep
      the three keys exactly (tests/test_close_stamps.py, untouched).
  2 . THE READ. scripts/decision_pack.py's "Where the stop is filled": the
      resting-order R less the booked R, one read, four verdicts, the numbers
      in config.VIVEK_PACK_RESTING_* and held here to the decision doc's
      words. Not a register line.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import pathlib

import pytest

from scanner import config
from scanner.broker import mark_sanity
from scanner.broker import vivek_run as vr
from scripts import alert_edge_report as aer
from tests.test_close_stamps import (PROVEN, QUIET, WED, _closed_long, _daily, _manage, _saved,
                                     _trailing)
from tests.test_decision_pack import SCRIPT, _book, _row, dp
from tests.test_vivek_run import _aest, _held

pytestmark = pytest.mark.risk

ROOT = pathlib.Path(__file__).resolve().parents[1]
NULLS = {"hit": None, "px": None, "r": None}
TP1_KEYS = ["hit", "px", "r", "tp1", "tp1_day", "tp1_bar"]


@pytest.fixture(autouse=True)
def _fixture_frames_end_on_fixed_days(monkeypatch):
    """As tests/test_close_stamps.py: the frames end on the day a test names."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_NEEDS_OWN_BAR", False)
    monkeypatch.setattr(config, "VIVEK_BOT_SALE_NEEDS_OWN_BAR", False)


# The row everywhere: entry 100, stop as taken 96 (1R = 4), filled Mon 1 Jan
# 2024, target 1 booked on Thu 4 Jan, trailed out on Mon 8 Jan.
def _tp1_exit(day="2024-01-04"):
    return {"reason": "tp1", "price": 106.0, "pct": 0.25, "date": day}


def _ran(**kw):
    """A long the rules closed AFTER it reached target 1."""
    row = dict(fill_bar=dict(PROVEN), tp1_hit=True, stop=100.0, booked_pct=1.0,
               exits=[_tp1_exit(), {"reason": "stop", "price": 100.0, "pct": 0.75,
                                    "date": "2024-01-08"}],
               exit_reason="trail", exit_date="2024-01-08")
    row.update(kw)
    return _closed_long(**row)


def _bars(**days):
    """QUIET (the fill bar and the bar before it) plus Tue 2 .. Mon 8 Jan,
    each quiet unless named: d2=(open, low, close)."""
    rows = {k: v for k, v in QUIET.items() if k <= "2024-01-01"}
    calm = {"d2": (100.0, 99.0, 101.0), "d3": (101.0, 100.0, 103.0), "d4": (103.0, 102.0, 107.0),
            "d5": (107.0, 104.0, 105.0), "d8": (104.0, 99.5, 100.0)}
    calm.update(days)
    for k, v in calm.items():
        rows[f"2024-01-{int(k[1:]):02d}"] = v
    return rows


def _rest(rows, **kw):
    return vr._resting_stop_tp1(_ran(**kw), _daily(rows))


def _tp1(hit=None, px=None, r=None, day="2024-01-04", bar=False):
    return {"hit": hit, "px": px, "r": r, "tp1": True, "tp1_day": day, "tp1_bar": bar}


# -- 1 . the stamp ---------------------------------------------------------------

def test_never_touched_before_target_one_is_three_nulls_and_the_mark():
    got = _rest(_bars())
    assert got == _tp1() and list(got) == TP1_KEYS
    # what the bars did AFTER target 1 is not the resting order's business:
    # by then the stop had moved, and the book's own result stands
    assert _rest(_bars(d5=(100.0, 90.0, 95.0), d8=(95.0, 80.0, 85.0))) == _tp1()


def test_a_touch_before_the_target_one_bar_is_a_fill_at_the_stop():
    assert _rest(_bars(d2=(100.0, 95.9, 99.0))) == _tp1("2024-01-02", 96.0, -1.0)
    assert _rest(_bars(d3=(101.0, 96.0, 99.0))) == _tp1("2024-01-03", 96.0, -1.0)   # AT the stop
    assert _rest(_bars(d3=(101.0, 96.01, 99.0))) == _tp1()
    # the earliest touch wins
    both = _bars(d2=(100.0, 95.0, 99.0), d3=(94.0, 93.0, 99.0))
    assert _rest(both)["hit"] == "2024-01-02"


def test_a_gap_under_the_stop_fills_at_the_open_as_the_stamp_already_has_it():
    assert _rest(_bars(d3=(95.0, 94.0, 99.0))) == _tp1("2024-01-03", 95.0, -1.25)
    # the same bar and the same answer for a row that never reached target 1
    never = _closed_long(fill_bar=dict(PROVEN), exit_date="2024-01-03")
    rows = {k: v for k, v in _bars(d3=(95.0, 94.0, 94.5)).items() if k <= "2024-01-03"}
    assert vr._resting_stop(never, _daily(rows)) == {"hit": "2024-01-03", "px": 95.0, "r": -1.25}


def test_a_touch_on_the_target_one_bar_itself_counts_as_not_touched_and_is_flagged():
    got = _rest(_bars(d4=(103.0, 95.5, 107.0)))
    assert got == _tp1(bar=True)
    # even a gap under the stop on that bar: the words say the bar cannot be ordered
    assert _rest(_bars(d4=(95.0, 94.0, 107.0))) == _tp1(bar=True)
    # an earlier touch still wins over it
    early = _bars(d3=(101.0, 95.0, 99.0), d4=(103.0, 95.5, 107.0))
    assert _rest(early) == _tp1("2024-01-03", 96.0, -1.0)


@pytest.mark.parametrize("exits,why", [
    ([], "no exits at all"),
    (None, "no list"),
    ([{"reason": "stop", "price": 100.0, "pct": 1.0, "date": "2024-01-08"}], "no tp1 entry"),
    ([_tp1_exit(), _tp1_exit("2024-01-05")], "two tp1 entries"),
    ([_tp1_exit("junk")], "an unreadable date"),
    ([_tp1_exit(None)], "no date"),
    ([_tp1_exit(20240104)], "a date that is not text"),
    ([_tp1_exit("2023-12-29")], "target 1 dated before the fill bar"),
    (["tp1"], "the wrong shape"),
])
def test_no_reliable_target_one_date_is_no_key(exits, why):
    assert _rest(_bars(), exits=exits) is None, why
    pos = _ran(exits=exits)
    vr._stamp_resting_stop(pos, _daily(_bars()))
    assert "resting_stop" not in pos, why


def test_the_basis_check_decides_whether_there_is_a_stamp_never_the_outcome():
    """Review finding A-1. A stamp that went missing only for the rows whose
    bars touched the stop would take the large negative differences out of
    the pack's read and leave their harmless twins in: on a target-1 row the
    fill-bar open is reproduced, or there is no key, whatever the bars say."""
    tol = config.VIVEK_BOT_RESTING_STOP_BASIS_TOL
    never, touched = _bars(), _bars(d2=(100.0, 95.9, 99.0))
    on_bar = _bars(d4=(103.0, 95.5, 107.0))
    inside = {"date": "2024-01-01", "open": 100.0 / (1 - tol / 2)}
    assert _rest(never, fill_bar=inside) == _tp1()
    assert _rest(touched, fill_bar=inside)["hit"] == "2024-01-02"
    assert _rest(on_bar, fill_bar=inside)["tp1_bar"] is True
    for why, open_ in (("the frame reads LOWER: a dividend went ex since", 102.0),
                       ("lower, just past the tolerance", 100.0 / (1 - 2 * tol)),
                       ("the frame reads HIGHER", 80.0),
                       ("higher, just past the tolerance", 100.0 / (1 + 2 * tol))):
        answers = [_rest(rows, fill_bar={"date": "2024-01-01", "open": open_})
                   for rows in (never, touched, on_bar)]
        assert answers == [None, None, None], why
        for rows in (never, touched, on_bar):               # and through the stamper: no key
            pos = _ran(fill_bar={"date": "2024-01-01", "open": open_})
            vr._stamp_resting_stop(pos, _daily(rows))
            assert "resting_stop" not in pos, why


@pytest.mark.parametrize("fill_bar,why", [
    (None, "no fill_bar: the row is from before 22 Dec"),
    ("2024-01-01", "the wrong shape"),
    ({"date": "junk", "open": 100.0}, "an unreadable date"),
    ({"date": "2024-01-01"}, "no open to check"),
    ({"date": "2024-01-01", "open": float("nan")}, "a NaN open"),
])
def test_a_target_one_row_needs_a_fill_bar_that_can_be_checked(fill_bar, why):
    assert _rest(_bars(), fill_bar=fill_bar) is None, why
    assert _rest(_bars(d2=(100.0, 95.9, 99.0)), fill_bar=fill_bar) is None, why


def test_crypto_bars_are_the_rows_own_prices_but_the_fill_bar_is_still_asked_for():
    rows = _bars(d2=(100.0, 95.9, 99.0))
    off = {"date": "2024-01-01", "open": 102.0}           # no basis to prove on klines
    assert _rest(rows, market="crypto", fill_bar=off) == _tp1("2024-01-02", 96.0, -1.0)
    assert _rest(rows, market="crypto", fill_bar=None) is None


def test_a_frame_that_cannot_answer_gives_no_key():
    full = _bars()
    cut = lambda *gone: {k: v for k, v in full.items() if k not in gone}   # noqa: E731
    assert _rest(cut("2024-01-01")) is None, "the fill bar is no longer in the frame"
    assert _rest(cut("2023-12-29", "2024-01-01")) is None, "the frame starts after the fill"
    assert _rest(cut("2024-01-04")) is None, "the target-1 bar is not in the frame"
    assert _rest(cut("2024-01-04", "2024-01-05", "2024-01-08")) is None, "the frame ends before it"
    for col in ("Open", "Low"):
        frame = _daily(full)
        frame.loc[frame.index[3], col] = float("nan")                      # Wed 3 Jan
        assert vr._resting_stop_tp1(_ran(), frame) is None, col
    frame = _daily(full)
    frame.index = list(frame.index[:3]) + [frame.index[4], frame.index[3]] + list(frame.index[5:])
    assert vr._resting_stop_tp1(_ran(), frame) is None, "bars out of order"
    for bad in ({"entry": float("nan")}, {"risk": 0.0}, {"risk": 100.0}):
        assert _rest(full, **bad) is None, bad


HIT = (100.0, 95.0, 99.0)                                   # a bar that trades under the stop (96)


def _holed(touch):
    """The same holes in the bars from the fill to the target-1 bar, over a
    row that never touched the stop (touch=None) and one that did on Tue 2 Jan
    (or, where Tue is the hole, on Wed 3 Jan). (why, frame) pairs."""
    def rows(day="d2"):
        return _bars(**({day: HIT} if touch else {}))

    def cut(rows_, *gone):
        return _daily({k: v for k, v in rows_.items() if k not in gone})

    def blank(rows_, day, col):
        frame = _daily(rows_)
        at = list(rows_).index(day)
        frame.loc[frame.index[at], col] = float("nan")
        return frame

    yield "the target-1 bar is not in the frame", cut(rows(), "2024-01-04")
    yield "the frame ends before the target-1 bar", cut(rows(), "2024-01-04", "2024-01-05",
                                                        "2024-01-08")
    yield "the frame ends on the touch's own day", cut(rows(), "2024-01-03", "2024-01-04",
                                                       "2024-01-05", "2024-01-08")
    for col in ("Open", "Low"):
        yield f"Wed 3 Jan has no {col}", blank(rows(), "2024-01-03", col)
        yield f"the target-1 bar has no {col}", blank(rows(), "2024-01-04", col)
        yield f"Tue 2 Jan has no {col}, touch after it", blank(rows("d3"), "2024-01-02", col)


def test_a_hole_between_the_fill_and_target_one_is_no_stamp_touched_or_not():
    """The record, 29 Dec 2026: "A touch counts only when every bar from the
    fill to the target-1 bar can be read; with a hole in them the row gets no
    stamp, touched or not." Whether a row is missing may not depend on how it
    came out: the touched row's large negative difference and its untouched
    twin leave the pack's read together."""
    assert _rest(_bars(d2=HIT))["hit"] == "2024-01-02"      # whole bars: the touch is a fill
    assert _rest(_bars(d3=HIT))["hit"] == "2024-01-03"
    quiet, hit = list(_holed(False)), list(_holed(True))
    assert [w for w, _ in quiet] == [w for w, _ in hit] and len(hit) == 9
    for (why, calm), (_, touched) in zip(quiet, hit):
        assert vr._resting_stop_tp1(_ran(), calm) is None, why
        assert vr._resting_stop_tp1(_ran(), touched) is None, why
        for frame in (calm, touched):                       # and through the stamper: no key
            pos = _ran()
            vr._stamp_resting_stop(pos, frame)
            assert "resting_stop" not in pos, why
    # a hole AFTER the target-1 bar is not the resting order's business
    late = _daily(_bars(d2=HIT))
    late.loc[late.index[5], "Low"] = float("nan")           # Fri 5 Jan
    assert vr._resting_stop_tp1(_ran(), late) == _tp1("2024-01-02", 96.0, -1.0)
    # crypto too: its bars need no basis check, but they must still be whole
    for why, frame in _holed(True):
        assert vr._resting_stop_tp1(_ran(market="crypto"), frame) is None, why


def test_a_row_that_never_reached_target_one_still_reads_up_to_its_exit_bar():
    """_resting_stop is untouched by the rule above: it has no later bar to wait for."""
    never = _closed_long(fill_bar=dict(PROVEN), exit_date="2024-01-02")
    rows = {k: v for k, v in _bars(d2=HIT).items() if k <= "2024-01-02"}
    assert vr._resting_stop(never, _daily(rows)) == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}


def test_target_one_on_the_fill_bars_own_day_leaves_nothing_to_read():
    """The fill bar is never read (its low may predate the fill)."""
    same_day = [_tp1_exit("2024-01-01")]
    assert _rest(_bars(d2=(100.0, 90.0, 99.0)), exits=same_day) == _tp1(day="2024-01-01")
    only = {k: v for k, v in QUIET.items() if k <= "2024-01-01"}
    assert _rest(only, exits=same_day, exit_date="2024-01-01") == _tp1(day="2024-01-01")
    # target 1 on the first bar after the fill: no bar between, only the flag
    next_day = [_tp1_exit("2024-01-02")]
    assert _rest(_bars(d2=(100.0, 95.0, 107.0)), exits=next_day) == _tp1(day="2024-01-02", bar=True)


def test_a_split_restated_row_is_read_in_its_new_basis():
    """A 2-for-1 split while the row was open: mark_sanity restates the row's
    prices, vivek_run the fill-bar stamps, and the vendor rewrites the bars."""
    pos = _held("BHP", fill_bar=dict(PROVEN), tp1_hit=True, stop=100.0, booked_pct=0.25,
                exits=[_tp1_exit()])
    mark_sanity._apply_split(pos, 2.0, "2024-01-05", 105.0, 52.5, "asx")
    vr._restate_fill_stamps(pos, pos["splits"][-1]["ratio"])
    assert (pos["entry"], pos["risk"], pos["fill_bar"]["open"]) == (50.0, 2.0, 50.0)
    pos.update(status="closed", exit_reason="trail", exit_date="2024-01-08")
    halved = lambda rows: {k: tuple(x / 2 for x in v) for k, v in rows.items()}   # noqa: E731
    vr._stamp_resting_stop(pos, _daily(halved(_bars(d3=(95.0, 94.0, 99.0)))))
    assert pos["resting_stop"] == _tp1("2024-01-03", 47.5, -1.25)
    # the stamp is no fill stamp: nothing restates it, and a closed row is never restated
    assert not any("resting_stop" in path for path in vr._STAMP_PRICE_PATHS)
    # without the restatement of fill_bar the frame would read HALF the fill: no key
    # (it reads like a dividend: low, so a touch is not known)
    stale = _ran(entry=50.0, risk=2.0)
    assert vr._resting_stop_tp1(stale, _daily(halved(_bars(d3=(95.0, 94.0, 99.0))))) is None


@pytest.mark.parametrize("change,why", [
    ({"exit_reason": "manual"}, "a hand close is no rules close"),
    ({"exit_reason": None}, "no exit reason is a human act"),
    ({"status": "open"}, "not closed"),
    ({"direction": "short"}, "a short"),
    ({"tp1_hit": None}, "target 1 not known"),
    ({"tp1_hit": 1}, "target 1 not a flag"),
    ({"resting_stop": dict(NULLS)}, "already stamped"),
])
def test_the_widened_stamp_leaves_these_rows_alone(change, why):
    pos = _ran(**change)
    before = json.dumps(pos, sort_keys=True)
    vr._stamp_resting_stop(pos, _daily(_bars(d2=(100.0, 95.0, 99.0))))
    assert json.dumps(pos, sort_keys=True) == before, why


@pytest.mark.parametrize("reason", config.VIVEK_BOT_RULES_EXITS)
def test_every_rules_exit_of_a_target_one_row_is_stamped(reason):
    pos = _ran(exit_reason=reason)
    vr._stamp_resting_stop(pos, _daily(_bars()))
    assert pos["resting_stop"] == _tp1()


def test_a_row_that_never_reached_target_one_keeps_its_three_keys_exactly():
    pos = _closed_long(fill_bar=dict(PROVEN), exits=[_tp1_exit("2024-01-02")])   # tp1_hit False
    rows = {**QUIET, "2024-01-03": (97.5, 95.0, 95.5)}
    vr._stamp_resting_stop(pos, _daily(rows))
    assert pos["resting_stop"] == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}
    assert list(pos["resting_stop"]) == ["hit", "px", "r"]


# -- through a real run ----------------------------------------------------------

TRAILED = {**QUIET, "2024-01-03": (101.0, 98.5, 99.0)}       # _trailing(): TP1 on Tue 2 Jan


def test_a_real_trail_close_carries_the_widened_stamp_and_the_book_still_audits(
        tmp_path, monkeypatch):
    bk = _manage(tmp_path, monkeypatch, [_trailing(fill_bar=dict(PROVEN))], _daily(TRAILED), WED)
    (row,) = bk["closed"]
    assert row["exit_reason"] == "trail"
    assert row["resting_stop"] == _tp1(day="2024-01-02")
    assert row["stop_bar"] == {"date": "2024-01-03", "open": 101.0, "low": 98.5}
    (disk,) = _saved(tmp_path)["closed"]
    assert disk["resting_stop"] == row["resting_stop"] and list(disk["resting_stop"]) == TP1_KEYS
    assert vr.verify_books(head=False) == []


def test_a_raising_widened_stamp_costs_one_warning_and_never_the_close(
        tmp_path, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("stamp bug \u2013 test")
    monkeypatch.setattr(vr, "_resting_stop_tp1", boom)
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = _manage(tmp_path, monkeypatch, [_trailing(fill_bar=dict(PROVEN))], _daily(TRAILED), WED)
    (row,) = bk["closed"]
    (disk,) = _saved(tmp_path)["closed"]
    assert disk["exit_reason"] == "trail" and disk["realized_r"] == row["realized_r"]
    assert "resting_stop" not in disk and "stop_bar" in disk and "closed_at" in disk
    (warn,) = [r.getMessage() for r in caplog.records
               if "resting-stop stamp skipped" in r.getMessage()]
    assert row["id"] in warn and warn.isascii()


def _run_twice(tmp_path, monkeypatch):
    _manage(tmp_path, monkeypatch, [_trailing(fill_bar=dict(PROVEN))], _daily(TRAILED), WED)
    vr.run_market("asx", [], {"BHP.AX": _daily({**TRAILED, "2024-01-04": (96.0, 95.0, 97.0)})},
                  [{"symbol": "BHP", "yf": "BHP.AX"}], now=_aest(2024, 1, 4, 11, 0))
    book = _saved(tmp_path)
    book.pop("updated_at", None)
    for row in book["open"] + book["closed"]:
        row.pop("closed_at", None)
    return book


def test_the_widened_stamp_moves_no_trade(tmp_path, monkeypatch):
    on = _run_twice(tmp_path / "on", monkeypatch)
    assert on["closed"][0]["resting_stop"]["tp1"] is True
    monkeypatch.setattr(vr, "_stamp_resting_stop", lambda *a, **k: None)
    off = _run_twice(tmp_path / "off", monkeypatch)
    assert "resting_stop" not in off["closed"][0]
    on["closed"][0].pop("resting_stop")
    assert on == off


# -- 2 . the read ----------------------------------------------------------------

FILL = {"date": "2026-12-23", "open": 10.0}
DAY0 = dt.date(2027, 1, 4)                                  # a Monday


def _close(i, diff=0.0, *, booked=-1.3, market="asx", tp1=False, tp1_bar=False, day=None, **kw):
    """Rules close number i (one a calendar day from 4 Jan 2027) whose resting
    order would have done `diff` R better than the book did (0 = never filled)."""
    if diff:
        stamp = {"hit": "2026-12-28", "px": 9.0, "r": round(booked + diff, 4)}
    else:
        stamp = dict(NULLS)
    if tp1:
        stamp.update(tp1=True, tp1_day="2026-12-30", tp1_bar=tp1_bar)
    row = _row(f"S{i:03d}", booked, "trail" if tp1 else "stop", market=market, cycle="hc4-4",
               entry_date="2026-12-23", exit_date=day or (DAY0 + dt.timedelta(days=i)).isoformat(),
               fill_bar=dict(FILL), resting_stop=stamp, cost_r=0.0)
    row.update(kw)
    return row


def _mixed(n, lift=0.0):
    """n closes whose differences vary inside every week: 0, 0.2, 0.4, 0, ..."""
    return [_close(i, (0.0, 0.2, 0.4)[i % 3] + (lift if i % 3 else 0.0)) for i in range(n)]


def test_the_numbers_are_the_ones_written_down_before_any_figure():
    assert (config.VIVEK_PACK_RESTING_FROM, config.VIVEK_PACK_RESTING_READ_N,
            config.VIVEK_PACK_RESTING_DEADLINE, config.VIVEK_PACK_RESTING_MIN_N,
            config.VIVEK_PACK_RESTING_ERRORS) == ("2026-12-22", 150, "2027-09-30", 80, 2.5)
    law = " ".join((ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8").split())
    law = law.split("### A. Where a stop gets filled", 1)[1].split("### B.", 1)[0]
    for words in ("row opened on or after 22 Dec 2026 that carries `fill_bar` and the stamp",
                  "on the day the 150th such close lands or on 30 Sep 2027, whichever is first",
                  "Under 80 by then is NO READ",
                  "above zero by 2.5 errors or more and above zero in both halves of the closes "
                  "by exit date",
                  "Anything else is NOT SHOWN", "with its error taken by exit week",
                  "it counts as not touched and is counted apart",
                  "R saved a trade by where the stop is filled"):
        assert words in law, words


def test_the_difference_is_the_resting_r_less_the_booked_r_before_costs():
    # stopped late by a scan: booked -1.3R net of 0.02R costs, the order would have got -1R
    late = _close(0, booked=-1.3, cost_r=0.02, resting_stop={"hit": "2026-12-28", "px": 9.0, "r": -1.0})
    assert dp.stop_fill_diff(late) == pytest.approx(-1.0 - (-1.3 + 0.02))
    # a runner the order would have stopped first: +1.5R booked net, -1R resting
    ran = _close(1, booked=1.5, tp1=True, cost_r=0.02,
                 resting_stop={"hit": "2026-12-28", "px": 9.0, "r": -1.0, "tp1": True,
                               "tp1_day": "2026-12-30", "tp1_bar": False})
    assert dp.stop_fill_diff(ran) == pytest.approx(-1.0 - (1.5 + 0.02))
    # never filled: the book's own result stands on both sides
    assert dp.stop_fill_diff(_close(2)) == 0.0
    assert dp.stop_fill_diff(_close(3, booked=2.0, tp1=True, tp1_bar=True)) == 0.0


def test_which_closes_are_in_the_read_and_which_are_counted_as_left_out():
    keep = [_close(2), _close(0, 0.3), _close(1, tp1=True)]
    out = [_close(9, 0.3, exit_reason="manual"),                       # a hand close: not even counted
           _close(9, 0.3, entry_date="2026-12-21"),                    # opened before the stamps
           _close(9, 0.3, fill_bar=None),                              # no fill_bar
           _close(9, 0.3, resting_stop=None),                          # no stamp: not known
           _close(9, 0.3, resting_stop={"hit": "2026-12-28", "px": 9.0, "r": None})]   # unreadable
    rows, bare = dp.stop_fill_rows(out + keep)
    assert [r["symbol"] for r in rows] == ["S000", "S001", "S002"], "oldest exit first"
    assert bare == 3
    v = dp.stop_fill_read(out + keep, "2027-01-10")
    assert (v["n"], v["bare"], v["tp1"], v["filled"], v["verdict"]) == (3, 3, 1, 1, "TOO EARLY")


def test_too_early_until_the_150th_close_or_the_day():
    rows = _mixed(149, lift=0.3)
    for today in ("2027-01-01", "2027-09-30"):               # the day itself has not passed
        v = dp.stop_fill_read(rows, today)
        assert v["verdict"] == "TOO EARLY" and "read" not in v and v["by_deadline"] == 149
    assert dp.stop_fill_read([], "2027-01-01")["verdict"] == "TOO EARLY"


def test_no_read_under_80_closes_on_the_day():
    rows = _mixed(79, lift=0.3)
    v = dp.stop_fill_read(rows, "2027-10-01")
    assert v["verdict"] == "NO READ" and "read" not in v and v["by_deadline"] == 79
    # closes that land after the day do not rescue it: the read was that day's
    late = [_close(i, 0.4, day=f"2027-10-{i + 1:02d}") for i in range(20)]
    v = dp.stop_fill_read(rows + late, "2027-11-01")
    assert (v["verdict"], v["n"], v["by_deadline"]) == ("NO READ", 99, 79)
    # the 80th makes it a read, of the closes dated up to the day
    v = dp.stop_fill_read(_mixed(80, lift=0.3) + late, "2027-10-01")
    assert v["verdict"] == "SHOWS A SAVING" and (v["read"]["n"], v["read"]["on"]) == (80, "2027-09-30")


def test_shows_a_saving_needs_2_5_errors_and_both_halves():
    rows = _mixed(150, lift=0.3)
    v = dp.stop_fill_read(rows, "2027-06-01")                # the date no longer matters
    r = v["read"]
    assert v["verdict"] == "SHOWS A SAVING" and r["n"] == 150 and r["on"] == rows[-1]["exit_date"]
    # the error is the ONE week-clustered one, by EXIT week
    weeks = {}
    for row in rows:
        weeks.setdefault(dt.date.fromisoformat(row["exit_date"]).isocalendar()[:2], []).append(
            dp.stop_fill_diff(row))
    assert r["se"] == pytest.approx(aer.clustered_se(list(weeks.values()))) and r["weeks"] == len(weeks)
    assert r["avg"] == pytest.approx(sum(dp.stop_fill_diff(x) for x in rows) / 150)
    assert r["errors"] == pytest.approx(r["avg"] / r["se"]) and r["errors"] >= 2.5
    assert (r["first"]["n"], r["second"]["n"]) == (75, 75)
    assert r["first"]["avg"] > 0 and r["second"]["avg"] > 0
    # the same verdict whatever day it is asked on, and the 151st close is not in it
    more = rows + [_close(150, -500.0)]
    again = dp.stop_fill_read(more, "2027-12-31")
    assert again["verdict"] == "SHOWS A SAVING" and again["read"]["avg"] == pytest.approx(r["avg"])
    assert again["so_far"]["avg"] < 0, "described, never judged"


def test_not_shown_when_the_average_is_under_2_5_errors():
    # above zero in both halves, but each half is one week of big savings among small losses
    rows = [_close(i, 3.0 if i % 75 < 7 else -0.05) for i in range(150)]
    v = dp.stop_fill_read(rows, "2027-06-01")
    r = v["read"]
    assert r["first"]["avg"] > 0 and r["second"]["avg"] > 0
    assert r["avg"] > 0 and 0 < r["errors"] < 2.5 and v["verdict"] == "NOT SHOWN"
    # an average at or under zero is NOT SHOWN however small its error
    flat = dp.stop_fill_read([_close(i) for i in range(150)], "2027-06-01")
    assert flat["verdict"] == "NOT SHOWN" and flat["read"]["avg"] == 0
    worse = dp.stop_fill_read(_mixed(150, lift=-0.9), "2027-06-01")
    assert worse["verdict"] == "NOT SHOWN" and worse["read"]["avg"] < 0


def test_not_shown_when_one_half_is_not_above_zero():
    late = [_close(i) if i < 75 else _close(i, (0.5, 0.7, 0.9)[i % 3]) for i in range(150)]
    v = dp.stop_fill_read(late, "2027-06-01")
    r = v["read"]
    assert r["errors"] >= 2.5 and r["first"]["avg"] == 0 and r["second"]["avg"] > 0
    assert v["verdict"] == "NOT SHOWN"
    early = [_close(i, (0.5, 0.7, 0.9)[i % 3]) if i < 75 else _close(i, -0.01) for i in range(150)]
    v = dp.stop_fill_read(early, "2027-06-01")
    assert v["read"]["errors"] >= 2.5 and v["read"]["second"]["avg"] < 0 and v["verdict"] == "NOT SHOWN"


def test_one_exit_week_has_no_error_and_cannot_show_a_saving():
    rows = [_close(i, 0.4, day="2027-01-05") for i in range(150)]
    v = dp.stop_fill_read(rows, "2027-06-01")
    assert v["read"]["se"] is None and v["read"]["errors"] is None and v["verdict"] == "NOT SHOWN"


def test_the_target_one_bar_rows_are_counted_apart_and_the_markets_printed_apart():
    rows = ([_close(i, 0.2) for i in range(4)]
            + [_close(4 + i, tp1=True, tp1_bar=True, booked=1.0, market="nasdaq") for i in range(3)]
            + [_close(7, -2.5, tp1=True, booked=1.5, market="nasdaq")])
    v = dp.stop_fill_read(rows, "2027-01-20")
    assert (v["n"], v["tp1"], v["tp1_bar"], v["filled"]) == (8, 4, 3, 5)
    assert v["markets"]["asx"]["n"] == 4 and v["markets"]["asx"]["avg"] == pytest.approx(0.2)
    assert v["markets"]["nasdaq"]["n"] == 4 and v["markets"]["nasdaq"]["avg"] == pytest.approx(-0.625)
    assert v["markets"]["crypto"]["n"] == 0
    text = "\n".join(dp.stop_fill_lines(v))
    assert "counted as not touched): 3" in text
    assert "    asx     n=4   avg +0.200R" in text and "    nasdaq  n=4   avg -0.625R" in text
    assert "crypto" not in text


def _printed(root, today):
    buf = io.StringIO()
    assert dp.main([], root=str(root), out=buf, today=today) == 0
    return buf.getvalue()


def _section(text):
    assert text.count("\n## Where the stop is filled") == 1
    return text.split("\n## Where the stop is filled", 1)[1].split("\n## ", 1)[0]


def test_the_pack_prints_the_section_with_the_date_it_is_handed(tmp_path):
    root = _book(tmp_path, _mixed(90, lift=0.3) + [_close(95, 0.3, resting_stop=None)])
    early = _section(_printed(root, "2027-03-01"))
    assert "TOO EARLY: 90 of 150 closes; one read, on the 150th or on 2027-09-30 if sooner" in early
    assert "left out: 1 more rules close from that day" in early
    assert "left out whether or not they touched the stop" in early
    assert "so far, description only" in early and "SHOWS A SAVING" not in early
    read = _section(_printed(root, "2027-10-01"))
    assert "SHOWS A SAVING: R saved a trade by where the stop is filled, read once on 2027-09-30" in read
    assert "first half by exit date n=45" in read and "second half n=45" in read
    assert "it says nothing about which shares to buy" in read
    thin = _section(_printed(_book(tmp_path, _mixed(12)), "2027-10-01"))
    assert "NO READ: 12 closes by 2027-09-30, under the 80 a read needs" in thin
    for text in (early, read, thin):
        assert text.isascii()
        for raw in ("None", "nan", "{", "-0.000R"):
            assert raw not in text, raw
        assert not [ln for ln in text.splitlines() if ln.strip().startswith("PR-")]


def test_the_real_checkout_prints_the_section_once():
    text = _printed(ROOT, "2026-12-29")
    part = _section(text)
    closed, _ = dp.load_book(str(ROOT))
    v = dp.stop_fill_read(closed, "2026-12-29")
    assert f"stamp: {v['n']} (" in part and v["verdict"] in part


def test_the_before_target_one_table_does_not_take_the_new_rows():
    old = [_close(0, 0.3, entry_date="2026-12-23"), _close(1)]
    before = dp.resting_stop_report(old)
    wide = old + [_close(2, -2.5, tp1=True, booked=1.5), _close(3, tp1=True, booked=0.4)]
    assert dp.resting_stop_report(wide) == before
    # the scoreboard counts every readable stamp at its resting value, these included
    assert dp.scoreboard(wide)["stamped"] == 4


def test_it_is_a_pack_section_not_a_register_line_and_nothing_else_reads_its_numbers():
    assert [p["id"] for p in dp.PREREG] == [f"PR-{i}" for i in range(22)]
    assert not any("resting" in json.dumps(p).lower() for p in dp.PREREG)
    names = [n for n in dir(config) if n.startswith("VIVEK_PACK_RESTING_")]
    assert len(names) == 5
    pack = SCRIPT.read_text(encoding="utf-8")
    allowed = {ROOT / "scanner" / "config.py", SCRIPT}
    readers = []
    for base, suffixes in (("scanner", (".py",)), ("phasemap", (".py",)), ("scripts", (".py", ".sh")),
                           ("functions", (".js",)), ("public/js", (".js",)),
                           (".github/workflows", (".yml",))):
        for f in sorted((ROOT / base).rglob("*")):
            if f.suffix in suffixes and f not in allowed and "__pycache__" not in f.parts:
                if "VIVEK_PACK_RESTING" in f.read_text(encoding="utf-8", errors="replace"):
                    readers.append(str(f.relative_to(ROOT)))
    assert readers == []
    for name in names:
        assert f"config.{name}" in pack, name
    # and nothing that decides reads the stamp's new keys
    for mod in ("vivek_bot", "vivek_guard", "kill_switch", "mark_sanity"):
        src = (ROOT / "scanner" / "broker" / f"{mod}.py").read_text(encoding="utf-8")
        for key in ("resting_stop", "tp1_bar", "tp1_day"):
            assert key not in src, (mod, key)
