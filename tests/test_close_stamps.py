"""Phase 3 (2026-12-22) -- the close-side stamps and the fail-open count.
REPORT ONLY: nothing here may change which trades are taken, how they are
managed or what the book saves beside the new keys.

  On EVERY new close (the one close writer, vivek_journal._close_remaining):
    closed_at      the UTC instant the close was booked, in opened_at's format
  On a close run_market books itself, off the frame the exit price came from:
    stop_bar       {date, open, low} of the exit day's bar, on a stop or trail
                   exit (findings #20, #26)
    resting_stop   {hit, px, r} on a row that never reached TP1: what an order
                   resting at the original stop would have got
  In bot_rules.json, per market, from the last in-session run:
    fail_open      how many fills were taken past a gate that could not be
                   answered (finding #121). Counting only: no gate moved.

The names and shapes are a contract with the decision pack and the journal,
so each is pinned exactly. A stamp that cannot be read off the frame without
a guess is left off, never estimated.
"""
from __future__ import annotations

import datetime as dt
import inspect
import json
import re
import types

import pandas as pd
import pytest

from scanner import config, run, sectorcache
from scanner import vivek_journal as vj
from scanner.broker import kill_switch, mark_sanity, vivek_bot, vivek_guard
from scanner.broker import vivek_run as vr
from tests.test_vivek_run import (_aest, _enable, _fake_yf, _frame, _held, _mfile, _ny, _row,
                                  _write_market_book)

pytestmark = pytest.mark.risk

CLOSE_KEYS = ("closed_at", "stop_bar", "resting_stop")
BAR_KEYS = ("stop_bar", "resting_stop")
UNI = [{"symbol": "BHP", "yf": "BHP.AX"}]
NULLS = {"hit": None, "px": None, "r": None}
STAMP_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")


@pytest.fixture(autouse=True)
def _fixture_frames_end_on_fixed_days(monkeypatch):
    """Frames here end on the day each test names, so the no-bar-today rule
    (owner, 2026-12-22) is held by its own tests in test_shut_days.py."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    # hc4-4 (2026-12-24): the same goes for the two own-bar rules, which ask
    # each name for a bar dated today. Held by tests/test_hc44_rules.py.
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_NEEDS_OWN_BAR", False)
    monkeypatch.setattr(config, "VIVEK_BOT_SALE_NEEDS_OWN_BAR", False)


def _daily(rows: dict) -> pd.DataFrame:
    """A daily frame from {iso_date: (open, low, close)}."""
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in rows])
    o, lo, c = ([float(v[k]) for v in rows.values()] for k in range(3))
    return pd.DataFrame({"Open": o, "High": [max(a, b) for a, b in zip(o, c)], "Low": lo,
                         "Close": c, "Volume": 1e6}, index=idx)


def _saved(tmp_path, market="asx"):
    return json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))


def _manage(tmp_path, monkeypatch, rows, frame, when, seed=True):
    """One run with nothing to buy: it only manages the book."""
    if seed:
        tmp_path.mkdir(parents=True, exist_ok=True)
        _enable(monkeypatch, tmp_path)
        _write_market_book(tmp_path, "asx", open_=rows)
    return vr.run_market("asx", [], {"BHP.AX": frame}, UNI, now=when)


# The held row everywhere: entry 100, stop 96 (1R = 4), filled Mon 1 Jan 2024.
# A quiet fill day, a quiet Tuesday, then Wednesday trades down through the
# stop and the 11:00 run sees 95.5.
QUIET = {"2023-12-29": (100.0, 99.5, 100.0), "2024-01-01": (100.0, 99.0, 100.0),
         "2024-01-02": (100.0, 97.0, 99.0)}
STOPPED = {**QUIET, "2024-01-03": (97.5, 95.0, 95.5)}
WED = _aest(2024, 1, 3, 11, 0)
PROVEN = {"date": "2024-01-01", "open": 100.0}      # a fill_bar the QUIET frame reproduces


def _closed_long(**kw):
    """A long the run has just closed without ever reaching TP1."""
    pos = _held("BHP")
    pos.update(status="closed", exit_date="2024-01-03", exit_reason="stop")
    pos.update(kw)
    return pos


# ── 1 · closed_at, by the one close writer ───────────────────────────────────

class _FrozenNow(dt.datetime):
    AT = dt.datetime(2026, 12, 22, 3, 4, 5, 987654, tzinfo=dt.timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.AT.astimezone(tz) if tz else cls.AT.replace(tzinfo=None)


@pytest.fixture
def frozen_clock(monkeypatch):
    """vivek_journal's own `dt`, with now() pinned (the module is left alone)."""
    names = {k: getattr(dt, k) for k in dir(dt) if not k.startswith("__")}
    names["datetime"] = _FrozenNow
    monkeypatch.setattr(vj, "dt", types.SimpleNamespace(**names))
    return "2026-12-22T03:04:05+00:00"


def _by_stop(pos):
    vj._mark(pos, 95.0, "2024-01-03", None)


def _by_trail(pos):
    pos.update(tp1_hit=True, stop=100.0, booked_pct=0.25)
    vj._mark(pos, 99.0, "2024-01-03", None)


def _by_time(pos):
    vr._close_time_stop(pos, 101.0, "2024-01-30", None)


def _by_hand(pos):
    vj._close_remaining(pos, 101.0, "2024-01-03", "manual", vj.costs_for("asx"))


@pytest.mark.parametrize("close,reason", [(_by_stop, "stop"), (_by_trail, "trail"),
                                          (_by_time, "time"), (_by_hand, "manual")])
def test_every_close_path_records_when_it_was_booked(frozen_clock, close, reason):
    pos = _held("BHP")
    close(pos)
    assert (pos["status"], pos["exit_reason"]) == ("closed", reason)
    assert pos["closed_at"] == frozen_clock
    # the market's day stays what the caller passed: closed_at is beside it
    assert pos["exit_date"] in ("2024-01-03", "2024-01-30")


def test_closed_at_is_written_exactly_as_opened_at_is(frozen_clock):
    """One clock, one format: whole seconds, UTC, with the +00:00 offset."""
    row = {"symbol": "BHP", "name": "BHP", "sector": "", "grade": "A+", "dir": "LONG",
           "entry_types": ["break"]}
    plan = {"stop": 96.0, "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "armed": True,
            "scale": config.VIVEK_TP_SCALE_LONG, "entry_trigger": "break"}
    pos = vj._snapshot(row, "1D", plan, "asx", 100.0, "2024-01-01")
    vj._close_remaining(pos, 99.0, "2024-01-03", "manual", None)
    assert pos["closed_at"] == pos["opened_at"] == frozen_clock
    assert STAMP_FORMAT.match(pos["closed_at"])


def test_an_open_row_has_no_closed_at():
    pos = _held("BHP")
    vj._mark(pos, 101.0, "2024-01-03", None)             # marked, still open
    assert pos["status"] == "open" and "closed_at" not in pos


def test_there_is_one_writer_of_closed_at():
    """The close writer, and nothing else in the journal or the runner."""
    assign = re.compile(r"""\[\s*["']closed_at["']\s*\]\s*=|setdefault\(\s*["']closed_at["']""")
    assert len(assign.findall(inspect.getsource(vj._close_remaining))) == 1
    assert len(assign.findall(inspect.getsource(vj))) == 1
    assert not assign.findall(inspect.getsource(vr))
    assert "closed_at" not in vj._OPEN_ONLY_FIELDS       # it survives the close


def test_a_real_run_stamps_the_wall_clock_and_a_hand_close_does_too(tmp_path, monkeypatch):
    before = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    bk = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(STOPPED), WED)
    (row,) = bk["closed"]
    (disk,) = _saved(tmp_path)["closed"]
    after = dt.datetime.now(dt.timezone.utc)
    for got in (row, disk):
        assert STAMP_FORMAT.match(got["closed_at"])
        assert before <= dt.datetime.fromisoformat(got["closed_at"]) <= after
    assert disk["closed_at"] == row["closed_at"] and disk["exit_date"] == "2024-01-03"
    # the emergency close path: the same stamp, and no bar stamp (it holds no frame)
    _write_market_book(tmp_path, "asx", open_=[_held("BHP")])
    hand = vr.close_bot_position("BHP", "asx", 99.0, day="2024-01-03")
    assert STAMP_FORMAT.match(hand["closed_at"]) and not any(k in hand for k in BAR_KEYS)
    assert _saved(tmp_path)["closed"][0]["closed_at"] == hand["closed_at"]


def test_a_row_closed_before_the_stamps_is_never_touched(tmp_path, monkeypatch):
    """A close booked before 22 Dec has no closed_at, and no later run gives it
    one -- nor does a later run move the stamps on a row this code closed."""
    old = _held("OLD", status="closed", exit_date="2023-12-20", exit_price=95.0,
                exit_reason="stop", realized_r=-1.25, booked_pct=1.0, hold_days=3)
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_held("BHP")], closed=[old])
    bk = vr.run_market("asx", [], {"BHP.AX": _daily(STOPPED)}, UNI, now=WED)
    kept, new = bk["closed"]
    assert json.dumps(kept) == json.dumps(old) and not any(k in kept for k in CLOSE_KEYS)
    assert all(k in new for k in CLOSE_KEYS)
    first = json.dumps(new)
    later = {**STOPPED, "2024-01-04": (90.0, 80.0, 85.0)}
    bk = vr.run_market("asx", [], {"BHP.AX": _daily(later)}, UNI, now=_aest(2024, 1, 4, 11, 0))
    assert [json.dumps(r) for r in bk["closed"]] == [json.dumps(old), first]
    assert [json.dumps(r) for r in _saved(tmp_path)["closed"]] == [json.dumps(old), first]


# ── 2 · stop_bar ─────────────────────────────────────────────────────────────

def test_a_stop_out_names_the_bar_its_exit_price_sits_in(tmp_path, monkeypatch):
    bk = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(STOPPED), WED)
    (row,) = bk["closed"]
    assert (row["exit_reason"], row["exit_price"], row["stop_slip_r"]) == ("stop", 95.5, 0.125)
    assert row["stop_bar"] == {"date": "2024-01-03", "open": 97.5, "low": 95.0}
    assert list(row["stop_bar"]) == ["date", "open", "low"]
    assert _saved(tmp_path)["closed"][0]["stop_bar"] == row["stop_bar"]


def _trailing(**kw):
    """Past TP1: a quarter booked at 106 and the stop at break-even."""
    return _held("BHP", tp1_hit=True, stop=100.0, booked_pct=0.25,
                 exits=[{"reason": "tp1", "price": 106.0, "pct": 0.25, "date": "2024-01-02"}],
                 realized_r=0.375, gross_r=0.375, last_mark=104.0, **kw)


def test_a_trail_exit_gets_the_bar_and_no_resting_stop(tmp_path, monkeypatch):
    frame = _daily({**QUIET, "2024-01-03": (101.0, 98.5, 99.0)})
    (row,) = _manage(tmp_path, monkeypatch, [_trailing()], frame, WED)["closed"]
    assert row["exit_reason"] == "trail"
    assert row["stop_bar"] == {"date": "2024-01-03", "open": 101.0, "low": 98.5}
    assert "resting_stop" not in row          # its stop had moved: nothing "original" rested


def test_the_exits_that_are_not_a_stop_or_a_trail_get_no_stop_bar(tmp_path, monkeypatch):
    assert vr._STOP_BAR_EXITS == ("stop", "trail")
    assert set(vr._STOP_BAR_EXITS) < set(config.VIVEK_BOT_RULES_EXITS)
    # the 10% runner's stop after TP3
    runner = dict(_trailing(), tp2_hit=True, tp3_hit=True, booked_pct=0.9)
    frame = _daily({**QUIET, "2024-01-03": (101.0, 98.5, 99.0)})
    (row,) = _manage(tmp_path / "t", monkeypatch, [runner], frame, WED)["closed"]
    assert row["exit_reason"] == "target" and not any(k in row for k in BAR_KEYS)
    # the 28-day time stop
    month = {f"2024-01-{d:02d}": (100.0, 99.0, 101.0) for d in range(1, 31)}
    (row,) = _manage(tmp_path / "s", monkeypatch, [_held("BHP")], _daily(month),
                     _aest(2024, 1, 30, 11, 0))["closed"]
    assert row["exit_reason"] == "time" and "stop_bar" not in row
    assert row["resting_stop"] == NULLS       # 28 quiet bars were read


def test_a_frame_that_ends_before_the_exit_day_names_no_bar(tmp_path, monkeypatch):
    """The name printed nothing on the exit day: the price the stop filled at
    is a past session's close, and that session's bar is not the exit's."""
    stale = {**QUIET, "2024-01-02": (97.5, 95.0, 95.5)}
    (row,) = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(stale), WED)["closed"]
    assert (row["exit_reason"], row["exit_date"]) == ("stop", "2024-01-03")
    assert "stop_bar" not in row
    # ...and with no fill_bar to prove the prices, that past bar proves no touch
    assert "resting_stop" not in row and "closed_at" in row


@pytest.mark.parametrize("spoil", ["nan_low", "zero_low", "nan_open", "no_low_column"])
def test_a_stop_bar_is_whole_or_absent(tmp_path, monkeypatch, spoil):
    frame = _daily(STOPPED)
    if spoil == "no_low_column":
        frame = frame.drop(columns=["Low"])
    else:
        col = "Open" if spoil == "nan_open" else "Low"
        frame.iloc[-1, frame.columns.get_loc(col)] = 0.0 if spoil == "zero_low" else float("nan")
    (row,) = _manage(tmp_path, monkeypatch, [_held("BHP")], frame, WED)["closed"]
    assert row["exit_reason"] == "stop" and row["exit_price"] == 95.5      # the close stands
    assert not any(k in row for k in BAR_KEYS)
    assert vr.verify_books(head=False) == []


@pytest.mark.parametrize("change,why", [
    ({"status": "open"}, "not closed"),
    ({"direction": "short"}, "a short's stop is tested on the HIGH"),
    ({"direction": None}, "no readable side"),
    ({"exit_reason": "time"}, "not a stop fill"),
    ({"exit_reason": "manual"}, "a hand close"),
    ({"stop_bar": {"date": "2024-01-03", "open": 1.0, "low": 1.0}}, "already stamped"),
])
def test_the_stop_bar_stamp_leaves_these_rows_alone(change, why):
    pos = _closed_long(**change)
    before = json.dumps(pos, sort_keys=True)
    vr._stamp_stop_bar(pos, _daily(STOPPED))
    assert json.dumps(pos, sort_keys=True) == before, why


def test_the_bar_stamps_read_only_a_frame_with_bars():
    for frame in (None, _daily(STOPPED).iloc[:0]):
        pos = _closed_long()
        vr._stamp_stop_bar(pos, frame)
        vr._stamp_resting_stop(pos, frame)
        assert not any(k in pos for k in BAR_KEYS)


# ── 3 · resting_stop: the bars it reads ──────────────────────────────────────

def _rest(frame_rows, **kw):
    return vr._resting_stop(_closed_long(**kw), _daily(frame_rows))


def test_the_first_bar_to_trade_at_the_stop_fills_a_resting_order_there():
    got = _rest(STOPPED, fill_bar=PROVEN)
    assert got == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}
    assert list(got) == ["hit", "px", "r"]


def test_a_bar_that_opens_under_the_stop_fills_at_its_open():
    gapped = {**QUIET, "2024-01-03": (95.0, 94.0, 94.5)}
    assert _rest(gapped, fill_bar=PROVEN) == {"hit": "2024-01-03", "px": 95.0, "r": -1.25}
    # opening exactly AT the stop is a fill at the stop either way
    at = {**QUIET, "2024-01-03": (96.0, 94.0, 94.5)}
    assert _rest(at, fill_bar=PROVEN) == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}


def test_a_low_exactly_at_the_stop_is_a_touch_and_a_tick_above_is_not():
    touch = {**QUIET, "2024-01-02": (100.0, 96.0, 99.0), "2024-01-03": (99.0, 98.0, 99.0)}
    assert _rest(touch, fill_bar=PROVEN) == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    miss = {**QUIET, "2024-01-02": (100.0, 96.01, 99.0), "2024-01-03": (99.0, 98.0, 99.0)}
    assert _rest(miss, fill_bar=PROVEN) == NULLS


def test_the_stop_is_compared_at_the_precision_the_book_stores():
    """0.3 - 0.1 in floats is 0.19999999999999998, a hair UNDER the stop the
    book holds (0.2): a low AT the stop would read as a miss. A resting order
    there is filled."""
    assert 0.3 - 0.1 < 0.2
    rows = {"2024-01-01": (0.3, 0.29, 0.3), "2024-01-02": (0.25, 0.2, 0.22)}
    got = _rest(rows, entry=0.3, risk=0.1, stop=0.2, fill_bar={"date": "2024-01-01", "open": 0.3})
    assert got == {"hit": "2024-01-02", "px": 0.2, "r": -1.0}


def test_the_earliest_touch_wins_and_what_came_after_is_not_read():
    """A scan-lag case: Tuesday traded through the stop and came back before
    the next scan; the book stopped out a day later and lower."""
    rows = {**QUIET, "2024-01-02": (100.0, 95.9, 99.0), "2024-01-03": (94.0, 93.0, 93.5)}
    assert _rest(rows, fill_bar=PROVEN) == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    frame = _daily(rows)
    frame.iloc[-1, frame.columns.get_loc("Low")] = float("nan")       # after the touch
    assert vr._resting_stop(_closed_long(fill_bar=PROVEN), frame)["hit"] == "2024-01-02"


def test_the_fill_bar_itself_is_never_read():
    """Its low may be from before the fill. STRICTLY after it."""
    rows = {"2023-12-29": (100.0, 99.5, 100.0), "2024-01-01": (100.0, 90.0, 100.0),
            "2024-01-02": (100.0, 97.0, 99.0), "2024-01-03": (99.0, 98.0, 99.0)}
    assert _rest(rows, fill_bar=PROVEN) == NULLS
    # ...and with no fill_bar stamp the row's entry_date is that bar
    assert _rest(rows) == NULLS


def test_bars_were_read_and_none_reached_it_is_three_nulls():
    rows = {**QUIET, "2024-01-03": (99.0, 96.5, 99.0)}
    assert _rest(rows, fill_bar=PROVEN) == NULLS


def test_a_bar_whose_low_is_wrong_still_counts_its_open():
    """A vendor bar with the low above its own open: the open is a trade."""
    rows = {**QUIET, "2024-01-03": (95.5, 97.0, 95.5)}
    assert _rest(rows, fill_bar=PROVEN) == {"hit": "2024-01-03", "px": 95.5, "r": -1.125}


def test_a_stopped_row_never_says_no_bar_reached_the_stop(tmp_path, monkeypatch):
    """A vendor bar whose Low missed the last trade (97.5 open, 96.4 low, 95.5
    last): the book stops out at 95.5, so the bar DID reach 96. The close is a
    trade like the open, in both stamps, on the exit day and before it."""
    missed = {**QUIET, "2024-01-03": (97.5, 96.4, 95.5)}
    (row,) = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(missed), WED)["closed"]
    assert (row["exit_reason"], row["exit_price"]) == ("stop", 95.5)
    assert row["resting_stop"] == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}
    assert row["stop_bar"] == {"date": "2024-01-03", "open": 97.5, "low": 95.5}
    earlier = {**QUIET, "2024-01-02": (100.0, 96.4, 95.9), "2024-01-03": (94.0, 93.0, 93.5)}
    assert _rest(earlier, fill_bar=PROVEN) == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    # an unreadable Close changes nothing: the open and the low still answer
    frame = _daily(STOPPED)
    frame.iloc[2, frame.columns.get_loc("Close")] = float("nan")      # Tue 2 Jan
    assert vr._resting_stop(_closed_long(fill_bar=PROVEN), frame)["hit"] == "2024-01-03"


@pytest.mark.parametrize("rows,kw,why", [
    ({"2024-01-01": (100.0, 99.0, 100.0)}, {"fill_bar": PROVEN}, "no bar after the fill bar"),
    ({"2024-01-02": (100.0, 97.0, 99.0), "2024-01-03": (97.5, 95.0, 95.5)},
     {"fill_bar": PROVEN}, "the frame starts after the fill bar"),
    (STOPPED, {"entry": None}, "no entry"),
    (STOPPED, {"risk": 0.0}, "no risk"),
    (STOPPED, {"risk": float("nan")}, "a NaN risk"),
    (STOPPED, {"entry": 4.0, "risk": 4.0}, "a stop at zero"),
    (STOPPED, {"entry_date": "junk"}, "no fill day to count from"),
])
def test_a_frame_that_cannot_answer_gives_no_stamp(rows, kw, why):
    assert _rest(rows, **kw) is None, why


@pytest.mark.parametrize("col", ["Low", "Open"])
def test_an_unreadable_bar_before_any_touch_gives_no_stamp(col):
    """It could hide the touch, so the answer is not known -- not 'never'."""
    frame = _daily(STOPPED)
    frame.iloc[2, frame.columns.get_loc(col)] = float("nan")          # Tue 2 Jan
    assert vr._resting_stop(_closed_long(fill_bar=PROVEN), frame) is None


def test_bars_with_no_dates_give_no_stamp():
    frame = _daily(STOPPED).reset_index(drop=True)
    assert vr._resting_stop(_closed_long(fill_bar=PROVEN), frame) is None


def _reindexed(rows, days):
    frame = _daily(rows)
    frame.index = pd.DatetimeIndex([pd.NaT if d is None else pd.Timestamp(d) for d in days])
    return frame


@pytest.mark.parametrize("days,why", [
    (["2023-12-29", "2024-01-01", None, "2024-01-03"], "an undated bar after the fill bar"),
    (["2023-12-29", "2024-01-01", "2024-01-03", "2024-01-03"], "two bars on one date"),
    (["2023-12-29", "2024-01-01", "2024-01-04", "2024-01-03"], "bars out of date order"),
])
def test_bars_that_cannot_be_put_in_order_give_no_stamp(days, why):
    """Tuesday's bar is quiet and Wednesday's trades through the stop. With
    Tuesday's date lost or wrong, which bar came first is not known -- for a
    row whose prices are proven and for a crypto row alike."""
    frame = _reindexed(STOPPED, days)
    assert vr._resting_stop(_closed_long(fill_bar=PROVEN), frame) is None, why
    assert vr._resting_stop(_closed_long(market="crypto"), frame) is None, why
    # the same bars, dated in order, answer
    assert vr._resting_stop(_closed_long(fill_bar=PROVEN), _daily(STOPPED))["hit"] == "2024-01-03"


def test_a_same_day_stop_out_has_no_later_bar_to_read(tmp_path, monkeypatch):
    """Filled and stopped inside one session: the only bar is the fill bar.
    The row still carries its stop_bar and stop_slip_r."""
    rows = {"2023-12-29": (100.0, 99.5, 100.0), "2024-01-01": (100.0, 95.0, 95.5)}
    (row,) = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(rows),
                     _aest(2024, 1, 1, 14, 0))["closed"]
    assert row["exit_reason"] == "stop" and "resting_stop" not in row
    assert row["stop_bar"] == {"date": "2024-01-01", "open": 100.0, "low": 95.0}


# ── 4 · resting_stop: the prices it reads ────────────────────────────────────

EARLY = {**QUIET, "2024-01-02": (100.0, 95.9, 99.0), "2024-01-03": (97.5, 95.0, 95.5)}


def test_crypto_bars_are_the_rows_own_prices():
    """Exchange klines are never back-adjusted: no fill_bar is needed."""
    got = vr._resting_stop(_closed_long(market="crypto"), _daily(EARLY))
    assert got == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}


def test_a_stock_row_with_no_fill_bar_is_answered_only_where_a_dividend_cannot_matter():
    """Bars before an ex-date read LOWER than they traded, never higher."""
    # nothing reached the stop even on the bars as they stand: it never did
    assert _rest({**QUIET, "2024-01-03": (99.0, 96.5, 99.0)}) == NULLS
    # the first bar to reach it is the newest one, which is as traded
    assert _rest(STOPPED) == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}
    assert _rest({**QUIET, "2024-01-03": (95.0, 94.0, 94.5)})["px"] == 95.0
    # an EARLIER bar reaches it: the touch, or only the adjustment? Not known.
    assert _rest(EARLY) is None


def test_only_the_exit_days_own_bar_is_as_traded_for_an_unproven_row():
    """The name has not printed on the exit day, so the frame's newest bar is
    a PAST session's -- and the exit day may be an ex-date that has already
    lowered it. Only a row whose prices are proven can read it."""
    past = {**QUIET, "2024-01-02": (97.5, 95.0, 95.5)}             # ends Tue; the exit is Wed
    assert _rest(past) is None
    assert _rest(past, fill_bar={"date": "2024-01-01", "open": 102.0}) is None
    assert _rest(past, fill_bar=PROVEN) == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    assert _rest(past, market="crypto") == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    # the same bar IS the exit day's: as traded
    assert _rest(past, exit_date="2024-01-02") == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    # ...unless a later bar follows it: then it is not the newest either
    followed = {**past, "2024-01-03": (97.0, 96.5, 97.0)}
    assert _rest(followed, exit_date="2024-01-02") is None
    # and a past newest bar that never reached the stop still says so
    assert _rest(QUIET) == NULLS


def test_the_fill_bars_open_shows_whether_the_frame_was_rebased():
    tol = config.VIVEK_BOT_RESTING_STOP_BASIS_TOL
    assert 0 < tol <= 0.001
    early = {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    # the frame reproduces the open stamped at the fill: every bar is as traded
    assert _rest(EARLY, fill_bar=PROVEN) == early
    assert _rest(EARLY, fill_bar={"date": "2024-01-01", "open": 100.0 / (1 - tol / 2)}) == early
    # it reads LOWER now (a 2% dividend went ex since): the early touch is unknown...
    paid = {"date": "2024-01-01", "open": 102.0}
    assert _rest(EARLY, fill_bar=paid) is None
    assert _rest(EARLY, fill_bar={"date": "2024-01-01", "open": 100.0 / (1 - 2 * tol)}) is None
    # ...but "never reached" and "first reached on the exit bar" still hold
    assert _rest({**QUIET, "2024-01-03": (99.0, 96.5, 99.0)}, fill_bar=paid) == NULLS
    assert _rest(STOPPED, fill_bar=paid) == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}


def test_a_frame_scaled_up_since_the_fill_gives_no_stamp():
    """No dividend does that (a consolidation the split guard did not restate):
    earlier bars may read HIGH, so not even 'never reached' is safe."""
    low = {"date": "2024-01-01", "open": 80.0}
    for rows in (STOPPED, EARLY, {**QUIET, "2024-01-03": (99.0, 96.5, 99.0)}):
        assert _rest(rows, fill_bar=low) is None


@pytest.mark.parametrize("fill_bar,why", [
    ({"date": "junk", "open": 100.0}, "an unreadable date"),
    ({"date": "2024-01-01"}, "no open"),
    ({"date": "2024-01-01", "open": float("nan")}, "a NaN open"),
    ("2024-01-01", "the wrong shape"),
])
def test_a_fill_bar_that_cannot_be_checked_is_no_proof(fill_bar, why):
    """The row is then read like one with no fill_bar: from its entry_date,
    and only where a dividend cannot matter."""
    assert _rest(EARLY, fill_bar=fill_bar) is None, why
    assert _rest(STOPPED, fill_bar=fill_bar) == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}, why


def test_a_fill_bar_the_frame_no_longer_holds_is_no_proof():
    rows = {k: v for k, v in EARLY.items() if k != "2024-01-01"}
    assert _rest(rows, fill_bar=PROVEN) is None
    rows = {k: v for k, v in STOPPED.items() if k != "2024-01-01"}
    assert _rest(rows, fill_bar=PROVEN) == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}


def test_the_bars_count_from_the_fill_bar_when_it_is_stamped():
    """A fill read off Friday's bar on the Monday (no print yet that day):
    Monday's bar is the first after the fill bar."""
    rows = {"2023-12-29": (100.0, 99.5, 100.0), "2024-01-01": (100.0, 95.5, 99.0),
            "2024-01-02": (99.0, 98.0, 99.0)}
    friday = {"date": "2023-12-29", "open": 100.0}
    assert _rest(rows, fill_bar=friday) == {"hit": "2024-01-01", "px": 96.0, "r": -1.0}
    assert _rest(rows, fill_bar=PROVEN) == NULLS


@pytest.mark.parametrize("change,why", [
    ({"status": "open"}, "not closed"),
    ({"direction": "short"}, "a short"),
    ({"tp1_hit": True}, "it reached TP1, so its stop moved"),
    ({"tp1_hit": None}, "TP1 not known"),
    ({"resting_stop": {"hit": None, "px": None, "r": None}}, "already stamped"),
])
def test_the_resting_stop_stamp_leaves_these_rows_alone(change, why):
    pos = _closed_long(fill_bar=PROVEN, **change)
    before = json.dumps(pos, sort_keys=True)
    vr._stamp_resting_stop(pos, _daily(STOPPED))
    assert json.dumps(pos, sort_keys=True) == before, why


def test_a_row_with_no_tp1_flag_at_all_gets_no_resting_stop():
    pos = _closed_long(fill_bar=PROVEN)
    del pos["tp1_hit"]
    vr._stamp_resting_stop(pos, _daily(STOPPED))
    assert "resting_stop" not in pos


# ── 5 · through a real run ───────────────────────────────────────────────────

def test_a_stop_out_carries_all_three_and_the_book_still_audits(tmp_path, monkeypatch):
    bk = _manage(tmp_path, monkeypatch, [_held("BHP", fill_bar=PROVEN)], _daily(EARLY), WED)
    (row,) = bk["closed"]
    assert row["stop_bar"] == {"date": "2024-01-03", "open": 97.5, "low": 95.0}
    assert row["resting_stop"] == {"hit": "2024-01-02", "px": 96.0, "r": -1.0}
    assert STAMP_FORMAT.match(row["closed_at"])
    (disk,) = _saved(tmp_path)["closed"]
    assert {k: disk[k] for k in CLOSE_KEYS} == {k: row[k] for k in CLOSE_KEYS}
    assert vr.verify_books(head=False) == []


def test_a_fresh_fill_is_proven_by_its_own_fill_bar(tmp_path, monkeypatch):
    """The fill-bar stamp written at the fill is what the close reads."""
    _enable(monkeypatch, tmp_path)
    first = {"2023-12-29": (100.0, 99.5, 100.0), "2024-01-01": (100.0, 99.0, 100.0),
             "2024-01-02": (100.4, 100.0, 101.0)}
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _daily(first)}, UNI,
                       now=_aest(2024, 1, 2, 11, 0))
    (pos,) = bk["open"]
    assert pos["fill_bar"] == {"date": "2024-01-02", "open": 100.4} and pos["entry"] == 101.0
    later = {**first, "2024-01-03": (100.0, 95.9, 99.0), "2024-01-04": (97.0, 94.0, 95.0)}
    bk = vr.run_market("asx", [], {"BHP.AX": _daily(later)}, UNI, now=_aest(2024, 1, 4, 11, 0))
    (row,) = bk["closed"]
    assert row["resting_stop"] == {"hit": "2024-01-03", "px": 96.0, "r": -1.0}
    assert row["stop_bar"] == {"date": "2024-01-04", "open": 97.0, "low": 94.0}


def test_a_close_outside_the_session_does_not_happen_so_nothing_is_stamped(tmp_path, monkeypatch):
    bk = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(STOPPED), _aest(2024, 1, 3, 18, 0))
    (pos,) = bk["open"]
    assert bk["closed"] == [] and not any(k in pos for k in CLOSE_KEYS)


def test_an_open_row_is_never_given_a_close_stamp(tmp_path, monkeypatch):
    calm = {**QUIET, "2024-01-03": (99.0, 98.0, 99.5)}
    (pos,) = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(calm), WED)["open"]
    assert not any(k in pos for k in CLOSE_KEYS)


def test_ordinary_closes_raise_no_stamp_warning(tmp_path, monkeypatch, caplog):
    with caplog.at_level("WARNING", logger="vivek_run"):
        _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(STOPPED), WED)
    assert not [r.getMessage() for r in caplog.records if "report only" in r.getMessage()]


def _boom(*a, **k):
    raise RuntimeError("stamp bug – test")      # non-ASCII on purpose


@pytest.mark.parametrize("broken,what,kept", [
    ("_stamp_stop_bar", "stop-bar stamp", "resting_stop"),
    ("_stamp_resting_stop", "resting-stop stamp", "stop_bar"),
])
def test_a_raising_close_stamp_costs_neither_the_close_nor_the_other_stamp(
        tmp_path, monkeypatch, caplog, broken, what, kept):
    monkeypatch.setattr(vr, broken, _boom)
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = _manage(tmp_path, monkeypatch, [_held("BHP")], _daily(STOPPED), WED)
    (row,) = bk["closed"]
    (disk,) = _saved(tmp_path)["closed"]
    assert disk["exit_reason"] == "stop" and disk["realized_r"] == row["realized_r"]
    assert kept in disk and "closed_at" in disk
    assert [k for k in BAR_KEYS if k not in disk] == [k for k in BAR_KEYS if k != kept]
    (warn,) = [r.getMessage() for r in caplog.records if f"{what} skipped" in r.getMessage()]
    assert row["id"] in warn and warn.isascii()


def _two_runs(tmp_path, monkeypatch, frame_rows):
    """A managed day that closes the row, then one more. The saved book with
    the wall-clock fields dropped."""
    _manage(tmp_path, monkeypatch, [_held("BHP", fill_bar=PROVEN)], _daily(frame_rows), WED)
    vr.run_market("asx", [], {"BHP.AX": _daily({**frame_rows, "2024-01-04": (96.0, 95.0, 97.0)})},
                  UNI, now=_aest(2024, 1, 4, 11, 0))
    book = _saved(tmp_path)
    book.pop("updated_at", None)
    for row in book["open"] + book["closed"]:
        row.pop("closed_at", None)
    return book


@pytest.mark.parametrize("frame_rows", [STOPPED, EARLY], ids=["stopped", "early-touch"])
def test_the_close_stamps_move_no_trade(tmp_path, monkeypatch, frame_rows):
    """The same runs with the stamps on and with both bar stamps switched
    off: once the new keys are dropped, the saved books are equal."""
    on = _two_runs(tmp_path / "on", monkeypatch, frame_rows)
    assert all(k in on["closed"][0] for k in BAR_KEYS)
    for name in ("_stamp_stop_bar", "_stamp_resting_stop"):
        monkeypatch.setattr(vr, name, lambda *a, **k: None)
    off = _two_runs(tmp_path / "off", monkeypatch, frame_rows)
    assert not any(k in r for r in off["open"] + off["closed"] for k in BAR_KEYS)
    for row in on["open"] + on["closed"]:
        for k in BAR_KEYS:
            row.pop(k, None)
    assert on == off


def test_nothing_that_decides_reads_a_close_stamp_or_the_count():
    """The decision engine, the loss guard, the kill switch, the mark-sanity
    guard, the re-entry cooldown and the journal's fill, mark and cost
    primitives never name one of the new keys."""
    sources = {m.__name__: inspect.getsource(m)
               for m in (vivek_bot, vivek_guard, kill_switch, mark_sanity)}
    sources.update({f"{f.__module__}.{f.__name__}": inspect.getsource(f)
                    for f in (vj._mark, vj._snapshot, vj._cost_r, vj._apply_costs, vj._excursion,
                              vj.market_open, vj.costs_for, vr._cooldown_symbols,
                              vr._apply_level_gate, vr._open_book_view, vr._ticket_to_position,
                              vr._summary_of, vr._restamp)})
    for name, src in sources.items():
        for k in CLOSE_KEYS + ("fail_open", "LAST_FAIL_OPEN"):
            assert k not in src, f"{name} names {k}"
    # in the runner itself the bar stamps are written by their two writers only
    runner = inspect.getsource(vr)
    for key, writer in (("stop_bar", vr._stamp_stop_bar), ("resting_stop", vr._stamp_resting_stop)):
        assert runner.count(f'pos["{key}"]') == inspect.getsource(writer).count(f'pos["{key}"]') == 1


# ── 6 · fail_open: counting only (finding #121) ──────────────────────────────

def _no_cache(monkeypatch):
    monkeypatch.setattr(sectorcache, "load_cache", lambda: {})


def _nasdaq_fill(tmp_path, monkeypatch, dates, row=None):
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    assert "nasdaq" in config.VIVEK_BOT_EARNINGS_MARKETS
    monkeypatch.setattr(vr, "_EARNINGS_CACHE", {})
    _fake_yf(monkeypatch, dates, [])
    bk = vr.run_market("nasdaq", [row or _row("AAPL")], {"AAPL": _frame(101.0)},
                       [{"symbol": "AAPL", "yf": "AAPL"}], now=_ny(2024, 1, 2, 12, 0))
    assert [p["symbol"] for p in bk["open"]] == ["AAPL"]         # every case here is TAKEN
    return vr.LAST_FAIL_OPEN["nasdaq"]


def test_a_fill_past_a_failed_earnings_lookup_is_counted(tmp_path, monkeypatch):
    rec = _nasdaq_fill(tmp_path, monkeypatch, RuntimeError)
    assert rec == {"at": "2024-01-02T17:00:00Z", "fills": 1,
                   "earnings_lookup_failed": 1, "earnings_no_date": 0,
                   "blank_sector": 1, "adv_unknown": 0, "sector_merge_failed": False}
    assert list(rec) == ["at", "fills", "earnings_lookup_failed", "earnings_no_date",
                         "blank_sector", "adv_unknown", "sector_merge_failed"]


def test_a_fill_with_no_report_date_listed_is_counted_apart(tmp_path, monkeypatch):
    rec = _nasdaq_fill(tmp_path, monkeypatch, [dt.date(2023, 10, 20)])     # only a past one
    assert (rec["earnings_lookup_failed"], rec["earnings_no_date"]) == (0, 1)


def test_a_fill_with_a_report_date_and_a_sector_counts_nothing(tmp_path, monkeypatch):
    rec = _nasdaq_fill(tmp_path, monkeypatch, [dt.date(2024, 2, 20)],
                       row=_row("AAPL", sector="Technology"))
    assert rec == {"at": "2024-01-02T17:00:00Z", "fills": 1,
                   "earnings_lookup_failed": 0, "earnings_no_date": 0,
                   "blank_sector": 0, "adv_unknown": 0, "sector_merge_failed": False}


def test_a_market_with_no_earnings_buffer_reports_null_not_zero(tmp_path, monkeypatch):
    assert "asx" not in config.VIVEK_BOT_EARNINGS_MARKETS
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    frame = _frame(101.0).drop(columns=["Volume"])                # no ADV can be read
    bk = vr.run_market("asx", [_row(sector="Materials")], {"BHP.AX": frame}, UNI,
                       now=_aest(2024, 1, 2, 11, 0))
    assert len(bk["open"]) == 1 and bk["open"][0]["adv"] is None
    assert vr.LAST_FAIL_OPEN["asx"] == {
        "at": "2024-01-02T00:00:00Z", "fills": 1,
        "earnings_lookup_failed": None, "earnings_no_date": None,
        "blank_sector": 0, "adv_unknown": 1, "sector_merge_failed": False}


def test_the_count_uses_the_caps_own_idea_of_a_blank_sector():
    """The bot's _sector_key: crypto always has a bucket, and a label the GICS
    table maps to blank is as exempt as no label."""
    blank_label = next(k for k, v in config.VIVEK_BOT_SECTOR_GICS.items() if not v)
    now = _aest(2024, 1, 2, 11, 0)

    def count(market, sector):
        vr._record_fail_open(market, [{"symbol": "ABC", "sector": sector}], now,
                             rows=[{"symbol": "ABC", "adv_usd": 5e6}], yf_map={},
                             earnings_on=False, sector_merge_ok=True)
        return vr.LAST_FAIL_OPEN[market]["blank_sector"]

    assert count("crypto", "") == 0
    assert count("asx", "") == 1 and count("asx", None) == 1
    assert count("asx", blank_label) == 1
    assert count("asx", "Banks") == 0


@pytest.mark.parametrize("adv,want", [(5e6, 0), (None, 1), (0, 1), (-1.0, 1), (float("nan"), 1),
                                      ("5e6", 1)])
def test_an_adv_the_liquidity_gates_would_not_read_is_counted(adv, want):
    vr._record_fail_open("asx", [{"symbol": "ABC", "sector": "Banks"}], _aest(2024, 1, 2, 11, 0),
                         rows=[{"symbol": "abc", "adv_usd": adv}], yf_map={},
                         earnings_on=False, sector_merge_ok=True)
    assert vr.LAST_FAIL_OPEN["asx"]["adv_unknown"] == want


def test_fills_counts_what_was_opened_not_what_was_scanned(tmp_path, monkeypatch):
    now = _aest(2024, 1, 2, 11, 0)
    scanned = [{"symbol": s, "adv_usd": 5e6} for s in ("AAA", "BBB", "CCC", "DDD", "EEE")]
    vr._record_fail_open("asx", [{"symbol": "AAA", "sector": "Banks"},
                                 {"symbol": "CCC", "sector": ""}], now, rows=scanned,
                         yf_map={}, earnings_on=False, sector_merge_ok=True)
    rec = vr.LAST_FAIL_OPEN["asx"]
    assert (rec["fills"], rec["blank_sector"], rec["adv_unknown"]) == (2, 1, 0)
    # through a run: two rows scanned, one of them with no price to fill at
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    bk = vr.run_market("asx", [_row(), _row("NOPX")], {"BHP.AX": _frame(101.0)}, UNI, now=now)
    assert [p["symbol"] for p in bk["open"]] == ["BHP"]
    assert vr.LAST_FAIL_OPEN["asx"]["fills"] == 1


def test_an_earnings_gated_fill_with_no_lookup_at_all_is_unanswered(monkeypatch):
    monkeypatch.setattr(vr, "_EARNINGS_CACHE", {})
    vr._record_fail_open("nasdaq", [{"symbol": "AAPL", "sector": "Technology"}],
                         _ny(2024, 1, 2, 12, 0), rows=[], yf_map={"AAPL": "AAPL"},
                         earnings_on=True, sector_merge_ok=True)
    rec = vr.LAST_FAIL_OPEN["nasdaq"]
    assert (rec["earnings_lookup_failed"], rec["earnings_no_date"]) == (1, 0)


def test_a_sector_merge_that_raises_is_survived_logged_and_counted(tmp_path, monkeypatch, caplog):
    """THE EXCEPT PATH (finding #121: no test ran it). The merge is best
    effort: the run still decides, fills and saves; rows keep the sector they
    came with; the warning is one ASCII line; and the count says it happened."""
    def broken():
        raise RuntimeError("sector cache – unreadable")           # non-ASCII on purpose
    monkeypatch.setattr(sectorcache, "load_cache", broken)
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_held("RIO"), _held("CBA", sector="Banks")])
    uni = UNI + [{"symbol": "RIO", "yf": "RIO.AX", "sector": "Materials"},
                 {"symbol": "CBA", "yf": "CBA.AX", "sector": "Banks"}]
    frames = {u["yf"]: _frame(101.0) for u in uni}
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = vr.run_market("asx", [_row()], frames, uni, now=_aest(2024, 1, 2, 11, 0))
    (warn,) = [r.getMessage() for r in caplog.records if "sector merge skipped" in r.getMessage()]
    assert warn.isascii() and "RuntimeError" in warn and "already carry one" in warn
    held = {p["symbol"]: p for p in bk["open"]}
    assert set(held) == {"RIO", "CBA", "BHP"}                     # managed, and BHP was TAKEN
    assert held["RIO"]["last_mark"] == 101.0
    assert (held["RIO"]["sector"], held["CBA"]["sector"]) == ("", "Banks")   # no back-fill, no loss
    assert held["BHP"]["sector"] == ""
    assert {p["symbol"] for p in _saved(tmp_path)["open"]} == {"RIO", "CBA", "BHP"}
    rec = vr.LAST_FAIL_OPEN["asx"]
    assert (rec["sector_merge_failed"], rec["fills"], rec["blank_sector"]) == (True, 1, 1)


def test_a_working_sector_merge_is_not_counted_as_failed(tmp_path, monkeypatch, caplog):
    """The same run with the merge working: the blank row is given its sector
    BEFORE the bot decides, so the fill is inside the cap and not counted."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(sectorcache, "load_cache", lambda: {"asx:BHP": {"sector": "Materials"}})
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, UNI,
                           now=_aest(2024, 1, 2, 11, 0))
    assert not [r for r in caplog.records if "sector merge skipped" in r.getMessage()]
    assert [p["sector"] for p in bk["open"]] == ["Materials"]
    rec = vr.LAST_FAIL_OPEN["asx"]
    assert (rec["sector_merge_failed"], rec["fills"], rec["blank_sector"]) == (False, 1, 0)


def test_a_session_with_nothing_taken_still_writes_the_record(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    vr.run_market("asx", [], {"BHP.AX": _frame(101.0)}, UNI, now=_aest(2024, 1, 2, 11, 0))
    assert vr.LAST_FAIL_OPEN["asx"] == {
        "at": "2024-01-02T00:00:00Z", "fills": 0,
        "earnings_lookup_failed": None, "earnings_no_date": None,
        "blank_sector": 0, "adv_unknown": 0, "sector_merge_failed": False}


def test_a_shut_session_and_a_dry_run_leave_the_last_record_alone(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, UNI,
                  now=_aest(2024, 1, 2, 18, 0))                   # after the bot's window
    assert vr.LAST_FAIL_OPEN == {}
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, UNI,
                       now=_aest(2024, 1, 2, 11, 0), dry_run=True)
    assert [p["symbol"] for p in bk["open"]] == ["BHP"]           # it WOULD have been taken
    assert vr.LAST_FAIL_OPEN == {} and _saved(tmp_path)["open"] == []
    assert "asx" in vr.LAST_SKIPS                                 # the not-taken record is separate


def test_a_raising_count_never_costs_the_fill(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    monkeypatch.setattr(vr, "_record_fail_open", _boom)
    with caplog.at_level("WARNING", logger="vivek_run"):
        bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, UNI,
                           now=_aest(2024, 1, 2, 11, 0))
    assert len(bk["open"]) == 1 and len(_saved(tmp_path)["open"]) == 1
    (warn,) = [r.getMessage() for r in caplog.records
               if "fail-open count skipped" in r.getMessage()]
    assert warn.isascii() and vr.LAST_FAIL_OPEN == {}


def test_the_count_changes_no_gate(tmp_path, monkeypatch):
    """Taken with it, taken without it: the same book."""
    def book(path, record):
        _enable(monkeypatch, path)
        _no_cache(monkeypatch)
        monkeypatch.setattr(vr, "_EARNINGS_CACHE", {})
        _fake_yf(monkeypatch, RuntimeError, [])
        if not record:
            monkeypatch.setattr(vr, "_record_fail_open", lambda *a, **k: None)
        vr.run_market("nasdaq", [_row("AAPL"), _row("MSFT", sector="Technology")],
                      {"AAPL": _frame(101.0), "MSFT": _frame(101.0)},
                      [{"symbol": "AAPL", "yf": "AAPL"}, {"symbol": "MSFT", "yf": "MSFT"}],
                      now=_ny(2024, 1, 2, 12, 0))
        got = _saved(path, "nasdaq")
        got.pop("updated_at", None)
        for row in got["open"]:
            row.pop("opened_at", None)
        return got
    with_count = book(tmp_path / "on", True)
    assert vr.LAST_FAIL_OPEN["nasdaq"]["fills"] == 2
    assert vr.LAST_FAIL_OPEN["nasdaq"]["earnings_lookup_failed"] == 2
    assert with_count == book(tmp_path / "off", False)


# ── 7 · fail_open in bot_rules.json, merged the way skips are ────────────────

def test_the_published_count_keeps_a_market_that_did_not_run(tmp_path, monkeypatch):
    prev = tmp_path / "bot_rules.json"
    prev.write_text(json.dumps({"fail_open": {"asx": {"at": "old", "fills": 3},
                                              "nasdaq": {"at": "old", "fills": 1}},
                                "skips": {"asx": {"at": "old", "reasons": {}}}}))
    monkeypatch.setattr(vr, "LAST_FAIL_OPEN", {"nasdaq": {"at": "new", "fills": 0}})
    assert run._fail_open(prev) == {"asx": {"at": "old", "fills": 3},
                                    "nasdaq": {"at": "new", "fills": 0}}
    assert run._fail_open(tmp_path / "missing.json") == {"nasdaq": {"at": "new", "fills": 0}}
    # the two records never leak into each other
    assert run._skips(prev) == {"asx": {"at": "old", "reasons": {}}}


@pytest.mark.parametrize("body", ["{nope", "[]", '{"fail_open": 5}', '{"fail_open": null}'])
def test_an_unreadable_published_file_costs_only_the_carried_records(tmp_path, monkeypatch, body):
    prev = tmp_path / "bot_rules.json"
    prev.write_text(body)
    monkeypatch.setattr(vr, "LAST_FAIL_OPEN", {"asx": {"at": "new", "fills": 1}})
    assert run._fail_open(prev) == {"asx": {"at": "new", "fills": 1}}


def test_bot_rules_publishes_the_count_beside_the_skips(tmp_path, monkeypatch):
    # carried forward from the same published file the skips are
    assert run._fail_open.__defaults__ == run._skips.__defaults__ == (run.BOT_RULES_FILE,)
    _enable(monkeypatch, tmp_path)
    _no_cache(monkeypatch)
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, UNI, now=_aest(2024, 1, 2, 11, 0))
    payload = run.bot_rules_payload()
    assert payload["fail_open"]["asx"] == vr.LAST_FAIL_OPEN["asx"]
    assert payload["fail_open"]["asx"]["fills"] == 1
    assert "asx" in payload["skips"]
    json.dumps(payload, allow_nan=False)


def test_a_process_that_ran_no_market_republishes_what_was_there(tmp_path, monkeypatch):
    """resize_book.yml's republish and a scan of another market carry every
    market's last record forward: the published file is read, never reset."""
    published = {"nasdaq": {"at": "2026-12-21T19:14:13Z", "fills": 2, "earnings_lookup_failed": 1,
                            "earnings_no_date": 0, "blank_sector": 0, "adv_unknown": 0,
                            "sector_merge_failed": False},
                 "asx": {"at": "2026-12-22T04:16:29Z", "fills": 0, "earnings_lookup_failed": None,
                         "earnings_no_date": None, "blank_sector": 0, "adv_unknown": 0,
                         "sector_merge_failed": False}}
    prev = tmp_path / "bot_rules.json"
    prev.write_text(json.dumps({"fail_open": published}))
    monkeypatch.setattr(run._fail_open, "__defaults__", (prev,))
    assert vr.LAST_FAIL_OPEN == {}
    got = run.bot_rules_payload()["fail_open"]
    assert got == published and list(got) == ["asx", "nasdaq"]
