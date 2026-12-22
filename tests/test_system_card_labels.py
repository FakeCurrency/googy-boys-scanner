"""The SYSTEM page's by-market card labels its replay column for what it is.

22 Dec 2026. The card showed the replay's +0.107R (ASX) and +0.261R (NASDAQ)
beside the live book's -0.247R and -0.302R under the heading "replay, avg R".
That replay is the long-only walk-forward backtest, which never closes a trade
on the clock, while 116 of the live book's 169 rules closes were the 28-day
time stop. Two exit rules were shown as if they were one, so the page now says
"no time stop" at the figure and "not the live exit rule" in the caption
(public/js/system-backtest.js; the wording itself is tested in
test/system_backtest.test.js).

The label is words in a script, and the facts behind it live in Python. These
tests tie the two together, so the label cannot outlive what it describes:

* the card's replay column still comes from the long-only walk-forward report;
* that engine still says, in its own report, that it does not replay the time
  stop;
* the live book still has a time stop.

If one of them fails, the facts moved: reword or drop the label in
system-backtest.js (marketCard and exitLine) in the same change.
"""
import inspect
import pathlib
import re

import pytest

from scanner import config, run
from scanner import vivek_backtest as bt

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGE_JS = ROOT / "public" / "js" / "system-backtest.js"
WORKFLOW = ROOT / ".github" / "workflows" / "vivek_backtest.yml"


@pytest.fixture(autouse=True)
def _fx_memo(tmp_path):
    """portfolio_sim prices dollars through a per-process FX memo: leave none behind."""
    bt.set_fx_path(tmp_path / "report.json")
    yield
    bt.set_fx_path(bt.OUT_FILE)


def _eligible_trades() -> list[dict]:
    """Three closed trades the bot's own entry rule takes (grade, cell, level gate)."""
    tf, triggers = next(iter(config.VIVEK_BOT_ENTRY_CELLS.items()))
    return [{"symbol": f"T{i}", "market": "nasdaq", "direction": "long",
             "entry": 100.0, "stop": 90.0, "risk": 10.0,
             "entry_date": f"2026-01-{i:02d}", "exit_date": f"2026-02-{i:02d}",
             "grade": config.VIVEK_BOT_GRADES[0], "entry_type": triggers[0], "timeframe": tf,
             "level_tf": config.VIVEK_BOT_LEVEL_TF_ALLOW[0],
             "realized_r": 1.0, "exits": []} for i in range(1, 4)]


def _page_strings() -> str:
    """The script with its comments stripped: what the page can put on screen."""
    js = PAGE_JS.read_text(encoding="utf-8")
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"^\s*//.*$", "", js, flags=re.M)


def test_the_cards_replay_column_is_the_long_only_walk_forward_report():
    assert run.ENTRY_QUALITY_SOURCE.name == "vivek_backtest_longonly.json"
    default = inspect.signature(run._evidence_by_market).parameters["bt_path"].default
    assert default == run.ENTRY_QUALITY_SOURCE, (
        "the card's replay column changed source: the 'no time stop' label in "
        "public/js/system-backtest.js describes the long-only walk-forward report")
    # ...and that file is written by the walk-forward engine, never the parity
    # replay (the one path that does model the time stop).
    lines = [ln for ln in WORKFLOW.read_text(encoding="utf-8").splitlines()
             if "python -m scanner.vivek_backtest" in ln]
    assert lines, "vivek_backtest.yml no longer runs the walk-forward engine"
    assert all("--parity" not in ln for ln in lines)
    assert 'OUT="public/data/vivek_backtest_longonly.json"' in WORKFLOW.read_text(encoding="utf-8")


def test_that_report_says_itself_that_it_does_not_replay_the_time_stop():
    sim = bt.portfolio_sim(_eligible_trades())
    assert sim.get("taken"), "the fixture trades must be ones the bot's rule takes"
    listed = sim["params"]["not_simulated"]
    assert any(re.match(r"time_stop\b", str(x)) for x in listed), (
        "the walk-forward report no longer lists the time stop as not simulated: "
        "if it is modelled now, drop the 'no time stop' label on the system page")


def test_the_live_book_has_a_time_stop_and_publishes_its_day_count():
    assert config.VIVEK_BOT_MAX_HOLD_DAYS > 0, (
        "the live time stop is off: the system page's 'not the live exit rule' wording "
        "has nothing left to describe")
    assert "time" in config.VIVEK_BOT_RULES_EXITS
    assert run.bot_rules_payload()["max_hold_days"] == config.VIVEK_BOT_MAX_HOLD_DAYS, (
        "the page reads the live day count from bot_rules.json max_hold_days")


def test_the_page_says_no_time_stop_at_the_figure_and_names_the_live_rule():
    js = _page_strings()
    assert ", no time stop" in js and "avg R</th>" in js, "the column heading carries the label"
    assert js.count("not the live exit rule") >= 2, "the card's caption and each report's exits line"
    assert "rules.max_hold_days" in js, "the day count is read off the rules file, never typed"
    assert not re.search(r"after\s+\d+\s+days", js), "no hand-typed day count in the script"
    assert "not_simulated" in js, "a report's exits line follows the report's own list"
