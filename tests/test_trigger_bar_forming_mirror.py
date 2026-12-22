"""The deck's forming-bar rule is the engine's (finding #58, 2026-12-22).

The book stamps `trigger_bar_forming` on a fill with
`scanner.broker.vivek_run._trigger_bar_forming`; the deck asks the same
question of a row's `trigger_bar` (app.js `triggerBarForming`) so a trigger on
a bar that has not closed reads as current instead of getting an age worked
out from the bar's LABEL (a weekly bar's label is the Friday it ends on, a
future date all week).

app.js cannot import the engine, so it carries the bar-end offsets as a JSON
literal; this parses that literal out of the shipped file and compares it with
the engine's table. The behaviour is one case table,
tests/fixtures/trigger_bar_forming_cases.json, run here through the engine and
in test/deck_truth.test.js through the shipped JS function.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
from zoneinfo import ZoneInfo

import pytest

from scanner import config
from scanner.broker import vivek_run as vr

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / "public" / "js" / "app.js").read_text(encoding="utf-8")
CASES = json.loads((ROOT / "tests" / "fixtures" / "trigger_bar_forming_cases.json")
                   .read_text(encoding="utf-8"))["cases"]


def test_the_bar_end_offsets_are_the_engine_s():
    m = re.search(r"const BAR_END_OFFSET_DAYS = (\{[^;]*\});", APP)
    assert m, "app.js no longer declares BAR_END_OFFSET_DAYS as a one-line literal"
    assert json.loads(m.group(1)) == vr._BAR_END_OFFSET_DAYS


def test_the_deck_reads_the_session_close_the_engine_reads():
    """Both sides call a day's bar final at VIVEK_JOURNAL_SESSION's close. The
    deck's copy is SESSION_STALE (held to config by test_deck_session_stale);
    this pins that the forming rule reads its CLOSE, slots 2 and 3, in the
    market's own zone. Read inside barFinalMs only: sessionStaleness takes the
    same close on a line that looks the same."""
    a = APP.index("const barFinalMs = ")
    body = APP[a:APP.index("const triggerBarForming = ", a)]
    assert "const sess = SESSION_STALE[market], tz = WEEKEND_TZ[market];" in body
    assert "out = zonedInstant(Y, M, D, sess[2], sess[3], tz);" in body, (
        "barFinalMs must take the bar's last day at the session close")
    assert body.count("zonedInstant(") == 1


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_engine_answers_every_shared_case(case):
    tz = ZoneInfo(config.MARKETS[case["market"]].timezone)
    now = dt.datetime.fromisoformat(case["at"].replace("Z", "+00:00")).astimezone(tz)
    got = vr._trigger_bar_forming(case["market"], case["tf"], case["bar"], now)
    assert got is case["want"], (case["name"], case["why"], got)


def test_the_case_table_covers_every_market_and_answer():
    seen = {(c["market"], c["want"]) for c in CASES}
    for market in config.MARKETS:
        assert (market, True) in seen and (market, False) in seen, market
    assert any(c["want"] is None for c in CASES)
    assert {c["tf"] for c in CASES if c["want"] is not None} == set(vr._BAR_END_OFFSET_DAYS)
