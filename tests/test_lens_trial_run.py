"""The four-way test, run in pieces (scanner/lens_trial.py, 23 Dec 2026).

What must hold: cutting the list into pieces changes no figure; the pool
refuses to answer on anything less than one whole run; a share the code breaks
on costs that share and no more; when the blind runs pass too often nobody gets
a verdict; and anybody can redo the marking from the printed report alone. What
a trade is and what a pass is have their own tests (test_lens_trial_rules.py,
test_lens_trial_score.py), so both are small stand-ins here. Made-up prices, no
network, no clock.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import json
import pathlib
import re
import types
from collections import Counter

import numpy as np
import pytest

from scanner import config, lens_trial as lt, universe
from scanner import vivek_backtest as vb
from scanner import vivek_parity as vp
from tests.made_up_market import market

ROOT = pathlib.Path(__file__).resolve().parents[1]
DAYS = 2200                                     # mid 2018 to 18 Dec 2026: every month of the test has bars
JUDGED = ("phasemap", "momentum", "ignition")
ODD_ONES = ("A0003.AX", "U0002")


# -- stand-ins for the two other parts, in the shapes the contract gives -------

@dataclasses.dataclass
class Bars:
    ticker: str
    market: str
    name: str
    sector: str
    day: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray                               # noqa: E741 - the contract's name
    c: np.ndarray
    v: np.ndarray


def bars_of(ticker, mk, frame, name, sector):
    f = frame.dropna(subset=["Close"])
    if "broken bars" in name:
        raise KeyError("Close")
    if not len(f):
        return None
    return Bars(ticker, mk, name, sector, f.index.values.astype("datetime64[D]").astype(np.int64),
                *(f[k].to_numpy(dtype=np.float64) for k in ("Open", "High", "Low", "Close", "Volume")))


def sessions_of(bars):
    """A day at least a quarter of the shares listed then traded."""
    days = np.unique(np.concatenate([b.day for b in bars]))
    traded, listed = np.zeros(len(days)), np.zeros(len(days))
    for b in bars:
        traded[np.searchsorted(days, b.day[b.v > 0])] += 1
        listed += (days >= b.day[0]) & (days <= b.day[-1])
    return days[traded >= listed / 4]


def buyable(bars, floors=None):
    return (np.arange(len(bars.day)) >= 249) & (bars.v > 0)


def trades_of(bars, sessions):
    """Three screens that buy on fixed days and sell ten sessions later."""
    if "breaks the screens" in bars.name:
        raise ZeroDivisionError("a bar | nobody\nexpected \u2026")
    days, traded = sessions.tolist(), {int(d): i for i, d in enumerate(bars.day) if bars.v[i] > 0}
    out, counts, shift = [], {x: {} for x in JUDGED}, sum(map(ord, bars.ticker)) % 23
    for w, (who, row) in enumerate([*((x, "judged") for x in JUDGED), ("phasemap", "watch"),
                                    ("momentum", "rule_b"), ("ignition", "own_floors")]):
        for s in range(255 + shift + 7 * w, len(days) - 12, 45 + 9 * w):
            d, e, x = days[s], days[s + 1], days[s + 11]
            n = counts[who].setdefault(row, {"signals": 0, "trades": 0})
            why = ("no_trade_next_session" if not {e, x} <= set(traded) else
                   {0: "wide_stop", 1: "past_target"}.get((s + shift) % 9, "trades"))
            n.update(signals=n["signals"] + 1, **{why: n.get(why, 0) + 1})
            if why != "trades":
                continue
            px, out_px = float(bars.o[traded[e]]), float(bars.o[traded[x]])
            out.append({"who": who, "row": row, "mk": bars.market, "sym": bars.ticker, "sig": d, "day": e,
                        "px": px, "stop": px * 0.9, "legs": [[x, "open", out_px, 1.0, "rule"]],
                        "worst": [out_px]})
    return out, counts


RULES = types.SimpleNamespace(Bars=Bars, bars_of=bars_of, sessions_of=sessions_of, buyable=buyable,
                              trades_of=trades_of)


class Marking:
    """Stands in for lens_trial_score.py: the same functions and the same shapes, with an opponent that is only a
    share of the fund's move. Sums run in the order the trades are handed in, so the last digit of every figure
    tells a pool that puts the list back in another order. ``blind_passes`` = how many blind runs pass somewhere."""

    def __init__(self, blind_passes: int = 0):
        self.blind_passes, self.said = blind_passes, []

    @staticmethod
    def build(mk, shares, fund, sessions, buyable_of):
        assert set(buyable_of) == {"judged", "own_floors"} and all(f(shares[0]).any() for f in buyable_of.values())
        price = lambda d: float(fund.c[np.searchsorted(fund.day, d, side="right") - 1])       # or the last one before
        return types.SimpleNamespace(key=mk, shares=shares, sessions=sessions,
                                     fund=lambda a, b: price(b) / price(a) - 1)

    @staticmethod
    def strongest_trades(m):
        a, b = m.sessions[[400, 401]].tolist()
        return [{"who": "strongest", "row": "judged", "mk": m.key, "sym": x.ticker, "sig": a, "day": b,
                 "px": float(x.o[x.day == b][0]), "stop": None,
                 "legs": [[int(x.day[-1]), "close", float(x.c[-1]), 1.0, "end"]], "worst": [float(x.c[-1])]}
                for x in m.shares if (x.day == b).any()]

    @staticmethod
    def prepare(markets, trades):
        """Two trades have nothing to be compared with and are left out, as the real one does."""
        lone = [next(t for t in trades if (t["who"], t["mk"]) == x) for x in (("momentum", "asx"), ("strongest", "nasdaq"))]
        return types.SimpleNamespace(markets=markets, trades=[t for t in trades if t not in lone], left_out=[
            {**{k: t[k] for k in ("who", "row", "mk", "sym")}, "why": "too few similar shares"} for t in lone])

    def blind_run(self, exam, k):
        self.said.append(f"blind {k}")
        passes = [["momentum", "asx"]] if k < self.blind_passes else []
        return {"k": k, "bar": 2.6, "luck": 2.6, "passes": passes,
                "cells": [{"who": "momentum", "place": "asx", "t": 3.0 if passes else -0.1, "lead": 0.0}]}

    @staticmethod
    def blind_verdict(runs):
        n, ts = sum(1 for r in runs if r["passes"]), [c["t"] for r in runs for c in r["cells"] if c["t"] is not None]
        asked, most = config.LENS_TRIAL_BLIND_RUNS, config.LENS_TRIAL_BLIND_MAX_PASSES
        lean = {"errors_mean": float(np.mean(ts)), "errors_spread": float(np.std(ts, ddof=1))}
        return {"runs": len(runs), "asked": asked, "passed": n, "most": most, "ok": len(runs) >= asked and n <= most,
                **lean, "leans": [{"who": "momentum", "place": "asx", "runs": len(ts), **lean}]}

    @staticmethod
    def _line(x, n):
        spread = float(x.std(ddof=1) * np.sqrt(len(x)))
        if not n:
            return dict.fromkeys(("per_trade", "error", "t", "low", "high", "early", "late"))
        total = float(x.sum())
        return {"per_trade": total / n, "error": spread / n, "t": total / spread, "low": (total - 2 * spread) / n,
                "high": (total + 2 * spread) / n, "early": float(x[:48].sum()), "late": float(x[48:].sum())}

    @staticmethod
    def _months(exam, trades):
        x = {k: np.zeros(96) for k in ("lead", "fund", "year", "scaled")}
        for t in trades:
            day, _, price, _, _ = t["legs"][-1]
            own, fund = price / t["px"] - 1, exam.markets[t["mk"]].fund(t["day"], day)
            for k, v in (("lead", own - fund / 3), ("fund", own - fund - 0.002), ("year", own - fund / 4),
                         ("scaled", own - fund / 5)):
                x[k][dt_month(day) - dt_month(lt._day("2019-01-01"))] += v
        return x

    @staticmethod
    def _checks(who, x, bar):
        half = lambda v: bool(v[:48].sum() > 0 and v[48:].sum() > 0)
        sure = lambda v: bool(v.any() and v.sum() / (v.std(ddof=1) * np.sqrt(96)) >= bar)
        return {"beats_luck": sure(x["lead"]), "both_halves": half(x["lead"]), "beats_the_fund": half(x["fund"]),
                **({} if who == "strongest" else {"same_past_year": bool(x["year"].sum() > 0)}),
                "same_jumpiness": sure(x["scaled"])}

    def _cell(self, exam, who, row, place, bar):
        """Two shares of the made-up markets are taken to have held a wrong price: check 6 leaves them out."""
        mine = [t for t in exam.trades if (t["who"], t["row"]) == (who, row) and place in ("both", t["mk"])]
        kept = [t for t in mine if t["sym"] not in ODD_ONES]
        x, clean, n = self._months(exam, mine), self._months(exam, kept), len(mine)
        held = {m for t in mine for m in range(dt_month(t["day"]), dt_month(t["legs"][-1][0]) + 1)}
        c = {"who": who, "row": row, "place": place, "trades": n, "year_trades": n, "months_held": len(held),
             **{k: self._line(v, n) for k, v in (*x.items(), ("worst", x["lead"] - 0.01), ("timing", x["fund"] * 3),
                                                 ("worst_fund", x["fund"] - 0.01), ("fund_pays", x["fund"] + 0.01))},
             "months": {k: v.tolist() for k, v in x.items()}}
        if bar:
            checks = self._checks(who, x, bar)
            checks["no_wrong_prices"] = all(self._checks(who, clean, bar).values())
            c |= {"bar": bar, "checks": checks, "verdict": "TOO FEW" if len(held) < config.LENS_TRIAL_MIN_MONTHS else
                  "PASS" if all(checks.values()) else "NOT SHOWN",
                  "smallest_seen": (bar + 0.84) * c["lead"]["error"] if n else None,
                  "clean": {"left_out": n - len(kept), "trades": len(kept),
                            **{k: self._line(v, len(kept)) for k, v in clean.items()}}}
        if n:
            c |= {"by_year": [{"year": 2019 + y, "trades": n if y else 0, "lead": 0.01 * y if y else None,
                               "fund": -0.01 * y if y else None} for y in range(8)],
                  "without_best": {"best": [{"sym": mine[0]["sym"], "lead": 1.5}], "per_trade": -0.01,
                                   "share_left": {"phasemap": -31.4, "momentum": 0.62}.get(who)},
                  "money": {"days_held": 9.5, "at_once": 31.0, "dollars": 77500.0,
                            "a_year_share": {"own": 0.05, "alike": 0.04, "fund": 0.12}},
                  "likeness": {"jumpy": [0.031, 0.030, 0.029], "dollars": [2.1e6, 1.9e6, 1.8e6],
                               "year": [0.12, 0.05, 0.11], "similar_wrong": 0}}
        return c

    def mark(self, exam):
        self.said.append("mark")
        print("(the stand-in works out the answers)")
        tag = {"who": "momentum", "row": "judged", "mk": "asx", "sym": "A0001.AX", "bought": "2021-03-02"}
        return {"bar": 2.71, "luck": 2.71, "late_from": 48,
                "months": [str(np.datetime64("2019-01", "M") + i) for i in range(96)],
                "cells": [self._cell(exam, who, "judged", p, 2.71) for who in (*JUDGED, "strongest")
                          for p in ("both", "asx", "nasdaq")],
                "printed": [self._cell(exam, who, row, p, None) for who, row in (
                    ("phasemap", "watch"), ("momentum", "rule_b"), ("ignition", "own_floors"))
                    for p in ("both", "asx", "nasdaq")],
                "wrong_prices": [{**tag, "moves": [{"day": "2021-03-04", "times": 20.0},
                                                   {"day": "2021-03-05", "times": 0.05}]},
                                 *[{**tag, "row": "rule_b", "moves": [{"day": "2021-03-04", "times": 20.0}]}] * 2],
                "left_out": exam.left_out}

    @staticmethod
    def per_trade(exam):
        return {"sym": [t["sym"] for t in exam.trades], "px": [t["px"] for t in exam.trades]}


def dt_month(day: int) -> int:
    return int(np.datetime64(int(day), "D").astype("datetime64[M]").astype(np.int64))


# -- the made-up world: two markets, two funds, a download that is a dict ------

def _names(frames, sfx="") -> list[dict]:
    return [{"symbol": t.removesuffix(sfx), "yf": t, "name": f"{t} Limited", "sector": "Materials"}
            for t in frames]


def made_up_prices() -> dict:
    asx, stw = market(9, DAYS, seed=21, prefix="A", suffix=".AX", young=0.2)
    nas, qqq = market(7, DAYS, seed=22, prefix="U", young=0.2)
    return {"asx": asx, "nasdaq": nas, "funds": {"STW.AX": stw, "QQQ": qqq}}


def replaced(prices: dict, put) -> types.SimpleNamespace:
    """Everything the module fetches, replaced by ``put(where, name, value)``. A test may edit what it gets back:
    ``lists`` (what a market's list holds) and ``frames`` (what the download has)."""
    w = types.SimpleNamespace(
        lists={"asx": _names(prices["asx"], ".AX"), "nasdaq": _names(prices["nasdaq"])},
        frames={**prices["asx"], **prices["nasdaq"], **prices["funds"]}, asked=[])

    def fetch(mk, uni, period):
        w.asked += [(mk, u["yf"], period) for u in uni]
        got = {u["yf"]: w.frames[u["yf"]] for u in uni if u["yf"] in w.frames}
        return got, {"mode": "stub", "by_source": {"stub": len(got)}}
    put(vb, "fetch_market_frames", fetch)
    put(vp, "market_names", lambda mk, limit: (copy.deepcopy(w.lists[mk]), {"product_rule": {"universe_removed": 2}}))
    put(lt, "_rules", lambda: RULES)
    put(lt.rp, "code_commit", lambda: "abc1234")
    put(lt, "utc_now_iso", lambda: "2026-12-23T02:00:00Z")
    put(universe, "_CACHE_MIN", {})                                 # a real list has hundreds of names
    return w


@pytest.fixture(scope="module")
def prices():
    return made_up_prices()


@pytest.fixture
def world(monkeypatch, prices):
    return replaced(prices, monkeypatch.setattr)


def _run(tmp_path, pieces: int, order=None, workers: str = "1") -> pathlib.Path:
    """plan and every piece, as the workflow calls them; the folder they wrote to."""
    at = tmp_path / f"in{pieces}"
    if pieces not in config.LENS_TRIAL_PIECE_CHOICES:
        lt.atomic_write(at / "universe.json", json.dumps(lt.make_list(pieces)))
    else:
        assert lt.main(["plan", "--pieces", str(pieces), "--out", str(at / "universe.json")]) == 0
    for k in order or range(1, pieces + 1):
        assert lt.main(["piece", "--universe", str(at / "universe.json"), "--piece", str(k),
                        "--workers", workers, "--out", str(at / "pieces")]) == 0
    return at


def _refused(fn, *a) -> list[str]:
    with pytest.raises(lt.Refused) as e:
        fn(*a)
    return e.value.problems


# -- the list ------------------------------------------------------------------

def test_the_plan_lists_every_name_once_and_hands_out_the_matrix(world, tmp_path, capsys):
    assert lt.main(["plan", "--out", str(tmp_path / "u.json"), "--github-output", str(tmp_path / "gh")]) == 0
    n = config.LENS_TRIAL_PIECES
    assert (tmp_path / "gh").read_text() == f"pieces={list(range(1, n + 1))}\ncount={n}\n"
    doc = lt.read_list(tmp_path / "u.json")
    assert list(doc["markets"]) == list(config.LENS_TRIAL_MARKETS) and doc["period"] == config.LENS_TRIAL_PERIOD
    for mk, names in world.lists.items():
        assert doc["markets"][mk]["names"] == names
        cut = [u for k in range(1, n + 1) for u in lt.rp.piece_names(doc, k)[mk]]
        assert sorted(u["yf"] for u in cut) == sorted(u["yf"] for u in names), "each name in one piece"
    out = capsys.readouterr().out
    assert "asx: 9 names (2 listed products left out, funds too)" in out and doc["digest"] in out


def test_a_list_that_is_not_the_market_is_refused(world, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(universe, "_CACHE_MIN", {"asx": 10, "nasdaq": 7})
    assert _refused(lt.make_list, 2) == [
        "asx: only 9 names came back; that is a fallback list, not the market"]
    world.lists["asx"] = []
    world.lists["nasdaq"].append(dict(world.lists["nasdaq"][0]))
    assert _refused(lt.make_list, 2) == ["asx: the list came back empty", "nasdaq: U0000 listed twice"]
    assert lt.main(["plan", "--out", str(tmp_path / "u.json")]) == 2
    out = capsys.readouterr().out
    assert "::error::four-way test plan: 2 problem(s), nothing reported: asx: the list came back empty" in out
    assert not (tmp_path / "u.json").exists()


def test_a_checkout_that_cannot_name_its_commit_makes_no_list(world, monkeypatch):
    monkeypatch.setattr(lt.rp, "code_commit", lambda: "")
    assert _refused(lt.make_list, 2) == [
        "nobody can tell which commit this code is, so a piece made by another one would not be seen"]


def test_only_the_buttons_own_counts_are_taken():
    assert lt.pieces_for("auto") == config.LENS_TRIAL_PIECES
    assert [lt.pieces_for(str(n)) for n in config.LENS_TRIAL_PIECE_CHOICES] == [*config.LENS_TRIAL_PIECE_CHOICES]
    assert "pieces must be auto or one of" in _refused(lt.pieces_for, "5")[0]


def test_a_list_changed_by_hand_is_refused(world, tmp_path):
    doc = lt.make_list(2)
    p = tmp_path / "u.json"
    doc["markets"]["asx"]["names"].pop()
    p.write_text(json.dumps(doc))
    assert "was changed after it was made" in _refused(lt.read_list, p)[0]
    p.write_text(json.dumps({"kind": "another list", "schema": 1, "markets": {}, "digest": ""}))
    assert "not a four-way test list" in _refused(lt.read_list, p)[0]
    p.write_text("{")
    assert "cannot be read" in _refused(lt.read_list, p)[0]


# -- the settings digest ---------------------------------------------------------

def test_every_setting_the_test_reads_moves_the_digest(monkeypatch):
    import phasemap.config as pm
    from scanner.momentum import config as mo
    was = lt.settings()
    assert was == lt.settings() and was["rulesets"] == {
        "phasemap": pm.RULESET_VERSION, "momentum": mo.RULESET_VERSION,
        "ignition": config.IGNITION_RULESET_VERSION}
    moves = [(config, "LENS_TRIAL_ALIKE_N", 49), (config, "LENS_TRIAL_MIN_ERRORS", 2.0),
             (config, "IGNITION_COIL_PCT", 1), (config, "VIVEK_BOT_MIN_ADV", {"asx": 1.0}),
             (config, "VIVEK_BOT_MIN_PRICE", {"asx": 0.5}), (config, "VIVEK_BOT_MAX_STOP_PCT", 30.0),
             (config, "VIVEK_BOT_POSITION_NOTIONAL", 5000.0), (config, "VIVEK_SLIPPAGE_BPS", {"asx": 1.0}),
             (config, "VIVEK_COMMISSION_BPS", {"asx": 1.0}),
             (config, "VIVEK_ASSUMED_BROKER_MIN_FEE", {"asx": 1.0}), (config, "MARKETS", {}),
             (mo, "BT_SCALE", {}), (mo, "MIN_DOLLAR_ADV", {}), (mo, "RULESET_VERSION", "9"),
             (mo, "DEFAULTS", dataclasses.replace(mo.DEFAULTS, **_other(mo.DEFAULTS))),
             (pm, "CONFIG", dataclasses.replace(pm.CONFIG, **_other(pm.CONFIG))),
             (pm, "RULESET_VERSION", "9")]
    for where, name, value in moves:
        with monkeypatch.context() as m:
            m.setattr(where, name, value, raising=name != "IGNITION_COIL_PCT")
            assert lt.settings()["digest"] != was["digest"], f"{where.__name__}.{name}"
    assert lt.settings() == was


def _other(cfg) -> dict:
    """One number of a settings class, moved."""
    f = next(f for f in dataclasses.fields(cfg) if type(getattr(cfg, f.name)) in (int, float))
    return {f.name: getattr(cfg, f.name) + 1}


def test_no_part_reads_a_setting_the_digest_does_not_cover():
    """Two pieces run under different settings must be told apart, so a setting a
    part starts to read has to go into the digest too."""
    covered = {n for n in dir(config) if n.startswith(("LENS_TRIAL_", "IGNITION_", "SPEC_"))} | set(lt._BORROWED)
    for f in sorted((ROOT / "scanner").glob("lens_trial*.py")):
        read = {n.attr for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "config"}
        assert read, f"{f.name} reads its numbers off config by name"
        assert read <= covered, f"{f.name} reads {sorted(read - covered)}, which no digest covers"


# -- a piece --------------------------------------------------------------------

def _same_bars(a, b) -> None:
    assert [x.ticker for x in a] == [x.ticker for x in b]
    for x, y in zip(a, b, strict=True):
        for f in dataclasses.fields(Bars):
            p, q = getattr(x, f.name), getattr(y, f.name)
            if isinstance(p, np.ndarray):
                assert p.dtype == q.dtype and p.tobytes() == q.tobytes(), f"{x.ticker} {f.name}"
            else:
                assert p == q, f"{x.ticker} {f.name}"


def test_a_piece_comes_back_from_disk_to_the_last_bit(world, tmp_path):
    doc = lt.make_list(2)
    got = lt.run_piece(doc, 1)
    lt.save_piece(tmp_path, got)
    back = lt.load_piece(tmp_path, 1)
    _same_bars(got["shares"], back["shares"])
    _same_bars(got["funds"], back["funds"])
    assert back["trades"] == json.loads(json.dumps(got["trades"])) and back["trades"]
    assert {k: v for k, v in back["head"].items() if k != "numbers"} == got["head"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["piece-01.json", "piece-01.npz"], "no temp file left"
    assert back["shares"][0].c.dtype == np.float64
    # the bars are the download's own, so a price in a trade is a price in the bars
    assert back["shares"][0].c.tobytes() == world.frames["A0000.AX"]["Close"].to_numpy().tobytes()


def test_the_funds_come_with_piece_1_only_and_every_name_is_asked_for_ten_years(world, tmp_path):
    _run(tmp_path, 2)
    asked = [t for _, t, _ in world.asked]
    assert sorted(asked) == sorted([u["yf"] for names in world.lists.values() for u in names]
                                   + list(config.LENS_TRIAL_FUND.values())), "each once"
    assert {p for _, _, p in world.asked} == {config.LENS_TRIAL_PERIOD}


def test_a_missing_or_short_index_fund_fails_the_piece(world):
    doc = lt.make_list(2)
    whole = world.frames["QQQ"]
    del world.frames["QQQ"]
    assert _refused(lt.run_piece, doc, 1) == ["no price for the nasdaq index fund QQQ: run it again"]
    world.frames["QQQ"] = whole.iloc[900:]
    assert "QQQ has bars only from" in _refused(lt.run_piece, doc, 1)[0]
    assert lt.run_piece(doc, 2)["funds"] == [], "the funds are piece 1's job"


def test_no_price_at_all_fails_the_piece_and_a_thin_one_is_let_through(world, tmp_path, capsys):
    doc = lt.make_list(2)
    for u in lt.rp.piece_names(doc, 2)["nasdaq"]:
        del world.frames[u["yf"]]
    assert _refused(lt.run_piece, doc, 2) == ["piece 2 got no price at all for nasdaq: run it again"]
    del world.frames["A0002.AX"]                                    # one of piece 1's five ASX names
    lt.atomic_write(tmp_path / "u.json", json.dumps(doc))
    assert lt.main(["piece", "--universe", str(tmp_path / "u.json"), "--piece", "1", "--workers", "1",
                    "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert ("::warning::four-way test: piece 1 got prices for only 4 of the 5 asx names it asked for "
            "(80%, under the 90% line)") in out
    assert out.count("no price for") == 1 and "\n  no price for A0002.AX\n" in out, "by name, in the log"


def test_a_share_the_code_breaks_on_is_counted_and_named_and_the_piece_goes_on(world, monkeypatch, capsys,
                                                                              tmp_path):
    monkeypatch.setattr(config, "LENS_TRIAL_PIECE_MAX_FAILED", 0.5)
    world.lists["asx"][0]["name"] = "breaks the screens"
    world.lists["nasdaq"][0]["name"] = "broken bars"
    got = lt.run_piece(lt.make_list(2), 1)
    assert got["head"]["failed"] == [
        {"market": "nasdaq", "ticker": "U0000", "error": "KeyError: 'Close'"},
        # one plain line: the text of an error may hold anything
        {"market": "asx", "ticker": "A0000.AX", "error": "ZeroDivisionError: a bar / nobody expected ?"}]
    assert {t["sym"] for t in got["trades"]} == {b.ticker for b in got["shares"]} - {"A0000.AX"}
    assert "A0000.AX" in {b.ticker for b in got["shares"]}, "its bars stay: it can be a similar share"
    at = _run(tmp_path, 2)
    assert "::warning::four-way test: asx A0000.AX left out, the code broke on it" in capsys.readouterr().out
    assert len(lt.pool(lt.read_list(at / "universe.json"), at / "pieces")["failed"]) == 2


def test_the_code_breaking_on_more_than_a_few_shares_fails_the_piece(world, monkeypatch):
    doc = lt.make_list(1)
    world.lists["asx"][3]["name"] = "breaks the screens"
    broken = lt.make_list(1)
    lt.run_piece(doc, 1)
    line = 1 / 16                                                   # one share of the sixteen
    monkeypatch.setattr(config, "LENS_TRIAL_PIECE_MAX_FAILED", line)
    lt.run_piece(broken, 1)                                         # at the line is not over it
    monkeypatch.setattr(config, "LENS_TRIAL_PIECE_MAX_FAILED", line - 0.001)
    why = _refused(lt.run_piece, broken, 1)
    assert "the code broke on 1 of 16 shares, over the 6% line" in why[0]
    assert why[1] == "asx A0003.AX: ZeroDivisionError: a bar / nobody expected ?"


def test_two_worker_processes_find_what_one_finds(world):
    doc = lt.make_list(4)
    one, two = lt.run_piece(doc, 1, workers=1), lt.run_piece(doc, 1, workers=2)
    assert one["trades"] == two["trades"] and one["trades"]
    assert one["head"]["markets"] == two["head"]["markets"]


# -- the pool refuses anything less than one whole run -----------------------------

@pytest.fixture
def ran(world, tmp_path):
    """A whole run in two pieces: (the list, the pieces' folder)."""
    at = _run(tmp_path, 2)
    return lt.read_list(at / "universe.json"), at / "pieces"


def _edit(path: pathlib.Path, **changes) -> None:
    doc = json.loads(path.read_text())
    path.write_text(json.dumps({**doc, **changes}))


def test_a_missing_piece_is_refused(ran):
    doc, at = ran
    (at / "piece-02.npz").unlink()
    assert _refused(lt.pool, doc, at) == ["piece 2 of 2 is missing (piece-02.npz)"]
    (at / "piece-02.json").unlink()
    assert _refused(lt.pool, doc, at) == ["piece 2 of 2 is missing (piece-02.json)"]


def test_an_unreadable_or_swapped_piece_is_refused(ran):
    doc, at = ran
    whole = (at / "piece-02.npz").read_bytes()
    (at / "piece-02.npz").write_bytes(whole[:-9])                   # an upload cut short
    assert _refused(lt.pool, doc, at) == [
        "piece 2 of 2 cannot be read (ValueError: piece-02.npz is not the file it was saved with)"]
    (at / "piece-02.npz").write_bytes((at / "piece-01.npz").read_bytes())
    assert "is not the file it was saved with" in _refused(lt.pool, doc, at)[0]
    (at / "piece-02.npz").write_bytes(whole)
    lt.pool(doc, at)
    text = (at / "piece-02.json").read_text()
    (at / "piece-02.json").write_text("{")
    assert "piece 2 of 2 cannot be read (JSONDecodeError" in _refused(lt.pool, doc, at)[0]
    head = json.loads(text)
    for k in ("commit", "failed"):
        del head[k]
    (at / "piece-02.json").write_text(json.dumps(head))
    assert _refused(lt.pool, doc, at) == [
        "piece 2 of 2 cannot be read (ValueError: it does not say its commit, failed)"]
    (at / "piece-02.json").write_text(json.dumps({"kind": "vivek-full-replay-piece", "schema": 1}))
    assert "not a four-way test piece of this version" in _refused(lt.pool, doc, at)[0]


def test_the_same_piece_twice_is_refused(ran):
    doc, at = ran
    for ext in ("json", "npz"):
        (at / f"piece-02.{ext}").write_bytes((at / f"piece-01.{ext}").read_bytes())
    why = _refused(lt.pool, doc, at)
    assert "piece 2 of 2 says it is piece 1: the same piece twice" in why
    assert "asx A0000.AX turns up 2 times (piece 1 and 2)" in why


@pytest.mark.parametrize("change, says", [
    ({"list": "feedfeedfeedfeed"}, "was made for another list (feedfeedfeedfeed of 2026-12-23T02:00:00Z)"),
    ({"listed_at": "2026-12-22T00:00:00Z"}, "of 2026-12-22T00:00:00Z)"),
    ({"commit": "0ldc0de"}, "ran on commit 0ldc0de, not abc1234"),
    ({"settings": {"digest": "kinder", "rulesets": {}}}, "ran on other settings (kinder, not "),
    ({"period": "5y"}, "covers 5y, not 10y"),
    ({"of": 16}, "was cut for a run of 16"),
])
def test_a_piece_of_another_run_is_refused(ran, change, says):
    doc, at = ran
    _edit(at / "piece-02.json", **change)
    why = _refused(lt.pool, doc, at)
    assert len(why) == 1 and why[0].startswith("piece 2 of 2 ") and says in why[0]


def test_a_piece_that_holds_other_names_is_refused(ran):
    doc, at = ran
    got = lt.load_piece(at, 2)
    got["head"].pop("numbers")
    got["head"]["markets"]["asx"]["asked"].pop()
    got["shares"][0].ticker = "ZZZ.AX"
    got["funds"] = got["shares"][-1:]
    lt.save_piece(at, got)
    why = _refused(lt.pool, doc, at)
    assert [w.removeprefix("piece 2 of 2 ") for w in why] == [
        "did not ask for the names the list gives it", "holds ZZZ.AX, which the list does not give it",
        "holds trades in A0001.AX but no bars for them", "holds an index fund, piece 1's job"]
    got = lt.load_piece(at, 1)
    got["head"].pop("numbers")
    got["funds"].pop()
    lt.save_piece(at, got)
    assert "piece 1 of 2 does not hold the two index funds" in _refused(lt.pool, doc, at)


def test_a_piece_too_many_and_a_newer_checkout_are_refused(ran, monkeypatch):
    doc, at = ran
    (at / "piece-03.json").write_text("{}")
    assert _refused(lt.pool, doc, at) == ["piece-03.json: not a piece of this run of 2"]
    monkeypatch.setattr(lt.rp, "code_commit", lambda: "newer")
    assert "this code's commit is 'newer', the list's is 'abc1234'" in _refused(lt.pool, doc, at)


def test_every_fault_is_listed_and_the_command_ends_red(ran, capsys, tmp_path):
    doc, at = ran
    (at / "piece-01.npz").unlink()
    _edit(at / "piece-02.json", commit="0ldc0de", period="5y")
    assert lt.main(["pool", "--universe", str(at.parent / "universe.json"), "--pieces", str(at),
                    "--workers", "1", "--out", str(tmp_path / "r.json"),
                    "--summary-md", str(tmp_path / "s.md")]) == 2
    out = capsys.readouterr().out
    assert "::error::four-way test pool: 3 problem(s), nothing reported: piece 1 of 2 is missing" in out
    for line in ("  - piece 1 of 2 is missing (piece-01.npz)", "  - piece 2 of 2 covers 5y, not 10y",
                 "  - piece 2 of 2 ran on commit 0ldc0de, not abc1234", "To heal it"):
        assert line in out, line
    assert not (tmp_path / "r.json").exists() and not (tmp_path / "s.md").exists()


# -- the pool puts them back as one run ----------------------------------------------

def _pooled(tmp_path, pieces, order=None) -> dict:
    at = _run(tmp_path, pieces, order)
    return lt.pool(lt.read_list(at / "universe.json"), at / "pieces")


def test_one_piece_and_three_give_the_same_shares_sessions_trades_and_counts(world, tmp_path):
    world.lists["asx"].reverse()                                    # the list's order is its own, not A to Z
    one, three = _pooled(tmp_path, 1), _pooled(tmp_path, 3, order=(3, 1, 2))
    for mk, names in world.lists.items():
        _same_bars(one["shares"][mk], three["shares"][mk])
        assert [b.ticker for b in three["shares"][mk]] == [u["yf"] for u in names], "the list's own order"
        assert one["sessions"][mk].tobytes() == three["sessions"][mk].tobytes()
        assert one["trades"][mk] == three["trades"][mk] and len(one["trades"][mk]) > 100
        _same_bars([one["funds"][mk]], [three["funds"][mk]])
    assert json.dumps(one["counts"]) == json.dumps(three["counts"])
    assert not any(one["off_calendar"].values()) and not any(three["off_calendar"].values())


def test_a_trade_not_bought_on_the_session_after_its_signal_is_left_out_and_counted(ran):
    doc, at = ran
    was = lt.pool(doc, at)
    got = lt.load_piece(at, 2)
    got["head"].pop("numbers")
    mine = [t for t in got["trades"] if t["mk"] == "asx"]
    days = was["sessions"]["asx"].tolist()
    mine[0]["day"] = days[days.index(mine[0]["day"]) + 1]           # bought a session late
    mine[1]["sig"] -= 1 if mine[1]["sig"] - 1 not in days else 3    # decided on a day the market was shut
    assert mine[1]["sig"] not in days
    lt.save_piece(at, got)
    now = lt.pool(doc, at)
    assert now["off_calendar"]["asx"] == [mine[0], mine[1]] and not now["off_calendar"]["nasdaq"]
    assert len(now["trades"]["asx"]) == len(was["trades"]["asx"]) - 2


def test_the_calendar_is_read_off_every_share_not_off_one_piece(world, tmp_path, monkeypatch):
    """A day the vendor sent no volume for piece 1's names is still a session when the
    other piece's traded, and the report says that the pieces disagreed."""
    mine = world.lists["asx"][0::2]
    day = world.frames["A0000.AX"].index[1200]
    for u in mine:
        frame = world.frames[u["yf"]].copy()
        frame.loc[frame.index == day, "Volume"] = 0
        world.frames[u["yf"]] = frame
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    at = tmp_path / "in2"
    got, odd = lt.pool(lt.read_list(at / "universe.json"), at / "pieces"), lt._day(str(day.date()))
    first = [b for b in got["shares"]["asx"] if b.ticker in {u["yf"] for u in mine}]
    assert odd not in sessions_of(first) and odd in got["sessions"]["asx"]
    assert got["calendar_days_apart"] == {"asx": 1, "nasdaq": 0}
    assert "- ASX: the pieces' own calendars and the one all the shares give together differ 1 times" in md
    assert "- NASDAQ: the pieces' own calendars" not in md


def test_a_hole_in_the_index_funds_prices_is_said(world, tmp_path, monkeypatch):
    """The fund is one opponent for everybody, so a day it has no price for touches every figure against it."""
    days = world.frames["QQQ"].index
    counted = days[days >= config.LENS_TRIAL_FROM]
    world.frames["QQQ"] = world.frames["QQQ"].drop([*days[50:52], *counted[700:703]])
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    assert {mk: m["fund_gaps"] for mk, m in rep["run"]["markets"].items()} == {"asx": 0, "nasdaq": 3}
    assert "- NASDAQ: the index fund has no price on 3 of the market's sessions since 2019-01-01; its last close" in md
    assert "- ASX: the index fund has no price" not in md


# -- the whole run and its report ------------------------------------------------------

def _report(world, tmp_path, monkeypatch, pieces, blind_passes=0, order=None, workers="1"):
    """(what main returned, the report file, the report as markdown, the stand-in marking)."""
    marking = Marking(blind_passes)
    monkeypatch.setattr(lt, "_score", lambda: marking)
    at = _run(tmp_path, pieces, order)
    code = lt.main(["pool", "--universe", str(at / "universe.json"), "--pieces", str(at / "pieces"), "--workers",
                    workers, "--out", str(at / "r.json"), "--summary-md", str(at / "s.md")])
    return code, json.loads((at / "r.json").read_text()), (at / "s.md").read_text(encoding="ascii"), marking


def _no_cut(o):
    """A report without what says how the work was cut and how long it took."""
    drop = ("pieces", "minutes", "longest", "bars_end")
    return {**o, "run": {k: v for k, v in o["run"].items() if k not in drop}}


def test_a_run_in_three_pieces_is_the_run_in_one_figure_for_figure(world, tmp_path, monkeypatch, capsys):
    code, one, md_one, _ = _report(world, tmp_path, monkeypatch, 1)
    assert code == 0 and sum(c["trades"] for c in one["answer"]["cells"]) > 500
    capsys.readouterr()
    code, three, md, _ = _report(world, tmp_path, monkeypatch, 3, order=(2, 3, 1))
    # as text: the last digit, the order of the keys and 1 against 1.0 count too
    assert code == 0 and json.dumps(_no_cut(three)) == json.dumps(_no_cut(one))
    cut = re.compile(r"- \d pieces from one list made [^\n]*")
    assert cut.sub("", md) == cut.sub("", md_one) and md != md_one
    assert md.strip() in capsys.readouterr().out, "a cloud session reads the log, so every table is in it"


def test_the_blind_runs_are_marked_and_told_before_any_answer(world, tmp_path, monkeypatch, capsys):
    n, most = config.LENS_TRIAL_BLIND_RUNS, config.LENS_TRIAL_BLIND_MAX_PASSES
    code, rep, md, marking = _report(world, tmp_path, monkeypatch, 2, blind_passes=most)
    assert code == 0 and marking.said == [*(f"blind {k}" for k in range(n)), "mark"]
    said = f"Blind runs: {most} of {n} passed somewhere; up to {most} of {n} is what luck does. "
    said += "The marking passed its own check."
    out = capsys.readouterr().out
    assert out.index(said) < out.index("(the stand-in works out the answers)") < out.index("# The four-way test")
    assert "::warning::" not in out
    assert rep["blind"]["ok"] and rep["blind"]["where"] == [["momentum", "asx", most]]
    assert f"- they passed in: Momentum ASX ({most})\n" in md and "NO ANSWER" not in md
    assert "They are marked on check 1 alone, the lead over similar shares" in md
    lean = {"average, in errors": lt._num(rep["blind"]["errors_mean"]),
            "spread": lt._num(rep["blind"]["errors_spread"], sign=False)}
    assert f"averaged {lean['average, in errors']} errors with a spread of {lean['spread']}; fair marking gives" in md
    assert _read_table(md, "## Can the marking be trusted?") == [
        {"on the days of": "Momentum", "where": "ASX", **lean}], "a lean in one place shows as one"
    assert lean["average, in errors"] == lt._num((3.0 * most - 0.1 * (n - most)) / n)
    assert {c["verdict"] for c in rep["answer"]["cells"]} <= {"PASS", "NOT SHOWN"}


def _pick(exam, k):
    """A blind run a worker process can be handed: it passes when its number is in the exam."""
    return {"k": k, "bar": 2.6, "passes": [["momentum", "asx"]] if k in exam else [],
            "cells": [{"t": float(k)}, {"t": None}]}


def test_the_blind_runs_over_two_processes_are_those_of_one(monkeypatch):
    monkeypatch.setattr(lt, "_score", lambda: types.SimpleNamespace(blind_run=_pick, blind_verdict=Marking.blind_verdict))
    one, two = lt.blind_runs({3, 7}, 1), lt.blind_runs({3, 7}, 2)
    assert one == two and [r["k"] for r in two["each"]] == list(range(config.LENS_TRIAL_BLIND_RUNS))
    assert two["passed"] == 2 and two["errors_mean"] == (config.LENS_TRIAL_BLIND_RUNS - 1) / 2


def test_too_many_blind_passes_and_nobody_gets_an_answer(world, tmp_path, monkeypatch, capsys):
    """One more than allowed: the figures are printed, every verdict is NO ANSWER,
    and the report opens with why."""
    n, most = config.LENS_TRIAL_BLIND_RUNS, config.LENS_TRIAL_BLIND_MAX_PASSES
    code, rep, md, _ = _report(world, tmp_path, monkeypatch, 2, blind_passes=most + 1)
    assert code == 0, "the run did its work: the page stays green and the report says it"
    assert not rep["blind"]["ok"]
    assert [c["verdict"] for c in rep["answer"]["cells"]] == ["NO ANSWER"] * 12
    first = next(line for line in md.splitlines()[1:] if line)
    assert first.startswith(f"**NO ANSWER.** {most + 1} of {n} blind runs passed somewhere, and the most allowed is {most}")
    table = _read_table(md, "## The answer")
    assert [r["verdict"] for r in table] == ["NO ANSWER"] * 12, "every verdict"
    assert all(r["errors"] != "-" and r["failed"] for r in table), "the figures stay, to find the fault with"
    assert md.count("what luck does. THE MARKING FAILED ITS OWN CHECK.") == 2 and "passed its own check" not in md
    assert "**NO ANSWER: the blind runs say the marking is wrong.**" in md and "Nobody passed" not in md
    assert "::warning::four-way test: NO ANSWER" in capsys.readouterr().out


def _read_table(md: str, heading: str) -> list[dict]:
    """The first table under a heading, read back from the printed report."""
    lines = md[md.index(heading + "\n"):].splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith("| "))
    rows = []
    for line in lines[at:]:
        if not line.startswith("|"):
            break
        rows.append([c.strip() for c in line.strip("|").split("|")])
    assert all(set(c) == {"-"} for c in rows[1])
    return [dict(zip(rows[0], r, strict=True)) for r in rows[2:]]


def _figure(text: str) -> float:
    return float(text.replace(",", ""))


def _at_least(text: str, line: float, exact: float) -> bool:
    """Is a printed figure at or above ``line``? One printed too close to it to tell by is read in the report file."""
    assert abs(_figure(text) - exact) < 0.051, (text, exact)
    return exact >= line if abs(_figure(text) - line) < 0.051 else _figure(text) > line


def _above_zero(row: dict, columns: dict) -> bool:
    return all(_at_least(row[title], 1e-12, exact) for title, exact in columns.items())


def _redo_the_marking(md: str, rep: dict) -> set[str]:
    """Every cell of the answer worked out again from the three printed monthly tables, by the recipe printed above
    them, and held to the printed answer: the errors, the lead a trade, the four halves and which checks failed.
    Check 4 comes from its own column, check 6 from the table without the wrong prices, which is held to the report
    file. Returns the checks that failed somewhere."""
    answer, again = _read_table(md, "## The answer"), _read_table(md, "### Without them (check 6)")
    lead = _read_table(md, "### Over the similar shares (checks 1 and 2)")
    fund = _read_table(md, "### Over the index fund, after fees (check 3)")
    even = _read_table(md, "### Over the similar shares with the same money at work (check 5)")
    assert all([r["month"] for r in t] == rep["answer"]["months"] for t in (lead, fund, even)) and len(lead) == 96
    assert len(answer) == len(again) == 12 and len(lead[0]) == 13
    assert "the sum of the months before 2023-01, *late* the rest" in md
    size = config.VIVEK_BOT_POSITION_NOTIONAL / 1000
    late, seen = np.array([r["month"] >= "2023-01" for r in lead]), set()
    errors_of = lambda x: x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))
    for row, less, cell in zip(answer, again, rep["answer"]["cells"], strict=True):
        column = f"{row['who']} {row['where']}"
        assert (less["who"], less["where"]) == (row["who"], row["where"])
        x, f, e = (np.array([float(r[column]) for r in t]) for t in (lead, fund, even))
        assert abs(x - cell["months"]["lead"]).max() <= 5.1e-7, "six decimals"
        n = int(row["trades"].replace(",", ""))
        too_few = int(row["months held"]) < config.LENS_TRIAL_MIN_MONTHS
        if not n:
            assert not x.any() and not f.any() and not e.any() and row["errors"] == "-"
            assert row["verdict"] == "TOO FEW"
            continue
        assert np.count_nonzero(x) <= int(row["months held"]), "no lead in a month nothing was held in"
        errors, errors_5 = errors_of(x), errors_of(e)
        assert abs(errors - cell["lead"]["t"]) < 1e-3 and abs(errors - _figure(row["errors"])) < 0.006, column
        assert abs(errors_5 - _figure(row["check 5 errors"])) < 0.006, column
        assert abs(_figure(row["lead %"]) - 100 * x.sum() / n) < 0.006, column
        halves = {"early $k": x[~late].sum(), "late $k": x[late].sum(),
                  "fund early $k": f[~late].sum(), "fund late $k": f[late].sum()}
        for k, v in halves.items():
            assert abs(_figure(row[k]) - v * size) < 0.051, (column, k)
        bar, clean = _figure(row["the bar"]), cell["clean"]
        year = lambda line, c: line["check 4 %"] == "not asked" or _above_zero(line, {
            "check 4 %": 100 * c["year"]["per_trade"]})
        assert int(less["left out"].replace(",", "")) == n - clean["trades"]
        first_five = clean["trades"] and [
            _at_least(less["errors"], bar, clean["lead"]["t"]),
            _above_zero(less, {f"{k} $k": clean["lead"][k] * size for k in ("early", "late")}),
            _above_zero(less, {f"fund {k} $k": clean["fund"][k] * size for k in ("early", "late")}),
            year(less, clean), _at_least(less["check 5 errors"], bar, clean["scaled"]["t"])]
        passed = (errors >= bar, min(halves["early $k"], halves["late $k"]) > 0,
                  min(halves["fund early $k"], halves["fund late $k"]) > 0, year(row, cell), errors_5 >= bar,
                  bool(first_five) and all(first_five))
        failed = [str(i) for i, ok in enumerate(passed, 1) if not ok]
        shown = failed if failed == ["6"] else [k for k in failed if k != "6"]     # it only asks the others again
        assert row["failed"] == (", ".join(shown) or "none"), column
        assert row["verdict"] == ("TOO FEW" if too_few else "NOT SHOWN" if failed else "PASS"), column
        seen |= set(failed)
    return seen


def test_check_6_is_named_only_where_it_alone_stopped_a_pass():
    said = lambda **checks: lt._failed_checks({"checks": {**dict.fromkeys(lt._CHECK, True), **checks}})
    assert said() == "none" and said(no_wrong_prices=False) == "6"
    assert said(beats_luck=False, no_wrong_prices=False) == "1"
    assert said(both_halves=False, same_jumpiness=False, no_wrong_prices=False) == "2, 5"


def test_the_marking_can_be_redone_from_the_printed_months(world, tmp_path, monkeypatch):
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    assert {"1", "2", "3", "5", "6"} <= _redo_the_marking(md, rep), "the made-up answers must fail each way"


def _signals_add_up(md: str) -> list[dict]:
    """Signals less every refusal are the trades, and the trades less what was left out afterwards are the trades of
    the answer (and of the rows beside it). Returns the table."""
    marked = {(r["who"], r["where"]): _figure(r["trades"])
              for heading in ("## The answer", "## Beside the answer, never judged") for r in _read_table(md, heading)}
    table = _read_table(md, "## Signals that made no trade")
    screens = [r for r in table if r["signals"] != "-"]
    assert len(screens) == 12, "two markets, six rows"
    for r in screens:
        why = [w.rsplit(" ", 1) for w in r["why not, and how often"].split("; ") if w != "-"]
        after = sum(_figure(n) for w, n in why if w.endswith("(bought, then left out)"))
        refused = sum(_figure(n) for _, n in why) - after
        assert _figure(r["signals"]) - refused == _figure(r["trades"]), r
        assert _figure(r["trades"]) - after == marked[r["who"], r["where"]], r
    return table


def test_the_table_of_signals_adds_up_to_the_answer(ran, monkeypatch, tmp_path):
    """Whatever became of a signal is in the table once: refused, bought and marked,
    bought on a day the pooled calendar does not have, or bought with nothing to compare it with."""
    doc, at = ran
    got = lt.load_piece(at, 2)
    got["head"].pop("numbers")
    late = [t for t in got["trades"] if (t["mk"], t["who"], t["row"]) == ("nasdaq", "phasemap", "watch")][:3]
    for t in late:
        t["sig"] -= 1000
    lt.save_piece(at, got)
    monkeypatch.setattr(lt, "_score", Marking)
    md = "\n".join(lt.report_lines(lt.pooled_report(doc, at)))
    table = {(r["who"], r["where"]): r for r in _signals_add_up(md)}
    for row, want in {("PhaseMap, Watch cards", "NASDAQ"): "not the next session (bought, then left out) 3",
                      ("Momentum", "ASX"): "too few similar shares (bought, then left out) 1"}.items():
        assert want in table[row]["why not, and how often"].split("; ")
    plain = table["Plain rule", "NASDAQ"]
    assert (plain["signals"], plain["trades"]) == ("-", "-"), "the plain rule has no signals to count, which is not none"
    assert "- NASDAQ: 3 trades left out, not bought on the session right after their signal" in md


ORDER = ["# The four-way test", "## In short", "## What was run", "## Can the marking be trusted?", "## The answer",
         "## What could still be hiding", "## What no figure here can tell", "## The money", "## Each year",
         "## Beside the answer, never judged",
         "## Stops sold at the day's low", "## The fund paying fees too", "## Were the days good ones?",
         "## Without the best trades", "## How alike the similar shares were", "## Signals that made no trade",
         "## Wrong prices", "## Shares the code broke on", "## Every month, to redo the marking"]


def test_the_report_reads_top_to_bottom_and_every_table_says_how_to_read_it(world, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LENS_TRIAL_PIECE_MAX_FAILED", 0.5)
    world.lists["asx"][0]["name"] = "breaks the screens"
    del world.frames["A0002.AX"]                                    # piece 1 of two: 4 of its 5 ASX names
    for t in [u["yf"] for u in world.lists["nasdaq"][1::2]]:        # piece 2 was run again a day earlier
        world.frames[t] = world.frames[t].iloc[:-1]
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    assert [line for line in md.splitlines() if re.match("##? ", line)] == ORDER
    opening = md.splitlines()[2:5]
    assert opening[0].startswith("- **LOW PRICES**: piece 1 got prices for only 4 of the 5 asx names it asked for (80%")
    assert opening[1].startswith("- **PRICED ON DIFFERENT DAYS**: NASDAQ bars end on 2026-12-17 in piece 2, "
                                 "2026-12-18 in piece 1.") and opening[2] == ""
    for part in re.split(r"\n(?=##? )", md)[1:]:
        if "\n| " in part and "Every month" not in part:
            for block in part.split("\n\n| ")[:-1]:
                assert "How to read it: " in block, part.splitlines()[0]
    for want in ("- ASX: prices for 8 of 9 names, bars from 2018-07-", "index fund STW.AX", "- commit abc1234, settings",
                 f"settings {rep['run']['settings']['digest']}", "PhaseMap 1.4.1, Momentum 1.0.0, Ignition 1.0.0",
                 "| ASX | A0000.AX | ZeroDivisionError: a bar / nobody expected ? |",
                 "| ASX | A0001.AX | 2021-03-04 | x20.00 | Momentum (1); Momentum, rule B (2) |",
                 "| 2021-03-05 | x0.0500 |",
                 "(1% of a $2,500 trade is $25)", "| PhaseMap | both |", "| none | A000"):
        assert want in md, want
    left = {r["share left %"] for r in _read_table(md, "## Without the best trades")}
    assert left == {"none", "62", "-"}, "a lead that is gone, two thirds of it, and none to begin with"
    assert "nan" not in md.lower().replace("finance", "") and "None |" not in md and "np." not in md


def test_the_first_screen_gives_the_answer(world, tmp_path, monkeypatch):
    """Whoever opens the page reads the verdicts before anything else, the same ones as in the answer below, and what
    a pass is not."""
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    top = md[: md.index("## What was run")]
    assert top.startswith("# The four-way test\n\n## In short\n\n**") and len(top.splitlines()) <= 20
    assert lt.blind_line(rep["blind"]) in top and "not a go for real money" in top
    answer = {(r["who"], r["where"]): f"{r['verdict']} ({r['lead %']}%)" for r in _read_table(md, "## The answer")}
    short = _read_table(md, "## In short")
    assert {(r["who"], where): r[where] for r in short for where in ("both", "ASX", "NASDAQ")} == answer
    for won, says in ((("PASS", "NOT SHOWN"), "Passed: PhaseMap (both markets together)."),
                      (("NOT SHOWN", "NOT SHOWN"), "Nobody passed anywhere."),
                      (("NOT SHOWN", "PASS"), "Passed: PhaseMap (ASX).")):
        for c in rep["answer"]["cells"]:
            c["verdict"] = "TOO FEW"
        rep["answer"]["cells"][0]["verdict"], rep["answer"]["cells"][1]["verdict"] = won
        assert "\n".join(lt.report_lines(rep)).count(f"**{says}**") == 2, "at the top and over the table"


def test_the_report_promises_no_more_than_the_test_can_tell(world, tmp_path, monkeypatch):
    _, _, md, _ = _report(world, tmp_path, monkeypatch, 2)
    for want in ("companies that are still listed today", "one step on a 5 cent share is 2%",
                 "A$6 or US$1 a fill is assumed", "check 1 would see it 8 times in 10, and the other checks could still",
                 "They cannot pass, however good a figure looks", "That does not prove that it is worth nothing"):
        assert want in md, want


def test_every_column_prints_the_figure_its_title_names(world, tmp_path, monkeypatch):
    """The page is read without the code beside it: a figure under another one's title would be believed."""
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    pct, k, num = lt._pct, lt._thousands, lt._num
    bare = lambda show, *places: lambda x: show(x, *places, sign=False)
    share = lambda x: pct(x, 1)
    judged = {"lead %": ("lead.per_trade", pct), "error %": ("lead.error", bare(pct)), "errors": ("lead.t", num),
              "check 5 errors": ("scaled.t", num),
              "early $k": ("lead.early", k), "late $k": ("lead.late", k), "fund early $k": ("fund.early", k),
              "fund late $k": ("fund.late", k)}
    titles = {
        "## The answer": {**judged, "months held": ("months_held", str), "the bar": ("bar", bare(num)),
                          "verdict": ("verdict", str)},
        "### Without them (check 6)": {"left out": ("clean.left_out", str), **{
            title: (f"clean.{path}", show) for title, (path, show) in judged.items() if title != "error %"}},
        "## Beside the answer, never judged": {**judged, "check 4 %": ("year.per_trade", pct)},
        "## What could still be hiding": {"lead %": ("scaled.per_trade", pct), "from %": ("scaled.low", pct),
                                          "to %": ("scaled.high", pct),
                                          "smallest seen %": ("smallest_seen", bare(pct))},
        "## The money": {"sessions held": ("money.days_held", bare(num, 1)),
                         "open at once": ("money.at_once", bare(num, 1)),
                         "money in the market $": ("money.dollars", bare(num, 0)),
                         "contestant % a year": ("money.a_year_share.own", share),
                         "similar shares % a year": ("money.a_year_share.alike", share),
                         "fund % a year": ("money.a_year_share.fund", share)},
        "## Stops sold at the day's low": {"lead %": ("lead.per_trade", pct), "at the low %": ("worst.per_trade", pct),
                                           "errors": ("worst.t", num), "fund early $k": ("worst_fund.early", k),
                                           "fund late $k": ("worst_fund.late", k)},
        "## The fund paying fees too": {"fund free %": ("fund.per_trade", pct), "fund pays %": ("fund_pays.per_trade", pct),
                                        "fund pays, early $k": ("fund_pays.early", k), "late $k": ("fund_pays.late", k)},
        "## Were the days good ones?": {"better days, % a trade": ("timing.per_trade", pct),
                                        "error %": ("timing.error", bare(pct)), "errors": ("timing.t", num)},
        "## How alike the similar shares were": {
            "move %": ("likeness.jumpy.0", bare(pct, 1)), "similar move %": ("likeness.jumpy.1", bare(pct, 1)),
            "dollars m": ("likeness.dollars.0", lambda x: bare(num, 1)(x / 1e6)),
            "similar dollars m": ("likeness.dollars.1", lambda x: bare(num, 1)(x / 1e6)),
            "year %": ("likeness.year.0", lambda x: pct(x, 0)), "similar year %": ("likeness.year.1", lambda x: pct(x, 0)),
            "check 4 year %": ("likeness.year.2", lambda x: pct(x, 0)), "wrong prices": ("likeness.similar_wrong", str)}}
    cells = {(lt._name(c), lt._WHERE[c["place"]]): c for c in rep["answer"]["cells"] + rep["answer"]["printed"]}
    for heading, columns in titles.items():
        table = _read_table(md, heading)
        assert len(table) >= 8 and set(columns) <= set(table[0]), heading
        for line in table:
            for title, (path, show) in columns.items():
                x = cells[line["who"], line["where"]]
                for step in path.split("."):
                    x = x[int(step)] if isinstance(x, list) else x[step]
                assert line[title] == show(x), (heading, line["who"], line["where"], title)
    for how, side in (("How to read it: the average lead over similar shares, in %, of the trades bought that year, "
                       "with the number of trades in brackets.", "lead"),
                      ("How to read it: the same trades' average lead over the index fund, after fees.", "fund")):
        for line in _read_table(md, how):
            for y in cells[line["who"], line["where"]]["by_year"]:
                want = f"{pct(y[side])} ({y['trades']:,})" if y["trades"] else "-"
                assert line[str(y["year"])] == want, (side, line["who"], y["year"])
    asked = {(r["who"], r["check 4 %"] != "not asked") for r in _read_table(md, "## The answer")}
    assert asked == {("PhaseMap", True), ("Momentum", True), ("Ignition", True), ("Plain rule", False)}


def test_what_was_refused_is_printed_by_reason(world, tmp_path, monkeypatch):
    frame = world.frames["U0001"].copy()
    frame.iloc[300:, frame.columns.get_loc("Volume")] = 0           # it stops trading: every buy after that is refused
    world.frames["U0001"] = frame
    _, rep, md, _ = _report(world, tmp_path, monkeypatch, 2)
    n = rep["refused"]["nasdaq"]["momentum"]["judged"]
    row = next(r for r in _signals_add_up(md) if (r["who"], r["where"]) == ("Momentum", "NASDAQ"))
    assert (row["signals"], row["trades"]) == (f"{n['signals']:,}", f"{n['trades']:,}")
    assert n["no_trade_next_session"] > 20 and n["wide_stop"] > 5
    most_first = [w.rsplit(" ", 1) for w in row["why not, and how often"].split("; ")]
    assert dict(most_first) == {k.replace("_", " "): f"{v:,}" for k, v in n.items() if k not in ("signals", "trades")}
    assert [int(k) for _, k in most_first] == sorted((int(k) for _, k in most_first), reverse=True)


def test_a_contestant_with_no_trades_reads_as_a_dash_never_as_zero(world, tmp_path, monkeypatch):
    marking = Marking()
    cell = marking._cell(types.SimpleNamespace(trades=[]), "ignition", "judged", "nasdaq", 2.71)
    monkeypatch.setattr(marking, "mark", (lambda exam, real=marking.mark: {
        **(a := real(exam)),
        "cells": [cell if (c["who"], c["place"]) == ("ignition", "nasdaq") else c for c in a["cells"]]}))
    monkeypatch.setattr(lt, "_score", lambda: marking)
    at = _run(tmp_path, 2)
    rep = lt.pooled_report(lt.read_list(at / "universe.json"), at / "pieces")
    row = _read_table("\n".join(lt.report_lines(rep)), "## The answer")[8]
    assert (row["who"], row["where"], row["trades"], row["months held"], row["verdict"]) == (
        "Ignition", "NASDAQ", "0", "0", "TOO FEW")
    assert {row[k] for k in ("lead %", "error %", "errors", "early $k", "fund late $k", "check 4 %", "check 5 errors")} == {"-"}


def test_a_trade_that_does_not_fit_its_bars_stops_the_run_with_a_plain_line(world, tmp_path, monkeypatch, capsys):
    def build(*a):
        raise ValueError("asx: 1 trades or sales were not bought at that day's open; the first is ...")
    monkeypatch.setattr(Marking, "build", staticmethod(build))
    at = _run(tmp_path, 2)
    monkeypatch.setattr(lt, "_score", Marking)
    assert lt.main(["pool", "--universe", str(at / "universe.json"), "--pieces", str(at / "pieces"), "--workers", "1",
                    "--out", str(at / "r.json")]) == 2
    assert "the marking stopped: asx: 1 trades or sales were not bought at that day's open" in capsys.readouterr().out
    assert not (at / "r.json").exists()


def test_ignitions_printed_row_is_compared_with_shares_on_ignitions_own_floors(monkeypatch):
    asked = []
    monkeypatch.setattr(lt, "_rules", lambda: types.SimpleNamespace(buyable=lambda bars, floors=None: asked.append(floors)))
    for mk in config.LENS_TRIAL_MARKETS:
        can = lt._buyable_of(mk)
        can["judged"]("bars"), can["own_floors"]("bars")
    assert asked == [None, (0.0, config.IGNITION_MIN_BASE_TURNOVER["asx"]),
                     None, (0.0, config.IGNITION_MIN_BASE_TURNOVER["nasdaq"])], "None = the bot's own floors"


def test_figures_never_read_minus_nothing():
    assert [lt._num(x) for x in (-0.001, 0.0, None, float("nan"), -0.006, 1234.5)] == [
        "0.00", "0.00", "-", "-", "-0.01", "+1,234.50"]
    assert (lt._pct(0.0123), lt._pct(0.0123, 1, sign=False), lt._thousands(4.0)) == ("+1.23", "1.2", "+10.0")


# -- the real parts ----------------------------------------------------------------------

REAL = all((ROOT / "scanner" / f"lens_trial_{part}.py").is_file() for part in ("rules", "score"))


@pytest.mark.skipif(not REAL, reason="the rules and the marking are not both in this checkout yet")
def test_the_real_rules_and_the_real_marking_fit_together(monkeypatch, tmp_path, capsys):
    """plan, pieces and pool with nothing replaced but the two downloads: one piece and two give the same report, the
    marking can be redone from the page, and every signal is accounted for. Eight shares have wrong prices in them."""
    asx, stw = market(14, 2520, seed=5, prefix="A", suffix=".AX", young=0.0)
    nas, qqq = market(12, 2520, seed=6, prefix="U", young=0.0)
    frames = {**asx, **nas, "STW.AX": stw, "QQQ": qqq}
    prices = ["Open", "High", "Low", "Close"]
    # false days, up or down ten times: in A0001 and U0002 every 90 sessions, in the others so far apart that they are
    # judged again before the next one
    for n, t in enumerate(("A0001.AX", "U0002", "A0004.AX", "A0007.AX", "A0009.AX", "U0005", "U0008", "U0010")):
        for k, i in enumerate(range(300 + 40 * n, 2500, 90 if n < 2 else 400)):
            frames[t].loc[frames[t].index[i], prices] *= 10.0 if k % 2 else 0.1
    monkeypatch.setattr(vb, "fetch_market_frames", lambda mk, uni, period: ({u["yf"]: frames[u["yf"]] for u in uni}, {}))
    monkeypatch.setattr(vp, "market_names", lambda mk, limit: (_names(asx, ".AX") if mk == "asx" else _names(nas), {}))
    monkeypatch.setattr(universe, "_CACHE_MIN", {})
    monkeypatch.setattr(lt.rp, "code_commit", lambda: "abc1234")
    monkeypatch.setattr(lt, "utc_now_iso", lambda: "2026-12-23T02:00:00Z")
    monkeypatch.setattr(config, "LENS_TRIAL_ALIKE_MIN", 2)          # a market this small has few of a kind
    monkeypatch.setattr(config, "LENS_TRIAL_LUCK_DRAWS", 300)
    monkeypatch.setattr(config, "LENS_TRIAL_BLIND_RUNS", 3)
    reports = []
    for pieces in (1, 2):
        at = _run(tmp_path, pieces)
        assert lt.main(["pool", "--universe", str(at / "universe.json"), "--pieces", str(at / "pieces"), "--workers", "1",
                        "--out", str(at / "r.json"), "--summary-md", str(at / "s.md")]) == 0
        reports.append(json.loads((at / "r.json").read_text()))
    assert json.dumps(_no_cut(reports[0])) == json.dumps(_no_cut(reports[1]))
    md = (at / "s.md").read_text(encoding="ascii")
    assert [line for line in md.splitlines() if re.match("##? ", line)] == ORDER
    assert not reports[1]["failed"] and _redo_the_marking(md, reports[1])
    from scanner.lens_trial_score import luck_bar
    lead = _read_table(md, "### Over the similar shares (checks 1 and 2)")
    months = np.array([[float(line[k]) for line in lead] for k in list(lead[0])[1:]])
    long_enough = [int(r["months held"]) >= config.LENS_TRIAL_MIN_MONTHS for r in _read_table(md, "## The answer")]
    assert f"luck_bar in scanner/lens_trial_score.py, seed {config.LENS_TRIAL_SEED}" in md
    again = luck_bar(months[long_enough], np.random.default_rng(config.LENS_TRIAL_SEED))
    assert abs(again["luck"] / reports[1]["answer"]["luck"] - 1) < 1e-3, "the bar comes back from the page as well"
    signals = _signals_add_up(md)
    assert sum(_figure(r["trades"]) for r in signals if r["trades"] != "-") > 200
    reasons = {w.rsplit(" ", 1)[0] for r in signals for w in r["why not, and how often"].split("; ") if w != "-"}
    how = next(line for line in md.splitlines() if line.startswith("How to read it: how many signals")).lower()
    unexplained = {w for w in reasons if f"*{w}*" not in how and "(bought, then left out)" not in w}
    assert len(reasons) > 4 and not unexplained, "a reason the page does not explain"
    assert {"wrong price", "a recent wrong price (bought, then left out)"} <= reasons
    held = Counter((t["who"], t["mk"]) for t in reports[1]["answer"]["wrong_prices"] if t["row"] == "judged")
    for r in _read_table(md, "### Without them (check 6)"):
        assert int(r["left out"]) == sum(n for (who, mk), n in held.items() if lt._WHO[who] == r["who"]
                                         and r["where"] in ("both", lt._WHERE[mk]))
    assert len(held) > 1, held
    # the report file's one line a trade gives the page's answer: a recount needs nothing else
    columns = reports[1]["trades"]
    trades = [dict(zip(columns, line)) for line in zip(*columns.values(), strict=True)]
    for r in _read_table(md, "## The answer"):
        mine = [t for t in trades if (lt._WHO[t["who"]], t["row"]) == (r["who"], "judged")
                and r["where"] in ("both", lt._WHERE[t["mk"]])]
        assert len(mine) == _figure(r["trades"]), r
        for title, made in (("lead %", [t["own"] - t["alike"] for t in mine]),
                            ("check 4 %", [t["year_lead"] for t in mine if t["year_lead"] is not None])):
            if made and r[title] != "not asked":
                assert abs(_figure(r[title]) - 100 * np.mean(made)) < 0.0051, (r["who"], r["where"], title)
    assert "Blind runs: " in capsys.readouterr().out
