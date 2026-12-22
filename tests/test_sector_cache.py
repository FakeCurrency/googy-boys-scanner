"""Sector cache (Fix-10 #10, 2026-07-26) — target selection + cache I/O.

Network fetches are NOT tested (best-effort path); these pin the pure logic:
missing-only selection, best-grade-first ordering, the per-run cap, and the
atomic dual-file write.

SINCE 2026-07-28 THIS IS A SIGNAL PATH (owner-authorised — REFINEMENTS #38).
vivek_run merges the cache into the rows decide() sees, so the per-sector
correlation cap (3 then, 6 since 2026-09-27) finally binds on NASDAQ, whose universe file carries no sectors
at all. A wrong sector here now changes which trades get taken. The
sector_map_for / enrich_rows tests at the bottom cover that wiring; the rule
they enforce is that enrichment only ever WRITES INTO A BLANK FIELD.
"""

import json
import os
import pathlib
import subprocess
import sys

import pytest
import yaml

from scanner import sectorcache

WORKFLOWS = pathlib.Path(__file__).resolve().parents[1] / ".github" / "workflows"


@pytest.fixture()
def cache_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(sectorcache, "CACHE_FILE", tmp_path / "sector_map.json")
    monkeypatch.setattr(sectorcache, "PUBLIC_FILE", tmp_path / "public_sector_map.json")
    return tmp_path


def test_cache_roundtrip_writes_both_files(cache_paths):
    sectorcache.save_cache({"nasdaq:AAPL": {"sector": "Technology", "ts": "t"}})
    assert sectorcache.load_cache()["nasdaq:AAPL"]["sector"] == "Technology"
    assert json.loads((cache_paths / "public_sector_map.json").read_text())["nasdaq:AAPL"]["sector"] == "Technology"


def test_corrupt_cache_loads_empty(cache_paths):
    (cache_paths / "sector_map.json").write_text("{broken")
    assert sectorcache.load_cache() == {}


def test_targets_skip_already_cached():
    symbols = [(0, "nasdaq", "AAPL"), (0, "nasdaq", "NVDA")]
    cache = {"nasdaq:AAPL": {"sector": "Technology", "ts": "t"}}
    assert sectorcache._targets(symbols, cache, 40) == [("nasdaq", "NVDA")]


def test_targets_best_grade_first_and_capped():
    symbols = [(3, "nasdaq", "WWW"), (0, "nasdaq", "AAA"), (1, "nasdaq", "BBB"), (2, "nasdaq", "CCC")]
    assert sectorcache._targets(symbols, {}, 2) == [("nasdaq", "AAA"), ("nasdaq", "BBB")]


def test_targets_empty_sector_entry_refetches():
    # an entry that failed before (empty sector) must be retried, not skipped
    cache = {"nasdaq:AAPL": {"sector": "", "ts": "t"}}
    assert sectorcache._targets([(0, "nasdaq", "AAPL")], cache, 40) == [("nasdaq", "AAPL")]


def test_scan_symbols_only_sectorless(tmp_path, monkeypatch):
    scan = {"results": [
        {"symbol": "BHP", "grade": "A+", "sector": "Materials"},   # has sector -> excluded
        {"symbol": "NVDA", "grade": "A+", "sector": ""},
        {"symbol": "AAPL", "grade": "WATCH"},                       # missing key counts as sectorless
    ]}
    p = tmp_path / "x_vivek.json"
    p.write_text(json.dumps(scan))
    monkeypatch.setattr(sectorcache, "ROOT", tmp_path)
    monkeypatch.setattr(sectorcache, "_SCAN_FILES", [("nasdaq", "x_vivek.json")])
    got = sectorcache._scan_symbols()
    assert (0, "nasdaq", "NVDA") in got
    assert (3, "nasdaq", "AAPL") in got
    assert all(s != "BHP" for _, _, s in got)


def test_scan_symbols_puts_open_positions_ahead_of_everything(tmp_path, monkeypatch):
    """A HELD sector-less name is the worst one to leave uncovered.

    It occupies a slot but is exempt from the per-sector cap it should be
    filling, and before this it was invisible to the fetch list entirely — the
    list was built from scan results only, so a holding that had dropped out of
    the scan could never get a sector. Three NASDAQ positions were in exactly
    that state.
    """
    monkeypatch.setattr(sectorcache, "ROOT", tmp_path)
    monkeypatch.setattr(sectorcache, "_SCAN_FILES", [("nasdaq", "x_vivek.json")])
    (tmp_path / "x_vivek.json").write_text(json.dumps(
        {"results": [{"symbol": "NVDA", "grade": "A+"}]}))
    (tmp_path / "journal").mkdir()
    (tmp_path / "journal" / "vivek_bot_book.json").write_text(json.dumps({"open": [
        {"symbol": "MDB", "market": "nasdaq"},                      # held, no sector
        {"symbol": "AAPL", "market": "nasdaq", "sector": "Technology"},   # already has one
        {"symbol": "XLM", "market": "crypto"},                      # no scan file -> skipped
        {"symbol": "NVDA", "market": "nasdaq"},                     # also in the scan
    ]}))
    got = sectorcache._scan_symbols()
    assert got[0] == (-1, "nasdaq", "MDB")          # rank -1 beats every scan grade
    assert (-1, "nasdaq", "NVDA") in got            # book entry wins the dedupe...
    assert (0, "nasdaq", "NVDA") not in got         # ...and the scan row is not doubled
    assert all(s != "AAPL" for _, _, s in got)
    assert all(m != "crypto" for _, m, _ in got)


def test_scan_symbols_survives_a_corrupt_book(tmp_path, monkeypatch):
    monkeypatch.setattr(sectorcache, "ROOT", tmp_path)
    monkeypatch.setattr(sectorcache, "_SCAN_FILES", [("nasdaq", "x_vivek.json")])
    (tmp_path / "x_vivek.json").write_text(json.dumps(
        {"results": [{"symbol": "NVDA", "grade": "A+"}]}))
    (tmp_path / "journal").mkdir()
    (tmp_path / "journal" / "vivek_bot_book.json").write_text("{ truncated")
    assert sectorcache._scan_symbols() == [(0, "nasdaq", "NVDA")]


# ── the signal path: cache -> the rows decide() sees ─────────────────────────

CACHE = {
    "nasdaq:AAPL": {"sector": "Technology", "ts": "t"},
    "nasdaq:MDB": {"sector": "Technology", "ts": "t"},
    "nasdaq:BROKE": {"sector": "", "ts": "t"},       # failed fetch
    "asx:BHP": {"sector": "Materials", "ts": "t"},
}


def test_sector_map_for_is_per_market_and_upper_cased():
    m = sectorcache.sector_map_for("nasdaq", CACHE)
    assert m == {"AAPL": "Technology", "MDB": "Technology"}
    assert sectorcache.sector_map_for("asx", CACHE) == {"BHP": "Materials"}
    # A blank sector is dropped, not returned as "" — callers treat "present"
    # as "usable", and a key mapping to "" would read as a hit that fills
    # nothing.
    assert "BROKE" not in m


def test_sector_map_for_unknown_market_is_empty():
    assert sectorcache.sector_map_for("crypto", CACHE) == {}


def test_enrich_rows_fills_only_blank_sectors():
    rows = [{"symbol": "AAPL"},                              # blank -> filled
            {"symbol": "MDB", "sector": ""},                 # blank -> filled
            {"symbol": "NVDA"},                              # not in cache -> left
            {"symbol": "BHP", "sector": "Materials"}]        # already set -> untouched
    assert sectorcache.enrich_rows(rows, "nasdaq", CACHE) == 2
    assert rows[0]["sector"] == "Technology"
    assert rows[1]["sector"] == "Technology"
    assert "sector" not in rows[2]
    assert rows[3]["sector"] == "Materials"


def test_a_sector_shipped_with_the_universe_always_wins_over_the_cache():
    # ASX ships GICS sectors on the universe rows; the cache is best-effort
    # Yahoo data. If the two ever disagree the universe is the better source,
    # and silently overwriting it would change which trades get taken.
    rows = [{"symbol": "BHP", "sector": "Metals & Mining"}]
    assert sectorcache.enrich_rows(rows, "asx", CACHE) == 0
    assert rows[0]["sector"] == "Metals & Mining"


def test_enrich_rows_degrades_to_a_no_op_rather_than_clearing_sectors():
    # An empty/absent cache must leave everything exactly as it was — the
    # failure mode to avoid is blanking sectors that were already right, which
    # would silently switch the per-sector cap OFF for those rows.
    rows = [{"symbol": "BHP", "sector": "Materials"}, {"symbol": "AAPL"}]
    assert sectorcache.enrich_rows(rows, "nasdaq", {}) == 0
    assert sectorcache.enrich_rows(rows, "crypto", CACHE) == 0
    assert sectorcache.enrich_rows([], "nasdaq", CACHE) == 0
    assert sectorcache.enrich_rows(rows, "", CACHE) == 0
    assert rows == [{"symbol": "BHP", "sector": "Materials"}, {"symbol": "AAPL"}]


def test_enriched_rows_make_the_sector_cap_bind():
    """End to end, because this is the whole point of REFINEMENTS #38.

    Same seven NASDAQ setups, all Technology -- one more than the cap (6 since
    2026-09-27; this was four against a cap of 3). Un-enriched they are exempt
    from the correlation cap and all seven get taken; enriched, six get in.
    """
    from scanner.broker import vivek_bot as vb

    # One more same-sector setup than the cap allows, or the cap never binds
    # and the "enriched" half of this test proves nothing.
    SYMS = ("AAPL", "MDB", "MSFT", "NVDA", "AMD", "AVGO", "ORCL")

    def _rows():
        return [{"symbol": s, "dir": "LONG", "grade": "A+", "price": 100.0,
                 "entry_types": ["reclaim"],
                 "plans": {"1W": {"armed": True, "entry_trigger": "reclaim",
                                  "entry": 100.0, "stop": 96.0, "tp1": 106.0,
                                  "tp2": 112.0, "tp3": 120.0, "rr": 3.0,
                                  "scale": [0.25, 0.50, 0.15]}}}
                for s in SYMS]

    blind = vb.decide(_rows(), equity=150_000, market="nasdaq", open_book=[])
    assert len(blind["plans"]) == 7                       # today's bug, pinned
    assert blind["summary"]["sector_coverage"] == 0.0

    rows = _rows()
    cache = {f"nasdaq:{s}": {"sector": "Technology", "ts": "t"} for s in SYMS}
    assert sectorcache.enrich_rows(rows, "nasdaq", cache) == 7
    seeing = vb.decide(rows, equity=150_000, market="nasdaq", open_book=[])
    assert len(seeing["plans"]) == 6
    assert seeing["summary"]["skip_reasons"]["sector_cap"] == 1
    assert seeing["summary"]["sector_coverage"] == 1.0


# ── the other failure: a sector that is present but from the wrong taxonomy ──

def test_diverging_reports_a_taxonomy_split_it_must_not_repair():
    """The live case, pinned. Both are financials; the cap sees three buckets.

    SUN/AFG were opened carrying Yahoo-style labels; the ASX universe ships
    GICS and says 'Financials' for the same two symbols. Left alone, the cap
    permits 3 Financials + 3 Insurance + 3 Financial Services. Repairing it
    changes which trades get taken, so this function REPORTS and stops.
    """
    positions = [{"symbol": "SUN", "sector": "Insurance"},
                 {"symbol": "AFG", "sector": "Financial Services"},
                 {"symbol": "CCP", "sector": "Financials"}]
    rows = [{"symbol": s, "sector": "Financials"} for s in ("SUN", "AFG", "CCP")]
    assert sectorcache.diverging(positions, rows) == [
        "AFG=Financial Services->Financials", "SUN=Insurance->Financials"]
    # and nothing was touched
    assert positions[0]["sector"] == "Insurance"


def test_diverging_is_silent_about_blanks_and_absences():
    # A blank is enrich_rows' job — reporting it here would double-count the
    # same row as both "needs filling" and "disagrees".
    rows = [{"symbol": "CCP", "sector": "Financials"}]
    assert sectorcache.diverging([{"symbol": "CCP"}], rows) == []
    assert sectorcache.diverging([{"symbol": "CCP", "sector": ""}], rows) == []
    # A holding this scan does not list cannot be compared against anything.
    assert sectorcache.diverging([{"symbol": "XYZ", "sector": "Utilities"}], rows) == []
    # A scan row with no sector of its own is not evidence of disagreement.
    assert sectorcache.diverging([{"symbol": "CCP", "sector": "Financials"}],
                                 [{"symbol": "CCP", "sector": ""}]) == []
    assert sectorcache.diverging([], rows) == []
    assert sectorcache.diverging([{"symbol": "CCP", "sector": "X"}], []) == []


def test_diverging_matches_case_insensitively():
    assert sectorcache.diverging([{"symbol": "ccp", "sector": "Insurance"}],
                                 [{"symbol": "CCP", "sector": "Financials"}]) == [
        "CCP=Insurance->Financials"]


def test_global_sector_load_sees_what_the_per_market_cap_cannot():
    """The live shape of REFINEMENTS #113.

    Three ASX financials and three NASDAQ financials pass every per-market
    check — decide() is handed one market's slice — while the book holds six
    of one real sector against a 30-position ceiling that IS global. (The book
    is 60 positions and the cap 6 since 2026-09-27; the fixture passes its cap
    explicitly, so the shape it pins is unchanged.)
    """
    book = ([{"symbol": f"A{i}", "market": "asx", "sector": "Financials"}
             for i in range(3)]
            + [{"symbol": f"N{i}", "market": "nasdaq", "sector": "Financials"}
               for i in range(3)]
            + [{"symbol": "AIA", "market": "asx", "sector": "Industrials"}])
    assert sectorcache.global_sector_load(book, 3) == ["financials=6(asx+nasdaq)"]
    # At the cap is not over it — the report must not cry wolf on a legal book.
    assert sectorcache.global_sector_load(book[:3] + book[6:], 3) == []


def test_global_sector_load_is_off_unless_a_cap_is_given():
    # cap<=0 means "no correlation cap configured"; reporting breaches of a
    # limit that does not exist would be noise on every single scan.
    book = [{"symbol": "X", "market": "asx", "sector": "Financials"}] * 9
    assert sectorcache.global_sector_load(book, 0) == []
    assert sectorcache.global_sector_load([], 3) == []


def test_global_sector_load_skips_what_the_cap_skips():
    """Blanks are exempt from the cap, so they must not appear in its report.

    Crypto's synthetic crypto-major/crypto-alt buckets are per-market by
    construction and cannot collide with an equity sector name, so they are
    simply absent here rather than special-cased.
    """
    book = ([{"symbol": f"B{i}", "market": "nasdaq", "sector": ""} for i in range(9)]
            + [{"symbol": f"C{i}", "market": "crypto"} for i in range(9)])
    assert sectorcache.global_sector_load(book, 3) == []


def test_global_sector_load_folds_case_like_the_cap_does():
    # _sector_key lowercases before bucketing, so "Financials"/"financials" are
    # ONE bucket to the cap and must be one bucket in the report too.
    book = ([{"symbol": "A", "market": "asx", "sector": "Financials"}] * 2
            + [{"symbol": "N", "market": "nasdaq", "sector": "financials"}] * 2)
    out = sectorcache.global_sector_load(book, 3)
    assert len(out) == 1 and out[0].startswith("financials=4(")


def test_global_sector_load_reports_worst_first():
    book = ([{"symbol": "A", "market": "asx", "sector": "Materials"}] * 7
            + [{"symbol": "N", "market": "nasdaq", "sector": "Technology"}] * 5
            + [{"symbol": "E", "market": "asx", "sector": "Energy"}] * 2)
    out = sectorcache.global_sector_load(book, 3)
    assert [s.split("=")[0] for s in out] == ["materials", "information technology"]


def test_global_sector_load_counts_gics_sectors_across_both_label_sets():
    """hc4-2 (#13 / #143): the ASX labels a name by its GICS industry group and
    NASDAQ by Yahoo's sector name, so 'Banks' + 'Insurance' + 'Financial
    Services' are ONE real sector -- the report buckets them as the cap now
    does (config.VIVEK_BOT_SECTOR_GICS), and 'Not Applic' stays out."""
    book = ([{"symbol": "NAB", "market": "asx", "sector": "Banks"}]
            + [{"symbol": "AUB", "market": "asx", "sector": "Insurance"}]
            + [{"symbol": "HBAN", "market": "nasdaq", "sector": "Financial Services"}] * 2
            + [{"symbol": "ETF", "market": "asx", "sector": "Not Applic"}] * 9)
    assert sectorcache.global_sector_load(book, 3) == ["financials=4(asx+nasdaq)"]


def test_yf_symbol_suffix():
    assert sectorcache._yf_symbol("asx", "BHP") == "BHP.AX"
    assert sectorcache._yf_symbol("nasdaq", "NVDA") == "NVDA"


# ── a failed refresh is SAID (2026-12-22) ─────────────────────────────────────
#
# main() swallowed whatever broke the refresh and exited 0, so scan.yml's
# "sector cache refresh FAILED" warning never printed for any of it.

OLD = {"nasdaq:OLD": {"sector": "Energy", "ts": "t"}}


def _refresh_cli(cache_paths, monkeypatch, answers, rows=None):
    """`python -m scanner.sectorcache` over scripted Yahoo answers: (exit code,
    the map on disk afterwards). One sector-less scan row per name."""
    rows = [{"symbol": s, "grade": "A+", "sector": ""} for s in answers] if rows is None else rows
    (cache_paths / "scan.json").write_text(json.dumps({"results": rows}), encoding="utf-8")
    sectorcache.CACHE_FILE.write_text(json.dumps(OLD), encoding="utf-8")
    monkeypatch.setattr(sectorcache, "ROOT", cache_paths)
    monkeypatch.setattr(sectorcache, "_SCAN_FILES", [("nasdaq", "scan.json")])
    monkeypatch.setattr(sectorcache, "_PACE_S", 0)
    monkeypatch.setattr(sectorcache, "_fetch_sector", lambda sym: answers[sym])
    monkeypatch.setattr(sys, "argv", ["sectorcache"])
    try:
        sectorcache.main()
        code = 0
    except SystemExit as e:
        code = e.code
    return code, sectorcache.load_cache()


OK, NONE, FAILED = ("Technology", "ok"), ("", "none"), ("", "failed")


@pytest.mark.parametrize("answers,learned", [
    ({}, []),                                   # every name already has one
    ({"AAA": OK}, ["AAA"]),
    # An ordinary run (9 of 27 sampled, 11 to 22 Dec): one name Yahoo has no
    # sector for.
    ({"AAA": NONE}, []),
    # A name or two that failed is a line in the log, not a failed refresh.
    ({"AAA": OK, "BBB": FAILED}, ["AAA"]),
    ({"AAA": NONE, "BBB": FAILED}, []),
], ids=["nothing-to-fetch", "learned", "no-sector-to-give", "one-failed", "none-and-failed"])
def test_an_ordinary_refresh_exits_0(cache_paths, monkeypatch, capsys, answers, learned):
    code, cache = _refresh_cli(cache_paths, monkeypatch, answers)
    assert code == 0 and "refresh failed" not in capsys.readouterr().out
    assert set(cache) == {"nasdaq:OLD", *(f"nasdaq:{s}" for s in learned)}


def test_a_refresh_yahoo_answered_nothing_for_exits_1(cache_paths, monkeypatch, capsys):
    """A throttled fetch, the failure scan.yml's warning was written for."""
    code, cache = _refresh_cli(cache_paths, monkeypatch, {"AAA": FAILED, "BBB": FAILED})
    assert (code, cache) == (1, OLD)
    assert "refresh failed (Yahoo answered for none of the 2 name(s) asked)" in capsys.readouterr().out


def test_a_refresh_that_breaks_exits_1(cache_paths, monkeypatch, capsys):
    code, cache = _refresh_cli(cache_paths, monkeypatch, {}, rows=["not a row"])
    assert (code, cache) == (1, OLD)
    assert "WARNING refresh failed (" in capsys.readouterr().out


def test_a_map_that_could_not_be_written_exits_1_and_its_public_copy_does_not(
        cache_paths, monkeypatch, capsys):
    """The write was swallowed one level below main(), under a line that said
    what the cache "now holds". The site's copy is for display only."""
    real, broken = os.replace, set()

    def replace(src, dst):
        if dst in broken:
            raise OSError("No space left on device")
        real(src, dst)
    monkeypatch.setattr(sectorcache.os, "replace", replace)
    broken.add(sectorcache.CACHE_FILE)
    assert _refresh_cli(cache_paths, monkeypatch, {"AAA": OK}) == (1, OLD)
    assert not sectorcache.PUBLIC_FILE.exists(), "the copy may not run ahead of the map"
    assert "refresh failed (No space left on device)" in capsys.readouterr().out
    broken.clear()
    broken.add(sectorcache.PUBLIC_FILE)
    code, cache = _refresh_cli(cache_paths, monkeypatch, {"AAA": OK})
    assert code == 0 and "nasdaq:AAA" in cache


def test_every_workflow_that_refreshes_survives_a_failure_and_says_so(tmp_path):
    """The step's own commands, under the shell Actions gives them (bash -e),
    with a `python` that exits as told."""
    steps = [(wf.name, step["run"]) for wf in sorted(WORKFLOWS.glob("*.yml"))
             if "scanner.sectorcache" in (text := wf.read_text(encoding="utf-8"))
             for job in yaml.safe_load(text)["jobs"].values()
             for step in job.get("steps") or [] if "scanner.sectorcache" in str(step.get("run"))]
    assert [name for name, _ in steps] == ["scan.yml"]
    stub = tmp_path / "python"
    for name, run in steps:
        for code in (0, 1):
            stub.write_text(f"#!/bin/sh\nexit {code}\n", encoding="utf-8")
            stub.chmod(0o755)
            p = subprocess.run(["bash", "-e", "-c", run], capture_output=True, text=True,
                               env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"})
            assert p.returncode == 0, f"{name}: a failed refresh may not cost the scan"
            assert ("::warning::sector cache refresh FAILED" in p.stdout) == bool(code), (name, code)
        # It used to send the reader to a figure that no file and no log carries.
        assert "sector_coverage" not in run, name
