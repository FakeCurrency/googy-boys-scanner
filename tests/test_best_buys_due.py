"""scripts/best_buys_due.py -- the gate that decides which Best buys market a
wake-up screens. The workflow-shape pins live in test_best_buys_workflow.py;
these drive the shipped functions.

Nothing here reads the live public/data/best_buys files: a test that reads the
tape goes red on a quiet day, and a scan commit never starts CI.
"""

from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import json
import pathlib
import sys
import zoneinfo

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "best_buys_due.py"
UTC = dt.timezone.utc

_spec = importlib.util.spec_from_file_location("best_buys_due", SCRIPT)
due = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(due)

from scanner import config as scfg  # noqa: E402


def Z(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


FAR = Z("2099-01-01T00:00:00Z")


# ---------------------------------------------------------------------------
# the due instant
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("now, market, expected", [
    # AEST (winter): the 16:40 Sydney bar-final = 06:40Z
    ("2026-09-23T11:00:00Z", "asx", "2026-09-23T06:40:00Z"),
    # AEDT (summer): 16:40 Sydney = 05:40Z
    ("2026-01-14T07:00:00Z", "asx", "2026-01-14T05:40:00Z"),
    # the bell alone is not due: the auction is not in the free feed yet
    ("2026-09-23T06:30:00Z", "asx", "2026-09-22T06:40:00Z"),
    # EDT: 16:30 New York = 20:30Z
    ("2026-09-23T22:00:00Z", "nasdaq", "2026-09-23T20:30:00Z"),
    # EST: 16:30 New York = 21:30Z
    ("2026-01-14T22:00:00Z", "nasdaq", "2026-01-14T21:30:00Z"),
    # before today's close it is still yesterday's
    ("2026-09-23T03:00:00Z", "asx", "2026-09-22T06:40:00Z"),
    # the weekend owes Friday
    ("2026-09-26T12:00:00Z", "asx", "2026-09-25T06:40:00Z"),
    ("2026-09-28T03:00:00Z", "asx", "2026-09-25T06:40:00Z"),
    ("2026-09-27T12:00:00Z", "nasdaq", "2026-09-25T20:30:00Z"),
])
def test_due_point(now, market, expected):
    assert due.due_point(market, Z(now)) == Z(expected)


def test_the_markets_sessions_and_bar_final_are_read_from_config_not_restated():
    """One table of each in the repo. The gate must not carry its own hours,
    zones or market list -- a second copy is a second thing to keep in step."""
    src = SCRIPT.read_text(encoding="utf-8")
    for literal in ("Australia/Sydney", "America/New_York", "(10, 0", "(9, 30",
                    '"asx"', '"nasdaq"'):
        assert literal not in src, literal
    assert "scfg.VIVEK_JOURNAL_SESSION[market]" in src
    assert "scfg.MARKETS[market].timezone" in src
    assert "scfg.BAR_FINAL[market]" in src
    assert "scfg.BEST_BUYS_MARKETS" in src
    assert due.MARKETS == tuple(scfg.BEST_BUYS_MARKETS) == ("asx", "nasdaq"), (
        "the two he asked for; the workflow's gate loop and its two case "
        "statements name the same two (test_best_buys_workflow.py)")


def test_a_market_is_due_at_its_bar_final_the_one_table_the_repo_keeps():
    """The due instant is config.BAR_FINAL (the scan gate's, the digest's and
    the lens's own forming-bar rule), never the bell plus a lag of its own."""
    for market in due.MARKETS:
        zone, h, m = scfg.BAR_FINAL[market]
        assert zone == scfg.MARKETS[market].timezone, market
        assert scfg.VIVEK_JOURNAL_SESSION[market] is not None, market
        tz = zoneinfo.ZoneInfo(zone)
        point = due.due_point(market, Z("2026-07-15T23:59:00Z"))
        assert point.astimezone(tz).timetz().replace(tzinfo=None) == dt.time(h, m), market


# ---------------------------------------------------------------------------
# never inside a session
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("monday", [dt.date(2026, 1, 12), dt.date(2026, 7, 13)])
@pytest.mark.parametrize("market", ["asx", "nasdaq"])
def test_a_market_is_NEVER_picked_inside_its_session(monday, market):
    """Swept, not sampled: every 10 minutes for a full week in each DST regime,
    with a file so stale it is always owed something. The screen drops a
    forming bar, but a run inside the session would then publish yesterday's
    bars as the file that owes today's close, so the gate never picks a market
    between its open and its bar-final."""
    tz = zoneinfo.ZoneInfo(scfg.MARKETS[market].timezone)
    oh, om, _ch, _cm = scfg.VIVEK_JOURNAL_SESSION[market]
    other = "nasdaq" if market == "asx" else "asx"
    stamps = {market: Z("2020-01-01T00:00:00Z"), other: FAR}

    start = dt.datetime.combine(monday, dt.time(0), tzinfo=UTC)
    picked = 0
    for step in range(7 * 24 * 6):
        now = start + dt.timedelta(minutes=10 * step)
        chosen, _ = due.pick(stamps, now)
        assert chosen in (None, market)
        local = now.astimezone(tz)
        opens = local.replace(hour=oh, minute=om, second=0, microsecond=0)
        settles = local.replace(hour=scfg.BAR_FINAL[market][1],
                                minute=scfg.BAR_FINAL[market][2], second=0, microsecond=0)
        if local.weekday() < 5 and opens <= local < settles:
            assert chosen != market, f"{market} picked at {local:%a %H:%M %Z}"
        else:
            assert chosen == market, f"{market} not picked at {local:%a %H:%M %Z}"
            picked += 1
    assert picked > 0, "the sweep never picked the market - it proves nothing"


def test_a_missed_window_waits_for_the_next_close_rather_than_screening_mid_session():
    # Tuesday's ASX run never happened; it is now Wednesday 12:00 Sydney.
    now = Z("2026-09-23T02:00:00Z")
    ok, point, why = due.status("asx", Z("2026-09-21T07:00:00Z"), now)
    assert not ok and point == Z("2026-09-22T06:40:00Z") and "session" in why
    # ...and at Wednesday's 16:40 it is due again, for Wednesday's close.
    ok, point, _ = due.status("asx", Z("2026-09-21T07:00:00Z"), Z("2026-09-23T06:40:00Z"))
    assert ok and point == Z("2026-09-23T06:40:00Z")


def test_a_list_published_after_the_close_is_fresh_until_the_next_one():
    stamp = Z("2026-09-23T06:52:00Z")                     # Wednesday, after 16:40 Sydney
    for now in ("2026-09-23T07:00:00Z", "2026-09-23T23:00:00Z", "2026-09-24T06:39:00Z"):
        ok, _point, why = due.status("asx", stamp, Z(now))
        assert not ok and why == "fresh", now
    assert due.status("asx", stamp, Z("2026-09-24T06:40:00Z"))[0]
    # a stamp exactly at the due instant counts as fresh, one second before does not
    point = Z("2026-09-23T06:40:00Z")
    assert not due.status("asx", point, Z("2026-09-23T07:00:00Z"))[0]
    assert due.status("asx", point - dt.timedelta(seconds=1), Z("2026-09-23T07:00:00Z"))[0]


def test_friday_s_close_stays_due_all_weekend_until_monday_s_open():
    stale = Z("2026-09-24T21:00:00Z")                     # Thursday's NASDAQ list
    for now in ("2026-09-25T20:30:00Z", "2026-09-26T12:00:00Z", "2026-09-28T13:29:00Z"):
        assert due.status("nasdaq", stale, Z(now))[0], now
    assert not due.status("nasdaq", stale, Z("2026-09-28T13:30:00Z"))[0], "Monday 09:30 New York"


# ---------------------------------------------------------------------------
# which one, when both are due
# ---------------------------------------------------------------------------

def test_newest_due_first_so_a_stuck_market_cannot_starve_the_other():
    """NASDAQ is stuck (it keeps failing, so its file never moves). ASX then
    becomes due and must be screened first; NASDAQ retries in the gaps."""
    stamps = {"asx": Z("2026-09-22T07:00:00Z"), "nasdaq": Z("2026-09-21T21:00:00Z")}
    assert due.pick(stamps, Z("2026-09-23T05:00:00Z"))[0] == "nasdaq"
    assert due.pick(stamps, Z("2026-09-23T07:00:00Z"))[0] == "asx"
    stamps["asx"] = Z("2026-09-23T07:10:00Z")
    assert due.pick(stamps, Z("2026-09-23T07:30:00Z"))[0] == "nasdaq"
    stamps["nasdaq"] = Z("2026-09-23T07:40:00Z")
    chosen, lines = due.pick(stamps, Z("2026-09-23T08:00:00Z"))
    assert chosen is None and lines[-1] == "picked: nothing due"


def test_a_missing_or_unreadable_file_counts_as_due(tmp_path):
    (tmp_path / "asx.json").write_text("{not json", encoding="utf-8")
    stamps = due.read_stamps(tmp_path)          # nasdaq.json absent
    assert stamps == {"asx": None, "nasdaq": None}
    chosen, lines = due.pick(stamps, Z("2026-09-23T22:00:00Z"))
    assert chosen == "nasdaq"                    # newest due instant
    assert sum("DUE" in ln for ln in lines) == 2
    assert sum("no readable file on main" in ln for ln in lines) == 2

    (tmp_path / "nasdaq.json").write_text(json.dumps({"generated_at": 7}), encoding="utf-8")
    (tmp_path / "asx.json").write_text(json.dumps(["generated_at"]), encoding="utf-8")
    assert due.read_stamps(tmp_path) == {"asx": None, "nasdaq": None}


@pytest.mark.parametrize("raw, expected", [
    ("2026-09-22T07:25:32+00:00", "2026-09-22T07:25:32Z"),
    ("2026-09-22T07:25:32Z", "2026-09-22T07:25:32Z"),
    ("2026-09-22T17:25:32+10:00", "2026-09-22T07:25:32Z"),
    ("2026-09-22T07:25:32", "2026-09-22T07:25:32Z"),      # naive = UTC
])
def test_parse_stamp(raw, expected):
    assert due.parse_stamp(raw) == Z(expected)


@pytest.mark.parametrize("raw", [None, "", "yesterday", 1695368732])
def test_parse_stamp_refuses_junk(raw):
    assert due.parse_stamp(raw) is None


# ---------------------------------------------------------------------------
# the CLI the workflow calls
# ---------------------------------------------------------------------------

def _write(dirpath, stamps):
    for market, stamp in stamps.items():
        (dirpath / f"{market}.json").write_text(
            json.dumps({"generated_at": stamp.isoformat()}), encoding="utf-8")


STAMPS = {"asx": Z("2026-09-22T07:25:32Z"), "nasdaq": Z("2026-09-22T23:45:15Z")}


def test_the_cli_writes_the_pick_to_github_output(tmp_path, monkeypatch, capsys):
    _write(tmp_path, STAMPS)
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert due.main(["--dir", str(tmp_path), "--now", "2026-09-23T06:45:30Z"]) == 0
    assert out.read_text(encoding="utf-8") == "market=asx\n"
    printed = capsys.readouterr().out
    assert "picked: asx" in printed
    assert len(printed.strip().splitlines()) == len(due.MARKETS) + 1, "one line a market, then the pick"
    assert printed.isascii(), "script prints stay ASCII (cp1252 consoles)"


def test_the_cli_writes_an_EMPTY_market_when_nothing_is_due(tmp_path, monkeypatch):
    _write(tmp_path, STAMPS)
    out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert due.main(["--dir", str(tmp_path), "--now", "2026-09-23T06:15:30Z"]) == 0
    assert out.read_text(encoding="utf-8") == "market=\n", (
        "the workflow skips every later step on an empty market")


def test_the_cli_runs_without_github_output_and_refuses_a_bad_clock(tmp_path, monkeypatch, capsys):
    _write(tmp_path, STAMPS)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert due.main(["--dir", str(tmp_path), "--now", "2026-09-23T06:45:30Z"]) == 0
    with pytest.raises(SystemExit) as stop:
        due.main(["--dir", str(tmp_path), "--now", "teatime"])
    assert stop.value.code == 2
    capsys.readouterr()


# ---------------------------------------------------------------------------
# it runs before pip install
# ---------------------------------------------------------------------------

def _imports(path: pathlib.Path) -> set:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level:
            names.add("." + (node.module or ""))
    return names


def test_the_gate_and_everything_it_imports_is_stdlib_only():
    """The gate runs on the runner's own python3 BEFORE setup-python and pip,
    so it -- and the constants and clock modules it reads -- may import nothing
    outside the standard library. pandas arriving in scanner/config.py would
    turn every no-op wake-up into an ImportError. tests/test_bare_python_jobs.py
    does not cover this script (it skips a job that runs pip install later), so
    this walk is the only check it gets."""
    allowed_first_party = {"scanner", "scanner.config", "scripts", "scripts._marketclock"}
    files = [SCRIPT, ROOT / "scanner" / "__init__.py", ROOT / "scanner" / "config.py",
             ROOT / "scripts" / "__init__.py", ROOT / "scripts" / "_marketclock.py"]
    for path in files:
        for name in _imports(path):
            top = name.split(".")[0]
            if name in allowed_first_party or name.startswith("scanner.config."):
                continue
            if name.startswith(("scanner.", "scripts.", ".")):
                pytest.fail(f"{path.relative_to(ROOT)} imports {name}")
            assert top in sys.stdlib_module_names or top == "__future__", (
                f"{path.relative_to(ROOT)} imports non-stdlib {name}")


def test_the_gate_never_imports_the_lens_package_itself():
    """scanner/best_buys/run.py imports pandas. The gate reads the lens's
    market list off scanner.config, where the BEST_BUYS_ block lives."""
    names = _imports(SCRIPT)
    assert not any("best_buys" in n for n in names), names
    assert {"scanner.config", "scripts._marketclock"} <= names
