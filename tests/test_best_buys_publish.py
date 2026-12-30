"""BEST BUYS, the run: what is screened, what is published, and what is not.

`run.screen_market` is handed its frames, rows, sector labels and clock, so
nothing here touches Yahoo, the frame cache, the sector file, public/data or
the real date. The files a run writes go into a tmp folder standing in for
public/data/best_buys.

The contract the page is built on is the one in the brief's build notes: two
files a market (the list, then a compact mini-chart sidecar with the SAME
`generated_at`), completed bars only, a list order that ranks nothing, and
exit 3 (nothing written, the last good files stand) when there is nothing to
screen.

THIS FILE IS THE DAILY LIST'S CONTRACT. Since 29 Dec 2026 a run also writes
the weekly list off the same download; that list, the four files of a whole
run and exit 4 have their own file, tests/test_best_buys_weekly.py. Here the
run is held to the daily timeframe (`daily_only`), so every test below reads
as it did when the daily list was the only one.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from scanner import config, output, sectorcache
from scanner.best_buys import engine as E
from scanner.best_buys import run as R
from scanner.best_buys import thumbs as T
from scanner.indicators import sma
from scanner.time_stop import no_session
from tests.test_best_buys_engine import coiled_closes, cyc, falling_closes, retest_closes


def retest_b_closes() -> np.ndarray:
    """A second retest, with figures of its own: its high is 2 bars back."""
    return 10 * np.exp(np.cumsum(np.r_[cyc([0.012, -0.008], 256),
                                       [0.012, -0.008, 0.012, -0.011, -0.004]]))


def retest_c_closes() -> np.ndarray:
    """A third retest, unlike both others in EVERY published figure: a dear
    share on a steep climb, two big days to a high 9 bars back, then nine days
    down (about 8.6% under it). Listed between the other two by ticker, it
    breaks any best-first ordering of the three."""
    return 40 * np.exp(np.cumsum(np.r_[cyc([0.02, -0.004], 249), [0.05, 0.05], np.full(9, -0.01)]))


MAKERS = {"coiled": coiled_closes, "retest": retest_closes, "retest_b": retest_b_closes,
          "retest_c": retest_c_closes, "neither": falling_closes}


def Z(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def at(market: str, day: str, hh: int, mm: int) -> dt.datetime:
    """`hh:mm` on `day` on the market's own clock, as a UTC instant."""
    zone = config.BAR_FINAL[market][0]
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(hh, mm),
                               ZoneInfo(zone)).astimezone(dt.timezone.utc)


def bars(kind: str, last: str = "2026-12-24", market: str = "asx", vol=5_000_000.0,
         n: int | None = None) -> pd.DataFrame:
    """One of the three model charts on the sessions `market` really held up
    to `last` (its shut days left out)."""
    c = MAKERS[kind]()
    c = c if n is None else c[-n:]
    days, d = [], dt.date.fromisoformat(last)
    while len(days) < len(c):
        if not no_session(market, d):
            days.append(d)
        d -= dt.timedelta(days=1)
    prev = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"Open": prev, "High": np.maximum(c, prev) * 1.004,
                         "Low": np.minimum(c, prev) * 0.996, "Close": c, "Volume": vol},
                        index=pd.DatetimeIndex(days[::-1]))


# Thu 24 Dec 2026, 5:00 pm in Sydney: the ASX bar of the 24th is final.
NOW = Z("2026-12-24T06:00Z")
# (ticker, chart, the list's own sector label). Chosen so that the published
# order differs from the order the names arrive in.
BOOK = [
    ("ZED", "retest_b", "Banks"),
    ("MID", "coiled", "Materials"),
    ("ABC", "retest", ""),                 # no label anywhere
    ("NOP", "neither", "Energy"),
    ("AAA", "coiled", ""),                 # blank on the list, filled from the saved map
    ("BBB", "coiled", "Class Pend"),       # the list's own label wins, and it means none
    ("CAB", "retest", "Energy"),
    ("CAA", "retest_b", "Energy"),
    ("QQQ", "coiled", "Space Mining"),     # a label the table does not know
    ("EEE", "coiled", "Energy"),
    ("CAAB", "retest_c", "Energy"),        # sorts BETWEEN CAA and CAB; every figure an extreme
    ("THN", "retest", "Banks"),            # too thin: skipped, with a reason
    ("SHT", "retest", "Banks"),            # too short a history
]
SECTORS = {"AAA": "Technology", "BBB": "Healthcare", "ZED": "Utilities"}


def book(market: str = "asx", last: str = "2026-12-24"):
    suffix = ".AX" if market == "asx" else ""
    frames, rows = {}, []
    for sym, kind, sector in BOOK:
        # CAAB: a thin share (about A$600k a day against the others' A$83M)
        kw = {"vol": 10.0} if sym == "THN" else {"n": 80} if sym == "SHT" else \
            {"vol": 2000.0} if sym == "CAAB" else {}
        frames[sym + suffix] = bars(kind, last, market, **kw)
        rows.append({"symbol": sym, "name": f"{sym} Limited", "sector": sector, "yf": sym + suffix})
    return frames, rows


@pytest.fixture(autouse=True)
def daily_only(monkeypatch):
    """The run as it was before the weekly list: one timeframe, two files."""
    monkeypatch.setattr(config, "BEST_BUYS_TIMEFRAMES", (E.DAILY,))


@pytest.fixture
def clock(freeze_now):
    """Pin the run's clock AND the frame-age helper's: nothing reads the real date."""
    def _set(now):
        freeze_now(R, now)
        freeze_now(R.sdata, now)
        return now
    return _set


@pytest.fixture
def screened(clock):
    clock(NOW)
    frames, rows = book()
    charts: dict = {}
    payload = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS),
                              now=NOW, charts_out=charts)
    return payload, charts, frames, rows


# ---------------------------------------------------------------------------
# the list file
# ---------------------------------------------------------------------------

ROW_KEYS = ["setup", "symbol", "yf", "name", "sector", "sector_key", "sector_name", "last_bar",
            "price", "turnover", "vs_sma_fast_pct", "vs_sma_slow_pct", "range_pos", "rsi",
            "change_pct", "high_close", "bars_since_high", "below_high_pct", "atr_pct",
            "atr_rank", "ema_spread_pct", "data_age_days"]


def test_the_list_payload_is_the_schema_the_page_was_built_on(screened):
    payload, _, frames, rows = screened
    assert list(payload) == ["schema_version", "lens", "generated_at", "market", "timeframe",
                             "last_closed_bar", "ruleset_version", "params", "summary",
                             "results", "errors"]
    assert payload["schema_version"] == 1 and payload["lens"] == "best_buys"
    assert payload["market"] == "asx" and payload["timeframe"] == "1d"
    assert payload["generated_at"] == "2026-12-24T06:00:00+00:00"
    assert payload["last_closed_bar"] == "2026-12-24"
    assert payload["ruleset_version"] == config.BEST_BUYS_RULESET_VERSION
    assert payload["errors"] == []
    s = payload["summary"]
    assert list(s) == ["universe", "downloaded", "screened", "stale_frames", "skipped_by_reason",
                       "coiled", "retest", "products_left_out", "no_sector", "errors", "cache",
                       "elapsed_s"]
    assert (s["universe"], s["downloaded"], s["screened"], s["stale_frames"]) == (13, 13, 11, 0)
    assert s["skipped_by_reason"] == {"short history": 1, "turnover under the floor": 1}
    assert (s["coiled"], s["retest"], s["no_sector"], s["errors"]) == (5, 5, 2, 0)
    assert s["coiled"] + s["retest"] == len(payload["results"])
    for row in payload["results"]:
        assert list(row) == ROW_KEYS, row["symbol"]
        assert row["setup"] in E.SETUPS and row["last_bar"] == "2026-12-24"
        assert row["yf"] == row["symbol"] + ".AX" and row["name"] == row["symbol"] + " Limited"
        assert row["data_age_days"] == 0
        assert 0.0 <= row["range_pos"] <= 1.0 and 0.0 <= row["atr_rank"] <= 1.0
        assert row["turnover"] == round(row["turnover"]) and row["turnover"] >= 300_000
    json.loads(output.dumps(payload))               # it is publishable as it stands


def test_params_publishes_every_rule_number_and_types_none(screened):
    """The page's key reads these, so it never types a number of its own."""
    params = screened[0]["params"]
    assert params == R.params()
    for key, value in params.items():
        name = "BEST_BUYS_" + key.upper()
        want = getattr(config, name)
        assert value == (list(want) if isinstance(want, tuple) else want), key
    rule_numbers = {n for n in dir(config) if n.startswith("BEST_BUYS_")} - {
        # not rule numbers: the version (its own header key), names, the download,
        # the stale gate and the charts
        "BEST_BUYS_RULESET_VERSION", "BEST_BUYS_MARKETS", "BEST_BUYS_DATA_PERIOD",
        "BEST_BUYS_TIMEFRAMES",      # which lists there are: the file's own `timeframe` key
        "BEST_BUYS_MAX_DATA_AGE_DAYS", "BEST_BUYS_SECTOR_NAMES", "BEST_BUYS_NO_SECTOR",
        "BEST_BUYS_CHART_BARS", "BEST_BUYS_CHART_SMAS", "BEST_BUYS_CHART_SIG_FIGS",
        "BEST_BUYS_CHART_VOL_SCALE",
        # the fund word lists: the page says the rule in words, not in these
        "BEST_BUYS_FUND_NAME_KEYWORDS", "BEST_BUYS_FUND_SECTOR_HINTS",
        "BEST_BUYS_NON_OPERATING_SECTORS"}
    assert {"BEST_BUYS_" + k.upper() for k in params} == rule_numbers
    assert params["min_turnover"] is not config.BEST_BUYS_MIN_TURNOVER, "a copy, never the table"


def test_the_list_order_ranks_nothing(screened):
    """Setup, then sector, then ticker; names with no sector last in each half.
    No figure takes part, so no row reads as better than the one under it."""
    got = [(r["setup"], r["sector_key"], r["symbol"]) for r in screened[0]["results"]]
    assert got == [
        ("coiled", "energy", "EEE"),
        ("coiled", "information technology", "AAA"),
        ("coiled", "materials", "MID"),
        ("coiled", "space mining", "QQQ"),
        ("coiled", "", "BBB"),
        ("retest", "energy", "CAA"),
        ("retest", "energy", "CAAB"),
        ("retest", "energy", "CAB"),
        ("retest", "financials", "ZED"),
        ("retest", "", "ABC"),
    ]
    # and the figures run up AND down that order: it is not a ranking in disguise
    retests = [r for r in screened[0]["results"] if r["setup"] == "retest"]
    for key in ("rsi", "below_high_pct", "bars_since_high", "range_pos", "vs_sma_slow_pct",
                "change_pct"):
        vals = [r[key] for r in retests]
        assert vals != sorted(vals) and vals != sorted(vals, reverse=True), key


def test_inside_one_sector_no_figure_runs_best_first(screened):
    """Three retests in one sector (the only place a ranking could hide: setup
    and sector are the same, so nothing but the ticker is left to order by).
    The middle one by ticker, CAAB, is the highest or the lowest of the three
    on EVERY number a row publishes, turnover and price included, so sorting
    the group by any of them, either way up, would move it off the middle."""
    group = [r for r in screened[0]["results"]
             if (r["setup"], r["sector_key"]) == ("retest", "energy")]
    assert [r["symbol"] for r in group] == ["CAA", "CAAB", "CAB"]
    numeric = [k for k in ROW_KEYS
               if isinstance(group[0][k], (int, float)) and not isinstance(group[0][k], bool)]
    assert set(numeric) == set(R._DECIMALS) | {"price", "high_close", "bars_since_high",
                                               "data_age_days"}, "a new figure: add it here"
    same = [k for k in numeric if len({r[k] for r in group}) == 1]
    assert same == ["data_age_days"], "the bars' age is the run's, not the name's"
    for key in numeric:
        if key in same:
            continue
        vals = [r[key] for r in group]
        assert len(set(vals)) == 3, (key, vals)
        assert vals != sorted(vals) and vals != sorted(vals, reverse=True), \
            f"the listed order follows {key}: {vals}"
    # and it is thin and dear beside the other two, not merely different
    by = {r["symbol"]: r for r in group}
    assert by["CAAB"]["turnover"] < 0.01 * min(by["CAA"]["turnover"], by["CAB"]["turnover"])
    assert by["CAAB"]["price"] > 10 * max(by["CAA"]["price"], by["CAB"]["price"])


def test_the_order_does_not_follow_any_figure_or_the_order_names_arrive_in(clock):
    clock(NOW)
    frames, rows = book()
    want = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW)
    flipped = R.screen_market("asx", frames=dict(reversed(list(frames.items()))),
                              rows=rows[::-1], sectors=dict(SECTORS), now=NOW)
    assert flipped["results"] == want["results"]
    # the same names with every volume changed: figures move, the order does not
    loud = {t: f.assign(Volume=f["Volume"] * (1 + i)) for i, (t, f) in enumerate(frames.items())
            if not t.startswith("THN")}
    moved = R.screen_market("asx", frames=loud, rows=rows, sectors=dict(SECTORS), now=NOW)
    assert [r["symbol"] for r in moved["results"]] == [r["symbol"] for r in want["results"]]
    assert [r["turnover"] for r in moved["results"]] != [r["turnover"] for r in want["results"]]


def test_the_lists_own_sector_label_wins_and_the_saved_map_only_fills_a_blank(screened):
    by = {r["symbol"]: r for r in screened[0]["results"]}
    # blank on the list: the map's label, bucketed
    assert (by["AAA"]["sector"], by["AAA"]["sector_key"], by["AAA"]["sector_name"]) == (
        "Technology", "information technology", "Information technology")
    # the list says Banks; the map's "Utilities" for the same name is not used
    assert (by["ZED"]["sector"], by["ZED"]["sector_key"], by["ZED"]["sector_name"]) == (
        "Banks", "financials", "Financials")
    # the list's "Class Pend" is a label, and it means no sector: the map does not overrule it
    assert (by["BBB"]["sector"], by["BBB"]["sector_key"], by["BBB"]["sector_name"]) == (
        "Class Pend", "", "No sector listed")
    # no label anywhere
    assert (by["ABC"]["sector"], by["ABC"]["sector_key"], by["ABC"]["sector_name"]) == (
        "", "", "No sector listed")
    # a label nobody has bucketed is kept, not dropped and not guessed
    assert (by["QQQ"]["sector"], by["QQQ"]["sector_key"], by["QQQ"]["sector_name"]) == (
        "Space Mining", "space mining", "Space mining")
    assert screened[0]["summary"]["no_sector"] == 2


def test_the_saved_map_is_looked_up_by_symbol_whatever_its_case(clock):
    clock(NOW)
    frames = {"aaa.AX": bars("coiled")}
    rows = [{"symbol": "aaa", "name": "", "sector": "  ", "yf": "aaa.AX"}]
    got = R.screen_market("asx", frames=frames, rows=rows, sectors={"AAA": "Energy"}, now=NOW)
    assert got["results"][0]["sector_key"] == "energy"


def test_a_name_missing_from_the_list_is_still_screened_under_its_ticker(clock):
    """A frame the cache carried for a name the directory dropped today."""
    clock(NOW)
    got = R.screen_market("asx", frames={"GONE.AX": bars("retest")}, rows=[], sectors={}, now=NOW)
    (row,) = got["results"]
    assert (row["symbol"], row["yf"], row["name"], row["sector_key"]) == ("GONE.AX", "GONE.AX", "", "")
    assert got["summary"]["universe"] == 0


def test_figures_are_rounded_for_the_page_and_prices_keep_their_digits(clock):
    clock(NOW)
    tiny = bars("retest")
    tiny[["Open", "High", "Low", "Close"]] *= 1e-4          # a sub-cent ASX price
    tiny["Volume"] *= 1e5
    got = R.screen_market("asx", frames={"TNY.AX": tiny, "BIG.AX": bars("retest")},
                          rows=[], sectors={}, now=NOW)
    by = {r["symbol"]: r for r in got["results"]}
    assert by["TNY.AX"]["price"] > 0 and by["TNY.AX"]["high_close"] > by["TNY.AX"]["price"]
    assert by["TNY.AX"]["price"] == pytest.approx(by["BIG.AX"]["price"] * 1e-4, rel=1e-5)
    for row in got["results"]:
        for key, places in R._DECIMALS.items():
            assert row[key] == round(row[key], places), key
        assert len(f"{row['price']:.10g}".replace(".", "").lstrip("0")) <= R._PRICE_SIG
    # everything but the price is the same chart
    drop = ("symbol", "yf", "price", "high_close", "turnover")
    assert {k: v for k, v in by["TNY.AX"].items() if k not in drop} \
        == {k: v for k, v in by["BIG.AX"].items() if k not in drop}


# ---------------------------------------------------------------------------
# completed bars only
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("market, day, prev", [("asx", "2026-12-24", "2026-12-23"),
                                               ("nasdaq", "2026-12-23", "2026-12-22")])
def test_the_forming_bar_is_dropped_until_the_minute_the_bar_is_final(clock, market, day, prev):
    """config.BAR_FINAL is the one table: a minute before it today's bar is
    still forming and is not read; on the minute it is the day's bar."""
    _, hh, mm = config.BAR_FINAL[market]
    final = at(market, day, hh, mm)
    frames = {"X": bars("retest", day, market)}
    rows = [{"symbol": "X", "yf": "X", "name": "", "sector": ""}]

    early = clock(final - dt.timedelta(minutes=1))
    before = R.screen_market(market, frames=frames, rows=rows, sectors={}, now=early)
    assert before["last_closed_bar"] == prev, "today's half-made bar was screened"
    assert all(r["last_bar"] == prev for r in before["results"])
    assert len(R.completed_bars(frames["X"], market, early)) == len(frames["X"]) - 1

    clock(final)
    after = R.screen_market(market, frames=frames, rows=rows, sectors={}, now=final)
    assert after["last_closed_bar"] == day
    assert [r["last_bar"] for r in after["results"]] == [day]
    assert len(R.completed_bars(frames["X"], market, final)) == len(frames["X"])
    assert len(frames["X"]) == len(retest_closes()), "the caller's frame is never cut"


def test_the_mini_chart_never_draws_the_forming_bar_either(clock):
    early = clock(at("asx", "2026-12-24", 12, 0))
    charts: dict = {}
    got = R.screen_market("asx", frames={"X.AX": bars("retest", n=258)}, rows=[], sectors={},
                          now=early, charts_out=charts)
    assert got["last_closed_bar"] == "2026-12-23"
    for row in got["results"]:
        assert charts["rows"][row["yf"]]["end"] == row["last_bar"] == "2026-12-23"


def test_a_bar_dated_tomorrow_is_forming_too(clock):
    clock(NOW)
    f = bars("retest", "2026-12-29")                   # the source ran ahead of the clock
    got = R.completed_bars(f, "asx", NOW)
    assert str(got.index[-1].date()) == "2026-12-24"


# ---------------------------------------------------------------------------
# stale frames and shut days
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("market, now, last, kept", [
    # Mon 28 Dec, the ASX shut since Thursday: the 24th is the newest bar there
    # is, 4 days old, and is screened; a name last seen on the 23rd is not.
    ("asx", "2026-12-28T06:16Z", "2026-12-24", True),
    ("asx", "2026-12-28T06:16Z", "2026-12-23", False),
    ("asx", "2026-12-28T15:41Z", "2026-12-24", True),
    # Tuesday's session is over: Thursday's bar now misses a session
    ("asx", "2026-12-29T06:16Z", "2026-12-24", False),
    # an ordinary Monday: Friday's bar is 3 days old and fine, Thursday's is not
    ("asx", "2026-12-21T06:16Z", "2026-12-18", True),
    ("asx", "2026-12-21T06:16Z", "2026-12-17", False),
    # each exchange has its own shut days: New York traded on Mon 28 Dec
    ("nasdaq", "2026-12-28T21:46Z", "2026-12-24", False),
    ("nasdaq", "2026-12-28T07:41Z", "2026-12-24", True),
])
def test_only_a_bar_from_the_newest_finished_session_is_let_past_the_age_limit(
        clock, market, now, last, kept):
    clock(Z(now))
    got = R.screen_market(market, frames={"X": bars("retest", last, market)},
                          rows=[{"symbol": "X", "yf": "X"}], sectors={}, now=Z(now))
    assert (got is not None) is kept, f"{market} at {now}, last bar {last}"
    if kept:
        assert got["last_closed_bar"] == last and got["summary"]["stale_frames"] == 0


def test_over_the_christmas_close_the_list_is_thursdays_with_its_plain_age(clock):
    now = clock(Z("2026-12-28T06:16Z"))
    frames = {"NEW.AX": bars("retest", "2026-12-24"), "OLD.AX": bars("retest", "2026-12-10"),
              "LAG.AX": bars("coiled", "2026-12-23")}
    got = R.screen_market("asx", frames=frames, rows=[], sectors={}, now=now)
    assert [r["symbol"] for r in got["results"]] == ["NEW.AX"]
    assert got["results"][0]["data_age_days"] == 4 > config.BEST_BUYS_MAX_DATA_AGE_DAYS
    assert got["summary"]["stale_frames"] == 2 and got["summary"]["screened"] == 1
    assert got["last_closed_bar"] == "2026-12-24"


def test_a_stale_frame_is_skipped_and_never_listed_off_old_bars(clock):
    clock(NOW)
    limit = config.BEST_BUYS_MAX_DATA_AGE_DAYS
    day = lambda back: str(dt.date(2026, 12, 24) - dt.timedelta(days=back))   # noqa: E731
    # 17 Dec is 7 days back; within the limit is 21 Dec (3 days) and newer
    frames = {"FRESH": bars("retest"), "EDGE": bars("retest", day(limit)),
              "OLD": bars("retest", "2026-12-17")}
    got = R.screen_market("asx", frames=frames, rows=[], sectors={}, now=NOW)
    assert sorted(r["symbol"] for r in got["results"]) == ["EDGE", "FRESH"]
    assert {r["symbol"]: r["data_age_days"] for r in got["results"]} == {"EDGE": limit, "FRESH": 0}
    assert got["summary"]["stale_frames"] == 1
    assert got["last_closed_bar"] == "2026-12-24", "the newest bar screened, not the oldest"


@pytest.mark.parametrize("market", config.BEST_BUYS_MARKETS)
@pytest.mark.parametrize("day", ["2026-12-25", "2027-01-01", "2027-03-26"])
def test_newest_session_steps_back_over_shut_days_until_the_next_bar_is_final(market, day):
    d = dt.date.fromisoformat(day)
    assert no_session(market, d), "the case table moved: pick a day both exchanges are shut"
    last = back = d
    while no_session(market, last):
        last -= dt.timedelta(days=1)
    while no_session(market, back):
        back += dt.timedelta(days=1)
    _, hh, mm = config.BAR_FINAL[market]
    final = at(market, str(back), hh, mm)
    now = at(market, day, 0, 1)
    while now < final:
        assert R.newest_session(market, now) == last, now
        now += dt.timedelta(hours=3)
    assert R.newest_session(market, final - dt.timedelta(minutes=1)) == last
    assert R.newest_session(market, final) == back


# ---------------------------------------------------------------------------
# nothing to publish (exit 3) and a real failure (exit 1)
# ---------------------------------------------------------------------------

def test_no_frames_publishes_nothing(clock, capsys):
    clock(NOW)
    assert R.screen_market("asx", frames={}, rows=[], sectors={}, now=NOW) is None
    assert "keeping the existing file" in capsys.readouterr().out
    empty = {"X.AX": bars("retest").iloc[:0]}
    assert R.screen_market("asx", frames=empty, rows=[], sectors={}, now=NOW) is None


@pytest.mark.parametrize("frames", [
    {"OLD.AX": ("retest", "2026-12-01", {}), "OLDER.AX": ("coiled", "2026-11-20", {})},
    {"SHT.AX": ("retest", "2026-12-24", {"n": 60})},
    {"THN.AX": ("retest", "2026-12-24", {"vol": 1.0})},
], ids=["every frame too old", "every history too short", "every name too thin"])
def test_nothing_screenable_publishes_nothing(clock, capsys, frames):
    """Never an empty list over a good file: the last good files stand."""
    clock(NOW)
    built = {t: bars(kind, last, **kw) for t, (kind, last, kw) in frames.items()}
    assert R.screen_market("asx", frames=built, rows=[], sectors={}, now=NOW) is None
    assert "keeping the existing file" in capsys.readouterr().out


def test_a_market_with_nothing_on_either_list_today_still_publishes_its_empty_list(clock):
    """Screened and found none is an answer (and yesterday's names must go)."""
    clock(NOW)
    charts: dict = {}
    got = R.screen_market("asx", frames={"NOP.AX": bars("neither")}, rows=[], sectors={},
                          now=NOW, charts_out=charts)
    assert got is not None and got["results"] == []
    assert (got["summary"]["screened"], got["summary"]["coiled"], got["summary"]["retest"]) == (1, 0, 0)
    assert charts["rows"] == {} and charts["generated_at"] == got["generated_at"]


def test_every_name_failing_is_a_failure_not_an_empty_list(clock, monkeypatch):
    clock(NOW)
    monkeypatch.setattr(R.engine, "screen_frame",
                        lambda frame, market, timeframe: (_ for _ in ()).throw(ValueError("boom")))
    frames, rows = book()
    with pytest.raises(RuntimeError, match="every asx name failed"):
        R.screen_market("asx", frames=frames, rows=rows, sectors={}, now=NOW)


def test_one_name_failing_costs_only_that_name(clock, monkeypatch):
    clock(NOW)
    real = R.engine.screen_frame
    frames, rows = book()
    bad = frames["MID.AX"]

    def flaky(frame, market, timeframe):
        if frame["Close"].iloc[-1] == bad["Close"].iloc[-1] and frame["Volume"].iloc[-1] == 5e6 \
                and frame is not None and seen.setdefault("hit", 0) == 0:
            seen["hit"] = 1
            raise ZeroDivisionError("one bad name")
        return real(frame, market, timeframe)

    seen: dict = {}
    monkeypatch.setattr(R.engine, "screen_frame", flaky)
    got = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW)
    assert got["summary"]["errors"] == 1 and len(got["errors"]) == 1
    assert got["summary"]["screened"] == 10 and len(got["results"]) == 9


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    out = tmp_path / "public" / "data" / "best_buys"
    monkeypatch.setattr(R, "ROOT", tmp_path)
    monkeypatch.setattr(R, "OUT_DIR", out)
    return out


def _stub_screen(payload, charts):
    def screen(market, *, limit=0, charts_out=None, **kw):
        if isinstance(payload, BaseException):
            raise payload
        if charts_out is not None and charts is not None:
            charts_out.update(charts)
        return payload
    return screen


def _stub_load(monkeypatch, loaded="bars", seen=None):
    """main() downloads once, through `load`, before it screens anything: stood
    in for here, so a test of the exit codes never reaches for the network.
    `loaded=None` is a download that brought nothing fresh."""
    def load(market, limit=0, now=None):
        if seen is not None:
            seen.update(market=market, limit=limit)
        return None if loaded is None else {"rows": [], "frames": {"X.AX": loaded}, "now": NOW,
                                            "cache_stats": {}, "started": 0.0}
    monkeypatch.setattr(R, "load", load)


def test_the_exit_code_tells_published_from_nothing_to_publish_from_failed(
        screened, out_dir, monkeypatch, capsys):
    payload, charts, _, _ = screened
    _stub_load(monkeypatch, loaded=None)
    monkeypatch.setattr(R, "screen_market",
                        lambda *a, **k: pytest.fail("screened with nothing downloaded"))
    assert R.main(["--market", "asx"]) == 3
    assert not out_dir.exists(), "exit 3 writes nothing: the last good files stand"

    _stub_load(monkeypatch)
    monkeypatch.setattr(R, "screen_market", _stub_screen(None, None))
    assert R.main(["--market", "asx"]) == 3
    assert not out_dir.exists(), "exit 3 writes nothing: the last good files stand"

    monkeypatch.setattr(R, "screen_market", _stub_screen(RuntimeError("every name failed"), None))
    assert R.main(["--market", "asx"]) == 1
    assert not out_dir.exists()
    assert "::error::best buys: asx FAILED - RuntimeError: every name failed" in capsys.readouterr().out

    monkeypatch.setattr(R, "screen_market", _stub_screen(payload, charts))
    assert R.main(["--market", "asx"]) == 0
    assert sorted(p.name for p in out_dir.iterdir()) == ["asx.json", "asx_charts.json"]
    said = capsys.readouterr().out
    assert "5 still coiled, 5 broke and retesting" in said and said.isascii()


def test_a_failed_write_is_exit_1(screened, out_dir, monkeypatch):
    payload, charts, _, _ = screened
    _stub_load(monkeypatch)
    monkeypatch.setattr(R, "screen_market", _stub_screen(payload, charts))
    calls = []

    def second_write_fails(path, body, **kw):
        calls.append(pathlib.Path(path).name)
        if len(calls) == 2:
            raise OSError("disk full")
        return pathlib.Path(path)

    monkeypatch.setattr(R.output, "write_json", second_write_fails)
    assert R.main(["--market", "asx"]) == 1
    assert calls == ["asx.json", "asx_charts.json"], "the list first, then its charts"


@pytest.mark.parametrize("argv", [["--market", "asx", "--dry-run"],
                                  ["--market", "asx", "--limit", "5"],
                                  ["--market", "nasdaq", "--limit", "5", "--dry-run"]])
def test_a_dry_run_and_a_limited_run_write_nothing(screened, out_dir, monkeypatch, capsys, argv):
    """A slice of the list is never the market's list."""
    payload, charts, _, _ = screened
    seen = {}
    _stub_load(monkeypatch, seen=seen)
    monkeypatch.setattr(R, "screen_market", _stub_screen(payload, charts))
    monkeypatch.setattr(R.output, "write_json",
                        lambda *a, **k: pytest.fail("a dry or limited run published"))
    assert R.main(argv) == 0
    assert not out_dir.exists()
    assert "nothing written" in capsys.readouterr().out
    assert seen["market"] == argv[1] and seen["limit"] == (5 if "--limit" in argv else 0)


def test_the_cli_takes_the_two_markets_and_no_other():
    parser = R.build_parser()
    for market in config.BEST_BUYS_MARKETS:
        assert parser.parse_args(["--market", market]).market == market
    for other in ("crypto", "nyse", "all"):
        with pytest.raises(SystemExit):
            parser.parse_args(["--market", other])
    args = parser.parse_args([])
    assert (args.limit, args.dry_run) == (0, False)


# ---------------------------------------------------------------------------
# the two files
# ---------------------------------------------------------------------------

def test_publish_writes_exactly_the_two_files_through_output_write_json(
        screened, out_dir, monkeypatch):
    payload, charts, _, _ = screened
    real, calls = output.write_json, []

    def spy(path, body, **kw):
        calls.append((pathlib.Path(path), kw))
        return real(path, body, **kw)

    monkeypatch.setattr(R.output, "write_json", spy)
    written = R.publish("asx", payload, charts)
    assert written == [out_dir / "asx.json", out_dir / "asx_charts.json"]
    assert [c[0] for c in calls] == written
    assert calls[0][1] == {"newline": True}
    assert calls[1][1] == {"indent": None, "separators": (",", ":"), "newline": True}
    assert sorted(p.name for p in out_dir.iterdir()) == ["asx.json", "asx_charts.json"], \
        "no temp file left behind, nothing else written"
    assert R.out_path("nasdaq") == out_dir / "nasdaq.json"
    assert R.charts_path("nasdaq") == out_dir / "nasdaq_charts.json"

    text = (out_dir / "asx.json").read_text(encoding="utf-8")
    side = (out_dir / "asx_charts.json").read_text(encoding="utf-8")
    assert json.loads(text) == json.loads(output.dumps(payload))
    assert json.loads(side) == json.loads(output.dumps(charts))
    assert text.endswith("}\n") and "\n  " in text, "the list is readable in a diff"
    assert side.endswith("}\n") and side.count("\n") == 1 and ", " not in side and '": ' not in side
    for body in (text, side):
        assert not re.search(r"\bNaN\b|Infinity", body)
        assert "\r" not in body


def test_a_real_run_end_to_end_through_the_cli(clock, out_dir, monkeypatch, capsys):
    """main() with only the download and the frame cache stood in for."""
    clock(NOW)
    frames, rows = book()
    forming = at("asx", "2026-12-24", 12, 0)
    clock(forming)                                   # midday: the 24th is still forming
    handed = {}

    def fetch(market, tickers, period=None, interval="1d", **kw):
        handed.update(market=market, tickers=list(tickers), period=period, interval=interval)
        return dict(frames), {"refused": [], "rejected_venues": None}

    def merge(key, fresh, tickers, refused=(), rejected_venues=None):
        handed.update(key=key, fresh=dict(fresh), merge_tickers=list(tickers))
        return dict(fresh), {"fresh": len(fresh), "reused": 0}

    monkeypatch.setattr(R.suniverse, "load_universe", lambda market: list(rows))
    monkeypatch.setattr(R.sdata, "fetch", fetch)
    monkeypatch.setattr(R.sdata, "download", lambda *a, **k: pytest.fail("not the one fetch path"))
    monkeypatch.setattr(R.sdata, "merge_with_cache", merge)
    monkeypatch.setattr(R.sectorcache, "load_cache",
                        lambda: {"asx:AAA": {"sector": "Technology", "ts": "x"},
                                 "nasdaq:AAA": {"sector": "Energy"}})
    for writer in ("save_cache", "refresh", "main"):
        monkeypatch.setattr(R.sectorcache, writer,
                            lambda *a, **k: pytest.fail("the lens only READS the sector map"))

    assert R.main(["--market", "asx"]) == 0
    assert handed["market"] == "asx" and handed["interval"] == "1d"
    assert handed["period"] == config.BEST_BUYS_DATA_PERIOD
    assert handed["tickers"] == [r["yf"] for r in rows] == handed["merge_tickers"]
    assert handed["key"] == "best-buys-asx", "its own frame cache, never the scan's"
    assert all(str(f.index[-1].date()) == "2026-12-23" for f in handed["fresh"].values()), \
        "a forming bar was handed to the frame cache"

    doc = json.loads((out_dir / "asx.json").read_text(encoding="utf-8"))
    side = json.loads((out_dir / "asx_charts.json").read_text(encoding="utf-8"))
    assert doc["last_closed_bar"] == "2026-12-23" and doc["summary"]["universe"] == 13
    assert doc["summary"]["cache"] == {"fresh": 13, "reused": 0}
    assert doc["summary"]["downloaded"] == 13
    assert doc["generated_at"] == side["generated_at"] == forming.isoformat(timespec="seconds")
    by = {r["symbol"]: r for r in doc["results"]}
    if "AAA" in by:
        assert by["AAA"]["sector_key"] == "information technology", "this market's map entry"
    assert set(side["rows"]) == {r["yf"] for r in doc["results"]}
    said = capsys.readouterr().out
    assert said.isascii() and "wrote public/data/best_buys/asx.json" in said
    assert "wrote public/data/best_buys/asx_charts.json" in said


def test_a_limited_cli_run_screens_only_the_first_names_and_writes_nothing(
        clock, out_dir, monkeypatch):
    clock(NOW)
    frames, rows = book()
    asked = {}

    def fetch(market, tickers, **kw):
        asked["tickers"] = list(tickers)
        return {t: frames[t] for t in tickers}, {}

    monkeypatch.setattr(R.suniverse, "load_universe", lambda market: list(rows))
    monkeypatch.setattr(R.sdata, "fetch", fetch)
    monkeypatch.setattr(R.sdata, "merge_with_cache",
                        lambda key, fresh, tickers, **kw: (dict(fresh), {"fresh": len(fresh),
                                                                         "reused": 0}))
    assert R.main(["--market", "asx", "--limit", "3"]) == 0
    assert asked["tickers"] == [r["yf"] for r in rows[:3]]
    assert not out_dir.exists()


def test_a_blocked_download_is_exit_3_and_the_old_files_stand(clock, out_dir, monkeypatch):
    clock(NOW)
    out_dir.mkdir(parents=True)
    (out_dir / "asx.json").write_text("LAST GOOD", encoding="utf-8")
    monkeypatch.setattr(R.suniverse, "load_universe", lambda market: book()[1])
    monkeypatch.setattr(R.sdata, "fetch", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(R.sdata, "merge_with_cache", lambda key, fresh, tickers, **kw: ({}, {}))
    assert R.main(["--market", "asx"]) == 3
    assert (out_dir / "asx.json").read_text(encoding="utf-8") == "LAST GOOD"
    assert [p.name for p in out_dir.iterdir()] == ["asx.json"]


def _cached_run(monkeypatch, rows, came_down, saved):
    """main() with the download answering `came_down` and the frame cache
    holding `saved` (bars as of the close of the 24th, as a real one would):
    the merge hands back both and counts them the way data.merge_with_cache
    does (`fresh` = what this run downloaded, `reused` = what it did not)."""
    def merge(key, fresh, tickers, refused=(), rejected_venues=None):
        merged = dict(fresh)
        merged.update({t: f for t, f in saved.items() if t in tickers and t not in fresh})
        return merged, {"fresh": len(fresh), "reused": len(merged) - len(fresh),
                        "merged": len(merged)}

    monkeypatch.setattr(R.suniverse, "load_universe", lambda market: list(rows))
    monkeypatch.setattr(R.sdata, "fetch", lambda market, tickers, **kw: (
        {t: f for t, f in came_down.items() if t in tickers}, {}))
    monkeypatch.setattr(R.sdata, "merge_with_cache", merge)
    monkeypatch.setattr(R.sectorcache, "load_cache", lambda: {})


def test_saved_bars_alone_are_not_a_new_list(clock, out_dir, monkeypatch, capsys):
    """The download brought nothing, but the frame cache still holds every
    name. Screening those would publish yesterday's list under today's stamp:
    it is exit 3, nothing is written and the last good files stand."""
    clock(NOW)
    frames, rows = book()
    out_dir.mkdir(parents=True)
    (out_dir / "asx.json").write_text("LAST GOOD", encoding="utf-8")
    (out_dir / "asx_charts.json").write_text("LAST GOOD BARS", encoding="utf-8")
    _cached_run(monkeypatch, rows, came_down={}, saved=frames)

    charts: dict = {}
    assert R.screen_market("asx", charts_out=charts) is None
    assert charts == {}, "no sidecar is built for a list that is not published"
    said = capsys.readouterr().out
    assert "no fresh data for asx" in said and "keeping the existing file" in said
    assert said.isascii()

    monkeypatch.setattr(R.output, "write_json",
                        lambda *a, **k: pytest.fail("a run with no fresh bars published"))
    assert R.main(["--market", "asx"]) == 3
    assert (out_dir / "asx.json").read_text(encoding="utf-8") == "LAST GOOD"
    assert (out_dir / "asx_charts.json").read_text(encoding="utf-8") == "LAST GOOD BARS"
    assert sorted(p.name for p in out_dir.iterdir()) == ["asx.json", "asx_charts.json"]
    # the same saved frames ARE screenable: only the empty download stopped the run
    assert R.screen_market("asx", frames=frames, rows=rows, sectors={}, now=NOW) is not None


def test_a_download_that_came_back_only_as_forming_bars_is_no_fresh_data_either(
        clock, out_dir, monkeypatch):
    """Every frame the download returned is empty once its forming bar is
    dropped: nothing completed came down, so the cache alone is not a list."""
    clock(at("asx", "2026-12-24", 12, 0))
    frames, rows = book()
    one_bar = {t: f.iloc[-1:] for t, f in frames.items()}          # only today's, still forming
    _cached_run(monkeypatch, rows, came_down=one_bar,
                saved={t: f.iloc[:-1] for t, f in frames.items()})
    assert R.main(["--market", "asx"]) == 3
    assert not out_dir.exists()


def test_downloaded_counts_only_what_came_down_this_run(clock, out_dir, monkeypatch):
    """A partly blocked download: five names came down, the other eight are
    the frame cache's. The list is published (the saved bars are a day or two
    old at most, and the stale gate reads each frame), but `downloaded` is the
    five, so the page's "returned no daily prices" count is the truth."""
    clock(NOW)
    frames, rows = book()
    fresh_names = [r["yf"] for r in rows[:5]]
    _cached_run(monkeypatch, rows, came_down={t: frames[t] for t in fresh_names},
                saved={t: f for t, f in frames.items() if t not in fresh_names})

    assert R.main(["--market", "asx"]) == 0
    doc = json.loads((out_dir / "asx.json").read_text(encoding="utf-8"))
    s = doc["summary"]
    assert s["universe"] == 13
    assert s["downloaded"] == 5 < s["universe"], "saved frames were counted as downloaded"
    assert s["cache"] == {"fresh": 5, "reused": 8, "merged": 13}
    assert s["downloaded"] == s["cache"]["fresh"]
    assert s["downloaded"] + s["cache"]["reused"] == s["universe"]
    # the reused names are still screened and listed: the count moved, the list did not
    assert s["screened"] == 11 and (s["coiled"], s["retest"]) == (5, 5)
    whole = R.screen_market("asx", frames=frames, rows=rows, sectors={}, now=NOW)
    assert doc["results"] == json.loads(output.dumps(whole["results"]))
    side = json.loads((out_dir / "asx_charts.json").read_text(encoding="utf-8"))
    assert set(side["rows"]) == {r["yf"] for r in doc["results"]}


def test_frames_handed_in_count_as_downloaded(screened):
    """No download, no cache (a test, or a caller with its own bars): the
    count is the frames themselves and `cache` is empty."""
    s = screened[0]["summary"]
    assert s["cache"] == {} and s["downloaded"] == 13


def test_the_sector_map_is_only_ever_read(clock, monkeypatch):
    """data/sector_map.json is a SIGNAL path (the bot's sector cap reads it):
    the lens asks for one market's labels and never refreshes or saves it."""
    clock(NOW)
    reads = []
    monkeypatch.setattr(sectorcache, "load_cache",
                        lambda: reads.append(1) or {"asx:AAA": {"sector": "Energy"}})
    for writer in ("save_cache", "refresh", "main", "enrich_rows"):
        monkeypatch.setattr(sectorcache, writer,
                            lambda *a, **k: pytest.fail("the lens only READS the sector map"))
    frames, rows = book()
    before = json.dumps(rows, sort_keys=True)
    got = R.screen_market("asx", frames=frames, rows=rows, now=NOW)      # sectors not handed in
    assert reads == [1]
    assert {r["symbol"]: r["sector_key"] for r in got["results"]}["AAA"] == "energy"
    assert json.dumps(rows, sort_keys=True) == before, "the universe rows are not written into"
    # handed in: the file is not read at all
    R.screen_market("asx", frames=frames, rows=rows, sectors={}, now=NOW)
    assert reads == [1]


# ---------------------------------------------------------------------------
# the mini-chart sidecar
# ---------------------------------------------------------------------------

def test_the_sidecar_is_the_same_runs_and_holds_a_chart_for_every_row(screened):
    payload, charts, frames, _ = screened
    assert list(charts) == ["schema_version", "lens", "market", "timeframe", "generated_at", "bars",
                            "smas", "rows", "missing", "chart_errors", "chart_error_sample"]
    assert charts["timeframe"] == payload["timeframe"] == "1d"
    assert charts["generated_at"] == payload["generated_at"], "the page draws only when they match"
    assert (charts["schema_version"], charts["lens"], charts["market"]) == (1, "best_buys", "asx")
    assert charts["bars"] == config.BEST_BUYS_CHART_BARS
    assert charts["smas"] == [20, 50] == list(config.BEST_BUYS_CHART_SMAS)
    assert charts["missing"] == [] and charts["chart_errors"] == 0
    assert set(charts["rows"]) == {r["yf"] for r in payload["results"]}
    n = config.BEST_BUYS_CHART_BARS
    for row in payload["results"]:
        s = charts["rows"][row["yf"]]
        assert list(s) == ["end", "o", "h", "l", "c", "v", "ma"]
        assert s["end"] == row["last_bar"]
        assert [len(s[k]) for k in "ohlcv"] == [n] * 5 and [len(a) for a in s["ma"]] == [n, n]
        assert all(isinstance(x, int) and 0 <= x <= config.BEST_BUYS_CHART_VOL_SCALE for x in s["v"])
        assert max(s["v"]) == config.BEST_BUYS_CHART_VOL_SCALE
        assert s["c"][-1] == pytest.approx(row["price"], rel=1e-4)
        assert all(lo <= min(o, c) and max(o, c) <= hi
                   for o, hi, lo, c in zip(s["o"], s["h"], s["l"], s["c"]))


def test_a_chart_row_costs_under_4500_compact_bytes_and_carries_no_bad_token(screened):
    _, charts, _, _ = screened
    assert charts["rows"]
    for yf, s in charts["rows"].items():
        body = output.dumps(s, indent=None, separators=(",", ":"))
        assert len(body.encode()) < 4500, (yf, len(body))
    whole = output.dumps(charts, indent=None, separators=(",", ":"))
    assert not re.search(r"NaN|Infinity", whole)
    assert whole.isascii() and "\n" not in whole


def test_the_averages_are_worked_out_on_the_whole_frame_then_cut_to_the_window(screened):
    """A 50-day average begun inside the 90-bar window would open with 49
    blanks and draw a different line from the one the rule read."""
    _, charts, frames, _ = screened
    yf = next(iter(charts["rows"]))
    s, df = charts["rows"][yf], frames[yf]
    n = config.BEST_BUYS_CHART_BARS
    for arr, period in zip(s["ma"], config.BEST_BUYS_CHART_SMAS):
        assert None not in arr, f"the {period}-day average has warm-up blanks inside the window"
        assert arr == [T.sig(x) for x in sma(df["Close"], period).iloc[-n:]]
    assert s["ma"][1][0] == T.sig(df["Close"].iloc[-n - 49:-n + 1].mean())
    # a frame no longer than the window: the warm-up is null, never a guess
    short = T.series(df.iloc[-60:])
    assert len(short["c"]) == 60
    assert short["ma"][1][:49] == [None] * 49 and short["ma"][1][49] is not None
    assert short["ma"][0][:19] == [None] * 19 and short["ma"][0][19] is not None


def test_series_never_mutates_its_input_and_is_deterministic():
    df = bars("coiled")
    messy = df.iloc[::-1].copy()                       # unsorted on the way in
    before = messy.copy(deep=True)
    first = T.series(messy)
    pd.testing.assert_frame_equal(messy, before)
    assert T.series(messy) == first == T.series(df)
    assert first["end"] == "2026-12-24"


def test_chart_prices_keep_significant_figures_and_bad_values_become_null():
    assert T.sig(0.000123456) == 0.00012346, "fixed decimals would zero a sub-cent price"
    assert T.sig(123456.789) == 123460.0
    assert T.sig(-0.0) == 0.0 and str(T.sig(-0.0)) == "0.0"
    for bad in (float("nan"), float("inf"), -float("inf"), None, "x"):
        assert T.sig(bad) is None
    df = bars("retest")
    df.iloc[-3, df.columns.get_loc("High")] = np.nan
    df.iloc[-4, df.columns.get_loc("Volume")] = np.nan
    df.iloc[-5, df.columns.get_loc("Volume")] = np.inf
    s = T.series(df)
    body = output.dumps(s, indent=None, separators=(",", ":"))
    assert not re.search(r"NaN|Infinity", body)
    assert s["h"][-3] == s["c"][-3] and s["v"][-4] == 0
    quiet = T.series(bars("retest", vol=0.0))
    assert set(quiet["v"]) == {0}, "no volume at all is a flat strip, not a division by zero"


@pytest.mark.parametrize("bad", [None, pd.DataFrame(), bars("retest").iloc[:1],
                                 bars("retest").drop(columns=["Close"])])
def test_series_refuses_a_frame_it_cannot_draw(bad):
    with pytest.raises(Exception):
        T.series(bad)


def test_one_bad_chart_costs_its_own_chart_and_never_the_list():
    good = bars("retest")
    heard = []
    rows, missing = T.build([{"yf": "B.AX"}, {"yf": "A.AX"}, {"yf": "GONE.AX"}],
                            {"A.AX": good, "B.AX": good.iloc[:1]},
                            on_error=lambda yf, exc: heard.append((yf, type(exc).__name__)))
    assert list(rows) == ["A.AX"] and missing == ["B.AX", "GONE.AX"]
    assert heard == [("B.AX", "ValueError"), ("GONE.AX", "KeyError")]
    assert T.build([{"yf": "B.AX"}], {})[1] == ["B.AX"], "no listener is fine"
    body = T.payload("asx", "2026-12-24T06:00:00+00:00", rows, ["Z", "B"])
    assert list(body) == ["schema_version", "lens", "market", "timeframe", "generated_at", "bars",
                          "smas", "rows", "missing"]
    assert body["timeframe"] == "1d"
    assert body["missing"] == ["B", "Z"] and body["schema_version"] == T.SCHEMA_VERSION == 1


def test_a_chart_that_cannot_be_built_is_counted_in_the_sidecar_and_the_list_is_whole(
        clock, monkeypatch):
    clock(NOW)
    frames, rows = book()
    real = T.series
    monkeypatch.setattr(T, "series",
                        lambda done, timeframe: (_ for _ in ()).throw(ValueError("no chart"))
                        if done["Volume"].iloc[0] == 6e6 else real(done, timeframe))
    frames["MID.AX"] = frames["MID.AX"].assign(Volume=6e6)
    charts: dict = {}
    got = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW,
                          charts_out=charts)
    assert "MID" in [r["symbol"] for r in got["results"]] and len(got["results"]) == 10
    assert charts["missing"] == ["MID.AX"] and charts["chart_errors"] == 1
    assert "MID.AX" not in charts["rows"] and len(charts["rows"]) == 9
    assert got["summary"]["errors"] == 0 and got["errors"] == [], "a chart is not a list error"


def test_the_list_is_the_same_with_and_without_the_sidecar(clock):
    """Building the charts is display only: it cannot move a row."""
    clock(NOW)
    frames, rows = book()
    keep = {t: f.copy(deep=True) for t, f in frames.items()}
    plain = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW)
    charts: dict = {}
    with_charts = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS),
                                  now=NOW, charts_out=charts)
    assert charts["rows"]
    for doc in (plain, with_charts):
        doc["summary"].pop("elapsed_s")
    assert output.dumps(plain) == output.dumps(with_charts)
    for t, f in frames.items():
        pd.testing.assert_frame_equal(f, keep[t])      # and the frames are as they came


def test_two_runs_on_the_same_bars_publish_the_same_bytes(clock):
    clock(NOW)
    docs = []
    for _ in range(2):
        frames, rows = book()
        charts: dict = {}
        doc = R.screen_market("asx", frames=frames, rows=rows, sectors=dict(SECTORS), now=NOW,
                              charts_out=charts)
        doc["summary"].pop("elapsed_s")
        docs.append(output.dumps(doc) + output.dumps(charts))
    assert docs[0] == docs[1]


def test_nasdaq_is_screened_on_its_own_floor_and_clock(clock):
    now = clock(at("nasdaq", "2026-12-23", 17, 0))
    frames, rows = book("nasdaq", "2026-12-23")
    # US$3M a day: the ASX-sized volume on a US$16 share clears it; a tenth does not
    frames["CAB"] = frames["CAB"].assign(Volume=100_000.0)
    got = R.screen_market("nasdaq", frames=frames, rows=rows, sectors={}, now=now)
    assert got["market"] == "nasdaq" and got["last_closed_bar"] == "2026-12-23"
    assert "CAB" not in [r["symbol"] for r in got["results"]]
    # THN, CAB at a tenth, and CAAB (A$600k a day is an ASX-sized name)
    assert got["summary"]["skipped_by_reason"]["turnover under the floor"] == 3
    asx_now = clock(NOW)
    same = R.screen_market("asx", frames={"CAB.AX": bars("retest", vol=100_000.0)}, rows=[],
                           sectors={}, now=asx_now)
    assert [r["symbol"] for r in same["results"]] == ["CAB.AX"], "A$1.6M a day is liquid on the ASX"
