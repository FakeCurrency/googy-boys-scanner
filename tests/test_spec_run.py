"""scanner/spec_run.py -- what the Specs nightly REFUSES to publish.

REFINE200 #179: on a Yahoo blackout `data.download` returns {} and the nightly
used to write `"results": []` with a fresh stamp (so the must-change gate
passed) and then prune EVERY spec chart, because none was in `keep`. The page
then said "No spec setups in this view. The gates are strict" -- the "we could
not look" case dressed as "nothing set up". Now a market whose download covers
under SPEC_MIN_COVERAGE of its universe writes nothing and the CLI exits 3.

REFINE200 #180: a frame past SPEC_MAX_DATA_AGE_DAYS is not screened, and a
last bar still forming (before the market's bar-final) is dropped.

And what it says of what it does publish: a name Yahoo dropped is screened off
its last good bars and marked with their date, and a volume spike is dated.

Offline: `scan_market` takes frames, items and the clock injected.

The nightly's PhaseMap step downloads the same names minutes earlier and leaves
its bars in the job's temp folder; Specs reads them instead of asking a
throttled Yahoo for everything a second time.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pickle
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from scanner import config
from scanner import spec_run as SR


def _frame(n=300, end=None, close=0.2):
    end = pd.Timestamp(end or pd.Timestamp.now("UTC").tz_localize(None).normalize())
    idx = pd.bdate_range(end=end, periods=n)
    c = np.full(n, close)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c,
                         "Volume": np.full(n, 1e6)}, index=idx)


def _breakout(end, spike_ago=0, n=320):
    """A fallen, flat, then rising sub-$0.50 name that passes every Specs gate,
    its 9x volume day `spike_ago` bars before the last."""
    c = np.concatenate([np.linspace(0.40, 0.12, 100), np.full(n - 105, 0.12),
                        np.linspace(0.125, 0.14, 5)])
    v = np.full(n, 1e6)
    v[-1 - spike_ago] = 9e6
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": v},
                        index=pd.bdate_range(end=end, periods=n))


def _night(monkeypatch, frames, items, bar):
    """The nightly as it runs at 05:05 Sydney the morning after `bar`."""
    now = dt.datetime.fromisoformat(f"{bar}T18:05:00+00:00")
    monkeypatch.setattr(SR.data, "_frame_age_days", lambda df, tz=None: (
        now.astimezone(ZoneInfo(tz or "UTC")).date() - df.index[-1].date()).days)
    return SR.scan_market("asx", frames=frames, items=items, now=now)


def _items(n):
    return [{"symbol": f"S{i}", "name": f"Name {i}", "sector": "", "yf": f"S{i}.AX"}
            for i in range(n)]


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(SR, "OUT_DIR", str(tmp_path))
    good = {"market": "asx", "generated_at": "2026-10-13T19:30:00+11:00",
            "results": [{"symbol": "KEEP"}]}
    (tmp_path / "asx_spec.json").write_text(json.dumps(good), encoding="utf-8")
    charts = tmp_path / "spec_charts" / "asx"
    charts.mkdir(parents=True)
    (charts / "KEEP.json").write_text("{}", encoding="utf-8")
    return tmp_path, good


@pytest.mark.parametrize("got", [0, 1])
def test_an_outage_KEEPS_the_last_good_file_and_every_chart(out, got):
    """0 of 4 (a blackout) and 1 of 4 (25%, under the 50% floor) write
    NOTHING -- not the spec file, not a single chart prune."""
    tmp, good = out
    items = _items(4)
    frames = {it["yf"]: _frame() for it in items[:got]}
    assert SR.scan_market("asx", frames=frames, items=items) is None
    assert json.loads((tmp / "asx_spec.json").read_text(encoding="utf-8")) == good
    assert (tmp / "spec_charts" / "asx" / "KEEP.json").exists(), "a chart was pruned"


def test_the_cli_exits_3_when_a_market_kept_its_file(monkeypatch):
    monkeypatch.setattr(SR, "scan_market", lambda m, limit=None: None)
    assert SR.main(["--market", "asx"]) == 3

    def ok(m, limit=None):
        return {"market": m, "results": []}
    monkeypatch.setattr(SR, "scan_market", ok)
    monkeypatch.setattr("scanner.specgrad.update", lambda *a, **k: None)
    assert SR.main(["--market", "asx"]) == 0


def test_a_covered_market_publishes_and_says_how_much_it_saw(out):
    tmp, _ = out
    items = _items(4)
    frames = {it["yf"]: _frame() for it in items[:3]}
    p = SR.scan_market("asx", frames=frames, items=items)
    assert p is not None
    assert p["universe_size"] == 4 and p["downloaded"] == 3
    assert p["stale_frames"] == 0
    assert json.loads((tmp / "asx_spec.json").read_text(encoding="utf-8"))["downloaded"] == 3


def test_a_stale_frame_is_skipped_not_screened(monkeypatch, out):
    """A suspended name whose last five bars hold the spike stayed a "fresh"
    setup every night. Past the ceiling it is not offered to build_row."""
    seen = []
    monkeypatch.setattr(SR, "build_row", lambda sym, info, df, cur: seen.append(sym))
    items = _items(2)
    old = pd.Timestamp.now("UTC").tz_localize(None).normalize() - pd.Timedelta(days=30)
    frames = {"S0.AX": _frame(), "S1.AX": _frame(end=old)}
    p = SR.scan_market("asx", frames=frames, items=items)
    assert seen == ["S0"]
    assert p["stale_frames"] == 1


@pytest.mark.parametrize("market,last,now,forming", [
    ("asx", "2026-10-14", "2026-10-14T05:39:00+00:00", True),     # 16:39 AEDT
    ("asx", "2026-10-14", "2026-10-14T05:40:00+00:00", False),    # 16:40 bar-final
    ("asx", "2026-10-13", "2026-10-14T03:00:00+00:00", False),
    ("nasdaq", "2026-10-13", "2026-10-13T16:25:00+00:00", True),  # 12:25 EDT, mid-session
    ("nasdaq", "2026-10-13", "2026-10-13T20:30:00+00:00", False),  # 16:30 bar-final
    ("nasdaq", "2026-10-14", "2026-10-13T23:00:00+00:00", True),   # dated after the local date
])
def test_bar_is_forming(market, last, now, forming):
    assert SR.bar_is_forming(market, pd.Timestamp(last), dt.datetime.fromisoformat(now)) is forming


def test_the_forming_bar_is_dropped_before_screening(monkeypatch, out):
    """The committed NASDAQ file was generated 12:25 New York: the half-day
    bar was screened as complete."""
    seen = {}

    def build_row(sym, info, df, cur):
        seen[sym] = str(df["Date"].iloc[-1])[:10]
    monkeypatch.setattr(SR, "build_row", build_row)
    items = [{"symbol": "AAA", "name": "A", "sector": "", "yf": "AAA"}]
    frames = {"AAA": _frame(end="2026-10-13")}
    now = dt.datetime.fromisoformat("2026-10-13T16:25:00+00:00")
    monkeypatch.setattr(SR.data, "_frame_age_days", lambda df, tz=None: 0)
    p = SR.scan_market("nasdaq", frames=frames, items=items, now=now)
    assert seen == {"AAA": "2026-10-12"}
    assert p["forming_dropped"] == 1


def test_a_bar_dated_tomorrow_does_not_hide_todays_forming_one(monkeypatch, out):
    """Only ONE trailing bar used to be dropped, so a source that also served
    tomorrow's candle left today's half-day bar screened as a finished one."""
    seen = {}
    monkeypatch.setattr(SR, "build_row", lambda sym, info, df, cur: seen.update(
        {sym: str(df["Date"].iloc[-1])[:10]}))
    monkeypatch.setattr(SR.data, "_frame_age_days", lambda df, tz=None: 0)
    p = SR.scan_market("asx", frames={"S0.AX": _frame(end="2026-10-14")}, items=_items(1),
                       now=dt.datetime.fromisoformat("2026-10-13T03:00:00+00:00"))   # 14:00 AEDT
    assert seen == {"S0": "2026-10-12"}
    assert p["forming_dropped"] == 1, "one name, counted once"


# ---------------------------------------------------------------------------
# a name Yahoo dropped tonight (21 Dec 2026: 1,184 of 2,064 names came back, and
# the list fell from 20 names to 12)
# ---------------------------------------------------------------------------

def test_a_dropped_name_is_screened_off_its_last_good_bars_and_says_so(monkeypatch, out):
    tmp, _ = out
    items = _items(4)
    _night(monkeypatch, {it["yf"]: _breakout("2026-12-18") for it in items}, items, "2026-12-18")
    p = _night(monkeypatch, {it["yf"]: _breakout("2026-12-21") for it in items[:2]}, items, "2026-12-21")
    rows = {r["symbol"]: r for r in p["results"]}
    assert set(rows) == {"S0", "S1", "S2", "S3"}
    assert (p["downloaded"], p["cached"], p["last_closed_bar"]) == (2, 2, "2026-12-21")
    assert rows["S0"]["last_bar"] == "2026-12-21" and rows["S3"]["last_bar"] == "2026-12-18"
    assert rows["S3"]["chips"][0] == "AS OF 18 DEC"
    assert not any("AS OF" in c for c in rows["S0"]["chips"])
    chart = json.loads((tmp / "spec_charts" / "asx" / "S3.json").read_text(encoding="utf-8"))
    assert chart["candles"][-1]["t"] == "2026-12-18"


def test_an_old_price_is_marked_even_when_every_listed_row_is_old(monkeypatch, out):
    """The list's newest bar is read off every name, not off the listed rows."""
    items = _items(4)
    _night(monkeypatch, {it["yf"]: _breakout("2026-12-18") for it in items}, items, "2026-12-18")
    p = _night(monkeypatch, {it["yf"]: _frame(end="2026-12-21") for it in items[:2]}, items, "2026-12-21")
    assert p["last_closed_bar"] == "2026-12-21"
    assert [(r["symbol"], r["chips"][0]) for r in p["results"]] == [
        ("S2", "AS OF 18 DEC"), ("S3", "AS OF 18 DEC")]


def test_last_good_bars_past_the_age_ceiling_are_not_screened(monkeypatch, out):
    """Six days on (17 Dec read on the 23rd) is one past SPEC_MAX_DATA_AGE_DAYS."""
    items = _items(4)
    _night(monkeypatch, {it["yf"]: _breakout("2026-12-17") for it in items}, items, "2026-12-17")
    p = _night(monkeypatch, {it["yf"]: _breakout("2026-12-22") for it in items[:2]}, items, "2026-12-22")
    assert {r["symbol"] for r in p["results"]} == {"S0", "S1"}
    assert (p["cached"], p["stale_frames"]) == (0, 2)


def test_the_last_good_bars_do_not_count_toward_the_coverage_floor(monkeypatch, out):
    tmp, _ = out
    items = _items(4)
    _night(monkeypatch, {it["yf"]: _breakout("2026-12-18") for it in items}, items, "2026-12-18")
    before = (tmp / "asx_spec.json").read_bytes()
    assert _night(monkeypatch, {"S0.AX": _breakout("2026-12-21")}, items, "2026-12-21") is None
    assert (tmp / "asx_spec.json").read_bytes() == before


@pytest.mark.parametrize("spike_ago,day,words", [(0, "2026-12-21", "21 Dec"), (3, "2026-12-16", "16 Dec")])
def test_the_volume_spike_is_dated_not_called_just_fired(monkeypatch, out, spike_ago, day, words):
    """PEB, 21 Dec: "just fired ... volume hit 9.0x" of a spike three sessions
    old, on a day it traded less than normal."""
    p = _night(monkeypatch, {"S0.AX": _breakout("2026-12-21", spike_ago)}, _items(1), "2026-12-21")
    (row,) = p["results"]
    assert row["spike_date"] == day
    assert f"its 20-day average on {words}." in row["analysis"]
    assert "just fired" not in row["analysis"]


def test_two_equal_volume_spikes_are_dated_by_the_newer(monkeypatch, out):
    frame = _breakout("2026-12-21", spike_ago=3)
    frame.iloc[-2, frame.columns.get_loc("Volume")] = 9e6
    p = _night(monkeypatch, {"S0.AX": frame}, _items(1), "2026-12-21")
    assert [r["spike_date"] for r in p["results"]] == ["2026-12-18"]


WARNINGS = ("high-risk", "high risk", "size small", "respect the stop", "advice")


def test_a_write_up_carries_no_risk_warning(monkeypatch, out):
    """No disclaimers anywhere (owner, 2026-09-28). Until 22 Dec 2026 every
    write-up closed by calling the names high-risk and telling the reader to
    size small and respect the stop. Read off the nightly's own row, and off
    the writer with every optional sentence on, then off."""
    p = _night(monkeypatch, {"S0.AX": _breakout("2026-12-21")}, _items(1), "2026-12-21")
    texts = [p["results"][0]["analysis"]]
    levels = {"entry": 0.14, "stop": 0.12, "target": 0.2, "rr": 3.0}
    for on in (True, False):
        sig = {"spike_ratio": 9.0, "off_high": 0.9 if on else 0.0, "new_high_long": on,
               "reclaim": on, "rsi_sig": on}
        texts.append(SR.spec.spec_narrative("S0", sig, levels, "21 Dec", "A$"))
    assert len(set(texts)) >= 2, "the two writer calls no longer differ"
    for text in texts:
        assert not [w for w in WARNINGS if w in text.lower()], text


# -- the bars PhaseMap downloaded minutes earlier ------------------------------

ASKED = dt.datetime(2026, 12, 21, 5, 30, tzinfo=dt.timezone.utc)     # Mon 16:30 Sydney


def _yahoo_answer(tickers, **kw):
    """The same answer to both lenses: a volume-spike breakout for most names,
    one row with no volume, one name Yahoo does not carry, one it sends with no
    volume at all."""
    out = {}
    for t in tickers:
        i = int(t[1:-3])
        rng = np.random.default_rng(i)
        idx = pd.bdate_range(end="2026-12-21", periods=500, name="Date")
        c = 0.05 + np.abs(np.cumsum(rng.normal(0, 0.0008, len(idx))))
        v = rng.integers(100_000, 1_000_000, len(idx)).astype(float)
        c[-2:] *= 1.25
        v[-2] *= 9
        df = pd.DataFrame({"Open": c * 0.99, "High": c * 1.03, "Low": c * 0.96,
                           "Close": c, "Volume": v}, index=idx)
        if i == 1:
            df.iloc[-5, 4] = np.nan
        if i == 2:
            df[:] = np.nan
        if i == 3:
            df["Volume"] = np.nan
        out[t] = df
    return pd.concat(out, axis=1)


def test_the_bars_phasemap_left_give_the_same_file_as_a_download(monkeypatch, out):
    from phasemap import run as pm
    tmp, _ = out
    items = _items(12)
    monkeypatch.setattr(SR.data.yf, "download", _yahoo_answer)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr(SR.data, "_frame_age_days", lambda df, tz=None: 0)
    monkeypatch.setattr(pm, "load_symbols", lambda m: {
        it["symbol"]: {"yf": it["yf"], "name": it["name"], "sector": ""} for it in items})
    args = argparse.Namespace(tickers=None, limit=None, period="2y",
                              frames_out=str(tmp / "frames"))
    assert pm.run_market("asx", args, "2026-12-21", str(tmp / "pm"), now=ASKED) == pm.PUBLISHED

    def charts():
        return {p.name: p.read_bytes() for p in (tmp / "spec_charts" / "asx").iterdir()}
    own = SR.scan_market("asx", items=items, now=ASKED)
    own_charts = charts()
    # an hour later, past the close: the bars still date from before it
    handed = SR.load_frames(str(tmp / "frames"), "asx", now=ASKED + dt.timedelta(hours=1))
    monkeypatch.setattr(SR.data.yf, "download", lambda *a, **k: pytest.fail("asked Yahoo twice"))
    got = SR.scan_market("asx", items=items, **handed)
    own.pop("generated_at"), got.pop("generated_at")
    assert got == own and charts() == own_charts
    assert own["downloaded"] == 10 and own["forming_dropped"] == 10 and len(own["results"]) >= 5
    # a name that left the list since PhaseMap read it is not counted
    assert SR.scan_market("asx", items=items[:6], **handed)["downloaded"] == 4


def test_the_weekly_replay_measures_the_same_from_phasemaps_bars(monkeypatch, tmp_path):
    from phasemap.backtest import __main__ as pm, report
    from scanner import spec_backtest as sb
    items, bars = _items(12), str(tmp_path / "bars")
    monkeypatch.setattr(report, "__file__", str(tmp_path / "pm" / "backtest" / "report.py"))
    monkeypatch.setattr(sb, "__file__", str(tmp_path / "scanner" / "spec_backtest.py"))
    monkeypatch.setattr(sb, "REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(sb, "_today", lambda: "2026-12-21")
    monkeypatch.setattr(sb.universe, "load_universe", lambda m, full=True: items)
    monkeypatch.setattr(pm, "load_symbols", lambda m: {i["symbol"]: i for i in items})
    monkeypatch.setattr(SR.data.yf, "download", _yahoo_answer)
    monkeypatch.setattr("time.sleep", lambda s: None)

    def replay(*argv):
        assert sb.main(["--market", "asx", *argv]) == 0
        return [(tmp_path / f).read_bytes() for f in
                ("reports/specs_asx.md", "public/data/phasemap/stats/specs_asx.json")]
    own = replay()
    assert pm.main(["--market", "asx", "--frames-out", bars]) == 0
    monkeypatch.setattr(SR.data.yf, "download", lambda *a, **k: pytest.fail("asked Yahoo twice"))
    assert replay("--frames-in", bars) == own
    public = json.loads(own[1])
    assert public["priced"] == 10 and public["all"]["n"] >= 5


@pytest.mark.parametrize("left, names", [
    (None, None), (b"half a file", None), (config.SPEC_FRAMES_MAX_AGE_H + 0.1, None),
    (config.SPEC_FRAMES_MAX_AGE_H - 0.1, ["S0.AX"])])
def test_bars_that_are_missing_broken_or_old_mean_a_download(monkeypatch, tmp_path, left, names):
    """`left` = what the folder holds: nothing, junk, or bars this many hours old."""
    if isinstance(left, bytes):
        (tmp_path / "asx.pkl").write_bytes(left)
    elif left:
        at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=left)
        (tmp_path / "asx.pkl").write_bytes(pickle.dumps(
            {"fetched_at": at.isoformat(timespec="seconds"), "frames": {"S0.AX": _frame()}}))
    given = []

    def scan(m, limit=None, frames=None, now=None):
        given.append(frames)
        return {"market": m, "results": []}
    monkeypatch.setattr(SR, "scan_market", scan)
    monkeypatch.setattr(SR, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr("scanner.specgrad.update", lambda *a, **k: None)
    assert SR.main(["--market", "asx", "--frames-in", str(tmp_path)]) == 0
    assert [f and list(f) for f in given] == [names]


# -- one download a session ----------------------------------------------------

@pytest.mark.parametrize("now, session", [
    ("2026-12-22T05:39:00", "2026-12-21"), ("2026-12-22T05:40:00", "2026-12-22"),     # 16:40 Sydney
    ("2026-12-20T12:00:00", "2026-12-18"),                                            # a Sunday
    ("2026-12-28T12:00:00", "2026-12-24"), ("2026-12-29T06:00:00", "2026-12-29")])    # both shut days
def test_the_newest_finished_session(now, session):
    at = dt.datetime.fromisoformat(now + "+00:00")
    assert SR.newest_session("asx", at).isoformat() == session


@pytest.mark.parametrize("reads_to, argv, bars, rc, scans", [
    # the nightly behind a day's after-close run: PhaseMap carried, no bars
    ("today", [], False, 5, []),
    ("today", ["--no-download"], False, 5, []),
    ("before", [], False, 0, [None]),                       # still behind: downloaded
    (None, [], False, 0, [None]),                           # a file from before the field
    ("today", [], True, 0, [["S0.AX"]]),                    # bars handed over are always read
    # the after-close run reads what it was handed or nothing
    ("before", ["--no-download"], False, 5, []),
    ("before", ["--no-download"], True, 0, [["S0.AX"]])])
def test_a_list_that_reads_to_the_newest_session_is_not_downloaded_again(
        monkeypatch, tmp_path, reads_to, argv, bars, rc, scans):
    monkeypatch.setattr(SR, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(SR, "newest_session", lambda m: dt.date(2026, 12, 22))
    monkeypatch.setattr("scanner.specgrad.update", lambda *a, **k: None)
    day = {"today": "2026-12-22", "before": "2026-12-21", None: None}[reads_to]
    was = {"generated_at": "2026-12-22T17:20:00+11:00", "last_closed_bar": day, "results": [{"symbol": "S0"}]}
    (tmp_path / "asx_spec.json").write_text(json.dumps(was), encoding="utf-8")
    if bars:
        at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        (tmp_path / "asx.pkl").write_bytes(pickle.dumps({"fetched_at": at, "frames": {"S0.AX": _frame()}}))
    given = []
    monkeypatch.setattr(SR, "scan_market", lambda m, limit=None, frames=None, now=None: (
        given.append(frames and list(frames)) or {"market": m, "results": []}))
    assert SR.main(["--market", "all", "--frames-in", str(tmp_path), *argv]) == rc
    assert given == scans
    # A list found to be current says when it was looked at, and that is all that
    # moves. One that is left BEHIND says nothing: its age is the page's warning.
    now = json.loads((tmp_path / "asx_spec.json").read_text(encoding="utf-8"))
    looked = now.pop("checked_at", None)
    assert now == was and bool(looked) is (rc == 5 and reads_to == "today")
    if looked:
        ago = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(looked)
        assert dt.timedelta(minutes=-1) < ago < dt.timedelta(minutes=5)


def test_a_list_nobody_can_read_is_downloaded(monkeypatch, tmp_path):
    monkeypatch.setattr(SR, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr("scanner.specgrad.update", lambda *a, **k: None)
    seen = []
    monkeypatch.setattr(SR, "scan_market", lambda m, limit=None: seen.append(m) or {"results": []})
    for text in (None, "{", "[]"):
        if text is not None:
            (tmp_path / "asx_spec.json").write_text(text, encoding="utf-8")
        assert SR.main(["--market", "asx", "--frames-in", str(tmp_path)]) == 0
    assert seen == ["asx"] * 3


def test_by_hand_without_handed_over_bars_specs_always_scans(monkeypatch, tmp_path):
    monkeypatch.setattr(SR, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(SR, "newest_session", lambda m: dt.date(2026, 12, 22))
    monkeypatch.setattr("scanner.specgrad.update", lambda *a, **k: None)
    (tmp_path / "asx_spec.json").write_text('{"last_closed_bar": "2026-12-22"}', encoding="utf-8")
    monkeypatch.setattr(SR, "scan_market", lambda m, limit=None: None)
    assert SR.main(["--market", "asx"]) == 3


def test_the_floors_live_in_config():
    assert 0 < config.SPEC_MIN_COVERAGE < 1
    assert config.SPEC_MAX_DATA_AGE_DAYS >= 4, "must clear a long weekend"


def test_no_unreachable_C_grade_rank():
    """The minimum Specs score (volume 2 + breakout 2, both mandatory) grades
    B, so a C rank was dead code (REFINE200 #182)."""
    from scanner.grading import grade_from_points
    assert grade_from_points(4, config.SPEC_GRADE_CUTOFFS) == "B"
    assert set(SR.GRADE_RANK) == {"A+", "A", "B"}
