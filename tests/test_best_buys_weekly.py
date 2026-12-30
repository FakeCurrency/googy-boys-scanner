"""BEST BUYS, the weekly list (owner, 2026-12-29: "Cant we make this scanner on
the best buys page toggle between a weekly and daily").

What is held here:

  * `engine.weekly()` makes the weekly bars any weekly chart shows, out of the
    same completed daily bars: Monday-to-Sunday weeks on the exchange's own
    dates, a short week labelled by the day it really ended, and a newest bar
    that is THE WEEK SO FAR.
  * The weekly list is THE SAME RULES AND THE SAME NUMBERS read in weeks. A
    daily frame built so that its weekly bars are a model chart's bars, one
    for one, gets the model's own row. Nothing was re-tuned and no weekly
    number exists in config.
  * Liquidity is the one thing never read in weeks: the turnover floor and
    the untraded-day count are the DAILY frame's on both lists.
  * A run makes both lists off ONE download and writes four files; the daily
    list is written first and no fault in the weekly list can cost it
    (exit 4: daily published, weekly not; any files it had stand).
  * The file names are one table (run.FILE_TAG) that the page and the
    workflow are held to.

Synthetic and deterministic: no network, no clock, no random draw, nothing
read from public/data.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re

import numpy as np
import pandas as pd
import pytest

from scanner import config
from scanner.best_buys import engine as E
from scanner.best_buys import run as R
from scanner.best_buys import thumbs as T
from scanner.time_stop import no_session
from tests.test_best_buys_publish import NOW, ROW_KEYS, SECTORS, bars, book

ROOT = pathlib.Path(__file__).resolve().parents[1]
OHLC = ["Open", "High", "Low", "Close"]
LAST = "2026-12-24"          # Thu; Fri 25 Dec is Christmas Day on both exchanges


@pytest.fixture
def clock(freeze_now):
    def _set(now):
        freeze_now(R, now)
        freeze_now(R.sdata, now)
        return now
    return _set


# ---------------------------------------------------------------------------
# frames
# ---------------------------------------------------------------------------

def week_sessions(market: str, last: dt.date, n: int) -> list:
    """The sessions of the newest `n` weeks that have any, up to `last`,
    oldest week first: Monday to Friday less the days the exchange was shut."""
    weeks, monday = [], last - dt.timedelta(days=last.weekday())
    while len(weeks) < n:
        days = [monday + dt.timedelta(days=i) for i in range(5)]
        days = [d for d in days if d <= last and not no_session(market, d)]
        if days:
            weeks.append(days)
        monday -= dt.timedelta(days=7)
    return weeks[::-1]


def in_weeks(model: pd.DataFrame, last: str = LAST, market: str = "asx",
             vol: float = 5_000_000.0) -> pd.DataFrame:
    """Daily bars whose WEEKLY bars are `model`'s bars, one for one: the
    week's first session carries the model bar, the rest sit flat on its
    close. `vol` is traded every session."""
    weeks = week_sessions(market, dt.date.fromisoformat(last), len(model))
    rows, idx = [], []
    for (o, h, low, c), days in zip(model[OHLC].to_numpy(), weeks):
        for i, d in enumerate(days):
            rows.append((o, h, low, c) if i == 0 else (c, c, c, c))
            idx.append(d)
    out = pd.DataFrame(rows, columns=OHLC, index=pd.DatetimeIndex(idx))
    out["Volume"] = vol
    return out


def wavy(days, tz=None) -> pd.DataFrame:
    """Daily bars with no two alike, on the given dates."""
    n = len(days)
    i = np.arange(n, dtype=float)
    close = 20 + 3 * np.sin(i / 7.0) + i * 0.01
    open_ = close - 0.4 * np.cos(i / 3.0)
    idx = pd.DatetimeIndex(days)
    if tz:
        idx = idx.tz_localize(tz)
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) + 0.2 + (i % 5) * 0.03,
                         "Low": np.minimum(open_, close) - 0.3 - (i % 3) * 0.05, "Close": close,
                         "Volume": 1000.0 + (i * 37) % 900}, index=idx)


def sessions(market: str, first: str, last: str) -> list:
    d, end, out = dt.date.fromisoformat(first), dt.date.fromisoformat(last), []
    while d <= end:
        if not no_session(market, d):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def by_hand(df: pd.DataFrame) -> list:
    """Weekly bars the slow way, with nothing shared with engine.weekly: one
    pass over the rows, a new bar whenever the ISO week changes."""
    out = []
    for stamp, row in df.iterrows():
        d = dt.date(stamp.year, stamp.month, stamp.day)       # the wall date, whatever the zone
        week = d.isocalendar()[:2]
        if out and out[-1]["week"] == week:
            bar = out[-1]
            bar["High"] = max(bar["High"], row["High"])
            bar["Low"] = min(bar["Low"], row["Low"])
            bar["Close"] = row["Close"]
            bar["Volume"] += row["Volume"]
            bar["stamp"] = stamp
        else:
            out.append({"week": week, "stamp": stamp, "Open": row["Open"], "High": row["High"],
                        "Low": row["Low"], "Close": row["Close"], "Volume": row["Volume"]})
    return out


# ---------------------------------------------------------------------------
# the weekly bars
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("market, tz", [("asx", None), ("asx", "Australia/Sydney"),
                                        ("nasdaq", "America/New_York"), ("nasdaq", "UTC")])
def test_weekly_bars_are_the_ones_a_slow_hand_count_makes(market, tz):
    """Three years across two year ends, both daylight-saving changes and
    every closure in the table, on a naive index and on the exchange's own."""
    df = wavy(sessions(market, "2024-06-03", "2027-06-30"), tz)
    got, want = E.weekly(df), by_hand(df)
    assert len(got) == len(want) > 150
    assert list(got.columns) == ["Open", "High", "Low", "Close", "Volume"]
    for name in ("Open", "High", "Low", "Close"):
        assert got[name].tolist() == [b[name] for b in want], name
    assert np.allclose(got["Volume"].to_numpy(), [b["Volume"] for b in want], rtol=0, atol=1e-9)
    assert list(got.index) == [b["stamp"] for b in want], "a bar keeps its last session's stamp"
    assert got.index.tz is df.index.tz or str(got.index.tz) == str(df.index.tz)


def test_a_monday_bar_stamped_at_sydney_midnight_opens_its_own_week():
    """Yahoo stamps an ASX day at 00:00 Sydney time, which is Sunday afternoon
    in UTC. Read in UTC, every Monday would close the week before it."""
    days = sessions("asx", "2026-11-02", "2026-11-13")          # two whole weeks
    df = wavy(days, "Australia/Sydney")
    assert df.index[5].tz_convert("UTC").dayofweek == 6, "the trap this test is about"
    wk = E.weekly(df)
    assert len(wk) == 2
    assert wk["Open"].tolist() == [df["Open"].iloc[0], df["Open"].iloc[5]]
    assert wk["Close"].tolist() == [df["Close"].iloc[4], df["Close"].iloc[9]]
    assert [str(x.date()) for x in wk.index] == ["2026-11-06", "2026-11-13"]


def test_a_short_week_is_labelled_by_the_day_it_really_ended():
    """Good Friday 2027 (26 Mar) and Easter Monday (29 Mar) on the ASX: the
    week before ends on the Thursday, the week after starts on the Tuesday."""
    df = wavy(sessions("asx", "2027-03-15", "2027-04-02"))
    wk = E.weekly(df)
    assert [str(x.date()) for x in wk.index] == ["2027-03-19", "2027-03-25", "2027-04-02"]
    thu = df.loc["2027-03-22":"2027-03-25"]
    assert len(thu) == 4
    assert wk.iloc[1].tolist() == [thu["Open"].iloc[0], thu["High"].max(), thu["Low"].min(),
                                   thu["Close"].iloc[-1], thu["Volume"].sum()]
    after = df.loc["2027-03-30":"2027-04-02"]
    assert len(after) == 4 and wk["Open"].iloc[2] == after["Open"].iloc[0]


def test_a_week_with_no_session_has_no_bar_and_nothing_is_filled_in():
    days = sessions("asx", "2026-10-05", "2026-10-30")
    gone = [d for d in days if not (dt.date(2026, 10, 12) <= d <= dt.date(2026, 10, 16))]
    df = wavy(gone)
    wk = E.weekly(df)
    assert [str(x.date()) for x in wk.index] == ["2026-10-09", "2026-10-23", "2026-10-30"]
    assert wk["Volume"].sum() == df["Volume"].sum()
    one = E.weekly(wavy([dt.date(2026, 10, 7)]))                # one session is one bar, as it is
    assert len(one) == 1 and one.iloc[0].tolist() == wavy([dt.date(2026, 10, 7)]).iloc[0].tolist()


def test_the_newest_bar_is_the_week_so_far_and_grows_with_each_session():
    days = sessions("nasdaq", "2026-10-05", "2026-10-16")
    df = wavy(days)
    for upto in range(6, 11):                                   # Mon .. Fri of the second week
        part = df.iloc[:upto]
        wk = E.weekly(part)
        this = part.iloc[5:]
        assert len(wk) == 2, "still one bar for the week, however many sessions it has had"
        assert wk.index[-1] == part.index[-1], "labelled by the newest daily bar"
        assert wk.iloc[-1].tolist() == [this["Open"].iloc[0], this["High"].max(), this["Low"].min(),
                                        this["Close"].iloc[-1], this["Volume"].sum()]
        assert wk.iloc[0].tolist() == E.weekly(df.iloc[:5]).iloc[0].tolist(), "a closed week is fixed"


def test_weekly_never_touches_the_frame_it_is_given_and_an_empty_one_stays_empty():
    df = wavy(sessions("asx", "2026-09-01", "2026-12-24"))
    before = df.copy(deep=True)
    E.weekly(df)
    pd.testing.assert_frame_equal(df, before)
    empty = E.weekly(E.clean(pd.DataFrame()))
    assert len(empty) == 0 and list(empty.columns) == ["Open", "High", "Low", "Close", "Volume"]


def test_the_builder_these_tests_lean_on_gives_back_the_model_bar_for_bar():
    model = bars("retest_c")
    daily = in_weeks(model)
    assert len(daily) > 4.8 * len(model), "about five sessions a week"
    assert str(daily.index[-1].date()) == LAST and len(daily.loc["2026-12-21":]) == 4
    wk = E.weekly(E.clean(daily))
    assert len(wk) == len(model)
    assert wk[OHLC].to_numpy().tolist() == model[OHLC].to_numpy().tolist()


# ---------------------------------------------------------------------------
# the same rules, read in weeks
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind, setup", [("coiled", "coiled"), ("retest", "retest"),
                                         ("retest_b", "retest"), ("retest_c", "retest"),
                                         ("neither", None)])
@pytest.mark.parametrize("market", ["asx", "nasdaq"])
def test_the_weekly_list_is_the_daily_rules_and_numbers_read_in_weeks(kind, setup, market):
    """A chart that is on the daily list bar for bar in WEEKS is on the weekly
    list, as the same setup with the same figures. Only the turnover differs,
    because that one is never read in weeks."""
    model = bars(kind, market=market)
    daily = in_weeks(model, market=market)
    on_days, why_d = E.screen_frame(model, market)
    on_weeks, why_w = E.screen_frame(daily, market, E.WEEKLY)
    assert why_d is None and why_w is None
    assert (on_days or {}).get("setup") == (on_weeks or {}).get("setup") == setup
    if setup is None:
        return
    assert list(on_weeks) == list(on_days)
    assert {k for k in on_days if on_days[k] != on_weeks[k]} == {"turnover"}
    assert on_weeks["last_bar"] == LAST, "the newest DAILY bar: both lists show the same close"
    assert on_weeks["turnover"] == E.liquidity(E.clean(daily))["turnover"]
    assert on_weeks["turnover"] != E.liquidity(E.weekly(E.clean(daily)))["turnover"]


def test_the_daily_list_is_what_it_was_and_is_the_default():
    for kind in ("coiled", "retest", "neither"):
        model = bars(kind)
        assert E.screen_frame(model, "asx") == E.screen_frame(model, "asx", E.DAILY)
    # ... and the two lists are different readings of one frame, not one list twice
    daily = in_weeks(bars("retest"))
    assert E.screen_frame(daily, "asx", E.WEEKLY)[0]["setup"] == "retest"
    assert E.screen_frame(daily, "asx", E.DAILY) != E.screen_frame(daily, "asx", E.WEEKLY)


def test_bars_out_of_order_are_put_right_before_the_weeks_are_made():
    daily = in_weeks(bars("coiled"))
    shuffled = daily.iloc[np.argsort(np.sin(np.arange(len(daily)) * 12.9898))]
    assert not shuffled.index.is_monotonic_increasing
    assert E.screen_frame(shuffled, "asx", E.WEEKLY) == E.screen_frame(daily, "asx", E.WEEKLY)


@pytest.mark.parametrize("timeframe", ["1w", "1W", "weekly", "1mo", "", None, "1d "])
def test_a_timeframe_nobody_listed_is_refused_never_guessed(timeframe):
    model = bars("retest")
    with pytest.raises(ValueError, match="unknown Best buys timeframe"):
        E.screen_frame(model, "asx", timeframe)
    with pytest.raises(ValueError, match="unknown Best buys timeframe"):
        T.series(model, timeframe)
    with pytest.raises(ValueError, match="unknown Best buys timeframe"):
        R.screen_market("asx", frames={"X.AX": model}, rows=[], sectors={}, now=NOW,
                        timeframe=timeframe)


# ---------------------------------------------------------------------------
# liquidity is always the daily frame's
# ---------------------------------------------------------------------------

def _vol_for(daily: pd.DataFrame, market: str, share: float) -> float:
    """The volume a session at which the 20-day turnover is `share` of the floor."""
    px = float(daily["Close"].iloc[-int(config.BEST_BUYS_TURNOVER_LEN):].mean())
    return share * config.BEST_BUYS_MIN_TURNOVER[market] / px


@pytest.mark.parametrize("market", ["asx", "nasdaq"])
def test_the_turnover_floor_is_a_days_trade_on_the_weekly_list_too(market):
    """A week's volume is five days' worth. Read in weeks, a share trading 0.9
    of the floor a day would clear it four times over."""
    model = bars("retest", market=market)
    shape = in_weeks(model, market=market)
    thin = in_weeks(model, market=market, vol=_vol_for(shape, market, 0.9))
    enough = in_weeks(model, market=market, vol=_vol_for(shape, market, 1.1))
    in_week_bars = E.liquidity(E.weekly(E.clean(thin)))["turnover"]
    assert in_week_bars > 3 * config.BEST_BUYS_MIN_TURNOVER[market], "the trap"
    assert E.screen_frame(thin, market, E.WEEKLY) == (None, "turnover under the floor")
    row, why = E.screen_frame(enough, market, E.WEEKLY)
    assert why is None and row["setup"] == "retest"
    assert row["turnover"] == pytest.approx(1.1 * config.BEST_BUYS_MIN_TURNOVER[market])


def test_untraded_days_are_counted_in_days_on_the_weekly_list_too():
    """Two days with no trade in the last 20 sessions is one too many, though
    not one WEEK in those twenty went untraded."""
    daily = in_weeks(bars("retest"))
    assert config.BEST_BUYS_MAX_ZERO_VOL_DAYS == 1

    def quiet(*back):
        out = daily.copy()
        for n in back:
            out.iloc[-n, out.columns.get_loc("Volume")] = 0.0
        return out

    assert (E.weekly(E.clean(quiet(2, 9)))["Volume"] > 0).all(), "the trap: every week traded"
    assert E.screen_frame(quiet(2, 9), "asx", E.WEEKLY) == (None, "too many days with no trade")
    row, why = E.screen_frame(quiet(9), "asx", E.WEEKLY)
    assert why is None and row["setup"] == "retest", "one such day is allowed, as on the daily list"
    row, why = E.screen_frame(quiet(21, 30), "asx", E.WEEKLY)
    assert why is None and row is not None, "outside the last 20 sessions is not counted"


# ---------------------------------------------------------------------------
# enough history, in weeks
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("last", [LAST, "2026-12-21", "2026-12-18"])
def test_a_name_needs_the_same_count_of_bars_in_weeks(last):
    """config.BEST_BUYS_MIN_BARS weekly bars, the week so far counted as one
    (a Monday is a one-session week), and one fewer is a short history."""
    need = int(config.BEST_BUYS_MIN_BARS)
    model = bars("retest", last=last)
    enough = in_weeks(model.iloc[-need:], last=last)
    short = in_weeks(model.iloc[-(need - 1):], last=last)
    assert len(E.weekly(E.clean(enough))) == need and len(E.weekly(E.clean(short))) == need - 1
    assert len(short) > 4 * need, "plenty of DAILY bars: it is the weeks that are short"
    assert E.screen_frame(short, "asx", E.WEEKLY) == (None, "short history")
    assert E.screen_frame(enough, "asx", E.WEEKLY)[1] is None
    assert E.screen_frame(short, "asx", E.DAILY)[1] is None, "the daily list still screens it"


def test_too_few_daily_bars_is_a_short_history_before_anything_is_measured():
    few = bars("retest", n=int(config.BEST_BUYS_MIN_BARS) - 1, vol=0.0)    # untraded as well
    assert E.screen_frame(few, "asx", E.WEEKLY) == (None, "short history")
    assert E.screen_frame(pd.DataFrame(), "asx", E.WEEKLY) == (None, "short history")
    assert E.screen_frame(None, "asx", E.WEEKLY) == (None, "short history")


def test_no_number_was_added_for_the_weekly_list():
    """The weekly list re-tunes nothing: there is no weekly threshold to move."""
    names = [n for n in vars(config) if n.startswith("BEST_BUYS_")]
    assert [n for n in names if "WEEK" in n or n.endswith("_WK")] == []
    assert config.BEST_BUYS_TIMEFRAMES == ("1d", "1wk") == (E.DAILY, E.WEEKLY)
    # five years of daily bars: about 260 weeks, over the 120 a name needs and
    # the 200-bar window the quiet-range rank looks back over
    assert config.BEST_BUYS_DATA_PERIOD == "5y"
    assert 5 * 52 > config.BEST_BUYS_ATR_RANK_WINDOW > config.BEST_BUYS_MIN_BARS


# ---------------------------------------------------------------------------
# the mini charts
# ---------------------------------------------------------------------------

def test_a_weekly_mini_chart_is_weekly_candles_with_weekly_averages():
    model = bars("coiled")
    daily = in_weeks(model)
    got, want = T.series(daily, E.WEEKLY), T.series(model)
    n = int(config.BEST_BUYS_CHART_BARS)
    assert got["end"] == LAST and len(got["c"]) == n
    for key in ("o", "h", "l", "c", "ma"):
        assert got[key] == want[key], key
    scale = int(config.BEST_BUYS_CHART_VOL_SCALE)
    assert max(got["v"]) == scale and got["v"][-1] == round(scale * 4 / 5), (
        "a week's volume is the sum of its sessions: Christmas week had four")
    assert T.series(daily) != got and T.series(daily) == T.series(daily, E.DAILY)
    before = daily.copy(deep=True)
    T.series(daily, E.WEEKLY)
    pd.testing.assert_frame_equal(daily, before)


def test_build_and_payload_carry_the_timeframe():
    daily = in_weeks(bars("retest"))
    rows, missing = T.build([{"yf": "A.AX"}, {"yf": "GONE.AX"}], {"A.AX": daily},
                            timeframe=E.WEEKLY)
    assert rows == {"A.AX": T.series(daily, E.WEEKLY)} and missing == ["GONE.AX"]
    assert T.build([{"yf": "A.AX"}], {"A.AX": daily})[0] == {"A.AX": T.series(daily)}
    body = T.payload("asx", "2026-12-24T06:00:00+00:00", rows, missing, E.WEEKLY)
    assert body["timeframe"] == "1wk" and body["bars"] == config.BEST_BUYS_CHART_BARS
    assert T.payload("asx", "x", {}, [])["timeframe"] == "1d"


# ---------------------------------------------------------------------------
# the run: one timeframe's payload
# ---------------------------------------------------------------------------

def weekly_book(market: str = "asx", last: str = LAST):
    """The publish tests' book, every chart stretched so that its WEEKLY bars
    are the model's daily ones (SHT keeps 80 bars: 80 weeks, a short history)."""
    frames, rows = book(market, last)
    return {yf: in_weeks(f, last, market, vol=float(f["Volume"].iloc[0]))
            for yf, f in frames.items()}, rows


def test_the_weekly_payload_is_the_daily_schema_plus_whether_the_week_is_over(clock):
    clock(NOW)
    frames, rows = weekly_book()
    charts: dict = {}
    got = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW,
                          charts_out=charts, timeframe=E.WEEKLY)
    assert list(got) == ["schema_version", "lens", "generated_at", "market", "timeframe",
                         "last_closed_bar", "week_closed", "ruleset_version", "params",
                         "summary", "results", "errors"]
    assert (got["timeframe"], got["last_closed_bar"], got["week_closed"]) == ("1wk", LAST, True)
    assert got["ruleset_version"] == config.BEST_BUYS_RULESET_VERSION and got["params"] == R.params()
    s = got["summary"]
    assert (s["universe"], s["downloaded"], s["screened"], s["stale_frames"]) == (13, 13, 11, 0)
    assert s["skipped_by_reason"] == {"short history": 1, "turnover under the floor": 1}
    assert (s["coiled"], s["retest"]) == (5, 5)
    assert all(list(r) == ROW_KEYS for r in got["results"])

    # the same names, in the same order, with the same figures as the model
    # charts get on the daily list: the list really was read in weeks
    model_frames, model_rows = book()
    days = R.screen_market("asx", frames=model_frames, rows=model_rows, sectors=dict(SECTORS),
                           now=NOW)
    assert "week_closed" not in days and days["timeframe"] == "1d"
    assert [r["symbol"] for r in got["results"]] == [r["symbol"] for r in days["results"]]
    for wk, dy in zip(got["results"], days["results"]):
        assert {k for k in ROW_KEYS if wk[k] != dy[k]} <= {"turnover"}, wk["symbol"]

    assert charts["timeframe"] == "1wk" and charts["generated_at"] == got["generated_at"]
    assert set(charts["rows"]) == {r["yf"] for r in got["results"]} and charts["missing"] == []
    for r in got["results"]:
        assert charts["rows"][r["yf"]] == T.series(frames[r["yf"]], E.WEEKLY)
        assert charts["rows"][r["yf"]]["end"] == r["last_bar"] == LAST


def test_the_week_so_far_is_said_when_the_week_is_not_over(clock):
    wed = "2026-12-23"
    now = dt.datetime(2026, 12, 23, 6, 0, tzinfo=dt.timezone.utc)        # Wed 5 pm Sydney
    clock(now)
    frames, rows = weekly_book(last=wed)
    got = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=now,
                          timeframe=E.WEEKLY)
    assert (got["last_closed_bar"], got["week_closed"]) == (wed, False)
    assert {r["last_bar"] for r in got["results"]} == {wed}


def test_whether_the_week_is_over_is_read_off_the_newest_bar_on_the_list(clock):
    """One name with no trade on the last day ends a session early. The list's
    week is the market's, not that name's."""
    clock(NOW)
    frames, rows = weekly_book()
    late = sorted(frames)[0]
    frames[late] = frames[late].iloc[:-1]
    assert str(frames[late].index[-1].date()) == "2026-12-23"
    got = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW,
                          timeframe=E.WEEKLY)
    assert got["summary"]["stale_frames"] == 0, "a day old is not stale: it is screened"
    assert (got["last_closed_bar"], got["week_closed"]) == (LAST, True)


@pytest.mark.parametrize("market, last, over", [
    ("asx", "2026-12-18", True),         # a Friday
    ("asx", "2026-12-17", False),        # Thursday: Friday is a session
    ("asx", "2026-12-21", False),        # Monday
    ("asx", "2026-12-23", False),
    ("asx", "2026-12-24", True),         # Thursday, and Friday is Christmas Day
    ("asx", "2026-12-29", False),        # Tuesday after Boxing Day (observed)
    ("asx", "2026-12-31", True),         # Thursday, and Friday is New Year's Day
    ("asx", "2027-03-25", True),         # Thursday before Good Friday
    ("nasdaq", "2026-11-25", False),     # Wednesday: Thanksgiving is shut, the Friday is not
    ("nasdaq", "2026-11-27", True),
    ("nasdaq", "2026-12-24", True),
    ("nasdaq", "2027-03-25", True),
    ("nasdaq", "2027-01-15", True),      # Friday before a Monday holiday: nothing to do with it
    ("asx", "2026-12-19", True),         # a Saturday or Sunday stamp never loops
    ("asx", "2026-12-20", True),
])
def test_a_week_is_over_once_no_session_is_left_in_it(market, last, over):
    assert R.week_closed(market, dt.date.fromisoformat(last)) is over


def test_the_weekly_lists_shut_days_are_the_bots_own():
    """One closure table (time_stop.no_session over config.MARKET_HOLIDAYS):
    take Christmas Day out of it and the Thursday is no longer the week's end."""
    assert R.no_session is no_session
    held = dict(config.MARKET_HOLIDAYS["asx"])
    assert R.week_closed("asx", dt.date(2026, 12, 24)) is True
    try:
        del config.MARKET_HOLIDAYS["asx"]["2026-12-25"]
        assert R.week_closed("asx", dt.date(2026, 12, 24)) is False
    finally:
        config.MARKET_HOLIDAYS["asx"].clear()
        config.MARKET_HOLIDAYS["asx"].update(held)


# ---------------------------------------------------------------------------
# the run: both lists off one download, four files
# ---------------------------------------------------------------------------

DAILY_FILES = ["asx.json", "asx_charts.json"]
WEEKLY_FILES = ["asx_weekly.json", "asx_weekly_charts.json"]


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    out = tmp_path / "public" / "data" / "best_buys"
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(R, "OUT_DIR", out)
    return out


@pytest.fixture
def downloads(clock, monkeypatch):
    """main() with only the download and the frame cache stood in for. Returns
    a setter for the book and the count of downloads made."""
    clock(NOW)
    state = {"book": weekly_book(), "fetches": 0, "merges": 0}

    def fetch(market, tickers, period=None, interval="1d", **kw):
        state["fetches"] += 1
        state.update(period=period, interval=interval)
        frames, _ = state["book"]
        return {t: frames[t] for t in tickers if t in frames}, {"refused": [],
                                                              "rejected_venues": None}

    def merge(key, fresh, tickers, refused=(), rejected_venues=None):
        state["merges"] += 1
        return dict(fresh), {"fresh": len(fresh), "reused": 0}

    monkeypatch.setattr(R.suniverse, "load_universe", lambda market: list(state["book"][1]))
    monkeypatch.setattr(R.sdata, "fetch", fetch)
    monkeypatch.setattr(R.sdata, "download", lambda *a, **k: pytest.fail("not the one fetch path"))
    monkeypatch.setattr(R.sdata, "merge_with_cache", merge)
    monkeypatch.setattr(R.sectorcache, "sector_map_for", lambda market: dict(SECTORS))
    return state


def _read(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_run_writes_both_lists_off_one_download(downloads, out_dir, capsys):
    assert R.main(["--market", "asx"]) == 0
    assert (downloads["fetches"], downloads["merges"]) == (1, 1), "one download, never a second"
    assert (downloads["period"], downloads["interval"]) == (config.BEST_BUYS_DATA_PERIOD, "1d")
    assert sorted(p.name for p in out_dir.iterdir()) == sorted(DAILY_FILES + WEEKLY_FILES)

    day, day_charts = _read(out_dir / "asx.json"), _read(out_dir / "asx_charts.json")
    week, week_charts = _read(out_dir / "asx_weekly.json"), _read(out_dir / "asx_weekly_charts.json")
    assert (day["timeframe"], day_charts["timeframe"]) == ("1d", "1d")
    assert (week["timeframe"], week_charts["timeframe"]) == ("1wk", "1wk")
    assert "week_closed" not in day and week["week_closed"] is True
    assert day["generated_at"] == day_charts["generated_at"]
    assert week["generated_at"] == week_charts["generated_at"]
    assert day["last_closed_bar"] == week["last_closed_bar"] == LAST
    assert day["summary"]["universe"] == week["summary"]["universe"] == 13
    assert day["summary"]["downloaded"] == week["summary"]["downloaded"] == 13
    assert day["summary"]["cache"] == week["summary"]["cache"] == {"fresh": 13, "reused": 0}
    assert (week["summary"]["coiled"], week["summary"]["retest"]) == (5, 5)
    assert set(week_charts["rows"]) == {r["yf"] for r in week["results"]}
    assert set(day_charts["rows"]) == {r["yf"] for r in day["results"]}
    assert all(len(s["c"]) == config.BEST_BUYS_CHART_BARS for s in week_charts["rows"].values())

    said = capsys.readouterr().out
    assert said.isascii()
    wrote = re.findall(r"best buys: wrote (\S+)", said)
    assert wrote == ["public/data/best_buys/" + n for n in DAILY_FILES + WEEKLY_FILES], (
        "the daily list is written first")
    assert "best buys: asx screened " in said and "best buys: asx weekly screened 11 of 13" in said


def test_the_daily_files_are_exactly_what_a_daily_only_run_writes(
        downloads, out_dir, tmp_path, monkeypatch):
    assert R.main(["--market", "asx"]) == 0
    both = {n: _read(out_dir / n) for n in DAILY_FILES}
    alone = tmp_path / "alone"
    monkeypatch.setattr(R, "OUT_DIR", alone)
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(config, "BEST_BUYS_TIMEFRAMES", (E.DAILY,))
    assert R.main(["--market", "asx"]) == 0
    assert sorted(p.name for p in alone.iterdir()) == DAILY_FILES
    for name in DAILY_FILES:
        was = _read(alone / name)
        for doc in (was, both[name]):
            (doc.get("summary") or {}).pop("elapsed_s", None)
        assert was == both[name], name


def _seed_weekly(out_dir: pathlib.Path) -> dict:
    out_dir.mkdir(parents=True)
    old = {}
    for name in WEEKLY_FILES:
        (out_dir / name).write_text('{"generated_at": "last night"}\n', encoding="utf-8")
        old[name] = (out_dir / name).read_bytes()
    return old


def test_a_weekly_fault_is_exit_4_and_never_costs_the_daily_list(
        downloads, out_dir, monkeypatch, capsys):
    """The weekly bars cannot be made at all. The daily list is published as
    on any other day; the weekly files are last night's, byte for byte."""
    old = _seed_weekly(out_dir)
    monkeypatch.setattr(E, "weekly", lambda df: (_ for _ in ()).throw(MemoryError("weeks")))
    assert R.main(["--market", "asx"]) == 4
    day = _read(out_dir / "asx.json")
    assert day["timeframe"] == "1d" and day["summary"]["screened"] > 0 and day["errors"] == []
    assert _read(out_dir / "asx_charts.json")["generated_at"] == day["generated_at"]
    assert {n: (out_dir / n).read_bytes() for n in WEEKLY_FILES} == old
    said = capsys.readouterr().out
    assert said.isascii()
    assert "::error::best buys: asx weekly list FAILED - RuntimeError: every asx name failed" in said
    assert "any weekly files published before stand" in said
    assert re.findall(r"best buys: wrote (\S+)", said) == [
        "public/data/best_buys/" + n for n in DAILY_FILES]


def test_no_name_with_the_weeks_for_it_is_exit_4_too(downloads, out_dir, capsys):
    """About a year of bars a name: a daily list, and no weekly one to make."""
    downloads["book"] = book()
    assert R.main(["--market", "asx"]) == 4
    assert sorted(p.name for p in out_dir.iterdir()) == DAILY_FILES
    said = capsys.readouterr().out
    assert "::error::best buys: asx weekly list NOT MADE - no name had the history for it" in said
    # a market's first weekly run has no weekly file to keep, and the log does not say it has
    assert "nothing screenable for asx weekly (0 stale frames) - any weekly files published before stand" in said
    assert "keeping the existing file" not in said


def test_any_fault_in_the_weekly_list_is_held_away_from_the_daily_one(
        downloads, out_dir, monkeypatch):
    """Not only the bars: the sidecar, the calendar, anything."""
    real = T.payload

    def broken(market, generated_at, rows, missing, timeframe=E.DAILY):
        if timeframe != E.DAILY:
            raise KeyError("sidecar")
        return real(market, generated_at, rows, missing, timeframe)

    monkeypatch.setattr(T, "payload", broken)
    assert R.main(["--market", "asx"]) == 4
    assert sorted(p.name for p in out_dir.iterdir()) == DAILY_FILES
    monkeypatch.setattr(T, "payload", real)
    monkeypatch.setattr(R, "week_closed", lambda market, last: (_ for _ in ()).throw(ValueError("cal")))
    assert R.main(["--market", "asx"]) == 4


def test_nothing_fresh_is_exit_3_and_neither_list_is_screened(downloads, out_dir, monkeypatch):
    monkeypatch.setattr(R.sdata, "merge_with_cache", lambda key, fresh, tickers, **kw: ({}, {}))
    monkeypatch.setattr(R, "screen_market", lambda *a, **k: pytest.fail("screened with no data"))
    assert R.main(["--market", "asx"]) == 3
    assert not out_dir.exists()


def test_no_daily_list_is_exit_3_whatever_the_weekly_one_could_have_been(
        downloads, out_dir, monkeypatch):
    """The daily list is the lens's own: with none, the run publishes nothing
    and the due gate asks again. A weekly list is never published alone."""
    real = R.screen_market
    asked = []

    def screen(market, **kw):
        asked.append(kw.get("timeframe", E.DAILY))
        return None if asked[-1] == E.DAILY else real(market, **kw)

    monkeypatch.setattr(R, "screen_market", screen)
    assert R.main(["--market", "asx"]) == 3
    assert asked == [E.DAILY] and not out_dir.exists()


def test_a_dry_run_makes_both_lists_and_writes_neither(downloads, out_dir, capsys):
    assert R.main(["--market", "asx", "--dry-run"]) == 0
    assert not out_dir.exists()
    said = capsys.readouterr().out
    assert "best buys: asx weekly screened" in said and "dry run - nothing written" in said
    assert "wrote" not in said


def test_a_dry_run_says_a_missing_weekly_list_too_and_still_writes_nothing(
        downloads, out_dir, capsys):
    """A dry run is how somebody asks "would tonight's run land?": the code it
    ends with is the real run's."""
    downloads["book"] = book()                                  # a year of bars: no weekly list to make
    assert R.main(["--market", "asx", "--dry-run"]) == 4
    assert not out_dir.exists()
    said = capsys.readouterr().out
    assert "weekly list NOT MADE" in said and "dry run - nothing written" in said


@pytest.mark.parametrize("lost, code, left", [
    ("asx_weekly.json", 4, DAILY_FILES),
    ("asx_weekly_charts.json", 4, DAILY_FILES + ["asx_weekly.json"]),
    ("asx.json", 1, []),
    ("asx_charts.json", 1, ["asx.json"]),
])
def test_a_weekly_file_that_cannot_be_written_costs_the_weekly_list_and_no_other(
        downloads, out_dir, monkeypatch, capsys, lost, code, left):
    """29 Dec 2026, found in review: a weekly write that failed AFTER the daily
    pair was on disk ended the run as "failed" (1), and on a failed screen the
    workflow commits nothing. It is exit 4 like any other weekly fault. A daily
    file that cannot be written is still a failed run."""
    real = R.output.write_json

    def write(path, *a, **k):
        if pathlib.Path(path).name == lost:
            raise OSError("disk full")
        return real(path, *a, **k)

    monkeypatch.setattr(R.output, "write_json", write)
    assert R.main(["--market", "asx"]) == code
    there = sorted(p.name for p in out_dir.iterdir()) if out_dir.exists() else []
    assert there == sorted(left)
    said = capsys.readouterr().out
    assert said.isascii()
    if code == 4:
        day = _read(out_dir / "asx.json")
        assert _read(out_dir / "asx_charts.json")["generated_at"] == day["generated_at"]
        assert ("::error::best buys: asx weekly list NOT WRITTEN - OSError: disk full - "
                "any weekly files published before stand") in said
        assert re.findall(r"best buys: wrote (\S+)", said) == [
            "public/data/best_buys/" + n for n in DAILY_FILES], "only what is really there"


# ---------------------------------------------------------------------------
# one table of file names: the run, the page, the workflow, the gate
# ---------------------------------------------------------------------------

def test_the_files_are_named_by_one_table_and_the_daily_ones_kept_their_names(out_dir):
    assert R.FILE_TAG == {"1d": "", "1wk": "_weekly"}
    assert set(R.FILE_TAG) == set(config.BEST_BUYS_TIMEFRAMES)
    assert R.PRIMARY == E.DAILY == config.BEST_BUYS_TIMEFRAMES[0]
    assert R.TIMEFRAME == "1d", "the bars DOWNLOADED are daily, whatever a list is read on"
    for market in config.BEST_BUYS_MARKETS:
        assert R.out_path(market) == R.out_path(market, E.DAILY) == out_dir / f"{market}.json"
        assert R.charts_path(market) == out_dir / f"{market}_charts.json"
        assert R.out_path(market, E.WEEKLY) == out_dir / f"{market}_weekly.json"
        assert R.charts_path(market, E.WEEKLY) == out_dir / f"{market}_weekly_charts.json"
    names = [R.out_path(m, t).name for m in config.BEST_BUYS_MARKETS for t in R.FILE_TAG] + [
        R.charts_path(m, t).name for m in config.BEST_BUYS_MARKETS for t in R.FILE_TAG]
    assert len(set(names)) == len(names) == 8, "no two lists share a file"
    with pytest.raises(KeyError):
        R.out_path("asx", "1mo")


def test_the_page_reads_the_files_the_run_writes():
    """public/js/best-buys.js carries the same table, and a word for every
    timeframe there is a list for."""
    js = (ROOT / "public" / "js" / "best-buys.js").read_text(encoding="utf-8")
    [tags] = re.findall(r"^\s*const FILE_TAG = (\{[^}]*\});$", js, flags=re.M)
    assert json.loads(tags) == R.FILE_TAG
    [table] = re.findall(r"^\s*const TIMEFRAMES = \{(.*?)^\s*\};$", js, flags=re.M | re.S)
    keys = re.findall(r'^\s*"([^"]+)":', table, flags=re.M)
    assert set(config.BEST_BUYS_TIMEFRAMES) <= set(keys), keys
    [order] = re.findall(r"^\s*const TF_ORDER = (\[[^\]]*\]);$", js, flags=re.M)
    assert tuple(json.loads(order)) == config.BEST_BUYS_TIMEFRAMES, "the switch's two buttons"


def test_the_workflow_commits_the_files_the_run_writes(out_dir):
    src = (ROOT / ".github" / "workflows" / "best_buys.yml").read_text(encoding="utf-8")
    daily, weekly = re.findall(r'PATHS="([^"]+)"', src)
    for market in config.BEST_BUYS_MARKETS:
        def said(group):
            return [p.replace("${MARKET}", market).replace("$MARKET", market)
                    for p in group.split() if p != "$PATHS"]

        def wrote(timeframe):
            return [str(p.relative_to(out_dir.parents[2]).as_posix())
                    for p in (R.out_path(market, timeframe), R.charts_path(market, timeframe))]

        assert said(daily) == wrote(E.DAILY)
        assert said(weekly) == wrote(E.WEEKLY)


def test_the_due_gate_reads_the_daily_list_alone():
    """Whether a market is due is the daily list's question. The weekly files
    ride on the same run and are never what starts or stops one."""
    gate = (ROOT / "scripts" / "best_buys_due.py").read_text(encoding="utf-8")
    assert "weekly" not in gate.lower()
    src = (ROOT / ".github" / "workflows" / "best_buys.yml").read_text(encoding="utf-8")
    assert 'git show "origin/main:public/data/best_buys/$m.json"' in src
    assert "_weekly" not in src.split("- name: Install dependencies")[0].split("id: due")[1]
