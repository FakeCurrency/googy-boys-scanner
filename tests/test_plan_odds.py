"""How often a trade like this wins (owner, 2026-12-25): DISPLAY ONLY, and the walls that keep it so.

scanner/plan_odds.py says how many in 100 plans of a shape make money, reach target 1 or hit the stop first. It
passed the test of docs/DECISIONS_2026-10-14.md ("which setups pay best?") on 18,812 setups it had never seen; no
rule for which setups PAY best did, so nothing here marks or colours a row. Held here: the formula gives the numbers
the test judged; a row the test never judged gets no odds; and nothing in the trade path can reach any of it.
Coins, and plans with a stop more than 25% away, sat their own tests the same day (the next section of that doc):
a chance that failed on a market is left out there, and a coin gets its own calendar, fee and volume unit.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

import numpy as np
import pandas as pd
import pytest

from scanner import config, output, plan_odds, scan
from scanner import run as runmod

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLOCK = "2026-12-23T17:20:00+11:00"          # after the ASX bar is final, so no bar is dropped
LAST = "2026-12-23"


def frame(day_range=0.02, n=300, price=10.0, volume=1_000_000, last=LAST):
    """A flat share that swings ``day_range`` of its price every day."""
    days = pd.bdate_range(end=last, periods=n)
    close = np.full(n, price)
    return pd.DataFrame({"Open": close, "High": close * (1 + day_range / 2), "Low": close * (1 - day_range / 2),
                         "Close": close, "Volume": np.full(n, float(volume))}, index=days)


def row(symbol="AAA", **over):
    return {"symbol": symbol, "dir": "LONG", "grade": "A+", "grade_raw": "A+", "armed": True, "headline_tf": "1W",
            "is_product": False, "price": 10.0, "stop": 9.2, "tp1": 10.6, "entry": 9.7, **over}


def scan_of(rows):
    return {"market": "asx", "generated_at": CLOCK, "results": rows}


def universe(rows):
    return [{"symbol": r["symbol"], "yf": r["symbol"] + ".AX"} for r in rows]


# ── the formula ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("stop, t1, move, market, win, first, hit", [
    (8.0, 6.0, 0.020, "asx", 0.552257, 0.178651, 0.362831),
    (5.0, 12.0, 0.035, "nasdaq", 0.363083, 0.592348, 0.222517),
    (20.0, 3.0, 0.060, "asx", 0.724499, 0.094419, 0.845955),
    (12.0, 30.0, 0.015, "nasdaq", 0.537843, 0.022418, 0.002),
    (15.0, 20.0, 0.060, "crypto", 0.456078, 0.423387, 0.326519),
    (45.0, 50.0, 0.080, "crypto", 0.458883, 0.091090, 0.151386),
])
def test_the_chances_are_the_ones_the_test_judged(stop, t1, move, market, win, first, hit):
    got = plan_odds.chances(stop, t1, move, market)
    assert (got["win"], got["t1"], got["stop"]) == pytest.approx((win, hit, first), abs=2e-6)


def test_nearer_targets_are_hit_more_often_and_nothing_else_is_promised():
    near, far = (plan_odds.chances(8, t1, 0.02, "asx") for t1 in (3, 15))
    assert near["t1"] > far["t1"] and near["stop"] < far["stop"]
    for x in (near, far):
        assert 0 < x["t1"] + x["stop"] <= 1 and 0 < x["win"] < 1


@pytest.mark.parametrize("bad", [(0, 5, 0.02), (5, 0, 0.02), (5, 5, 0), (float("nan"), 5, 0.02), (None, 5, 0.02),
                                 (5, "6", 0.02), (5, float("inf"), 0.02)])
def test_a_plan_with_no_shape_has_no_chances(bad):
    assert plan_odds.chances(*bad, "asx") is None and plan_odds.chances(*bad, "crypto") is None
    assert plan_odds.chances(5, 5, 0.02, "lse") is None


# ── which rows are judged ────────────────────────────────────────────────────

def test_an_ordinary_armed_a_plus_long_is_judged():
    got = plan_odds.for_row(row(), frame(), "asx")
    said = plan_odds.chances(8.0, 6.0, 0.02, "asx")
    assert got.pop("day") == LAST and got == pytest.approx(said, abs=1e-9)


@pytest.mark.parametrize("why, over", [
    ("a short", {"dir": "SHORT"}), ("a grade the scan did not earn today", {"grade_raw": "B+"}),
    ("no raw grade", {"grade_raw": None}), ("nothing armed", {"armed": False}), ("a 4-hour plan", {"headline_tf": "4H"}),
    ("a fund or a listed product", {"is_product": True}), ("a stop past 80%", {"stop": 1.9, "tp1": 16.0}),
    ("a stop inside 1%", {"stop": 9.95}), ("target 1 inside 1%", {"tp1": 10.05}),
    ("target 1 under a quarter of the risk", {"stop": 7.6, "tp1": 10.5}), ("no target", {"tp1": None}),
    ("a price that is not a number", {"price": float("nan")}),
    ("bars that do not end on the close it was graded on", {"price": 10.3}),
])
def test_a_row_the_test_never_judged_gets_no_odds(why, over):
    assert plan_odds.for_row(row(**over), frame(), "asx") is None, why


def test_the_range_is_14_days_the_turnover_20_and_the_wild_day_a_year():
    lively = frame(0.01)
    lively.iloc[-14:, [1, 2]] = [10.3, 9.7]                 # 1% a day all year, 6% for the last 14 days
    assert plan_odds.for_row(row(), lively, "asx")["t1"] == pytest.approx(0.551695, abs=1e-4)
    thin = frame()
    thin.iloc[-20:, 4] = 20_000.0
    assert plan_odds.for_row(row(), thin, "asx") is None
    old = frame()
    old.iloc[:20] = old.iloc[:20] / 5                       # a five-fold jump 280 bars back is out of the year
    assert plan_odds.for_row(row(), old, "asx") is not None


def test_a_price_held_still_gets_no_odds():
    """A takeover target sits at the bid: the formula would call its far target a likely win."""
    assert plan_odds.chances(8.0, 30.0, 0.005, "asx")["win"] > 0.6
    assert plan_odds.for_row(row(tp1=13.0), frame(0.005), "asx") is None
    assert plan_odds.for_row(row(tp1=13.0), frame(0.011), "asx") is not None and config.ODDS_MIN_DAY_RANGE == 0.01


def test_a_share_the_test_never_judged_gets_no_odds():
    assert plan_odds.for_row(row(), frame(n=250), "asx") is None, "under a year of prices before the day"
    assert plan_odds.for_row(row(), frame(n=251), "asx") is not None
    assert plan_odds.for_row(row(), frame(volume=20_000), "asx") is None, "turnover under the floor"
    quiet = frame()
    quiet.iloc[-1, quiet.columns.get_loc("Volume")] = 0
    assert plan_odds.for_row(row(), quiet, "asx") is None, "it did not trade that day"
    wild = frame()
    wild.iloc[:200] = wild.iloc[:200] / 5             # a five-fold jump inside the year
    assert plan_odds.for_row(row(), wild, "asx") is None
    assert plan_odds.for_row(row(), None, "asx") is None
    cheap = frame(price=0.04, volume=100_000_000)
    assert plan_odds.for_row(row(price=0.04, stop=0.0368, tp1=0.0424), cheap, "asx") is None, "under the price floor"


def test_a_far_stop_is_judged_to_80_percent_and_says_only_what_passed_there():
    """The second test, 25 Dec: on the ASX only "makes money" passed for a stop more than 25% away."""
    far = row(stop=6.0, tp1=14.0)
    said = plan_odds.chances(40.0, 40.0, 0.02, "asx")
    assert plan_odds.for_row(far, frame(), "asx") == {"day": LAST, "win": pytest.approx(said["win"], abs=1e-9)}
    assert set(plan_odds.for_row(far, frame(), "nasdaq")) == {"day", "win", "t1", "stop"}
    assert set(plan_odds.for_row(row(stop=7.5, tp1=12.5), frame(), "asx")) == {"day", "win", "t1", "stop"}, "25% is near"
    assert set(plan_odds.for_row(row(stop=7.49, tp1=12.6), frame(), "asx")) == {"day", "win"}, "past it is far"


# ── a coin ───────────────────────────────────────────────────────────────────

def coin(volume=5_000_000, price=0.002, n=300, last="2026-12-24"):
    """Daily bars in UTC days, weekends too; a coin's volume is dollars already."""
    f = frame(0.06, n, price, volume, last)
    f.index = pd.date_range(end=last, periods=n)
    return f


def coin_row(symbol="PUMP", **over):
    return row(symbol, price=0.002, stop=0.0017, tp1=0.0024, **over)


def test_a_coin_is_read_on_its_own_calendar_fee_and_volume():
    said = plan_odds.chances(15.0, 20.0, 0.06, "crypto")
    got = plan_odds.for_row(coin_row(), coin(), "crypto")
    assert got == {"day": "2026-12-24", "win": pytest.approx(said["win"], abs=1e-6), "stop": pytest.approx(said["stop"], abs=1e-6)}, \
        "target 1 failed its test on coins with a near stop, so it is left out"
    far = plan_odds.for_row({**coin_row(), "stop": 0.0007, "tp1": 0.0034}, coin(), "crypto")
    assert set(far) == {"day", "win", "t1", "stop"}
    assert plan_odds.for_row(coin_row(), coin(volume=2_900_000), "crypto") is None, "US$3m a day, and the volume is dollars"
    assert plan_odds.DAYS_HELD == {"asx": 21.0, "nasdaq": 21.0, "crypto": 28.0}
    assert plan_odds.FEES == {"asx": 0.0014, "nasdaq": 0.0010, "crypto": 0.0028}
    for mk, fee in plan_odds.FEES.items():
        assert fee == pytest.approx(2 * (config.VIVEK_COMMISSION_BPS[mk] + config.VIVEK_SLIPPAGE_BPS[mk]) / 1e4), "the replay's round trip"


def test_a_coin_worth_almost_nothing_is_read_too():
    """The scan rounds a row's price to 8 places: 0.0000041237 is published as 0.00000412."""
    tiny = {**coin_row(), "price": 0.00000412, "stop": 0.0000035, "tp1": 0.0000050}
    assert plan_odds.for_row(tiny, coin(price=0.0000041237), "crypto") is not None
    assert plan_odds.for_row(tiny, coin(price=0.0000041500), "crypto") is None, "another day's close"


def test_a_coin_scan_drops_the_day_still_forming_and_stamps_what_passed():
    rows = [coin_row("AAA"), {**coin_row("BBB"), "stop": 0.0007, "tp1": 0.0034}, coin_row("CCC", dir="SHORT")]
    running = coin(last="2026-12-25")
    running.iloc[-1, :4] = 0.003                                  # today's UTC bar, a few hours old
    vk = {"market": "crypto", "generated_at": "2026-12-25T03:24:08+00:00", "results": rows}
    got = plan_odds.for_scan(vk, {f"{r['symbol']}-USD": running for r in rows},
                             [{"symbol": r["symbol"], "yf": f"{r['symbol']}-USD"} for r in rows], "crypto")
    assert {k: sorted(v) for k, v in got.items()} == {"AAA": ["s", "w"], "BBB": ["s", "t", "w"]}
    assert got["AAA"] == {"w": 46, "s": 42}


def test_a_coin_is_held_to_the_clock_not_to_the_other_coins():
    """Yahoo serves a coin's closed UTC day about 7 hours late, so all morning it is a day behind an exchange coin."""
    rows = [coin_row("BINANCE"), coin_row("YAHOO"), coin_row("STALE")]
    frames = {f"{s}-USD": coin(last=d) for s, d in (("BINANCE", "2026-12-24"), ("YAHOO", "2026-12-23"), ("STALE", "2026-12-22"))}
    uni = [{"symbol": r["symbol"], "yf": f"{r['symbol']}-USD"} for r in rows]

    def on(rows):
        return set(plan_odds.for_scan({"generated_at": "2026-12-25T03:24:08+00:00", "results": rows}, frames, uni, "crypto"))
    assert on(rows) == {"BINANCE", "YAHOO"}
    assert on(rows[1:2]) == {"YAHOO"} and on(rows[2:]) == set(), "a lone coin on bars days old gets none"


# ── a whole scan ─────────────────────────────────────────────────────────────

def _twenty():
    rows = [row(f"S{i:02d}") for i in range(20)]
    return rows, {r["symbol"] + ".AX": frame(0.012 + 0.001 * i) for i, r in enumerate(rows)}


def test_every_judged_row_of_a_scan_gets_its_three_chances_in_100():
    rows, frames = _twenty()
    rows += [row("SHORT", dir="SHORT"), row("NOBARS")]
    frames["SHORT.AX"] = frame()
    out = plan_odds.for_scan(scan_of(rows), frames, universe(rows), "asx")
    assert set(out) == {f"S{i:02d}" for i in range(20)}
    x = plan_odds.for_row(rows[3], frames["S03.AX"], "asx")
    assert out["S03"] == {"w": round(100 * x["win"]), "t": round(100 * x["t1"]), "s": round(100 * x["stop"])}
    assert out["S00"]["s"] < out["S19"]["s"], "the wilder share meets the same stop more often"


def test_a_market_the_test_had_none_of_has_no_odds():
    rows, frames = _twenty()
    assert plan_odds.for_scan(scan_of(rows), frames, universe(rows), "lse") == {}
    assert set(config.ODDS_SHOWN) == set(config.MARKETS), "a new market gets none until it has sat the test"


def test_odd_bars_cost_only_their_own_row():
    rows, frames = _twenty()
    frames["S00.AX"] = frames["S00.AX"].drop(columns="Volume")
    frames["S01.AX"] = frames["S01.AX"].reset_index(drop=True)
    del frames["S02.AX"]
    out = plan_odds.for_scan(scan_of(rows), frames, universe(rows), "asx")
    assert len(out) == 17 and not {"S00", "S01", "S02"} & set(out)


@pytest.mark.parametrize("behind", [1, 11, 19])
def test_a_share_whose_bars_end_sooner_is_left_out_however_many_there_are(behind):
    """A mostly cached scan: the rows on the newest bars keep their odds, never the stale ones."""
    rows, frames = _twenty()
    for i in range(behind):
        frames[f"S{i:02d}.AX"] = frame(0.012 + 0.001 * i, last="2026-12-22")
    out = plan_odds.for_scan(scan_of(rows), frames, universe(rows), "asx")
    assert set(out) == {f"S{i:02d}" for i in range(behind, 20)}


def test_a_bar_still_forming_is_not_read():
    """At noon the row is graded on yesterday's close, so the odds are worked out from the bars up to it."""
    rows, frames = _twenty()
    for f in frames.values():
        f.iloc[-1] = [10.0, 13.0, 9.0, 12.5, 5_000_000.0]            # today, half done
    out = plan_odds.for_scan({**scan_of(rows), "generated_at": "2026-12-23T12:10:00+11:00"}, frames, universe(rows), "asx")
    calm = {k: f.iloc[:-1] for k, f in frames.items()}
    assert len(out) == 20 and out["S05"]["w"] == round(100 * plan_odds.for_row(rows[5], calm["S05.AX"], "asx")["win"])


# ── the published copy, and only that ────────────────────────────────────────

def test_the_published_copy_carries_them_and_the_rows_the_bot_reads_do_not():
    rows, frames = _twenty()
    vk = {**scan_of(rows), "prices": {}, "price_age": {}}
    vk["plan_odds"] = plan_odds.for_scan(vk, frames, universe(rows), "asx")
    before = json.dumps(vk["results"], sort_keys=True)
    pub = scan.published(vk, "asx", {}, {})
    assert json.dumps(vk["results"], sort_keys=True) == before and not any("odds" in r for r in vk["results"])
    assert "plan_odds" not in pub and all(set(r["odds"]) == {"w", "t", "s"} for r in pub["results"])
    summary, detail = output.split_vivek(pub)
    assert summary["results"][0]["odds"] == pub["results"][0]["odds"] and "odds" not in json.dumps(detail)
    for none in ({}, None):
        assert "odds" not in json.dumps(scan.published({**vk, "plan_odds": none}, "asx", {}, {}))


@pytest.fixture()
def one_market_run(tmp_path, monkeypatch):
    """run.main() for the ASX with the network and the heavy layers stubbed out; what the bot was handed is kept."""
    rows, frames = _twenty()
    uni = [{**u, "name": u["symbol"], "sector": ""} for u in universe(rows)]
    seen: dict = {}
    kept = {k: f.copy(deep=True) for k, f in frames.items()}
    monkeypatch.setattr(runmod, "load_universe", lambda m, full=True: [dict(u) for u in uni])
    monkeypatch.setattr(runmod, "identity_kwargs", lambda *a, **k: {})
    monkeypatch.setattr(runmod, "fetch", lambda m, t, **k: (dict(frames), {}))
    monkeypatch.setattr(runmod, "merge_with_cache", lambda m, fresh, t, **k: (dict(fresh), {"fresh": 20, "reused": 0}))
    monkeypatch.setattr(runmod, "tag_sources", lambda *a, **k: None)
    monkeypatch.setattr(runmod, "_scan_health", lambda *a, **k: 0)
    monkeypatch.setattr(runmod, "download", lambda *a, **k: {})
    monkeypatch.setattr(scan, "scan_vivek_market", lambda market_key, **kw: {
        "market": market_key, "schema_version": config.VIVEK_SCHEMA_VERSION, "generated_at": CLOCK, "scanned": 20,
        "universe_size": 20, "results": rows, "prices": {}, "price_age": {}})
    from scanner import funnelhistory, history_archive, sectors
    from scanner.broker import vivek_run
    monkeypatch.setattr(funnelhistory, "append", lambda *a, **k: None)
    monkeypatch.setattr(history_archive, "update", lambda *a, **k: {})
    monkeypatch.setattr(sectors, "fetch", lambda: {"markets": {"asx": {"sectors": []}, "us": {"sectors": []}}})
    monkeypatch.setattr(sectors, "enrich", lambda *a, **k: None)
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", True)

    def bot(*a, **k):
        seen["said"] = json.dumps([a[1], a[3], k], default=str)
        seen["untouched"] = a[3] == uni and all(a[2][t].equals(f) and a[2][t].attrs == f.attrs for t, f in kept.items())
        return {"open": []}
    monkeypatch.setattr(vivek_run, "run_market", bot)
    monkeypatch.setattr(sys, "argv", ["scanner.run", "--market", "asx", "--out", str(tmp_path)])
    return tmp_path, seen


def test_a_scan_publishes_them_and_hands_the_bot_none(one_market_run, capsys):
    out, seen = one_market_run
    runmod.main()
    pub = json.loads((out / "asx_vivek.json").read_text(encoding="utf-8"))
    assert sum("odds" in r for r in pub["results"]) == 20 and "odds" not in seen["said"]
    assert seen["untouched"], "the bot reads the same frames and universe: nothing may be written into them"
    said = capsys.readouterr().out
    assert "  odds: on 20 of 20 rows" in said
    said.encode("ascii")


@pytest.mark.parametrize("stop, tp1, keys", [(0.0017, 0.0024, {"w", "s"}), (0.0007, 0.0034, {"w", "t", "s"})])
def test_a_crypto_run_publishes_the_coins_number_less_what_failed(one_market_run, monkeypatch, stop, tp1, keys):
    out, seen = one_market_run
    monkeypatch.setattr(runmod, "load_universe", lambda m, full=True: [{"symbol": "PUMP", "yf": "PUMP-USD", "name": "PUMP", "sector": ""}])
    monkeypatch.setattr(runmod, "fetch", lambda m, t, **k: ({"PUMP-USD": coin()}, {}))
    monkeypatch.setattr(scan, "scan_vivek_market", lambda market_key, **kw: {
        "market": market_key, "schema_version": config.VIVEK_SCHEMA_VERSION, "generated_at": "2026-12-25T03:24:08+00:00", "scanned": 1,
        "universe_size": 1, "results": [{**coin_row(), "stop": stop, "tp1": tp1}], "prices": {}, "price_age": {}})
    from scanner.broker import vivek_run
    monkeypatch.setattr(vivek_run, "run_market", lambda *a, **k: seen.update(said=json.dumps([a[1], a[3], k], default=str)) or {"open": []})
    monkeypatch.setattr(sys, "argv", ["scanner.run", "--market", "crypto", "--out", str(out)])
    runmod.main()
    assert [set(r["odds"]) for r in json.loads((out / "crypto_vivek.json").read_text(encoding="utf-8"))["results"]] == [keys]
    assert "odds" not in seen["said"], "the bot is handed no chance on a coin either"


def test_when_they_break_the_scan_and_the_bot_go_on_without_them(one_market_run, monkeypatch, capsys):
    out, seen = one_market_run

    def boom(*a, **k):
        raise RuntimeError("no odds today")
    monkeypatch.setattr(plan_odds, "for_scan", boom)
    runmod.main()
    pub = json.loads((out / "asx_vivek.json").read_text(encoding="utf-8"))
    assert len(pub["results"]) == 20 and "odds" not in json.dumps(pub) and seen
    assert "WARNING plan odds skipped: RuntimeError: no odds today" in capsys.readouterr().out


def test_a_broken_file_does_not_cost_the_scan_either(one_market_run, monkeypatch, capsys):
    """run.py imports it inside the same try: a file that cannot be imported is one more way to have no odds."""
    out, seen = one_market_run
    monkeypatch.setitem(sys.modules, "scanner.plan_odds", None)
    monkeypatch.delattr(sys.modules["scanner"], "plan_odds")
    runmod.main()
    assert "odds" not in (out / "asx_vivek.json").read_text(encoding="utf-8") and seen["untouched"]
    assert "WARNING plan odds skipped: " in capsys.readouterr().out


# ── the fence, both ways ─────────────────────────────────────────────────────

def _trade_path():
    return sorted((ROOT / "scanner" / "broker").rglob("*.py")) + [ROOT / "scanner" / f for f in (
        "vivek.py", "vivek_journal.py", "conviction.py", "confluence_alert.py", "sectorcache.py", "time_stop.py",
        "vivek_backtest.py", "vivek_parity.py")] + [ROOT / "scripts" / "morning_plays.py"]


def test_FENCE_nothing_in_the_trade_path_names_them():
    """A win chance the bot could read would be a trade rule nobody approved."""
    for path in _trade_path():
        code = "\n".join(line.split("#", 1)[0] for line in path.read_text(encoding="utf-8").splitlines())
        for word in ("plan_odds", "ODDS_", '"odds"', "'odds'"):
            assert word not in code, f"{path.name} names {word}: which trades are taken is the owner's call"


def test_FENCE_only_the_runner_imports_them_and_scan_py_only_stamps():
    users = [p for p in (ROOT / "scanner").rglob("*.py") if p.name != "plan_odds.py"
             and "plan_odds" in p.read_text(encoding="utf-8")]
    assert {p.relative_to(ROOT / "scanner").as_posix() for p in users} == {"run.py", "scan.py", "config.py"}
    src = (ROOT / "scanner" / "scan.py").read_text(encoding="utf-8")
    assert "import plan_odds" not in src and src.count('vk.get("plan_odds")') == 1
    body = src[src.index("def published("):src.index("def _finalize_vivek(")]
    assert 'vk.get("plan_odds")' in body, "only the published copy is stamped"


def test_FENCE_they_read_no_rule_of_the_bots_and_import_none_of_it():
    src = (ROOT / "scanner" / "plan_odds.py").read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]
    assert "VIVEK_" not in code and "broker" not in code and "journal" not in code
    names = {w for w in re.findall(r"config\.([A-Z_0-9]+)", code)}
    # MARKETS only says what unit a market's volume is in.
    assert names and all(n.startswith("ODDS_") or n in ("TRADEABLE_GRADES", "MARKETS") for n in names), names
    assert re.findall(r"config\.MARKETS\S*", code) == ["config.MARKETS[market_key].volume_is_usd"]


def test_the_floors_are_the_ones_the_test_used():
    """They stay as they were at the test: moving a bot floor must not move which rows get odds."""
    assert config.ODDS_MIN_PRICE == {"asx": 0.05, "nasdaq": 1.0, "crypto": 0.0}
    assert config.ODDS_MIN_TURNOVER == {"asx": 250_000, "nasdaq": 2_000_000, "crypto": 3_000_000}
    assert config.ODDS_FAR_STOP_PCT == 80.0
    assert (config.ODDS_STOP_PCT, config.ODDS_T1_MIN_PCT, config.ODDS_T1_MIN_R) == ((1.0, 25.0), 1.0, 0.25)
    assert (config.ODDS_MIN_SESSIONS_BEFORE, config.ODDS_MAX_DAY_FACTOR) == (250, 4.0)
    assert config.ODDS_PLAN_TFS == ("1W", "3D", "1D")
    every = ("win", "t1", "stop")
    assert config.ODDS_SHOWN == {"asx": {"near": every, "far": ("win",)}, "nasdaq": {"near": every, "far": every},
                                 "crypto": {"near": ("win", "stop"), "far": every}}, "what passed on 25 Dec, and no more"


# ── the test's figures: one file for the page, one record in the decision doc ─

def test_the_page_and_the_record_give_the_same_figures():
    """public/data/plan_odds_test.json was copied from the tests' own runs, each run once; no scan and no workflow
    writes it. Every figure in it stands in the record's own words, so neither can move alone."""
    got = json.loads((ROOT / "public" / "data" / "plan_odds_test.json").read_text(encoding="utf-8"))
    doc = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    section = doc[doc.index("## 25 Dec 2026: which setups pay best?"):doc.index("## 25 Dec 2026: the win number on coins")]
    doc = section[section.index("### What it said (opened once, 25 Dec 2026"):]
    flat, before = " ".join(doc.split()), " ".join(section.split())

    def table(name):
        lines = [x for x in doc.splitlines() if x.startswith(f"| {name} |")]
        assert len(lines) == 1, name
        return [float(c.strip().rstrip("%").replace(",", "")) for c in lines[0].split("|")[2:-1]]
    for name, key in (("It said, in 100", "said"), ("Made money", "made"), ("Setups", "setups"),
                      ("Average a trade after fees", "pct")):
        assert table(name) == [c[key] for c in got["chance"]], name
    hi, lo, fee, pay = got["high"], got["rest"], got["broker_minimum"], got["pay"]
    for said in (
        f"{got['setups']:,} setups (ASX 5,413, NASDAQ 13,399)",
        f"*Makes money:* said {got['said']}, was {got['made']}.",
        f"*Reaches target 1:* said {got['t1']['said']}, was {got['t1']['was']};",
        f"*Stopped first:* said {got['stop']['said']}, was {got['stop']['was']};",
        f"The worst half-year was {got['worst_half_year']} apart (up to {got['worst_before']} in the open years,",
        f"The {hi['setups']:,} setups it put at {got['high_from']} or more won {hi['made']} times in 100, but the wins were "
        f"small: +{hi['wins']}% against losses of {-hi['losses']}%, +{hi['pct']}% a trade. The rest won {lo['made']} in 100, "
        f"+{lo['wins']}% against {-lo['losses']}%, +{lo['pct']}% a trade.",
        f"At the assumed minimum of A${fee['asx']} a deal on A${fee['on']:,}, the ASX setups it put at {got['high_from']} or "
        f"more made money {fee['asx_high_made']} times in 100, not {fee['asx_high_before']},",
        f"{pay['asx']['errors']} errors, {pay['needed']} needed", f"{pay['nasdaq']['errors']} errors |",
        f"about {pay['tried']:,} forms were tried",
    ):
        assert said in flat, said
    row = next(x for x in doc.splitlines() if x.startswith("| In R (error) |"))
    assert [float(c.split("(")[0]) for c in row.split("|")[2:4]] == pytest.approx([pay["asx"]["r"], pay["nasdaq"]["r"]], abs=0.0051)
    assert "Locked: 1 Aug 2022 to 31 Oct 2026" in before and (got["from"], got["to"]) == ("2022-08", "2026-10")
    assert got["least_setups"] == 200 <= min(c["setups"] for c in got["chance"]) and got["run"] == "2026-12-25"
    for path in [*(ROOT / "scanner").rglob("*.py"), *(ROOT / "scripts").rglob("*.py"), *(ROOT / ".github").rglob("*.yml")]:
        assert "plan_odds_test" not in path.read_text(encoding="utf-8"), path.name


def test_the_coin_the_far_stop_and_the_key_figures_stand_in_the_record_too():
    got = json.loads((ROOT / "public" / "data" / "plan_odds_test.json").read_text(encoding="utf-8"))
    doc = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    doc = doc[doc.index("### What it said on coins and on far stops"):]

    def cells(start):
        lines = [x for x in doc.splitlines() if x.startswith(f"| {start} |")]
        assert len(lines) == 1, start
        return [c.strip() for c in lines[0].split("|")[2:-1]]
    who = {"coins": "Coins", "asx": "ASX", "nasdaq": "NASDAQ"}
    for c in got["later"]:
        said = cells(f"{who[c['who']]}, stop {'over 25% away' if c['stop'] == 'far' else 'within 25%'}")
        assert said[:2] == [f"{c['setups']:,}", str(c["said"])] and said[2].split(" (")[0] == str(c["made"])
    for k in got["key"]:
        assert cells(k["on"]) == [f"{k['setups']:,}", str(k["made"]), f"+{k['wins']}%", f"{k['losses']}%",
                                  f"{'+' if k['pct'] else ''}{k['pct']}%"]
    coins, flat = got["coins"], " ".join(doc.split())
    assert (f"*Coins, together:* {coins['setups']:,} setups on {coins['names']} coins, said {coins['said']}, was "
            f"{coins['made']}.") in flat
    assert f"Single half-years were up to {coins['worst_half_year']} in 100 out" in flat
    assert coins["fee"] == round(100 * plan_odds.FEES["crypto"], 1)
    near = got["later"][0]["stopped"]
    assert f"*Stopped first:* coins near said {near['said']}, was {near['was']}, passed;" in flat
