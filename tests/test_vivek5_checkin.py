"""The vivek5-checkin skill (.claude/skills/vivek5-checkin/, 2026-10-08).

The owner says "how's the scanner going" and gets a plain-English report. Its
script, scripts/scanner_status.py, reads committed files only and prints what
the repo says about today's scans, the after-close lenses and the paper book.
It is stdlib-only (it runs with `python3 -I` from any checkout), so it COPIES
a few times out of config instead of importing them. These tests are what stop
that copy drifting:

* parity: the copied windows, close gates, Momentum due times and Ignition
  bar-final times equal config, and every cron-job.org id the skill names is
  one CLAUDE.md knows;
* read-only: the script can only run `git show/log/ls-tree/rev-parse` and two
  shapes of `git fetch`, opens no file, imports nothing outside a stdlib list,
  and the skill's never-list still carries all five rules;
* behaviour: fixture repos with known days in them (a missed hour, a lost first
  scan, a close still covered by its backstop, a stale everything, a weekend, a
  shallow clone like a cloud session's) produce the right lines in the right
  verdict list, and a clean day says nothing looks wrong. None of it reads the
  live repo's data, so a quiet tape cannot turn it red (the Lighthouse lesson,
  CLAUDE.md), and every git call runs with the user's git config switched off.
"""
from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import json
import operator
import os
import re
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from scanner import config
from scanner.momentum import config as mcfg

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".claude" / "skills" / "vivek5-checkin"
SCRIPT = SKILL / "scripts" / "scanner_status.py"
MEL = ZoneInfo("Australia/Melbourne")
NY = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
# A developer's commit.gpgsign / init.defaultBranch / hooks must not reach the fixtures.
GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def _mod():
    spec = importlib.util.spec_from_file_location("scanner_status_under_test", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ---------------------------------------------------------------------------
# parity with config
def test_scan_windows_match_config():
    m = _mod()
    for market, (tz, start, end) in config.MARKET_SCAN_WINDOWS.items():
        (h0, h1, wtz) = m.WINDOW[market]
        assert wtz.key == tz, market
        assert h0[0] * 60 + h0[1] == start, market
        assert h1[0] * 60 + h1[1] == end, market
    assert set(m.WINDOW) == set(config.MARKET_SCAN_WINDOWS)
    assert set(m.FIRST_PING) == set(m.WINDOW) == set(m.CLOSE_GRACE_MIN)
    for market, hm in m.FIRST_PING.items():   # the first ping sits inside the window
        assert m.WINDOW[market][0] <= hm <= m.WINDOW[market][1]


def test_close_gates_match_the_digest_gate():
    m = _mod()
    for gate in config.MORNING_PLAYS_SLOT_GATE.values():
        assert m.CLOSE_GATE[gate["market"]] == (gate["hour"], gate["minute"]), gate
        assert m.WINDOW[gate["market"]][2].key == gate["tz"], gate
    assert set(m.CLOSE_GATE) == {g["market"] for g in config.MORNING_PLAYS_SLOT_GATE.values()}


def test_momentum_due_times_match_momentum_due():
    """scripts/momentum_due.py: a stock market owes its file from its bar-final
    instant (momentum config BAR_FINAL); crypto from CRYPTO_DUE_UTC."""
    m = _mod()
    assert set(m.MOMENTUM_OWE) == set(mcfg.BAR_FINAL)
    for market, ((h, mi), tz) in m.MOMENTUM_OWE.items():
        zone, final_h, final_m = mcfg.BAR_FINAL[market]
        assert (h, mi) == (final_h, final_m), market
        assert tz.key == zone == config.MARKETS[market].timezone, market
    assert tuple(m.MOMENTUM_CRYPTO_DUE_UTC) == tuple(mcfg.CRYPTO_DUE_UTC)


def test_ignition_markets_and_bar_final_times_match_config():
    """scripts/ignition_due.py owes each stock market a screen from
    IGNITION_BAR_FINAL; a market added to IGNITION_MARKETS must be checked too."""
    m = _mod()
    assert {"crypto", *m.IGNITION_BAR_FINAL} == set(config.IGNITION_MARKETS)
    assert set(m.IGNITION_BAR_FINAL) == set(config.IGNITION_BAR_FINAL)
    for market, (tz, hour, minute) in config.IGNITION_BAR_FINAL.items():
        hm, mtz = m.IGNITION_BAR_FINAL[market]
        assert (hm, mtz.key) == ((hour, minute), tz), market


def test_every_cron_job_id_in_the_skill_is_one_claude_md_knows():
    known = set(re.findall(r"\b8\d{6}\b", (ROOT / "CLAUDE.md").read_text(encoding="utf-8")))
    docs = [SKILL / "SKILL.md", SCRIPT, *sorted((SKILL / "references").glob("*.md"))]
    for doc in docs:
        ids = set(re.findall(r"\b8\d{6}\b", doc.read_text(encoding="utf-8")))
        assert ids <= known, f"{doc.name} names cron-job.org jobs CLAUDE.md does not: {sorted(ids - known)}"


# "10:40 New York (02:40 Melbourne)" and "11:10 to 16:10 New York (03:10 to 08:10 Melbourne)"
NY_MEL_PAIR = re.compile(r"(\d\d):(\d\d)(?: to (\d\d):(\d\d))? New York \((\d\d):(\d\d)(?: to (\d\d):(\d\d))? Melbourne")
# "from Sun 14 Mar 2027 makes it New York + 15 h" / "from Sun 14 Mar 2027: New York + 15 h"
CLOCK_CHANGE = re.compile(r"from (\w{3}) (\d{1,2}) (\w{3}) (\d{4})(?::| makes it) New York \+ (\d+) h")


def _ny_to_mel_h(day: dt.date) -> int:
    noon = dt.datetime.combine(day, dt.time(12), UTC)   # past both zones' change instants that day
    return round((noon.astimezone(MEL).utcoffset() - noon.astimezone(NY).utcoffset()).total_seconds() / 3600)


def test_new_york_times_in_the_skill_convert_at_the_season_schedule_md_names():
    """NEXT100 #11: schedule.md still put New York on EDT after it left it on
    1 Nov 2026, so a check-in read every NASDAQ time an hour early. The skill
    states New York times first with the Melbourne equivalent for ONE season,
    named in schedule.md's header. Every pair must convert at that offset, and
    the season's start and each clock change the page names must be the day the
    tz database changes on (the status script's clocks line covers the rest)."""
    sched = (SKILL / "references" / "schedule.md").read_text(encoding="utf-8")
    head = re.search(r"\*\*New York \+ (\d+) h = Melbourne\*\*: New York on \w+ \(UTC-\d+\) since "
                     r"(\w{3}) (\d{1,2}) (\w{3}) (\d{4})", sched)
    assert head, "schedule.md's header must name the season its Melbourne times are for"
    off = int(head.group(1))
    starts = [(head.group(2), head.group(3), head.group(4), head.group(5), str(off)), *CLOCK_CHANGE.findall(sched)]
    assert len(starts) >= 3, starts              # the season and at least the next two changes
    for wd, d, mon, y, hours in starts:
        day = dt.datetime.strptime(f"{d} {mon} {y}", "%d %b %Y").date()
        assert day.strftime("%a") == wd, (wd, day)
        assert _ny_to_mel_h(day) == int(hours) != _ny_to_mel_h(day - dt.timedelta(days=1)), \
            f"the clocks do not change to New York + {hours} h on {wd} {d} {mon} {y}"
    pairs = 0
    for doc in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]:
        for g in NY_MEL_PAIR.findall(doc.read_text(encoding="utf-8")):
            ny = [(g[i], g[i + 1]) for i in (0, 2) if g[i]]
            mel = [(g[i], g[i + 1]) for i in (4, 6) if g[i]]
            assert len(ny) == len(mel), (doc.name, g)
            for (nh, nm), (mh, mm) in zip(ny, mel):
                gap = (int(mh) * 60 + int(mm) - int(nh) * 60 - int(nm)) % 1440
                assert gap == off * 60, f"{doc.name}: {nh}:{nm} New York is not {mh}:{mm} Melbourne at + {off} h"
                pairs += 1
    assert pairs >= 15, pairs


# ---------------------------------------------------------------------------
# read-only by construction
STDLIB = {"__future__", "argparse", "datetime", "json", "os", "subprocess", "sys", "zoneinfo"}
GIT_READS = {"show", "log", "ls-tree", "rev-parse"}


def _tree():
    return ast.parse(SCRIPT.read_text(encoding="utf-8"))


def test_the_script_imports_only_the_stdlib_list():
    mods = set()
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add((node.module or "").split(".")[0])
    assert mods <= STDLIB, f"not in the reviewed stdlib list: {sorted(mods - STDLIB)}"


def test_the_script_only_reads_git_and_writes_nothing():
    tree = _tree()
    # an ALLOW-list of what the os and subprocess modules may be used for
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "subprocess":
                assert node.attr in {"run", "CalledProcessError"}, f"subprocess.{node.attr}"
            if node.value.id == "os":
                assert node.attr == "environ", f"os.{node.attr}"
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    names = {getattr(c.func, "id", None) or getattr(c.func, "attr", None) for c in calls}
    assert not names & {"open", "write_text", "write_bytes", "mkdir", "remove", "unlink", "rename", "rmtree"}
    git_calls = [c for c in calls if getattr(c.func, "id", None) == "git"]
    assert git_calls and all(c.args and isinstance(c.args[0], ast.Constant) for c in git_calls), \
        "every git() call must name its subcommand literally"
    assert {c.args[0].value for c in git_calls} <= GIT_READS
    argvs = []
    for c in calls:
        if getattr(c.func, "attr", None) == "run":
            argv = c.args[0]
            assert isinstance(argv, ast.List), "subprocess.run must take a literal argv"
            argvs.append([e.value for e in argv.elts if isinstance(e, ast.Constant)])
    # the git() helper (subcommand checked above), the fetch, and the deepen fetch
    assert sorted(argvs) == [["git", "-C"],
                             ["git", "-C", "fetch", "-q", "--deepen=300", "origin", "main"],
                             ["git", "-C", "fetch", "-q", "origin", "main"]], argvs


def test_the_script_is_ascii_for_windows_consoles():
    """Project rule 9: cp1252 consoles choke on arrows and em dashes."""
    SCRIPT.read_bytes().decode("ascii")


# timedelta(days, seconds, microseconds, milliseconds, minutes, hours, weeks), each in seconds
_TD_UNITS = (86400, 1, 1e-6, 1e-3, 60, 3600, 604800)
_TD_UNIT_OF = dict(zip(("days", "seconds", "microseconds", "milliseconds", "minutes", "hours", "weeks"),
                       _TD_UNITS))
# New York's and Melbourne's UTC offsets and the gaps between them, in seconds
ZONE_SHIFT_S = {h * 3600 for h in (4, 5, 10, 11, 14, 15, 16)}
_ARITH = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
          ast.USub: operator.neg, ast.UAdd: operator.pos}


def _const_num(node):
    """A constant number's value however it is spelt (-5, 11 * 3600, 16 * 60),
    else None (a name or a call is not knowable from the source alone)."""
    if isinstance(node, ast.Constant):
        return node.value if type(node.value) in (int, float) else None
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ARITH:
        v = _const_num(node.operand)
        return None if v is None else _ARITH[type(node.op)](v)
    if isinstance(node, ast.BinOp) and type(node.op) in _ARITH:
        a, b = _const_num(node.left), _const_num(node.right)
        if a is None or b is None or (b == 0 and isinstance(node.op, (ast.Div, ast.FloorDiv))):
            return None
        return _ARITH[type(node.op)](a, b)
    return None


def test_the_script_converts_with_zoneinfo_never_a_fixed_offset():
    """NEXT100 #11: a fixed offset is right for half the year. Every zone is a
    ZoneInfo with an IANA key (UTC is dt.timezone.utc: no offset to go stale);
    no timezone(timedelta(...)), no hour shift between the zones, and no
    offset written into a string outside the usage docstring."""
    tree = _tree()
    usage = ast.get_docstring(tree, clean=False)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            assert name != "timezone", f"line {node.lineno}: a fixed-offset timezone(...)"
            if name == "ZoneInfo":
                assert [a.value for a in node.args if isinstance(a, ast.Constant)] in (
                    ["Australia/Melbourne"], ["Australia/Sydney"], ["America/New_York"]), node.lineno
            if name == "timedelta":
                # Every argument with a constant value, positional or keyword, however
                # it is spelt (hours=-5, (0, 11 * 3600), minutes=16 * 60): no single one,
                # and not their sum, may be a whole zone offset or shift.
                parts = list(zip(_TD_UNITS, node.args))
                parts += [(_TD_UNIT_OF[kw.arg], kw.value) for kw in node.keywords if kw.arg in _TD_UNIT_OF]
                secs = [unit * v for unit, v in ((u, _const_num(a)) for u, a in parts) if v is not None]
                for s in (*secs, sum(secs)):
                    assert round(abs(s), 3) not in ZONE_SHIFT_S, \
                        f"line {node.lineno}: a timedelta of {s / 3600:g} h is a zone offset"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value != usage:
            assert not re.search(r"[+-](0[45]|1[01]):?00\b", node.value), node.value


def test_the_never_list_still_carries_every_rule():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    start = text.index("- **Never, during a check-in:**")
    end = text.index("\n- **", start + 1)          # the next top-level bullet
    never = text[start:end]
    for ep in ("/api/heartbeat", "/api/scan", "/api/close", "/api/morning_plays"):
        assert ep in never, ep
    for rule in ("Re-send the digest", "Dispatch PhaseMap by hand", "Dispatch a mutating ops action",
                 "Rerun or cancel a run you did not start"):
        assert rule in never, rule


def test_skill_frontmatter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    front = text.split("---", 2)[1]
    name = re.search(r"^name:\s*(\S+)\s*$", front, re.M).group(1)
    desc = re.search(r'^description:\s*"(.+)"\s*$', front, re.M).group(1)
    assert name == SKILL.name == "vivek5-checkin"
    assert 100 < len(desc) <= 1024 and "<" not in desc and ">" not in desc


# ---------------------------------------------------------------------------
# helpers
def test_last_weekday_at_skips_the_weekend_and_follows_new_york_dst():
    m = _mod()
    sun = dt.datetime(2026, 10, 11, 12, 0, tzinfo=MEL)
    got = m.last_weekday_at(sun, (16, 40), m.SYD)
    assert got.astimezone(m.SYD).strftime("%a %H:%M") == "Fri 16:40"
    # New York leaves EDT on 1 Nov 2026: its 16:05 close moves from 07:05 to 08:05 Melbourne.
    for now, want in ((dt.datetime(2026, 10, 30, 9, 0, tzinfo=MEL), "Fri 07:05"),
                      (dt.datetime(2026, 11, 3, 9, 0, tzinfo=MEL), "Tue 08:05")):
        assert m.last_weekday_at(now, (16, 5), m.NY).astimezone(MEL).strftime("%a %H:%M") == want


@pytest.mark.parametrize("now,want", [
    ("2026-10-08T17:25:00+11:00", "Melbourne AEDT, New York EDT: New York + 15 h"),
    ("2026-11-04T06:19:00+11:00", "Melbourne AEDT, New York EST: New York + 16 h"),   # since 1 Nov 2026
    ("2027-03-16T09:00:00+11:00", "Melbourne AEDT, New York EDT: New York + 15 h"),   # US DST from 14 Mar
    ("2027-04-06T09:00:00+10:00", "Melbourne AEST, New York EDT: New York + 14 h"),   # AEST from 4 Apr
])
def test_the_clocks_line_reads_the_time_zone_database(now, want):
    """NEXT100 #11: schedule.md's Melbourne times are for one season; the
    clocks line is what tells a check-in that the season has passed."""
    assert _mod().clocks(dt.datetime.fromisoformat(now)).startswith(f"clocks: {want} = Melbourne (")


def test_in_window_is_inclusive_and_weekday_only():
    m = _mod()
    syd = m.SYD
    assert m.in_window("asx", dt.datetime(2026, 10, 8, 11, 0, tzinfo=syd))
    assert m.in_window("asx", dt.datetime(2026, 10, 8, 16, 45, tzinfo=syd))
    assert not m.in_window("asx", dt.datetime(2026, 10, 8, 16, 46, tzinfo=syd))
    assert not m.in_window("asx", dt.datetime(2026, 10, 10, 12, 0, tzinfo=syd))  # Saturday


# ---------------------------------------------------------------------------
# behaviour on fixture repos
NOW = "2026-10-08T17:25:00+11:00"   # Thu, after the ASX close and the digest
T0 = "2026-10-07T12:00:00+11:00"    # before the default 24 h window
T1 = "2026-10-08T17:20:00+11:00"


def _u(s):
    return dt.datetime.fromisoformat(s).astimezone(UTC).isoformat().replace("+00:00", "Z")


ASX_HM = ["11:15", "12:16", "13:14", "14:16", "15:16", "16:15", "16:45"]
NASDAQ_HM = ["10:43", "11:14", "12:14", "13:14", "14:14", "15:14", "16:10", "16:16"]


def _asx(hm):
    return [_u(f"2026-10-08T{x}:00+11:00") for x in hm]


def _nasdaq(hm):
    return [_u(f"2026-10-07T{x}:00-04:00") for x in hm]


def _crypto(end_iso, n=24):
    end = dt.datetime.fromisoformat(end_iso)
    return [_u((end - dt.timedelta(hours=h)).isoformat()) for h in range(n - 1, -1, -1)]


def _pos(pid, sym, **kw):
    p = {"id": pid, "symbol": sym, "grade": "A+", "timeframe": "3D", "entry_type": "reclaim",
         "entry": 10.0, "stop": 9.0, "risk": 1.0, "last_mark": 10.5, "entry_date": "2026-10-01"}
    p.update(kw)
    return p


def _book(market, open_, closed, updated, **guard):
    g = {"breached": False, "session_usd": -393.28, "limit_usd": 4500, "week_usd": -1131.2, "week_limit_usd": 9000}
    g.update(guard)
    return {"updated_at": updated, "summary": {"updated_day": "2026-10-08"},
            "guard": {market: g}, "open": open_, "closed": closed}


def _files(*, faults=False):
    """(then, now): the repo before the 24 h window and at the check-in."""
    wafd = _pos("n1", "WAFD", entry=30.0, stop=28.0, risk=2.0, last_mark=29.0)
    abc = _pos("n3", "ABC")
    xyz = _pos("n4", "XYZ")
    adp = _pos("n2", "ADP", entry=263.12, stop=247.41, risk=15.71, last_mark=265.0)
    aar = _pos("a1", "AAR", entry=0.18, stop=0.1609, risk=0.0191, last_mark=0.165 if faults else 0.19)
    nic = _pos("a2", "NIC", entry_date="2026-09-13" if faults else "2026-10-01")
    bnb = _pos("c1", "BNB", **({"unpriced_runs": 2} if faults else {}))
    closed = [dict(wafd, exit_reason="stop", exit_date="2026-10-07", realized_r=-1.11),
              dict(xyz, exit_reason="manual", exit_date="2026-10-07", realized_r=0.5),
              dict(abc, exit_date="2026-10-07", realized_r=-0.2)]          # no exit_reason: a human act
    asx = _asx([x for x in ASX_HM if not (faults and x == "13:14")])
    crypto = _crypto(NOW)
    then = {
        "journal/vivek_bot_book.asx.json": _book("asx", [aar, nic], [], "2026-10-07T05:46:00Z"),
        "journal/vivek_bot_book.nasdaq.json": _book("nasdaq", [wafd, abc, xyz], [], "2026-10-06T20:16:00Z"),
        "journal/vivek_bot_book.crypto.json": _book("crypto", [bnb], [], "2026-10-07T00:25:00Z"),
        "public/data/phasemap/asx/latest.json": {"run_date": "2026-10-07"},
    }
    now = {
        "public/data/funnel_history.json": {"markets": {
            "asx": {"t": asx, "trigger": ["heartbeat"] * len(asx)},
            "nasdaq": {"t": _nasdaq(NASDAQ_HM), "trigger": ["heartbeat"] * 6 + ["cron", "heartbeat"]},
            "crypto": {"t": crypto, "trigger": ["heartbeat"] * len(crypto)}}},
        "data/scan_health.json": {"asx": {"dry": 0}, "nasdaq": {"dry": 0}, "crypto": {"dry": 0}},
        "public/data/asx_prices.json": {"generated_at": "2026-10-08T16:45:13+11:00"},
        "public/data/nasdaq_prices.json": {"generated_at": "2026-10-07T16:16:04-04:00"},
        "public/data/crypto_prices.json": {"generated_at": crypto[-1]},
        "public/data/asx_vivek.json": {"scanned": 1726, "universe_size": 1923, "from_cache": 0,
                                       "errors": 0, "funnel": {"setups": 225}},
        "public/data/nasdaq_vivek.json": {"scanned": 1430, "universe_size": 1430, "from_cache": 0,
                                          "errors": 0, "funnel": {"setups": 300}},
        "public/data/momentum/asx.json": {"generated_at": "2026-10-08T06:19:00Z", "last_closed_bar": "2026-10-08",
                                          "summary": {"hits": 6}},
        "public/data/momentum/nasdaq.json": {"generated_at": "2026-10-07T20:49:00Z",
                                             "last_closed_bar": "2026-10-07", "summary": {"hits": 4}},
        "public/data/momentum/crypto.json": {"generated_at": "2026-10-07T08:17:00Z",
                                             "last_closed_bar": "2026-10-06", "summary": {"hits": 2}},
        "public/data/ignition/crypto.json": {"generated_at": "2026-10-08T05:57:00Z", "last_closed_bar": "2026-10-07"},
        "public/data/ignition/asx.json": {"generated_at": "2026-10-07T13:43:00Z", "last_closed_bar": "2026-10-07"},
        "public/data/ignition/nasdaq.json": {"generated_at": "2026-10-07T21:40:00Z", "last_closed_bar": "2026-10-07"},
        "public/data/phasemap/asx/latest.json": {"run_date": "2026-10-08"},
        "data/alert_forward_returns.json": {"updated_at": "2026-10-08T02:03:00Z"},
        "backups/2026-10-08T01-14-45/vivek_bot_book.json": {},
        "public/data/bot_rules.json": {"max_open_total": 4, "max_hold_days": 28},
        "journal/vivek_bot_book.asx.json": _book("asx", [aar, nic], [], "2026-10-08T05:46:08Z"),
        "journal/vivek_bot_book.nasdaq.json": _book("nasdaq", [adp], closed, "2026-10-07T20:16:00Z"),
        "journal/vivek_bot_book.crypto.json": _book("crypto", [bnb], [], "2026-10-08T06:22:00Z"),
        "public/data/phasemap/alert_history.json": {"entries": [
            {"date": "2026-10-08T05:46:00Z", "count": 3, "market": "asx", "ticker": "DOW", "side": "long"},
            {"date": "2026-10-08T05:46:00Z", "count": 2, "market": "asx", "ticker": "GNC", "side": "long"},
            {"date": "2026-10-01T05:46:00Z", "count": 3, "market": "asx", "ticker": "OLD", "side": "long"}]},
    }
    return then, now


def _git(*args):
    subprocess.run(["git", *args], check=True, env=GIT_ENV, capture_output=True)


def _commit(repo, files, when):
    for path, doc in files.items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    env = dict(GIT_ENV, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", when], check=True, env=env)


def _repo(tmp_path, then, now, name="repo"):
    repo = tmp_path / name
    repo.mkdir()
    _git("init", "-q", "-b", "main", str(repo))
    _commit(repo, {"README": "fixture"}, "2026-10-01T12:00:00+10:00")   # a root that touches nothing else
    _commit(repo, then, T0)
    _commit(repo, now, T1)
    return repo


def _status(repo, now=NOW, *extra, rev="HEAD"):
    args = [sys.executable, "-I", str(SCRIPT), "--repo", str(repo), "--now", now, *extra]
    if rev:
        args += ["--rev", rev]
    out = subprocess.run(args, capture_output=True, text=True, env=GIT_ENV)
    assert out.returncode == 0, out.stderr
    assert "could not read a section" not in out.stdout, out.stdout
    return out.stdout


def _run(tmp_path, *, faults=False, now=NOW, extra=(), edit=None):
    then, files = _files(faults=faults)
    if edit:
        edit(then, files)
    return _status(_repo(tmp_path, then, files), now, *extra)


def _verdict(text):
    """(LOOKS WRONG list, NOT DUE YET list) as text."""
    v = text[text.index("== VERDICT"):]
    tail = v.index("NOT CHECKED HERE")
    if "NOT DUE YET" in v:
        mid = v.index("NOT DUE YET")
        return v[:mid], v[mid:tail]
    return v[:tail], ""


def _set_asx(files, hm):
    t = _asx(hm)
    files["public/data/funnel_history.json"]["markets"]["asx"] = {"t": t, "trigger": ["heartbeat"] * len(t)}


def _set_nasdaq(files, hm):
    t = _nasdaq(hm)
    files["public/data/funnel_history.json"]["markets"]["nasdaq"] = {"t": t, "trigger": ["heartbeat"] * len(t)}


def test_a_day_with_faults_is_reported_line_by_line(tmp_path):
    text = _run(tmp_path, faults=True)
    wrong, waiting = _verdict(text)
    # scans
    assert "asx: the Thu 08 Oct session: 6 scans" in text
    assert "closing scan: Thu 16:45 (counts from 16:40 Sydney)" in text
    assert "nasdaq: the Wed 07 Oct New York session: 8 scans" in text
    assert "closing scan: Thu 07:10 (counts from 16:05 New York)" in text
    assert "crypto: 24 scans in the last 24 h" in text
    assert "ASX: 1 gap(s) over 80 min" in wrong and "12:16-14:16" in wrong
    assert "NASDAQ" not in wrong                       # a full NASDAQ session is not news
    # lenses
    assert "momentum asx: Thu 17:19" in text and "6 hits - fresh" in text
    assert "ignition crypto: Thu 16:57" in text and "STALE" not in text
    assert "ignition nasdaq: Thu 08:40" in text
    assert "ignition ASX not screened since the Thu 16:40 bar went final (0.8 h)" in waiting
    assert "ignition" not in wrong.lower()            # not due yet is not wrong
    assert "phasemap: run_date 2026-10-08, last ran Thu 08 Oct 17:20" in text
    # paper bot
    assert "OPENED ADP A+ 3D reclaim at 263.12, stop 247.41" in text
    assert "CLOSED WAFD 2026-10-07 stop (the rules) -1.11R" in text
    assert "CLOSED XYZ 2026-10-07 manual (you) +0.50R" in text
    assert "CLOSED ABC 2026-10-07 by hand (you) -0.20R" in text
    assert "OPENED ABC" not in text and "OPENED XYZ" not in text
    assert "WATCH AAR: 0.21R above its stop" in text
    assert "WATCH NIC: time stop in 4 day(s) (Mon 12 Oct)" in text
    assert "total: 4/4 open - book FULL" in text
    assert "crypto: 1 held name(s) had no price on the last run" in wrong and "BNB (2 runs)" in wrong
    assert "A$-393 of -A$4,500" in text
    # confluence: two new since yesterday, one of them a triple; the 1 Oct one is old
    assert "new multi-lens alignments since Wed 17:25: 2" in text
    assert "    TRIPLES (all three lenses agree): asx DOW long\n" in text


# -- shut days (owner, 2026-12-22: "stop the bot trading on days the market's shut") ------------------

CASES = json.loads((ROOT / "tests" / "fixtures" / "time_stop_cases.json").read_text(encoding="utf-8"))


def test_the_time_stop_day_is_the_engines_on_the_shared_case_table():
    """The script cannot import scanner/time_stop.py (it runs with -I from any
    checkout), so it carries a copy of the roll. The engine's own case table
    goes through it: every case with a time stop lands on the table's `due`."""
    day = _mod().time_stop_day
    seen = 0
    for c in CASES["cases"]:
        if not c["due"]:
            continue                      # past TP1, the rule off, no entry date: the script never asks
        due, past = day(dt.date.fromisoformat(c["entry_date"]), c["market"], c["max_hold"],
                        CASES["holidays"].get(c["market"], {}))
        assert due.isoformat() == c["due"], c["name"]
        raw = dt.date.fromisoformat(c["entry_date"]) + dt.timedelta(days=c["max_hold"] + 1)
        listed = [d for d in CASES["holidays"].get(c["market"], {}) if raw.isoformat() <= d < c["due"]]
        assert len(past) == len(listed), (c["name"], past)
        seen += bool(past)
    assert seen >= 4, "the table must carry closure cases for this to mean anything"


def test_the_time_stop_day_matches_the_engine_for_every_entry_date():
    """... and against scanner.time_stop.time_stop_due itself, every entry
    date across the published table's span, three markets, three holds."""
    from scanner.time_stop import time_stop_due
    day, mod = _mod().time_stop_day, _mod()
    rules = {"market_holidays": config.MARKET_HOLIDAYS}
    d, end, n = dt.date(2026, 8, 1), dt.date(2028, 1, 15), 0
    while d <= end:
        for m in ("asx", "nasdaq", "crypto"):
            for hold in (28, 30, 1):
                want = time_stop_due({"entry_date": d.isoformat(), "market": m}, hold)
                assert day(d, m, hold, mod.closures(rules, m))[0] == want, (d, m, hold)
                n += 1
        d += dt.timedelta(days=1)
    assert n > 4000
    assert mod.closures({}, "asx") == {} and mod.closures({"market_holidays": []}, "asx") == {}
    assert mod.closures(rules, "crypto") == {} and mod.closures(None, "asx") == {}
    # a market published as anything but {date: name} is no table at all: a LIST of dates
    # would answer "in" and then crash the WATCH line on .get()
    for bad in (["2026-10-08"], "2026-10-08", 20261008, ("2026-10-08",), True):
        assert mod.closures({"market_holidays": {"asx": bad}}, "asx") == {}, bad


def _shut(table):
    def edit(then, files):
        files["public/data/bot_rules.json"] = dict(files["public/data/bot_rules.json"], market_holidays=table)
        book = files["journal/vivek_bot_book.asx.json"]
        book["open"] = book["open"] + [
            _pos("a3", "DUE", entry_date="2026-09-09"),      # day 29 = Thu 8 Oct, the check-in's own day
            _pos("a4", "WKND", entry_date="2026-09-12"),     # day 29 = Sun 11 Oct
            _pos("a5", "LATE", entry_date="2026-09-01"),     # day 29 = Wed 30 Sep, still open
            _pos("a6", "RUNNER", entry_date="2026-09-09", tp1_hit=True)]
    return edit


def test_a_market_published_as_a_list_of_dates_never_crashes_the_check_in(tmp_path):
    """bot_rules.json is the engine's, but the check-in must print its report
    whatever shape reaches it: a list of dates reads as "no table" (the day
    counts fall back to the plain weekend roll), never as a crash."""
    text = _run(tmp_path, faults=True, edit=_shut({"asx": ["2026-10-08"], "nasdaq": "2026-10-08"}))
    assert "SHUT all day" not in text and "exchange shut today" not in text and "Traceback" not in text
    assert "WATCH DUE: time stop due today (Thu 08 Oct): it goes at the first in-session scan with a price" in text


def test_on_a_shut_day_the_check_in_says_so_and_counts_to_the_next_session(tmp_path):
    """The engine books nothing on a closure, so "time stop in 0 day(s)" (or a
    negative count) there would send the check-in looking for a fault. The
    script reads the closures the engine published and counts to the day the
    bot can act, and it says the exchange was shut: scans still run that day,
    so nothing else in the report would."""
    table = {"asx": {"2026-10-08": "Fixture Day (observed; a note)", "2026-10-12": "Second Day (observed; a test)"},
             "nasdaq": {"2026-10-09": "Other Market Day"}}
    text = _run(tmp_path, faults=True, edit=_shut(table))
    assert "(observed" not in text and "a note" not in text       # the closure's short name, never its note
    wrong, _ = _verdict(text)
    assert ("    ASX was SHUT all day on Thu 08 Oct (Fixture Day): the scans ran on the last session's close, "
            "and the paper bot opens, closes and time-stops nothing on a shut day\n") in text
    assert text.count("was SHUT all day") == 1 and "NASDAQ was SHUT" not in text      # NASDAQ's session was 7 Oct
    assert text.count("exchange shut today (Fixture Day)") == 1                       # under the ASX book only
    assert "WATCH DUE: time stop in 1 day(s) (Fri 09 Oct; shut Thu 08 Oct Fixture Day)" in text
    assert "WATCH WKND: time stop in 5 day(s) (Tue 13 Oct; shut Mon 12 Oct Second Day)" in text
    assert "WATCH NIC: time stop in 5 day(s) (Tue 13 Oct; shut Mon 12 Oct Second Day)" in text
    assert "WATCH LATE: time stop was due Wed 30 Sep and has not fired (8 day(s) late)" in text
    assert "WATCH RUNNER" not in text                                                 # past TP1: no time stop
    assert "day(s) (" in text and "in 0 day(s)" not in text and "in -" not in text
    assert "shut" not in wrong.lower() and "holiday" not in wrong.lower()             # a shut day is not a fault


def _paper(text):
    return text.split("== PAPER BOT")[1].split("\n== ")[0]


def test_a_closure_with_no_scans_recorded_never_says_the_scans_ran(tmp_path):
    """Scans still run on a closure. With none recorded (an outage on a
    holiday, or the first minutes of the session) the SHUT line must not claim
    they ran, and the outage stays in LOOKS WRONG."""
    def edit(then, files):
        _shut({"asx": {"2026-10-08": "Fixture Day"}})(then, files)
        _set_asx(files, [])
    text = _run(tmp_path, edit=edit)
    wrong, _ = _verdict(text)
    assert "asx: the Thu 08 Oct session: 0 scans []" in text
    assert ("    ASX was SHUT all day on Thu 08 Oct (Fixture Day): NO scan is recorded for it (they still run on a "
            "closure, on the last session's close), and the paper bot opens, closes and time-stops nothing on a shut day\n") in text
    assert "the scans ran" not in text
    assert "ASX: no scans at all this session (a public holiday does not stop them" in wrong


def test_a_closure_morning_before_the_first_scan_is_due_is_not_called_an_outage(tmp_path):
    """11:05 Sydney on a closure: the window opened five minutes ago and the
    first ping is not due until 11:10. "NO scan is recorded" there read like an
    outage while LOOKS WRONG listed none. The line waits the same 30 minutes
    the "no scans at all this session" flag does, then says it."""
    def edit(then, files):
        _shut({"asx": {"2026-10-08": "Fixture Day"}})(then, files)
        _set_asx(files, [])
    then, files = _files()
    edit(then, files)
    repo = _repo(tmp_path, then, files)
    for now in ("2026-10-08T11:05:00+11:00", "2026-10-08T11:25:00+11:00"):
        text = _status(repo, now)
        wrong, _ = _verdict(text)
        assert ("    ASX was SHUT all day on Thu 08 Oct (Fixture Day): its first scan is not in yet (they still "
                "run on a closure, on the last session's close), and the paper bot opens") in text
        assert "NO scan is recorded" not in text and "no scans at all this session" not in wrong
    text = _status(repo, "2026-10-08T11:35:00+11:00")
    wrong, _ = _verdict(text)
    assert "(Fixture Day): NO scan is recorded for it (they still run on a closure" in text
    assert "first scan is not in yet" not in text
    assert "ASX: no scans at all this session (a public holiday does not stop them" in wrong
    # the wait is for the closure day's OWN first half hour: before the next morning's open the
    # session shown is still Thursday's, and by then its scans are missing, not "not in yet"
    text = _status(repo, "2026-10-09T08:00:00+11:00")
    assert "asx: the Thu 08 Oct session: 0 scans []" in text
    assert "(Fixture Day): NO scan is recorded for it (they still run on a closure" in text
    assert "first scan is not in yet" not in text


def test_a_closure_whose_only_scan_ran_outside_trading_hours_says_exactly_that(tmp_path):
    """A late catch-up at 18:30 Sydney is outside the session window, so the
    heading counts 0 scans "(+1 outside trading hours)". The SHUT line under
    it must not then say that NO scan is recorded."""
    def edit(then, files):
        _shut({"asx": {"2026-10-08": "Fixture Day"}})(then, files)
        files["public/data/funnel_history.json"]["markets"]["asx"] = {
            "t": ["2026-10-08T07:30:00Z"], "trigger": ["manual"]}
    text = _run(tmp_path, now="2026-10-08T19:00:00+11:00", edit=edit)
    assert "asx: the Thu 08 Oct session: 0 scans [] (+1 outside trading hours)" in text
    assert ("    ASX was SHUT all day on Thu 08 Oct (Fixture Day): only 1 scan(s) outside trading hours are "
            "recorded for it, and the paper bot opens, closes and time-stops nothing on a shut day\n") in text
    assert "NO scan is recorded" not in text and "the scans ran" not in text


def test_each_markets_session_is_labelled_from_its_own_table_and_its_own_day(tmp_path):
    """The fixture's NASDAQ session is Wed 7 Oct New York; the check-in runs
    Thu 8 Oct 17:25 Melbourne. The SHUT line reads the SESSION's day in that
    market's own table, never today's date and never another market's list."""
    text = _run(tmp_path, edit=_shut({"asx": {"2026-10-09": "Not Today"}, "nasdaq": {"2026-10-07": "Other Market Day"}}))
    assert "    NASDAQ was SHUT all day on Wed 07 Oct (Other Market Day): the scans ran on the last session's close" in text
    assert text.count("was SHUT all day") == 1 and "ASX was SHUT" not in text
    assert "exchange shut today" not in text                 # Thu 8 Oct in Sydney and in New York: neither is shut
    then, files = _files()
    _shut({"asx": {"2026-10-07": "ASX Only Day"}, "nasdaq": {}})(then, files)
    text = _status(_repo(tmp_path, then, files, name="repo2"))
    assert "was SHUT all day" not in text                    # the ASX session shown is Thu 8 Oct; NASDAQ's 7 Oct is its own


def test_shut_today_is_the_markets_own_day_not_melbournes(tmp_path):
    """09:00 Melbourne on Thu 8 Oct is 18:00 on Wed 7 Oct in New York."""
    now = "2026-10-08T09:00:00+11:00"
    text = _run(tmp_path, now=now, edit=_shut({"nasdaq": {"2026-10-07": "Still Today In New York"}}))
    assert _paper(text).count("exchange shut today (Still Today In New York)") == 1
    then, files = _files()
    _shut({"nasdaq": {"2026-10-08": "Tomorrow In New York"}})(then, files)
    assert "exchange shut today" not in _status(_repo(tmp_path, then, files, name="repo2"), now)


def test_two_closures_in_a_row_are_both_named_and_a_closure_with_no_name_is_still_one(tmp_path):
    """The DATE being listed is what shuts the market (the engine's gate tests
    membership), so a listed day with an empty name still rolls the time stop,
    still prints the SHUT lines and is named "exchange closure"."""
    text = _run(tmp_path, faults=True, edit=_shut({"asx": {"2026-10-08": "Fixture Day", "2026-10-09": "Second Day"}}))
    assert "WATCH DUE: time stop in 4 day(s) (Mon 12 Oct; shut Thu 08 Oct Fixture Day and Fri 09 Oct Second Day)" in text
    then, files = _files(faults=True)
    _shut({"asx": {"2026-10-08": "", "2026-10-09": None}})(then, files)
    text = _status(_repo(tmp_path, then, files, name="repo2"))
    assert "    ASX was SHUT all day on Thu 08 Oct (exchange closure): the scans ran" in text
    assert _paper(text).count("exchange shut today (exchange closure)") == 1
    assert ("WATCH DUE: time stop in 4 day(s) (Mon 12 Oct; shut Thu 08 Oct exchange closure and "
            "Fri 09 Oct exchange closure)") in text
    then, files = _files(faults=True)                       # ... and so is a name that is not text
    _shut({"asx": {"2026-10-08": 5, "2026-10-09": ["x"]}})(then, files)
    text = _status(_repo(tmp_path, then, files, name="repo3"))
    assert _paper(text).count("exchange shut today (exchange closure)") == 1
    assert "shut Thu 08 Oct exchange closure and Fri 09 Oct exchange closure" in text


def test_with_the_time_stop_rule_off_no_time_stop_is_announced(tmp_path):
    def edit(then, files):
        _shut({})(then, files)
        files["public/data/bot_rules.json"]["max_hold_days"] = 0
    text = _run(tmp_path, faults=True, edit=edit)
    assert "time stop" not in _paper(text), _paper(text)


def test_an_entry_date_is_read_like_the_engine_reads_it_and_an_unreadable_one_is_skipped(tmp_path):
    """A stamped entry date counts from its day part. A row whose date cannot
    be read gets no time-stop line: never the previous row's dates, and never
    a crashed section (reachable only with a short max hold, where "held 0" is
    already inside the warning window)."""
    def edit(then, files):
        _shut({})(then, files)
        book = files["journal/vivek_bot_book.asx.json"]
        book["open"] = book["open"] + [_pos("a7", "STAMPED", entry_date="2026-09-09T10:00:00+10:00")]
    text = _run(tmp_path, faults=True, edit=edit)
    assert "WATCH STAMPED: time stop due today (Thu 08 Oct)" in text

    def short_hold(then, files):
        _shut({})(then, files)
        files["public/data/bot_rules.json"]["max_hold_days"] = 2
        book = files["journal/vivek_bot_book.asx.json"]
        nokey = _pos("a10", "NOKEY")
        del nokey["entry_date"]
        book["open"] = ([_pos("a8", "NODATE", entry_date="not a date"), nokey] + book["open"]
                        + [_pos("a9", "BADDATE", entry_date=None)])
    then, files = _files(faults=True)
    short_hold(then, files)
    text = _status(_repo(tmp_path, then, files, name="repo2"))       # _status asserts no section crashed
    assert "WATCH NODATE" not in text and "WATCH BADDATE" not in text and "WATCH NOKEY" not in text
    assert "WATCH DUE: time stop was due" in text                       # the readable rows still are


def test_the_time_stop_count_runs_from_the_markets_own_date_now_not_the_books_last_save(tmp_path):
    """Monday 08:00 Melbourne: the ASX book was last saved on Friday. Counted
    from Friday the lines read "in 3 day(s) (Mon 12 Oct)" on that Monday, the
    "due today" wording never printed on the morning it is for, and a row
    three days out was left off the list. The count is from the market's own
    date now; a book saved AFTER the check-in's clock (an old --now against a
    newer book) is never counted backwards."""
    def edit(then, files):
        _shut({})(then, files)
        book = files["journal/vivek_bot_book.asx.json"]
        book["summary"]["updated_day"] = "2026-10-09"                               # Friday
        book["open"] = book["open"] + [_pos("a7", "TUE", entry_date="2026-09-14"),  # day 29 = Tue 13 Oct
                                       _pos("a8", "THU", entry_date="2026-09-16")]  # day 29 = Thu 15 Oct
        us = files["journal/vivek_bot_book.nasdaq.json"]
        us["summary"]["updated_day"] = "2026-10-09"
        us["open"] = us["open"] + [_pos("n9", "NYMON", entry_date="2026-09-13")]    # day 29 = Mon 12 Oct
    text = _run(tmp_path, faults=True, now="2026-10-12T08:00:00+11:00", edit=edit)
    # each market's OWN date: 08:00 Monday in Melbourne is still 17:00 Sunday in New York
    assert "WATCH NYMON: time stop in 1 day(s) (Mon 12 Oct)" in text
    assert "WATCH WKND: time stop due today (Mon 12 Oct): it goes at the first in-session scan with a price" in text
    assert "WATCH TUE: time stop in 1 day(s) (Tue 13 Oct)" in text
    assert "WATCH THU: time stop in 3 day(s) (Thu 15 Oct)" in text                  # 26 days held: inside the window
    assert "WATCH DUE: time stop was due Thu 08 Oct and has not fired (4 day(s) late)" in text
    then, files = _files(faults=True)
    edit(then, files)
    text = _status(_repo(tmp_path, then, files, name="repo2"), "2026-10-07T17:25:00+11:00")
    assert "WATCH DUE: time stop was due Thu 08 Oct and has not fired (1 day(s) late)" in text   # the book's Friday


def test_a_crypto_time_stop_is_counted_on_the_utc_date(tmp_path):
    """Crypto's own date is UTC's: 08:00 Thursday in Melbourne is still 21:00
    Wednesday there, so a coin whose day 29 is Wed 7 Oct is due today, not a
    day late (and crypto has no weekend or closure to roll past)."""
    def edit(then, files):
        _shut({})(then, files)
        b = files["journal/vivek_bot_book.crypto.json"]
        b["summary"]["updated_day"] = "2026-10-07"
        b["open"] = b["open"] + [_pos("c7", "CDUE", entry_date="2026-09-08"),      # day 29 = Wed 7 Oct
                                 _pos("c8", "CSAT", entry_date="2026-09-11")]      # day 29 = Sat 10 Oct
    then, files = _files(faults=True)
    edit(then, files)
    repo = _repo(tmp_path, then, files)
    text = _status(repo, "2026-10-08T08:00:00+11:00")
    assert "WATCH CDUE: time stop due today (Wed 07 Oct): it goes at the first in-session scan with a price" in text
    assert "WATCH CSAT: time stop in 3 day(s) (Sat 10 Oct)" in text               # a Saturday is a crypto day
    text = _status(repo, "2026-10-08T17:25:00+11:00")                              # 06:25 Thursday UTC
    assert "WATCH CDUE: time stop was due Wed 07 Oct and has not fired (1 day(s) late)" in text


@pytest.mark.parametrize("summary", ["missing", None, {}, {"updated_day": "08/10/2026"}],
                         ids=["no summary", "a null summary", "no updated_day", "an unreadable save day"])
def test_a_book_with_no_readable_save_day_still_gets_its_time_stop_lines(tmp_path, summary):
    """The count needs only the market's own date now. A book whose summary is
    missing or unreadable used to lose EVERY time-stop line for that market,
    an overdue stop included, with nothing in LOOKS WRONG."""
    def edit(then, files):
        _shut({})(then, files)
        book = files["journal/vivek_bot_book.asx.json"]
        if summary == "missing":
            del book["summary"]
        else:
            book["summary"] = summary
    text = _run(tmp_path, faults=True, edit=edit)              # _status asserts no section crashed
    assert "WATCH NIC: time stop in 4 day(s) (Mon 12 Oct)" in text
    assert "WATCH DUE: time stop due today (Thu 08 Oct): it goes at the first in-session scan with a price" in text
    assert "WATCH WKND: time stop in 4 day(s) (Mon 12 Oct)" in text
    assert "WATCH LATE: time stop was due Wed 30 Sep and has not fired (8 day(s) late)" in text


@pytest.mark.parametrize("table", [None, [], {"asx": "nonsense"}], ids=["no table", "a list", "a market that is not a table"])
def test_without_a_published_table_only_the_weekend_rolls(tmp_path, table):
    """A rules file from before 22 Dec 2026 (or an unreadable table) changes
    nothing but the weekend: day 29 on a Sunday is Monday's, and a stop due
    today says where it goes instead of "in 0 day(s)"."""
    text = _run(tmp_path, faults=True, edit=_shut(table))
    assert "SHUT" not in text and "exchange shut today" not in text
    assert ("WATCH DUE: time stop due today (Thu 08 Oct): it goes at the first in-session scan "
            "with a price") in text
    assert "WATCH WKND: time stop in 4 day(s) (Mon 12 Oct)" in text
    assert "WATCH NIC: time stop in 4 day(s) (Mon 12 Oct)" in text


def test_no_scans_on_a_weekday_is_never_explained_away_as_a_holiday(tmp_path):
    """Scans run on an exchange holiday too (that is how the bot came to trade
    Thanksgiving), so a session with no scans at all is a fault to chase."""
    text = _run(tmp_path, edit=lambda then, files: _set_asx(files, []))
    wrong, _ = _verdict(text)
    assert "ASX: no scans at all this session (a public holiday does not stop them" in wrong
    assert "or broken?" not in text     # the flag's wording before 22 Dec 2026 ("public holiday, or broken?")


def test_the_same_day_without_faults_says_nothing_looks_wrong(tmp_path):
    text = _run(tmp_path)
    wrong, waiting = _verdict(text)
    assert "LOOKS WRONG: nothing in the repo data" in wrong, wrong
    assert "asx: the Thu 08 Oct session: 7 scans" in text
    assert "WATCH" not in text
    assert "ignition ASX" in waiting                 # after the close, not yet screened


@pytest.mark.parametrize("hm,flagged", [
    (["10:43", "12:14", "13:14", "14:14", "15:14", "16:10", "16:16"], True),    # the real 8 Oct miss: 91 min
    (["10:43", "11:58", "13:13", "14:14", "15:14", "16:10", "16:16"], False),   # 75 min spacing is normal jitter
])
def test_the_gap_alarm_threshold_is_pinned_from_both_sides(tmp_path, hm, flagged):
    text = _run(tmp_path, edit=lambda then, files: _set_nasdaq(files, hm))
    wrong, _ = _verdict(text)
    assert ("NASDAQ: 1 gap(s) over 80 min" in wrong) is flagged, wrong


def test_a_lost_first_scan_is_flagged_although_no_gap_reaches_80_minutes(tmp_path):
    text = _run(tmp_path, edit=lambda then, files: _set_asx(files, ASX_HM[1:]))
    wrong, _ = _verdict(text)
    assert "gap(s)" not in wrong
    assert "ASX: the session's first scan (due ~11:15 Melbourne) did not land until 12:16" in wrong


@pytest.mark.parametrize("now,where", [
    ("2026-10-08T16:30:00+11:00", "not due yet"),
    ("2026-10-08T17:05:00+11:00", "pending"),    # the 17:20 close probe has not had its turn
    ("2026-10-08T17:35:00+11:00", "wrong"),
])
def test_a_missing_asx_close_waits_for_its_17_20_probe(tmp_path, now, where):
    text = _run(tmp_path, now=now, edit=lambda then, files: _set_asx(files, ASX_HM[:-1]))
    wrong, waiting = _verdict(text)
    if where == "not due yet":
        assert "ASX closing scan not due yet (from 16:40 Melbourne)" in waiting
    elif where == "pending":
        assert "ASX closing scan not in yet" in waiting and "17:20 close probe" in waiting
        assert "closing scan" not in wrong
    else:
        assert "ASX: no closing scan for the Thu 08 Oct session" in wrong


def test_a_stale_everything_is_flagged_item_by_item(tmp_path):
    now = "2026-10-08T18:00:00+11:00"

    def stale(then, files):
        crypto = _crypto("2026-10-08T14:00:00+11:00")
        files["public/data/funnel_history.json"]["markets"]["crypto"] = {"t": crypto, "trigger": ["heartbeat"] * 24}
        files["public/data/crypto_prices.json"] = {"generated_at": crypto[-1]}
        files["data/scan_health.json"]["asx"]["dry"] = 3
        files["journal/vivek_bot_book.asx.json"]["guard"]["asx"].update(breached=True, breach_kind="daily")
        files["journal/vivek_bot_book.crypto.json"]["updated_at"] = "2026-10-08T03:00:00Z"
        files["public/data/momentum/nasdaq.json"]["generated_at"] = "2026-10-06T20:49:00Z"
        files["public/data/momentum/crypto.json"]["generated_at"] = "2026-10-07T01:13:00Z"
        files["public/data/ignition/crypto.json"] = {"generated_at": "2026-10-06T05:57:00Z", "last_closed_bar": "2026-10-05"}
        files["public/data/ignition/nasdaq.json"]["generated_at"] = "2026-10-06T21:40:00Z"
        files["public/data/phasemap/asx/latest.json"] = {"run_date": "2026-10-06"}
        files["data/alert_forward_returns.json"] = {"updated_at": "2026-10-06T22:00:00Z"}
        del files["backups/2026-10-08T01-14-45/vivek_bot_book.json"]
        then["backups/2026-10-06T01-00-00/vivek_bot_book.json"] = {}

    wrong, _ = _verdict(_run(tmp_path, now=now, edit=stale))
    for want in ("crypto has not scanned for 4.0 h",
                 "asx: 3 dry scan run(s) in a row",
                 "asx loss guard breached (daily)",
                 "crypto bot book not updated for 4.0 h",
                 "momentum nasdaq owed since Thu 07:30",
                 "momentum crypto owed since Wed 19:00",
                 "ignition crypto is STALE",
                 "ignition NASDAQ not screened since the Thu 07:30 bar went final (10.5 h)",
                 "PhaseMap has not run since 2026-10-06",
                 "edge ledgers not updated for",
                 "newest bot-book backup is"):
        assert want in wrong, (want, wrong)


@pytest.mark.parametrize("now,stamp,weekend", [
    ("2026-10-10T23:30:00+11:00", "2026-10-09T08:20:00Z", True),    # Saturday: GitHub's crons only
    ("2026-10-11T23:30:00+11:00", "2026-10-10T12:50:00Z", True),    # Sunday
    ("2026-10-12T23:30:00+11:00", "2026-10-11T12:50:00Z", False),   # Monday: the digest ladder wakes it,
                                                                    # so 4.5 h late is wrong
])
def test_crypto_momentum_gets_its_weekend_lag(tmp_path, now, stamp, weekend):
    def edit(then, files):
        files["public/data/momentum/crypto.json"]["generated_at"] = stamp
    wrong, waiting = _verdict(_run(tmp_path, now=now, edit=edit))
    if weekend:
        assert "momentum crypto owed" in waiting and "Saturdays and Sundays" in waiting
        assert "momentum crypto" not in wrong
    else:
        assert "momentum crypto owed" in wrong


def test_a_bare_now_means_melbourne(tmp_path):
    then, files = _files()
    repo = _repo(tmp_path, then, files)
    bare = _status(repo, "2026-10-08T17:25:00")
    assert bare.splitlines()[0].startswith("Vivek 5.0 status at Thu 08 Oct 17:25 AEDT Melbourne")
    assert bare.splitlines()[1].startswith("clocks: Melbourne AEDT, New York EDT: New York + 15 h = Melbourne")
    assert bare == _status(repo, NOW)


@pytest.mark.parametrize("since,header,opened", [
    ("2026-10-08 17:21", "Thu 08 Oct 17:21", False),        # ISO without offset: Melbourne; after T1
    ("2026-10-07 13:00", "Wed 07 Oct 13:00", True),         # between T0 and T1: ADP is new since then
    # git's own parser, read in Melbourne: in UTC 09:00 would be 20:00 Melbourne,
    # after the check-in, and the header would fall back to Wed 17:25
    ("Oct 8 2026 09:00", "Thu 08 Oct 09:00", True),
])
def test_since_sets_the_book_window_in_melbourne_time(tmp_path, since, header, opened):
    text = _run(tmp_path, extra=("--since", since))
    assert f"PAPER BOT (changes since {header})" in text
    assert ("OPENED ADP" in text) is opened


def test_a_since_after_the_check_in_falls_back_to_24_hours(tmp_path):
    text = _run(tmp_path, extra=("--since", "2026-10-09 09:00"))
    assert "is after the check-in time; using the last 24 h instead" in text
    assert "PAPER BOT (changes since Wed 07 Oct 17:25)" in text and "OPENED ADP" in text


def test_a_shallow_clone_never_dates_phasemap_from_its_boundary(tmp_path):
    """A cloud session's clone is ~a day deep. git reports the boundary commit
    as touching every file, so its date is not when PhaseMap ran."""
    then, files = _files()
    del files["public/data/phasemap/asx/latest.json"]          # PhaseMap last ran at T0
    src = _repo(tmp_path, then, files)
    shallow = tmp_path / "shallow"
    _git("clone", "-q", "--depth", "1", "--no-local", f"file://{src}", str(shallow))
    text = _status(shallow, NOW, "--no-fetch")
    wrong, _ = _verdict(text)
    assert "phasemap: run_date 2026-10-07, run time unknown (history too shallow)" in text
    assert "PhaseMap" not in wrong                     # yesterday's run_date is fine on a shallow clone
    assert "git history too shallow to diff" in text
    full = _status(src, NOW)
    assert "phasemap: run_date 2026-10-07, last ran Wed 07 Oct 12:00" in full


@pytest.mark.parametrize("now,run_date,expect", [
    ("2026-10-08T17:25:00+11:00", "2026-10-07", "clean"),      # last night's run, stamped before midnight (AEST shape)
    ("2026-10-09T13:00:00+11:00", "2026-10-07", "stale_date"), # a whole night missed
    ("2026-10-09T10:00:00+11:00", "2026-10-08", "stale_time"), # the date rule passes; 46 h since the commit does not
])
def test_phasemap_is_judged_by_run_date_then_by_commit_age(tmp_path, now, run_date, expect):
    then, files = _files()
    if expect == "stale_time":        # committed at T0 (Wed 12:00), untouched since
        then["public/data/phasemap/asx/latest.json"] = {"run_date": run_date}
        del files["public/data/phasemap/asx/latest.json"]
    else:
        files["public/data/phasemap/asx/latest.json"] = {"run_date": run_date}
    wrong, _ = _verdict(_status(_repo(tmp_path, then, files), now))
    if expect == "clean":
        assert "PhaseMap" not in wrong, wrong
    elif expect == "stale_date":
        assert f"PhaseMap has not run since {run_date}" in wrong
    else:
        assert "PhaseMap last ran 46.0 h ago" in wrong


def test_a_night_that_only_wrote_another_market_is_still_a_run(tmp_path):
    """Its after-close run publishes the ASX on the day (22 Dec 2026), and a
    nightly landing before midnight leaves that file alone: 46 h untouched here."""
    then, files = _files()
    then["public/data/phasemap/asx/latest.json"] = {"run_date": "2026-10-08", "as_of": "2026-10-08"}
    del files["public/data/phasemap/asx/latest.json"]
    files["public/data/phasemap/crypto/latest.json"] = {"run_date": "2026-10-08", "as_of": "2026-10-07"}
    text = _status(_repo(tmp_path, then, files), "2026-10-09T10:00:00+11:00")
    assert "PhaseMap" not in _verdict(text)[0]
    assert "last ran Thu 08 Oct 17:20" in text
    assert "; bars to asx 2026-10-08, nasdaq ?, crypto 2026-10-07" in text


def test_ignition_crypto_stale_badge_waits_for_its_cron_before_it_is_wrong(tmp_path):
    def edit(then, files):
        files["public/data/ignition/crypto.json"]["last_closed_bar"] = "2026-10-06"
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    wrong, waiting = _verdict(_run(tmp_path / "a", now="2026-10-08T17:30:00+11:00", edit=edit))   # 06:30 UTC
    assert "ignition crypto is STALE" in waiting and "ignition crypto" not in wrong
    wrong, _ = _verdict(_run(tmp_path / "b", now="2026-10-08T19:30:00+11:00", edit=edit))         # 08:30 UTC
    assert "ignition crypto is STALE" in wrong


@pytest.mark.parametrize("market", ["crypto", "asx", "nasdaq"])
def test_a_missing_ignition_file_is_named_not_skipped(tmp_path, market):
    def edit(then, files):
        del files[f"public/data/ignition/{market}.json"]
    wrong, _ = _verdict(_run(tmp_path, edit=edit))
    assert f"ignition {market}: file missing" in wrong


def test_a_shallow_clone_is_deepened_when_the_book_window_needs_it(tmp_path):
    then, files = _files()
    src = _repo(tmp_path, then, files)
    shallow = tmp_path / "shallow"
    _git("clone", "-q", "--depth", "1", "--no-local", f"file://{src}", str(shallow))
    text = _status(shallow, NOW, rev=None)          # the default: origin/main, fetched
    assert "too shallow" not in text
    assert "OPENED ADP" in text and "phasemap: run_date 2026-10-08, last ran Thu 08 Oct 17:20" in text


@pytest.mark.parametrize("bad", ["public/data/funnel_history.json", "journal/vivek_bot_book.asx.json"])
def test_one_unreadable_file_costs_one_section_not_the_report(tmp_path, bad):
    then, files = _files()
    repo = _repo(tmp_path, then, files)
    (repo / bad).write_text("{not json", encoding="utf-8")
    _commit(repo, {}, "2026-10-08T17:21:00+11:00")
    out = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(repo), "--rev", "HEAD",
                          "--now", NOW], capture_output=True, text=True, env=GIT_ENV)
    assert out.returncode == 0
    assert "== VERDICT FROM REPO DATA" in out.stdout and "could not read a section" in out.stdout
    assert "== CONFLUENCE" in out.stdout
