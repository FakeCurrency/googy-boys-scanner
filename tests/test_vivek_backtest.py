"""VIVEK walk-forward backtester — management lifecycle, metrics, replay smoke."""

import datetime as dt
import json
import sys
import time

import numpy as np
import pandas as pd
import pytest

from scanner import config, data
from scanner import vivek_backtest as bt
from scanner.vivek_journal import _snapshot

pytestmark = pytest.mark.risk


def _t(r, d, **kw):
    base = {"realized_r": r, "exit_date": d, "entry_type": "reclaim", "timeframe": "1D",
            "market": "asx", "direction": "long", "entry": 100.0, "stop": 96.0, "grade": "A+"}
    base.update(kw)
    return base


def test_metrics_winrate_profit_factor_drawdown():
    trades = [_t(2.0, "2024-01-05"), _t(-1.0, "2024-01-06"),
              _t(1.5, "2024-01-07"), _t(-1.0, "2024-01-08")]
    m = bt._metrics(trades)
    assert m["n"] == 4
    assert m["win_rate"] == 50.0
    assert m["profit_factor"] == pytest.approx(1.75)      # (2 + 1.5) / (1 + 1)
    assert m["total_r"] == pytest.approx(1.5)


def test_manage_bar_runs_the_5_0_rules_to_a_target_close():
    row = {"symbol": "X", "name": "X", "sector": "", "dir": "LONG",
           "grade": "A+", "entry_types": ["reclaim"]}
    plan = {"armed": True, "entry_trigger": "reclaim", "trigger_bar": "d",
            "stop": 96.0, "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "scale": [0.25, 0.5, 0.15]}
    tr = _snapshot(row, "1D", plan, "asx", 100.0, "2024-01-02")
    assert tr["entry"] == 100.0 and tr["risk"] == pytest.approx(4.0)

    bt._manage_bar(tr, 107, 99, 106, "2024-01-03", None, False)     # TP1
    assert tr["tp1_hit"] and tr["stop"] == pytest.approx(100.0)     # SL → break-even
    bt._manage_bar(tr, 121, 110, 120, "2024-01-04", None, False)    # TP2 + TP3
    assert tr["tp2_hit"] and tr["tp3_hit"] and tr["stop"] == pytest.approx(106.0)
    bt._manage_bar(tr, 108, 105, 106, "2024-01-05", None, True)     # trailed stop hit
    assert tr["status"] == "closed"
    assert tr["realized_r"] == pytest.approx(2.75, abs=1e-3)        # 0.25·1.5 + 0.5·3 + 0.15·5 + 0.10·1.5
    assert tr["exit_reason"] == "target"


def test_manage_bar_is_pessimistic_stop_before_target():
    # a bar whose range spans BOTH the stop and TP1 must resolve as the stop
    row = {"symbol": "X", "name": "X", "sector": "", "dir": "LONG",
           "grade": "A+", "entry_types": ["reclaim"]}
    plan = {"armed": True, "entry_trigger": "reclaim", "stop": 96.0,
            "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "scale": [0.25, 0.5, 0.15]}
    tr = _snapshot(row, "1D", plan, "asx", 100.0, "2024-01-02")
    bt._manage_bar(tr, 107, 95, 100, "2024-01-03", None, False)     # high≥TP1 AND low≤stop
    assert tr["status"] == "closed" and tr["exit_reason"] == "stop"
    assert tr["realized_r"] < 0


def test_replay_symbol_smoke_does_not_crash():
    np.random.seed(1)
    n = 400
    idx = pd.date_range("2018-01-01", periods=n, freq="B")
    px = 100 * np.cumprod(1 + np.random.normal(0, 0.012, n))
    df = pd.DataFrame({"Open": px, "High": px * 1.01, "Low": px * 0.99,
                       "Close": px, "Volume": 1e6}, index=idx)
    trades = bt.replay_symbol(df, "asx", "RND", "Random", "Materials")
    assert isinstance(trades, list)
    for t in trades:                                       # any trades must be well-formed
        assert t["status"] == "closed" and t["timeframe"] in bt.TIMEFRAMES
        assert t.get("realized_r") is not None


# ── portfolio-level simulation (bot book rules applied chronologically) ──────

def _sim_trade(sym, entry_date, exit_date, r=1.0, sector="secA", **kw):
    t = {"symbol": sym, "market": "asx", "grade": "A+", "entry_type": "reclaim",
         "direction": "long", "timeframe": "1W", "sector": sector, "level_tf": "weekly",
         "entry": 100, "stop": 96, "entry_date": entry_date, "exit_date": exit_date,
         "exit_reason": "target", "realized_r": r}
    t.update(kw)
    return t


def test_portfolio_sim_slot_cap():
    # The sim's per-market share of the global cap: 60 // 3 markets = 20 slots
    # (was 30 // 3 = 10 until the 2026-09-27 resize). Two over, two skipped.
    trades = [_sim_trade(f"S{i}", "2026-01-05", "2026-02-01", sector=f"sec{i}")
              for i in range(22)]
    r = bt.portfolio_sim(trades)
    assert r["taken"] == 20 and r["skipped"]["book_full"] == 2
    assert r["peak_open"] == 20
    assert r["eligible"]["n"] == 22 and r["portfolio"]["n"] == 20


def test_portfolio_sim_slots_free_after_exit():
    trades = [_sim_trade("AAA", "2026-01-05", "2026-01-20"),
              _sim_trade("BBB", "2026-01-25", "2026-02-10", sector="secB")]
    r = bt.portfolio_sim(trades)
    assert r["taken"] == 2 and not r["skipped"]


def test_portfolio_sim_one_per_symbol_and_sector_cap():
    trades = ([_sim_trade("AAA", "2026-01-05", "2026-03-01"),
               _sim_trade("AAA", "2026-01-12", "2026-03-01")] +      # dup while open
              [_sim_trade(f"M{i}", "2026-01-05", "2026-03-01", sector="materials")
               for i in range(7)])                                    # 7th materials blocked (cap 6)
    r = bt.portfolio_sim(trades)
    assert r["skipped"]["dup_symbol"] == 1
    assert r["skipped"]["sector_cap"] == 1


def test_portfolio_sim_cooldown_after_stop_out():
    trades = [_sim_trade("AAA", "2026-01-05", "2026-01-10", r=-1.0, exit_reason="stop"),
              _sim_trade("AAA", "2026-01-13", "2026-02-01"),          # 3d later — blocked
              _sim_trade("AAA", "2026-02-05", "2026-03-01")]          # past cooldown — ok
    r = bt.portfolio_sim(trades)
    assert r["skipped"]["cooldown"] == 1 and r["taken"] == 2


def test_portfolio_sim_filters_non_bot_trades():
    # 2026-09-21: grade A is bot-eligible now (VIVEK_BOT_GRADES); B+ is not,
    # a retest sits in no cell, a 1W BREAK does, and shorts stay out.
    trades = [_sim_trade("AAA", "2026-01-05", "2026-02-01", grade="B+"),
              _sim_trade("BBB", "2026-01-05", "2026-02-01", entry_type="retest"),
              _sim_trade("CCC", "2026-01-05", "2026-02-01", direction="short"),
              _sim_trade("DDD", "2026-01-05", "2026-02-01"),
              _sim_trade("EEE", "2026-01-05", "2026-02-01", grade="A"),
              _sim_trade("FFF", "2026-01-05", "2026-02-01", entry_type="break")]
    r = bt.portfolio_sim(trades)
    assert r["eligible"]["n"] == 3 and r["taken"] == 3


def test_portfolio_sim_legacy_trades_without_entry_date():
    r = bt.portfolio_sim([{"symbol": "AAA", "grade": "A+",
                                       "entry_type": "reclaim", "direction": "long",
                                       "market": "asx", "exit_date": "2026-01-10"}])
    assert "note" in r


def test_a_runner_still_open_at_the_end_says_so():
    """TP1 booked, 75% still riding on the last bar: `exit_reason` keeps the 5.0
    label, `closed_by` says it is a mark, and the hold is counted."""
    row = {"symbol": "X", "name": "X", "sector": "", "dir": "LONG",
           "grade": "A+", "entry_types": ["reclaim"]}
    plan = {"armed": True, "entry_trigger": "reclaim", "stop": 96.0,
            "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "scale": [0.25, 0.5, 0.15]}
    tr = _snapshot(row, "1D", plan, "asx", 100.0, "2024-01-02")
    bt._manage_bar(tr, 107, 101, 106, "2024-01-03", None, False)
    bt._manage_bar(tr, 109, 107, 108, "2024-01-09", None, True)
    assert (tr["exit_reason"], tr["closed_by"], tr["hold_days"]) == ("trail", "eod", 7)
    assert tr["exits"][-1]["reason"] == "eod" and tr["booked_pct"] == 1.0


def test_portfolio_sim_same_day_ties_go_in_the_bots_cell_walk():
    """1W before 1D whatever order the list is in: the trade that happened to
    close first used to win the slot, which is known only afterwards."""
    slow = _sim_trade("AAA", "2026-01-05", "2026-03-01", timeframe="1W", r=2.0)
    fast = _sim_trade("AAA", "2026-01-05", "2026-01-20", timeframe="1D", entry_type="break", r=-1.0)
    for order in ([slow, fast], [fast, slow]):
        r = bt.portfolio_sim(order)
        assert r["taken"] == 1 and r["portfolio"]["total_r"] == 2.0


@pytest.mark.parametrize("market,now,newest", [
    ("asx", "2026-12-02T05:39", "2026-12-01"),        # 16:39 Sydney: final at 16:40
    ("asx", "2026-12-02T05:40", "2026-12-02"),
    ("nasdaq", "2026-12-02T21:29", "2026-12-01"),     # 16:29 New York: final at 16:30
    ("nasdaq", "2026-12-02T21:30", "2026-12-02"),
    ("crypto", "2026-12-02T23:59", "2026-12-01"),
    ("crypto", "2026-12-03T00:00", "2026-12-02")])
def test_a_replay_never_reads_a_bar_still_forming(market, now, newest):
    """The frame holds today's bar and, as Coinbase served it, tomorrow's."""
    df = pd.DataFrame({"Close": [1.0, 2.0, 3.0]}, index=pd.date_range("2026-12-01", periods=3))
    out = bt.drop_forming_bars(df, market, dt.datetime.fromisoformat(now + "+00:00"))
    assert str(out.index[-1].date()) == newest


def test_a_bar_that_turned_final_during_the_replay_is_still_left_out(monkeypatch):
    """Both replays price through fetch_market_frames and then run for minutes.
    A fetch begun at 16:35 Sydney holds the part-day bar whatever the clock says
    by the time a name is replayed, so the clock is read before the fetch."""
    df = pd.DataFrame({"Close": [1.0, 2.0, 3.0]}, index=pd.date_range("2026-12-01", periods=3))
    seen = {}

    def fetch(mk, tickers, **k):
        seen["fetched"] = dt.datetime.now(dt.timezone.utc)
        time.sleep(0.01)
        return {t: df for t in tickers}, {}
    monkeypatch.setattr(data, "fetch", fetch)
    monkeypatch.setattr(bt, "drop_forming_bars",
                        lambda df, mk, now: seen.update({mk: now}) or df.iloc[:-2])
    for mk in config.MARKETS:
        frames, _ = bt.fetch_market_frames(mk, [{"yf": "X", "symbol": "X"}], "5y")
        assert len(frames["X"]) == 1 and seen[mk] <= seen["fetched"], mk


# ── a starved download never replaces the evidence ───────────────────────────

@pytest.fixture
def walk_forward(monkeypatch, tmp_path):
    """run(day, priced, *argv): one process over a stubbed replay, `priced`
    names of 60 a market (60 when not given). -> (published symbols, coverage)"""
    out = tmp_path / "vivek_backtest.json"

    def run(day, priced, *argv):
        monkeypatch.setattr(bt, "run_market_trades", lambda mk, limit, period, *a: (
            [_sim_trade(f"{mk} {day}", "2026-01-05", "2026-02-01", market=mk)],
            {"symbols": 60, "priced": priced.get(mk, 60), "period": period, "generated_at": day}))
        monkeypatch.setattr(sys, "argv", ["vivek_backtest", "--period", "5y", "--out", str(out), *argv])
        bt.main()
        report = json.loads(out.read_text(encoding="utf-8"))
        return {t["symbol"] for t in report["trades"]}, report["coverage"]
    yield run
    bt.set_fx_path(bt.OUT_FILE)


def test_a_starved_market_keeps_its_last_good_replay(walk_forward, capsys):
    """29 Nov 2026: Yahoo returned 23 of the 60 ASX names, and their -0.35R a
    trade replaced the -0.24R of the week before."""
    walk_forward("22 Nov", {})
    got, cov = walk_forward("29 Nov", {"asx": 23})
    assert got == {"asx 22 Nov", "nasdaq 29 Nov", "crypto 29 Nov"}
    assert (cov["asx"]["kept"], cov["asx"]["priced"], cov["asx"]["generated_at"]) == (True, 60, "22 Nov")
    assert "::warning::walk-forward [asx]: 23 of 60 names had data" in capsys.readouterr().out
    got, cov = walk_forward("6 Dec", {"asx": 45})              # at the floor
    assert "asx 6 Dec" in got and "kept" not in cov["asx"]


def test_a_streamed_run_keeps_last_months_market_under_its_own_date(walk_forward):
    """The monthly run writes the file once per market, so by the ASX leg the
    file's own date is the NASDAQ leg's, minutes old."""
    for day, asx in (("1 Nov", 60), ("1 Dec", 20)):
        for mk in ("nasdaq", "asx"):
            got, cov = walk_forward(day, {"asx": asx}, "--merge", "--market", mk)
    assert got == {"nasdaq 1 Dec", "asx 1 Nov"}
    assert (cov["asx"]["kept"], cov["asx"]["generated_at"]) == (True, "1 Nov")


@pytest.mark.parametrize("before,argv", [
    (None, ()),                                   # the first run
    ({"asx": 20}, ()),                            # last week's was thinner still
    ({}, ("--period", "10y"))])                   # another period is another test
def test_a_thin_replay_is_published_when_there_is_no_better_one(walk_forward, before, argv):
    if before is not None:
        walk_forward("22 Nov", before)
    got, cov = walk_forward("29 Nov", {"asx": 23}, *argv)
    assert "asx 29 Nov" in got and "kept" not in cov["asx"]
