"""The simulated universes leave out what the live bot refuses as a LISTED
PRODUCT (hc4-3, owner 22 Dec 2026): the decision replay, the walk-forward
backtest and the two analysis scripts. SIMULATION ONLY -- no live trade moves.

The review of 22 Dec found the replay and the backtests still dropping only
funds: 26 of the 300 NASDAQ names the 22 Dec replay drew were preferred lines,
notes or warrants the bot can no longer buy, and the published 10-year NASDAQ
figure held one AGNCP trade. What is pinned here:

  * the matcher is the bot's own (`vivek_bot._is_listed_product`) behind the
    bot's own switch (`config.VIVEK_BOT_EXCLUDE_PRODUCTS`, read directly);
    no pattern is typed a second time;
  * with the switch on a product-named series is not replayed, and with it
    off it is -- each of the four places behaves as it did before hc4-3;
  * HOW the sample changes: the draw is made exactly as before and the product
    names are then taken out of it. The rule can only remove names from a
    draw; it never moves another name in or out. So a market's sample is
    smaller by the product names its draw landed on, and `symbols`,
    `universe` and the slot scale's share count what is left. That holds for
    a SECOND draw too (the replication's, or a later --exclude-from run's),
    because it leaves out all the first one landed on, products included;
  * the replay's header line and its params (copied whole into the committed
    summary.json) say how many names the rule took out, per market.

Synthetic universes and frames only; nothing reaches the network or reads the
live book.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import logging
import pathlib
import sys

import pytest

from scanner import config, replay_replicate as rr, replay_stats as rs, replay_summary
from scanner import universe
from scanner import vivek_backtest as bt
from scanner import vivek_parity as vp
from scanner.broker import vivek_bot as vb

from tests.test_decision_replay import W1R, _series
from tests.test_vivek_backtest import _sim_trade
from tests.test_vivek_parity import _ohlc

pytestmark = pytest.mark.risk

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILES = ("scanner/vivek_parity.py", "scanner/vivek_backtest.py",
         "scripts/bot_vs_cells.py", "scripts/r_parity.py")

PREFERRED = "Bbb Bancorp - Depositary Shares 5.70% Series C Preferred Stock"
NOTE = "Ccc Capital Corp. - 8.75% Notes due 2030"
WARRANT = "Ddd Acquisition Corp - Warrants"
LIC = "Eee Investments Limited"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_for_products", ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _u(sym: str, name: str | None = None, sector: str = "") -> dict:
    return {"symbol": sym, "yf": sym, "name": name or f"{sym} Corp - Common Stock", "sector": sector}


def _is_product(u: dict) -> bool:
    return vb._is_listed_product(u)


# -- one matcher, one switch ---------------------------------------------------

def test_the_matcher_is_the_bots_own_behind_the_bots_own_switch(monkeypatch):
    assert bt._is_listed_product is vb._is_listed_product, "the replay grew a matcher of its own"
    assert config.VIVEK_BOT_EXCLUDE_PRODUCTS is True
    for name in (PREFERRED, NOTE, WARRANT, LIC):
        assert bt.refused_as_product({"name": name}), name
        assert vb.evaluate_setup({"symbol": "X", "name": name, "dir": "LONG"})["code"] == "listed_product"
    assert not bt.refused_as_product({"name": "Preferred Bank - Common Stock"})
    assert not bt.refused_as_product({"name": None}) and not bt.refused_as_product({})
    assert bt.count_refused_products([{"name": PREFERRED}, {"name": "Aaa Corp"}, {"name": NOTE}]) == 2
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    for name in (PREFERRED, NOTE, WARRANT, LIC):
        assert not bt.refused_as_product({"name": name}), "the switch is the only gate"
    assert bt.count_refused_products([{"name": PREFERRED}, {"name": NOTE}]) == 0


@pytest.mark.parametrize("rel", FILES)
def test_no_file_types_the_rule_a_second_time(rel):
    """Each place imports the bot's matcher (or the replay's one helper over
    it) and reads the switch off config directly: no pattern, no getattr with
    a default that would switch the rule off on the day the name moves."""
    src = (ROOT / rel).read_text(encoding="utf-8")
    tree = ast.parse(src)
    assert "PRODUCT_NAME_PATTERNS" not in src, f"{rel} reads the patterns itself"
    words = ("PREFERRED", "PREFERENCE", "DEBENTURE", "WARRANT", "NOTES DUE", "EQUITY UNIT")
    typed = sorted({n.value for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)
                    and any(w in n.value for w in words)})
    assert typed == [], f"{rel} re-types a product pattern: {typed}"
    reads = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute)
             and n.attr == "VIVEK_BOT_EXCLUDE_PRODUCTS"]
    soft = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and getattr(n.func, "id", "") == "getattr" and len(n.args) > 1
            and isinstance(n.args[1], ast.Constant) and n.args[1].value == "VIVEK_BOT_EXCLUDE_PRODUCTS"]
    assert soft == [], f"{rel}: read config.VIVEK_BOT_EXCLUDE_PRODUCTS directly"
    uses_helper = "refused_as_product(" in src or "sample_less_products(" in src
    imports_matcher = any(isinstance(n, ast.ImportFrom) and (n.module or "").endswith("broker.vivek_bot")
                          and any(a.name == "_is_listed_product" for a in n.names)
                          for n in ast.walk(tree))
    assert uses_helper or imports_matcher, f"{rel} does not apply the product rule"
    if imports_matcher:
        assert reads, f"{rel} imports the matcher but never reads its switch"


# -- how the sample changes: the rule only ever REMOVES names from a draw ------

def _universe(n: int = 1000, every: int = 13) -> list[dict]:
    """A sorted directory in which every `every`-th name is a product."""
    kinds = (PREFERRED, NOTE, WARRANT, LIC)
    return [_u(f"S{i:04d}", kinds[i % 4] if i % every == 5 else None) for i in range(n)]


def test_the_rule_takes_products_out_of_the_draw_and_moves_no_other_name():
    uni = _universe()
    plain = bt._sample(uni, 300)                         # the draw before hc4-3
    kept, rule = bt.sample_less_products(uni, 300)
    in_draw = [u for u in plain if _is_product(u)]
    assert in_draw, "the fixture's draw must land on some products"
    assert kept == [u for u in plain if not _is_product(u)], (
        "the product rule moved a name in or out of the draw (or reordered it)")
    assert not any(_is_product(u) for u in kept)
    assert rule == {"universe_removed": sum(1 for u in uni if _is_product(u)),
                    "drawn": 300, "draw_removed": len(in_draw),
                    "draw_removed_symbols": [u["symbol"] for u in in_draw]}
    assert len(kept) == 300 - len(in_draw), "the sample is smaller by exactly those names"
    # WHY the products are not filtered out before the stride: the even stride
    # re-spaces on a shorter list, so far more names would move IN than the
    # products that went out. Drawn this way, none does.
    first = bt._sample([u for u in uni if not _is_product(u)], 300)
    moved_in = {u["symbol"] for u in first} - {u["symbol"] for u in plain}
    assert len(moved_in) > 3 * len(in_draw), (
        "filter-first no longer re-draws the sample: revisit sample_less_products' note")
    assert not ({u["symbol"] for u in kept} - {u["symbol"] for u in plain})


def test_a_whole_universe_draw_is_the_universe_less_its_products():
    uni = _universe(60, every=7)
    for limit in (None, 0, 60, 500):
        kept, rule = bt.sample_less_products(uni, limit)
        assert kept == [u for u in uni if not _is_product(u)]
        assert rule["drawn"] == 60 and rule["draw_removed"] == rule["universe_removed"] == 60 - len(kept)


def test_one_new_listing_still_re_draws_the_sample_whatever_the_rule_does():
    """What the header's last sentence rests on, so it stays true: a directory
    one name longer is a different stride. It is the sampler's nature, not the
    rule's, and why two replays are never one sample."""
    uni = [_u(f"S{i:04d}") for i in range(1000)]                     # not one product in it
    before = {u["symbol"] for u in bt.sample_less_products(uni, 300)[0]}
    after = {u["symbol"] for u in bt.sample_less_products([_u("NEW"), *uni], 300)[0]}
    assert len(before - after) > 100, "the sampler is stable now: correct the replay's header line"


def test_with_the_switch_off_the_draw_is_the_draw_it_always_was(monkeypatch):
    uni = _universe()
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    kept, rule = bt.sample_less_products(uni, 300)
    assert rule is None and kept == bt._sample(uni, 300)
    assert any(_is_product(u) for u in kept), "off: the products are still drawn"
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", True)
    kept, rule = bt.sample_less_products(uni, 300, apply=False)      # --include-funds
    assert rule is None and kept == bt._sample(uni, 300)


# -- the decision replay --------------------------------------------------------

NAMES = [_u("AAA"), _u("BBBP", PREFERRED), _u("CCC"), _u("FFF", "Fff Income Fund")]


def _stub_market(monkeypatch, uni, frame=None, real_signals=False):
    """The universe and the fetch stubbed; `asked` records what was priced."""
    asked: list[list[str]] = []
    df = frame if frame is not None else _ohlc(n=300, seed=5, start="2025-01-01")

    def fetch(mk, names, period):
        asked.append([u["symbol"] for u in names])
        return {u["yf"]: df for u in names}, {"mode": "stub", "by_source": {"stub": len(names)}}

    monkeypatch.setattr(universe, "load_universe", lambda mk, full=True: [dict(u) for u in uni])
    monkeypatch.setattr(vp, "fetch_market_frames", fetch)
    monkeypatch.setattr(vp.replay_stats, "fill_sectors",
                        lambda mk, names, **k: {"named": 0, "total": len(names), "filled": {}})
    if not real_signals:
        monkeypatch.setattr(vp, "collect_series", lambda mk, frames, meta, workers=1: [
            _series(meta[yf]["symbol"], market=mk, signals=[(0, W1R, "A+", "weekly")])
            for yf in frames])
    return asked


def test_a_product_named_series_takes_no_replay_trade_when_the_switch_is_on_and_does_when_off(monkeypatch):
    """Every priced name carries the same A+ weekly reclaim, so the book takes
    whatever is replayed: the product's trade is there with the rule off and
    gone with it on, and the ordinary names' trades are the same either way."""
    _stub_market(monkeypatch, NAMES)
    series, _ = vp.load_market_series("nasdaq", None, "5y")
    on = sorted(t["symbol"] for t in vp.run_book(series)["taken"])
    assert on == ["AAA", "CCC"]
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    series, _ = vp.load_market_series("nasdaq", None, "5y")
    off = sorted(t["symbol"] for t in vp.run_book(series)["taken"])
    assert off == ["AAA", "BBBP", "CCC"]


def test_a_product_named_series_is_not_replayed_when_the_switch_is_on_and_is_when_off(monkeypatch):
    """The real signal pass over one synthetic frame, three names priced on it:
    identical bars, so the product would signal exactly as the ordinary name
    does -- and with the rule on it is never priced and never evaluated."""
    asked = _stub_market(monkeypatch, NAMES, real_signals=True)
    series, cov = vp.load_market_series("nasdaq", None, "5y")
    assert asked == [["AAA", "CCC"]], "the product (and the fund) was priced"
    assert [s.symbol for s in series] == ["AAA", "CCC"] == cov["sampled_symbols"]
    assert all(s.signals for s in series), "the frame must signal, or this proves nothing"
    assert (cov["symbols"], cov["universe"], cov["universe_before_exclude"]) == (2, 2, 2)
    assert cov["product_rule"] == {"universe_removed": 1, "drawn": 3, "draw_removed": 1,
                                   "draw_removed_symbols": ["BBBP"]}
    assert cov["sampled_pct"] == 100.0 and cov["replayed"] == cov["priced"] == 2

    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    asked.clear()
    series, cov = vp.load_market_series("nasdaq", None, "5y")
    assert asked == [["AAA", "BBBP", "CCC"]]
    assert [s.symbol for s in series] == ["AAA", "BBBP", "CCC"] == cov["sampled_symbols"]
    by = {s.symbol: s for s in series}
    assert len(by["BBBP"].signals) == len(by["AAA"].signals) > 0, "off: it replays like any name"
    assert "product_rule" not in cov, "off: the coverage entry is the one it always was"
    assert (cov["symbols"], cov["universe"], cov["universe_before_exclude"]) == (3, 3, 3)


def _directory(n: int = 40, every: int = 4) -> list[dict]:
    return [_u(f"N{i:02d}", PREFERRED if i % every == 1 else None) for i in range(n)]


def test_the_coverage_counts_what_is_left_and_the_slot_scale_reads_it(monkeypatch):
    """40 names, 10 of them products, 12 drawn: the stride lands on some, the
    sample is smaller by those, and every share is tradeable over tradeable."""
    uni = _directory()
    _stub_market(monkeypatch, uni)
    plain = [u["symbol"] for u in bt._sample(uni, 12)]
    products = {u["symbol"] for u in uni if _is_product(u)}
    hit = [s for s in plain if s in products]
    assert len(products) == 10 and hit, "the fixture's draw must land on a product"
    series, cov = vp.load_market_series("nasdaq", 12, "5y")
    assert cov["sampled_symbols"] == [s for s in plain if s not in products]
    assert cov["symbols"] == 12 - len(hit) == len(series)
    assert cov["universe"] == cov["universe_before_exclude"] == 30
    assert cov["sampled_pct"] == round(100 * cov["symbols"] / 30, 1)
    assert cov["product_rule"] == {"universe_removed": 10, "drawn": 12, "draw_removed": len(hit),
                                   "draw_removed_symbols": hit}
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 60)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_PER_SECTOR", 6)
    sc = rs.slot_scale({"nasdaq": cov}, mode="universe")
    assert sc["by_market"]["nasdaq"] == {"symbols": cov["symbols"], "universe": 30,
                                         "share": round(cov["symbols"] / 30, 4)}
    # an out-of-sample run: the denominator is the tradeable universe BEFORE
    # the exclusion, and `universe` the tradeable names left after it
    first = set(cov["sampled_symbols"])
    _, cov2 = vp.load_market_series("nasdaq", 12, "5y", first)
    assert cov2["universe_before_exclude"] == 30 and cov2["universe"] == 30 - len(first)
    assert cov2["excluded"] == len(first)
    assert not (set(cov2["sampled_symbols"]) & (first | products)), (
        "the second draw took a first-draw name or a product")
    assert rs.slot_scale({"nasdaq": cov2}, mode="universe")["by_market"]["nasdaq"]["universe"] == 30


def test_a_market_sampled_whole_still_reads_as_whole(monkeypatch):
    """limit >= the market: every tradeable name is drawn, so symbols equals
    universe -- the slot scale keeps the live caps and the replication finds
    no disjoint name. Counting the products in `universe` would have turned a
    whole-market run into a 75% sample."""
    _stub_market(monkeypatch, _directory())
    _, cov = vp.load_market_series("crypto", 300, "5y")
    assert cov["symbols"] == cov["universe"] == 30 and cov["sampled_pct"] == 100.0
    assert cov["product_rule"]["drawn"] == 40 and cov["product_rule"]["draw_removed"] == 10
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 60)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_PER_SECTOR", 6)
    sc = rs.slot_scale({"crypto": cov}, mode="universe")
    assert sc["share"] == 1.0 and (sc["max_open_total"], sc["max_per_sector"]) == (60, 6)
    monkeypatch.setattr(config, "VIVEK_PARITY_REPLICATE", True)
    vr = {"V7_no_asx": {"portfolio": {"taken": 1}, "verdict": {"pass": True, "checks": {}}}}
    block = rr.replicate_passes(["crypto"], 300, "5y", {}, 1, vr, {"crypto": cov},
                                {"max_open_total": 60, "max_per_sector": 6})
    assert block["ran"] is False and "no disjoint names" in block["sample"]["crypto"]["note"]


def test_the_replication_draws_a_second_sample_with_no_product_and_no_first_draw_name(monkeypatch):
    uni = _directory(60, every=5)
    asked = _stub_market(monkeypatch, uni)
    monkeypatch.setattr(config, "VIVEK_PARITY_REPLICATE", True)
    monkeypatch.setattr(vp, "variant_passes", lambda b, v, skip_markets=(): {"pass": True, "checks": {}})
    _, cov = vp.load_market_series("nasdaq", 15, "5y")
    first = set(cov["sampled_symbols"])
    vr = {"V7_no_asx": {"portfolio": {"taken": 1}, "verdict": {"pass": True, "checks": {}}}}
    block = rr.replicate_passes(["nasdaq"], 15, "5y", {}, 1, vr, {"nasdaq": cov},
                                {"max_open_total": 5, "max_per_sector": 1})
    second = set(asked[-1])
    products = {u["symbol"] for u in uni if _is_product(u)}
    assert block["ran"] and second and not (second & first) and not (second & products)
    assert block["sample"]["nasdaq"]["symbols"] == len(second) == block["sample"]["nasdaq"]["replayed"]
    assert block["sample"]["nasdaq"]["overlap_dropped"] == 0
    assert block["sample"]["nasdaq"]["universe"] == cov["universe"] == 48


def test_the_replications_second_draw_too_only_loses_its_products(monkeypatch):
    """Through run_parity, the rule on against the rule off. The second draw
    strides over what the first one LEFT, so it must leave out the products the
    first draw landed on as well: they are not in `sampled_symbols`, and left in
    the list they lengthen it and move most of the second draw's other names,
    under a header that says none moved (206 of NASDAQ's 277 on the caches of
    22 Dec 2026). A variant's "replicated" is read off that draw."""
    uni = _directory(200, every=7)
    products = {u["symbol"] for u in uni if _is_product(u)}
    asked = _stub_market(monkeypatch, uni)
    monkeypatch.setattr(vp, "fx_rates", lambda: {"audusd": 0.66, "source": "fallback"})
    monkeypatch.setattr(config, "VIVEK_PARITY_REPLICATE", True)
    monkeypatch.setattr(vp, "variant_passes", lambda b, v, skip_markets=(): {"pass": True, "checks": {}})

    def draws(on):
        monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", on)
        asked.clear()
        rep = vp.run_parity(["nasdaq"], 40, "5y", workers=1)
        assert rep["replication"]["ran"] and len(asked) == 2, "one first draw, one second draw"
        return asked[0], asked[1], rep

    first_off, second_off, _ = draws(False)
    first, second, rep = draws(True)
    hit = [s for s in first_off if s in products]
    assert hit and [s for s in second_off if s in products], "both draws must land on a product"
    assert first == [s for s in first_off if s not in products]
    assert second == [s for s in second_off if s not in products], (
        "the rule moved an ordinary name in or out of the second draw")
    assert rep["replication"]["sample"]["nasdaq"]["symbols"] == len(second)
    # and this directory can tell: with the drawn products left in the list the
    # second stride lands elsewhere
    left_in = bt._sample([u for u in uni if u["symbol"] not in set(first)], 40)
    assert [u["symbol"] for u in left_in if not _is_product(u)] != second
    assert vp.drawn_symbol_map(rep["coverage"])["nasdaq"] == first + hit
    assert rep["sampled_symbols"]["nasdaq"] == first, "the report still lists the names REPLAYED"
    # an out-of-sample run's own exclusion reaches the second draw as well
    asked.clear()
    vp.run_parity(["nasdaq"], 40, "5y", exclude_map={"nasdaq": set(first)}, workers=1)
    assert len(asked) == 2 and not (set(asked[0]) | set(asked[1])) & set(first)


def test_the_sample_file_lists_every_name_the_draw_landed_on(monkeypatch, tmp_path):
    """--sample-out is what a later --exclude-from run leaves out, so it carries
    the removed products for the reason above; with no rule it is the sample."""
    cov = {"nasdaq": {"symbols": 2, "universe": 9, "sampled_symbols": ["AAA", "CCC"],
                      "product_rule": {"universe_removed": 3, "drawn": 3, "draw_removed": 1,
                                       "draw_removed_symbols": ["BBBP"]}},
           "asx": {"symbols": 1, "universe": 4, "sampled_symbols": ["ZZZ"]}}
    monkeypatch.setattr(vp, "run_parity", lambda *a, **k: {
        "generated_at": "x", "coverage": cov, "sampled_symbols": vp.sample_symbol_map(cov)})
    monkeypatch.setattr(vp, "print_parity", lambda report: None)
    sample = tmp_path / "sample.json"
    monkeypatch.setattr(sys, "argv", ["vivek_backtest", "--parity", "--market", "nasdaq", "--workers", "1",
                                      "--out", str(tmp_path / "r.json"), "--sample-out", str(sample)])
    bot_log = logging.getLogger("vivek_bot")
    level = bot_log.level
    try:
        bt.main()
    finally:
        bot_log.setLevel(level)             # main() quietens the bot's logger for a replay
        bt.set_fx_path(bt.OUT_FILE)
    assert vp.load_exclude_map(sample) == {"nasdaq": {"AAA", "BBBP", "CCC"}, "asx": {"ZZZ"}}
    assert vp.drawn_symbol_map({}) == {} == vp.drawn_symbol_map(None)


def _fake_load(rule_by_market):
    def load(mk, limit, period, exclude_symbols=None, workers=1):
        ss = [_series(f"{mk[:1].upper()}{i}", market=mk, signals=[(i, W1R, "A+", "weekly")])
              for i in range(4)]
        cov = {"symbols": 4, "universe": 40, "sampled_pct": 10.0, "replayed": 4, "priced": 4,
               "signals": 4, "data_sources": {"by_source": {"x": 4}},
               "sampled_symbols": [s.symbol for s in ss]}
        if rule_by_market.get(mk):
            cov["product_rule"] = dict(rule_by_market[mk])
        return ss, cov
    return load


def test_the_header_and_the_params_say_how_many_names_the_rule_removed(monkeypatch):
    rules = {"asx": {"universe_removed": 5, "drawn": 300, "draw_removed": 0, "draw_removed_symbols": []},
             "nasdaq": {"universe_removed": 105, "drawn": 300, "draw_removed": 26,
                        "draw_removed_symbols": ["HBANP", "STRD"]}}
    monkeypatch.setattr(vp, "load_market_series", _fake_load(rules))
    monkeypatch.setattr(vp, "fx_rates", lambda: {"audusd": 0.66, "source": "fallback"})
    monkeypatch.setattr(config, "VIVEK_PARITY_REPLICATE", False)
    rep = vp.run_parity(["asx", "nasdaq", "crypto"], 4, "5y", run_variants=False, workers=1)
    assert rep["params"]["exclude_products"] is True
    assert rep["params"]["products_removed"] == rules, "crypto's load applied no rule: not listed"
    md = vp.summary_markdown(rep)
    line = [ln for ln in md.splitlines() if ln.startswith("- product rule")]
    assert len(line) == 1 and line[0].isascii()
    assert "`VIVEK_BOT_EXCLUDE_PRODUCTS` on" in line[0]
    assert ("asx 5 of the universe, 0 of the 300 drawn; "
            "nasdaq 105 of the universe, 26 of the 300 drawn") in line[0]
    assert "the rule moved no other name in or out" in line[0] and "crypto" not in line[0]
    # it speaks for the RULE only: the stride re-draws on any change of the directory's
    # length, so the line must not read as "the same names as last time"
    assert "a listing added or dropped re-draws a sample by itself" in line[0]
    assert "A replay whose header has no such line still held the products" in line[0]
    head = md.split("### Overall (book)")[0]
    assert line[0] in head, "it belongs in the header, above the tables"
    caveat = [c for c in rep["caveats"] if c.startswith("Listed products (hc4-3)")]
    assert len(caveat) == 1 and caveat[0].isascii() and "coverage[market].product_rule" in caveat[0]
    # params are copied whole into the committed summary.json: the counts ride along
    run = replay_summary.run_block(rep)
    assert run["params"]["products_removed"]["nasdaq"]["draw_removed"] == 26

    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    monkeypatch.setattr(vp, "load_market_series", _fake_load({}))
    rep = vp.run_parity(["asx", "nasdaq"], 4, "5y", run_variants=False, workers=1)
    assert rep["params"]["exclude_products"] is False and rep["params"]["products_removed"] == {}
    md = vp.summary_markdown(rep)
    assert "product rule" not in md and not any("Listed products" in c for c in rep["caveats"])
    assert vp.product_rule_lines({}) == [] and vp.product_rule_lines({"asx": {"symbols": 3}}) == []


# -- the walk-forward backtest ---------------------------------------------------

def _stub_backtest(monkeypatch, uni):
    replayed: list[str] = []
    monkeypatch.setattr(universe, "load_universe", lambda mk, full=True: [dict(u) for u in uni])
    monkeypatch.setattr(bt, "fetch_market_frames",
                        lambda mk, names, period: ({u["yf"]: object() for u in names}, {"mode": "stub"}))
    monkeypatch.setattr(bt, "replay_symbol",
                        lambda df, mk, sym, name, sector, **k: replayed.append(sym) or [])
    return replayed


def test_the_walk_forward_backtest_drops_them_with_the_funds(monkeypatch):
    replayed = _stub_backtest(monkeypatch, NAMES)
    _, cov = bt.run_market_trades("nasdaq", None, "10y")
    assert replayed == ["AAA", "CCC"]
    assert (cov["symbols"], cov["universe"], cov["priced"], cov["sampled_pct"]) == (2, 2, 2, 100.0)
    assert cov["product_rule"] == {"universe_removed": 1, "drawn": 3, "draw_removed": 1,
                                   "draw_removed_symbols": ["BBBP"]}
    # --include-funds keeps the funds AND the products, as it always kept everything
    replayed.clear()
    _, cov = bt.run_market_trades("nasdaq", None, "10y", False)
    assert replayed == ["AAA", "BBBP", "CCC", "FFF"]
    assert "product_rule" not in cov and (cov["symbols"], cov["universe"]) == (4, 4)
    # the switch off: funds out, products in, the coverage entry as before hc4-3
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    replayed.clear()
    _, cov = bt.run_market_trades("nasdaq", None, "10y")
    assert replayed == ["AAA", "BBBP", "CCC"]
    assert "product_rule" not in cov and (cov["symbols"], cov["universe"]) == (3, 3)
    assert set(cov) == {"symbols", "universe", "sampled_pct", "trades", "priced", "data_sources",
                        "cooldown_blocked", "period", "generated_at"}


def test_the_backtest_sample_loses_only_the_products_its_draw_lands_on(monkeypatch):
    uni = _directory()
    replayed = _stub_backtest(monkeypatch, uni)
    _, cov = bt.run_market_trades("nasdaq", 12, "10y")
    plain = [u["symbol"] for u in bt._sample(uni, 12)]
    products = {u["symbol"] for u in uni if _is_product(u)}
    assert replayed == [s for s in plain if s not in products]
    assert cov["universe"] == 30 and cov["symbols"] == len(replayed) < 12
    assert cov["sampled_pct"] == round(100 * len(replayed) / 30, 1)


def test_the_published_backtest_params_say_whether_products_were_left_out(monkeypatch, tmp_path):
    """The Insights report's params: `exclude_products` is true only when the
    run left them out -- the switch on AND no --include-funds."""
    out = tmp_path / "vivek_backtest.json"
    monkeypatch.setattr(bt, "run_market_trades", lambda mk, limit, period, *a: (
        [_sim_trade(f"{mk}1", "2026-01-05", "2026-02-01", market=mk)],
        {"symbols": 60, "priced": 60, "period": period, "generated_at": "x"}))

    def params(*argv):
        monkeypatch.setattr(sys, "argv", ["vivek_backtest", "--period", "5y", "--out", str(out), *argv])
        bt.main()
        return json.loads(out.read_text(encoding="utf-8"))["params"]

    bot_log = logging.getLogger("vivek_bot")
    level = bot_log.level
    try:
        p = params()
        assert (p["exclude_funds"], p["exclude_products"]) == (True, True)
        p = params("--include-funds")
        assert (p["exclude_funds"], p["exclude_products"]) == (False, False)
        monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
        p = params()
        assert (p["exclude_funds"], p["exclude_products"]) == (True, False)
    finally:
        bot_log.setLevel(level)             # main() quietens the bot's logger for a replay
        bt.set_fx_path(bt.OUT_FILE)


# -- the two analysis scripts ----------------------------------------------------

def test_r_parity_leaves_a_listed_product_out_of_every_lens(monkeypatch):
    rp = _load("r_parity")
    seen: list[tuple[str, str]] = []
    for lens in ("vivek", "phasemap", "momentum", "specs"):
        monkeypatch.setattr(rp, f"replay_{lens}",
                            lambda df, market, u, *a, _l=lens, **k: seen.append((_l, u["symbol"])) or [])
    df = _ohlc(n=30, seed=1, start="2025-01-01")
    by_yf = {u["yf"]: u for u in NAMES}
    doc = rp.replay_frames("nasdaq", {u["yf"]: df for u in NAMES}, by_yf)
    assert {s for _, s in seen} == {"AAA", "CCC"} and {lens for lens, _ in seen} == set(rp.LENSES)
    assert (doc["replayed"], doc["product_excluded"], doc["listed_excluded"]) == (2, 1, 1)
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    seen.clear()
    doc = rp.replay_frames("nasdaq", {u["yf"]: df for u in NAMES}, by_yf)
    assert {s for _, s in seen} == {"AAA", "BBBP", "CCC"}
    assert doc["replayed"] == 3 and doc["product_excluded"] == 1
    assert "listed_excluded" not in doc, "off: the shard is the shard it always was"


def test_the_r_parity_report_says_what_its_shards_excluded():
    rp = _load("r_parity")

    def shard(n, **kw):
        return dict({"version": rp.VERSION, "market": "nasdaq", "shard": n, "of": 2, "period": "5y",
                     "universe": 100, "shard_symbols": 50, "downloaded": 50, "replayed": 40,
                     "product_excluded": 3, "errors": {}, "gated": {}, "vivek_check": {},
                     "trades": []}, **kw)

    old, _ = rp.build_report([shard(0), shard(1)])
    assert "less the bot's fund/REIT exclusion, identically" in old and "listed product" not in old
    assert "6 funds/REITs excluded, 80 names replayed" in old
    new, _ = rp.build_report([shard(0, listed_excluded=4), shard(1, listed_excluded=0)])
    assert "less the bot's fund/REIT exclusion and its listed-product exclusion, identically" in new
    assert "6 funds/REITs excluded, 4 listed products excluded, 80 names replayed" in new
    mixed, _ = rp.build_report([shard(0, listed_excluded=4), shard(1)])
    assert "its listed-product exclusion (the second in 1 of 2 shards)" in mixed


def test_bot_vs_cells_names_a_listed_product_out_of_the_sleeve(monkeypatch):
    bvc = _load("bot_vs_cells")
    tf, trigger = next((tf, ets[0]) for tf, ets in config.VIVEK_BOT_ENTRY_CELLS.items())
    pos = {"id": "X:long:1W:2026-12-01", "symbol": "X", "name": "Operating Co",
           "sector": "Industrials", "direction": "long", "grade": "A+", "timeframe": tf,
           "entry_type": trigger, "level_tf": "weekly", "entry": 100.0, "risk": 20.0,
           "signal_entry": 100.0, "entry_date": "2026-12-01", "_market": "nasdaq", "_side": "open"}
    assert bvc.classify(pos)["cls"] == "in"
    c = bvc.classify(dict(pos, name=PREFERRED))
    assert c["cls"] == "out" and c["why"] == ["listed product"]
    c = bvc.classify(dict(pos, name="Hearts and Minds Investments Limited", sector="Not Applic"))
    assert c["why"] == ["fund/REIT", "listed product"]
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)      # hc4-4's ticker list rides with it
    assert bvc.classify(dict(pos, name=PREFERRED))["cls"] == "in", "the switch is the only gate"


# -- hc4-4: the per-market refuse list (names the name rules cannot see) ---------

# Ordinary-looking names: only the bot's ticker list (VIVEK_BOT_REFUSE_SYMBOLS,
# nasdaq) knows CSWC is a business development company and EQIX a property trust.
TICKER_NAMES = [_u("AAA"), _u("CSWC", "Capital Southwest Corporation - Common Stock"),
                _u("CCC"), _u("EQIX", "Equinix, Inc. - Common Stock")]


def test_the_ticker_list_under_test_is_the_live_one():
    assert config.VIVEK_BOT_REFUSE_LISTED is True
    listed = config.VIVEK_BOT_REFUSE_SYMBOLS["nasdaq"]
    assert listed["CSWC"] == "listed_product" and listed["EQIX"] == "fund_reit"
    assert "asx" not in config.VIVEK_BOT_REFUSE_SYMBOLS or not (
        {"CSWC", "EQIX"} & set(config.VIVEK_BOT_REFUSE_SYMBOLS["asx"]))
    for u in TICKER_NAMES:                       # the name rules alone see none of them
        assert not bt.refused_as_product(u) and not vb._is_fund_or_reit(u)


@pytest.mark.parametrize("market,kept", [("nasdaq", ["AAA", "CCC"]),
                                         ("asx", ["AAA", "CCC", "CSWC", "EQIX"])])
def test_the_replay_leaves_out_the_ticker_list_of_its_own_market(monkeypatch, market, kept):
    """A caller that stops handing the market to the helper replays CSWC and
    EQIX on NASDAQ again: this turns red (mutation-checked, 24 Dec)."""
    _stub_market(monkeypatch, TICKER_NAMES)
    series, cov = vp.load_market_series(market, None, "5y")
    assert sorted(t["symbol"] for t in vp.run_book(series)["taken"]) == kept
    assert cov["universe"] == len(kept)
    names, facts = vp.market_names(market, None)
    assert sorted(u["symbol"] for u in names) == kept
    assert facts["universe_before_exclude"] == len(kept)


@pytest.mark.parametrize("market,kept", [("nasdaq", ["AAA", "CCC"]),
                                         ("asx", ["AAA", "CSWC", "CCC", "EQIX"])])
def test_the_backtest_leaves_out_the_ticker_list_of_its_own_market(monkeypatch, market, kept):
    replayed = _stub_backtest(monkeypatch, TICKER_NAMES)
    _, cov = bt.run_market_trades(market, None, "10y")
    assert replayed == kept and cov["universe"] == len(kept)


@pytest.mark.parametrize("market,kept", [("nasdaq", {"AAA", "CCC"}),
                                         ("asx", {"AAA", "CCC", "CSWC", "EQIX"})])
def test_r_parity_leaves_out_the_ticker_list_of_its_own_market(monkeypatch, market, kept):
    rp = _load("r_parity")
    seen: set[str] = set()
    for lens in ("vivek", "phasemap", "momentum", "specs"):
        monkeypatch.setattr(rp, f"replay_{lens}",
                            lambda df, market, u, *a, **k: seen.add(u["symbol"]) or [])
    df = _ohlc(n=30, seed=1, start="2025-01-01")
    doc = rp.replay_frames(market, {u["yf"]: df for u in TICKER_NAMES},
                           {u["yf"]: u for u in TICKER_NAMES})
    assert seen == kept and doc["replayed"] == len(kept)


def test_bot_vs_cells_reads_the_ticker_list_under_its_own_market_key():
    """The script's rows carry `_market` (its loader's key), not `market`."""
    bvc = _load("bot_vs_cells")
    tf, trigger = next((tf, ets[0]) for tf, ets in config.VIVEK_BOT_ENTRY_CELLS.items())
    pos = {"id": "EQIX:long:1W:2026-12-01", "symbol": "EQIX", "name": "Equinix, Inc. - Common Stock",
           "sector": "Industrials", "direction": "long", "grade": "A+", "timeframe": tf,
           "entry_type": trigger, "level_tf": "weekly", "entry": 100.0, "risk": 20.0,
           "signal_entry": 100.0, "entry_date": "2026-12-01", "_market": "nasdaq", "_side": "open"}
    assert bvc.classify(pos)["why"] == ["refused by ticker"]
    assert bvc.classify(dict(pos, _market="asx"))["cls"] == "in"
