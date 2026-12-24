"""What the bot's name rules say TODAY about real names. A pin, not a wish.

RULED 24 Dec 2026 (cycle hc4-4, the owner's "Yes on all", items 3 to 6): 22 of
the lines below moved on that ruling and on nothing else. PMV and NZK are
taken (the investment-company patterns need a blank or financial sector);
NFLX, WTFC, TRMK, TRST, ARC and ITS are taken (the fund words are whole
words); GAIN and WAFDP are refused by listing class; CSWC, NMFC, HRZN, RWAY
and the eight NASDAQ property trusts are refused by a per-market symbol list
(vivek_bot.refused_symbol, asked in plan_trade, the fixture's `listed`).
PAX, VINP and NGI got no ruling and stay refused. The text below is the
22 Dec description, kept as the record of what the review found.

The bot refuses a row by its NAME (and sector label) in two places, both in
the ringfenced scanner/broker/vivek_bot.py, checked in this order:

  fund_reit       _is_fund_or_reit     REIT / TRUST / FUND / ETF ... anywhere in
                                       the name, or a REIT / "Not Applic" label
  listed_product  _is_listed_product   config.PRODUCT_NAME_PATTERNS: preferred
                                       lines, notes, warrants, LICs (hc4-3,
                                       owner, live since 22 Dec 2026)

tests/fixtures/product_rule_names.json holds 145 real directory names (built
on 22 Dec 2026 from data/universe_cache/asx.json, nasdaq.json and crypto.json)
with the verdict the bot gives each one today: the name, the directory's
sector, the live row's sector where the directory has none, and
`fund_reit` / `listed_product` / `passes`. Every line is asserted below, on a
row that is otherwise a takeable A+ weekly reclaim, so "passes" means the bot
TAKES it and anything else means it REFUSES it with that skip code.

THIS TEST PINS WHAT IS, NOT WHAT SHOULD BE, and it takes no side: some of
these verdicts are contested, the fixture groups those names by what the
review said of them, and nothing here calls a verdict right or wrong.
Changing any of them is the OWNER'S RULING: it is a trade rule (which names
the bot may buy), and trade rules change between cycles, in the decision doc,
never in passing. So a red test here means exactly one thing:

    YOU CHANGED WHICH TRADES THE BOT TAKES.

If that was not the intent, undo it. If the owner has ruled, change the
fixture line in the same commit as the rule and name the ruling in the
commit. Do not "fix" a verdict here to make the list look right.

The contested names, exactly as the review of 22 Dec 2026 found them:

  refused, though ordinary companies (product rule: "Investments Limited")
      PMV    Premier Investments Limited             a retailer
      NZK    New Zealand King Salmon Investments Limited   a salmon farmer
  refused, a judgement call (same pattern; asset managers' ordinary shares)
      PAX    Patria Investments Limited - Class A Common Shares
      VINP   Vinci Compass Investments Ltd. - Class A Common Shares
  taken, though products or product-like
      WAFDP  WaFd, Inc. - Depositary Shares          a preferred depositary
                                                     line named only
                                                     "Depositary Shares"
      GAIN   Gladstone Investment Corporation - Business Development Company
      CSWC, NMFC, HRZN, RWAY    business development companies listed as
                                "Common Stock" (twelve sister BDCs are refused
                                only because NASDAQ calls them "Closed End
                                Fund")
  refused by the older fund rule on a substring
      NFLX   ETF inside NETFLIX
      TRMK, TRST, WTFC   TRUST inside Trustmark, TrustCo, Wintrust (banks)
      ARC    ARC Funds Limited                       ITS   Infotrust Ltd

Found while the fixture was built, the same kinds, not in the review:

  refused on a substring   CTBI, NTRS, WASH (Community Trust Bancorp, Northern
                           Trust, Washington Trust: banks); RCT (Reef Casino
                           Trust, a judgement call); TWT (Trust Wallet) and
                           ALFW ("... Warrants") on crypto
  refused by label alone   18 ASX names the exchange files under "Not Applic"
                           whose names read as ordinary companies (none has
                           been a scan row since the scan archive began, 17 Aug)
  taken, though REITs      AGNC, EQIX, GLPI, LAMR, LINE, PECO, REG, SBAC:
                           listed as common stock, no REIT / TRUST in the
                           name, live sector "Real Estate"
  refused, borderline      NGI (Navigator Global Investments), which the
                           hc4-3 ruling itself names

The rest are controls: 42 ordinary companies that pass (several with a
near-miss in the name on purpose) and 42 clear products that are refused.

Reads the fixture only: no universe cache, no network, no date.
"""
from __future__ import annotations

import collections
import json
import pathlib

import pytest

from scanner import config
from scanner.broker import vivek_bot as vb

from tests.test_vivek_bot_funds import _row

pytestmark = pytest.mark.risk

FIXTURE = pathlib.Path(__file__).resolve().parent / "fixtures" / "product_rule_names.json"
DOC = json.loads(FIXTURE.read_text(encoding="utf-8"))
NAMES = DOC["names"]
VERDICTS = ("passes", "fund_reit", "listed_product")

# The review's contested names (22 Dec 2026) and the verdict each has NOW:
# three of the four groups were ruled on 24 Dec (hc4-4) and say so in their
# names; the judgement calls got no ruling.
REVIEW = {
    "taken_ordinary_company_ruled_24_dec": {"PMV": "passes", "NZK": "passes"},
    "refused_judgement_call": {"PAX": "listed_product", "VINP": "listed_product"},
    "refused_product_like_ruled_24_dec": {
        s: "listed_product" for s in ("WAFDP", "GAIN", "CSWC", "NMFC", "HRZN", "RWAY")},
    "taken_fund_word_inside_a_name_ruled_24_dec": {
        s: "passes" for s in ("NFLX", "TRMK", "TRST", "WTFC", "ARC", "ITS")},
}
# hc4-4, item 6: the eight NASDAQ property trusts, refused by the symbol list.
REITS_BY_LIST = ("AGNC", "EQIX", "GLPI", "LAMR", "LINE", "PECO", "REG", "SBAC")

OWNER = ("YOU CHANGED WHICH TRADES THE BOT TAKES: {market}:{symbol} ({name}) was `{verdict}` on "
         "24 Dec 2026 and is now `{now}`. That is the owner's ruling (a trade rule). If he has "
         "ruled, change this line in tests/fixtures/product_rule_names.json in the same commit.")


def _sectors(n: dict) -> list[str]:
    """The sector the directory gives, and the one the live row carries."""
    return [n["sector"]] + ([n["live_sector"]] if n.get("live_sector") else [])


def _verdict(name: str, sector: str, symbol: str = "XYZ", market: str | None = None) -> str:
    """What the bot does with an otherwise takeable A+ weekly reclaim ON ITS
    MARKET: plan_trade, which asks the two name rules (evaluate_setup) and
    then the per-market refuse list (hc4-4)."""
    d = vb.plan_trade(_row(name, sector, symbol=symbol), 150_000.0, market=market)
    if d["take"]:
        return "passes"
    assert d["code"] in ("fund_reit", "listed_product"), (
        f"{symbol}: refused with {d['code']!r} -- the takeable row in "
        "tests/test_vivek_bot_funds.py no longer passes the bot's other gates")
    return d["code"]


@pytest.mark.parametrize("n", NAMES, ids=[f"{n['market']}:{n['symbol']}" for n in NAMES])
def test_the_bot_gives_this_name_the_verdict_it_gave_on_22_dec(n):
    for sector in _sectors(n):
        now = _verdict(n["name"], sector, n["symbol"], n["market"])
        assert now == n["verdict"], OWNER.format(now=now, **n)
        row = {"name": n["name"], "sector": sector}
        # each matcher's own answer: a name both refuse must not lose one leg quietly
        assert vb._is_fund_or_reit(row) is n["fund"], OWNER.format(now="fund rule moved", **n)
        assert vb._is_listed_product(row) is n["product"], OWNER.format(now="product rule moved", **n)
    # the refuse list's own answer, on this market and on no other
    assert vb.refused_symbol(n["symbol"], n["market"]) == n.get("listed"), OWNER.format(
        now="refuse list moved", **n)
    assert n.get("listed") is None or all(
        vb.refused_symbol(n["symbol"], m) is None for m in ("asx", "crypto") if m != n["market"])


def test_the_reviews_contested_names_are_all_here_as_it_found_them():
    for group, want in REVIEW.items():
        got = {n["symbol"]: n["verdict"] for n in NAMES if n["group"] == group}
        assert got == want, f"{group}: the review's list and the fixture disagree"
    assert sum(len(v) for v in REVIEW.values()) == 16


def test_the_fixture_is_whole():
    keys = [(n["market"], n["symbol"]) for n in NAMES]
    assert len(keys) == len(set(keys)) == 145, "a name was dropped, added or listed twice"
    assert {n["group"] for n in NAMES} == set(DOC["groups"])
    need = {"symbol", "market", "name", "sector", "group", "verdict", "fund", "product"}
    for n in NAMES:
        assert need <= set(n) <= need | {"live_sector", "listed"}, n["symbol"]
        assert n["market"] in ("asx", "nasdaq", "crypto") and n["name"].strip() and n["name"].isascii()
        assert n["verdict"] in VERDICTS
        # the verdict is the FIRST skip the bot gives: the fund rule, then the
        # product rule, then the per-market refuse list (hc4-4)
        assert n["verdict"] == ("fund_reit" if n["fund"] else "listed_product" if n["product"]
                                else n.get("listed") or "passes")
        assert n.get("listed") in (None, "fund_reit", "listed_product")
        assert n["group"].startswith(("taken_", "control_")) == (n["verdict"] == "passes"), (
            f"{n['symbol']} sits under the wrong heading")
    size = collections.Counter(n["group"] for n in NAMES)
    assert size["control_ordinary_company"] == 42 and size["clear_product"] == 42
    assert size["refused_bdc_by_listing_label"] == 12 and size["refused_not_applic_reads_ordinary"] == 18
    both = sorted(n["symbol"] for n in NAMES if n["fund"] and n["product"])
    assert "HM1" in both, "a LIC both rules refuse: the fund rule answers first"
    assert set(DOC["built_from"]) == {"asx", "nasdaq", "crypto"}


def test_the_verdicts_stand_on_the_switches(monkeypatch):
    """Every exclusion is on today. With the refuse list off, only the two
    name rules answer; with the product switch off as well, a name only the
    product rule refuses is taken again and nothing else moves; with the fund
    switch off too, every name on the list is taken."""
    assert config.VIVEK_BOT_EXCLUDE_FUNDS is True and config.VIVEK_BOT_EXCLUDE_PRODUCTS is True
    assert config.VIVEK_BOT_REFUSE_LISTED is True
    monkeypatch.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)
    for n in NAMES:
        assert _verdict(n["name"], n["sector"], n["symbol"], n["market"]) == (
            "fund_reit" if n["fund"] else "listed_product" if n["product"] else "passes"), n["symbol"]
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)
    for n in NAMES:
        assert _verdict(n["name"], n["sector"]) == ("fund_reit" if n["fund"] else "passes"), n["symbol"]
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_FUNDS", False)
    assert {_verdict(n["name"], n["sector"]) for n in NAMES} == {"passes"}


def test_the_24_dec_rulings_moved_these_22_names_and_each_stands_on_its_own_switch(monkeypatch):
    """hc4-4, items 3 to 6. Each ruling has its own switch in config; with one
    off, exactly its names go back to what they were on 22 Dec."""
    def verdicts():
        return {(n["market"], n["symbol"]): _verdict(n["name"], n["sector"], n["symbol"], n["market"])
                for n in NAMES}

    def moved(base):
        now = verdicts()
        return {k[1]: now[k] for k in base if now[k] != base[k]}

    base = verdicts()
    assert {n["symbol"] for n in NAMES if n["group"].endswith("_ruled_24_dec")} == (
        {"PMV", "NZK", "NFLX", "TRMK", "TRST", "WTFC", "ARC", "ITS",
         "WAFDP", "GAIN", "CSWC", "NMFC", "HRZN", "RWAY"} | set(REITS_BY_LIST))
    assert {n["symbol"]: n["listed"] for n in NAMES if n.get("listed")} == {
        **{s: "listed_product" for s in ("CSWC", "NMFC", "HRZN", "RWAY")},
        **{s: "fund_reit" for s in REITS_BY_LIST}}
    with monkeypatch.context() as m:                     # item 3
        m.setattr(config, "VIVEK_BOT_LIC_NEEDS_SECTOR", False)
        assert moved(base) == {"PMV": "listed_product", "NZK": "listed_product"}
    with monkeypatch.context() as m:                     # item 4
        m.setattr(config, "VIVEK_BOT_FUND_WHOLE_WORDS", False)
        assert moved(base) == {s: "fund_reit" for s in ("NFLX", "TRMK", "TRST", "WTFC", "ARC", "ITS")}
    with monkeypatch.context() as m:                     # item 5, the listing classes
        m.setattr(config, "VIVEK_BOT_EXCLUDE_LISTING_CLASSES", False)
        assert moved(base) == {"GAIN": "passes", "WAFDP": "passes"}
    with monkeypatch.context() as m:                     # items 5 and 6, the symbol list
        m.setattr(config, "VIVEK_BOT_REFUSE_LISTED", False)
        assert moved(base) == {s: "passes" for s in ("CSWC", "NMFC", "HRZN", "RWAY", *REITS_BY_LIST)}
    # item 7: no ruling. The asset managers stay refused.
    assert {s: base[(m, s)] for m, s in (("nasdaq", "PAX"), ("nasdaq", "VINP"), ("asx", "NGI"))} == {
        "PAX": "listed_product", "VINP": "listed_product", "NGI": "listed_product"}
    # the investment-company patterns are two of the product patterns, to the letter
    assert set(config.VIVEK_BOT_LIC_PATTERNS) <= set(config.PRODUCT_NAME_PATTERNS)
