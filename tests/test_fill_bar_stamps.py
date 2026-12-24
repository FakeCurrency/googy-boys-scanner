"""Phase 3 (2026-12-22) -- the fill-bar stamps. REPORT ONLY: nothing here may
change which trades are taken, how they are managed or what the book saves
beside the new keys.

  At the fill, on NEW rows:
    level / sma_window   the level of the plan the bot walked to and the bars
                         in that average (findings #57, #56)
    level_asof           the newest DAILY bar the scan built that plan on: the
                         real session behind a weekly trigger_bar's Friday
                         label (#58)
    fill_bar             {date, open} of the daily bar the fill landed in
    post_bell            true when the fill was booked after the regular close
                         (#24: 24 of the 182 hc4-1/hc4-2 stock fills)
  On a later in-session run, on a still-open post_bell row:
    next_open            {date, open} of the first daily bar after fill_bar.date

The names and shapes are a contract with the decision pack, the chart and the
close-side stamps, so each is pinned exactly.
"""
from __future__ import annotations

import datetime as dt
import inspect
import json
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner.broker import kill_switch, vivek_bot, vivek_guard
from scanner.broker import vivek_run as vr
from scanner import vivek_journal as vj
from tests.test_vivek_run import (_aest, _enable, _frame, _held, _mfile, _ny, _plan, _row,
                                  _write_market_book)

pytestmark = pytest.mark.risk

FILL_KEYS = ("level", "sma_window", "level_asof", "fill_bar", "post_bell")
ALL_KEYS = FILL_KEYS + ("next_open",)
UNI = [{"symbol": "BHP", "yf": "BHP.AX"}]

# Tue 2 Jan 2024 is the fill day in every scenario; 3 and 4 Jan follow it.
DAY1 = {"2023-12-27": (100.0, 100.0), "2023-12-28": (100.0, 100.0),
        "2023-12-29": (100.0, 100.0), "2024-01-01": (100.0, 100.0),
        "2024-01-02": (100.4, 101.0)}
DAY2 = {**DAY1, "2024-01-03": (100.5, 102.0)}
DAY3 = {**DAY2, "2024-01-04": (102.5, 103.0)}


@pytest.fixture(autouse=True)
def _fixture_frames_end_on_fixed_days(monkeypatch):
    """Frames here end on the day each test names, so the no-bar-today rule
    (owner, 2026-12-22) is held by its own tests in test_shut_days.py."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    # hc4-4 (2026-12-24): the same goes for the two own-bar rules, which ask
    # each name for a bar dated today. Held by tests/test_hc44_rules.py.
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_NEEDS_OWN_BAR", False)
    monkeypatch.setattr(config, "VIVEK_BOT_SALE_NEEDS_OWN_BAR", False)
    # ... and the next-open rule: this file's fills after the bell are the
    # old behaviour, which the stamps here still describe on rows the book holds.
    monkeypatch.setattr(config, "VIVEK_BOT_POST_BELL_NEXT_OPEN", False)


def _bars(rows: dict) -> pd.DataFrame:
    """A daily frame from {iso_date: (open, close)}."""
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in rows])
    o = [float(v[0]) for v in rows.values()]
    c = [float(v[1]) for v in rows.values()]
    return pd.DataFrame({"Open": o, "High": [max(a, b) for a, b in zip(o, c)],
                         "Low": [min(a, b) for a, b in zip(o, c)],
                         "Close": c, "Volume": 1e6}, index=idx)


def _levelled(**kw):
    """A scan row whose walked (1D break) plan carries a level and a window."""
    return _row(plans={"1D": _plan(level=99.5, sma_window=200, **kw)})


def _saved(tmp_path, market="asx"):
    return json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))


def _fill(tmp_path, monkeypatch, when, rows=None, frame=None, **kw):
    _enable(monkeypatch, tmp_path)
    bk = vr.run_market("asx", [_levelled()] if rows is None else rows,
                       {"BHP.AX": _bars(DAY1) if frame is None else frame}, UNI,
                       now=when, **kw)
    (pos,) = bk["open"]
    return pos


def _later(frame, when):
    """A later run with nothing to buy: it only manages the book."""
    return vr.run_market("asx", [], {"BHP.AX": frame}, UNI, now=when)


# ── 1 · the stamps at the fill ───────────────────────────────────────────────

def test_a_fill_in_session_records_the_level_the_window_and_both_bars(tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 11, 0))
    (disk,) = _saved(tmp_path)["open"]
    for row in (pos, disk):                       # the run's view AND the saved file
        assert row["level"] == 99.5 and row["sma_window"] == 200
        assert isinstance(row["sma_window"], int)
        # 11:00: today's bar is still forming, so the scan built the plan on
        # the bars up to Mon 1 Jan -- and the fill landed in today's bar.
        assert row["level_asof"] == "2024-01-01"
        assert row["fill_bar"] == {"date": "2024-01-02", "open": 100.4}
        assert "post_bell" not in row and "next_open" not in row
        assert row["entry"] == 101.0              # the fill itself is untouched


def test_a_fill_after_the_bell_is_flagged_and_its_plan_frame_ends_that_day(tmp_path, monkeypatch):
    """16:10 Sydney: the scan calls the day's bar complete at 16:00, the bot's
    window stays open to 16:15, so the fill is that bar's own close."""
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    assert pos["post_bell"] is True
    assert pos["level_asof"] == "2024-01-02"
    assert pos["fill_bar"] == {"date": "2024-01-02", "open": 100.4}
    assert "next_open" not in pos                 # a LATER run's stamp
    assert _saved(tmp_path)["open"][0]["post_bell"] is True


def test_the_level_and_window_are_the_walked_plans_not_the_rows(tmp_path, monkeypatch):
    """The row reacted at one level (level_tf) and the bot walked to the 1W
    plan: the stamp is THAT plan's level and window, read like trigger_bar."""
    plans = {"1W": _plan(entry_trigger="reclaim", level=90.25, sma_window=86),
             "1D": _plan(level=95.0, sma_window=200)}
    row = _row(plans=plans, level=77.0, sma_window=200)
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 11, 0), rows=[row])
    assert pos["timeframe"] == "1W"
    assert (pos["level"], pos["sma_window"]) == (90.25, 86)


def test_the_asof_bar_follows_the_clock_the_scan_used(tmp_path, monkeypatch):
    """A run that straddles the close: the scan read the clock at 15:59 and
    dropped today's forming bar; the bot booked at 16:01. The plan was built
    on yesterday's bar, and the fill is still after the bell."""
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 1),
                scan_at="2024-01-02T15:59:30+11:00")
    assert pos["level_asof"] == "2024-01-01" and pos["post_bell"] is True


@pytest.mark.parametrize("scan_at,want", [
    ("2024-01-02T04:59:30+00:00", "2024-01-01"),      # 15:59 Sydney, said in UTC
    # 16:00 Sydney said in UTC (05:00): read on a UTC clock the bar would
    # still look as if it were forming -- it is judged on Sydney's.
    ("2024-01-02T05:00:00+00:00", "2024-01-02"),
    ("2024-01-01T23:30:00-05:00", "2024-01-01"),      # 15:30 Sydney, said in New York time
    (dt.datetime(2024, 1, 2, 15, 59, tzinfo=ZoneInfo("Australia/Sydney")), "2024-01-01"),
    (dt.datetime(2024, 1, 2, 5, 0, tzinfo=dt.timezone.utc), "2024-01-02"),
    ("2024-01-02T15:59:30", "2024-01-02"),            # no zone: the bot's clock
    ("junk", "2024-01-02"), (None, "2024-01-02"), ("", "2024-01-02"),
])
def test_the_scan_clock_is_read_on_the_markets_own_clock_or_not_at_all(scan_at, want):
    now = _aest(2024, 1, 2, 16, 1)
    at = vr._scan_clock("asx", scan_at, now)
    assert vr._plan_asof("asx", _bars(DAY1), at) == want


def test_the_asof_bar_matches_the_frame_the_scan_really_keeps():
    """_plan_asof against scan.py's own rule, minute by minute over a session
    day: drop the trailing bar exactly when VIVEK_DROP_FORMING_BAR and
    _bar_is_forming say so."""
    from scanner.scan import _bar_is_forming
    frame = _bars(DAY1)
    for minute in range(0, 24 * 60, 7):
        t = _aest(2024, 1, 2, 0, 0) + dt.timedelta(minutes=minute)
        df = frame
        if config.VIVEK_DROP_FORMING_BAR and _bar_is_forming("asx", df.index[-1].date(), t):
            df = df.iloc[:-1]
        assert vr._plan_asof("asx", frame, t) == df.index[-1].date().isoformat(), t


def test_with_forming_bars_kept_the_asof_bar_is_the_frames_last(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_DROP_FORMING_BAR", False)
    assert vr._plan_asof("asx", _bars(DAY1), _aest(2024, 1, 2, 11, 0)) == "2024-01-02"


def test_a_crypto_fill_has_no_bell_and_an_asof_of_the_last_completed_day(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "CRYPTO_DATA_SOURCE", "yahoo")
    now = dt.datetime(2024, 1, 2, 22, 25, tzinfo=dt.timezone.utc)
    bk = vr.run_market("crypto", [_levelled()], {"BHP-USD": _bars(DAY1)},
                       [{"symbol": "BHP", "yf": "BHP-USD"}], now=now)
    (pos,) = bk["open"]
    assert "post_bell" not in pos
    assert pos["level_asof"] == "2024-01-01"      # today's UTC bar forms all day
    assert pos["fill_bar"] == {"date": "2024-01-02", "open": 100.4}


@pytest.mark.parametrize("market,tz", [("asx", "Australia/Sydney"),
                                       ("nasdaq", "America/New_York")])
def test_post_bell_is_the_window_between_the_scans_close_and_the_bots(market, tz):
    """The finding, as a property over every minute of a session day: wherever
    the bot may fill (vivek_journal.market_open), post_bell is true exactly
    when scan.py already calls the day's bar complete (_bar_is_forming). That
    is the close to the close + the feed delay, both ends in."""
    from scanner.scan import _bar_is_forming
    start = dt.datetime(2024, 1, 2, tzinfo=ZoneInfo(tz))
    flagged = []
    for minute in range(24 * 60):
        t = start + dt.timedelta(minutes=minute)
        if not vj.market_open(market, t):
            continue
        assert vr._post_bell(market, t) is (not _bar_is_forming(market, t.date(), t)), t
        if vr._post_bell(market, t):
            flagged.append((t.hour, t.minute))
    ch, cm = config.VIVEK_JOURNAL_SESSION[market][2:]
    assert flagged[0] == (ch, cm)
    assert len(flagged) == config.VIVEK_JOURNAL_FEED_DELAY_MIN + 1 == 16


@pytest.mark.parametrize("market,when,want", [
    ("asx", _aest(2024, 1, 2, 15, 59), False),
    ("asx", _aest(2024, 1, 2, 16, 0), True),
    ("asx", _aest(2024, 1, 2, 10, 0), False),
    ("nasdaq", _ny(2024, 1, 2, 9, 30), False),
    ("nasdaq", _ny(2024, 1, 2, 16, 15), True),
    # Reachable only with the session gate off: before the open, a weekend.
    ("asx", _aest(2024, 1, 2, 9, 59), True),
    ("nasdaq", _ny(2024, 1, 2, 9, 29), True),
    ("asx", _aest(2024, 1, 6, 11, 0), True),
    ("crypto", dt.datetime(2024, 1, 6, 23, 0, tzinfo=dt.timezone.utc), False),
])
def test_post_bell_means_the_regular_session_was_shut(market, when, want):
    assert vr._post_bell(market, when) is want


def test_a_listed_closure_is_a_shut_session_too():
    """A weekday in config.MARKET_HOLIDAYS has no session, so a fill booked on
    one (only possible with the session gate off) is after the bell."""
    day = next(dt.date.fromisoformat(d) for d in sorted(config.MARKET_HOLIDAYS["asx"])
               if dt.date.fromisoformat(d).weekday() < 5)
    assert vr._post_bell("asx", _aest(day.year, day.month, day.day, 11, 0)) is True
    before = day - dt.timedelta(days=1)
    while before.weekday() >= 5 or before.isoformat() in config.MARKET_HOLIDAYS["asx"]:
        before -= dt.timedelta(days=1)
    assert vr._post_bell("asx", _aest(before.year, before.month, before.day, 11, 0)) is False


@pytest.mark.parametrize("plan_kw", [
    {},                                              # a plan with neither key
    {"level": float("nan"), "sma_window": float("nan")},
    {"level": 0.0, "sma_window": 0},
    {"level": -5.0, "sma_window": -200},
    {"level": None, "sma_window": None},
    {"level": "n/a", "sma_window": "n/a"},
    {"level": float("inf"), "sma_window": 86.5},     # not a whole number of bars
    {"sma_window": True},
])
def test_an_unreadable_level_or_window_is_left_off_not_guessed(tmp_path, monkeypatch, plan_kw):
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 11, 0),
                rows=[_row(plans={"1D": _plan(**plan_kw)})])
    assert "level" not in pos and "sma_window" not in pos
    assert pos["level_asof"] == "2024-01-01" and pos["fill_bar"]["date"] == "2024-01-02"


def test_a_whole_window_stored_as_a_float_is_an_integer_on_the_row(tmp_path, monkeypatch):
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 11, 0),
                rows=[_row(plans={"1D": _plan(level=99.5, sma_window=86.0)})])
    assert pos["sma_window"] == 86 and isinstance(pos["sma_window"], int)


@pytest.mark.parametrize("spoil", ["no_open_column", "nan_open", "zero_open"])
def test_a_fill_bar_is_whole_or_absent(tmp_path, monkeypatch, spoil):
    """{date, open} is written only when BOTH are readable; the rest stand."""
    frame = _bars(DAY1)
    if spoil == "no_open_column":
        frame = frame.drop(columns=["Open"])
    else:
        frame.iloc[-1, frame.columns.get_loc("Open")] = (
            float("nan") if spoil == "nan_open" else 0.0)
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10), frame=frame)
    assert "fill_bar" not in pos
    assert pos["level"] == 99.5 and pos["post_bell"] is True
    assert pos["level_asof"] == "2024-01-02"


def _no_dates():
    return _bars(DAY1).reset_index(drop=True)


def _last_date_unreadable():
    frame = _bars(DAY1)
    frame.index = list(frame.index[:-1]) + [pd.NaT]
    return frame


@pytest.mark.parametrize("frames", [
    {"BHP.AX": _no_dates()}, {"BHP.AX": _last_date_unreadable()},
    {"BHP.AX": _bars(DAY1).iloc[:0]}, {"BHP.AX": None}, {}, None,
], ids=["no-dates", "last-date-unreadable", "empty", "none", "absent", "no-frames"])
def test_a_frame_with_no_bar_to_name_costs_only_the_two_bar_stamps(frames):
    """A frame whose index is not dates (a cache that lost its DatetimeIndex),
    or no frame at all, has no bar to name: fill_bar and level_asof are left
    off, the level, the window and the bell still land, and nothing raises."""
    pos = {"symbol": "BHP", "timeframe": "1D"}
    vr._stamp_fill_bars([pos], market="asx", rows=[_levelled()], frames=frames,
                        yf_map={"BHP": "BHP.AX"}, now=_aest(2024, 1, 2, 16, 10))
    assert pos == {"symbol": "BHP", "timeframe": "1D", "level": 99.5, "sma_window": 200,
                   "post_bell": True}


def test_a_row_the_scan_did_not_carry_still_gets_its_bars():
    """No scan row for the symbol (or no rows at all): the level and window
    are unknown, the bars are not."""
    for rows in ([], None, [_row(symbol="OTHER")]):
        pos = {"symbol": "BHP", "timeframe": "1D"}
        vr._stamp_fill_bars([pos], market="asx", rows=rows, frames={"BHP.AX": _bars(DAY1)},
                            yf_map={"BHP": "BHP.AX"}, now=_aest(2024, 1, 2, 11, 0))
        assert pos == {"symbol": "BHP", "timeframe": "1D", "level_asof": "2024-01-01",
                       "fill_bar": {"date": "2024-01-02", "open": 100.4}}


def test_ordinary_runs_raise_no_stamp_warning(tmp_path, monkeypatch, caplog):
    """A fill and two managed days, nothing unusual: none of the stamp guards
    fires (a guard that fired on every run would bury the one that matters)."""
    with caplog.at_level("WARNING", logger="vivek_run"):
        _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
        _later(_bars(DAY2), _aest(2024, 1, 3, 11, 0))
        _later(_bars(DAY3), _aest(2024, 1, 4, 11, 0))
    assert not [r.getMessage() for r in caplog.records if "skipped" in r.getMessage()]


def test_the_fill_bar_stamps_are_for_new_rows_only(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_held("KEEP")])
    uni = UNI + [{"symbol": "KEEP", "yf": "KEEP.AX"}]
    frames = {"BHP.AX": _bars(DAY1), "KEEP.AX": _frame(101.0)}
    bk = vr.run_market("asx", [_levelled()], frames, uni, now=_aest(2024, 1, 2, 16, 10))
    (keep,) = [p for p in bk["open"] if p["symbol"] == "KEEP"]
    (new,) = [p for p in bk["open"] if p["symbol"] == "BHP"]
    assert not any(k in keep for k in ALL_KEYS)
    assert all(k in new for k in FILL_KEYS)


def _boom(*a, **k):
    raise RuntimeError("stamp bug – test")      # non-ASCII on purpose


def test_a_raising_fill_bar_stamp_costs_neither_the_fill_nor_the_other_stamps(
        tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(vr, "_stamp_fill_bars", _boom)
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = vr.run_market("asx", [_levelled(score=9)], {"BHP.AX": _bars(DAY1)}, UNI,
                           now=_aest(2024, 1, 2, 16, 10))
    (pos,) = bk["open"]
    (disk,) = _saved(tmp_path)["open"]
    assert disk["id"] == pos["id"] and disk["cycle"] == config.VIVEK_BOT_CYCLE_TAG
    assert not any(k in disk for k in ALL_KEYS)
    assert disk["rank"] == 1 and disk["trigger_bar_forming"] is False   # NEXT100 #2 stands
    (warn,) = [r.getMessage() for r in caplog.records
               if "fill-bar stamps skipped" in r.getMessage()]
    assert pos["id"] in warn and warn.isascii()


def test_a_raising_older_stamp_does_not_cost_the_fill_bar_stamps(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(vr, "_stamp_fills", _boom)
    bk = vr.run_market("asx", [_levelled()], {"BHP.AX": _bars(DAY1)}, UNI,
                       now=_aest(2024, 1, 2, 16, 10))
    (pos,) = bk["open"]
    assert "rank" not in pos and all(k in pos for k in FILL_KEYS)


# ── 2 · next_open, on a later in-session run ─────────────────────────────────

def test_a_post_bell_row_gets_the_next_sessions_open_once(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 11, 0))
    (pos,) = bk["open"]
    assert pos["next_open"] == {"date": "2024-01-03", "open": 100.5}
    assert _saved(tmp_path)["open"][0]["next_open"] == pos["next_open"]
    # written once: a later day, a different open, the same stamp
    changed = {**DAY2, "2024-01-03": (88.0, 102.0), "2024-01-04": (102.5, 103.0)}
    bk = _later(_bars(changed), _aest(2024, 1, 4, 11, 0))
    assert bk["open"][0]["next_open"] == {"date": "2024-01-03", "open": 100.5}


def test_no_bar_after_the_fill_bar_means_no_stamp_yet(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    bk = _later(_bars(DAY1), _aest(2024, 1, 3, 11, 0))     # the frame still ends on the 2nd
    assert "next_open" not in bk["open"][0]
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 12, 0))
    assert bk["open"][0]["next_open"] == {"date": "2024-01-03", "open": 100.5}


def test_a_late_reader_still_records_the_first_bar_after_the_fill(tmp_path, monkeypatch):
    """No run on the 3rd at all: the first one after the fill is on the 4th,
    and the next session's open is still the 3rd's."""
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    bk = _later(_bars(DAY3), _aest(2024, 1, 4, 11, 0))
    assert bk["open"][0]["next_open"] == {"date": "2024-01-03", "open": 100.5}


def test_a_fill_in_session_never_gets_a_next_open(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 11, 0))
    bk = _later(_bars(DAY3), _aest(2024, 1, 4, 11, 0))
    (pos,) = bk["open"]
    assert "post_bell" not in pos and "next_open" not in pos


def test_it_is_stamped_before_the_same_runs_stop(tmp_path, monkeypatch):
    """The next morning gaps through the stop: the run that closes the row
    stamps it first (vivek_journal._mark is where the stop books, so the
    stamp sits before it), and the closed row can be read against its next
    open."""
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    gap = {**DAY1, "2024-01-03": (95.5, 95.0)}             # the stop is 96
    bk = _later(_bars(gap), _aest(2024, 1, 3, 11, 0))
    assert bk["open"] == []
    (row,) = bk["closed"]
    assert row["exit_reason"] == "stop" and row["exit_price"] == 95.0
    assert row["next_open"] == {"date": "2024-01-03", "open": 95.5}
    assert row["post_bell"] is True and row["fill_bar"]["date"] == "2024-01-02"


def test_a_run_outside_the_session_stamps_nothing(tmp_path, monkeypatch):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 18, 0))     # after the bot's window
    assert "next_open" not in bk["open"][0]
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 9, 0))      # before it
    assert "next_open" not in bk["open"][0]


def test_a_refused_print_stamps_nothing_until_a_mark_is_accepted(
        tmp_path, monkeypatch, stub_alerts):
    """A bar the mark-sanity guard refuses (a -50% print) is not a bar to read
    an open from; the next accepted run stamps it."""
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    bad = {**DAY1, "2024-01-03": (50.0, 50.0)}
    bk = _later(_bars(bad), _aest(2024, 1, 3, 11, 0))
    (pos,) = bk["open"]
    assert pos["suspect_price_runs"] == 1 and "next_open" not in pos
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 12, 0))
    assert bk["open"][0]["next_open"] == {"date": "2024-01-03", "open": 100.5}


@pytest.mark.parametrize("bad_open", [float("nan"), 0.0, -1.0, float("inf")])
def test_an_unreadable_open_stamps_nothing_and_is_tried_again(tmp_path, monkeypatch, bad_open):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    frame = _bars(DAY2)
    frame.iloc[-1, frame.columns.get_loc("Open")] = bad_open
    bk = _later(frame, _aest(2024, 1, 3, 11, 0))
    assert "next_open" not in bk["open"][0]
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 12, 0))
    assert bk["open"][0]["next_open"] == {"date": "2024-01-03", "open": 100.5}


def _post_bell_row(**kw):
    return _held("BHP", post_bell=True, fill_bar={"date": "2024-01-02", "open": 100.4}, **kw)


@pytest.mark.parametrize("pos,why", [
    (_held("BHP", fill_bar={"date": "2024-01-02", "open": 100.4}), "not a post-bell row"),
    (_post_bell_row(next_open={"date": "2024-01-03", "open": 1.0}), "already stamped"),
    (_post_bell_row(status="closed"), "not open"),
    (_held("BHP", post_bell=True), "no fill bar to count from"),
    (_held("BHP", post_bell=True, fill_bar={"date": "junk", "open": 1.0}), "an unreadable date"),
    (_held("BHP", post_bell=True, fill_bar="2024-01-02"), "a fill bar of the wrong shape"),
])
def test_the_next_open_stamp_leaves_these_rows_alone(pos, why):
    before = json.dumps(pos, sort_keys=True)
    vr._stamp_next_open(pos, _bars(DAY3))
    assert json.dumps(pos, sort_keys=True) == before, why


def test_the_next_open_stamp_reads_only_a_frame_with_bars():
    for frame in (None, _bars(DAY1).iloc[:0]):
        pos = _post_bell_row()
        vr._stamp_next_open(pos, frame)
        assert "next_open" not in pos


def test_a_raising_next_open_stamp_never_costs_the_run(tmp_path, monkeypatch, caplog):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    monkeypatch.setattr(vr, "_stamp_next_open", _boom)
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = _later(_bars(DAY2), _aest(2024, 1, 3, 11, 0))
    (pos,) = bk["open"]
    assert "next_open" not in pos
    assert pos["last_mark"] == 102.0 and pos["unreal_r"] is not None   # still managed
    assert _saved(tmp_path)["open"][0]["last_mark"] == 102.0          # still saved
    (warn,) = [r.getMessage() for r in caplog.records
               if "next-open stamp skipped" in r.getMessage()]
    assert pos["id"] in warn and warn.isascii()


# ── a split restates the price stamps with the row ───────────────────────────

def test_a_split_moves_the_price_stamps_into_the_new_basis(tmp_path, monkeypatch, stub_alerts):
    """Fill after the bell on day 1; on day 2 the vendor serves the series
    split 2-for-1. On the run that restates the row the level and the fill
    bar's open are halved with it -- and next_open, read off the adjusted
    frame AFTER that, is not halved again."""
    pos = _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10),
                rows=[_row(plans={"1D": _plan(level=99.0, sma_window=200)})],
                frame=_frame(101.0))
    assert (pos["level"], pos["fill_bar"]) == (99.0, {"date": "2024-01-02", "open": 101.0})
    adjusted = _bars({"2023-12-29": (50.5, 50.5), "2024-01-01": (50.5, 50.5),
                      "2024-01-02": (50.5, 50.5), "2024-01-03": (50.75, 51.0)})
    for hh in (11, 12, 13):
        bk = _later(adjusted, _aest(2024, 1, 3, hh, 0))
        if hh < 13:
            assert "next_open" not in bk["open"][0]        # the print is still refused
    (pos,) = bk["open"]
    assert pos["splits"][0]["ratio"] == 2.0 and pos["entry"] == 50.5
    assert pos["level"] == 49.5
    assert pos["fill_bar"] == {"date": "2024-01-02", "open": 50.5}
    assert pos["next_open"] == {"date": "2024-01-03", "open": 50.75}
    assert (pos["sma_window"], pos["level_asof"], pos["post_bell"]) == (200, "2024-01-02", True)
    # restated ONCE, on the run that restated the row: the next run moves nothing
    (again,) = _later(adjusted, _aest(2024, 1, 3, 14, 0))["open"]
    assert len(again["splits"]) == 1
    assert {k: again[k] for k in ALL_KEYS} == {k: pos[k] for k in ALL_KEYS}


def test_the_restatement_snaps_the_audit_ratio_back_to_the_configured_one():
    """`splits[].ratio` is rounded to 6 dp; a 1-for-3 consolidation must still
    restate by exactly 3."""
    assert any(abs(float(r) - 1 / 3) < 1e-12 for r in config.VIVEK_SPLIT_RATIOS)
    pos = {"level": 10.0, "sma_window": 200, "level_asof": "2024-01-02",
           "fill_bar": {"date": "2024-01-02", "open": 10.1},
           "next_open": {"date": "2024-01-03", "open": 10.2}, "post_bell": True}
    vr._restate_fill_stamps(pos, 0.333333)
    assert pos == {"level": 30.0, "sma_window": 200, "level_asof": "2024-01-02",
                   "fill_bar": {"date": "2024-01-02", "open": 30.3},
                   "next_open": {"date": "2024-01-03", "open": 30.6}, "post_bell": True}


@pytest.mark.parametrize("ratio", [None, 0, -2, float("nan"), "x"])
def test_a_bad_ratio_restates_nothing(ratio):
    pos = {"level": 10.0, "fill_bar": {"date": "2024-01-02", "open": 10.1}}
    vr._restate_fill_stamps(pos, ratio)
    assert pos == {"level": 10.0, "fill_bar": {"date": "2024-01-02", "open": 10.1}}


def test_rows_without_the_stamps_restate_cleanly():
    pos = {"entry": 50.0, "fill_bar": None, "next_open": "junk", "level": None}
    vr._restate_fill_stamps(pos, 2.0)
    assert pos == {"entry": 50.0, "fill_bar": None, "next_open": "junk", "level": None}


@pytest.mark.parametrize("junk", [None, 5, "x", {"a": 1}, 2.5, True])
def test_a_junk_splits_field_counts_as_no_split_and_never_stops_the_run(
        tmp_path, monkeypatch, junk):
    """The count is read on EVERY priced row, outside the stamps' guards, so
    it may not raise on anything a book row could hold."""
    assert vr._split_count({"splits": junk}) == 0
    assert vr._split_count({}) == 0 and vr._split_count({"splits": [{}, {}]}) == 2
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_held("BHP", splits=junk)])
    bk = _later(_bars(DAY2), _aest(2024, 1, 3, 11, 0))
    assert bk["open"][0]["last_mark"] == 102.0             # managed and saved
    assert _saved(tmp_path)["open"][0]["last_mark"] == 102.0


def test_a_raising_restatement_never_costs_the_run(tmp_path, monkeypatch, caplog, stub_alerts):
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10), frame=_frame(101.0))
    monkeypatch.setattr(vr, "_restate_fill_stamps", _boom)
    adjusted = _bars({"2024-01-01": (50.5, 50.5), "2024-01-02": (50.5, 50.5),
                      "2024-01-03": (50.75, 51.0)})
    with caplog.at_level("WARNING", logger="vivek_run"):
        for hh in (11, 12, 13):
            bk = _later(adjusted, _aest(2024, 1, 3, hh, 0))
    (pos,) = bk["open"]
    assert pos["entry"] == 50.5 and pos["splits"][0]["ratio"] == 2.0   # the row WAS restated
    assert _saved(tmp_path)["open"][0]["entry"] == 50.5
    (warn,) = [r.getMessage() for r in caplog.records
               if "split restatement of the fill-bar stamps skipped" in r.getMessage()]
    assert warn.isascii()


# ── report only: no trade moves, and every stamp survives the close ──────────

def _three_days(tmp_path, monkeypatch, second_day):
    """Fill after the bell, then two managed days. Returns the saved book with
    the wall-clock fields dropped."""
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    _later(_bars({**DAY1, "2024-01-03": second_day}), _aest(2024, 1, 3, 11, 0))
    _later(_bars({**DAY1, "2024-01-03": second_day, "2024-01-04": (102.5, 107.0)}),
           _aest(2024, 1, 4, 11, 0))
    book = _saved(tmp_path)
    book.pop("updated_at", None)
    for row in book["open"] + book["closed"]:
        # opened_at and closed_at are the wall clock. The close-side
        # resting_stop stamp READS fill_bar (a row without one is answered
        # more narrowly), so it is set aside with the key it depends on; its
        # own no-trade proof is in tests/test_close_stamps.py.
        for k in ("opened_at", "closed_at", "resting_stop"):
            row.pop(k, None)
    return book


@pytest.mark.parametrize("second_day", [(100.5, 102.0), (95.5, 95.0)],
                         ids=["runs-to-tp1", "gaps-through-the-stop"])
def test_the_stamps_move_no_trade(tmp_path, monkeypatch, second_day):
    """The same three runs with the stamps on and with every one of them
    switched off: once the new keys are dropped, the saved books are equal."""
    with_stamps = _three_days(tmp_path / "on", monkeypatch, second_day)
    assert any(k in r for r in with_stamps["open"] + with_stamps["closed"] for k in ALL_KEYS)
    for name in ("_stamp_fill_bars", "_stamp_next_open", "_restate_fill_stamps"):
        monkeypatch.setattr(vr, name, lambda *a, **k: None)
    without = _three_days(tmp_path / "off", monkeypatch, second_day)
    assert not any(k in r for r in without["open"] + without["closed"] for k in ALL_KEYS)
    for row in with_stamps["open"] + with_stamps["closed"]:
        for k in ALL_KEYS:
            row.pop(k, None)
    assert with_stamps == without


def test_nothing_that_decides_reads_a_fill_bar_stamp():
    """The decision engine, the loss guard, the kill switch and the journal's
    fill, mark and cost primitives never name one of the new keys. (`level`
    is also the key of each rung of the engine's TP ladder -- another dict
    -- so the source cannot tell the two apart; it is fenced by the behaviour
    test above and, for a read off a book row, by the loop just below.)"""
    keys = [k for k in ALL_KEYS if k != "level"]
    sources = {m.__name__: inspect.getsource(m) for m in (vivek_bot, vivek_guard, kill_switch)}
    for name, src in sources.items():
        for read in ('pos["level"]', 'pos.get("level")', "pos['level']", "pos.get('level')"):
            assert read not in src, f"{name} reads a book row's level"
    sources.update({f"vivek_journal.{f.__name__}": inspect.getsource(f)
                    for f in (vj._mark, vj._snapshot, vj._cost_r, vj._apply_costs,
                              vj.market_open, vj.costs_for)})
    for name, src in sources.items():
        for k in keys:
            assert f'"{k}"' not in src and f"'{k}'" not in src, f"{name} reads {k}"


def test_the_close_writer_keeps_every_fill_bar_stamp():
    stamps = {"level": 99.5, "sma_window": 200, "level_asof": "2024-01-01",
              "fill_bar": {"date": "2024-01-02", "open": 100.4}, "post_bell": True,
              "next_open": {"date": "2024-01-03", "open": 100.5}}
    assert set(stamps) == set(ALL_KEYS)
    assert not set(stamps) & set(vj._OPEN_ONLY_FIELDS)
    pos = dict(_held("BHP"), **stamps)
    vj._close_remaining(pos, 99.0, "2024-02-01", "manual", None)
    assert pos["status"] == "closed"
    assert {k: pos[k] for k in stamps} == stamps


def test_the_stamped_book_passes_the_integrity_audit(tmp_path, monkeypatch):
    """verify_books (the scan workflow's failing gate) on a book carrying
    every stamp, open and closed."""
    _fill(tmp_path, monkeypatch, _aest(2024, 1, 2, 16, 10))
    _later(_bars(DAY2), _aest(2024, 1, 3, 11, 0))
    assert vr.verify_books(head=False) == []
