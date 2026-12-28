"""The small-shares exams read ONE calendar, the market's (settled 28 Dec 2026, when two separately written
copies of the exam were laid side by side; docs/DECISIONS_2026-10-14.md, "Check one").

The pass mark: "A session is a day on which at least a quarter of the market's listed shares trade", and "A
price on a day the market was shut fills nothing". A piece of the run reads its calendar off its own names, a
sixteenth of the list. Where that is not the market's, the pool finds the piece's trades again on the market's
(``lens_trial.found_again``). What is pinned here:

* cutting the list into pieces changes no trade and no count, also when a piece's own calendar is off;
* a piece whose calendar IS the market's is left exactly as it was, and its report says nothing new;
* the trades found again are written into the report whole, for a second copy to lay beside its own;
* the exam of 23 December ("four") is left as it was run.

SIMULATION ONLY: no trade path reads any of this.
"""

from __future__ import annotations

import pathlib

import numpy as np
import pytest

from scanner import config, lens_trial as lt, lens_trial_rules as R
from tests.test_small_trial_more import _world, made_up_market

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _key(t: dict) -> tuple:
    return t["who"], t["row"], t["sym"], t["sig"], t["day"], t["px"], repr(t["legs"])


def _reference(frames: dict) -> tuple[list[dict], dict, np.ndarray]:
    """What the exam finds when every share is read on the calendar all of them give together."""
    shares = [R.bars_of(t, "asx", f, t, "Materials") for t, f in frames.items() if t != "STW.AX"]
    days = R.sessions_of(shares)
    trades, counts = [], {}
    for b in shares:
        found, c = R.trades_of(b, days, exam="small")
        trades += found
        lt._add(counts, c)
    return trades, lt._in_order(counts), days


@pytest.fixture(scope="module")
def odd_day():
    """A made-up market in which one day is a session of the market and not of piece 1: on the day one of piece
    1's shares is bought, none of that piece's other names trades (the vendor sent them flat bars with no
    volume), while every name of piece 2 does."""
    frames, fund = made_up_market(n=48, last="2023-06-30", seed=11)
    frames = dict(frames)
    first, _counts, _days = _reference(frames)
    mine = list(frames)[0::2]                                   # piece 1 of 2 takes every other name of the list
    bought = next(t for t in first if t["who"] == "specs" and t["row"] == "judged" and t["sym"] in mine)
    day = np.datetime64(int(bought["day"]), "D")
    for name in mine:
        if name == bought["sym"]:
            continue
        f = frames[name].copy()
        at = f.index.get_loc(day)
        f.iloc[at, :4] = f["Close"].iloc[at - 1]                # flat at the close before ...
        f.iloc[at, 4] = 0.0                                     # ... and nothing traded
        frames[name] = f
    frames["STW.AX"] = fund
    return frames, bought


def _run(monkeypatch, tmp_path, frames: dict, pieces: int) -> tuple[dict, pathlib.Path]:
    _world(monkeypatch, frames, [])
    monkeypatch.setattr(config, "LENS_TRIAL_BLIND_RUNS", 2)
    doc = lt.make_list(pieces, "small")
    at = tmp_path / f"in{pieces}"
    for k in range(1, pieces + 1):
        lt.save_piece(at, lt.run_piece(doc, k))
    return doc, at


def test_a_piece_whose_calendar_is_not_the_markets_has_its_trades_found_again(odd_day, monkeypatch, tmp_path):
    frames, bought = odd_day
    want, counts, days = _reference(frames)
    assert bought["day"] in days and _key(bought) in {_key(t) for t in want}, "the market traded that day"
    doc, at = _run(monkeypatch, tmp_path, frames, 2)
    # the piece alone: that day is no session of its own, so it buys the share a session late or not at all
    alone = lt.load_piece(at, 1)
    assert bought["day"] not in R.sessions_of(alone["shares"])
    assert _key(bought) not in {_key(t) for t in alone["trades"]}
    got = lt.pool(doc, at)
    assert got["calendar_days_apart"] == {"asx": 1}
    assert got["found_again"]["asx"]["pieces"] == [1], "piece 2 reads the market's calendar already"
    assert sorted(map(_key, got["trades"]["asx"])) == sorted(map(_key, want)), "the trades of the market's calendar"
    assert got["counts"]["asx"] == counts and not got["off_calendar"]["asx"]
    mine = {b.ticker for b in alone["shares"]}
    assert sorted(map(_key, got["found_again"]["asx"]["trades"])) == sorted(_key(t) for t in want if t["sym"] in mine)
    # one piece and two: the same trades and the same counts, and with one piece nothing is found again
    doc1, at1 = _run(monkeypatch, tmp_path, frames, 1)
    one = lt.pool(doc1, at1)
    assert "found_again" not in one and one["calendar_days_apart"] == {"asx": 0}
    assert sorted(map(_key, one["trades"]["asx"])) == sorted(map(_key, got["trades"]["asx"]))
    assert one["counts"] == got["counts"]


def test_the_report_says_which_pieces_and_carries_their_trades_whole(odd_day, monkeypatch, tmp_path):
    frames, _bought = odd_day
    doc, at = _run(monkeypatch, tmp_path, frames, 2)
    rep = lt.pooled_report(doc, at)
    assert rep["run"]["markets"]["asx"]["found_again"] == [1]
    assert rep["found_again"]["asx"]["pieces"] == [1]
    assert all({"who", "row", "sym", "sig", "day", "px", "legs"} <= set(t) for t in rep["found_again"]["asx"]["trades"])
    text = "\n".join(lt.report_lines(rep))
    assert ("- ASX: the pieces' own calendars and the one all the shares give together differ 1 times in all. A session "
            "is a day on which a quarter of the MARKET's shares trade, so the trades of piece 1 were found again on the "
            "calendar all the shares give together") in text
    assert "a few trades round those days may be missing" not in text
    # the same market in one piece: nothing found again, and no word of it in the report or its file
    doc1, at1 = _run(monkeypatch, tmp_path, frames, 1)
    rep1 = lt.pooled_report(doc1, at1)
    assert "found_again" not in rep1 and "found_again" not in rep1["run"]["markets"]["asx"]
    assert "found again" not in "\n".join(lt.report_lines(rep1))
    cells = lambda r: [(c["who"], c["row"], c["trades"], c["verdict"], c["lead"]["per_trade"], c["lead"]["t"])
                       for c in r["answer"]["cells"]]
    assert cells(rep1) == cells(rep), "cutting it changes no figure"


def test_small_through_pieces_and_pool_is_the_mornings_exam_where_the_calendars_agree(monkeypatch, tmp_path):
    """The law: "`small` stays this morning's exam". Through plan, pieces and pool, on a market whose pieces all
    read the market's calendar (as every share trading every session gives): the pool hands on the pieces' own
    trades untouched, they are the trades one calendar gives (which tests/test_small_trial_more.py holds to the
    morning's code by its fingerprint), and neither the pool nor the report has a word of the correction."""
    frames, fund = made_up_market(n=48, last="2023-06-30", seed=11)
    frames = dict(frames)
    want, counts, _days = _reference(frames)
    frames["STW.AX"] = fund
    doc, at = _run(monkeypatch, tmp_path, frames, 2)
    own = [t for k in (1, 2) for t in lt.load_piece(at, k)["trades"]]
    got = lt.pool(doc, at)
    assert got["calendar_days_apart"] == {"asx": 0} and "found_again" not in got and "first_way" not in got
    assert sorted(map(_key, got["trades"]["asx"])) == sorted(map(_key, own)) == sorted(map(_key, want))
    assert got["counts"]["asx"] == counts and not got["off_calendar"]["asx"]
    rep = lt.pooled_report(doc, at)
    assert not {"found_again", "first_way"} & set(rep) and "window" not in rep["run"]
    text = "\n".join(lt.report_lines(rep))
    assert text.startswith("# The small end of the ASX\n")
    for word in ("found again", "put together the first way", "The download reached past them"):
        assert word not in text, word


def test_both_answers_are_printed_where_the_correction_changed_the_trades(odd_day, monkeypatch, tmp_path):
    """The law: "If a test itself turns out wrong it is fixed and run again, and both answers are printed." Where a
    piece's calendar is not the market's, a run of `small` no longer marks what the morning's code marked. So the
    report carries the same run put together the first way as well: every piece's own trades, less those the pool
    dropped, marked by the same marking. The corrected answer stands."""
    frames, bought = odd_day
    doc, at = _run(monkeypatch, tmp_path, frames, 2)
    # the first way, worked out here from the saved pieces alone
    pieces = [lt.load_piece(at, k) for k in (1, 2)]
    days = R.sessions_of([b for g in pieces for b in g["shares"]])
    first, dropped = lt.on_calendar([t for g in pieces for t in g["trades"]], days)
    got = lt.pool(doc, at)
    assert sorted(map(_key, got["first_way"]["asx"])) == sorted(map(_key, first))
    now = sorted(map(_key, got["trades"]["asx"]))
    assert sorted(map(_key, first)) != now and _key(bought) in now and _key(bought) not in set(map(_key, first))
    assert dropped or len(first) != len(now), "the correction changed which trades are marked here"
    rep = lt.pooled_report(doc, at)
    was = rep["first_way"]
    assert was["pieces"] == {"asx": [1]} and was["trades_found"] == {"asx": len(first)}
    # marked the first way: what the marking gives when it is handed those trades and no others
    old = lt._score().mark(lt._exam({**got, "trades": {"asx": first}}, "small"))
    figures = lambda cells: [(c["who"], c["row"], c["place"], c["trades"], c["verdict"], c["bar"], c["lead"]["per_trade"],
                              c["lead"]["t"], c["scaled"]["t"]) for c in cells if c["place"] != "both"]
    assert figures(was["cells"]) == figures(old["cells"]) and was["bar"] == old["bar"]
    assert [(c["who"], c["row"]) for c in was["cells"]] == [(c["who"], c["row"]) for c in rep["answer"]["cells"]]
    text = "\n".join(lt.report_lines(rep))
    assert text.isascii() and "## The same run, put together the first way" in text
    for want in ("In this run that was ASX piece 1. The answer above is the corrected one, and it is the one that stands.",
                 "The blind runs were not run a second time for it.",
                 "| who | where | trades, first | trades | lead %, first | lead % |"):
        assert want in text, want
    differ = lt._ways_differ(rep)
    assert ("Every verdict is the same either way." in text) == (not differ)
    first_screen = " ".join(lt._in_short(rep))
    assert "Put together the way the first run of 28 Dec 2026 was" in first_screen
    assert ("every verdict is the same" in first_screen) == (not differ)
    # a verdict that is not the same either way is said on the first screen and in the section, by name
    rep["first_way"]["cells"][0]["verdict"] = "PASS" if rep["answer"]["cells"][0]["verdict"] != "PASS" else "NOT SHOWN"
    assert lt._ways_differ(rep) == ["Specs (ASX)"]
    assert "THE VERDICT DIFFERS for Specs (ASX)" in " ".join(lt._in_short(rep))
    assert "**The verdict differs for Specs (ASX).**" in "\n".join(lt._both_ways(rep))


def test_the_sentences_it_stands_on_are_the_pass_marks_own():
    law = " ".join((ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8").split())
    said = " ".join(lt.found_again.__doc__.split())
    for sentence in ("A session is a day on which at least a quarter of the market's listed shares trade",
                     "A price on a day the market was shut fills nothing"):
        assert sentence in law and sentence in said
    assert ("Where one of these is not what the pass marks above it say, the pass mark wins and the first program is "
            "wrong.") in law
    # what makes the report print both answers, and what keeps `small` the name of the morning's exam
    for sentence in ("If a test itself turns out wrong it is fixed and run again, and both answers are printed.",
                     "`small` stays this morning's exam.",
                     "Code that does not do what the text says is corrected, in whichever copy it is, and that is said."):
        assert sentence in law, sentence
    assert "both answers are printed" in " ".join(lt.first_way.__doc__.split())


def test_the_exam_of_23_december_is_left_as_it_was_run():
    """``pool`` finds nothing again for "four": that exam was run and checked as it stood."""
    import inspect
    src = inspect.getsource(lt.pool)
    assert 'exam != "four"' in src and "found_again(exam" in src
