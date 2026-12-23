"""REFINE200 #200 — the replay's REPORTING tells the truth about itself.

Evidence only: no detection, zone or state rule moves. Three findings:
  * the A+ label: the harness labelled a signal A+ off anchor context the
    live card only evaluates from the bar AFTER displacement, so the
    displacement-day card (A/Watch) and the cohort (A+) disagreed; both are
    now recorded, the day-of one by the scanner's own _tier;
  * fill look-ahead (pinned in test_fill_realism.py);
  * the pooled signal return (longs + signed shorts) was compared with a
    LONG-only random drift. Since 2026-12-23 it is compared with the signals'
    own orders, put down again on random later days of the same shares.

And the weekly CLI never writes over the evidence with a run that measured
next to nothing: a dead feed, or a --limit quick pass.
"""

import datetime as dt
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from phasemap.backtest import __main__ as cli
from phasemap.backtest import harness, report
from phasemap.backtest.harness import random_baseline, run_ticker
from phasemap.backtest.report import tier_note, write_report, write_stats
from phasemap.config import RANDOM_DAYS_PER_SIGNAL, RANDOM_DAYS_WITHIN
from phasemap.data.provider import FrameProvider
from phasemap.engine.scanner import scan_ticker
from phasemap.tests import synth

ROOT = Path(__file__).resolve().parents[2]


def anchor_reclaimed():
    """Fixture 1 with the sweep's quarter opening at 0.96: the sweep runs the
    0.96 lows (low 0.945) and closes 0.972, back above the quarterly open —
    anchor context, reclaimed on the sweep bar itself."""
    df = synth.fixture1()
    df.loc[201, "Low"] = 0.95
    df.loc[201, "Open"] = 0.96          # bar 201 = 2025-07-01, the quarter's first
    return df


FIXTURES = [synth.fixture1, synth.fixture5, synth.fixture6, synth.fixture7,
            synth.fixture8, synth.fixture_complete, anchor_reclaimed]


def test_the_a_plus_label_is_the_running_cards_not_the_displacement_days():
    """The live mismatch, reproduced: the cohort says A+, the card on the
    displacement day said A, and the card from the next session says A+."""
    df = anchor_reclaimed()
    (sig,) = [s for s in run_ticker("TST", df, "asx") if s["direction"] == "bullish"]
    assert (sig["tier"], sig["card_tier"]) == ("A+", "A")
    running = [r for r, _ in scan_ticker("TST", df) if r["direction"] == "bullish"][0]
    assert (running["state"], running["tier"]) == ("RUNNING", "A+")
    assert "0 of 1 A+ signals showed A+" in tier_note([sig])


@pytest.mark.parametrize("fx", FIXTURES)
def test_card_tier_is_exactly_what_the_scanner_published_that_day(fx):
    df = fx()
    sigs = run_ticker("TST", df, "asx")
    assert sigs
    for s in sigs:
        day = df.iloc[:s["signal_index"] + 1].reset_index(drop=True)
        recs = [r for r, _ in scan_ticker("TST", day) if r["direction"] == s["direction"]]
        assert recs and recs[0]["state"] == "DISPLACED"
        assert s["card_tier"] == recs[0]["tier"]


def test_the_random_line_is_the_signals_own_orders_on_later_days(monkeypatch):
    """Same share, same side, same distance from the close, through the same
    _entry: only the day differs, and it comes after the signal. The days before
    it are the ones price spent on its way to it (known only because the signal
    then came), so orders put there lose and flatter the pattern. Close entries,
    as it was, hand it the small gain any resting order gets for being touched."""
    frames = {"AAA": synth.bars_df(synth.trend(400, 1.0, 0.002, 0.02, synth.VOL)),
              "BBB": synth.bars_df(synth.trend(400, 5.0, -0.003, 0.05, synth.VOL))}
    order = {"long": ("AAA", "bullish", 0.985, 100), "short": ("BBB", "bearish", 1.012, 130)}
    signals = [{"ticker": t, "market": "asx", "direction": d, "signal_index": at, "close": 2.0, "entry_mid": 2.0 * away}
               for t, d, away, at in order.values()]
    placed, entry = [], harness._entry

    def spy(ind, i, level, bull):
        placed.append(("long" if bull else "short", ind, i, level, entry(ind, i, level, bull)))
        return placed[-1][-1]
    monkeypatch.setattr(harness, "_entry", spy)
    rnd = random_baseline(frames, signals)

    everything = []
    for side, (t, _, away, at) in order.items():
        mine = [p[1:] for p in placed if p[0] == side]
        assert len(mine) == RANDOM_DAYS_PER_SIGNAL
        days = {i for _, i, _, _ in mine}
        assert len(days) > RANDOM_DAYS_PER_SIGNAL / 2
        assert at < min(days) < at + RANDOM_DAYS_WITHIN / 2 < max(days) <= at + RANDOM_DAYS_WITHIN
        for ind, i, level, _ in mine:
            assert ind.close.tolist() == frames[t]["Close"].tolist()
            assert level == pytest.approx(ind.close[i] * away)
        got = [r for *_, r in mine]
        everything += got
        assert rnd["matched"][side]["filled"] == sum(r["fill_price"] is not None for r in got) > 0
        assert rnd["matched"][side]["never_filled"] == sum(r["fill"] == "none" for r in got) > 0
        gains = [r["fwd_20"] for r in got if r["fwd_20"] is not None]
        assert rnd["matched"][side]["fwd_20"] == pytest.approx(sum(gains) / len(gains), abs=6e-5)
    gains = [r["fwd_20"] for r in everything if r["fwd_20"] is not None]
    assert rnd["matched"]["fwd_20"] == pytest.approx(sum(gains) / len(gains), abs=6e-5)

    # the window to the day: the first session after the signal, then as many as asked
    placed.clear()
    monkeypatch.setattr(harness, "RANDOM_DAYS_WITHIN", 3)
    random_baseline(frames, signals[:1])
    assert {i for _, _, i, _, _ in placed} == {101, 102, 103}


def test_the_plain_random_line_is_the_shares_own_drift():
    """Long at a random close, whatever the signals' side."""
    frames = {"AAA": synth.bars_df([(c, c, c, c, synth.VOL) for c in (1.01 ** k for k in range(400))])}
    signal = {"ticker": "AAA", "market": "asx", "signal_index": 300, "direction": "bullish", "close": 1.0, "entry_mid": 1.0}
    for side in ("bullish", "bearish"):
        rnd = random_baseline(frames, [{**signal, "direction": side}] * 10)
        assert rnd["n"] == 10
        assert [rnd[f"fwd_{h}"] for h in (5, 10, 20)] == [round(1.01 ** h - 1, 4) for h in (5, 10, 20)]


def test_an_order_that_cannot_be_put_down_again_is_left_out():
    """Neither may stop the weekly run: a signal on the last bar has no later
    day, and a coin priced under 12 decimals reads 0."""
    frames = {"AAA": synth.bars_df([(1, 1, 1, 1, synth.VOL)] * 400)}
    signal = {"ticker": "AAA", "market": "asx", "signal_index": 300, "direction": "bullish", "close": 1.0, "entry_mid": 1.0}
    assert random_baseline(frames, [signal])["matched"]["filled"] > 0
    for odd in ({"signal_index": 399}, {"close": 0.0, "entry_mid": 0.0}):
        got = random_baseline(frames, [{**signal, **odd}])["matched"]
        assert (got["filled"], got["fwd_20"]) == (0, None), odd
    # an order the end of the data cut short is still waiting, not one that never came back
    late = random_baseline(frames, [{**signal, "signal_index": 395, "entry_mid": 0.5}])["matched"]
    assert (late["filled"], late["never_filled"]) == (0, 0)


@pytest.fixture
def replayed():
    """Four signals that ended the four ways a signal can, and their frames."""
    frames = {"AAA": synth.fixture5(), "BBB": synth.fixture6(), "CCC": synth.fixture7()}
    signals = [s for t, df in frames.items() for s in run_ticker(t, df, "asx")]
    assert [s["fill"] for s in signals] == ["entry_mid", "open", "waiting"]
    gone = {**signals[2], "fill": "none"}
    return [*signals, gone], frames


def test_the_report_names_both_baselines_and_the_tier_caveat(tmp_path, replayed):
    sigs, frames = replayed
    path = write_report("asx", sigs, random_baseline(frames, sigs), {"n": 2, "total_return": 0.1},
                        universe_size=4, priced=3, period="5y", out_dir=str(tmp_path))
    text = open(path, encoding="utf-8").read()
    assert "The signals' own orders put down again on random later days" in text
    assert "compare with the **long** cohort" in text and "compare with the **short** cohort" in text
    assert "Bought at the close of a random day, LONG only" in text
    assert "measured from the FILL" in text
    assert "universe 4 tickers (3 had data)" in text
    assert "entry-zone midpoint; " not in text          # the stale pre-1.3.1 sentence
    assert "signal-bar close" not in text               # ... and the one it was replaced by
    assert tier_note(sigs) in text
    assert "advice" not in text                         # no disclaimers (owner, 2026-09-28)
    # the table: bought and never bought, beside the count of signals
    assert "| cohort | n | filled | never filled | fwd 5 |" in text
    assert "| ALL SIGNALS | 4 | 2 | 1 |" in text and "| short | 2 | 0 | 1 | — |" in text
    assert "(1 of them still waiting when the data ends)" in text


def test_the_public_file_says_how_many_were_bought_and_how_it_counted(tmp_path, replayed):
    """What the Insights page needs to tell this file from one counted the old
    way, and to say how many signals never came back."""
    sigs, frames = replayed
    path = report.write_public_stats("asx", sigs, random_baseline(frames, sigs), {"n": 3}, 3, 3, "5y",
                                     out_dir=str(tmp_path))
    doc = json.load(open(path))
    counts = lambda b: tuple(b[k] for k in ("filled", "never_filled", "waiting"))
    assert doc["fill_rule"] == "touch"
    assert counts(doc) == counts(doc["all"]) == (2, 1, 1)
    assert counts(doc["cohorts"]["long"]) == (2, 0, 0) and counts(doc["cohorts"]["short"]) == (0, 1, 1)
    for block in [doc["all"], *doc["cohorts"].values()]:
        assert sum(counts(block)) == block["n"]         # nobody is lost, nobody counted twice
    # a cohort nobody could buy prints no gain, and keeps its own hit rate
    assert doc["cohorts"]["short"]["fwd_5"] is None and doc["cohorts"]["short"]["mae"] is None
    assert doc["cohorts"]["short"]["t1_hit_pct"] == 100.0
    page = (ROOT / "public" / "js" / "phasemap-insights.js").read_text(encoding="utf-8")
    assert f'fill_rule === "{report.FILL_RULE}"' in page
    assert ".never_filled" in page and ".filled" in page


def test_write_stats_is_atomic(tmp_path):
    sigs = run_ticker("TST", synth.fixture1(), "asx")
    path = write_stats("asx", sigs, out_dir=str(tmp_path))
    assert os.listdir(tmp_path) == ["asx.json"]
    assert json.load(open(path))["sample"] == len([s for s in sigs if s["tier"] in ("A+", "A")])


def test_the_files_carry_melbournes_date(tmp_path, monkeypatch):
    """The Sunday job of 20 Dec 2026 ran at 13:51 UTC: Monday 21 Dec here."""
    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 20, 13, 51, tzinfo=dt.timezone.utc).astimezone(tz)
    monkeypatch.setattr(report, "datetime", SimpleNamespace(datetime=Clock))
    sigs = run_ticker("TST", synth.fixture1(), "asx")
    none = {"n": 0}
    md = write_report("asx", sigs, none, none, 1, 1, "5y", out_dir=str(tmp_path))
    assert "Generated 2026-12-21 " in open(md, encoding="utf-8").read()
    for path in (report.write_public_stats("asx", sigs, none, none, 1, 1, "5y", out_dir=str(tmp_path)),
                 write_stats("asx", sigs, out_dir=str(tmp_path))):
        assert json.load(open(path))["generated"] == "2026-12-21"


# ── the weekly CLI ─────────────────────────────────────────────────────────

NAMES = {"AAA": synth.fixture1, "BBB": synth.fixture5, "CCC": synth.fixture6, "DDD": synth.fixture7}


@pytest.fixture
def weekly(tmp_path, monkeypatch):
    """(run, files): the CLI over four names and what stands on disk after it.
    `run(got)` = how many of the four Yahoo returned."""
    monkeypatch.setattr(report, "__file__", str(tmp_path / "phasemap" / "backtest" / "report.py"))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(cli, "load_symbols", lambda m: {t: {"yf": f"{t}.AX"} for t in NAMES})

    def run(got, *argv):
        frames = {t: fx() for t, fx in list(NAMES.items())[:got]}
        monkeypatch.setattr(cli, "YFinanceProvider", lambda symbols, period: FrameProvider(
            {t: df for t, df in frames.items() if t in symbols}))
        return cli.main(["--market", "asx", "--write-stats", *argv])

    def files():
        return {p.relative_to(tmp_path).as_posix(): p.read_bytes()
                for d in ("phasemap", "public") for p in (tmp_path / d).rglob("*.*")}
    return run, files


def test_a_weekly_run_says_how_many_names_it_measured(weekly, capsys):
    run, files = weekly
    assert run(3) == 0
    assert "signals: 3 (2 filled, 0 never came back, 1 waiting)" in capsys.readouterr().out
    got = files()
    assert sorted(got) == ["phasemap/backtest/reports/asx.md", "phasemap/backtest/stats/asx.json",
                           "public/data/phasemap/stats/asx.json"]
    assert b"universe 4 tickers (3 had data)" in got["phasemap/backtest/reports/asx.md"]
    public = json.loads(got["public/data/phasemap/stats/asx.json"])
    assert (public["universe"], public["priced"]) == (4, 3)


@pytest.mark.parametrize("got", [0, 1])
def test_a_dead_or_starved_feed_keeps_the_last_good_files(weekly, capsys, got):
    """It would have exited 0 and written zeros over them, and the nightly's
    cards would have lost their hit-rate sentence for a week."""
    run, files = weekly
    run(4)
    good = files()
    assert run(got) == 4
    assert files() == good
    assert f"[asx] REFUSED: fetched {got}/4 tickers" in capsys.readouterr().out


def test_a_quick_pass_writes_to_a_scratch_folder(weekly, tmp_path):
    """A test on three names used to replace the whole market's evidence."""
    run, files = weekly
    run(4)
    good = files()
    assert run(4, "--limit", "2") == 0
    assert files() == good
    (scratch,) = tmp_path.glob("phasemap-backtest-*")
    assert sorted(p.name for p in scratch.iterdir()) == ["public", "reports", "stats"]


def test_the_bars_are_left_for_specs_only_by_a_full_run(weekly, tmp_path):
    run, _ = weekly
    bars = tmp_path / "bars"
    assert run(1, "--frames-out", str(bars)) == 4
    assert run(4, "--frames-out", str(bars), "--limit", "2") == 0
    assert not bars.exists()
    assert run(4, "--frames-out", str(bars)) == 0
    assert os.listdir(bars) == ["asx.pkl"]
