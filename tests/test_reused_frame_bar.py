"""A reused cached frame's last bar is judged at the frame's OWN fetch time
(owner, 24 Dec 2026, his number 9).

The frame cache back-fills a name the download dropped with the frame it last
fetched, which still ends on the bar it was fetched with. The scan used to
judge that bar by its own clock, so after the bell the ASX closing scan read an
earlier intraday price as the day's close. It now judges the bar at the
frame's original `fetched_at` (data.judged_at, scan._completed). No network.
"""
import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config, data, scan

SYD = ZoneInfo("Australia/Sydney")
UTC = dt.timezone.utc
# Wed 9 Dec 2026, an ordinary ASX session (close 16:00 Sydney).
DAY = dt.date(2026, 12, 9)
AFTER_BELL = dt.datetime(2026, 12, 9, 16, 41, tzinfo=SYD)
MIDDAY = dt.datetime(2026, 12, 9, 13, 10, tzinfo=SYD)


def _frame(last_day=DAY, n=5):
    idx = pd.bdate_range(end=pd.Timestamp(last_day), periods=n)
    return pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0,
                         "Close": [float(i + 1) for i in range(n)],
                         "Volume": 1000.0}, index=idx)


def _reused(fetched_at, last_day=DAY, n=5):
    df = _frame(last_day, n)
    if fetched_at is not None:
        df.attrs[data.FETCHED_AT] = (
            fetched_at if isinstance(fetched_at, str)
            else fetched_at.astimezone(UTC).isoformat(timespec="seconds"))
    return data._as_reused(df)


# --- data.judged_at ---------------------------------------------------------

def test_a_fresh_frame_is_judged_now_whatever_its_stamp():
    df = _frame()
    df.attrs[data.FETCHED_AT] = MIDDAY.astimezone(UTC).isoformat()
    assert data.judged_at(df, AFTER_BELL) == AFTER_BELL
    assert data.judged_at(_frame(), AFTER_BELL) == AFTER_BELL


def test_a_reused_frame_is_judged_at_its_original_fetch_on_the_markets_clock():
    at = data.judged_at(_reused(MIDDAY), AFTER_BELL)
    assert at == MIDDAY
    assert at.tzinfo is SYD and (at.hour, at.minute) == (13, 10)


def test_a_stamp_with_no_zone_is_utc():
    naive = MIDDAY.astimezone(UTC).replace(tzinfo=None).isoformat()
    assert data.judged_at(_reused(naive), AFTER_BELL) == MIDDAY


def test_a_stamp_from_the_future_is_judged_now():
    later = AFTER_BELL + dt.timedelta(hours=3)
    assert data.judged_at(_reused(later), AFTER_BELL) == AFTER_BELL


@pytest.mark.parametrize("stamp", [None, "not a time", ""])
def test_a_reused_frame_with_no_readable_stamp_has_no_moment(stamp):
    assert data.judged_at(_reused(stamp), AFTER_BELL) is None


# --- scan._completed --------------------------------------------------------

def test_a_fresh_frame_after_the_bell_keeps_todays_bar():
    """Unchanged: a frame downloaded by this scan is judged by this scan's clock."""
    assert len(scan._completed("asx", _frame(), AFTER_BELL)) == 5
    assert len(scan._completed("asx", _frame(), MIDDAY)) == 4


def test_a_frame_reused_after_the_bell_loses_the_intraday_bar_it_was_fetched_with():
    """THE BUG: fetched 13:10, reused 16:41. Its last close is a 13:10 price."""
    out = scan._completed("asx", _reused(MIDDAY), AFTER_BELL)
    assert len(out) == 4
    assert out.index[-1].date() == dt.date(2026, 12, 8)
    assert float(out["Close"].iloc[-1]) == 4.0


def test_a_forming_bar_reused_on_a_later_day_is_still_a_forming_bar():
    """Fetched Wed 13:10, reused Thu morning: "a prior day's bar" by Thursday's
    clock, but still Wednesday's 13:10 price."""
    thu = dt.datetime(2026, 12, 10, 11, 10, tzinfo=SYD)
    assert len(scan._completed("asx", _reused(MIDDAY), thu)) == 4


def test_a_frame_fetched_after_the_close_and_reused_later_keeps_its_bar():
    """Its last bar was complete at the fetch, by the rule a fresh frame gets."""
    fetched = dt.datetime(2026, 12, 9, 16, 41, tzinfo=SYD)
    thu = dt.datetime(2026, 12, 10, 11, 10, tzinfo=SYD)
    assert len(scan._completed("asx", _reused(fetched), thu)) == 5
    # the boundary is the fresh frame's own: complete AT the session close
    at_bell = dt.datetime(2026, 12, 9, 16, 0, tzinfo=SYD)
    assert len(scan._completed("asx", _reused(at_bell), thu)) == 5
    before = dt.datetime(2026, 12, 9, 15, 59, tzinfo=SYD)
    assert len(scan._completed("asx", _reused(before), thu)) == 4


def test_a_reused_frame_ending_on_an_earlier_day_keeps_its_bar():
    """Fetched Wed 13:10 for a name that last traded Tue: Tue's bar was final."""
    df = _reused(MIDDAY, last_day=dt.date(2026, 12, 8))
    assert len(scan._completed("asx", df, AFTER_BELL)) == 5


@pytest.mark.parametrize("stamp", [None, "not a time"])
def test_a_reused_frame_of_unknown_age_is_treated_as_forming(stamp):
    """The safer answer, as mark_age_h reads unknown as never fresh."""
    assert len(scan._completed("asx", _reused(stamp), AFTER_BELL)) == 4
    df = _reused(stamp, last_day=dt.date(2026, 12, 8))
    assert len(scan._completed("asx", df, AFTER_BELL)) == 4


def test_crypto_reused_frame_is_judged_on_the_utc_day_of_its_fetch():
    """Crypto's bar forms all its UTC day: fetched 9 Dec 22:00 UTC, reused
    10 Dec 01:00 UTC, the 9 Dec bar is a 22:00 price, not the day's close."""
    fetched = dt.datetime(2026, 12, 9, 22, 0, tzinfo=UTC)
    now = dt.datetime(2026, 12, 10, 1, 0, tzinfo=UTC)
    idx = pd.date_range(end=pd.Timestamp(DAY), periods=5)
    df = _frame().set_axis(idx)
    assert len(scan._completed("crypto", df, now)) == 5          # fresh: 9 Dec is closed
    df.attrs[data.FETCHED_AT] = fetched.isoformat()
    assert len(scan._completed("crypto", data._as_reused(df), now)) == 4


def test_the_switch_off_drops_nothing(monkeypatch):
    monkeypatch.setattr(config, "VIVEK_DROP_FORMING_BAR", False)
    assert len(scan._completed("asx", _reused(MIDDAY), AFTER_BELL)) == 5
    assert len(scan._completed("asx", _reused(None), AFTER_BELL)) == 5


# --- the scan itself --------------------------------------------------------

def test_the_scan_grades_a_reused_frame_without_its_intraday_bar(monkeypatch):
    """scan_vivek_market hands evaluate() the bars _completed leaves, and the
    prices file's mark is unchanged (it is a mark with an age, not a close)."""
    from scanner import vivek

    class _Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return AFTER_BELL.astimezone(tz) if tz else AFTER_BELL.replace(tzinfo=None)

    class _Dt:
        datetime = _Clock
        date, timedelta, timezone = dt.date, dt.timedelta, dt.timezone

    monkeypatch.setattr(scan, "dt", _Dt)
    seen = {}

    def fake_evaluate(df, **kw):
        seen[len(seen)] = (len(df), df.index[-1].date())
        return None

    monkeypatch.setattr(vivek, "evaluate", fake_evaluate)
    uni = [{"yf": "AAA.AX", "symbol": "AAA", "name": "A"},
           {"yf": "BBB.AX", "symbol": "BBB", "name": "B"}]
    out = scan.scan_vivek_market(
        "asx", universe=uni, progress=False,
        frames={"AAA.AX": _reused(MIDDAY), "BBB.AX": _frame()}, from_cache=1)
    assert seen[0] == (4, dt.date(2026, 12, 8))      # reused: the 13:10 bar is gone
    assert seen[1] == (5, DAY)                       # fresh after the bell: kept
    assert out["prices"]["AAA"] == 5.0               # the mark is not touched
