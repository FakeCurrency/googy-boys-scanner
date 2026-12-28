"""The later exams of 28 Dec 2026: the years before 2019, the lower bar, back from the halt.

The law is docs/DECISIONS_2026-10-14.md, "the checks on the small-shares pass, a lower bar, and one
left-field rule", pushed before any of it was built. What is pinned here:

* every new number and date in config is the one a sentence of the law states;
* each kick word runs the exam the law gives it, the list of words is closed, and the workflow's list is config's;
* the morning's exam ("small") still finds the trades and the marks it found before any of this was added
  (a fingerprint recorded on the code as it stood then);
* the lower bar is the morning's trades sorted into two piles, nothing more;
* the halt rule, line by line, on hand-made bars; that it reads nothing after its signal day; and that the
  years before 2019 really end on 31 December 2018.

SIMULATION ONLY: no trade path reads any of this.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import pathlib
import re
import subprocess
from collections import Counter

import numpy as np
import pandas as pd
import pytest
import yaml

from scanner import config, lens_trial as lt, lens_trial_rules as R, lens_trial_score as S

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORDS = ("small", "early", "bands", "bands-early", "halt", "halt-early")
EARLY, LATE = config.LENS_TRIAL_SMALL_WINDOWS["early"], config.LENS_TRIAL_SMALL_WINDOWS["late"]


def _law() -> str:
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    head = "\n## 28 Dec 2026: the checks on the small-shares pass, a lower bar, and one left-field rule\n"
    return " ".join(text.split(head, 1)[1].split("\n## ", 1)[0].replace("*", "").split())


def _said(iso: str) -> str:
    """A date as the law writes it: 1 January 2011."""
    day = dt.date.fromisoformat(iso)
    return f"{day.day} {day:%B %Y}"


@pytest.fixture
def in_force(monkeypatch):
    """Put an exam's years in force for one test; the two dates go back afterwards."""
    def put(exam: str) -> None:
        monkeypatch.setattr(config, "LENS_TRIAL_FROM", config.LENS_TRIAL_FROM)
        monkeypatch.setattr(config, "LENS_TRIAL_LATE_FROM", config.LENS_TRIAL_LATE_FROM)
        lt.put_in_force(exam)
    return put


# -- the numbers and the dates are the law's ----------------------------------

def test_every_new_number_and_date_is_the_one_the_law_states():
    law, c = _law(), config
    (least, most), split = c.LENS_TRIAL_SMALL_DOLLARS, c.LENS_TRIAL_SMALL_SPLIT
    first, last, late = (dt.date.fromisoformat(EARLY[k]) for k in ("from", "to", "late_from"))
    months = (last.year - first.year) * 12 + last.month - first.month + 1
    word = {8: "eight", 0.25: "a quarter"}
    for sentence in (
            # check two: the years before 2019
            f"Buys from {_said(EARLY['from'])} to {_said(EARLY['to'])}: {word[months // 12]} years and {months} months",
            f"Early years {first.year} to {late.year - 1}, late years {late.year} to {last.year}.",
            f"The prices end on {_said(EARLY['to'])}.",
            f"Prices before {_said(EARLY['bars_from'])} are cut off too",
            f"the same band (A${least:,.0f} to under A${most:,.0f} a day)",
            f"too few under {c.LENS_TRIAL_MIN_MONTHS} of the {months} months, {c.LENS_TRIAL_BLIND_RUNS} blind runs first",
            f"does not reach back far enough for {c.LENS_TRIAL_MIN_SESSIONS} sessions before {first.year}, the run says "
            "so and stops: it is not moved to later dates afterwards",
            "The same three contestants",
            # the lower bar
            f"- A${least:,.0f} to under A${split:,.0f} a day (the smallest), and - A${split:,.0f} to under A${most:,.0f} a day, "
            "each for Specs and for the plain rule: four lines, on 2019 to 2026",
            "The similar shares of a trade come from its own half.",
            "Ignition is left out",
            f"Specs on every share trading A${split:,.0f} a day or more",
            "These are this morning's trades sorted into two piles",
            f"The bar is drawn over the four lines ({c.LENS_TRIAL_MIN_ERRORS:g} errors or more).",
            # back from the halt, its nine lines
            f"the share averaged A${least:,.0f} to under A${most:,.0f} traded a day over its last "
            f"{c.LENS_TRIAL_DOLLAR_SESSIONS} bars, has {c.LENS_TRIAL_MIN_SESSIONS} bars of prices, is no fund or listed "
            "product. No price floor.",
            f"a day on which at least {word[c.LENS_TRIAL_SESSION_SHARE]} of the listed names traded) between the share's "
            "first and last bar, on which the share has no bar, or a bar with no volume.",
            f"3. A halt: {c.LENS_TRIAL_SMALL_HALT_MIN} to {c.LENS_TRIAL_SMALL_HALT_MAX} such sessions in a row.",
            f"it traded on each of the {c.LENS_TRIAL_SMALL_HALT_CLEAN} sessions that end with its last trade before the halt.",
            "every bar inside it is flat (its high equals its low). A bar with no volume and a range is a missing volume: "
            "no signal.",
            "is the first session it trades again, and it closes above its last close before the halt, by no more than "
            f"{c.LENS_TRIAL_DAY_LIMIT:g} times (more is a wrong price).",
            f"7. Buy A${c.VIVEK_BOT_POSITION_NOTIONAL:,.0f} at the next session's open, if it trades then and the open is "
            "not a wrong price. One open trade a share.",
            "8. No stop and no target.",
            f"9. Sell at the first open it trades after {c.INSIDER_TRIAL_HOLD} of its daily prices held, the buy day being "
            "the first: one month, the hold the insider exam used",
            f"the average of the {c.LENS_TRIAL_ALIKE_N} nearest small shares bought the same morning",
            f"all six conditions; the bar {c.LENS_TRIAL_MIN_ERRORS:g} errors or more if its own redrawn months ask for "
            f"more; too few under {c.LENS_TRIAL_MIN_MONTHS} months; {c.LENS_TRIAL_BLIND_RUNS} blind runs first.",
            "returns that closed down or flat, bought the same way (the control); one-session gaps; the same rule on every "
            f"share trading A${least:,.0f} a day or more; the judged trades without the days Specs also gave an A+ or A; "
            "the usual size of one price step at its buys; signals and trades by year.",
            # how they are run
            "`early` (check two), `bands` (the lower bar), `halt` (the left-field rule), and, only if their first run "
            "passes, `bands-early` and `halt-early`. `small` stays this morning's exam. Each is run once."):
        assert sentence in law, sentence
    assert months == 96 and (first.month, first.day, late.month, late.day, last.month, last.day) == (1, 1, 1, 1, 12, 31)
    assert EARLY["period"] == "max", "ten years of prices do not reach 2011"
    assert EARLY["bars_from"] < EARLY["from"] < EARLY["late_from"] < EARLY["to"] < c.LENS_TRIAL_FROM
    # the morning's own years: config's two dates and the same download. They END with 2026 (the law: "four lines,
    # on 2019 to 2026", "2019 to 2026 by month"), so a download that reaches 2027 is cut off there: 96 months, as
    # the years before 2019 are. Nothing is cut at the front.
    assert LATE == {"from": c.LENS_TRIAL_FROM, "late_from": c.LENS_TRIAL_LATE_FROM, "to": "2026-12-31", "bars_from": None,
                    "period": c.LENS_TRIAL_PERIOD}
    for sentence in ("four lines, on 2019 to 2026, everything else as this morning", "STW after fees; 2019 to 2026 by month"):
        assert sentence in law, sentence
    assert lt._years_months() == months == 96, "the two sets of years are as long as each other"
    assert lt.years_gone_by(EARLY) and not lt.years_gone_by(LATE) and not lt.years_gone_by(None)
    assert (c.LENS_TRIAL_FROM, c.LENS_TRIAL_LATE_FROM, c.LENS_TRIAL_PERIOD) == ("2019-01-01", "2023-01-01", "10y")
    assert least < split < most
    assert c.LENS_TRIAL_SMALL_HALT_CLEAN == c.LENS_TRIAL_DOLLAR_SESSIONS, "a number the exam already had"
    assert set(c.LENS_TRIAL_SMALL_WINDOWS) == {"late", "early"}


def test_each_word_runs_the_exam_the_law_gives_it():
    assert sorted(config.LENS_TRIAL_SMALL_EXAMS) == sorted(WORDS)
    assert config.LENS_TRIAL_SMALL_EXAMS == {
        "small": ("small", "late"), "early": ("small", "early"), "bands": ("bands", "late"),
        "bands-early": ("bands", "early"), "halt": ("halt", "late"), "halt-early": ("halt", "early")}
    assert lt.exams() == ("four", *config.LENS_TRIAL_SMALL_EXAMS)
    for word in WORDS:
        kind, years = config.LENS_TRIAL_SMALL_EXAMS[word]
        assert (lt.kind_of(word), R.kind_of(word)) == (kind, kind)
        assert lt.window_of(word) is R.window_of(word) is config.LENS_TRIAL_SMALL_WINDOWS[years]
        assert lt.markets_of(word) == ("asx",), "the ASX alone"
        assert lt.period_of(word) == ("max" if years == "early" else config.LENS_TRIAL_PERIOD)
        assert lt.parser().parse_args(["plan", "--out", "x", "--exam", word]).exam == word
        assert lt.groups_of(word) == lt.groups_of(kind), "the same contestants on either set of years"
    # who sits each: the morning's three; four lines for the lower bar and no Ignition; one for the halt
    small, bands, halt = (lt.groups_of(word) for word in ("early", "bands", "halt"))
    assert small == lt.groups_of("small") and small[0][:small[1]] == (
        ("specs", "judged"), ("ignition", "judged"), ("strongest", "judged"))
    assert bands[0][:bands[1]] == (("specs", "low"), ("specs", "high"), ("strongest", "low"), ("strongest", "high"))
    assert bands[0][bands[1]:] == (("specs", "over_split"),) and not any(who == "ignition" for who, _ in bands[0])
    assert halt[0][:halt[1]] == (("halt", "judged"),)
    assert set(halt[0][halt[1]:]) == {("halt", "down"), ("halt", "one_session"), ("halt", "any_turnover"),
                                      ("halt", "no_specs")}
    # every row a trade can carry is a row the marking knows, and has a turnover rule of its own or the band's
    for word, screens in (("bands", R.BANDS_SCREENS), ("halt", R.HALT_SCREENS)):
        marked = {(who, row) for who, (_, rows) in screens.items() for row in rows} - {("specs", "outside")}
        plain = {("strongest", "low"), ("strongest", "high")} if word == "bands" else set()
        assert marked | plain == set(lt.groups_of(word)[0])
        assert {row for _, row in marked} <= set(R.can_buy_of("asx", word))
    # the exam of 23 December is as it was, and a word that names no exam is refused
    assert (lt.kind_of("four"), lt.window_of("four"), lt.period_of("four")) == ("four", None, config.LENS_TRIAL_PERIOD)
    assert lt.markets_of("four") == tuple(config.LENS_TRIAL_MARKETS)
    for stranger in ("Small", "later", "", "bands_early"):
        with pytest.raises(lt.Refused):
            lt.kind_of(stranger)
        with pytest.raises(ValueError):
            R.kind_of(stranger)
        with pytest.raises(SystemExit):
            lt.parser().parse_args(["plan", "--out", "x", "--exam", stranger])


def _plan_step() -> tuple[dict, str]:
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "lens_trial.yml").read_text(encoding="utf-8"))
    return wf, next(s["run"] for s in wf["jobs"]["plan"]["steps"] if s.get("id") == "list")


def _pushed(tmp_path, step: str, word: str | None, event: str = "push", n=[0]) -> tuple[int, str, str, str]:
    """The plan step's own shell on a checkout whose kick file holds ``word`` (None = no file), with a python that
    only says what it was asked: (exit code, the exam it was asked for or "", what the step wrote for the next
    jobs, what it printed)."""
    if not (tmp_path / "python").exists():
        (tmp_path / "python").write_text('#!/bin/sh\necho "ARGS $@"\n')
        (tmp_path / "python").chmod(0o755)
    n[0] += 1
    at = tmp_path / f"repo-{n[0]}"
    (at / ".github").mkdir(parents=True)
    if word is not None:
        (at / ".github" / "lens-trial-kick").write_bytes(word.encode("utf-8"))
    r = subprocess.run(["bash", "-e", "-c", step], cwd=at, capture_output=True, text=True,
                       env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(at), "GITHUB_EVENT_NAME": event,
                            "GITHUB_OUTPUT": str(at / "o")})
    asked = re.search(r"ARGS .*--exam (\S+)", r.stdout)
    return r.returncode, asked[1] if asked else "", (at / "o").read_text() if (at / "o").exists() else "", r.stdout + r.stderr


def test_the_workflow_knows_the_same_closed_list_of_words(tmp_path):
    """The kick file's word reaches the plan command only when it is one of config's (or "four"). The button sits
    the four-way test. Run through the step's own shell."""
    _wf, step = _plan_step()
    listed = re.findall(r"^\s*([a-z|-]+)\) EXAM=\"\$WORD\" ;;$", step, re.M)
    assert len(listed) == 1 and sorted(listed[0].split("|")) == sorted(lt.exams())
    assert len(listed[0].split("|")) == len(config.LENS_TRIAL_SMALL_EXAMS) + 1 == 7
    for word in ("four", *WORDS):
        for text in (word, f"{word}\n", f"  {word} \n", f"{word}\r\n"):
            assert _pushed(tmp_path, step, text)[:3] == (0, word, "go=yes\n"), repr(text)
        assert _pushed(tmp_path, step, word, "workflow_dispatch")[:3] == (0, "four", "go=yes\n"), "the button: the four-way test"
    assert _pushed(tmp_path, step, None, "workflow_dispatch")[:3] == (0, "four", "go=yes\n")
    for name in ("CLAUDE.md", "OPERATIONS.md"):
        row = next(line for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
                   if line.startswith("| `lens_trial.yml` | manual; push "))
        assert all(f"`{word}`" in row for word in ("four", *WORDS)), name


def test_a_push_that_names_no_exam_runs_nothing(tmp_path):
    """Until 28 Dec 2026 a kick file that was taken out, left empty or mistyped ran the four-way test, whose pass
    mark allows one run. Now a push runs the exam its file names and no other: no file or an empty one is a green
    run that stops after the plan job; any other content is a red one. Neither reaches the plan command."""
    wf, step = _plan_step()
    for nothing in (None, "", "\n", "  \n\n"):
        code, asked, out, said = _pushed(tmp_path, step, nothing)
        assert (code, asked, out) == (0, "", "go=no\n"), repr(nothing)
        assert "::notice::" in said and "Nothing was run." in said
    for wrong in ("Small", "Halt", "HALT", "halt early", "bands_early", "bands early", "early2", "smallbands",
                  "small|early", "*", "\ufeffearly", "early # note", "halt\nearly", "bands - early", "?", "[a-z]*", "x"):
        code, asked, out, said = _pushed(tmp_path, step, wrong)
        assert (code, asked, out) == (1, "", ""), repr(wrong)
        assert "::error::" in said and "names no exam" in said and "Nothing was run." in said
        assert wrong.strip() not in said or wrong.strip() in ("x", "?"), "the file's own text is not printed"
    # what stops the other two jobs: the plan job hands on "go", the pieces ask for it, and the pool needs the pieces
    jobs = wf["jobs"]
    assert jobs["plan"]["outputs"]["go"] == "${{ steps.list.outputs.go }}"
    assert jobs["pieces"]["if"] == "needs.plan.outputs.go == 'yes'" and jobs["pieces"]["needs"] == "plan"
    assert jobs["pool"]["needs"] == ["plan", "pieces"] and "if" not in jobs["pool"], "skipped with the pieces"
    upload = next(s for s in jobs["plan"]["steps"] if s.get("name") == "Upload the list")
    assert upload["if"] == "steps.list.outputs.go == 'yes'", "there is no list to upload"
    head = " ".join(re.sub(r"\n#\s*", " ", (ROOT / ".github" / "workflows" / "lens_trial.yml").read_text(
        encoding="utf-8").split("\nname:")[0]).split())
    for want in ("A PUSH RUNS THE EXAM ITS KICK FILE NAMES AND NO OTHER", "takes the file out, or leaves it empty, runs "
                 "nothing", "It never falls back to the four-way test", 'so does a kick file whose one word is "four"'):
        assert want in head, want
    assert "Any other word" not in head


def test_the_manuals_say_one_kick_a_push_and_wait_for_the_run_before():
    """The exams share one kick file and one group a branch. GitHub runs once for a push, and keeps one run going
    and one waiting: a third cancels the one that waits. Each exam is run once, so the order is written down."""
    wf, _step = _plan_step()
    assert wf["concurrency"] == {"group": "lens-trial-${{ github.ref_name }}", "cancel-in-progress": False}
    head = " ".join(re.sub(r"\n#\s*", " ", (ROOT / ".github" / "workflows" / "lens_trial.yml").read_text(
        encoding="utf-8").split("\nname:")[0]).split())
    for want in ("ONE KICK A PUSH, AND THE NEXT ONLY WHEN THE RUN BEFORE HAS FINISHED", "pushed together, give one run, of "
                 "the last word", "cancels the one that was waiting", "wait for its run's pool job to end, then push the "
                 "next"):
        assert want in head, want
    for name in ("CLAUDE.md", "OPERATIONS.md"):
        row = next(line for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
                   if line.startswith("| `lens_trial.yml` | manual; push "))
        for want in ("One kick a push, and the next only when the run before has finished", "cancels the one that was "
                     "waiting", "runs nothing", "names no exam"):
            assert want in row, (name, want)
        assert "any other word run the four-way test" not in row


def test_an_exams_years_are_put_in_force_and_no_part_runs_without_them(in_force):
    assert (config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM) == (LATE["from"], LATE["late_from"])
    assert all(R.in_force(word) == (word in ("small", "bands", "halt")) for word in WORDS) and R.in_force("four")
    b = R.Bars("S.AX", "asx", "", "", np.arange(300, dtype=np.int64), *(np.full(300, 0.1),) * 4, np.full(300, 1e6))
    with pytest.raises(RuntimeError, match="not put in force"):
        R.trades_of(b, b.day, exam="early")
    for part in (lambda: lt.make_list(2, "halt-early"), lambda: lt._exam({}, "bands-early"),
                 lambda: lt.run_piece({"exam": "early", "pieces": 2, "period": "max"}, 1),
                 lambda: lt.pooled_report({"exam": "early"}, "nowhere")):
        with pytest.raises(lt.Refused, match="put_in_force was not called"):
            part()
    late = lt.settings()
    in_force("early")
    assert (config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM) == (EARLY["from"], EARLY["late_from"])
    assert all(R.in_force(word) == (word.endswith("early")) for word in WORDS)
    assert lt.settings()["digest"] != late["digest"], "a piece made under other years is another run's piece"
    # the 96 months follow from the years by themselves
    assert int(S._month([S._day(EARLY["to"])])[0]) + 1 == 96 and S._late() == 48
    assert S.mark.__module__ and str(np.datetime64(config.LENS_TRIAL_FROM, "M") + 95) == EARLY["to"][:7]
    with pytest.raises(RuntimeError, match="not put in force"):
        R.trades_of(b, b.day, exam="small")
    in_force("four")                           # the exam of 23 December has no years of its own: it moves nothing
    assert config.LENS_TRIAL_FROM == EARLY["from"]
    in_force("bands")
    assert (config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM) == (LATE["from"], LATE["late_from"])
    assert int(S._month([S._day("2026-12-24")])[0]) + 1 == 96 and S._late() == 48


def test_the_reading_rules_printed_are_the_laws_own_sentences():
    law = _law()
    assert set(lt.READING_RULES) == {"small", "bands", "halt"}
    for kind, rules in lt.READING_RULES.items():
        assert len(rules) >= 2
        for sentence in rules:
            assert sentence in law, sentence
    assert lt.reading_rules("four") == lt.reading_rules("small") == (), "the morning's two reports stay as they were"
    assert lt.reading_rules("early") == lt.READING_RULES["small"]
    assert lt.reading_rules("bands") == lt.reading_rules("bands-early") == lt.READING_RULES["bands"]
    assert lt.reading_rules("halt") == lt.reading_rules("halt-early") == lt.READING_RULES["halt"]
    assert any(f"({config.LENS_TRIAL_MIN_ERRORS:g} errors or more)" in s for s in lt.READING_RULES["bands"])
    assert any('"not apart from Specs"' in s for s in lt.READING_RULES["halt"])
    assert any("the story is wrong" in s for s in lt.READING_RULES["halt"])


def _made_up_report(word: str, judged: dict, printed: dict | None = None, blind_ok: bool = True) -> dict:
    """A report with the figures the first screen reads: {(who, row): (verdict, lead a trade, errors)} for the
    judged lines and {(who, row): (lead a trade, errors)} for the printed ones."""
    figures = lambda lead, t: {"per_trade": lead, "error": None if lead is None else 0.01, "t": t, "early": 1.0, "late": 1.0}
    cells = [{"who": who, "row": row, "place": "asx", "trades": 120, "months_held": 60, "bar": 2.5, "verdict": verdict,
              "lead": figures(lead, t), "checks": {"beats_luck": verdict == "PASS"}}
             for (who, row), (verdict, lead, t) in judged.items()]
    beside = [{"who": who, "row": row, "place": "asx", "trades": 0 if lead is None else 77, "lead": figures(lead, t)}
              for (who, row), (lead, t) in (printed or {}).items()]
    run = {"exam": word} if word in ("four", "small") else {"exam": word, "window": dict(lt.window_of(word))}
    return {"run": run, "blind": {"ok": blind_ok, "passed": 9 if not blind_ok else 1, "runs": 40, "most": 5, "asked": 40},
            "answer": {"cells": cells, "printed": beside}}


def _first_screen(rep: dict) -> str:
    return " ".join(lt._in_short(rep))


def test_a_pass_of_the_halt_is_said_with_what_its_rules_make_of_it():
    """The law: a pass "earns what Specs' pass earned and no more"; if the returns that closed down or flat lead
    by as much, "the story is wrong ..., and that is said even on a pass"; a pass under the bar without the Specs
    days is "not apart from Specs". The report works those out, and never prints a bare "Passed"."""
    halt = lambda verdict, lead, t, down, rest, word="halt": _made_up_report(
        word, {("halt", "judged"): (verdict, lead, t)},
        {("halt", "down"): down, ("halt", "one_session"): (0.001, 0.2), ("halt", "any_turnover"): (0.002, 0.4),
         ("halt", "no_specs"): rest})
    # a pass whose control leads by more, and which is under the bar without the Specs days
    rep = halt("PASS", 0.020, 3.1, (0.030, 2.0), (0.012, 1.9))
    assert lt.halt_reading(rep) | {} == {"judged": 0.020, "down": 0.030, "down_trades": 77, "story_wrong": True,
                                         "rest_errors": 1.9, "rest_trades": 77, "bar": 2.5, "passed": True, "not_apart": True}
    assert lt._said(rep) == ("Passed: Back from the halt (ASX), but not apart from Specs. The returns that closed down or "
                             "flat lead by as much: the story is wrong. A pass here is not an edge: a second copy and the "
                             "years before 2019 come first.")
    text = _first_screen(rep)
    for want in ("That earns what Specs' pass earned and no more: a second copy over the same prices, and the years before "
                 "2019, each run once. Until both agree it is not shown or worded as an edge and nothing in the bot moves.",
                 "It earns no place on paper", "led by +3.00% a trade (77 trades), the judged ones by +2.00%",
                 "THE STORY IS WRONG", "That is said even on a pass.",
                 "its 77 trades lead by +1.90 errors against a bar of 2.50: the pass is NOT APART FROM SPECS."):
        assert want in text, want
    assert "it earns a place on paper" not in text
    # exactly as much is as much; a hair less is not
    assert lt.halt_reading(halt("PASS", 0.020, 3.1, (0.020, 2.0), (0.012, 2.5)))["story_wrong"] is True
    clean = halt("PASS", 0.020, 3.1, (0.0199, 2.0), (0.012, 2.5))
    assert lt.halt_reading(clean)["story_wrong"] is False and lt.halt_reading(clean)["not_apart"] is False, "at the bar is not under it"
    assert lt._said(clean) == ("Passed: Back from the halt (ASX). A pass here is not an edge: a second copy and the years "
                               "before 2019 come first.")
    text = _first_screen(clean)
    assert "the pass stands apart from Specs." in text and "does not call the story wrong" in text
    assert "STORY IS WRONG" not in text and "NOT APART" not in text and "it earns a place on paper" not in text
    # nothing left without the Specs days is not apart either; no return that closed down cannot be read
    bare = halt("PASS", 0.020, 3.1, (None, None), (None, None))
    assert lt.halt_reading(bare)["not_apart"] is True and lt.halt_reading(bare)["story_wrong"] is None
    assert "no trade is left: the pass is NOT APART FROM SPECS." in _first_screen(bare)
    assert "The control could not be read: no return that closed down or flat was found." in _first_screen(bare)
    # no pass: the idea is dropped, and a wrong story is still said
    for verdict in ("NOT SHOWN", "TOO FEW"):
        lost = halt(verdict, 0.004, 0.6, (0.010, 1.0), (0.001, 0.1))
        assert lt._said(lost) == ("Nobody passed anywhere: the idea is dropped. The returns that closed down or flat lead "
                                  "by as much: the story is wrong.")
        assert "It did not pass, so the idea is dropped. No second try with another number." in _first_screen(lost)
        assert "NOT APART" not in _first_screen(lost), "that rule reads a pass"
    # the years before 2019: what is still owed is the second copy
    early = halt("PASS", 0.020, 3.1, (0.001, 0.1), (0.015, 2.9), word="halt-early")
    assert ("this run is the years before 2019, and the second copy over the same prices is still owed" in _first_screen(early))
    # the blind runs failed: no verdict counts, and nothing is made of one
    assert lt.rules_applied(halt("PASS", 0.02, 3.1, (0.03, 2.0), (0.012, 1.9)) | {"blind": {"ok": False}}) == []


def test_a_pass_of_a_half_is_not_new_evidence_and_agreeing_is_said_as_agreeing():
    lines = {("specs", "low"): ("PASS", 0.05, 2.9), ("specs", "high"): ("NOT SHOWN", 0.02, 1.4),
             ("strongest", "low"): ("NOT SHOWN", 0.01, 0.9), ("strongest", "high"): ("PASS", 0.03, 2.7)}
    passed = "Passed: Specs, A$50,000 to under A$100,000 (ASX), Plain rule, A$100,000 to under A$250,000 (ASX). "
    rep = _made_up_report("bands", lines, {("specs", "over_split"): (0.01, 1.0)})
    assert lt._said(rep) == passed + "This is not a new exam and a pass in it is not new evidence: it says where the lead sits."
    text = _first_screen(rep)
    for want in ("This is not a new exam and a pass in it is not new evidence: these are this morning's trades sorted "
                 "into two piles.", "the half has the years before 2019 as its second exam, run once, and a second copy",
                 "It earns no place on paper",
                 "A lead in the smallest half sits where one price step and a thin open cost most.",
                 "A lead in the larger half is nearer to something that could be bought."):
        assert want in text, want
    assert "it earns a place on paper" not in text
    # the years before 2019 are a half's second exam: new prices, so not "this morning's trades", and a copy still owed
    rep = _made_up_report("bands-early", lines, {("specs", "over_split"): (0.01, 1.0)})
    assert lt._said(rep) == passed + "These are the years before 2019, a half's second exam; a second copy is still owed before it counts."
    text = _first_screen(rep)
    for want in ("These are the years before 2019: the second exam of a half that passed on 2019 to 2026, run once.",
                 "a second copy is still owed. It earns no place on paper",
                 "Specs, A$50,000 to under A$100,000 passed all six conditions on the years before 2019. If it passed on "
                 "2019 to 2026 too, this was its second exam",
                 "A half that passed on 2019 to 2026 and reads NOT SHOWN or TOO FEW here has not passed its second exam."):
        assert want in text, want
    assert "it earns a place on paper" not in text and "this morning's trades" not in text
    none = _made_up_report("bands", {k: ("NOT SHOWN", v[1], 1.0) for k, v in lines.items()}, {("specs", "over_split"): (0.01, 1.0)})
    assert lt._said(none) == "Nobody passed anywhere."
    assert "No half passed. For a half, NOT SHOWN means only that it fell under the bar with about half the trades" in _first_screen(none)
    # check two: agreeing, and being turned down
    rep = _made_up_report("early", {("specs", "judged"): ("PASS", 0.04, 2.8), ("ignition", "judged"): ("TOO FEW", None, None),
                                    ("strongest", "judged"): ("NOT SHOWN", 0.01, 0.7)},
                          {("specs", "grade_b"): (0.0, 0.0), ("specs", "any_turnover"): (0.0, 0.0)})
    text = _first_screen(rep)
    for want in ("Specs AGREES: it passed all six conditions here too.",
                 "Plain rule is TURNED DOWN (NOT SHOWN): its pass of this morning then stands as luck or as something that "
                 "came and went, it is never shown or worded as an edge, and it is looked at no more.",
                 "Ignition: TOO FEW. It is judged again only because it sits in the same run.",
                 "Here that means it agrees with this morning's pass, and no more: a second copy goes through this run's "
                 "prices as well, before its answer counts."):
        assert want in text, want
    assert lt._said(rep).startswith("Passed: Specs (ASX). A pass here means it agrees with this morning")
    assert "it earns a place on paper" not in text
    # the two exams that were run before these rules were written keep their own first screen, word for word
    for word in ("four", "small"):
        rep = _made_up_report(word, {("specs", "judged"): ("PASS", 0.04, 2.9)}) if word == "small" else _made_up_report(
            word, {("phasemap", "judged"): ("PASS", 0.04, 2.9)})
        assert lt.rules_applied(rep) == [] and lt._said(rep) in ("Passed: Specs (ASX).", "Passed: PhaseMap (ASX).")
        text = _first_screen(rep)
        assert ("- PASS: it met all of the conditions that were written down before the run. That is not a go for real "
                "money: it earns a place on paper, and that is a ruling still to be made.") in text
        assert "What the rules written before the run make of these figures" not in text
    # and the page that prints the rules says where they are worked out
    said = " ".join(lt._reading_rules(_made_up_report("halt", {("halt", "judged"): ("PASS", 0.02, 3.0)})))
    assert "is worked out under *In short*" in said and "no figure in this report works them out" not in said


# -- the morning's exam is the morning's exam ---------------------------------

def made_up_market(n: int = 70, first: str = "2017-01-02", last: str = "2024-06-28", seed: int = 11):
    """Penny shares with volume spikes, most of them inside the band, and an index fund."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(first, last)
    k = len(days)
    frames = {}
    for j in range(n):
        r, v = rng.normal(0.0003, 0.045, k), rng.lognormal(0, 0.6, k)
        spike = rng.random(k) < 0.012
        v, r = np.where(spike, v * rng.uniform(4, 12, k), v), np.where(spike, np.abs(r) + 0.08, r)
        c = np.clip(rng.uniform(0.03, 0.3) * np.exp(np.cumsum(r)), 0.002, None)
        o = np.r_[c[0], c[:-1]] * np.exp(rng.normal(0, 0.01, k))
        h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.02, k)))
        low = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.02, k)))
        dollars = rng.uniform(45_000, 300_000)
        frames[f"S{j:02d}.AX"] = pd.DataFrame({"Open": o, "High": h, "Low": low, "Close": c, "Volume": v * dollars / c},
                                              index=days)
    f = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, k)))
    fund = pd.DataFrame({"Open": f, "High": f * 1.005, "Low": f * 0.995, "Close": f, "Volume": 1e6}, index=days)
    return frames, fund


def _sat(shares: list, fund, sessions, exam: str):
    """One exam on shares already made into Bars: (the screens' trades, their counts, the market, every trade)."""
    found, counts = [], {}
    for b in shares:
        trades, c = R.trades_of(b, sessions, exam=exam)
        found += trades
        lt._add(counts, c)
    m = S.build("asx", shares, fund, sessions, R.can_buy_of("asx", exam))
    kind = lt.kind_of(exam)
    plain = [] if kind == "halt" else lt.halves(m, S.strongest_trades(m), kind)
    return found, counts, m, found + plain


@pytest.fixture(scope="module")
def market():
    frames, fund = made_up_market()
    shares = [R.bars_of(t, "asx", f, t, "Materials") for t, f in frames.items()]
    sessions = R.sessions_of(shares)
    return shares, R.bars_of("STW.AX", "asx", fund), sessions


@pytest.fixture(scope="module")
def small(market):
    return _sat(*market, "small")


#: What "small" found and how it was marked on ``made_up_market()`` BEFORE the five later words were added:
#: worked out on the commit that holds the law and none of this code (2018b03), and typed in here.
BEFORE = {
    "digest": "066f3a2c7d29f5ec1806d0acf283e0d609593dff1119541c02af97c88c9371ba",
    "trades": 507, "paid": 1927.9906300998314, "sold": 2436.0120851410397, "bar": 2.5,
    "cells": [["specs", "judged", "asx", 16, "NOT SHOWN", 0.049575046466412274, 0.5888947847436435],
              ["ignition", "judged", "asx", 2, "TOO FEW", -0.05569625945094353, -1.2183979642752607],
              ["strongest", "judged", "asx", 449, "NOT SHOWN", 0.10808797446216628, 1.4308658221877595],
              ["specs", "grade_b", "asx", 13, None, 0.03201216211669967, 0.5930819957614036],
              ["specs", "any_turnover", "asx", 27, None, 0.09200781083771782, 1.3692897911970667]],
}


def test_small_still_finds_the_trades_and_the_marks_it_found_before(small):
    """Every trade (who, row, share, signal day, buy day, each sale's day, kind and reason) and every count of a
    refusal as one digest; the prices as two sums; the marking as each line's trades, verdict, lead and errors."""
    _found, counts, m, trades = small
    groups, judged = lt.groups_of("small")
    answer = S.mark(S.prepare({"asx": m}, trades, groups=groups, n_judged=judged))
    trades = sorted(trades, key=lambda t: (t["who"], t["row"], t["sym"], t["sig"]))
    facts = [[t["who"], t["row"], t["sym"], t["sig"], t["day"], [[leg[0], leg[1], leg[4]] for leg in t["legs"]]]
             for t in trades]
    assert R.BY_YEAR not in counts, "the morning's counts have no table by year"
    assert hashlib.sha256(json.dumps([facts, lt._in_order(counts)]).encode()).hexdigest() == BEFORE["digest"]
    assert len(trades) == BEFORE["trades"]
    assert sum(t["px"] for t in trades) == pytest.approx(BEFORE["paid"], rel=1e-9)
    assert sum(leg[2] * leg[3] for t in trades for leg in t["legs"]) == pytest.approx(BEFORE["sold"], rel=1e-9)
    assert answer["bar"] == BEFORE["bar"]
    cells = [c for c in answer["cells"] + answer["printed"] if c["place"] == "asx"]
    for c, (who, row, place, n, verdict, lead, errors) in zip(cells, BEFORE["cells"], strict=True):
        assert (c["who"], c["row"], c["place"], c["trades"], c.get("verdict")) == (who, row, place, n, verdict)
        assert (c["lead"]["per_trade"], c["lead"]["t"]) == pytest.approx((lead, errors), rel=1e-7)
    # and a blind run of it says no more than it did: who and where, no third word
    run = S.blind_run(S.prepare({"asx": m}, trades, groups=groups, n_judged=judged), 1)
    assert all(set(c) == {"who", "place", "lead", "t", "pass"} for c in run["cells"]) and len(run["cells"]) == 6


# -- the lower bar ------------------------------------------------------------

def _bare(t: dict) -> tuple:
    return t["who"], t["sym"], t["sig"], t["day"], t["px"], t["stop"], json.dumps(t["legs"]), json.dumps(t["worst"])


@pytest.fixture(scope="module")
def wide_market():
    """Large enough for each half of the band to have its own similar shares."""
    frames, fund = made_up_market(n=170, first="2017-06-01", last="2022-12-30", seed=12)
    shares = [R.bars_of(t, "asx", f, t, "Materials") for t, f in frames.items()]
    return shares, R.bars_of("STW.AX", "asx", fund), R.sessions_of(shares)


def test_the_lower_bar_is_the_mornings_trades_sorted_into_two_piles(wide_market):
    shares, fund, sessions = wide_market
    _found, _counts, _m, before = _sat(shares, fund, sessions, "small")
    found, counts, m, trades = _sat(shares, fund, sessions, "bands")
    piles = [t for t in trades if t["row"] in ("low", "high")]
    assert {t["who"] for t in piles} == {"specs", "strongest"} and not any(t["who"] == "ignition" for t in trades)
    assert sorted(map(_bare, piles)) == sorted(_bare(t) for t in before if (t["who"], t["row"]) in (
        ("specs", "judged"), ("strongest", "judged"))), "no trade more, none less, none changed"
    assert {t["row"] for t in piles if t["who"] == "specs"} == {"low", "high"}
    assert {t["row"] for t in piles if t["who"] == "strongest"} == {"low", "high"}
    # each trade lies in the half its share's turnover was in at the close of its signal ...
    (least, most), split = config.LENS_TRIAL_SMALL_DOLLARS, config.LENS_TRIAL_SMALL_SPLIT
    number = {t: j for j, t in enumerate(m.tickers)}
    for t in piles + [t for t in trades if t["row"] == "over_split"]:
        dollars = m.dollars[np.searchsorted(m.sessions, t["sig"]), number[t["sym"]]]
        low, high = {"low": (least, split), "high": (split, most), "over_split": (split, np.inf)}[t["row"]]
        assert low <= dollars < high, t
    # ... and its similar shares come from that half alone
    groups, judged = lt.groups_of("bands")
    exam = S.prepare({"asx": m}, trades, groups=groups, n_judged=judged)
    sheet = exam.sheets["asx"]
    rows = list(m.could_buy)
    marked = Counter((t["who"], t["row"]) for t in sheet.trades)
    assert all(marked[line] >= 5 for line in groups), marked
    for i in range(0, len(sheet.trades), 5):
        row, d = rows[sheet.rows[i]], int(sheet.d[i])
        assert row == sheet.trades[i]["row"]
        alike = sheet.alike.names[i, : sheet.alike.n[i]]
        assert m.could_buy[row][d, alike].all() and sheet.own[i] not in alike
    # four judged lines, one bar over the four, and the printed row beside them
    answer = S.mark(exam)
    judged_lines = [(c["who"], c["row"]) for c in answer["cells"] if c["place"] == "asx"]
    assert judged_lines == [("specs", "low"), ("specs", "high"), ("strongest", "low"), ("strongest", "high")]
    assert {c["bar"] for c in answer["cells"]} == {answer["bar"]} and answer["bar"] >= config.LENS_TRIAL_MIN_ERRORS
    assert [(c["who"], c["row"]) for c in answer["printed"] if c["place"] == "asx"] == [("specs", "over_split")]
    assert all("same_past_year" not in c["checks"] for c in answer["cells"] if c["who"] == "strongest")
    # the counts: the cards of the band in their halves, the others outside it, and every one by year
    specs = counts["specs"]
    assert specs["low"]["trades"] + specs["high"]["trades"] == sum(1 for t in piles if t["who"] == "specs")
    assert specs["outside"]["trades"] == 0 and set(specs["outside"]) <= {"signals", "trades", "not_buyable", "not_a_session"}
    by_year = counts[R.BY_YEAR]["specs"]
    for row in ("low", "high", "outside", "over_split"):
        assert sum(y["signals"] for y in by_year.get(row, {}).values()) == specs[row]["signals"]
        assert sum(y["trades"] for y in by_year.get(row, {}).values()) == specs[row]["trades"]
    # a blind run has a line for each half, and says which
    run = S.blind_run(exam, 1)
    assert [(c["who"], c["row"]) for c in run["cells"] if c["place"] == "asx"] == judged_lines
    leans = S.blind_verdict([run])["leans"]
    assert {(x["who"], x["row"], x["place"]) for x in leans} <= {(who, row, p) for who, row in judged_lines
                                                                 for p in ("both", "asx")}
    assert len(found) == len(trades) - sum(1 for t in piles if t["who"] == "strongest")


# -- back from the halt, on hand-made bars ------------------------------------

DAYS = pd.bdate_range("2018-01-01", periods=420)
SESSIONS = DAYS.to_numpy().astype("datetime64[D]").astype(np.int64)
AT = 360                                        # the first session without a trade: well inside 2019


def _halted(length: int = 2, back: float = 1.09, kind: str = "flat", missed: int | None = None,
            ticker: str = "H.AX") -> R.Bars:
    """A 10 cent share that trades A$100,000 every session, stops for ``length`` sessions from AT and comes back at
    ``back`` times its last close. ``kind``: the sessions inside are flat bars with no volume ("flat"), no bars at
    all ("missing"), or bars with no volume and a range ("range"). ``missed`` = one more session without a trade,
    that many sessions before the halt."""
    n = len(DAYS)
    c = np.full(n, 0.10)
    c[AT + length:] = 0.10 * back
    o, h, low, v = c.copy(), c * 1.01, c * 0.99, np.full(n, 1e6)
    inside = np.zeros(n, dtype=bool)
    inside[AT: AT + length] = True
    if missed is not None:
        inside[AT - missed] = True
    v[inside] = 0.0
    h[inside], low[inside] = (c[inside] * 1.01, c[inside] * 0.99) if kind == "range" else (c[inside], c[inside])
    if missed is not None:
        h[AT - missed] = low[AT - missed] = c[AT - missed]
    o[AT + length], v[AT + length] = 0.10 * (1 + (back - 1) / 2), 2e6
    keep = ~inside if kind == "missing" else np.ones(n, dtype=bool)
    return R.Bars(ticker, "asx", "", "", SESSIONS[keep], o[keep], h[keep], low[keep], c[keep], v[keep])


def _signals(b: R.Bars, sessions: np.ndarray = SESSIONS) -> dict:
    """{row: [the day of each signal]}."""
    out: dict = {}
    for s in R.halt_signals(b, R._frame(b), sessions):
        assert (s.stop, s.targets, s.hold, s.over) == (None, (), config.INSIDER_TRIAL_HOLD, None), "no stop, no target"
        out.setdefault(s.row, []).append(int(b.day[s.i]))
    return out


def test_a_clean_halt_that_comes_back_up_is_a_signal_on_the_day_it_trades_again():
    for length in range(config.LENS_TRIAL_SMALL_HALT_MIN, config.LENS_TRIAL_SMALL_HALT_MAX + 1):
        for kind in ("flat", "missing"):                    # no volume, or no bar at all: both are days without a trade
            back = int(SESSIONS[AT + length])
            assert _signals(_halted(length, kind=kind)) == {"judged": [back], "any_turnover": [back]}, (length, kind)
    assert (config.LENS_TRIAL_SMALL_HALT_MIN, config.LENS_TRIAL_SMALL_HALT_MAX) == (2, 5)


@pytest.mark.parametrize("what, share, rows", [
    ("one session is a gap, not a halt: printed only", lambda: _halted(1), {"one_session"}),
    ("one session, back down: nothing at all", lambda: _halted(1, back=0.95), set()),
    ("six sessions is a rebuild of the company", lambda: _halted(6), set()),
    ("six sessions with no bars", lambda: _halted(6, kind="missing"), set()),
    ("a bar with no volume and a range is a hole in the data", lambda: _halted(2, kind="range"), set()),
    ("one such bar among flat ones", lambda: dataclass_with(_halted(3), "h", AT + 1, 0.102), set()),
    ("it came back down: the control, printed only", lambda: _halted(2, back=0.93), {"down"}),
    ("it came back flat: the control too", lambda: _halted(3, back=1.0), {"down"}),
    ("it missed a session in the 20 before", lambda: _halted(2, missed=5), set()),
    ("it missed the 20th session before", lambda: _halted(2, missed=20), set()),
    ("back at more than 4 times its last close: a wrong price", lambda: _halted(2, back=4.2), set()),
    ("back at under a quarter of it: a wrong price too", lambda: _halted(2, back=0.2), set()),
])
def test_what_is_not_a_judged_signal(what, share, rows):
    found = _signals(share())
    assert set(found) == rows, what
    assert "judged" not in found and "any_turnover" not in found, what


def dataclass_with(b: R.Bars, field: str, i: int, value: float) -> R.Bars:
    x = getattr(b, field).copy()
    x[i] = value
    return R.Bars(**{**b.__dict__, field: x})


def test_the_twenty_sessions_before_and_the_edges_of_the_halt():
    # the 21st session before the halt may be missed: only the 20 that end with the last trade count
    back = int(SESSIONS[AT + 2])
    assert _signals(_halted(2, missed=21)) == {"judged": [back], "any_turnover": [back]}
    # exactly 4 times is not more than 4 times
    assert set(_signals(_halted(2, back=4.0))) == {"judged", "any_turnover"}
    # a session is the MARKET's: a day the market was shut inside the halt is no day without a trade ...
    shut = np.delete(SESSIONS, AT + 1)
    b = _halted(3)                                          # three flat bars, one of them on a day the market was shut
    assert _signals(b, shut) == {"judged": [int(SESSIONS[AT + 3])], "any_turnover": [int(SESSIONS[AT + 3])]}
    assert _signals(_halted(6), shut) == _signals(_halted(6, kind="missing"), shut) != {}, "5 sessions and a shut day"
    assert _signals(_halted(7), shut) == {}, "6 sessions and a shut day"
    # ... but a bar on a shut day inside the halt must be flat like the others
    assert _signals(dataclass_with(_halted(3), "h", AT + 1, 0.102), shut) == {}
    # ... and a share that has not come back yet has no halt at all: nothing after the last bar is read
    assert _signals(_cut(_halted(2), int(SESSIONS[AT + 1]))) == {}
    # a share younger than 20 sessions before its halt has not shown that halts are unusual for it
    young = _halted(2)
    first = AT - config.LENS_TRIAL_SMALL_HALT_CLEAN          # its first bar: the 20th session before the halt
    assert set(_signals(R.Bars(**{k: (v[first:] if isinstance(v, np.ndarray) else v) for k, v in young.__dict__.items()})))
    assert not _signals(R.Bars(**{k: (v[first + 1:] if isinstance(v, np.ndarray) else v)
                                  for k, v in young.__dict__.items()}))


def _cut(b: R.Bars, last_day: int) -> R.Bars:
    """The share as it stood at the close of ``last_day``: every later price gone."""
    keep = b.day <= last_day
    return R.Bars(**{k: (v[keep] if isinstance(v, np.ndarray) else v) for k, v in b.__dict__.items()})


def test_the_trade_is_bought_at_the_next_open_held_21_of_its_prices_and_has_no_stop():
    b = _halted(2)
    trades, counts = R.trades_of(b, SESSIONS, exam="halt")
    i = int(np.searchsorted(b.day, SESSIONS[AT + 2]))       # the signal: the day it trades again
    hold = config.INSIDER_TRIAL_HOLD
    assert hold == 21
    want = {"mk": "asx", "sym": "H.AX", "sig": int(b.day[i]), "day": int(b.day[i + 1]), "px": float(b.o[i + 1]),
            "stop": None, "legs": [[int(b.day[i + 1 + hold]), "open", float(b.o[i + 1 + hold]), 1.0, "rule"]],
            "worst": [float(b.o[i + 1 + hold])]}
    # the judged row, the same rule at any turnover, and the judged row again without the Specs days (a 10 cent
    # share that only doubled its volume is no Specs card)
    assert {t["row"]: {k: v for k, v in t.items() if k not in ("who", "row")} for t in trades} == dict.fromkeys(
        ("judged", "any_turnover", "no_specs"), want)
    assert {t["who"] for t in trades} == {"halt"}
    assert counts["halt"]["judged"] == counts["halt"]["no_specs"] == {"signals": 1, "trades": 1}
    assert counts["halt"]["down"] == counts["halt"]["one_session"] == {"signals": 0, "trades": 0}
    year = str(np.datetime64(int(b.day[i + 1]), "D").astype("datetime64[Y]"))
    assert counts[R.BY_YEAR] == {"halt": {row: {year: {"signals": 1, "trades": 1}}
                                          for row in ("judged", "any_turnover", "no_specs")}}
    # a day it does not trade inside the hold is still one of its daily prices, and nothing is sold on it
    quiet = dataclass_with(b, "v", i + 1 + hold, 0.0)
    (leg,) = next(t for t in R.trades_of(quiet, SESSIONS, exam="halt")[0] if t["row"] == "judged")["legs"]
    assert leg[:2] == [int(b.day[i + 2 + hold]), "open"], "the first open it trades after 21 of its daily prices"
    # one open trade a share: a second halt inside the hold gives a signal and no trade
    # (it has no bars on the second halt's two sessions, so the day it comes back is only the 20th price held)
    clean = config.LENS_TRIAL_SMALL_HALT_CLEAN
    again = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in b.__dict__.items()}
    for field, times in (("o", 1.0), ("h", 1.01), ("l", 0.99), ("c", 1.0)):
        again[field][i + clean + 2:] = 0.115 * times
    gone = np.ones(len(b.day), dtype=bool)
    gone[[i + clean, i + clean + 1]] = False
    again = R.Bars(**{k: (v[gone] if isinstance(v, np.ndarray) else v) for k, v in again.items()})
    trades, counts = R.trades_of(again, SESSIONS, exam="halt")
    assert counts["halt"]["judged"] == {"signals": 2, "trades": 1, "trade_open": 1}
    assert [t["sig"] for t in trades if t["row"] == "judged"] == [int(b.day[i])]
    # where it is bought: in the band for the judged row, over its floor for the printed one
    big = R.Bars(**{**b.__dict__, "v": b.v * 5})            # A$500,000 a day: too large for the band
    rows = {t["row"] for t in R.trades_of(big, SESSIONS, exam="halt")[0]}
    assert rows == {"any_turnover"}
    # no trade when it does not trade the next session, and none at a wrong open
    for field, value, why in (("v", 0.0, "no_trade_next_session"), ("o", 0.6, "wrong_price")):
        _, counts = R.trades_of(dataclass_with(b, field, i + 1, value), SESSIONS, exam="halt")
        assert counts["halt"]["judged"] == {"signals": 1, "trades": 0, why: 1}, why
    # the control and the one-session gap are bought the same way, each in its own row
    assert {t["row"] for t in R.trades_of(_halted(2, back=0.93), SESSIONS, exam="halt")[0]} == {"down"}
    assert {t["row"] for t in R.trades_of(_halted(1), SESSIONS, exam="halt")[0]} == {"one_session"}
    # a signal whose buy would fall before the first day a buy counts is not there at all
    early = R.Bars(**{k: (v[:] if isinstance(v, np.ndarray) else v) for k, v in b.__dict__.items()})
    early.day = early.day - 300                             # the same share, 300 days sooner: all of it before 2019
    assert R.trades_of(early, SESSIONS - 300, exam="halt")[0] == []


def test_the_specs_days_leave_the_row_that_stands_apart_from_specs(monkeypatch):
    b = _halted(2)
    i = int(np.searchsorted(b.day, SESSIONS[AT + 2]))
    monkeypatch.setattr(R, "specs_days", lambda bars, frame: {i})
    trades, counts = R.trades_of(b, SESSIONS, exam="halt")
    assert {t["row"] for t in trades} == {"judged", "any_turnover"}
    assert counts["halt"]["no_specs"] == {"signals": 0, "trades": 0}
    monkeypatch.setattr(R, "specs_days", lambda bars, frame: {i - 1, i + 1})      # another day is another day
    assert {t["row"] for t in R.trades_of(b, SESSIONS, exam="halt")[0]} == {"judged", "any_turnover", "no_specs"}


def test_specs_days_are_every_day_the_page_shows_an_a_not_only_the_first_of_a_run():
    from tests.test_small_trial import _penny
    days = firsts = 0
    for seed in range(8):
        b = R.bars_of("PNY.AX", "asx", _penny(seed))
        frame = R._frame(b)
        first = {s.i for s in R.specs_signals(b, frame) if s.row == "judged"}
        every = R.specs_days(b, frame)
        assert first <= every
        days, firsts = days + len(every), firsts + len(first)
    assert days > firsts > 0, "the made-up shares must give the screen a run of more than one day"


def _halting_market(n: int = 14, first: str = "2017-06-01", last: str = "2021-12-31", seed: int = 3) -> list:
    """Shares that stop trading now and then for 1 to 7 sessions, as flat bars or as no bars, and come back."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(first, last)
    k, out = len(days), []
    for j in range(n):
        r, v = rng.normal(0, 0.03, k), rng.lognormal(0, 0.4, k)
        still, gone = np.zeros(k, dtype=bool), np.zeros(k, dtype=bool)
        for at in np.sort(rng.choice(np.arange(60, k - 40), size=14, replace=False)):
            length = int(rng.integers(1, 8))
            if still[at - 24: at + length + 2].any():
                continue
            still[at: at + length] = True
            gone[at: at + length] = rng.random() < 0.3
            r[at: at + length], v[at: at + length] = 0.0, 0.0
            r[at + length], v[at + length] = rng.choice([-1, 1]) * rng.uniform(0.02, 0.2), v[at + length] * 4
        c = 0.1 * np.exp(np.cumsum(r) - np.cumsum(r) * 0.0)
        o = np.r_[c[0], c[:-1]]
        h, low = np.where(still, c, np.maximum(o, c) * 1.01), np.where(still, c, np.minimum(o, c) * 0.99)
        frame = pd.DataFrame({"Open": np.where(still, c, o), "High": h, "Low": low, "Close": c,
                              "Volume": v * 120_000 / c}, index=days)
        out.append(R.bars_of(f"H{j:02d}.AX", "asx", frame[~gone]))
    return out


def test_a_halt_signal_reads_nothing_after_its_own_day():
    """Cut every price of every share after a signal day and that day's signals are what they were: the same
    shares, the same rows, and the same answer to "could it be bought". Nothing was read off the future."""
    shares = _halting_market()
    sessions = R.sessions_of(shares)
    can = R.can_buy_of("asx", "halt")
    whole = {(b.ticker, s.row, int(b.day[s.i]), bool(can[s.row](b)[s.i]))
             for b in shares for s in R.halt_signals(b, R._frame(b), sessions)}
    days = sorted({day for _, _, day, _ in whole})
    assert len(whole) > 60 and {row for _, row, _, _ in whole} == {"judged", "any_turnover", "down", "one_session"}
    for day in days[:: max(1, len(days) // 40)]:
        then = [_cut(b, day) for b in shares]
        known = R.sessions_of([b for b in then if len(b.day)])          # the market's sessions as they stood that day
        assert np.array_equal(known, sessions[sessions <= day])
        seen = {(b.ticker, s.row, int(b.day[s.i]), bool(can[s.row](b)[s.i]))
                for b in then if len(b.day) for s in R.halt_signals(b, R._frame(b), known)}
        assert seen == {x for x in whole if x[2] <= day}, np.datetime64(day, "D")
        # and with the WHOLE market's later sessions handed in beside the cut share, still nothing changes
        assert {(b.ticker, s.row, int(b.day[s.i])) for b in then if len(b.day)
                for s in R.halt_signals(b, R._frame(b), sessions)} == {x[:3] for x in whole if x[2] <= day}


# -- the years before 2019 ----------------------------------------------------

def test_the_cut_leaves_2008_to_2018_and_nothing_else():
    days = pd.bdate_range("2006-01-02", "2020-12-31").to_numpy().astype("datetime64[D]").astype(np.int64)
    whole = R.Bars("A.AX", "asx", "A", "Materials", days, *(np.arange(len(days), dtype=float) + 1,) * 5)
    late_listed = R.Bars("B.AX", "asx", "B", "", days[days > lt._day("2019-03-01")], *(np.ones((days > lt._day("2019-03-01")).sum()),) * 5)
    (kept,) = lt.cut([whole, late_listed], EARLY)
    assert (kept.ticker, kept.name, kept.sector) == ("A.AX", "A", "Materials")
    assert (lt._date(kept.day[0]), lt._date(kept.day[-1])) == ("2008-01-01", "2018-12-31"), "both days are kept"
    for field in ("o", "h", "l", "c", "v"):
        assert np.array_equal(getattr(kept, field), getattr(whole, field)[(days >= kept.day[0]) & (days <= kept.day[-1])])
    # the morning's years on prices that end inside them: every share is handed on as it came, the very object
    same = lt.cut([whole, late_listed], LATE)
    assert len(same) == 2 and same[0] is whole and same[1] is late_listed
    (as_it_came,) = lt.cut([whole], None)
    assert as_it_came is whole and lt.cut([], EARLY) == []


def test_the_mornings_years_end_with_2026_whatever_the_download_reaches():
    """The law gives the later exams "2019 to 2026" and 96 months. A download made in January 2027 reaches further:
    every price after 31 December 2026 is cut off, for the shares and for the fund, and nothing before it."""
    days = pd.bdate_range("2017-01-02", "2027-01-12").to_numpy().astype("datetime64[D]").astype(np.int64)
    whole = R.Bars("A.AX", "asx", "A", "Materials", days, *(np.arange(len(days), dtype=float) + 1,) * 5)
    for word in ("small", "bands", "halt"):
        (kept,) = lt.cut([whole], lt.window_of(word))
        assert (lt._date(kept.day[0]), lt._date(kept.day[-1])) == ("2017-01-02", "2026-12-31"), word
        assert np.array_equal(kept.c, whole.c[days <= lt._day("2026-12-31")])
    listed_in_2027 = R.Bars("N.AX", "asx", "N", "", days[days > lt._day("2026-12-31")], *(np.ones(8),) * 5)
    assert lt.cut([listed_in_2027], LATE) == [], "a share with no bar inside the years is left out"
    assert lt.window_of("four") is None and lt.cut([whole], lt.window_of("four"))[0] is whole, "23 December's is as it was"


@pytest.mark.parametrize("word", ["halt", "small"])
def test_a_run_whose_download_reaches_2027_marks_the_same_96_months(word, monkeypatch, in_force, tmp_path):
    """plan -> two pieces -> the pooled report on made-up prices that run to 12 January 2027: no piece holds a bar
    of 2027, the months are January 2019 to December 2026, and the report says what was cut. The same market
    ending on 24 December 2026, as the morning's did, says nothing of it."""
    said = {}
    for last in ("2027-01-12", "2026-12-24"):
        _world(monkeypatch, _halting_frames("2016-12-28", last, n=40, seed=8), [])
        # the stand-in's "10y" is the last ten years of what it has, as the vendor's is
        monkeypatch.setattr(config, "LENS_TRIAL_BLIND_RUNS", 2)
        in_force(word)
        doc, at = lt.make_list(2, word), tmp_path / f"{word}-{last}"
        for k in (1, 2):
            got = lt.run_piece(doc, k)
            assert all(lt._date(b.day[-1]) <= "2026-12-31" for b in got["shares"] + got["funds"])
            assert all(leg[0] <= lt._day("2026-12-31") for t in got["trades"] for leg in t["legs"])
            assert ("cut_after" in got["head"]["markets"]["asx"]) == (last > "2027"), "said only when it happened"
            assert "in_window" not in got["head"]["markets"]["asx"], "that is the old years' own count"
            lt.save_piece(at, got)
        rep = lt.pooled_report(doc, at)
        months = rep["answer"]["months"]
        assert (months[0], len(months)) == ("2019-01", 96), last
        assert months[-1] == "2026-12" and rep["answer"]["late_from"] == 48
        assert rep["run"]["markets"]["asx"].get("cut_after") == (40 if last > "2027" else None)
        assert rep["run"]["markets"]["asx"]["last"] == ("2026-12-31" if last > "2027" else "2026-12-24")
        said[last] = "\n".join(lt.report_lines(rep))
    cut = ("- ASX: the exam's years end on 2026-12-31 (2019 to 2026, 96 months). The download reached past them for 40 "
           "names, and every price after 2026-12-31 was cut off before anything was looked for")
    assert cut in said["2027-01-12"] and "The download reached past them" not in said["2026-12-24"]
    title = "# The small end of the ASX\n" if word == "small" else "# Back from the halt, small ASX shares, buys 2019-01-01 to 2026-12-31\n"
    assert all(text.startswith(title) for text in said.values())


def _world(monkeypatch, frames: dict, asked: list) -> None:
    """Stand-ins for the list and the download: ``frames`` is all there is, and "10y" gets its last ten years."""
    from scanner import universe
    names = [{"symbol": t[:-3], "yf": t, "name": t, "sector": "Materials"} for t in frames if t != "STW.AX"]

    def download(mk, uni, period):
        asked.append(period)
        cut = (lambda f: f) if period == "max" else (lambda f: f[f.index >= f.index[-1] - pd.DateOffset(years=10)])
        return {u["yf"]: cut(frames[u["yf"]]) for u in uni if u["yf"] in frames}, {"mode": "stub"}

    monkeypatch.setattr(lt.vb, "fetch_market_frames", download)
    monkeypatch.setattr(lt.vp, "market_names", lambda mk, limit: (copy.deepcopy(names), {"product_rule": {}}))
    monkeypatch.setattr(lt.rp, "code_commit", lambda: "abc1234")
    monkeypatch.setattr(universe, "_CACHE_MIN", {})


def _halting_frames(first: str, last: str, n: int = 44, seed: int = 8) -> dict:
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(first, last)
    k, frames = len(days), {}
    for j in range(n):
        r, v = rng.normal(0, 0.03, k), rng.lognormal(0, 0.4, k)
        still = np.zeros(k, dtype=bool)
        for at in np.sort(rng.choice(np.arange(300, k - 40), size=22, replace=False)):
            length = int(rng.integers(1, 7))
            if still[at - 24: at + length + 2].any():
                continue
            still[at: at + length] = True
            r[at: at + length], v[at: at + length] = 0.0, 0.0
            r[at + length], v[at + length] = rng.choice([-1, 1, 1]) * rng.uniform(0.02, 0.2), v[at + length] * 3
        x, level = np.empty(k), 0.0
        for i in range(k):
            level = level if still[i] else 0.99 * level + r[i]
            x[i] = level
        c = 0.1 * np.exp(x)
        o = np.where(still, c, np.r_[c[0], c[:-1]])
        frames[f"H{j:02d}.AX"] = pd.DataFrame(
            {"Open": o, "High": np.where(still, c, np.maximum(o, c) * 1.01), "Low": np.where(still, c, np.minimum(o, c) * 0.99),
             "Close": c, "Volume": v * 120_000 / c}, index=days)
    f = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, k)))
    frames["STW.AX"] = pd.DataFrame({"Open": f, "High": f * 1.005, "Low": f * 0.995, "Close": f, "Volume": 1e6}, index=days)
    return frames


def test_halt_early_end_to_end_the_world_ends_in_2018_and_the_report_says_what_ran(monkeypatch, in_force, tmp_path, capsys):
    """plan -> two pieces -> the pooled report, on a made-up market that runs from 2007 to 2020. The download is
    asked for everything and hands back 2019 and 2020 as well: none of it may reach a piece."""
    asked: list = []
    _world(monkeypatch, _halting_frames("2007-01-01", "2020-06-30"), asked)
    monkeypatch.setattr(config, "LENS_TRIAL_BLIND_RUNS", 6)
    in_force("halt-early")
    doc = lt.make_list(2, "halt-early")
    assert (doc["exam"], doc["period"]) == ("halt-early", "max")
    for k in (1, 2):
        got = lt.run_piece(doc, k)
        assert got["head"]["exam"] == "halt-early" and got["head"]["markets"]["asx"]["priced"] == 22
        for b in got["shares"] + got["funds"]:
            assert (lt._date(b.day[0]), lt._date(b.day[-1])) == ("2008-01-01", "2018-12-31"), b.ticker
        assert got["trades"] and all(lt._day("2011-01-01") <= t["day"] <= lt._day("2018-12-31") for t in got["trades"])
        assert all(leg[0] <= lt._day("2018-12-31") for t in got["trades"] for leg in t["legs"])
        lt.save_piece(tmp_path, got)
    assert set(asked) == {"max"}
    rep = lt.pooled_report(doc, tmp_path)
    run, answer = rep["run"], rep["answer"]
    assert run["exam"] == "halt-early" and run["window"] == EARLY
    assert answer["months"][0] == "2011-01" and answer["months"][-1] == "2018-12" and len(answer["months"]) == 96
    assert answer["late_from"] == 48
    assert [(c["who"], c["row"], c["place"]) for c in answer["cells"]] == [("halt", "judged", "asx")]
    assert [c["row"] for c in answer["printed"]] == ["down", "one_session", "any_turnover", "no_specs"]
    (cell,) = answer["cells"]
    assert cell["trades"] > 30 and cell["verdict"] in ("PASS", "NOT SHOWN", "TOO FEW")
    assert "same_past_year" in cell["checks"], "all six conditions: it is no plain rule"
    assert list(run["names_by_year"]["asx"]) == [str(y) for y in range(2008, 2019)]
    assert set(run["names_by_year"]["asx"].values()) == {44}
    by_year = run["signals_by_year"]["asx"]["halt"]
    assert set(by_year) == {"judged", "down", "one_session", "any_turnover", "no_specs"}
    assert set(by_year["judged"]) <= {str(y) for y in range(2011, 2019)}
    counts = rep["refused"]["asx"]["halt"]["judged"]
    assert (sum(y["signals"] for y in by_year["judged"].values()), sum(y["trades"] for y in by_year["judged"].values())) == (
        counts["signals"], counts["trades"])
    assert run["price_step"]["buys"] == counts["trades"]
    assert "asx: names with a bar in each calendar year: 2008 44" in capsys.readouterr().out
    text = "\n".join(lt.report_lines(rep))
    assert text.isascii()
    assert text.startswith("# Back from the halt, small ASX shares, buys 2011-01-01 to 2018-12-31\n")
    for said in ("the kick word was halt-early", "A$50,000 to under A$250,000 a day", "2 to 5 market sessions in a row",
                 "after 21 of its daily prices held", "Buys from 2011-01-01 to 2018-12-31; early years up to the end of "
                 "2014, late years from 2015.", "Every price after 2018-12-31 was cut off before anything was looked for, "
                 "and every price before 2008-01-01 too", "ASX names with at least one daily price in each calendar year: "
                 "2008 44, 2009 44", "- buys from 2011-01-01; early years up to the end of 2014, late years from 2015",
                 "## How to read this one: the rules written first", "## Signals and trades by year",
                 "*early* is the sum of the months before 2015-01", "One price step at the rule's"):
        assert said in text, said
    for rule in lt.READING_RULES["halt"]:
        assert f"- {rule}" in text
    # the monthly tables: one column for the one judged line, 96 months each
    tables = text.split("## Every month, to redo the marking")[1]
    assert tables.count("| month | Back from the halt ASX |") == 3
    assert len(re.findall(r"^\| 20\d\d-\d\d \| -?\d+\.\d{6} \|$", tables, re.M)) == 3 * 96
    for name in ("Halt, back down or flat", "One session without a trade, back up",
                 "Back from the halt, A$50,000 a day or more", "Back from the halt, without the Specs days"):
        assert f"| {name} | ASX |" in text, name
    # a piece of another exam is not this run's piece
    other = lt.load_piece(tmp_path, 2)
    other["head"]["exam"] = "halt"
    assert "sat the exam 'halt', not 'halt-early'" in lt._faults(doc, 2, other)


def test_history_that_does_not_reach_back_stops_the_run(monkeypatch, in_force):
    """250 sessions before 2011, for the fund and for the list, or the run says so and stops."""
    asked: list = []
    frames = _halting_frames("2010-06-01", "2019-06-28", n=4)
    _world(monkeypatch, frames, asked)
    in_force("early")
    with pytest.raises(lt.Refused) as e:
        lt.fund_bars("max", [("asx", "STW.AX")], EARLY)
    (said,) = e.value.problems
    assert "has only 154 daily prices before the first buy day 2011-01-01" in said and "needs 250" in said
    assert "not moved to later dates" in said
    # the morning's years ask no such thing of the fund, and the 23 December call is as it was
    assert len(lt.fund_bars("10y", [("asx", "STW.AX")], LATE)) == len(lt.fund_bars("10y", [("asx", "STW.AX")])) == 1
    shares = lt.cut([R.bars_of(t, "asx", f) for t, f in frames.items() if t != "STW.AX"], EARLY)
    long_fund = lt.cut([R.bars_of("STW.AX", "asx", _halting_frames("2008-01-01", "2019-06-28", n=1)["STW.AX"])], EARLY)[0]
    got = {"sessions": {"asx": R.sessions_of(shares)}, "funds": {"asx": long_fund}}
    with pytest.raises(lt.Refused) as e:
        lt.reaches_back({"exam": "early"}, got)
    (said,) = e.value.problems
    assert "the list has only 154 sessions of prices before the first buy day 2011-01-01" in said
    # prices that stop before the month the years end in are a download cut short
    short = {"sessions": {"asx": R.sessions_of(_halting_market(first="2008-01-01", last="2018-10-31", n=3))},
             "funds": {"asx": long_fund}}
    with pytest.raises(lt.Refused, match="before the month the exam's years end in"):
        lt.reaches_back({"exam": "bands-early"}, short)
    whole = {"sessions": {"asx": long_fund.day}, "funds": {"asx": long_fund}}
    assert lt.reaches_back({"exam": "halt-early"}, whole) is None
    assert lt.reaches_back({"exam": "small"}, got) is None and lt.reaches_back({}, got) is None, "only the old years ask"


# -- the report says which exam -----------------------------------------------

@pytest.mark.parametrize("word", WORDS[1:])
def test_the_title_and_the_opening_say_which_exam_which_years_and_which_bands(word):
    window = dict(lt.window_of(word))
    run = {"exam": word, "window": window, "names_by_year": {"asx": {"2008": 3, "2009": 1204}},
           "price_step": {"buys": 12, "quarter": 0.011, "half": 0.019, "three_quarters": 0.03},
           "price_steps": {"low": {"buys": 5, "quarter": 0.02, "half": 0.03, "three_quarters": 0.04}, "high": {"buys": 0}}}
    title, said = lt._title(run), " ".join(lt._which_exam(run))
    assert (title + said).isascii() and title.startswith("# ")
    early = word.endswith("early")
    years = "buys 2011-01-01 to 2018-12-31" if early else "buys 2019-01-01 to 2026-12-31"
    assert title.endswith(years) and f"the kick word was {word})" in said
    # either set of years has a last day of prices; only the years gone by are cut at the front as well
    assert ("Every price after 2018-12-31 was cut off before anything was looked for, and every price before "
            "2008-01-01 too:" in said) == early
    assert ("Every price after 2026-12-31 was cut off before anything was looked for: a trade still open at the end "
            "counts at its last price" in said) == (not early)
    assert "A$50,000" in said and "A$250,000" in said and "ASX names with at least one daily price in each calendar year: " \
        "2008 3, 2009 1,204." in said
    kind = lt.kind_of(word)
    assert ("cut in two at A$100,000 a day" in title) == (kind == "bands")
    assert ("Back from the halt" in title) == (kind == "halt")
    if kind == "bands":
        assert "A$50,000 to under A$100,000 a day" in said and "A$100,000 to under A$250,000" in said
        assert "four judged lines" in said and "No Ignition" in said and "A$100,000 a day or more" in said
        assert "Specs, A$50,000 to under A$100,000 line's 5 judged buys" in said and "0 judged buys" not in said
    if kind == "halt":
        assert "No stop and no target" in said and "One price step at the rule's 12 judged buys was 1.9%" in said
    if kind == "small":
        assert "Ignition's triggers and the plain rule" in said and "One price step at Specs' 12 judged buys" in said
    # the morning's two titles are the morning's
    assert lt._title({"exam": "small"}) == "# The small end of the ASX" and lt._title({}) == "# The four-way test"


def test_the_monthly_tables_have_a_column_for_each_judged_line():
    months = ["2019-01", "2019-02", "2019-03"]
    for word in ("bands", "halt", "early"):
        groups, judged = lt.groups_of(word)
        cells = [{"who": who, "row": row, "place": "asx",
                  "months": {k: [0.25 * g, -1.5, 2.0] for k in ("lead", "fund", "scaled")}}
                 for g, (who, row) in enumerate(groups[:judged])]
        rep = {"run": {"exam": word, "window": dict(lt.window_of(word))},
               "answer": {"months": months, "late_from": 2, "cells": cells}}
        lines = lt._every_month(rep)
        heads = [line for line in lines if line.startswith("| month |")]
        names = [lt._name(c) for c in cells]
        assert len(set(names)) == judged == len(cells), "every judged line has a name of its own"
        assert heads == ["| month | " + " | ".join(f"{name} ASX" for name in names) + " |"] * 3
        assert sum(line.startswith("| 2019-") for line in lines) == 3 * len(months)
        assert all(line.count("|") == judged + 2 for line in lines if line.startswith("| 2019-"))
    assert [lt._name({"who": who, "row": row}) for who, row in lt.groups_of("bands")[0]] == [
        "Specs, A$50,000 to under A$100,000", "Specs, A$100,000 to under A$250,000",
        "Plain rule, A$50,000 to under A$100,000", "Plain rule, A$100,000 to under A$250,000",
        "Specs, A$100,000 a day or more"]
    # the names of 23 December and of the morning have not moved
    assert [lt._name({"who": who, "row": row}) for who, row in lt.groups_of("small")[0]] == [
        "Specs", "Ignition", "Plain rule", "Specs, B cards", "Specs, any turnover"]
    assert lt._name({"who": "ignition", "row": "own_floors"}) == "Ignition, its own floors"
