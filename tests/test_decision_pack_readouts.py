"""The decision pack's report-only readouts from the owner's "20 more" (2 Nov).

#4 how far past the stop each stop-out filled, split (where the archive has
   the day's bar) into the gap at the open and the scan's lag
#5 what cutting every rules close at -0.5R adverse would have booked
#6 R per slot-month, the decision replay's pass metric, on the live book

And what the pack prints: the words beside each checkpoint, and money in the
currency it was made in.
"""
from __future__ import annotations

import io
import json

import pytest

from tests.test_decision_pack import _book, _open, _pr, _row, dp


def _archive(root, sym, bars):
    d = root / "data" / "history" / "asx"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sym}.json").write_text(json.dumps({"symbol": sym, "bars": bars}), encoding="utf-8")


def _stop(sym, exit_price, *, market="asx", day="2026-10-20", carried=None, **kw):
    """Entry 10, stop 9 (1R = 1), filled at `exit_price`."""
    return _row(sym, -(10 - exit_price), "stop", market=market, exit_date=day,
                entry=10.0, risk=1.0, stop=9.0, exit_price=exit_price,
                day_marks={day: carried} if carried else {}, **kw)


# -- #4 stop fills ---------------------------------------------------------------

def test_a_stop_that_gapped_splits_into_the_gap_and_the_scans_lag(tmp_path):
    """Opened at 8.80 (through the 9.00 stop: 0.20R of gap nobody could
    avoid), filled at 8.60 by the next scan: 0.20R more was the lag."""
    _archive(tmp_path, "GAP", [["2026-10-19", 9.5, 9.6, 9.4, 9.5, 1], ["2026-10-20", 8.8, 8.9, 8.5, 8.6, 1]])
    a = dp.stop_audit(str(tmp_path), [_stop("GAP", 8.6)])["asx"]
    assert a["n"] == 1 and a["with_bar"] == 1
    assert a["slip_total"] == pytest.approx(0.4)
    assert a["gap_total"] == pytest.approx(0.2) and a["lag_total"] == pytest.approx(0.2)


def test_a_stop_crossed_inside_the_session_is_all_lag(tmp_path):
    _archive(tmp_path, "DAY", [["2026-10-19", 9.5, 9.6, 9.4, 9.5, 1], ["2026-10-20", 9.4, 9.5, 8.6, 8.7, 1]])
    a = dp.stop_audit(str(tmp_path), [_stop("DAY", 8.7)])["asx"]
    assert a["gap_total"] == pytest.approx(0.0) and a["lag_total"] == pytest.approx(0.3)


def test_the_adjusted_archive_is_rescaled_to_the_traded_prices(tmp_path):
    """The archive is dividend-adjusted (prior close 9.025 where the book
    carried 9.50 into the session): its 8.55 open is 9.00 as traded -- right
    at the stop, so no gap."""
    _archive(tmp_path, "ADJ", [["2026-10-19", 9.0, 9.1, 9.0, 9.025, 1], ["2026-10-20", 8.55, 8.6, 8.2, 8.3, 1]])
    a = dp.stop_audit(str(tmp_path), [_stop("ADJ", 8.7, carried=9.5)])["asx"]
    assert a["gap_total"] == pytest.approx(0.0, abs=1e-9)
    assert a["lag_total"] == pytest.approx(0.3)


def test_a_split_sized_scale_or_a_missing_bar_is_not_guessed(tmp_path):
    _archive(tmp_path, "SPL", [["2026-10-19", 4.7, 4.8, 4.6, 4.75, 1], ["2026-10-20", 4.4, 4.5, 4.3, 4.35, 1]])
    a = dp.stop_audit(str(tmp_path), [_stop("SPL", 8.7, carried=9.5),          # 2x: a split
                                      _stop("NOPE", 8.8),                        # no file
                                      _stop("NAS", 8.9, market="nasdaq")])
    assert a["asx"]["n"] == 2 and a["asx"]["with_bar"] == 0
    assert a["nasdaq"] == {"n": 1, "avg_exit_r": pytest.approx(-1.1), "slip_total": pytest.approx(0.1),
                           "slip_avg": pytest.approx(0.1), "with_bar": 0, "stamped": 0,
                           "gap_total": 0.0, "lag_total": 0.0}


# -- #5 the -0.5R cut ---------------------------------------------------------

def test_the_cut_books_minus_half_r_less_costs_and_counts_the_winners_it_kills():
    rows = [_row("A", -1.10, "stop", mae_r=-1.05, cost_r=0.02),            # saved 0.58R
            _row("B", +1.50, "trail", mae_r=-0.70, cost_r=0.02),           # a winner, cut
            _row("C", -0.30, "time", mae_r=-0.40),                         # never reached it
            _row("D", -1.00, "manual", mae_r=-1.0)]                        # a hand close: out
    m = dp.mae_cut_whatif(rows)
    assert (m["n"], m["hit"], m["winners_cut"]) == (3, 2, 1)
    assert m["rules_total"] == pytest.approx(0.10)
    assert m["cut_total"] == pytest.approx(-0.52 - 0.52 - 0.30)
    assert dp.mae_cut_whatif(rows, tag="hc4-2")["n"] == 0


# -- #6 R per slot-month ----------------------------------------------------------

def test_r_per_slot_month_counts_each_slots_days_and_open_rows_to_today():
    closed = [_row("A", 1.0, "time", entry_date="2026-09-01", exit_date="2026-10-01")]   # 30 days
    opn = [dict(_row("B", 0.0, "open", entry_date="2026-10-01"), status="open", unreal_r=0.5)]
    assert dp.r_per_slot_month(closed)["slot_months"] == pytest.approx(30 / 30.4375, abs=0.01)
    both = dp.r_per_slot_month(closed + opn, today="2026-10-31")
    assert both["r_per_slot_month"] == pytest.approx(1.5 / (60 / 30.4375), abs=1e-3)
    assert dp.r_per_slot_month(opn)["r_per_slot_month"] is None          # open needs a today


def test_the_pack_prints_all_three_and_reads_today_from_the_book(tmp_path):
    root = _book(tmp_path, [_stop("X", 8.8, day="2026-10-21")],
                 [dict(_row("Y", 0.0, "open", market="nasdaq"), status="open", unreal_r=0.2,
                       last_mark_day="2026-10-30")])
    buf = io.StringIO()
    assert dp.main([], root=str(root), out=buf) == 0
    text = buf.getvalue()
    for want in ("## Stops: how far past the stop they filled", "## What-if: cut at -0.5R",
                 "## R per slot-month", "book day 2026-10-30"):
        assert want in text, want
    assert text.isascii()


# -- what the pack prints ----------------------------------------------------------

def _printed(root):
    buf = io.StringIO()
    assert dp.main([], root=str(root), out=buf) == 0
    return buf.getvalue()


def _lines(text, start):
    """The first line starting with `start` (stripped) and the remarks indented under it."""
    rows = text.splitlines()
    i = next(k for k, ln in enumerate(rows) if ln.strip().startswith(start))
    j = i + 1
    while j < len(rows) and rows[j].startswith("        "):
        j += 1
    return [ln.strip() for ln in rows[i:j]]


def _runner(sym, exit_date="2026-08-05", **kw):
    """A rules close past TP1: entry 10, 1R = 1, targets 11.5 / 13 / 14."""
    return _row(sym, 0.1, "trail", exit_date=exit_date, entry=10.0, risk=1.0, exit_price=10.0,
                tp1=11.5, tp2=13.0, tp3=14.0, tp1_hit=True, **kw)


def test_an_exit_on_the_archives_last_day_does_not_stop_the_pack(tmp_path):
    """The archive holds completed bars, so on the day after an exit its last
    bar IS the exit day and there is no later close to report yet: not for a
    runner, and not for a time stop."""
    bars = [["2026-08-04", 10, 10.2, 9.9, 10.1, 1], ["2026-08-05", 10, 10.1, 9.8, 10.0, 1]]
    for sym in ("NEW", "LATE"):
        _archive(tmp_path, sym, bars)
    late = dict(_runner("LATE"), exit_reason="time", tp1_hit=False)
    text = _printed(_book(tmp_path, [_runner("NEW"), late]))
    stops = text.partition("## #32 time-stop exits\n")[2].partition("\n## ")[0]
    assert dp.fmt(dp.stats([late])) in stops and "LATE" not in stops, stops
    assert "after the runner's exit NEW" not in text
    assert "## #30" in text, "the sections after the P12 readout went missing"


def test_after_a_runners_exit_the_next_target_it_had_not_hit_is_watched(tmp_path):
    bars = [["2026-08-05", 10, 10.1, 9.8, 10.0, 1], ["2026-08-06", 12, 13.5, 11.9, 13.2, 1],
            ["2026-08-07", 13, 14.2, 12.9, 14.1, 1]]
    _archive(tmp_path, "RUN", bars)

    def first(**kw):
        return dp.archive_after(str(tmp_path), _runner("RUN", **kw))["first"]
    assert first() == ("tp2", "2026-08-06")
    assert first(tp2_hit=True) == ("tp3", "2026-08-07")          # TP2 was banked before the exit
    assert first(tp2_hit=True, tp3_hit=True) is None              # only the old stop is left to touch
    text = _printed(_book(tmp_path, [_runner("RUN", tp2_hit=True)]))
    assert "after the runner's exit RUN: TP3 touched 2026-08-07, last close +4.10R (2 sessions)" in text


def test_the_hand_close_what_if_holds_to_the_bots_own_day_29(tmp_path):
    """Entered 6 July: day 28 is 3 Aug (still held), day 29 is 4 Aug (closed)."""
    _archive(tmp_path, "D29", [["2026-07-20", 10, 10, 10, 10.0, 1], ["2026-08-03", 10, 10.3, 10, 10.2, 1],
                               ["2026-08-04", 10, 10.6, 10, 10.5, 1], ["2026-08-05", 10, 10.9, 10, 10.8, 1]])
    row = _row("D29", 0.0, "manual", entry_date="2026-07-06", exit_date="2026-07-20", entry=10.0, risk=1.0,
               stop=9.0, exit_price=10.0, tp1=11.5, tp2=13.0, tp3=14.0)
    got = dp.hand_close_counterfactual(str(tmp_path), [row])
    assert [(x["rules_r"], x["how"]) for x in got] == [(0.5, "time")]


def test_a_dollars_and_us_dollars_are_never_added_together(tmp_path):
    closed = [_row("AU", -1.0, "stop", review=["big"], risk_usd=300.0),
              _row("US", 2.0, "trail", market="nasdaq", review=["big"], risk_usd=100.0),
              _row("COIN", 0.5, "time", market="crypto", review=["big"], risk_usd=1000.0)]
    got = dp.review_report(closed, [])["closed"]["flagged"]
    assert (got["n"], got["risk"], got["pnl"]) == (3, {"AUD": 300, "USD": 1100}, {"AUD": -300, "USD": 700})
    assert "risk A$300 / US$1,100  P&L -A$300 / US$700" in _printed(_book(tmp_path, closed))


def test_a_waiting_entry_line_says_what_it_waits_for_and_gives_no_average(tmp_path):
    """Stop-outs reach the end first, so an average over the entries that have
    finished starts far too low: PR-9 read -0.253R beside its -0.25R line on
    21 Dec while its own first 40 stood at -0.158R."""
    quick = [_row(f"Q{i}", -1.0, "stop", cycle="hc4-2", tf="1W", entry_date="2026-11-09",
                  exit_date="2026-11-12") for i in range(5)]
    first = [_row(f"A{i:02d}", 0.1, "time", cycle="hc4-2", tf="1W", entry_date="2026-11-03",
                  exit_date="2026-12-02") for i in range(18)]
    opn = [_open("NEXT", "2026-11-05"), _open("RUN", "2026-11-06", tp1_hit=True)]
    line = _lines(_printed(_book(tmp_path, first + quick, opn)), "PR-10")[0]
    # 25 entries are in and 23 have finished, but the read is over the first 20; day 29 of
    # Fri 6 Nov is Sat 5 Dec, so the Monday, and a runner is read then too
    assert ("20 of the first 20 entries in, 18 at their day-29 horizon, the last due 2026-12-07; "
            "line -0.30R, read once all are  -> NOT DUE") in line, line
    assert "avg" not in line


def test_a_waiting_versus_line_counts_the_entries_it_is_read_against(tmp_path):
    asx = [_row(f"X{i:02d}", -0.5, "stop", cycle="hc4-2", entry_date="2026-11-03", exit_date="2026-11-12")
           for i in range(15)]
    nas = [dict(_open(s, day), market="nasdaq") for s, day in
           (("Y1", "2026-11-02"), ("Y2", "2026-11-03"), ("LATE", "2026-11-10"))]
    done = _row("Y0", 0.0, "time", market="nasdaq", cycle="hc4-2", entry_date="2026-11-02", exit_date="2026-12-02")
    line = _lines(_printed(_book(tmp_path, asx + [done], nas)), "PR-14")[0]
    assert "15 of the first 15 entries in, 15 at their day-29 horizon " in line
    assert "(and 1 of the 3 nasdaq entries over the same days), the last due 2026-12-02;" in line, line


def test_an_entry_line_held_at_its_first_read_counts_towards_the_second(tmp_path):
    held = [_row(f"H{i:02d}", -0.1, "time", cycle="hc4-2", tf="1W", entry_date="2026-11-03",
                 exit_date="2026-12-02") for i in range(20)]
    got = _lines(_printed(_book(tmp_path, held, [_open("NEXT", "2026-12-01")])), "PR-10")
    assert ("21 of the first 40 entries in, 20 at their day-29 horizon; line -0.15R, read once all are"
            "  -> HOLD") in got[0], got
    assert got[-1].startswith("first read 2026-12-02 at 20 entries (line -0.30R): n=20 avg -0.100R | se")


def test_a_tripped_line_prints_the_response_that_was_agreed(tmp_path):
    asx = [_row(f"A{i:02d}", -0.5, "stop") for i in range(15)]
    nas = [_row(f"N{i:02d}", 0.1, "time", market="nasdaq") for i in range(15)]
    text = _printed(_book(tmp_path, asx + nas))
    got = _lines(text, "PR-2")
    assert got[0].endswith("-> TRIPPED") and got[1] == f"the response written down: {_pr('PR-2')['action']}"
    # nothing else tripped, so nothing else prints a response -- bar the five read off the book
    off = [p["id"] for p in dp.PREREG if p["kind"] not in ("live", "shadow", "go")]
    assert text.count("the response written down:") == 1 + len(off)


def test_a_checkpoint_read_off_the_book_prints_what_came_of_it(tmp_path):
    text = _printed(_book(tmp_path, [_row("A", -1.0, "stop")]))
    off = [p for p in dp.PREREG if p["kind"] not in ("live", "shadow", "go")]
    assert [p["id"] for p in off] == sorted(dp.OFF_BOOK_READS)
    for p in off:
        got = _lines(text, p["id"])
        assert got[0].endswith(f"{p['kind']}, off the book: {dp.OFF_BOOK_READS[p['id']]}")
        assert got[1] == f"the response written down: {p['action']}"


def test_a_read_past_its_line_that_did_not_trip_prints_the_comparison(tmp_path):
    """PR-2's first read was -0.399R, past the -0.30R line, and was not a trip:
    NASDAQ stood at -0.215R, a gap of 0.18R where the line needs 0.30R."""
    asx = [_row(f"A{i:02d}", -0.4, "stop") for i in range(15)]
    nas = [_row(f"N{i:02d}", -0.2, "time", market="nasdaq") for i in range(12)]
    got = _lines(_printed(_book(tmp_path, asx + nas)), "PR-2")
    assert got[0].endswith("-> HOLD")
    assert "n=15 avg -0.400R vs nasdaq -0.200R over 12 (gap 0.200R, a trip needs 0.30R) | se" in got[-1], got


def test_a_replay_average_over_a_few_trades_is_marked_too_few_to_read():
    def trades(n):
        return {"trades": [{"m": "asx", "cell": "3D reclaim", "grade": "A+", "entry": "2026-09-28",
                            "exit": "2026-10-20", "r": 0.5} for _ in range(n)]}
    rd = {"rows": [_row("A", 0.1, "time"), _row("B", 0.3, "time")], "value": dp.r_of}
    assert dp.spread_text(rd, "all", trades(9)).endswith("n=9 avg +0.500R (se 0.000R), too few to read")
    assert dp.spread_text(rd, "all", trades(10)).endswith("n=10 avg +0.500R (se 0.000R)")
    assert "too few" not in dp.spread_text(rd, "all", trades(0))        # it already says there is none


def test_a_line_whose_cycle_ended_short_of_its_next_read_says_so(tmp_path, monkeypatch):
    """PR-3 on 21 Dec: held at 15 A closes, the second read needs 30, and
    hc4-1 has 25 closed and 2 open with no more entries coming."""
    def a(i, **kw):
        return _row(f"A{i:02d}", -0.1, "time", grade="A", entry_date="2026-10-12", exit_date="2026-11-16", **kw)
    closed = [a(i) for i in range(25)]
    opn = [dict(a(90 + i), status="open", tp1_hit=True, unreal_r=0.5) for i in range(2)]
    words = "at most 27 of the 30 closes its next read needs: hc4-1 has ended, so the verdict stays HOLD"
    monkeypatch.setattr(dp.config, "VIVEK_BOT_CYCLE_TAG", "hc4-2")
    got = _lines(_printed(_book(tmp_path, closed, opn)), "PR-3")
    assert got[0].endswith("-> HOLD") and got[1] == words
    assert dp.out_of_reach(_pr("PR-3"), "HOLD", closed, opn * 3) is None       # 31 could still make it
    assert dp.out_of_reach(_pr("PR-9"), "NOT DUE", closed, opn) is None        # the running cycle
    monkeypatch.setattr(dp.config, "VIVEK_BOT_CYCLE_TAG", "hc4-1")
    assert dp.out_of_reach(_pr("PR-3"), "HOLD", closed, opn) is None           # hc4-1 still running
    assert dp.out_of_reach(_pr("PR-9"), "NOT DUE", closed, opn) is None        # hc4-2 not started yet


def test_the_what_if_and_the_schedule_say_when_there_is_nothing_left(tmp_path):
    runner = dict(_row("RUN", 0.4, None, entry_date="2026-10-01"), status="open", tp1_hit=True, unreal_r=0.9)
    waiting = dict(_row("WAIT", 0.0, None, entry_date="2026-11-24"), status="open", unreal_r=0.2)
    text = _printed(_book(tmp_path, [_row("A", -1.0, "stop")], [runner]))
    assert "  none: no open row is short of TP1" in text
    assert "  what-if, hc4-1: nothing left to project, no open row is short of TP1" in text
    assert text.count("PR-0 ") == 1
    text = _printed(_book(tmp_path, [_row("A", -1.0, "stop")], [runner, waiting]))
    assert "  what-if, hc4-1 (open rows close at today's marks" in text and "    PR-0 n=2/40 -> NOT DUE" in text
    assert "2026-12-23  1  -> 2 hc4-1 closes if nothing stops out first" in text
    assert "no open row is short of TP1" not in text


def test_nothing_prints_as_a_raw_python_object_or_as_minus_nothing(tmp_path):
    _archive(tmp_path, "TOP", [["2026-08-05", 10, 10.1, 9.8, 10.0, 1], ["2026-08-06", 10, 11.6, 9.9, 9.999, 1]])
    _archive(tmp_path, "HND", [["2026-07-20", 10, 10, 10, 10.0, 1], ["2026-07-21", 10, 10.1, 8.9, 9.0, 1]])
    levels = dict(entry=10.0, risk=1.0, tp1=11.5, tp2=13.0, tp3=14.0, exit_price=10.0)
    closed = [_row("TOP", -0.001, "time", exit_date="2026-08-05", **levels),
              _row("OLD", -0.9, "stop", cycle=None, level_tf=None, mae_r=-1.0),
              _runner("BIG", mfe_r=1.5),
              _row("HND", 0.2, "manual", entry_date="2026-07-06", exit_date="2026-07-20", stop=9.0, **levels)]
    (tmp_path / "data" / "edge_rosters.json").write_text(json.dumps({"entries": [
        {"key": k, "market": "asx", "ticker": t, "side": "long", "base_day": "2026-09-22", "hiconv": hc,
         "fwd": {"5": 0.01, "10": 0.02, "20": 0.03}} for k, t, hc in (("a", "TOP", True), ("b", "HND", False))]}),
        encoding="utf-8")
    text = _printed(_book(tmp_path, closed))
    for raw in ("None", "{", "}", "['", "('", "-0.00R", "-0.000R"):
        assert raw not in text, (raw, [ln for ln in text.splitlines() if raw in ln])
    assert "  before cycles rules n=1 " in text and "  level  none         all n=1 " in text
    assert "TP1 touched 2026-08-06, last close +0.00R (1 session)" in text
    assert "by exit: stop 1; open 0" in text
    assert "20 sessions  high conviction: n=   1  mean=+3.00%" in text


def test_the_roster_figures_leave_out_what_the_edge_report_leaves_out(tmp_path):
    """#36 and #1 are the edge report's own statistics: a crypto row stamped
    from Yahoo's same-ticker stranger (JUP at $0.0003) is not an A+ long."""
    def coin(sym, base, r):
        return {"key": sym, "market": "crypto", "ticker": sym, "side": "long", "base_day": "2026-10-09",
                "hiconv": True, "base_close": base, "fwd": {"5": r, "10": r, "20": r}}
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "edge_rosters.json").write_text(
        json.dumps({"entries": [coin("SOL", 150.0, 0.10), coin("JUP", 0.0003, -0.90)]}), encoding="utf-8")
    (tmp_path / "public" / "data").mkdir(parents=True)
    (tmp_path / "public" / "data" / "crypto_prices.json").write_text(
        json.dumps({"prices": {"SOL": 151.0, "JUP": 0.35}}), encoding="utf-8")
    hc = dp.hc_checkpoint(str(tmp_path))["20"]["hc"]
    assert (hc["n"], round(hc["mean"], 4)) == (1, 0.1)
    assert dp.roster_market_20(str(tmp_path))["crypto"]["n"] == 1


def test_the_roster_line_says_the_aligned_names_are_in_it(tmp_path):
    """The edge report's "plain A+" leaves out a name with a multi-lens alignment
    that day; the pack's rosters keep it. Both were headed "plain A+", and on
    22 Dec 2026 they read -4.43% over 489 and -4.25% over 479 for the ASX."""
    def long(sym):
        return {"key": sym, "market": "asx", "ticker": sym, "side": "long", "base_day": "2026-09-22",
                "hiconv": False, "fwd": {"20": 0.03}}
    root = _book(tmp_path, [])
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "edge_rosters.json").write_text(
        json.dumps({"entries": [long("ALN"), long("SOLO")]}), encoding="utf-8")
    (tmp_path / "data" / "alert_forward_returns.json").write_text(
        json.dumps({"entries": [dict(long("ALN"), lenses=["vivek", "phasemap"])]}), encoding="utf-8")
    text = _printed(root)
    assert "## #1 A+ long rosters (aligned names included), 20 sessions, by market" in text
    assert "plain A+ long rosters" not in text
    assert dp.roster_market_20(str(tmp_path))["asx"]["n"] == 2, "the figure still counts the aligned name"
