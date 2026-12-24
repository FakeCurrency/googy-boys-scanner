"""Coverage over the lines a feed can price (finding #106, 2026-12-22).

The ASX directory lists 208 codes no scan since August has priced (mostly RMBS
and bond trusts), so `coverage_pct` reads 90 on a perfect download, and a scan
missing 196 real names would still read 80 and trip neither low-coverage
warning. The scan now ALSO publishes `priceable`, `not_priceable` and
`coverage_priceable_pct`: the same coverage with those lines left out of the
denominator.

What these tests hold:

  * the figure on the real directory (22 Dec 2026, frozen in a fixture): 208
    left out, 1,848 of 1,856 with data, 99.6;
  * a line is left out only when it carries one of the two no-class labels AND
    has no price. The label alone would write off 120 lines that price, most of
    them funds; "no price" alone would write off the names an outage lost;
  * NOTHING ELSE MOVED: `coverage_pct` keeps its formula (the deck's amber
    pill read it until 24 Dec 2026, when the owner moved the ASX pill to the
    new figure with its own floor, config.SCAN_COVERAGE_PRICEABLE_AMBER_PCT;
    other markets and older files still read it; run.py's
    `!! LOW` line counts every line for itself before the scan), the universe
    is not filtered, a labelled line that prices is still scanned and still
    gets its row;
  * report only: nothing in the trade path reads the new keys.
"""

import ast
import json
import pathlib

import pandas as pd
import pytest

import scanner.vivek as vivek
from scanner import config, output, scan, universe

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "asx_coverage_2026-12-22.json"
NEW_KEYS = ("priceable", "not_priceable", "coverage_priceable_pct")


def _line(symbol, sector, suffix=".AX"):
    return {"symbol": symbol, "name": f"{symbol} Ltd", "sector": sector,
            "yf": f"{symbol}{suffix}"}


def _frame():
    idx = pd.date_range(end="2024-01-02", periods=30, freq="D")
    return pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0,
                         "Close": 100.0, "Volume": 1_000_000.0}, index=idx)


def _scan(market, uni, with_frames):
    return scan.scan_vivek_market(market, universe=uni, progress=False,
                                  frames={t: _frame() for t in with_frames})


def _real_directory():
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    uni = [_line(sym, fx["sectors"][sec]) for sym, sec, _ in fx["lines"]]
    priced = {f"{sym}.AX" for sym, _, has_price in fx["lines"] if has_price}
    return fx, uni, priced


# ── the rule ─────────────────────────────────────────────────────────────────

def test_the_two_no_class_labels_are_the_whole_set():
    # A wider set forgives more missing lines without anyone deciding to. A
    # blank sector is every NASDAQ and crypto line: it must never be in here.
    assert universe.NO_CLASS_SECTORS == frozenset({"not applic", "class pend"})
    assert "" not in universe.NO_CLASS_SECTORS


@pytest.mark.parametrize("sector, has_price, left_out", [
    ("Not Applic", False, True),       # an RMBS trust, a bond line
    ("Class Pend", False, True),       # a code whose class is still pending
    ("  NOT APPLIC ", False, True),    # the label, however the directory cases it
    ("Not Applic", True, False),       # a fund that prices: counted, scanned
    ("Class Pend", True, False),       # a new listing that prices
    ("Materials", False, False),       # a suspended miner: MISSING, not excused
    ("", False, False),                # NASDAQ / crypto line with no price
    (None, False, False),
])
def test_only_a_no_class_line_with_no_price_is_left_out(sector, has_price, left_out):
    uni = [_line("AAA", sector)]
    priced = {"AAA.AX"} if has_price else set()
    assert universe.not_priceable(uni, priced) == (["AAA"] if left_out else [])


def test_left_out_lines_keep_directory_order_and_read_any_container():
    uni = [_line("ZZZ", "Not Applic"), _line("BHP", "Materials"),
           _line("AAA", "Class Pend"), _line("ETF", "Not Applic")]
    frames = {"ETF.AX": object(), "BHP.AX": object()}        # a dict of frames works
    assert universe.not_priceable(uni, frames) == ["ZZZ", "AAA"]
    assert universe.not_priceable([], frames) == []
    assert universe.not_priceable(None, frames) == []


# ── the real directory ───────────────────────────────────────────────────────

def test_the_real_asx_directory_reads_99_6_not_90():
    fx, uni, priced = _real_directory()
    assert (len(uni), len(priced)) == (2064, 1848)
    assert fx["published"]["coverage_pct"] == 90               # what the site said
    left = universe.not_priceable(uni, priced)
    assert len(left) == 208
    priceable = len(uni) - len(left)
    with_data = sum(1 for u in uni if u["yf"] in priced)
    assert (with_data, priceable) == (1848, 1856)
    assert round(100 * with_data / priceable, 1) == 99.6


def test_the_real_directory_shows_why_the_label_alone_must_never_drop_a_line():
    _fx, uni, priced = _real_directory()
    labelled = [u for u in uni
                if u["sector"].strip().lower() in universe.NO_CLASS_SECTORS]
    assert len(labelled) == 328
    funds_that_price = {u["symbol"] for u in labelled if u["yf"] in priced}
    assert len(funds_that_price) == 120                        # 113 + 7
    left = set(universe.not_priceable(uni, priced))
    assert not (left & funds_that_price)
    assert not any(u["yf"] in priced for u in uni if u["symbol"] in left)
    # ...and the eight ordinary companies with no price still count as missing.
    still_missing = sorted(u["symbol"] for u in uni
                           if u["yf"] not in priced and u["symbol"] not in left)
    assert still_missing == ["ABC", "DNK", "MBM", "NCR", "PRL", "SCW", "SGL", "VIP"]


def test_the_new_figure_shows_a_loss_the_two_old_warnings_cannot():
    # The reason for the second figure. Take 196 real companies out of the
    # healthy scan: the every-line figure still reads 80, so neither warning
    # fires (run.py's sum is the floor below, the deck's the rounded one).
    _fx, uni, priced = _real_directory()
    companies = [u["yf"] for u in uni if u["yf"] in priced
                 and u["sector"].strip().lower() not in universe.NO_CLASS_SECTORS]
    low = config.SCAN_COVERAGE_LOW_PCT

    def reads(lost):
        have = priced - set(companies[:lost])
        left = universe.not_priceable(uni, have)
        return (100 * len(have) // len(uni), round(100 * len(have) / len(uni)),
                round(100 * len(have) / (len(uni) - len(left)), 1))

    log_pct, deck_pct, figure = reads(196)
    assert log_pct >= low and deck_pct >= low                  # nobody is told
    assert figure == 89.0                                      # against 99.6
    assert reads(197)[0] < low                                 # ...one more and the log says so


# ── the payload ──────────────────────────────────────────────────────────────

_FIVE = [_line("BHP", "Materials"), _line("ETF1", "Not Applic"),
         _line("DEBT1", "Not Applic"), _line("PEND", "Class Pend"),
         _line("SUSP", "Materials")]


def test_payload_carries_the_figure_beside_an_unchanged_coverage_pct():
    out = _scan("asx", _FIVE, ["BHP.AX", "ETF1.AX"])
    # unchanged: every line counts, exactly as before
    assert out["universe_size"] == 5 and out["downloaded"] == 2
    assert out["coverage_pct"] == 40
    assert out["funnel"]["universe"] == 5 and out["funnel"]["with_data"] == 2
    # new: DEBT1 and PEND are left out, SUSP is a real miss
    assert out["not_priceable"] == 2
    assert out["priceable"] == 3
    assert out["coverage_priceable_pct"] == 66.7
    assert out["priceable"] + out["not_priceable"] == out["universe_size"]
    # additive, like `funnel` and `errors`: no schema bump
    assert out["schema_version"] == config.VIVEK_SCHEMA_VERSION


def test_a_no_class_line_that_prices_is_still_scanned_and_still_gets_its_row(monkeypatch):
    sig = {"direction": "long", "close": 100.0, "level_tf": "weekly", "level": 99.0,
           "at_level": True, "reaction": "bounce", "structure": 0.8, "confluence": False}
    plan = {"armed": True, "entry": 103.0, "stop": 99.0, "tp1": 109.0, "tp2": 111.0,
            "tp3": 115.0, "scale": [0.25, 0.50, 0.15], "risk": 4.0, "rr": 2.0,
            "entry_trigger": "reclaim", "trigger_bar": "2024-01-02"}
    monkeypatch.setattr(vivek, "evaluate", lambda df, **kw: dict(sig))
    monkeypatch.setattr(vivek, "score_and_grade", lambda s: (8, "A+", ["CHIP"]))
    monkeypatch.setattr(vivek, "build_plans", lambda df, s, **kw: {"1W": dict(plan)})
    monkeypatch.setattr(vivek, "build_markers", lambda plans: {})
    monkeypatch.setattr(vivek, "build_detail", lambda s, lv: {})
    monkeypatch.setattr(vivek, "narrative", lambda *a, **k: "n/a")
    monkeypatch.setattr(vivek, "entry_types", lambda s: ["reclaim"])
    out = _scan("asx", _FIVE, ["BHP.AX", "ETF1.AX"])
    assert out["scanned"] == 2
    assert set(out["prices"]) == {"BHP", "ETF1"}
    assert {r["symbol"] for r in out["results"]} == {"BHP", "ETF1"}


@pytest.mark.parametrize("market, suffix", [("nasdaq", ""), ("crypto", "-USD")])
def test_a_market_with_no_such_label_reads_the_plain_figure(market, suffix):
    uni = [_line(s, "", suffix) for s in ("AAA", "BBB", "CCC")]
    out = _scan(market, uni, [f"AAA{suffix}"])
    assert out["not_priceable"] == 0
    assert out["priceable"] == out["universe_size"] == 3
    assert out["coverage_pct"] == 33
    assert out["coverage_priceable_pct"] == 33.3


def test_an_outage_reads_as_an_outage():
    # ten companies and two debt lines; half the companies lost: 50%, where
    # the every-line figure says 42 and a healthy day would have said 83.
    uni = ([_line(f"C{i}", "Materials") for i in range(10)]
           + [_line("DEBT1", "Not Applic"), _line("DEBT2", "Not Applic")])
    out = _scan("asx", uni, [f"C{i}.AX" for i in range(5)])
    assert out["coverage_priceable_pct"] == 50.0
    assert out["coverage_pct"] == 42
    assert (out["priceable"], out["not_priceable"]) == (10, 2)


def test_known_limit_a_fund_lost_with_a_cold_cache_is_left_out_too():
    # The rule keeps no memory, so a fund that priced yesterday and has no
    # frame now (Yahoo dropped it AND the frame cache is cold) is left out and
    # the figure reads high: 1.4 points on the worst real scan (26 Oct 2026,
    # 83.4 against 82.0). Pinned so a change to that trade-off is a decision
    # and not an accident.
    uni = [_line("BHP", "Materials"), _line("RIO", "Materials"),
           _line("FUND", "Not Applic")]
    yesterday = _scan("asx", uni, ["BHP.AX", "RIO.AX", "FUND.AX"])
    today = _scan("asx", uni, ["BHP.AX"])
    assert (yesterday["priceable"], yesterday["coverage_priceable_pct"]) == (3, 100.0)
    assert (today["priceable"], today["not_priceable"]) == (2, 1)
    assert today["coverage_priceable_pct"] == 50.0


def test_known_limit_at_its_worst_is_six_points():
    # Every labelled line that prices lost at once, and nothing else: the figure
    # misses all of it. That is the most it can read high on this directory, and
    # why `coverage_pct` and `from_cache` stay published beside it.
    _fx, uni, priced = _real_directory()
    have = {u["yf"] for u in uni if u["yf"] in priced
            and u["sector"].strip().lower() not in universe.NO_CLASS_SECTORS}
    assert len(priced) - len(have) == 120
    left = universe.not_priceable(uni, have)
    figure = round(100 * len(have) / (len(uni) - len(left)), 1)
    truth = round(100 * len(have) / 1856, 1)
    assert (figure, truth) == (99.5, 93.1)


def test_empty_inputs_never_divide_by_zero():
    out = _scan("asx", [_line("DEBT1", "Not Applic")], [])
    assert (out["priceable"], out["not_priceable"]) == (0, 1)
    assert out["coverage_priceable_pct"] == 0.0 and out["coverage_pct"] == 0


def test_the_site_file_carries_the_three_keys():
    out = _scan("asx", _FIVE, ["BHP.AX", "ETF1.AX"])
    pub = scan.published(out, "asx", {}, {})
    summary, detail = output.split_vivek(pub)
    for key in NEW_KEYS:
        assert pub[key] == out[key] and summary[key] == out[key]
        assert key not in detail


def test_the_scan_log_says_how_many_lines_were_left_out(capsys):
    _scan("asx", _FIVE, ["BHP.AX", "ETF1.AX"])
    line = ("  priceable: 2/3 lines have data (66.7%); 2 of 5 left out "
            "(filed Not Applic or Class Pend, no data) [asx]")
    printed = capsys.readouterr().out
    assert line in printed.splitlines()
    assert line.isascii()


def test_the_scan_log_line_is_true_where_every_line_has_a_blank_class(capsys):
    # On 22 Dec 2026 25 of 201 coins had no data, and every coin's class is
    # blank: a line saying "0 of 201 carry no industry class and no price" would
    # have been false. Those 25 count as missing, so the line may only name the
    # two labels that do get a line left out.
    uni = [_line(s, "", "-USD") for s in ("AAA", "BBB", "CCC")]
    _scan("crypto", uni, ["AAA-USD"])
    printed = capsys.readouterr().out
    assert ("  priceable: 1/3 lines have data (33.3%); 0 of 3 left out "
            "(filed Not Applic or Class Pend, no data) [crypto]") in printed.splitlines()
    assert "industry class" not in printed


# ── report only: the fences ──────────────────────────────────────────────────

def _names_used(path, strings=True):
    """Every identifier and attribute a Python file uses (a definition's own
    name is not a use) and, unless ``strings`` is off, every string constant,
    which is how a payload key is read."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif strings and isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.add(node.value)
        elif isinstance(node, ast.alias):
            out.add(node.name.rsplit(".", 1)[-1])
    return out


def test_the_fence_detector_sees_a_key_read_an_import_and_a_call(tmp_path):
    # The two fences below pass on silence, so prove the detector can hear.
    src = tmp_path / "reader.py"
    src.write_text("from scanner.universe import not_priceable\n"
                   "def f(vk, u):\n"
                   "    if vk['coverage_priceable_pct'] < 95:\n"
                   "        return vk.get('priceable'), u.NO_CLASS_SECTORS\n",
                   encoding="utf-8")
    seen = _names_used(src)
    assert {"coverage_priceable_pct", "priceable", "NO_CLASS_SECTORS",
            "not_priceable"} <= seen
    calls_only = _names_used(src, strings=False)
    assert "not_priceable" in calls_only and "NO_CLASS_SECTORS" in calls_only
    assert "coverage_priceable_pct" not in calls_only


def test_nothing_that_decides_a_trade_reads_the_figure():
    # Strict on purpose: a key read as a string AND the same word used as a
    # name both count, so a figure handed to the broker as a same-named
    # argument is caught too. A local that merely shares a name (`priceable`)
    # trips this as well: rename the local, do not loosen the fence.
    # The deck's amber floor (24 Dec 2026, his number 10) is display only too.
    banned = set(NEW_KEYS) | {"NO_CLASS_SECTORS", "SCAN_COVERAGE_PRICEABLE_AMBER_PCT"}
    paths = sorted((ROOT / "scanner" / "broker").glob("*.py"))
    paths += [ROOT / "scanner" / n for n in (
        "vivek.py", "conviction.py", "confluence_alert.py", "grading.py",
        "vivek_journal.py", "time_stop.py")]
    names = {p.name for p in paths}
    assert {"vivek_bot.py", "vivek_run.py", "vivek_guard.py", "kill_switch.py"} <= names
    for path in paths:
        hit = banned & _names_used(path)
        assert not hit, f"{path.relative_to(ROOT)} reads {sorted(hit)}: report only"


def test_only_the_scan_counts_with_it_and_only_one_function_reads_the_labels():
    # not_priceable() is a count. If the loader, the download list or a second
    # caller starts using it (or the label set), lines are being CHOSEN by it:
    # that is the label drop this design refused (120 labelled lines price).
    # Calls and imports only: a display that reads the payload KEY of the same
    # name is not a caller.
    callers = sorted(p.relative_to(ROOT).as_posix()
                     for p in (ROOT / "scanner").rglob("*.py")
                     if "not_priceable" in _names_used(p, strings=False))
    assert callers == ["scanner/scan.py"]
    # The label set is named in its own module and nowhere else under scanner/:
    # a download list or a runner that imported it would be choosing lines by
    # label without ever calling not_priceable().
    label_users = sorted(p.relative_to(ROOT).as_posix()
                         for p in (ROOT / "scanner").rglob("*.py")
                         if "NO_CLASS_SECTORS" in _names_used(p, strings=False))
    assert label_users == ["scanner/universe.py"]
    tree = ast.parse((ROOT / "scanner" / "universe.py").read_text(encoding="utf-8"))
    readers = set()
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(isinstance(n, ast.Name) and n.id == "NO_CLASS_SECTORS"
                   for n in ast.walk(fn)):
                readers.add(fn.name)
    assert readers == {"not_priceable"}


def test_the_loader_hands_back_every_no_class_line(tmp_path, monkeypatch):
    monkeypatch.setattr(universe, "UNIVERSE_CACHE_DIR", tmp_path)   # never the real one
    listed = [_line(f"S{i}", "Not Applic" if i % 3 == 0 else
                    "Class Pend" if i % 3 == 1 else "Materials") for i in range(450)]
    monkeypatch.setattr(universe, "_fetch_asx_listed", lambda suffix: list(listed))
    got = universe.load_universe("asx", full=True)
    assert got == listed
    assert universe._load_universe_cache("asx") == listed            # the snapshot too


def test_the_decks_amber_floor_is_read_by_no_python_at_all():
    # 24 Dec 2026, his number 10: the deck shows the priceable figure on the
    # ASX and goes amber under this floor. The number lives in config and is
    # mirrored into app.js (tests/test_js_config_mirrors.py). No scanner or
    # script module reads it: run.py's "!! LOW" still counts every line against
    # SCAN_COVERAGE_LOW_PCT, and `coverage_pct` keeps its formula (above).
    assert config.SCAN_COVERAGE_PRICEABLE_AMBER_PCT == {"asx": 95}
    assert config.SCAN_COVERAGE_LOW_PCT == 80
    readers = sorted(
        p.relative_to(ROOT).as_posix()
        for d in ("scanner", "scripts", "phasemap")
        for p in (ROOT / d).rglob("*.py")
        if p.name != "config.py"
        and "SCAN_COVERAGE_PRICEABLE_AMBER_PCT" in _names_used(p))
    assert readers == []
