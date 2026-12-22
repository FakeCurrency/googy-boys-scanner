"""REFINE200 #20 -- a paper-bot crash must not exit 0.

run.py wrapped `vivek_run.run_market` in `except Exception: print("bot book:
skipped")` and never recorded it, so a run whose bot layer threw -- the book
not managed, no stop tested, no entry decided -- read green. The fix records it
in `failed_markets` beside the markets whose SCAN threw, so the process still
publishes everything (the scan pair, the slim prices file, bot_rules.json) and
only then exits 1. These tests drive the real `main()` end to end with the
network and the heavy layers stubbed out.
"""
from __future__ import annotations

import json
import logging
import sys

import pandas as pd
import pytest

from scanner import config, output, scan
from scanner import run as runmod


@pytest.fixture()
def harness(tmp_path, monkeypatch):
    uni = [{"symbol": "AAA", "name": "Alpha", "yf": "AAA", "sector": ""}]
    monkeypatch.setattr(runmod, "load_universe", lambda m, full=True: list(uni))
    monkeypatch.setattr(runmod, "identity_kwargs", lambda *a, **k: {})
    monkeypatch.setattr(runmod, "fetch", lambda m, t, **k: ({"AAA": pd.DataFrame({"Close": [1.0]})}, {}))
    monkeypatch.setattr(runmod, "merge_with_cache",
                        lambda m, fresh, t, **k: (dict(fresh), {"fresh": 1, "reused": 0}))
    monkeypatch.setattr(runmod, "tag_sources", lambda *a, **k: None)
    monkeypatch.setattr(runmod, "_scan_health", lambda *a, **k: 0)
    monkeypatch.setattr(runmod, "download", lambda *a, **k: {})   # FX leg: no rate

    def fake_scan(market_key, **kw):
        return {"market": market_key, "schema_version": config.VIVEK_SCHEMA_VERSION,
                "generated_at": "2026-10-14T10:00:00+00:00", "scanned": 1,
                "universe_size": 1, "results": [], "prices": {"AAA": 1.0},
                "price_age": {}}
    monkeypatch.setattr(scan, "scan_vivek_market", fake_scan)

    from scanner import funnelhistory, history_archive, sectors
    monkeypatch.setattr(funnelhistory, "append", lambda *a, **k: None)
    monkeypatch.setattr(history_archive, "update", lambda *a, **k: {})
    monkeypatch.setattr(sectors, "fetch", lambda: {"markets": {"asx": {"sectors": []},
                                                              "us": {"sectors": []}}})
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", True)
    monkeypatch.setattr(sys, "argv", ["scanner.run", "--market", "nasdaq",
                                      "--out", str(tmp_path)])
    return tmp_path


def _bot(monkeypatch, fn):
    from scanner.broker import vivek_run
    monkeypatch.setattr(vivek_run, "run_market", fn)


def test_a_bot_crash_exits_non_zero_after_publishing_everything(harness, monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("book exploded")
    _bot(monkeypatch, boom)
    with pytest.raises(SystemExit) as exc:
        runmod.main()
    assert exc.value.code == 1, "a bot-layer crash must fail the run, not read green"
    out = capsys.readouterr().out
    assert "bot book: FAILED (RuntimeError: book exploded)" in out
    assert "nasdaq: bot book: RuntimeError: book exploded" in out, \
        "the closing summary must name the market AND say it was the bot layer"
    # ...and still published the scan and every surface after the loop.
    for name in ("nasdaq_vivek.json", "nasdaq_vivek_detail.json",
                 "nasdaq_prices.json", "bot_rules.json", "sectors.json"):
        assert (harness / name).exists(), f"{name} must still publish"
    out.encode("ascii")   # scanner prints stay console-safe (cp1252)


def test_a_healthy_bot_run_still_exits_cleanly(harness, monkeypatch, capsys):
    _bot(monkeypatch, lambda *a, **k: {"open": [{"market": "nasdaq", "direction": "long"}]})
    runmod.main()                                   # no SystemExit
    out = capsys.readouterr().out
    assert "bot book: 1 open | 0 short" in out
    assert "FAILED" not in out
    assert json.loads((harness / "nasdaq_prices.json").read_text())["prices"] == {"AAA": 1.0}


def test_the_bot_is_handed_the_clock_the_scan_judged_forming_bars_by(harness, monkeypatch):
    """REPORT ONLY (2026-12-22): the fill's `level_asof` stamp names the newest
    daily bar the scan built its plans on, which depends on the minute the
    SCAN read the clock, not the minute the bot started. run.py passes the
    scan payload's own generated_at."""
    seen = {}

    def fake(*a, **k):
        seen.update(k)
        return {"open": []}
    _bot(monkeypatch, fake)
    runmod.main()
    assert seen.get("scan_at") == "2026-10-14T10:00:00+00:00"


def test_the_bot_line_says_when_the_exchange_is_shut_all_day(harness, monkeypatch, capsys):
    """Owner, 2026-12-22: on a full-day exchange closure the bot prices and
    saves the book and books nothing. The runner's own log line says so too,
    now that a scan prints the bot's lines, but THIS is the line every scan
    log has always carried, so it says why as well -- and on every other day
    it reads exactly as it always has."""
    from scanner.broker import vivek_run
    _bot(monkeypatch, lambda *a, **k: {"open": [{"market": "nasdaq", "direction": "long"}]})
    asked = []
    monkeypatch.setattr(vivek_run, "shut_all_day",
                        lambda market, now=None: asked.append(market) or "Christmas Day")
    runmod.main()
    out = capsys.readouterr().out
    assert asked == ["nasdaq"], "the line must ask about the market it just ran"
    assert ("  bot book: 1 open | 0 short | NASDAQ is shut all day (Christmas Day): "
            "nothing opened, closed or time-stopped\n") in out
    out.encode("ascii")
    monkeypatch.setattr(vivek_run, "shut_all_day", lambda market, now=None: None)
    runmod.main()
    out = capsys.readouterr().out
    assert "  bot book: 1 open | 0 short\n" in out and "shut all day" not in out


def test_the_shut_day_wording_keeps_the_dry_run_tag(harness, monkeypatch, capsys):
    """Both tags print on a dry run. (The closure's short name, "Boxing Day"
    without the table's note, is shut_all_day's: tests/test_shut_days.py.)"""
    from scanner.broker import vivek_run
    _bot(monkeypatch, lambda *a, **k: {"open": [{"market": "nasdaq", "direction": "long"}]})
    monkeypatch.setattr(vivek_run, "shut_all_day", lambda market, now=None: "Boxing Day")
    monkeypatch.setattr(config, "VIVEK_BOT_DRY_RUN", True)
    runmod.main()
    out = capsys.readouterr().out
    assert ("  bot book: 1 open | 0 short | DRY-RUN | NASDAQ is shut all day (Boxing Day): "
            "nothing opened, closed or time-stopped\n") in out


def test_a_failure_in_the_shut_day_wording_never_fails_a_bot_run_that_worked(harness, monkeypatch, capsys):
    """The wording is asked for AFTER run_market has priced and saved the
    book. If it threw inside the bot's own try, a run that worked would print
    FAILED and exit 1, and scan.yml would then skip the commit of the book it
    had just saved."""
    from scanner.broker import vivek_run
    _bot(monkeypatch, lambda *a, **k: {"open": [{"market": "nasdaq", "direction": "long"}]})

    def boom(market, now=None):
        raise KeyError("display helper blew up")
    monkeypatch.setattr(vivek_run, "shut_all_day", boom)
    runmod.main()                                   # no SystemExit
    out = capsys.readouterr().out
    assert "  bot book: 1 open | 0 short\n" in out and "FAILED" not in out


def test_the_bot_failure_is_recorded_not_swallowed():
    """Structural pin beside the behaviour above: the bot handler appends to
    the same list the exit block reads."""
    src = (runmod.REPO_ROOT / "scanner" / "run.py").read_text(encoding="utf-8")
    handler = src.split("vivek_run.run_market(", 1)[1].split("except Exception as e:", 1)[1]
    handler = handler.split("except Exception as e:", 1)[0]
    assert "failed_markets.append(" in handler
    assert "bot book: skipped" not in handler
    assert output  # imported for the fixture's side effects


def test_the_bots_own_lines_reach_the_scan_log(harness, monkeypatch, capsys, caplog):
    """run.py never set logging up, so a production scan showed the bot's
    warnings and dropped what it did: no close, no refused fill, no summary.
    The decision engine's own logger stays quiet: it has a SKIP line for every
    row it passes over."""
    def trade(*a, **k):
        logging.getLogger("vivek_run").info("vivek_run [nasdaq]: TIME-STOP AAA")
        logging.getLogger("vivek_bot").info("SKIP  BBB")
        return {"open": []}
    _bot(monkeypatch, trade)
    caplog.set_level("WARNING")                      # both levels as a scan starts
    caplog.set_level("NOTSET", logger="vivek_bot")   # (and put back afterwards)
    monkeypatch.setattr(logging.root, "handlers", [])
    runmod.main()
    out = capsys.readouterr().out
    assert "  vivek_run [nasdaq]: TIME-STOP AAA\n" in out
    assert "SKIP" not in out


def test_the_data_layers_lines_reach_the_scan_log_too(harness, monkeypatch, capsys, caplog):
    """ONE log set-up serves the whole scan, not the bot alone: what the
    download did (frames reused from the cache, the second pass, each crypto
    source) prints beside the bot's lines in the same indent. The decision
    engine still stays quiet. A set-up that only turned `vivek_run` up would
    lose these again."""
    def fetch(m, t, **k):
        logging.getLogger("scanner.data").info(
            "recovery sweep: 3/40 failed pass 1 - cooling 20s then retrying 2")
        logging.getLogger("vivek_bot").info("SKIP  BBB")
        return {"AAA": pd.DataFrame({"Close": [1.0]})}, {}
    monkeypatch.setattr(runmod, "fetch", fetch)
    _bot(monkeypatch, lambda *a, **k: {"open": []})
    caplog.set_level("WARNING")                      # both levels as a scan starts
    caplog.set_level("NOTSET", logger="vivek_bot")   # (and put back afterwards)
    monkeypatch.setattr(logging.root, "handlers", [])
    runmod.main()
    out = capsys.readouterr().out
    assert "  recovery sweep: 3/40 failed pass 1 - cooling 20s then retrying 2\n" in out
    assert "SKIP" not in out
    src = (runmod.REPO_ROOT / "scanner" / "run.py").read_text(encoding="utf-8")
    assert src.count("logging.basicConfig(") == 1, "one log set-up, not one per layer"
