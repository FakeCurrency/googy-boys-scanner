"""Best buys leaves funds and trusts out (owner, 2026-12-26: "Leave funds and
trusts out"; ruleset 1.1.0).

The rule reads a name (whole words) and a sector label. Its three word lists
are the bot's own, COPIED into config: the lens must not import scanner/broker,
so this reads vivek_bot.py AS SOURCE and fails when the copies drift. Nothing
here reaches the network or the clock.
"""
from __future__ import annotations

import ast
import pathlib

import pytest

from scanner import config
from scanner.best_buys import products as E
from scanner.best_buys import run as R

from tests import test_best_buys_publish as P

ROOT = pathlib.Path(__file__).resolve().parents[1]

@pytest.fixture
def clock(freeze_now):
    def _set(now):
        freeze_now(R, now)
        freeze_now(R.sdata, now)
        return now
    return _set


# Real names off the first live lists (26 Dec 2026) and what the rule says.
OUT = [
    ("Scentre Group", "Equity Real Estate Investment Trusts (REITs)"),
    ("Digico Infrastructure REIT", "Class Pend"),
    ("Hearts and Minds Investments Limited", "Not Applic"),
    ("iShares MSCI Japan ETF", "Not Applic"),
    ("State Street SPDR S&P/ASX 200 Resources ETF", "Not Applic"),
    ("Qualitas Real Estate Income Fund", "Financial Services"),
    ("Dominion Income Trust 1", "Not Applic"),
    ("MA Credit Income Trust", "Not Applic"),
    ("Mirrabooka Investments Limited", ""),
    ("Carlyle Secured Lending, Inc. - Closed End Fund", "Financial Services"),
    ("BrightSpring Health Services, Inc. - Tangible Equity Unit", ""),
    ("Some Bank - Depositary Shares, 6.5% Preferred Stock", "Banks"),
    ("Acme Corp - Warrants", ""),
    ("vanguard australian shares index etf", ""),          # any case
    ("AMCIL Limited", "Not Applic"),                       # the label alone
    ("Acme Ltd", "Not Applicable"),
    ("Acme Ltd", " N/A "),
    ("Gladstone Investment Corporation - Business Development Company", "Financial Services"),
    ("WaFd, Inc. - Depositary Shares", "Banks"),
    ("Navigator Global Investments Limited", "Financial Services"),   # a LIC label
]
IN = [
    ("BHP Group Limited", "Materials"),
    ("Apple Inc. - Common Stock", ""),                     # a blank sector is not a fund
    ("Netflix, Inc. - Common Stock", "Communication Services"),   # ETF inside a word
    ("Trustmark Corporation - Common Stock", "Banks"),     # TRUST inside a word
    ("Wintrust Financial Corporation", "Banks"),
    ("Fundamental Holdings Ltd", "Materials"),             # FUND inside a word
    ("Evolution Mining Limited", "Materials"),
    # "Investments Limited" under an operating sector is a company, not a LIC
    ("Premier Investments Limited", "Consumer Discretionary Distribution & Retail"),
    ("New Zealand King Salmon Investments Limited", "Food, Beverage & Tobacco"),
    ("Lamar Advertising Company - Class A Common Stock", "Real Estate"),   # by name: no
    ("Australian Ethical Investment Ltd", "Financial Services"),   # a manager, singular
    ("Catalyst Metals Limited", "Class Pend"),             # an unfiled label is not a fund
    (None, None),
    ("", ""),
]


@pytest.mark.parametrize("name,sector", OUT)
def test_funds_trusts_and_listed_products_are_products(name, sector):
    assert E.is_product(name, sector) is True


@pytest.mark.parametrize("name,sector", IN)
def test_operating_companies_are_not(name, sector):
    assert E.is_product(name, sector) is False


def test_something_unreadable_is_not_a_product():
    class Bad:
        def __str__(self):
            raise ValueError("no name")
    assert E.is_product(Bad(), "Banks") is False


def test_the_word_lists_are_the_bots_own_and_the_patterns_are_shared():
    src = (ROOT / "scanner" / "broker" / "vivek_bot.py").read_text(encoding="utf-8")
    found = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("_FUND_NAME_KEYWORDS", "_FUND_SECTOR_HINTS",
                                      "_NON_OPERATING_SECTORS"):
                found[node.targets[0].id] = ast.literal_eval(node.value)
    assert len(found) == 3, f"vivek_bot no longer declares all three lists: {sorted(found)}"
    assert set(found["_FUND_NAME_KEYWORDS"]) == set(config.BEST_BUYS_FUND_NAME_KEYWORDS)
    assert set(found["_FUND_SECTOR_HINTS"]) == set(config.BEST_BUYS_FUND_SECTOR_HINTS)
    assert set(found["_NON_OPERATING_SECTORS"]) == set(config.BEST_BUYS_NON_OPERATING_SECTORS)
    lic = list(config.VIVEK_BOT_LIC_PATTERNS)
    assert set(lic) < set(config.PRODUCT_NAME_PATTERNS)
    assert [rx.pattern for rx in E._PRODUCT_RES] + [rx.pattern for rx in E._LIC_RES] == \
        [p for p in config.PRODUCT_NAME_PATTERNS if p not in lic] + lic
    assert [rx.pattern for rx in E._CLASS_RES] == list(config.VIVEK_BOT_PRODUCT_CLASS_PATTERNS)


def test_property_trusts_listed_as_plain_shares_go_by_symbol_on_their_own_market():
    name = "Lamar Advertising Company - Class A Common Stock"
    assert E.is_product(name, "Real Estate", "LAMR", "nasdaq") is True
    assert E.is_product(name, "Real Estate", "lamr ", "nasdaq") is True
    assert E.is_product("Phillips Edison & Company, Inc.", "Real Estate", "PECO", "nasdaq") is True
    # a symbol is not an identity across markets: REG is Regis Healthcare on the ASX
    assert E.is_product("Regency Centers Corporation", "", "REG", "nasdaq") is True
    assert E.is_product("Regis Healthcare Limited", "Health Care", "REG", "asx") is False
    assert E.is_product("Apple Inc.", "", "AAPL", "nasdaq") is False
    assert E.is_product("Apple Inc.", "", "AAPL", None) is False
    for sym in config.VIVEK_BOT_REFUSE_SYMBOLS["nasdaq"]:
        assert E.is_product("", "", sym, "nasdaq") is True, sym


def test_the_run_hands_the_symbol_and_market_to_the_rule(clock):
    clock(P.NOW)
    now = P.at("nasdaq", "2026-12-24", 18, 0)
    clock(now)
    frames, rows = P.book("nasdaq")
    base = R.screen_market("nasdaq", frames=frames, rows=rows, sectors={}, now=now)
    assert "MID" in {r["symbol"] for r in base["results"]}
    for r in rows:
        if r["symbol"] == "MID":
            r["symbol"] = "LAMR"
            r["sector"] = "Real Estate"
    got = R.screen_market("nasdaq", frames=frames, rows=rows, sectors={}, now=now)
    assert "LAMR" not in {r["symbol"] for r in got["results"]}
    assert got["summary"]["products_left_out"] == 1
    same = R.screen_market("asx", frames=frames, rows=rows, sectors={}, now=now)
    assert same is None or "LAMR" in {r["symbol"] for r in same["results"]}, "asx has no such list"


def _run(clock, rows_edit=None):
    clock(P.NOW)
    frames, rows = P.book()
    for r in rows:
        if rows_edit:
            rows_edit(r)
    return R.screen_market("asx", frames=frames, rows=rows, sectors=dict(P.SECTORS), now=P.NOW)


def test_the_rule_is_on_and_the_ruleset_moved_with_it():
    assert config.BEST_BUYS_EXCLUDE_PRODUCTS is True
    # 1.1.0 was this rule; 1.2.0 added the weekly list and moved nothing here.
    assert tuple(int(x) for x in config.BEST_BUYS_RULESET_VERSION.split(".")) >= (1, 1, 0)


def test_a_fund_that_matches_the_rules_is_left_out_and_counted(clock):
    base = _run(clock)
    assert base["summary"]["products_left_out"] == 0
    assert base["params"]["exclude_products"] is True
    listed = {r["symbol"] for r in base["results"]}
    assert {"MID", "CAB"} <= listed

    def fund(r):
        if r["symbol"] == "MID":
            r["name"] = "MID Income Trust"            # by its name
        if r["symbol"] == "CAB":
            r["sector"] = "Equity Real Estate Investment Trusts (REITs)"   # by its label
        if r["symbol"] == "NOP":
            r["name"] = "NOP Global ETF"              # a fund on NEITHER list is not counted
    got = _run(clock, fund)
    assert {r["symbol"] for r in got["results"]} == listed - {"MID", "CAB"}
    assert got["summary"]["products_left_out"] == 2
    assert got["summary"]["coiled"] == base["summary"]["coiled"] - 1
    assert got["summary"]["retest"] == base["summary"]["retest"] - 1
    assert got["summary"]["screened"] == base["summary"]["screened"], "it still passed the first cut"


def test_a_label_from_the_saved_map_counts_too(clock):
    clock(P.NOW)
    frames, rows = P.book()
    got = R.screen_market("asx", frames=frames, rows=rows,
                          sectors={"AAA": "REIT - Industrial"}, now=P.NOW)
    assert "AAA" not in {r["symbol"] for r in got["results"]}
    assert got["summary"]["products_left_out"] == 1


def test_the_switch_off_lists_them_again(clock, monkeypatch):
    def fund(r):
        if r["symbol"] == "MID":
            r["name"] = "MID Income Trust"
    monkeypatch.setattr(config, "BEST_BUYS_EXCLUDE_PRODUCTS", False)
    got = _run(clock, fund)
    assert "MID" in {r["symbol"] for r in got["results"]}
    assert got["summary"]["products_left_out"] == 0
    assert got["params"]["exclude_products"] is False


def test_a_left_out_fund_gets_no_mini_chart(clock):
    clock(P.NOW)
    frames, rows = P.book()
    for r in rows:
        if r["symbol"] == "MID":
            r["name"] = "MID Income Trust"
    charts: dict = {}
    R.screen_market("asx", frames=frames, rows=rows, sectors=dict(P.SECTORS),
                    now=P.NOW, charts_out=charts)
    assert "MID" not in str(sorted(charts.get("charts", charts)))
