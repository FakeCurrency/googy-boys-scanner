"""The one word beside a ticker (owner, 2027-01-01: "We need each ticker to state
which SECTOR it belongs to") -- what it may say, how a new listing gets one, and
THE FENCE: the bot, its 6-per-sector limit and the sector map it counts on never
see a label, and a label never costs a scan.

Nothing here reads public/data (a scan rewrites it) and nothing reaches Yahoo.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys
import types

import pytest
import yaml

from scanner import config, sector_labels as sl
from tests.test_push_paths import World, needs_shell

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "scanner" / "sector_labels.py").read_text(encoding="utf-8")
SCAN = yaml.safe_load((ROOT / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8"))
DAY = dt.date(2027, 1, 4)


# ── the words, and the table as it is committed ──────────────────────────────

def test_every_word_a_rule_can_give_is_on_the_list():
    words = config.SECTOR_LABELS
    assert len(set(words)) == len(words) and all(w == w.upper() and w.isascii() and len(w) <= 16 for w in words)
    given = (set(config.SECTOR_LABEL_GROUPS.values()) | set(config.SECTOR_LABEL_INDUSTRIES.values())
             | {w for w, _ in config.SECTOR_LABEL_WORDS}) - {""}
    assert given <= set(words), given - set(words)
    for _, pat in config.SECTOR_LABEL_WORDS:
        re.compile(pat)
    for table in (config.SECTOR_LABEL_GROUPS, config.SECTOR_LABEL_INDUSTRIES):
        assert all(k == k.lower() for k in table)
    assert not [k for k in config.SECTOR_LABEL_INDUSTRIES if " - " in k or "—" in k], "Yahoo writes both dashes"


def test_every_group_the_bot_knows_has_its_word_here_too():
    """Two tables, different answers: the cap's sector and the reader's word. Not the
    other way round: a group only the words need is never a reason to touch the bot's."""
    assert set(config.VIVEK_BOT_SECTOR_GICS) <= set(config.SECTOR_LABEL_GROUPS)


def test_every_word_has_the_exchange_sector_it_belongs_under():
    """Best buys files a name with no sector under it, in the scan's own spelling: the page
    makes the heading by giving the key a capital letter."""
    assert list(config.SECTOR_LABEL_HOMES) and set(config.SECTOR_LABEL_HOMES) == set(config.SECTOR_LABELS)
    assert set(config.SECTOR_LABEL_HOMES.values()) - {""} == set(config.BEST_BUYS_SECTOR_NAMES)
    assert all(name == key[0].upper() + key[1:] for key, name in config.BEST_BUYS_SECTOR_NAMES.items())


def test_the_committed_table_is_whole_and_in_its_one_form():
    table = sl.load_table()
    assert len(table) >= 3400, "lines are only ever added: half a table would be published over the good one"
    for key, e in table.items():
        assert re.fullmatch(r"(asx|nasdaq):[A-Z0-9]{1,8}", key), key
        assert e["label"] in config.SECTOR_LABELS, (key, e)
        assert set(e) <= {"label", "also", "name", "why"} and e["name"], (key, e)
        also = e.get("also", [])
        assert isinstance(also, list) and len(also) <= 4 and all(w == w.lower() and "," not in w for w in also), (key, e)
        assert e["label"].lower() not in also, (key, e)
    assert sl.TABLE_FILE.read_text(encoding="utf-8") == sl.table_text(table), (
        "sort it, one line a name: python -m scanner.sector_labels --format")


# ── a listing nobody has labelled ────────────────────────────────────────────

@pytest.mark.parametrize("name, group, want", [
    ("Maverick Uranium Limited", "Class Pend", ("URANIUM", "name")),       # all real: new on the ASX, Oct to Dec 2026
    ("El Dorado Goldfields Limited", "Materials", ("GOLD", "name")),
    ("Silverback Minerals Limited", "Energy", ("ENERGY", "group")),        # a whole word only
    ("Platinum Asset Management Limited", "Financial Services", ("FINANCIALS", "group")),   # not a digger
    ("Barrenjoey Group Limited", "Financial Services", ("FINANCIALS", "group")),
    ("VanEck Gold Miners ETF", "Not Applic", ("ETF", "name")),             # a fund of miners digs nothing
    ("Netflix Income Trust", "Not Applic", ("FUND", "group")),
    ("Manda Resources Ltd", "Class Pend", ("", "none")),
    ("Treeline Biosciences, Inc. - Common Stock", "", ("", "none")),
])
def test_what_the_name_and_the_group_say(name, group, want):
    assert sl.rule(name, group) == want


_MINES = {"sector": "Basic Materials", "industry": "Other Industrial Metals & Mining"}      # half of the ASX's miners


@pytest.mark.parametrize("profile, want", [
    ({"sector": "Basic Materials", "industry": "Gold", "about": "It looks for gold and copper."}, "GOLD"),
    ({"sector": "Basic Materials", "industry": "Gold"}, "GOLD"),
    ({"sector": "Basic Materials", "industry": "Gold", "about": "It looks for copper and gold."}, "MINING"),
    ({**_MINES, "about": "Hornet Minerals Ltd explores for lithium in Western Australia."}, "LITHIUM"),
    ({**_MINES, "about": "Hornet Minerals Ltd explores for lithium and gold."}, "MINING"),
    ({**_MINES, "about": "An explorer."}, "MINING"),
    ({}, "MINING"),
])
def test_yahoo_names_a_miners_metal_only_where_it_is_plain(profile, want):
    """A wrong metal is worse than MINING: the first of several metals in a
    description was the right one only half the time."""
    assert sl.rule("Hornet Minerals Ltd", "Materials", profile)[0] == want


@pytest.mark.parametrize("sector, industry, want", [
    ("Consumer Defensive", "Grocery Stores", "RETAIL"),         # "consumer defensive" alone would say FOOD & DRINK
    ("Consumer Cyclical", "Restaurants", "FOOD & DRINK"),
    ("Industrials", "Trucking", "TRANSPORT"),
    ("Communication Services", "Internet Content & Information", "TECH"),
    ("Healthcare", "Biotechnology", "HEALTH CARE"),             # the sector says enough
    ("Real Estate", "REIT - Mortgage", "PROPERTY"),
])
def test_a_new_nasdaq_listing_takes_yahoos_industry_then_its_sector(sector, industry, want):
    """NASDAQ's own list files nobody under any group."""
    assert sl.rule("Hornet Group, Inc. - Common Stock", "", {"sector": sector, "industry": industry}) == (want, "yahoo")


def test_a_shop_still_waiting_for_its_group_digs_nothing():
    """The ASX files a new listing under "Class Pend" for its first weeks, with the miners for all anybody knows."""
    shop = {"sector": "Consumer Cyclical", "industry": "Internet Retail", "about": "It sells phones and oil heaters."}
    assert sl.rule("Hornet Online Ltd", "Class Pend", shop) == ("RETAIL", "yahoo")
    assert sl.rule("Hornet Minerals Ltd", "Class Pend", {"sector": "Basic Materials", "industry": "Gold", "about": "It looks for copper and gold."}) == ("MINING", "yahoo")


@pytest.mark.parametrize("info, want", [
    ({"sector": " Basic Materials ", "industry": "Gold", "longBusinessSummary": "It digs."},
     ({"sector": "Basic Materials", "industry": "Gold", "about": "It digs."}, "ok")),
    ({"longName": "A trust"}, ({"sector": "", "industry": "", "about": ""}, "none")),
    (None, ({"sector": "", "industry": "", "about": ""}, "none")),
    (RuntimeError("rate limited"), ({}, "failed")),
])
def test_one_question_to_yahoo(monkeypatch, info, want):
    class Ticker:
        def __init__(self, sym):
            assert sym == "HN8.AX"

        def get_info(self):
            if isinstance(info, Exception):
                raise info
            return info
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    assert sl.ask("HN8.AX") == want


# ── one run ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def desk(tmp_path, monkeypatch):
    """The module's files in tmp_path, two saved lists, and a Yahoo that answers as told."""
    for name in ("TABLE_FILE", "NEW_FILE", "PUBLIC_FILE"):
        monkeypatch.setattr(sl, name, tmp_path / f"{name.lower()}.json")
    monkeypatch.setattr(sl, "LISTS_DIR", tmp_path)
    monkeypatch.setattr(config, "SECTOR_LABEL_ASK_PACE_S", 0)
    answers, asked = {}, []

    def ask(sym):
        asked.append(sym)
        return answers.get(sym, ({}, "none"))
    monkeypatch.setattr(sl, "ask", ask)

    def lists(asx=(), nasdaq=()):
        for market, rows, tail in (("asx", asx, ".AX"), ("nasdaq", nasdaq, "")):
            (tmp_path / f"{market}.json").write_text(json.dumps({"items": [
                {"symbol": s, "name": n, "sector": g, "yf": s + tail} for s, n, g in rows]}), encoding="utf-8")
    sl.TABLE_FILE.write_text(sl.table_text({
        "asx:BHM": {"label": "SILVER", "also": ["lead", "zinc"], "name": "Broken Hill Mines Limited"},
        "nasdaq:META": {"label": "TECH", "name": "Meta Platforms, Inc. - Class A Common Stock"}}), encoding="utf-8")
    lists(asx=[("BHM", "Broken Hill Mines Limited", "Materials")])
    desk = type("Desk", (), {})()
    desk.answers, desk.asked, desk.lists, desk.dir = answers, asked, lists, tmp_path
    desk.pages = lambda: json.loads(sl.PUBLIC_FILE.read_text(encoding="utf-8"))
    return desk


def test_a_run_with_nothing_new_asks_nothing_and_writes_nothing_twice(desk):
    assert sl.main([]) == 0
    first = sl.PUBLIC_FILE.read_bytes()
    assert not sl.NEW_FILE.exists() and desk.asked == []
    later = sl.refresh(today=DAY + dt.timedelta(days=30))
    assert sl.PUBLIC_FILE.read_bytes() == first and not later["published"], (
        "a date that moved by itself would put a new copy in every scan's commit")


def test_the_pages_get_the_words_and_nothing_to_guess_with(desk):
    sl.refresh(today=DAY)
    assert desk.pages() == {"updated": "2027-01-04", "homes": config.SECTOR_LABEL_HOMES,
                            "labels": {"asx": {"SILVER": "BHM"}, "nasdaq": {"TECH": "META"}},
                            "also": {"asx": {"BHM": "lead, zinc"}, "nasdaq": {}}}


def test_a_new_listing_is_named_and_a_group_that_comes_later_is_read(desk):
    desk.lists(asx=[("MAV", "Maverick Uranium Limited", "Class Pend"), ("MRL", "Manda Resources Ltd", "Class Pend")],
               nasdaq=[("METAM", "Meta Platforms, Inc. - Depositary Shares of Preferred Stock", "")])
    sl.refresh(today=DAY)
    assert desk.pages()["labels"] == {"asx": {"SILVER": "BHM", "URANIUM": "MAV"}, "nasdaq": {"TECH": "META METAM"}}
    assert desk.asked == ["MRL.AX"], "a metal in the name, or a company already on the table, costs no question"
    desk.lists(asx=[("MRL", "Manda Resources Ltd", "Materials")])
    sl.refresh(today=DAY + dt.timedelta(days=1))
    assert desk.pages()["labels"]["asx"] == {"SILVER": "BHM", "MINING": "MRL", "URANIUM": "MAV"}, "and a name that left the list keeps its word"


def test_yahoo_is_asked_a_few_at_a_time_and_an_empty_answer_waits_a_week(desk, monkeypatch):
    desk.lists(asx=[(f"N{i}", f"Name {i} Resources Ltd", "Materials") for i in range(7)])
    assert sl.refresh(today=DAY)["asked"] == config.SECTOR_LABEL_ASK_MAX == 5
    assert sl.refresh(today=DAY)["asked"] == 2
    assert sl.refresh(today=DAY + dt.timedelta(days=6))["asked"] == 0
    assert sl.refresh(today=DAY + dt.timedelta(days=7))["asked"] == 5


def test_a_yahoo_that_refuses_costs_two_questions_a_run_and_blocks_nobody(desk, monkeypatch):
    desk.lists(asx=[(f"N{i}", f"Name {i} Resources Ltd", "Materials") for i in range(5)])
    refuses = {"N0.AX", "N1.AX"}                # two names it never answers for, first in the line

    def ask(sym):
        desk.asked.append(sym)
        return ({}, "failed") if sym in refuses else ({"sector": "", "industry": "Copper", "about": ""}, "ok")
    monkeypatch.setattr(sl, "ask", ask)
    c = sl.refresh(today=DAY)
    assert (c["asked"], c["failed"]) == (2, 2) and desk.pages()["labels"]["asx"]["MINING"] == "N0 N1 N2 N3 N4"
    sl.refresh(today=DAY)
    assert desk.asked == ["N0.AX", "N1.AX", "N2.AX", "N3.AX", "N4.AX", "N0.AX", "N1.AX"]
    assert desk.pages()["labels"]["asx"] == {"COPPER": "N2 N3 N4", "SILVER": "BHM", "MINING": "N0 N1"}
    assert all("tried" not in e for k, e in sl.load_new().items() if e["by"] == "yahoo")


def test_a_yahoo_that_hangs_gets_one_question_a_run_and_the_next_run_asks_somebody_else(desk, monkeypatch):
    """yfinance takes 30 seconds to give up and the scan's step is cut off at 60: a second
    hang would run into that, and nothing the run had learned would be kept."""
    desk.lists(asx=[(f"N{i}", f"Name {i} Resources Ltd", "Materials") for i in range(3)])
    clock = [0.0]

    def hangs(sym):
        desk.asked.append(sym)
        clock[0] += 30
        return {}, "failed"
    monkeypatch.setattr(sl, "ask", hangs)
    monkeypatch.setattr(sl, "time", types.SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: None))
    for _ in range(3):
        sl.refresh(today=DAY)
    assert desk.asked == ["N0.AX", "N1.AX", "N2.AX"] and config.SECTOR_LABEL_ASK_BUDGET_S + 30 < 60


def test_a_run_cut_off_while_it_waits_on_yahoo_has_still_published(desk, monkeypatch):
    desk.lists(asx=[("MAV", "Maverick Uranium Limited", "Class Pend"), ("GLM", "Gilmore Metals Limited", "Materials")])

    def killed(sym):
        raise KeyboardInterrupt
    monkeypatch.setattr(sl, "ask", killed)
    with pytest.raises(KeyboardInterrupt):
        sl.refresh(today=DAY)
    assert desk.pages()["labels"]["asx"] == {"SILVER": "BHM", "URANIUM": "MAV", "MINING": "GLM"}
    assert set(sl.load_new()) == {"asx:MAV", "asx:GLM"}


def test_the_table_wins_and_takes_a_name_off_the_new_file(desk):
    desk.lists(asx=[("GLM", "Gilmore Metals Limited", "Materials")])
    desk.answers["GLM.AX"] = ({"sector": "Basic Materials", "industry": "Copper", "about": ""}, "ok")
    sl.refresh(today=DAY)
    assert desk.pages()["labels"]["asx"]["COPPER"] == "GLM" and "asx:GLM" in sl.load_new()
    table = sl.load_table()
    table["asx:GLM"] = {"label": "GOLD", "name": "Gilmore Metals Limited"}
    sl.TABLE_FILE.write_text(sl.table_text(table), encoding="utf-8")
    sl.refresh(today=DAY)
    assert desk.pages()["labels"]["asx"] == {"GOLD": "GLM", "SILVER": "BHM"} and sl.load_new() == {}


def test_a_word_off_the_old_name_goes_with_it_and_a_corrected_company_takes_its_other_lines_along(desk):
    desk.answers["HN8.AX"] = desk.answers["HN9.AX"] = ({"sector": "Basic Materials", "industry": "Copper", "about": ""}, "ok")
    meta = [("METAM", "Meta Platforms, Inc. - Depositary Shares of Preferred Stock", "")]
    desk.lists(asx=[("GIB", "Gibb River Diamonds Limited", "Materials"), ("GCC", "Gold Coast Aged Care Limited", "Class Pend"),
                    ("HN8", "Hornet Minerals Ltd", "Materials"), ("HN9", "Wasp Minerals Ltd", "Materials")], nasdaq=meta)
    sl.refresh(today=DAY)
    assert desk.pages()["labels"] == {"asx": {"GOLD": "GCC", "SILVER": "BHM", "COPPER": "HN8 HN9", "DIAMONDS": "GIB"}, "nasdaq": {"TECH": "META METAM"}}
    table = sl.load_table()
    table["nasdaq:META"]["label"] = "MEDIA"
    sl.TABLE_FILE.write_text(sl.table_text(table), encoding="utf-8")
    desk.lists(asx=[("GIB", "GIB Mining Limited", "Materials"), ("GCC", "Gold Coast Aged Care Limited", "Health Care Equipment & Services"),
                    ("HN8", "Hornet Minerals Ltd", "Energy"), ("HN9", "Bee Holdings Ltd", "Materials")], nasdaq=meta)
    sl.refresh(ask_max=0, today=DAY)
    assert desk.pages()["labels"] == {"asx": {"SILVER": "BHM", "COPPER": "HN8", "MINING": "GIB HN9", "HEALTH CARE": "GCC"}, "nasdaq": {"MEDIA": "META METAM"}}, (
        "what Yahoo said of a company outlives a new group, not a new name; a word read off its old name or its old group goes with it")


def test_the_three_commands_in_the_manual(desk, capsys):
    """--offline and --format ask Yahoo nothing; --check says who is new or renamed and writes nothing."""
    desk.lists(asx=[("BHM", "Broken Hill Group Limited", "Materials"), ("GLM", "Gilmore Metals Limited", "Materials")])
    assert sl.main(["--offline"]) == 0 and desk.pages()["labels"]["asx"] == {"SILVER": "BHM", "MINING": "GLM"}
    sl.PUBLIC_FILE.unlink()                                             # so --check has something it could write
    files = {p: p.read_bytes() for p in desk.dir.iterdir()}
    capsys.readouterr()
    assert sl.main(["--check"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "new      asx:GLM  MINING by group  Gilmore Metals Limited",
        "renamed  asx:BHM  SILVER  was 'Broken Hill Mines Limited', now 'Broken Hill Group Limited'"]
    assert {p: p.read_bytes() for p in desk.dir.iterdir()} == files
    table = sl.load_table()
    table["asx:AAA"] = {"label": "GOLD", "name": "Aardvark Gold Limited"}
    sl.TABLE_FILE.write_text(json.dumps(table), encoding="utf-8")       # by hand: out of order, all on one line
    assert sl.main(["--format"]) == 0 and sl.TABLE_FILE.read_text(encoding="utf-8") == sl.table_text(table)
    assert desk.pages()["labels"]["asx"]["GOLD"] == "AAA" and desk.asked == []


@pytest.mark.parametrize("broken", ["TABLE_FILE", "asx.json"])
@pytest.mark.parametrize("text", ["{ cut off", "{}", None])
def test_what_it_cannot_read_leaves_the_last_labels_up(desk, capsys, broken, text):
    sl.refresh(today=DAY)
    before = sl.PUBLIC_FILE.read_bytes()
    path = sl.TABLE_FILE if broken == "TABLE_FILE" else desk.dir / broken
    path.unlink() if text is None else path.write_text(text, encoding="utf-8")
    code = sl.main([])
    assert sl.PUBLIC_FILE.read_bytes() == before, "an empty page of labels is worse than yesterday's"
    assert code == (0 if (broken, text) == ("asx.json", "{}") else 1)
    out = capsys.readouterr().out
    assert out.isascii() and ("WARNING not refreshed" in out) == bool(code)


@pytest.mark.parametrize("text, said", [("{ cut off", True), ('{"asx:MAV": {"label": "GOLD"}, "asx:X": 3}', False)])
def test_a_new_file_that_is_broken_is_started_again(desk, capsys, text, said):
    sl.NEW_FILE.write_text(text, encoding="utf-8")
    desk.lists(asx=[("MAV", "Maverick Uranium Limited", "Class Pend")])
    assert sl.main([]) == 0 and sl.load_new()["asx:MAV"]["label"] == "URANIUM" and "asx:X" not in sl.load_new()
    assert ("unreadable" in capsys.readouterr().out) is said


# ── THE FENCE, both ways ─────────────────────────────────────────────────────

def _code(path):
    return "\n".join(line.split("#", 1)[0] for line in path.read_text(encoding="utf-8").splitlines())


def test_FENCE_no_other_python_names_the_labels():
    """The bot's 6-per-sector limit, the grades and every lens keep their own
    sector words. A label they could read would be a rule nobody approved."""
    allowed = {"scanner/sector_labels.py", "scanner/config.py"}
    hits = []
    for base in ("scanner", "scripts", "phasemap"):
        for p in sorted((ROOT / base).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if rel not in allowed and re.search(r"sector_labels|SECTOR_LABEL", p.read_text(encoding="utf-8")):
                hits.append(rel)
    assert hits == [], f"{hits} name the sector labels: display only"
    lines = [ln for ln in _code(ROOT / "scanner" / "config.py").splitlines() if "SECTOR_LABEL" in ln]
    assert all(re.match(r"SECTOR_LABEL[A-Z_]* = ", ln) for ln in lines), "config defines no other name from them"


def test_FENCE_they_read_no_rule_of_the_bots_and_never_name_the_sector_map():
    code = SRC.split('"""', 2)[2]
    for word in ("VIVEK_", "broker", "sectorcache", "sector_map", "marketcaps", "_vivek", "bot_book", "scan."):
        assert word not in code, f"sector_labels.py names {word}"
    names = set(re.findall(r"config\.([A-Z_0-9]+)", code))
    assert names and all(n.startswith("SECTOR_LABEL") for n in names), names
    got = {n.module or "" for n in ast.walk(ast.parse(SRC)) if isinstance(n, ast.ImportFrom)}
    assert got == {"__future__", "", "journal_common"}, "config and output come off the package, atomic_write off journal_common"


def test_FENCE_it_writes_its_own_three_files_and_the_step_only_two():
    files = {n: getattr(sl, n).relative_to(ROOT).as_posix() for n in ("TABLE_FILE", "NEW_FILE", "PUBLIC_FILE")}
    assert files == {"TABLE_FILE": "data/sector_labels.json", "NEW_FILE": "data/sector_labels_new.json",
                     "PUBLIC_FILE": "public/data/sector_labels.json"}
    writes = [(ast.unparse(n.func), ast.unparse(n.args[0])) for n in ast.walk(ast.parse(SRC)) if isinstance(n, ast.Call)
              and (getattr(n.func, "attr", "") or getattr(n.func, "id", "")) in ("write_json", "atomic_write", "write_text", "open")]
    assert sorted(writes) == [("atomic_write", "TABLE_FILE"), ("output.write_json", "NEW_FILE"), ("output.write_json", "PUBLIC_FILE")]
    assert "TABLE_FILE" in SRC[SRC.index("if args.format:"):SRC.index("c = refresh(")], "a person asks for it by name"


# ── the step in the scan ─────────────────────────────────────────────────────

def _steps():
    return SCAN["jobs"]["scan"]["steps"]


def _named(part):
    [at] = [i for i, s in enumerate(_steps()) if part in str(s.get("name", ""))]
    return at


def test_one_workflow_runs_it_before_the_download():
    users = sorted({p.name for p in (ROOT / ".github" / "workflows").glob("*.yml")
                    for job in (yaml.safe_load(p.read_text(encoding="utf-8")).get("jobs") or {}).values()
                    for step in job.get("steps") or [] if "sector_labels" in str(step.get("run"))})
    assert users == ["scan.yml"]
    assert _named("Refresh sector cache") < _named("Label new listings") < _named("Run market scans")
    step = _steps()[_named("Label new listings")]
    assert set(step) == {"name", "run"} and "python -m scanner.sector_labels;" in step["run"]


@needs_shell
@pytest.mark.parametrize("python, said", [("exit 0", False), ("exit 1", True), ("exec sleep 30", True)],
                         ids=["worked", "failed", "hung"])
def test_it_never_costs_the_scan(tmp_path, python, said):
    (tmp_path / "python").write_text(f"#!/bin/sh\n{python}\n", encoding="utf-8")
    (tmp_path / "python").chmod(0o755)
    run = _steps()[_named("Label new listings")]["run"]
    assert "timeout -k 10 60 python" in run
    p = subprocess.run(["bash", "-e", "-c", run.replace("timeout -k 10 60", "timeout -k 1 1")], capture_output=True, text=True,
                       timeout=20, env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"})
    assert p.returncode == 0 and ("::warning::sector labels were not refreshed" in p.stdout) is said


PAGES, NEW = "public/data/sector_labels.json", "data/sector_labels_new.json"


def _listing_loop():
    """(the files it may list, the loop) out of the scan's own save step."""
    body = _steps()[_named("Commit & push fresh data")]["run"]
    shared = body.split('SHARED="', 1)[1].split('"', 1)[0].split()
    assert not [p for p in shared if "sector_labels" in p], "listed every run, they undo a word corrected while it ran"
    loop = re.search(r"^ *for p in ([^;\n]*sector_labels[^;\n]*); do\n.*?^ *done$", body, re.S | re.M)
    assert body.index('PATHS="$SHARED"') < loop.start() < body.index('for p in $PATHS; do git add')
    return loop[1].split(), loop[0]


def test_the_scan_saves_what_it_writes_and_never_the_table_people_edit():
    assert _listing_loop()[0] == [PAGES, NEW]
    body = _steps()[_named("Commit & push fresh data")]["run"]
    code = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"(?<!public/)data/sector_labels\.json", code), "the table people edit is on a path list"


@needs_shell
def test_a_word_corrected_while_a_scan_runs_stays_corrected(tmp_path):
    """push_paths.sh puts back this run's copy of every path it is given, changed or not. So
    the table people edit is never given to it, and the two label files only when this run
    changed them. Run here on the real script, with the loop as scan.yml has it."""
    w = World(tmp_path)
    w.sibling_pushes({PAGES: "old", NEW: "old"})
    w.git(w.runner, "fetch", "-q", "origin", "main")
    w.git(w.runner, "reset", "-q", "--hard", "origin/main")

    def listed():
        p = subprocess.run(["bash", "-e", "-c", 'PATHS="data/a.json"\n' + _listing_loop()[1] + "\necho $PATHS"],
                           cwd=w.runner, env=w.env, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr
        return p.stdout.split()

    w.sibling_pushes({PAGES: "corrected"})              # merged while the scan runs
    w.made({"data/a.json": "a scan"})
    assert listed() == ["data/a.json"]
    assert w.push(*listed())[0] == 0 and w.on_main(PAGES) == "corrected"
    w.made({"data/a.json": "the next scan", PAGES: "with a new name", NEW: "a new name"})
    assert listed() == ["data/a.json", PAGES, NEW], "a run that did name a listing saves both"
    assert w.push(*listed())[0] == 0 and (w.on_main(PAGES), w.on_main(NEW)) == ("with a new name", "a new name")
    w.sibling_pushes({PAGES: "corrected again"})
    w.made({"data/a.json": "a third scan"})
    assert w.push("data/a.json", PAGES)[0] == 0 and w.on_main(PAGES) == "with a new name", "and this is why"
