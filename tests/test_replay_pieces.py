"""The full-size replay in pieces (scanner/replay_pieces.py, 22 Dec 2026).

What must hold: a run cut into pieces and put back together IS the run done
in one go (every figure, every table), and the pool refuses to report on
anything less than the whole list. The bars are the frozen ones under
tests/fixtures/history/; nothing here reaches the network or reads the clock.
"""

from __future__ import annotations

import copy
import json
import logging
import pathlib

import numpy as np
import pandas as pd
import pytest

from scanner import config, replay_pieces as rp, universe, vivek_backtest as vb
from scanner import vivek_parity as vp
from tests.test_decision_replay import W1R, _series

HIST = pathlib.Path(__file__).resolve().parent / "fixtures" / "history" / "asx"
CLOCKS = {"generated_at", "replay_generated_at", "phase1_minutes", "runtime_minutes", "minutes"}


def _bars(name: str, a: int, b: int | None) -> pd.DataFrame:
    rows = json.loads((HIST / f"{name}.json").read_text(encoding="utf-8"))["bars"]
    df = pd.DataFrame(rows, columns=["Date", "Open", "High", "Low", "Close", "Volume"])
    df.index = pd.to_datetime(df.pop("Date"))
    return df.iloc[a:b]


def _name(sym: str, sfx: str = "", name: str | None = None, sector: str = "Materials") -> dict:
    return {"symbol": sym, "name": name or f"{sym} Limited", "sector": sector, "yf": sym + sfx}


@pytest.fixture(autouse=True)
def _no_leaks(monkeypatch):
    """``main`` quiets the bot's logger and points the rate file at its own
    report; neither may outlive a test. A real list has hundreds of names, so
    the plan's floors are off. The commit is fixed so the tests also run from a
    copy that has no git, and the clock so no test turns on the second it ran."""
    level = logging.getLogger("vivek_bot").level
    monkeypatch.setattr(rp, "code_commit", lambda: "abc1234")
    monkeypatch.setattr(vb, "set_fx_path", lambda out: None)
    monkeypatch.setattr(rp, "utc_now_iso", lambda: "2026-12-22T14:00:00Z")
    monkeypatch.setattr(universe, "_CACHE_MIN", {})
    monkeypatch.setattr(config, "CRYPTO_UNIVERSE_SIZE", 0)
    yield
    logging.getLogger("vivek_bot").setLevel(level)


def _no_clocks(o):
    if isinstance(o, dict):
        return {k: _no_clocks(v) for k, v in o.items() if k not in CLOCKS}
    return [_no_clocks(v) for v in o] if isinstance(o, list) else o


# -- the whole run and the pooled pieces are one run --------------------------

def test_three_pieces_pooled_are_the_whole_run_key_for_key(tmp_path, monkeypatch, capsys):
    lists = {
        "asx": [_name("CBA", ".AX", sector="Banks"), _name("ATH", ".AX", sector=""),
                _name("XETF", ".AX", "Some ETF Units"), _name("ADO", ".AX"),
                _name("GONE", ".AX", "Global 7 Warrant"), _name("AKN", ".AX"), _name("AEV", ".AX")],
        "nasdaq": [_name("CBAN", sector="Technology"), _name("ACWN")],
        "crypto": [_name("ELSC", "-USD", sector="crypto-alt")],
    }
    bars = {"CBA.AX": _bars("CBA", -386, None), "ATH.AX": _bars("ATH", -386, None),
            "ADO.AX": _bars("ADO", -386, None), "AEV.AX": _bars("AEV", -386, None),
            "CBAN": _bars("CBA", 0, 420), "ACWN": _bars("ACW", -386, None),
            "ELSC-USD": _bars("ELS", -386, None)}             # nothing priced AKN
    monkeypatch.setattr(universe, "load_universe", lambda mk, full=True: copy.deepcopy(lists[mk]))

    def frames(mk, uni, period):
        got = {u["yf"]: bars[u["yf"]] for u in uni if u["yf"] in bars}
        return got, {"mode": "exchange" if mk == "crypto" else "yahoo", "by_source": {"stub": len(got)},
                     "refused": len(uni) - len(got)}
    monkeypatch.setattr(vp, "fetch_market_frames", frames)
    real, memo = vp.symbol_signals, {}

    def once(df, market, symbol, *a):                          # the real engine, once a name
        if (market, symbol) not in memo:
            memo[market, symbol] = real(df, market, symbol, *a)
        return copy.deepcopy(memo[market, symbol])
    monkeypatch.setattr(vp, "symbol_signals", once)
    monkeypatch.setattr(config, "VIVEK_PARITY_PIECES", {"5y": {"all": 3}})

    whole = vp.run_parity(list(config.MARKETS), None, "5y", tag=rp.TAG, workers=1,
                          summary_dir=tmp_path / "whole", halves=True)
    assert whole["baseline"]["portfolio"]["taken"] >= 3, "the rules must trade, or this compares nothing"

    at = ["--universe", str(tmp_path / "list.json")]
    assert rp.main(["plan", "--market", "all", "--period", "5y", "--out", at[1],
                    "--github-output", str(tmp_path / "gh")]) == 0
    assert (tmp_path / "gh").read_text() == "pieces=[1, 2, 3]\ncount=3\n"
    for k in (3, 1, 2):                                        # they finish in any order
        assert rp.main(["piece", *at, "--piece", str(k), "--workers", "1",
                        "--out", str(tmp_path / "pieces")]) == 0
    assert rp.main(["pool", *at, "--pieces", str(tmp_path / "pieces"), "--out", str(tmp_path / "r.json"),
                    "--summary-md", str(tmp_path / "s.md"), "--summary-dir", str(tmp_path / "pooled")]) == 0
    pooled = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    block = pooled.pop("pieces")

    from scanner import output
    # as text: the order of the keys and 1 against 1.0 count too
    assert json.dumps(_no_clocks(pooled)) == json.dumps(_no_clocks(output._finite(whole)))
    for f in ("summary.json", "inputs.json"):
        a, b = (json.loads((tmp_path / d / f).read_text(encoding="utf-8")) for d in ("whole", "pooled"))
        assert _no_clocks(a) == _no_clocks(b), f

    # the coverage is the whole list's, and so are the caps
    asx = pooled["coverage"]["asx"]
    assert (asx["symbols"], asx["priced"], asx["sampled_pct"]) == (5, 4, 100.0)
    assert asx["product_rule"]["universe_removed"] == 1 and asx["data_sources"]["refused"] == 1
    scale = pooled["baseline"]["slot_scale"]
    assert (scale["max_open_total"], scale["max_per_sector"]) == (60, 6)
    assert [r["asked"] for r in block["pieces"]] == [{"asx": 2, "nasdaq": 1, "crypto": 1},
                                                    {"asx": 2, "nasdaq": 1, "crypto": 0},
                                                    {"asx": 1, "nasdaq": 0, "crypto": 0}]
    assert (block["priced"], block["asked"]) == (7, 8)
    md, log = (tmp_path / "s.md").read_text(encoding="utf-8"), capsys.readouterr().out
    assert "- in pieces: 3 of 3 pooled from one list" in md and md.isascii()
    assert "1: asx 1/2, nasdaq 1/1, crypto 1/1; 2: asx 2/2" in md
    last = {mk: max(days) for mk, days in block["bars_end"].items()}
    assert f"- newest bar: asx {last['asx']}, crypto {last['crypto']}, nasdaq {last['nasdaq']}" in md
    assert md.strip() in log, "a cloud session reads the log, so every table is in it"


# -- cheap pieces, made of flat bars, for everything else ---------------------

N = 3
SYMS = [f"S{i}" for i in range(8)]


def _fake(monkeypatch, prices=lambda mk, sym: True, lists=None) -> None:
    lists = lists or {"nasdaq": [_name(s) for s in SYMS], "crypto": [_name("C1", "-USD"), _name("C2", "-USD")]}
    monkeypatch.setattr(vp, "market_names", lambda mk, limit, exclude=None: (
        copy.deepcopy(lists[mk]), {"symbols": len(lists[mk]), "universe": len(lists[mk]),
                                   "sectors": {"named": 0, "total": 0, "filled": {}}, "sampled_pct": 100.0,
                                   "sampled_symbols": [u["symbol"] for u in lists[mk]]}))
    monkeypatch.setattr(vp, "fetch_market_frames", lambda mk, uni, period: (
        {u["yf"]: u for u in uni if prices(mk, u["symbol"])}, {"mode": "stub", "by_source": {}}))
    monkeypatch.setattr(vp, "collect_series", lambda mk, frames, meta, workers=1: [
        _series(u["symbol"], mk, signals=[(2, W1R, "A+", "weekly")]) for u in frames.values()])


def _made(folder, **kw) -> dict:
    """A list and its three pieces on disk, as the workflow leaves them."""
    doc = rp.make_list(["nasdaq", "crypto"], kw.get("period", "5y"), N)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "list.json").write_text(json.dumps(doc), encoding="utf-8")
    for k in range(1, N + 1):
        rp.save_piece(folder, *rp.run_piece(doc, k))
    return doc


def _refusal(doc, folder) -> list[str]:
    with pytest.raises(rp.Refused) as e:
        rp.pool(doc, folder)
    return e.value.problems


def test_every_name_goes_to_exactly_one_piece(monkeypatch):
    _fake(monkeypatch)
    doc = rp.make_list(["nasdaq", "crypto"], "5y", N)
    parts = [rp.piece_names(doc, k) for k in range(1, N + 1)]
    assert [u["symbol"] for u in parts[0]["nasdaq"]] == ["S0", "S3", "S6"]
    for mk, n in (("nasdaq", 8), ("crypto", 2)):
        got = [u["symbol"] for p in parts for u in p[mk]]
        assert len(got) == len(set(got)) == n
        assert sorted(got) == sorted(u["symbol"] for u in doc["markets"][mk]["names"])


def test_the_pool_is_in_the_lists_own_order_with_the_counts_added_up(tmp_path, monkeypatch):
    _fake(monkeypatch, prices=lambda mk, sym: sym != "S4")
    loaded, block = rp.pool(_made(tmp_path), tmp_path)
    series, cov = loaded["nasdaq"]
    assert [s.symbol for s in series] == ["S0", "S1", "S2", "S3", "S5", "S6", "S7"]
    assert (cov["symbols"], cov["priced"], cov["replayed"], cov["signals"]) == (8, 7, 7, 7)
    assert (block["priced"], block["asked"]) == (9, 10)


def test_a_saved_piece_comes_back_to_the_last_bit(tmp_path):
    a, b = _series("AAA", signals=[(3, W1R, "A", "3d")]), _series("BBB", n=7)
    a.adv[5], a.c[6] = np.nan, 0.1 + 0.2
    a.signals[0][1]["plans"]["1W"].update(rr=float("nan"), tp3=1 / 3, trigger_bar="2024-01-05")
    b.o, b.evaluated = b.o.astype(np.float64) / 7, 41
    head = {"kind": rp.PIECE_KIND, "schema": rp.SCHEMA, "piece": 1}
    rp.save_piece(tmp_path, head, [a, b])
    _, got = rp.load_piece(tmp_path, 1)
    for want, s in zip((a, b), got, strict=True):
        for f in ("days", "o", "h", "l", "c", "adv"):
            x, y = getattr(want, f), getattr(s, f)
            assert x.dtype == y.dtype and x.tobytes() == y.tobytes(), f
        assert repr(want.signals) == repr(s.signals), "a tuple stays a tuple, a NaN a NaN, 1 not 1.0"
        assert (want.market, want.symbol, want.name, want.sector, want.evaluated) == (
            s.market, s.symbol, s.name, s.sector, s.evaluated)


def test_a_piece_refuses_what_it_cannot_carry(tmp_path):
    s = _series("AAA", signals=[(3, W1R, "A", "3d")])
    s.signals[0][1]["plans"]["1W"]["odd"] = object()
    with pytest.raises(TypeError, match="cannot save"):
        rp.save_piece(tmp_path, {"kind": rp.PIECE_KIND, "schema": 1, "piece": 1}, [s])
    assert not (tmp_path / "piece-01.json").exists()


def test_nothing_is_pickled():
    src = pathlib.Path(rp.__file__).read_text(encoding="utf-8")
    assert "import pickle" not in src and "allow_pickle=False" in src and "allow_pickle=True" not in src


# -- the refusals -------------------------------------------------------------

@pytest.mark.parametrize("gone", ["piece-02.json", "piece-02.npz"])
def test_a_missing_piece_is_refused(tmp_path, monkeypatch, gone):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    (tmp_path / gone).unlink()
    assert _refusal(doc, tmp_path) == [f"piece 2 of 3 is missing ({gone})"]


@pytest.mark.parametrize("name, spoil", [
    ("piece-03.json", lambda b: b[: len(b) // 2]),
    ("piece-03.json", lambda b: b"{}"),
    ("piece-03.npz", lambda b: b[: len(b) // 2]),
    ("piece-03.npz", lambda b: b""),
])
def test_an_unreadable_piece_is_refused(tmp_path, monkeypatch, name, spoil):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    p = tmp_path / name
    p.write_bytes(spoil(p.read_bytes()))
    problems = _refusal(doc, tmp_path)
    assert len(problems) == 1 and problems[0].startswith("piece 3 of 3 cannot be read (")


def test_a_piece_whose_numbers_belong_to_another_is_refused(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    (tmp_path / "piece-01.npz").write_bytes((tmp_path / "piece-03.npz").read_bytes())
    problems = _refusal(doc, tmp_path)
    assert len(problems) == 1 and "piece-01.npz is not the file it was saved with" in problems[0]


def test_a_piece_holding_names_it_was_not_asked_for_is_refused(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    head, series = rp.load_piece(tmp_path, 1)
    series[0].symbol = "ZZZ"
    rp.save_piece(tmp_path, head, series)
    assert _refusal(doc, tmp_path) == ["piece 1 of 3 holds names it was not asked for: nasdaq ZZZ"]


@pytest.mark.parametrize("what, change", [
    ("another list of names", lambda m: _fake(m, lists={"nasdaq": [_name(s) for s in SYMS[:-1]],
                                                       "crypto": [_name("C1"), _name("C2")]})),
    ("another ruleset", lambda m: m.setattr(config, "VIVEK_BOT_MIN_RR", 9.9)),
    ("another commit", lambda m: m.setattr(rp, "code_commit", lambda: "0000000")),
    ("another commit", lambda m: m.setattr(rp, "code_commit", lambda: "")),       # none known
])
def test_a_piece_of_another_run_is_refused(tmp_path, monkeypatch, what, change):
    _fake(monkeypatch)
    doc = _made(tmp_path / "ours")
    with monkeypatch.context() as m:
        change(m)
        _made(tmp_path / "theirs")
    for ext in ("json", "npz"):
        (tmp_path / "theirs" / f"piece-02.{ext}").replace(tmp_path / "ours" / f"piece-02.{ext}")
    problems = _refusal(doc, tmp_path / "ours")
    assert problems and all(p.startswith("piece 2 of 3") for p in problems)
    assert any(what in p for p in problems), problems


def test_another_period_is_refused_even_over_the_same_names(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path / "ours")
    other = _made(tmp_path / "theirs", period="10y")
    assert other["digest"] == doc["digest"], "same names, so only the period can tell them apart"
    for ext in ("json", "npz"):
        (tmp_path / "theirs" / f"piece-02.{ext}").replace(tmp_path / "ours" / f"piece-02.{ext}")
    assert _refusal(doc, tmp_path / "ours") == ["piece 2 of 3 covers another period: '10y', not '5y'"]


def test_a_piece_of_yesterdays_run_is_refused_though_nothing_else_differs(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path / "ours")
    with monkeypatch.context() as m:
        m.setattr(rp, "utc_now_iso", lambda: "2026-12-21T14:00:00Z")
        old = _made(tmp_path / "theirs")
    assert {k: v for k, v in old.items() if k != "made_at"} == {k: v for k, v in doc.items() if k != "made_at"}
    for ext in ("json", "npz"):
        (tmp_path / "theirs" / f"piece-02.{ext}").replace(tmp_path / "ours" / f"piece-02.{ext}")
    assert _refusal(doc, tmp_path / "ours") == [
        "piece 2 of 3 was cut from another run's list, made '2026-12-21T14:00:00Z', not '2026-12-22T14:00:00Z'"]


def test_a_piece_priced_again_on_a_later_day_is_let_in_and_said_out_loud(tmp_path, monkeypatch):
    """Healing a lost piece the next morning is allowed; the report says so."""
    _fake(monkeypatch)
    monkeypatch.setattr(vp, "variant_grid", lambda: [])
    doc = _made(tmp_path)
    same = rp.pooled_report(doc, tmp_path)
    assert [len(days) for days in same["pieces"]["bars_end"].values()] == [1, 1]
    assert "DIFFERENT DAYS" not in vp.summary_markdown(same)
    day = next(iter(same["pieces"]["bars_end"]["nasdaq"]))
    head, series = rp.load_piece(tmp_path, 3)
    for s in series:
        s.days = s.days + 1
    rp.save_piece(tmp_path, head, series)
    late = rp.pooled_report(doc, tmp_path)
    after = (pd.Timestamp(day) + pd.Timedelta(days=1)).date().isoformat()
    assert late["pieces"]["bars_end"]["nasdaq"] == {day: [1, 2], after: [3]}
    top = vp.summary_markdown(late).split("### ")[0]
    assert f"- **PRICED ON DIFFERENT DAYS**: nasdaq bars end on {day} in pieces 1, 2, {after} in piece 3." in top
    assert f"- newest bar: crypto {day}, nasdaq {after}" in top


def test_a_name_that_turns_up_twice_is_refused(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    head, series = rp.load_piece(tmp_path, 1)
    rp.save_piece(tmp_path, head, series + [series[0]])        # twice in one piece
    _, other = rp.load_piece(tmp_path, 2)
    head3, series3 = rp.load_piece(tmp_path, 3)
    rp.save_piece(tmp_path, head3, series3 + [other[0]])       # and once more in a third
    problems = _refusal(doc, tmp_path)
    assert "nasdaq S0 turns up 2 times (piece 1 and 1)" in problems
    assert "nasdaq S1 turns up 2 times (piece 2 and 3)" in problems


def test_a_whole_piece_doubled_is_refused_in_a_dozen_lines_not_hundreds(tmp_path, monkeypatch):
    many = {"nasdaq": [_name(f"S{i:03d}") for i in range(90)]}
    _fake(monkeypatch, lists=many)
    doc = rp.make_list(["nasdaq"], "5y", N)
    for k in range(1, N + 1):
        rp.save_piece(tmp_path, *rp.run_piece(doc, k))
    _, two = rp.load_piece(tmp_path, 2)
    head, three = rp.load_piece(tmp_path, 3)
    rp.save_piece(tmp_path, head, three + two)
    problems = _refusal(doc, tmp_path)
    assert len(problems) == 12 and problems[-1] == "20 more names turn up more than once"


def test_every_fault_is_listed_at_once_and_the_command_reports_nothing(tmp_path, monkeypatch, capsys):
    _fake(monkeypatch)
    _made(tmp_path)
    (tmp_path / "piece-01.json").unlink()
    (tmp_path / "piece-02.npz").write_bytes(b"x")
    (tmp_path / "piece-09.json").write_text("{}")
    code = rp.main(["pool", "--universe", str(tmp_path / "list.json"), "--pieces", str(tmp_path),
                    "--out", str(tmp_path / "r.json"), "--summary-md", str(tmp_path / "s.md")])
    out = capsys.readouterr().out
    assert code == 2 and out.isascii()
    # the run's page shows this one line only, so it has to say what is wrong
    top = next(line for line in out.splitlines() if line.startswith("::error::"))
    assert top.startswith("::error::full replay pool: 3 problem(s), nothing reported: piece 1 of 3 is missing "
                          "(piece-01.json); piece 2 of 3 cannot be read (")
    assert top.endswith("piece-09.json: not a piece of this run of 3")
    assert "re-run the job of each piece named above" in out
    for line in ("piece 1 of 3 is missing", "piece 2 of 3 cannot be read", "piece-09.json: not a piece"):
        assert f"  - {line}" in out
    assert not (tmp_path / "r.json").exists() and not (tmp_path / "s.md").exists()


def test_the_pool_refuses_a_list_made_under_other_rules_than_its_own(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MIN_RR", 9.9)
    problems = _refusal(doc, tmp_path)
    assert len(problems) == 1 and problems[0].startswith("this code's ruleset is")


def test_a_list_changed_by_hand_is_refused(tmp_path, monkeypatch):
    _fake(monkeypatch)
    doc = _made(tmp_path)
    doc["markets"]["nasdaq"]["names"].pop()
    (tmp_path / "list.json").write_text(json.dumps(doc))
    with pytest.raises(rp.Refused, match="changed after it was made"):
        rp.read_list(tmp_path / "list.json")


# -- a thin download is said out loud -----------------------------------------

def test_a_thin_piece_is_called_out_in_the_log_and_at_the_top_of_the_report(tmp_path, monkeypatch, capsys):
    _fake(monkeypatch, prices=lambda mk, sym: sym not in ("S0", "S3", "C2"))
    monkeypatch.setattr(vp, "variant_grid", lambda: [])
    doc = _made(tmp_path)
    rep = rp.pooled_report(doc, tmp_path)
    assert [(t["piece"], t["market"], t["priced"], t["asked"]) for t in rep["pieces"]["thin"]] == [
        (1, "nasdaq", 1, 3), (2, "crypto", 0, 1)]
    want = "piece 1 got prices for only 1 of the 3 nasdaq names it asked for (33%, under the 90% line)"
    assert f"::warning::full replay: {want}" in capsys.readouterr().out
    head = vp.summary_markdown(rep).split("### ")[0]
    assert f"- **LOW PRICES**: {want}." in head
    # and a run that priced what it asked for says nothing of the kind
    _fake(monkeypatch)
    _made(tmp_path / "ok")
    ok = rp.pooled_report(doc, tmp_path / "ok")
    assert ok["pieces"]["thin"] == [] and "LOW PRICES" not in vp.summary_markdown(ok)
    assert "::warning::" not in capsys.readouterr().out


def test_a_piece_that_priced_nothing_in_a_market_fails_so_it_is_run_again(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "VIVEK_PARITY_PIECE_DEAD_FROM", 3)
    _fake(monkeypatch, prices=lambda mk, sym: mk != "nasdaq")
    (tmp_path / "list.json").write_text(json.dumps(rp.make_list(["nasdaq", "crypto"], "5y", N)))
    run = ["piece", "--universe", str(tmp_path / "list.json"), "--workers", "1", "--out", str(tmp_path / "p")]
    assert rp.main([*run, "--piece", "1"]) == 2                 # asked for three NASDAQ names, got none
    assert "piece 1 got no price at all for nasdaq: run it again" in capsys.readouterr().out
    assert not (tmp_path / "p").exists(), "a piece that failed leaves nothing for the pool to find"


def test_one_coin_nobody_lists_does_not_fail_its_piece_for_ever(tmp_path, monkeypatch, capsys):
    """Piece 1's only coin has no price and never will: a re-run cannot help,
    so the piece is saved, called out, and the pool can report."""
    assert config.VIVEK_PARITY_PIECE_DEAD_FROM > 1
    _fake(monkeypatch, prices=lambda mk, sym: sym != "C1")
    monkeypatch.setattr(vp, "variant_grid", lambda: [])
    at = ["--universe", str(tmp_path / "list.json")]
    (tmp_path / "list.json").write_text(json.dumps(rp.make_list(["nasdaq", "crypto"], "5y", N)))
    for k in range(1, N + 1):
        assert rp.main(["piece", *at, "--workers", "1", "--out", str(tmp_path), "--piece", str(k)]) == 0
    assert "::warning::full replay: piece 1 got prices for only 0 of the 1 crypto names" in capsys.readouterr().out
    assert rp.main(["pool", *at, "--pieces", str(tmp_path), "--out", str(tmp_path / "r.json"),
                    "--summary-md", str(tmp_path / "s.md")]) == 0
    assert "**LOW PRICES**: piece 1 got prices for only 0 of the 1 crypto" in (tmp_path / "s.md").read_text()


# -- the plan -----------------------------------------------------------------

def test_the_plan_refuses_an_empty_a_doubled_and_a_fallback_list(tmp_path, monkeypatch, capsys):
    _fake(monkeypatch, lists={"nasdaq": [], "crypto": [_name("C1"), _name("C1")]})
    with pytest.raises(rp.Refused) as e:
        rp.make_list(["nasdaq", "crypto"], "5y", 8)
    assert e.value.problems == ["nasdaq: the list came back empty", "crypto: C1 listed twice"]
    _fake(monkeypatch, lists={"crypto": [_name("C1", "-USD"), {**_name("C2"), "yf": "C1-USD"}]})
    with pytest.raises(rp.Refused, match="crypto: C1-USD listed twice"):   # one download, two names
        rp.make_list(["crypto"], "5y", 8)
    _fake(monkeypatch)
    monkeypatch.setattr(universe, "_CACHE_MIN", {"nasdaq": 400})
    assert rp.main(["plan", "--market", "nasdaq", "--out", str(tmp_path / "u.json")]) == 2
    assert "only 8 names came back; that is a fallback list" in capsys.readouterr().out
    assert not (tmp_path / "u.json").exists()


@pytest.mark.parametrize("coins, code", [(60, 2), (120, 0)])
def test_the_plan_refuses_the_short_bundled_coin_list(tmp_path, monkeypatch, capsys, coins, code):
    """60 coins is what is left when CoinGecko and the saved list both fail, and
    the list cache's own floor (40) would take them for the market."""
    monkeypatch.setattr(config, "CRYPTO_UNIVERSE_SIZE", 200)
    monkeypatch.setattr(universe, "_CACHE_MIN", {"crypto": 40})
    _fake(monkeypatch, lists={"crypto": [_name(f"C{i}", "-USD") for i in range(coins)]})
    assert rp.main(["plan", "--market", "crypto", "--out", str(tmp_path / "u.json")]) == code
    assert ("only 60 names came back; that is a fallback list" in capsys.readouterr().out) is (code == 2)


def test_the_number_of_pieces_comes_from_the_table_or_the_short_list():
    assert rp.pieces_for("all", "5y") == config.VIVEK_PARITY_PIECES["5y"]["all"] == 8
    assert rp.pieces_for("all", "10y") == 16
    assert rp.pieces_for("asx", "5y", "16") == 16
    for bad in (("all", "max"), ("lse", "5y"), ("all", "5y", "7"), ("all", "5y", "")):
        with pytest.raises(rp.Refused):
            rp.pieces_for(*bad)
    for per, row in config.VIVEK_PARITY_PIECES.items():
        assert set(row) == {"all", *config.MARKETS}, per
        assert all(1 <= n <= 256 for n in row.values()), "GitHub runs at most 256 jobs in a matrix"
    assert set(config.VIVEK_PARITY_PIECE_MIN_PRICED) == set(config.MARKETS)
    # a real piece is never so small that an outage passes for a stray coin
    assert 200 // max(config.VIVEK_PARITY_PIECE_CHOICES) >= 2 * config.VIVEK_PARITY_PIECE_DEAD_FROM


def test_the_ruleset_moves_with_a_rule_and_reads_the_same_in_every_process(monkeypatch):
    was = rp.ruleset()
    assert was == rp.ruleset() and was["cycle"] == config.VIVEK_BOT_CYCLE_TAG
    assert rp._plain({"a": {"z", "b", "k"}, "b": frozenset({3, 1})}) == {"a": ["b", "k", "z"], "b": [1, 3]}
    monkeypatch.setattr(config, "VIVEK_BOT_MIN_STOP_PCT", config.VIVEK_BOT_MIN_STOP_PCT + 0.001)
    assert rp.ruleset()["digest"] != was["digest"]


def test_run_parity_asks_for_nothing_when_the_series_are_handed_in(monkeypatch):
    def never(*a, **k):
        raise AssertionError("a pooled run must not list, price or evaluate a name")
    for fn in ("load_market_series", "fetch_market_frames", "collect_series"):
        monkeypatch.setattr(vp, fn, never)
    monkeypatch.setattr(vp, "variant_grid", lambda: [])
    cov = {"symbols": 1, "universe": 1, "sampled_symbols": ["AAA"]}
    rep = vp.run_parity(["nasdaq"], None, "5y",
                        loaded={"nasdaq": ([_series("AAA", signals=[(2, W1R, "A+", "weekly")])], cov)})
    assert rep["baseline"]["portfolio"]["taken"] == 1 and "halves" not in rep and "pieces" not in rep
