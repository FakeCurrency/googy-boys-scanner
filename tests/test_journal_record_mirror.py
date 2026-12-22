"""The journal's record tiles are scripts/decision_pack.py's maths -- pinned.

Finding #38 (22 Dec 2026): the journal opens on the live cycle and its tiles
print the RULES' closes of the view alone, the hand closes on their own line,
and beside the rules figure the same closes plus every open row at its booked
+ open R ("with open rows at their marks"). journal.js works that out in the
browser (viewRecord) from the book it already loads.

A figure the owner will read against the decision pack's printout is only
worth showing if it cannot drift from it, so both sides are held to ONE file,
tests/fixtures/record_cases.json:

  * this file re-derives every expectation with the pack's own helpers
    (is_rules, r_of, open_r, stats: added left to right, totals to 2 places,
    averages to 3);
  * test/journal_checkpoints.test.js runs the shipped viewRecord over the
    same cases.

Change the pack's maths and this goes red; change the page's and the JS suite
does. Neither side can move alone.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
JOURNAL = ROOT / "public" / "js" / "journal.js"
CASES = ROOT / "tests" / "fixtures" / "record_cases.json"

_spec = importlib.util.spec_from_file_location("decision_pack", ROOT / "scripts" / "decision_pack.py")
dp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dp)

KEYS = ("n", "total", "avg", "wins", "win_pct")


def _cases():
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


def _pick(s):
    # round() can hand back -0.0; the fixture (and the page) print it as 0.
    return {k: (s[k] + 0.0 if isinstance(s[k], float) else s[k]) for k in KEYS}


def _expected(case):
    view = case["view"]
    mine = (lambda r: True) if view == "all" else (lambda r: r.get("cycle") == view)
    closed = [r for r in case["closed"] if mine(r)]
    opn = [r for r in case["open"] if mine(r)]
    rules = [r for r in closed if dp.is_rules(r)]
    hand = [r for r in closed if not dp.is_rules(r)]
    # The closes first, then the open rows, each open row at booked + open R.
    both = [(r, False) for r in rules] + [(r, True) for r in opn]
    return {
        "rules": _pick(dp.stats(rules)),
        "hand": _pick(dp.stats(hand)),
        "open": len(opn),
        "with_open": _pick(dp.stats(both, value=lambda x: dp.open_r(x[0]) if x[1] else dp.r_of(x[0]))),
    }


def test_decision_pack_produces_every_shared_expectation():
    cases = _cases()
    assert len(cases) >= 10
    for case in cases:
        assert _expected(case) == case["expect"], (
            f"{case['name']}: scripts/decision_pack.py now gives {_expected(case)} but "
            f"tests/fixtures/record_cases.json expects {case['expect']} -- the journal's tiles "
            f"(journal.js viewRecord) are held to the same file; move both in plain sight")


def test_the_cases_sit_on_the_edges_that_matter():
    by = {c["name"]: c for c in _cases()}
    names = " | ".join(by)
    # booked + open, not open alone (NEXT100 #4)
    runner = next(c for c in by.values() if "runner" in c["name"])
    booked = sum(dp.r_of(r) for r in runner["open"])
    assert booked > 0 and runner["expect"]["with_open"]["total"] != round(
        sum(dp.r_of(r) for r in runner["closed"]) + sum(dp.unreal_of(r) for r in runner["open"]), 2), names
    # an unpriced / malformed open row, a padded reason, a close with no R
    assert any(r.get("unreal_r") is None for c in by.values() for r in c["open"]), names
    assert any(isinstance(r.get("unreal_r"), str) for c in by.values() for r in c["open"]), names
    assert any(str(r.get("exit_reason") or "") != str(r.get("exit_reason") or "").strip().lower()
               and dp.is_rules(r) for c in by.values() for r in c["closed"]), names
    assert any(r.get("realized_r") is None and dp.is_rules(r) for c in by.values() for r in c["closed"]), names
    # a view with nothing in it, a view with open rows only, a view with closes only
    shapes = {(c["expect"]["rules"]["n"] > 0, c["expect"]["open"] > 0) for c in by.values()}
    assert shapes == {(True, True), (True, False), (False, True), (False, False)}, shapes
    # an average on a rounding half: Python rounds it to even, toFixed would not
    half = next(c for c in by.values() if "rounding half" in c["name"])
    assert half["expect"]["rules"]["avg"] == 0.062 and half["expect"]["rules"]["total"] == 0.12


def test_the_page_reads_the_packs_mirrors_and_values_an_open_row_as_the_pack_does():
    """viewRecord must classify with prIsRules and value with prR (the
    line-for-line mirrors tests/test_checkpoint_mirror.py pins), and an open
    row must be booked + open: decision_pack.open_r."""
    src = JOURNAL.read_text(encoding="utf-8")
    m = re.search(r"function viewRecord\(d\) \{(.*?)\n  \}", src, re.S)
    assert m, "journal.js lost viewRecord -- re-point this pin"
    body = m.group(1)
    assert "closed.filter(prIsRules)" in body and "!prIsRules(r)" in body, "viewRecord no longer splits with prIsRules"
    assert "rules.map(prR).concat(open.map(openRowR))" in body, (
        "the with-open-rows total is no longer the rules closes then the open rows, added in that order")
    assert re.search(r"const openRowR = \(r\) => prR\(r\) \+ \(typeof r\.unreal_r === \"number\" && "
                     r"r\.unreal_r === r\.unreal_r \? r\.unreal_r : 0\);", src), (
        "openRowR no longer mirrors decision_pack.open_r (realized_r + unreal_r, a non-number 0)")
