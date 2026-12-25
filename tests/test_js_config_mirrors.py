"""Every config value the browser carries as a literal is pinned to config (REFINE200 #126).

The pages cannot import scanner/config.py, so a handful of rule numbers live
in the shipped JS as OFFLINE FALLBACKS: what journal.js prices a trade with,
what chart.js costs a leg at, what the stalled strip calls a time-stop, what a
row's exit ladder reads when its own plan carries no `scale`, what PhaseMap's
ILLIQUID copy names as the floor. Each is overridden by bot_rules.json or by
the row's own field when those arrive -- which is exactly why nobody sees a
fallback drift: it only renders when the fetch failed, the moment the reader
is least able to check it (TOP100 #34, the mirror that drifted for months).

tests/test_close_ceiling_parity.py already pins the cap and the notional;
tests/test_backtest_truth.py pins the FX rate. This file pins the rest. Each
literal is parsed out of the SHIPPED file (never re-typed here) and compared to
the config value it mirrors, so moving either side alone fails with both
numbers in the message.
"""

import json
import pathlib
import re

import pytest

from phasemap.config import CONFIG as PM_CONFIG
from scanner import config

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "public" / "js"


def _src(name):
    return (JS / name).read_text(encoding="utf-8")


def _js_value(literal):
    """A JS number / array / flat object literal -> the Python value.

    Object keys are bare identifiers in the source ({ asx: 2, default: 5 });
    quoting them is the only change needed for json to read the rest."""
    quoted = re.sub(r"([{,]\s*)([A-Za-z_$][\w$]*)\s*:", r'\1"\2":', literal)
    return json.loads(quoted)


def _decl(src, name, where):
    """The literal assigned to `name` by its one `const|let NAME = ...;` line."""
    found = re.findall(rf"(?:const|let|var)\s+{name}\s*=\s*([^;]+);", src)
    assert len(found) == 1, f"{where}: expected one declaration of {name}, got {found}"
    return _js_value(found[0].strip())


def _num_eq(js, py):
    """Numbers compare by value (JS 2 == config 2.0); dicts/lists recurse."""
    if isinstance(py, dict):
        assert isinstance(js, dict) and set(js) == set(py), (js, py)
        return all(_num_eq(js[k], py[k]) for k in py)
    if isinstance(py, (list, tuple)):
        assert isinstance(js, list) and len(js) == len(py), (js, py)
        return all(_num_eq(a, b) for a, b in zip(js, py))
    return float(js) == float(py)


# -- journal.js: the fallback rulebook ------------------------------------------

@pytest.mark.parametrize("name, value", [
    ("EQUITY", lambda: config.VIVEK_BOT_ACCOUNT_EQUITY),
    ("RISK_PCT", lambda: config.VIVEK_BOT_RISK_PCT),
    ("LEVERAGE", lambda: config.VIVEK_BOT_LEVERAGE),
    ("SCALE", lambda: {"long": config.VIVEK_TP_SCALE_LONG,
                       "short": config.VIVEK_TP_SCALE_SHORT}),
    ("COMMISSION_BPS", lambda: config.VIVEK_COMMISSION_BPS),
    ("SLIPPAGE_BPS", lambda: config.VIVEK_SLIPPAGE_BPS),
    # the open table's time-stop countdown (owner item 8, 2026-11-02)
    ("MAX_HOLD_DAYS", lambda: config.VIVEK_BOT_MAX_HOLD_DAYS),
])
def test_journal_fallbacks_match_config(name, value):
    js = _decl(_src("journal.js"), name, "journal.js")
    py = value()
    assert _num_eq(js, py), (
        f"journal.js {name} = {js} but scanner/config.py says {py} -- the journal "
        "prices every trade with this whenever bot_rules.json fails to load")


def test_journal_market_calendars_match_config():
    """The time-stop countdown counts days held in each market's OWN calendar,
    as vivek_run does (`now` in config.MARKETS[m].timezone). A wrong zone
    moves the countdown a day around every market's midnight."""
    src = _src("journal.js")
    found = re.findall(r"const MARKET_TZ = (\{[^}]*\});", src)
    assert len(found) == 1, f"journal.js: expected one MARKET_TZ, got {found}"
    js = _js_value(found[0])
    py = {m: config.MARKETS[m].timezone for m in config.MARKETS}
    assert js == py, f"journal.js MARKET_TZ {js} but config.MARKETS timezones are {py}"


# -- the names a reader sees instead of the cycle codes (2026-12-25) --------------

def _rule_sets():
    found = re.findall(r"const RULE_SETS = (\[\n.*?\n  \]);", _src("util.js"), re.S)
    assert len(found) == 1, f"util.js: expected one RULE_SETS table, got {found}"
    return json.loads(found[0])


def test_every_cycle_tag_has_its_plain_name():
    """The pages print "the 24 Dec rules", never "hc4-4": util.js RULE_SETS is
    the one browser copy of config.VIVEK_BOT_CYCLES, in order, with the start
    days, and a sentence of its own on what changed."""
    js = _rule_sets()
    assert [row[:2] for row in js] == [list(row) for row in config.VIVEK_BOT_CYCLES], (
        f"util.js names the rules from {js}; config.VIVEK_BOT_CYCLES is {config.VIVEK_BOT_CYCLES}")
    for tag, _, what in js:
        assert re.fullmatch(r"[A-Z].{20,130}\.", what), f"{tag}: say what changed, in a sentence: {what!r}"
        assert not re.search(r"hc\d|w3-|PR-\d|\bR:R\b|cycle|cell|gate", what, re.I), f"{tag}: the engine's words: {what!r}"


def test_the_live_cycle_is_the_last_row_and_no_two_read_the_same():
    """A new VIVEK_BOT_CYCLE_TAG without its row here would reach the journal
    as a bare code, which is the thing the owner could not read."""
    tags = [t for t, _ in config.VIVEK_BOT_CYCLES]
    assert tags[-1] == config.VIVEK_BOT_CYCLE_TAG, (
        f"config trades cycle {config.VIVEK_BOT_CYCLE_TAG!r} but VIVEK_BOT_CYCLES ends at {tags[-1]!r}: "
        "add the new cycle to the END of that table and of util.js RULE_SETS")
    days = [d for _, d in config.VIVEK_BOT_CYCLES]
    assert len(set(tags)) == len(tags) and days == sorted(days), "the table is not in order, or names a cycle twice"
    # printed as "24 Dec": two sets on one day of the year would share a name
    assert len({d[5:] for d in days}) == len(days), f"two sets of rules would read the same: {days}"
    # the names already printed must go on meaning the same rules
    assert config.VIVEK_BOT_CYCLES[:5] == (("w3-1", "2026-08-02"), ("hc4-1", "2026-09-21"), ("hc4-2", "2026-11-02"),
                                           ("hc4-3", "2026-12-22"), ("hc4-4", "2026-12-24")), "rules that were already shown changed their day"


# -- the rules-exit list (NEXT100 #9) --------------------------------------------

_EXITS_DECL = re.compile(r"const\s+MECHANICAL_EXITS\s*=\s*(\[[^\]]*\])\s*;")


@pytest.mark.parametrize("name, copies", [("app.js", 2), ("journal.js", 1), ("status.js", 1)])
def test_rules_exit_fallbacks_match_config(name, copies):
    """Every MECHANICAL_EXITS literal is config.VIVEK_BOT_RULES_EXITS, in order.
    The pages count rules vs hand closes with bot_rules.json `rules_exits`;
    the literal is what they count with when that file is missing or older,
    which is exactly when nobody would notice it had drifted."""
    src = _src(name)
    found = _EXITS_DECL.findall(src)
    assert len(found) == copies, (
        f"{name}: expected {copies} MECHANICAL_EXITS fallback(s), got {found} -- re-point this test")
    for lit in found:
        assert json.loads(lit) == list(config.VIVEK_BOT_RULES_EXITS), (
            f"{name} falls back to MECHANICAL_EXITS = {lit} but VIVEK_BOT_RULES_EXITS is "
            f"{config.VIVEK_BOT_RULES_EXITS} -- offline, the page would split rules and hand "
            "closes differently from every other surface")
    code = re.sub(r"//[^\n]*", "", re.sub(r"/\*[\s\S]*?\*/", "", src))
    assert len(re.findall(r"\.rules_exits\b", code)) >= copies, (
        f"{name} no longer reads bot_rules.json rules_exits: the fallback would be the rule")


# chart.js's per-leg cost model (COMMISSION_BPS / SLIPPAGE_BPS / legCost) had
# no caller and was deleted in REFINE200 #94 -- hygiene.test.js pins it gone,
# so there is no chart mirror left to compare.


# -- the default exit ladder a row reads when it carries no `scale` -------------

DEFAULT_SCALE = re.compile(r"\.scale\s*\|\|\s*(\[[0-9.,\s]+\])\)")


# -- app.js: which coverage figure the deck shows and when it goes amber ----------

@pytest.mark.parametrize("name, value", [
    # owner, 2026-12-24 (his number 10): the ASX reads coverage over the lines
    # a feed can price and goes amber under 95
    ("COVERAGE_PRICEABLE_AMBER_PCT", lambda: config.SCAN_COVERAGE_PRICEABLE_AMBER_PCT),
    # every other market, and a file from before the priceable keys
    ("COVERAGE_LOW_PCT", lambda: config.SCAN_COVERAGE_LOW_PCT),
    ("COVERAGE_MIN_UNIVERSE", lambda: config.SCAN_COVERAGE_MIN_UNIVERSE),
])
def test_deck_coverage_numbers_match_config(name, value):
    src = _src("app.js")
    js, py = _decl(src, name, "app.js"), value()
    assert _num_eq(js, py), (
        f"app.js {name} = {js} but scanner/config.py says {py}: the deck's coverage "
        f"pill would judge a scan by another number than the one the owner set")
    # ...and the function that judges carries no number of its own
    body = src[src.index("function scanCoverage("):src.index("function renderFreshness(")]
    # (a comparison with 0 is a "has any" test, not a threshold)
    assert not re.search(r"[<>]=?\s*(?!0\b)\d", body), "scanCoverage compares against a typed number"


@pytest.mark.parametrize("name", ["app.js", "chart.js"])
def test_the_default_exit_ladder_is_the_long_scale(name):
    found = DEFAULT_SCALE.findall(_src(name))
    assert found, f"{name}: no `... .scale || [..])` default ladder found -- re-point this test"
    for lit in found:
        assert _num_eq(_js_value(lit), config.VIVEK_TP_SCALE_LONG), (
            f"{name} defaults a row's exit ladder to {lit} but VIVEK_TP_SCALE_LONG is "
            f"{config.VIVEK_TP_SCALE_LONG} -- a row without its own scale would show "
            "booking percentages the bot does not use")


# -- stalled.js: the time-stop the strip frames its decision around -------------

def test_stalled_time_stop_fallback_matches_config():
    src = _src("stalled.js")
    found = re.findall(r"rules\.max_hold_days\s*:\s*(\d+)\s*;", src)
    assert len(found) == 1, f"stalled.js: expected one max_hold_days fallback, got {found}"
    assert int(found[0]) == int(config.VIVEK_BOT_MAX_HOLD_DAYS), (
        f"stalled.js falls back to a {found[0]}d time-stop but VIVEK_BOT_MAX_HOLD_DAYS is "
        f"{config.VIVEK_BOT_MAX_HOLD_DAYS}")


# -- PhaseMap's ILLIQUID copy names the floor the engine tags against -----------

@pytest.mark.parametrize("path", [
    "public/js/phasemap-shared.js",
    "public/phasemap.html",
])
def test_the_illiquid_floor_in_the_copy_is_the_engines(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    floors = re.findall(r"\$(\d+)k/day", text)
    assert floors, f"{path}: no '$Nk/day' floor in the ILLIQUID copy -- re-point this test"
    want = PM_CONFIG.turnover_floor / 1000
    assert all(float(f) == want for f in floors), (
        f"{path} tells the reader the ILLIQUID floor is ${floors}k/day but "
        f"phasemap/config.py turnover_floor is {PM_CONFIG.turnover_floor:,.0f}")


# -- functions/api/health.js: each stock market's stale line (NEXT100 #13) ------
# The site's alarm judges a stock market in its own session hours, off the same
# windows and the same line as scanner/watchdog.py. A Function cannot import
# config either, so its copies are pinned here, with both numbers on failure.

def _health_src():
    return (ROOT / "functions" / "api" / "health.js").read_text(encoding="utf-8")


def test_health_stale_line_is_the_watchdogs():
    js = _decl(_health_src(), "STOCK_STALE_SESSION_H", "health.js")
    py = config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H
    assert _num_eq(js, py), (
        f"health.js lists a stock market as stale past {js} session hours but "
        f"config.WATCHDOG_STOCK_SCAN_MAX_SESSION_H is {py} -- the lamp and the "
        "watchdog would disagree about the same market")


def test_health_session_windows_are_config_market_scan_windows():
    js = _decl(_health_src(), "SCAN_WINDOWS", "health.js")
    py = {m: list(v) for m, v in config.MARKET_SCAN_WINDOWS.items()}
    assert js == py, (
        f"health.js SCAN_WINDOWS {js} but config.MARKET_SCAN_WINDOWS is {py} -- "
        "session hours would be counted on a different clock than the scans run on")


def test_health_session_walk_is_the_watchdogs():
    from scanner import watchdog
    js = _decl(_health_src(), "SESSION_WALK_DAYS", "health.js")
    assert int(js) == int(watchdog.SESSION_WALK_DAYS), (js, watchdog.SESSION_WALK_DAYS)


# -- fx.js: the site's one AUD/USD reader (audit S5 ruling, 2026-12-02) ---------

@pytest.mark.parametrize("name, value", [
    ("FX_AUDUSD_FALLBACK", lambda: config.FX_AUDUSD_FALLBACK),
    ("FX_AUDUSD_SANITY_MIN", lambda: config.FX_AUDUSD_SANITY_MIN),
    ("FX_AUDUSD_SANITY_MAX", lambda: config.FX_AUDUSD_SANITY_MAX),
    ("FX_AUDUSD_STALE_DAYS", lambda: config.FX_AUDUSD_STALE_DAYS),
])
def test_fx_reader_matches_config(name, value):
    js = _decl(_src("fx.js"), name, "fx.js")
    py = value()
    assert _num_eq(js, py), (
        f"fx.js {name} = {js} but scanner/config.py says {py} -- the site would "
        "caption, sanity-check or fall back to a different AUD/USD rate than the "
        "reports do")


def test_system_page_fx_prose_is_config():
    """system.html states the FX fallback rate and the stale line in prose.
    They are config values (FX_AUDUSD_FALLBACK, FX_AUDUSD_STALE_DAYS) typed a
    second time, so they are pinned here: moving either in config without the
    page fails this, instead of leaving the page silently wrong."""
    html = (ROOT / "public" / "system.html").read_text(encoding="utf-8")
    m = re.search(r"back to the last good rate \(or ([0-9.]+), said so\)", html)
    assert m, "system.html no longer states the FX fallback rate where this pin looks"
    assert _num_eq(float(m.group(1)), config.FX_AUDUSD_FALLBACK), (
        f"system.html says the FX fallback is {m.group(1)} but config says "
        f"{config.FX_AUDUSD_FALLBACK}")
    m = re.search(r"a rate over\s+(\d+)\s+days? old is marked stale", html)
    assert m, "system.html no longer states the FX stale line where this pin looks"
    assert int(m.group(1)) == config.FX_AUDUSD_STALE_DAYS, (
        f"system.html says stale after {m.group(1)} days but config says "
        f"{config.FX_AUDUSD_STALE_DAYS}")


def test_the_word_list_sells_what_the_engine_sells_at_each_target():
    """The journal's word list explains the exit ladder in a sentence, for a
    reader who will not see the config (25 Dec 2026)."""
    first, second, third = (round(100 * x) for x in config.VIVEK_TP_SCALE_LONG)
    words = " ".join((ROOT / "public" / "journal.html").read_text(encoding="utf-8").split())
    assert (f"It sells {first}% of the trade at the first target, {second}% at the second and {third}% at the third, "
            f"and lets the last {100 - first - second - third}% run.") in words, (
        f"journal.html's word list gives another ladder than config's {config.VIVEK_TP_SCALE_LONG}")


@pytest.mark.parametrize("name", ["stalled.js", "app.js"])
def test_quiet_means_what_the_stale_probe_flags(name):
    """"Two weeks or more" and "less than half an R" are the probe's own two
    settings, typed as words."""
    assert (config.VIVEK_BOT_STALE_PROBE_DAYS, config.VIVEK_BOT_STALE_PROBE_MAX_ABS_R) == (14, 0.5), (
        "the probe's settings moved: reword what a quiet trade is in stalled.js and in the deck's book line (app.js)")
    src = _src(name).lower()
    assert "open for two weeks or more" in src and "less than half an r on what is still held" in src
