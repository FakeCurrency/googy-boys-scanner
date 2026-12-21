"""IGNITION on NASDAQ (2026-10-08, owner: "build both") -- every per-market
value, pinned. The third market after crypto and the ASX, ported by the ASX
recipe (tests/test_ignition_asx.py):

  * CALENDAR windows rescale x252/365 -- NASDAQ trades ~252 days a year, so
    every one equals the ASX's (504/252/756/252/276/124/126). CHART windows
    stay in bars.
  * Floors US$1M base / US$3M trigger (Close x Volume; base = the VIVEK
    NASDAQ scan's own liquidity floor), 0.5% round-trip cost, a 5-day data
    age, the NASDAQ Composite as the regime line, NO design case (no chart
    informed the port), forward bucket from 2026-10-08.
  * The screen is its own workflow, ignition_nasdaq.yml, a structural twin of
    ignition.yml (the TWINS pins in tests/test_ignition_asx.py hold its steps
    and run blocks); its crons and backstop gate are pinned here.

Network is never touched (tests/conftest.py refuses the venues; the frames
here are synthetic).
"""

from __future__ import annotations

import datetime as dt
import json
import importlib.util
import os
import pathlib
import re
import shutil
import subprocess
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
import yaml

from scanner import config
from scanner.ignition import backtest as BT
from scanner.ignition import engine as E
from scanner.ignition import run as RUN

ROOT = pathlib.Path(__file__).resolve().parents[1]
M = "nasdaq"

_spec = importlib.util.spec_from_file_location("_ig_asx_suite_nq",
                                               ROOT / "tests" / "test_ignition_asx.py")
_asx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_asx)
T = _asx.T
nasdaq_frame = _asx.asx_frame     # a weekday calendar; ~1.6M shares at ~$80 clears US$1M/3M


# ---------------------------------------------------------------------------
# the conversion
# ---------------------------------------------------------------------------

def test_the_nasdaq_windows_are_the_crypto_ones_in_trading_days():
    want = {"IGNITION_RANK_WINDOW": 504, "IGNITION_RANK_MIN_PERIODS": 252,
            "IGNITION_DD_LOOKBACK": 756, "IGNITION_DD_MIN_PERIODS": 252,
            "IGNITION_MIN_BARS": 276, "IGNITION_BT_MAX_HOLD": 124,
            "IGNITION_BT_RANDOM_WINDOW": 126}
    assert set(want) == set(E.CALENDAR_WINDOWS)
    for name, n in want.items():
        assert E.bars(M, name) == n == E.bars("asx", name), name
    assert config.IGNITION_BARS_PER_YEAR == {"crypto": 365, "asx": 252, "nasdaq": 252}


def test_the_minimum_history_still_covers_every_input_on_nasdaq():
    need = max(max(config.IGNITION_RIBBON_SMAS),
               E.bars(M, "IGNITION_RANK_MIN_PERIODS") + config.IGNITION_VOL_AVG_LEN,
               E.bars(M, "IGNITION_DD_MIN_PERIODS"))
    assert E.bars(M, "IGNITION_MIN_BARS") >= need


# ---------------------------------------------------------------------------
# per-market settings
# ---------------------------------------------------------------------------

def test_nasdaq_floors_are_us_dollars_on_the_scan_floor():
    pn, pc = E.Params.from_config(M), E.Params.from_config("crypto")
    assert (pn.min_base_turnover, pn.min_trigger_turnover) == (1_000_000, 3_000_000)
    assert pn.min_base_turnover == config.MARKETS[M].liquidity_min
    assert pn.min_trigger_turnover == 3 * pn.min_base_turnover
    for f in ("ribbon_max", "atr_pctl_max", "vol_pctl_max", "min_drawdown", "coil_lookback",
              "rvol_min", "max_ext", "rearm_bars", "stop_atr_mult"):
        assert getattr(pn, f) == getattr(pc, f), f


def test_nasdaq_turnover_is_price_times_shares():
    df = nasdaq_frame()
    np.testing.assert_allclose(E.dollar_volume(df, M), df["Close"] * df["Volume"])


def test_the_nasdaq_overrides():
    assert E.mkt(M, "IGNITION_BT_COST_PCT") == 0.5
    assert E.mkt(M, "IGNITION_BT_REGISTERED_DATE") == "2026-10-08"
    assert E.mkt(M, "IGNITION_BT_CASES") == ()
    assert BT.design_cases(M) == {}
    assert RUN.max_age_days(M) == 5
    assert config.IGNITION_REGIME_INDEX[M] == ("^IXIC", "NASDAQ Composite")
    assert config.IGNITION_MARKETS == ("crypto", "asx", "nasdaq")
    # crypto and the ASX did not move
    assert E.mkt("crypto", "IGNITION_BT_COST_PCT") == 0.30 and E.mkt("asx", "IGNITION_BT_COST_PCT") == 1.0
    assert BT.design_cases("asx") == {"DTR": "2026-09-01"}
    assert BT.design_cases("crypto") == {"QNT": "2026-09-01"}


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------

def _index(n=260, start="2025-10-01"):
    return pd.DataFrame({"Open": 18000.0, "High": 18010.0, "Low": 17990.0,
                         "Close": np.linspace(15000, 19000, n), "Volume": 0.0},
                        index=pd.bdate_range(start, periods=n))


def test_the_fixture_ignites_on_nasdaq_at_its_designed_bar():
    feat = E.compute(nasdaq_frame(), M)
    assert T in np.flatnonzero(feat["trigger"].to_numpy())


def test_a_nasdaq_listing_between_276_and_400_bars_is_screened_not_skipped():
    df = nasdaq_frame().iloc[:300]
    assert E.screen_frame(df, "crypto") is None
    assert E.compute(df, M)["inputs_ready"].iloc[-1]


def test_screen_market_publishes_a_nasdaq_payload_with_the_composite_regime():
    df = nasdaq_frame().iloc[:T + 3]
    now = dt.datetime.combine(df.index[-1].date() + dt.timedelta(days=1),
                              dt.time(15, 0), tzinfo=dt.timezone.utc)
    pay = RUN.screen_market(M, frames={"ZZZ": df},
                            rows=[{"symbol": "ZZZ", "name": "Zed Inc", "yf": "ZZZ"}],
                            now=now, regime=_index(260, df.index[-1] - pd.offsets.BDay(259)))
    assert pay["market"] == M and pay["summary"]["screened"] == 1
    assert pay["results"][0]["symbol"] == "ZZZ"
    assert pay["results"][0]["state"] in ("IGNITING", "RUNNING")
    rg = pay["regime"]
    assert rg["label"] == "NASDAQ Composite" and rg["index"] == "^IXIC"
    assert rg["above_200"] is True
    assert not any(k.startswith("btc_") for k in rg)
    assert pay["rules"]["bars_per_year"] == 252
    assert pay["rules"]["calendar_windows"]["IGNITION_RANK_WINDOW"] == 504
    assert pay["params"]["min_trigger_turnover"] == 3_000_000
    assert pay["params"]["min_base_turnover"] == 1_000_000


def test_a_nasdaq_frame_up_to_five_days_old_is_screened_and_six_is_not():
    df = nasdaq_frame().iloc[:T + 3]
    last = df.index[-1].date()
    for days, screened in ((5, 1), (6, 0)):
        now = dt.datetime.combine(last + dt.timedelta(days=days), dt.time(15, 0),
                                  tzinfo=dt.timezone.utc)
        pay = RUN.screen_market(M, frames={"ZZZ": df}, rows=[], now=now)
        assert (0 if pay is None else pay["summary"]["screened"]) == screened, days


def test_the_nasdaq_bar_forms_until_its_bar_final_not_the_bell():
    """16:00 is the bell; the closing cross and the delayed feed's volume are
    final at 16:30 (config.IGNITION_BAR_FINAL). A run that reads its clock in
    between -- a cron hours late, a dispatch, a kick -- must screen today's
    bar as FORMING (provisional), never as a completed bar on partial volume."""
    ny = ZoneInfo("America/New_York")
    day = pd.Timestamp("2026-10-08")
    assert config.IGNITION_FORMING_UNTIL_BAR_FINAL == ("nasdaq",)
    assert config.IGNITION_BAR_FINAL[M][1:] == (16, 30)
    assert RUN.bar_is_forming(M, day, dt.datetime(2026, 10, 8, 15, 59, tzinfo=ny))
    assert RUN.bar_is_forming(M, day, dt.datetime(2026, 10, 8, 16, 0, tzinfo=ny))
    assert RUN.bar_is_forming(M, day, dt.datetime(2026, 10, 8, 16, 29, tzinfo=ny))
    assert not RUN.bar_is_forming(M, day, dt.datetime(2026, 10, 8, 16, 30, tzinfo=ny))
    # winter (EST): 16:15 New York is 21:15 UTC, still forming
    winter = pd.Timestamp("2026-12-15")
    assert RUN.bar_is_forming(M, winter, dt.datetime(2026, 12, 15, 21, 15, tzinfo=dt.timezone.utc))
    assert not RUN.bar_is_forming(M, winter, dt.datetime(2026, 12, 15, 21, 34, tzinfo=dt.timezone.utc))
    # 02:00 UTC next day is still the 8th in New York, after the close
    assert not RUN.bar_is_forming(M, day, dt.datetime(2026, 10, 9, 2, 0, tzinfo=dt.timezone.utc))
    # a pre-open run the next morning: yesterday's bar is complete
    assert not RUN.bar_is_forming(M, day, dt.datetime(2026, 10, 9, 8, 0, tzinfo=ny))


def test_a_late_run_between_the_bell_and_the_bar_final_splits_off_todays_bar():
    """The whole screen, not just the predicate: at 16:15 New York today's bar
    is held out of the completed frames (so it is never cached or screened
    as final); at 16:30 it is completed."""
    df = nasdaq_frame().iloc[:T + 3]
    last = df.index[-1]
    ny = ZoneInfo("America/New_York")
    at = lambda hh, mm: dt.datetime(last.year, last.month, last.day, hh, mm, tzinfo=ny)
    done, forming = RUN.split_forming(df, M, at(16, 15))
    assert len(done) == len(df) - 1 and forming is not None and forming.index[0] == last
    done, forming = RUN.split_forming(df, M, at(16, 30))
    assert len(done) == len(df) and forming is None


def test_the_asx_bar_still_completes_at_its_session_close():
    """The NASDAQ-only scope is deliberate: the ASX still reads its 16:00
    session close (its pinned tests and its 06:24 UTC primary rely on it)."""
    assert "asx" not in config.IGNITION_FORMING_UNTIL_BAR_FINAL
    syd = ZoneInfo("Australia/Sydney")
    day = pd.Timestamp("2026-10-08")
    assert not RUN.bar_is_forming("asx", day, dt.datetime(2026, 10, 8, 16, 0, tzinfo=syd))


def test_nasdaq_freshness_counts_a_stale_tape():
    """REFINE200 #134: `expected_completed` used to be None for every stock
    market, so `lagging` was hard 0 while a 20:30 New York screen had 1,302 of
    1,427 names on the previous session's bar. The expected bar is now the
    newest completed bar any screened frame has."""
    df = nasdaq_frame().iloc[:T + 3]
    now = dt.datetime.combine(df.index[-1].date() + dt.timedelta(days=1), dt.time(15, 0),
                              tzinfo=dt.timezone.utc)
    b = RUN.bar_freshness({"ZZZ": df}, {}, M, now)
    assert b["expected_completed"] == df.index[-1].strftime("%Y-%m-%d") and b["lagging"] == 0
    behind = nasdaq_frame(seed=3).iloc[:T + 2]
    b = RUN.bar_freshness({"ZZZ": df, "LAG1": behind, "LAG2": behind.copy()}, {}, M, now)
    assert b["expected_completed"] == df.index[-1].strftime("%Y-%m-%d")
    assert (b["lagging"], b["screened"]) == (2, 3)
    # a holiday: every frame stops at the same bar, so nothing lags
    b = RUN.bar_freshness({"A": behind, "B": behind.copy()}, {}, M, now)
    assert b["lagging"] == 0 and b["expected_completed"] == behind.index[-1].strftime("%Y-%m-%d")


def test_the_screen_counts_published_rows_on_a_stale_bar():
    df = nasdaq_frame().iloc[:T + 3]
    lag = nasdaq_frame(seed=3).iloc[:T + 2]
    now = dt.datetime.combine(df.index[-1].date() + dt.timedelta(days=1), dt.time(15, 0),
                              tzinfo=dt.timezone.utc)
    rows = [{"yf": "ZZZ", "symbol": "ZZZ", "name": "Z"}, {"yf": "LAG", "symbol": "LAG", "name": "L"}]
    pl = RUN.screen_market(M, frames={"ZZZ": df, "LAG": lag}, rows=rows, now=now)
    b = pl["summary"]["bars"]
    lagging_rows = [r for r in pl["results"] if r["last_bar"] < b["expected_completed"]]
    assert b["rows_lagging"] == len(lagging_rows) and b["lagging"] == 1


# ---------------------------------------------------------------------------
# the replay
# ---------------------------------------------------------------------------

def _frames():
    return {"ZZZ": nasdaq_frame(),
            "THIN": nasdaq_frame(seed=11, vol_scale=1e-4),      # never clears US$3M
            "QNT": nasdaq_frame(seed=3)}                       # a crypto design-case NAME


def test_prepare_drops_a_name_that_never_clears_both_floors_on_nasdaq():
    fr = _frames()
    assert {p.symbol for p in BT.prepare(fr, M, {k: k for k in fr})} == {"ZZZ", "QNT"}


def test_the_nasdaq_prefilter_changes_no_trade():
    fr = _frames()
    p = E.Params.from_config(M)
    kept = BT.prepare(fr, M, {k: k for k in fr})
    every = [BT.Prepared(k, E.clean(v), M) for k, v in sorted(fr.items())]
    strip = lambda ts: sorted((t["symbol"], t.get("_t0")) for t in ts)
    assert strip(BT.run_all(kept, p)) == strip(BT.run_all(every, p))


def test_nasdaq_has_no_design_case():
    for sym in ("QNT", "DTR"):
        assert not BT.is_design_case({"symbol": sym, "trigger_date": "2026-10-08", "_mkt": M})


def test_nasdaq_trades_carry_the_nasdaq_hold_cost_and_index_regime():
    fr = _frames()
    pr = [p for p in BT.prepare(fr, M, {k: k for k in fr}) if p.symbol == "ZZZ"][0]
    tr = [t for t in BT.trades_for(pr, E.apply_rules(pr.bf, E.Params.from_config(M)))
          if not t.get("skipped")]
    assert tr, "the fixture must trade"
    t = tr[0]
    assert t["_mkt"] == M and "index_up" in t and "btc_up" not in t
    assert t["cost_r"] == pytest.approx(0.005 * t["entry"] / (t["entry"] - t["stop"]), abs=1e-4)
    assert t["bars"] <= 124


def test_the_nasdaq_backtest_payload(monkeypatch):
    monkeypatch.setattr(config, "IGNITION_BT_BOOTSTRAP", 50)
    monkeypatch.setattr(BT, "GRID", {k: v[:1] + v[1:2] for k, v in BT.GRID.items()})
    fr = _frames()
    pay = BT.backtest(fr, M, symbols={k: k for k in fr},
                      now=dt.datetime(2026, 10, 8, tzinfo=dt.timezone.utc),
                      regime=_index(1200, "2021-01-04"))
    pre = pay["pre_registered"]
    assert pre["cost_pct_round_trip"] == 0.5
    assert pre["max_hold_bars"] == 124
    assert pre["registered"] == "2026-10-08"
    assert pay["scoring"]["design_cases_excluded"] == {}
    assert pay["cases"] == {}
    assert "+/-126 bars" in pay["scoring"]["baseline_rule"]
    assert pay["primary"]["regime_index"] == {"symbol": "^IXIC", "label": "NASDAQ Composite"}
    assert "by_regime" in pay["primary"] and "by_btc_regime" not in pay["primary"]
    assert pay["symbols_replayed"] == 2          # THIN never cleared the floors
    # QNT is a crypto design case, never a NASDAQ one: its trades are scored
    assert not any(t["design_case"] for t in pay["trades"])
    cav = " ".join(pay["caveats"])
    assert "252 trading days" in cav
    # The universe the replay really ran on, not "NASDAQ": Global Select in
    # good standing -- and the two ways a failed breakout leaves it.
    assert pay["caveats"][0].startswith(
        "SURVIVORSHIP: today's NASDAQ Global Select (in good standing) listings only. ")
    assert "moved down a tier or put on a deficiency notice is missing" in pay["caveats"][0]
    assert "today's NASDAQ listings" not in cav
    assert "No design case: no NASDAQ chart informed the port, so every trigger is scored." in cav
    assert "Costs 0.5% round trip (a flat broker fee both ways + the spread;" in cav
    assert "none prompted" not in cav and "ASX" not in cav and "coins" not in cav.lower()


def test_the_port_did_not_move_the_asx_caveats():
    """The caveat sentences that became per-market (the design case, the cost
    parenthesis) still read, on the ASX, EXACTLY as published before the port
    -- a frozen copy, so a reworded ASX payload fails here."""
    cav = BT._caveats("asx", None, {"DTR": "2026-09-01"})
    assert cav[0] == ("SURVIVORSHIP: today's ASX listings only. A company that broke out and "
                      "was later delisted, suspended or taken over is missing, along with every "
                      "failed breakout it had. Long-breakout results are biased UP -- judge "
                      "against random_timing, not zero.")
    assert cav[2] == ("The rule is crypto's, thresholds unchanged; calendar windows are "
                      "converted to 252 trading days a year. DTR prompted the port, so it "
                      "is excluded from every scored number and reported only as a case study.")
    assert cav[4] == ("Costs 1.0% round trip (brokerage both ways + the spread; under 10c an "
                      "ASX tick is ~1% of the price). Thin names can move more than that on "
                      "the open.")


# ---------------------------------------------------------------------------
# the workflow (its shape is pinned by the TWINS tests in test_ignition_asx.py)
# ---------------------------------------------------------------------------

WFDIR = ROOT / ".github" / "workflows"
NQ = yaml.safe_load((WFDIR / "ignition_nasdaq.yml").read_text(encoding="utf-8"))
CRONS = ["34 21 * * 1-5", "34 22,23 * * 1-5", "54 14,16,18 * * 1-5", "47 4 * * 0"]
_on = lambda d: d.get("on") or d[True]


def test_the_nasdaq_triggers_gate_group_cache_and_timeout():
    on = _on(NQ)
    assert [c["cron"] for c in on["schedule"]] == CRONS
    assert on["push"]["paths"] == [".github/ignition-nasdaq-kick"]
    assert set(on["workflow_dispatch"]["inputs"]) == {"backtest", "dry_run"}
    group = NQ["concurrency"]["group"]
    assert group == "ignition-nasdaq-${{ github.ref_name }}"
    for other in ("ignition.yml", "ignition_asx.yml"):
        assert yaml.safe_load((WFDIR / other).read_text(encoding="utf-8"))["concurrency"]["group"] != group
    assert NQ["concurrency"]["cancel-in-progress"] is False
    job = NQ["jobs"]["ignition"]
    assert job["timeout-minutes"] == 300
    cache = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/cache"))
    assert cache["with"]["key"].startswith("ignition-nasdaq-frames-")
    assert cache["with"]["restore-keys"].strip() == "ignition-nasdaq-frames-"
    gate = next(s for s in job["steps"] if s.get("id") == "due")["run"]
    assert '"%s"' % CRONS[1] in gate             # the backstop cron it recognises
    assert "scripts/ignition_due.py nasdaq" in gate
    assert "public/data/ignition/nasdaq.json" in gate
    assert NQ["permissions"] == {"contents": "write"}


def _ny(day: str, hh: int, mm: int):
    t = dt.datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00+00:00")
    return t.astimezone(ZoneInfo(config.IGNITION_BAR_FINAL[M][0]))


def _crons(i):
    """(hour, minute) UTC of the SHIPPED schedule's i-th cron line."""
    minute, hours = _on(NQ)["schedule"][i]["cron"].split()[:2]
    return [(int(h), int(minute)) for h in hours.split(",")]


@pytest.mark.parametrize("day", ["2026-07-15", "2026-12-15"])     # EDT, EST
def test_every_post_close_cron_is_past_the_bar_final_on_the_same_weekday(day):
    """Primary and backstops all land after 16:30 New York AND before UTC
    midnight, so `1-5` is the close's own weekday (a 00:34 UTC backstop would
    need `2-6` to cover Friday)."""
    final = config.IGNITION_BAR_FINAL[M][1:]
    for hh, mm in _crons(0) + _crons(1):
        local = _ny(day, hh, mm)
        assert (local.hour, local.minute) >= final, (day, hh)
        assert local.date().isoformat() == day, (day, hh)


@pytest.mark.parametrize("day", ["2026-07-15", "2026-12-15"])
def test_every_intraday_cron_is_in_session_an_hour_clear_of_the_close(day):
    """A run that reads its clock after the close would call a not-yet-final
    bar COMPLETED, so every intraday run starts in session with an hour of
    slack for the download."""
    o_h, o_m, c_h, c_m = config.VIVEK_JOURNAL_SESSION[M]
    for hh, mm in _crons(2):
        local = _ny(day, hh, mm)
        t = local.hour * 60 + local.minute
        assert o_h * 60 + o_m <= t <= c_h * 60 + c_m - 60, (day, hh)


# ---------------------------------------------------------------------------
# the late-intraday gate, EXECUTED (the due step is not a twin: it is the one
# block the TWINS pins skip, so its shell is run here)
# ---------------------------------------------------------------------------

_BASH, _REAL_DATE = shutil.which("bash"), shutil.which("date")


def _gnu_date() -> bool:
    if not _REAL_DATE:
        return False
    p = subprocess.run([_REAL_DATE, "-u", "-d", "@0", "+%Y"], capture_output=True, text=True)
    return p.returncode == 0 and p.stdout.strip() == "1970"


_needs_shell = pytest.mark.skipif(not (_BASH and _gnu_date()),
                                  reason="bash and GNU date (-d @epoch) run the gate")
_GATE_RUN = next(s for s in NQ["jobs"]["ignition"]["steps"] if s.get("id") == "due")["run"]


def _cutoff() -> tuple:
    """The gate's New York cutoff as (hour, minute), read off the SHIPPED block."""
    m = re.search(r'TZ=America/New_York date \+%H%M\)" -ge (\d{2})(\d{2})\b', _GATE_RUN)
    assert m, "the late-intraday clause is gone - is the pin still aimed?"
    return int(m.group(1)), int(m.group(2))


def _run_gate(tmp_path, utc: str, event: str, schedule: str = "") -> tuple:
    """Run the due step as Actions does (`bash -e`) at a frozen UTC instant:
    `date` answers from that epoch (TZ still applies) and `git` refuses, so a
    trigger the clause decides never reaches the backstop's fetch."""
    epoch = int(dt.datetime.fromisoformat(utc).timestamp())
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "date").write_text(f'#!/usr/bin/env bash\nexec "{_REAL_DATE}" -d "@{epoch}" "$@"\n')
    (bin_ / "git").write_text("#!/usr/bin/env bash\necho git-was-called >&2\nexit 97\n")
    for f in ("date", "git"):
        (bin_ / f).chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    env = {"PATH": f"{bin_}{os.pathsep}{os.environ.get('PATH', '')}", "LC_ALL": "C",
           "GITHUB_OUTPUT": str(out), "GITHUB_EVENT_NAME": event, "SCHEDULE": schedule,
           "GITHUB_REF_NAME": "main"}
    p = subprocess.run([_BASH, "-e", "-c", _GATE_RUN], env=env, cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    return p.returncode, out.read_text().strip(), p.stdout + p.stderr


def test_the_late_intraday_cutoff_clears_every_on_time_run_and_leaves_download_slack():
    """15:30, not 16:00: the gate's clock is read BEFORE a multi-minute
    download and run.py's after it. Every intraday cron, fired on time, must
    still be well inside the cutoff in both DST regimes."""
    assert '"%s"' % CRONS[2] in _GATE_RUN, "the clause must name the shipped intraday cron"
    hh, mm = _cutoff()
    cut = hh * 60 + mm
    close = config.VIVEK_JOURNAL_SESSION[M][2] * 60 + config.VIVEK_JOURNAL_SESSION[M][3]
    assert cut <= close - 30, "less than 30 minutes of download slack before the bell"
    for day in ("2026-07-15", "2026-12-15"):
        for h, m in _crons(2):
            local = _ny(day, h, m)
            assert local.hour * 60 + local.minute + 30 <= cut, (day, h)


@_needs_shell
@pytest.mark.parametrize("utc,want", [
    ("2026-07-15T14:54:00+00:00", "run=true"),     # 10:54 EDT, on time
    ("2026-07-15T18:54:00+00:00", "run=true"),     # 14:54 EDT, the last one on time
    ("2026-07-15T19:29:00+00:00", "run=true"),     # 15:29 EDT
    ("2026-07-15T19:30:00+00:00", "run=false"),    # 15:30 EDT: the cutoff
    ("2026-07-15T20:14:00+00:00", "run=false"),    # 16:14 EDT: 18:54 started 80 min late
    ("2026-07-15T23:54:00+00:00", "run=false"),    # 19:54 EDT: 14:54 started 9h late
    ("2026-12-15T18:54:00+00:00", "run=true"),     # 13:54 EST, on time
    ("2026-12-15T20:29:00+00:00", "run=true"),     # 15:29 EST
    ("2026-12-15T21:14:00+00:00", "run=false"),    # 16:14 EST: 18:54 started 2h20 late
])
def test_a_late_intraday_cron_is_skipped_in_new_york_time(tmp_path, utc, want):
    rc, out, log = _run_gate(tmp_path, utc, "schedule", CRONS[2])
    assert (rc, out) == (0, want), log
    assert "git-was-called" not in log
    if want == "run=false":
        assert "15:30 New York" in log


@_needs_shell
@pytest.mark.parametrize("event,schedule", [("schedule", CRONS[0]), ("push", ""),
                                            ("workflow_dispatch", "")])
def test_the_clock_clause_never_skips_the_primary_a_kick_or_a_dispatch(tmp_path, event, schedule):
    """Only the INTRADAY cron is clock-gated; at 16:14 New York the primary,
    a kick and a manual dispatch are still due (run.py screens the bar as
    forming until 16:30)."""
    rc, out, log = _run_gate(tmp_path, "2026-07-15T20:14:00+00:00", event, schedule)
    assert (rc, out) == (0, "run=true"), log
    assert "git-was-called" not in log


def test_the_kick_is_not_dispatched_by_the_scan():
    ds = yaml.safe_load((WFDIR / "dispatch_scan.yml").read_text(encoding="utf-8"))
    assert ".github/ignition-nasdaq-kick" not in str(_on(ds))


# ---------------------------------------------------------------------------
# the backstop gate (scripts/ignition_due.py, shared with the ASX)
# ---------------------------------------------------------------------------

GATE = ROOT / "scripts" / "ignition_due.py"


def _due(market, stamp, now, bars=None):
    extra = ["--bars", bars if isinstance(bars, str) else json.dumps(bars)] if bars is not None else []
    p = subprocess.run([sys.executable, str(GATE), market, stamp, *extra, "--now", now],
                       capture_output=True, text=True, check=True)
    return p.stdout.strip()


# REFINE200 #134: the committed nasdaq.json stamped 00:30Z 14 Oct (20:30 New
# York, after the 13 Oct bar-final) with 1,302 of 1,427 names on 12 Oct bars.
_LATE, _NOW = "2026-10-14T00:30:46+00:00", "2026-10-14T00:34:00+00:00"


@pytest.mark.parametrize("bars,want", [
    (None, "run=false"),                                     # an older file: the stamp alone
    ({"completed_last": "2026-10-13", "lagging": 1302, "screened": 1427,
      "expected_completed": "2026-10-13"}, "run=true"),      # 91% a bar behind
    ({"completed_last": "2026-10-12", "lagging": 0, "screened": 1427,
      "expected_completed": "2026-10-12"}, "run=true"),      # nothing has the 13th yet
    ({"completed_last": "2026-10-13", "lagging": 700, "screened": 1427,
      "expected_completed": "2026-10-13"}, "run=false"),     # under half: context, not a re-run
    ({"completed_last": "2026-10-13", "lagging": 0}, "run=false"),   # no `screened`: skip the share rule
    ("{not json", "run=true"),                               # unreadable FAILS OPEN
    ("", "run=false"),                                       # an empty extraction: no evidence
])
def test_a_file_stamped_after_the_close_is_not_done_while_its_tape_is_behind(bars, want):
    assert _due("nasdaq", _LATE, _NOW, bars) == want


def test_the_lag_share_is_config_and_the_asx_reads_its_own_close_day():
    assert 0 < config.IGNITION_LAG_RERUN_SHARE < 1
    # ASX: the 13 Oct close (16:40 AEDT = 05:40Z); a file after it with only
    # 12 Oct bars re-runs, one with the 13th does not
    stamp, now = "2026-10-13T06:00:00+00:00", "2026-10-13T07:24:00+00:00"
    assert _due("asx", stamp, now, {"completed_last": "2026-10-12"}) == "run=true"
    assert _due("asx", stamp, now, {"completed_last": "2026-10-13", "lagging": 3,
                                    "screened": 1700}) == "run=false"


@_needs_shell
@pytest.mark.parametrize("bars,want", [
    ({"completed_last": "2026-10-13", "lagging": 1302, "screened": 1427,
      "expected_completed": "2026-10-13"}, "run=true"),
    ({"completed_last": "2026-10-13", "lagging": 10, "screened": 1427,
      "expected_completed": "2026-10-13"}, "run=false"),
])
def test_the_shipped_backstop_gate_hands_the_files_tape_to_the_script(tmp_path, bars, want):
    """EXECUTED: the NASDAQ due step at the 22:34 backstop, with `git show`
    serving a committed file -- the gate must pass its summary.bars through."""
    doc = tmp_path / "nasdaq.json"
    doc.write_text(json.dumps({"generated_at": _LATE, "summary": {"bars": bars}}))
    epoch = int(dt.datetime.fromisoformat(_NOW).timestamp())
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "date").write_text(f'#!/usr/bin/env bash\nexec "{_REAL_DATE}" -d "@{epoch}" "$@"\n')
    (bin_ / "git").write_text(f'#!/usr/bin/env bash\nif [ "$1" = show ]; then cat "{doc}"; fi\nexit 0\n')
    (bin_ / "python3").write_text(
        f'#!/usr/bin/env bash\nif [ "$1" = scripts/ignition_due.py ]; then shift; '
        f'exec "{sys.executable}" "{GATE}" "$@" --now "{_NOW}"; fi\nexec "{sys.executable}" "$@"\n')
    for f in ("date", "git", "python3"):
        (bin_ / f).chmod(0o755)
    out = tmp_path / "out"
    out.write_text("")
    env = {"PATH": f"{bin_}{os.pathsep}{os.environ.get('PATH', '')}", "LC_ALL": "C",
           "GITHUB_OUTPUT": str(out), "GITHUB_EVENT_NAME": "schedule", "SCHEDULE": CRONS[1],
           "GITHUB_REF_NAME": "main"}
    p = subprocess.run([_BASH, "-e", "-c", _GATE_RUN], env=env, cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    assert (p.returncode, out.read_text().strip()) == (0, want), p.stdout + p.stderr


def test_the_nasdaq_bar_final_is_derived_not_retyped():
    assert config.IGNITION_BAR_FINAL[M] == \
        (config.MARKETS[M].timezone,) + tuple(config.ALERT_RETURNS_BAR_FINAL[M])
    assert config.IGNITION_BAR_FINAL[M][1:] >= config.VIVEK_JOURNAL_SESSION[M][2:]


@pytest.mark.parametrize("market,stamp,now,want", [
    # EDT (UTC-4): final 16:30 = 20:30 UTC
    ("nasdaq", "2026-07-15T21:36:00+00:00", "2026-07-15T22:34:00+00:00", "run=false"),
    ("nasdaq", "2026-07-15T20:30:00+00:00", "2026-07-15T22:34:00+00:00", "run=false"),
    ("nasdaq", "2026-07-15T19:06:00+00:00", "2026-07-15T22:34:00+00:00", "run=true"),
    ("nasdaq", "2026-07-14T21:36:00+00:00", "2026-07-15T22:34:00+00:00", "run=true"),
    # EST (UTC-5): final 16:30 = 21:30 UTC
    ("nasdaq", "2026-12-15T21:36:00+00:00", "2026-12-15T22:34:00+00:00", "run=false"),
    ("nasdaq", "2026-12-15T21:20:00+00:00", "2026-12-15T22:34:00+00:00", "run=true"),
    # Monday before the close: the last close is FRIDAY's
    ("nasdaq", "2026-10-09T21:40:00+00:00", "2026-10-12T15:00:00+00:00", "run=false"),
    ("nasdaq", "2026-10-09T20:20:00+00:00", "2026-10-12T15:00:00+00:00", "run=true"),
    # Saturday maps to Friday's close too
    ("nasdaq", "2026-10-09T21:40:00+00:00", "2026-10-10T15:00:00+00:00", "run=false"),
    ("nasdaq", "2026-10-09T19:00:00+00:00", "2026-10-10T15:00:00+00:00", "run=true"),
    # unreadable -> fail OPEN
    ("nasdaq", "", "2026-07-15T22:34:00+00:00", "run=true"),
    ("nasdaq", "garbage", "2026-07-15T22:34:00+00:00", "run=true"),
    ("nasdaq", "2026-07-15T21:36:00", "2026-07-15T22:34:00+00:00", "run=true"),
    ("nyse", "2026-07-15T21:36:00+00:00", "2026-07-15T22:34:00+00:00", "run=true"),
    ("crypto", "2026-07-15T21:36:00+00:00", "2026-07-15T22:34:00+00:00", "run=true"),
])
def test_the_gate(market, stamp, now, want):
    assert _due(market, stamp, now) == want


def test_the_same_stamp_reads_differently_per_market():
    """One script, each market's own close: 06:00 UTC on 15 Jul is after the
    previous NASDAQ close but before that day's ASX close (06:40 UTC)."""
    stamp, now = "2026-07-15T06:00:00+00:00", "2026-07-15T07:24:00+00:00"
    assert _due("nasdaq", stamp, now) == "run=false"
    assert _due("asx", stamp, now) == "run=true"
