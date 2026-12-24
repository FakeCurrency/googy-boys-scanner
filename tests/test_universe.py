"""Crypto universe filtering — pegged stablecoins must never be scanned/traded.
And ASX company names, as the deck shows them (the last section)."""

import json
import pathlib

import pytest

from scanner import universe
from scanner.universe import _is_stable


def test_explicit_stablecoins_and_wrapped_tokens_are_skipped():
    for sym in ["USDT", "USDC", "DAI", "RLUSD", "WBTC", "STETH", "EURC"]:
        assert _is_stable(sym), sym


def test_any_usd_peg_is_skipped_even_if_not_listed():
    # the heuristic catches a newly-listed <X>USD dollar peg automatically
    for sym in ["FDUSD", "CRVUSD", "SOMENEWUSD", "rlusd"]:
        assert _is_stable(sym), sym


def test_real_trending_coins_are_kept():
    for sym in ["BTC", "ETH", "SOL", "XRP", "DOGE", "LINK", "PAXG"]:
        assert not _is_stable(sym), sym


# ── 2026-09-28: pegs the <X>USD rule could not see ─────────────────────────
# The pagination fix brought ranks ~100-250 back, and the first dry VIVEK
# crypto scan on exchange data graded EURCV (a euro stablecoin) A+ and U
# ("United Stables") A. The old 86-name cache already held USDF, USYC, USTB,
# EUTBL, EURSAFO and USDGO -- pegs and tokenised cash funds that were being
# scanned as if they could trend.

def test_non_dollar_fiat_pegs_and_tokenised_funds_are_skipped_by_ticker():
    for sym in ["EURCV", "EURR", "EURQ", "USDF", "USDGO", "USDM", "A7A5", "XSGD",
                "JAAA", "JTRSY", "OUSG", "USTB", "USYC", "EUTBL", "USR",
                "YLDS", "USAT", "JPYC"]:
        assert _is_stable(sym), sym


def test_a_peg_is_skipped_by_its_NAME_when_the_ticker_gives_nothing_away():
    for sym, name in [("U", "United Stables"),
                      ("ZZZ", "Ondo US Dollar Yield"),
                      ("SAFO", "Spiko Amundi Overnight Swap Fund (EUR)"),
                      ("INV", "Invesco Short Duration US Government Securities Fund"),
                      ("GD", "Global Dollar"),
                      ("SE", "StablR Euro"),
                      ("TB", "Spiko EU T-Bills Money Market Fund"),
                      ("JH", "Janus Henderson Anemoy AAA CLO Fund"),
                      ("TR", "Some Treasury Token")]:
        assert _is_stable(sym, name), (sym, name)


def test_the_name_rule_keeps_coins_that_float():
    """The fence on the other side: gold tokens trend and are scanned on
    purpose; STABLE is a floating chain token whose name is one word short
    of a peg; the rest are real coins whose names sit near a peg word."""
    for sym, name in [("STABLE", "​​Stable"), ("PAXG", "PAX Gold"),
                      ("XAUT", "Tether Gold"), ("ONDO", "Ondo"), ("USUAL", "Usual"),
                      ("EUL", "Euler"), ("MAGIC", "Treasure"), ("SKY", "Sky"),
                      ("ENA", "Ethena"), ("QNT", "Quant"), ("BDX", "Beldex"),
                      ("WLFI", "World Liberty Financial"), ("BCAP", "Blockchain Capital")]:
        assert not _is_stable(sym, name), (sym, name)


def test_the_fetch_drops_a_peg_known_only_by_name(monkeypatch):
    from scanner import config, universe
    page = [{"symbol": "btc", "name": "Bitcoin", "current_price": 1.0},
            {"symbol": "u", "name": "United Stables", "current_price": 1.0},
            {"symbol": "eth", "name": "Ethereum", "current_price": 1.0}]
    monkeypatch.setattr(universe, "_http_get", lambda *a, **k: json.dumps(page))
    monkeypatch.setattr(config, "CRYPTO_EXTRA_SYMBOLS", [])
    assert [i["symbol"] for i in universe._fetch_crypto("-USD", limit=10)] == ["BTC", "ETH"]


def test_a_cached_universe_saved_under_the_old_rule_is_refiltered(monkeypatch, tmp_path):
    """CoinGecko down + a snapshot written before this rule must not bring
    the pegs back for the day."""
    from scanner import universe
    items = [{"symbol": f"C{i}", "name": f"Coin {i}", "yf": f"C{i}-USD"} for i in range(45)]
    items += [{"symbol": "EURCV", "name": "EUR CoinVertible", "yf": "EURCV-USD"},
              {"symbol": "U", "name": "United Stables", "yf": "U-USD"}]
    monkeypatch.setattr(universe, "UNIVERSE_CACHE_DIR", tmp_path)
    (tmp_path / "crypto.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    monkeypatch.setattr(universe, "_fetch_crypto", lambda suffix: [])
    got = [i["symbol"] for i in universe.load_universe("crypto")]
    assert len(got) == 45 and "EURCV" not in got and "U" not in got


# ── REFINE200 #136: seven more that took universe slots ─────────────────────
# All in data/universe_cache/crypto.json on 2026-10-14; STRCX (a tokenised
# preferred built to hold $100 par) was being scanned.

def test_the_seven_found_on_2026_10_14_are_skipped_by_their_real_names():
    for sym, name in [("SOFID", "SoFiUSD"), ("USX", "USX"), ("CASH", "CASH"),
                      ("SAFO", "Spiko Amundi Overnight Swap Fund"),
                      ("PC0000031", "Tradable NA Rent Financing Platform SSTN"),
                      ("JPYSC", "JPYSC"), ("STRCX", "Strategy PP Variable xStock")]:
        assert _is_stable(sym, name), (sym, name)


def test_the_new_rules_catch_the_next_one_without_a_list_entry():
    assert _is_stable("ZZZ", "AcmeUSD"), "a word ending in USD is a dollar peg"
    assert _is_stable("ZZZ", "Some Overnight Swap Fund"), "a swap fund is a NAV"
    assert _is_stable("JPYX"), "JPY<X> tickers are yen pegs like USD<X>/EUR<X>"


def test_the_new_rules_keep_coins_that_float():
    for sym, name in [("CRCLB", "Circle Internet Group (bStocks Tokenized Stock)"),
                      ("BTT", "BitTorrent"), ("XEC", "eCash"), ("CAKE", "PancakeSwap"),
                      ("USELESS", "Useless Coin"), ("UNI", "Uniswap"),
                      ("BCH", "Bitcoin Cash")]:
        assert not _is_stable(sym, name), (sym, name)


def test_the_cached_universe_has_no_known_peg_left():
    p = pathlib.Path(__file__).resolve().parents[1] / "data" / "universe_cache" / "crypto.json"
    items = json.loads(p.read_text(encoding="utf-8"))["items"]
    kept = {i["symbol"] for i in items if not _is_stable(i["symbol"], i.get("name", ""))}
    assert not kept & {"SOFID", "USX", "CASH", "SAFO", "PC0000031", "JPYSC", "STRCX"}


# ── ASX company names ───────────────────────────────────────────────────────
# The directory is ALL CAPS and str.title() alone put "Bhp Group Limited",
# "Domino'S Pizza" and "Spdr S&P/Asx 200 Etf" on the deck until 2026-12-21.

@pytest.mark.parametrize("code, listed, shown", [
    ("APA", "APA GROUP", "APA Group"),                                      # its own code
    ("RIO", "RIO TINTO LIMITED", "Rio Tinto Limited"),                      # its code, but a word
    ("ZIP", "ZIP CO LIMITED..", "Zip Co Limited"),
    ("AVA", "AVA RISK GROUP LIMITED", "Ava Risk Group Limited"),
    ("JBH", "JB HI-FI LIMITED", "JB Hi-Fi Limited"),                        # no vowel
    ("BHP", "BHP GROUP LIMITED", "BHP Group Limited"),
    ("8IH", "8I HOLDINGS LTD", "8I Holdings Ltd"),
    ("SBM", "ST BARBARA LIMITED", "St Barbara Limited"),
    ("CD3", "CD PRIVATE EQUITY FUND III", "CD Private Equity Fund III"),    # a Roman numeral
    ("STW", "STATE STREET SPDR S&P/ASX 200 ETF", "State Street SPDR S&P/ASX 200 ETF"),
    ("IVE", "ISHARES MSCI EAFE ETF", "iShares MSCI EAFE ETF"),
    ("DOW", "DOWNER EDI LIMITED", "Downer EDI Limited"),
    ("CBA", "COMMONWEALTH BANK OF AUSTRALIA.", "Commonwealth Bank of Australia"),
    ("DMP", "DOMINO'S PIZZA ENTERPRISES LIMITED", "Domino's Pizza Enterprises Limited"),
    ("KGN", "KOGAN.COM LTD", "Kogan.com Ltd"),
    ("ABC", "O'BRIEN GOLD LIMITED", "O'Brien Gold Limited"),
    ("LKE", "LAKE RESOURCES N.L.", "Lake Resources N.L."),                  # initials keep their dots
    ("BP1", "BP CAPITAL MARKETS P.L.C.", "BP Capital Markets P.L.C."),
    ("29M", "29METALS LIMITED", "29Metals Limited"),
    ("AX1", "ACCENT GROUP LIMITED", "Accent Group Limited"),                # nothing to fix
])
def test_an_asx_name_reads_the_way_people_write_it(monkeypatch, code, listed, shown):
    from scanner import universe
    text = ("ASX listed companies as at Mon Dec 21\n\nCompany name,ASX code,GICS industry group\n"
            f'"{listed}","{code}","Materials"\n')
    monkeypatch.setattr(universe, "_http_get", lambda *a, **k: text)
    assert [i["name"] for i in universe._fetch_asx_listed(".AX")] == [shown]


def test_no_rule_reads_an_asx_name_differently_for_its_spelling():
    """The spelling is display only. The bot's fund filter and one-position-
    per-company key, the deck's product flag and Momentum's twin of it must say
    the same of every listed name in plain title case and as it is shown."""
    from scanner import scan
    from scanner.broker import vivek_bot
    from scanner.momentum import gates
    from scanner.universe import _CACHE_MIN, _pretty
    p = pathlib.Path(__file__).resolve().parents[1] / "data" / "universe_cache" / "asx.json"

    def verdicts(item, name):
        row = {"name": name, "sector": item["sector"]}
        return (vivek_bot._is_fund_or_reit(row), scan._product_tag(row),
                gates.is_product(name, item["sector"]),
                vivek_bot._company_key(name, item["symbol"], "asx"))

    items = json.loads(p.read_text(encoding="utf-8"))["items"]
    assert len(items) >= _CACHE_MIN["asx"]
    for i in items:
        listed = i["name"].upper()
        assert verdicts(i, _pretty(listed, i["symbol"])) == verdicts(i, listed.title()), i["symbol"]


# ── NYSE and NYSE American, for the insider rule's exam only (24 Dec 2026) ───

OTHER = """ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
A|Agilent Technologies, Inc. Common Stock|N|A|N|100|N|A
AAA|Alternative Access First Priority CLO Bond ETF|P|AAA|Y|100|N|AAA
AAM$|AAM Holdings Preferred Stock|N|AAMp|N|100|N|AAM-
BRK.B|Berkshire Hathaway Inc. New Common Stock|N|BRK.B|N|100|N|BRK.B
imo|Imperial Oil Limited Common Stock|A|IMO|N|100|N|IMO
NTEST|NYSE Tick Pilot Test|N|NTEST|N|100|Y|NTEST
ODD|An ETF on NYSE|N|ODD|Y|100|N|ODD
IEXX|Somewhere Else Inc. Common Stock|V|IEXX|N|100|N|IEXX
File Creation Time: 1223202621:31|||||||
"""


def test_the_second_directory_gives_ordinary_symbols_of_the_two_exchanges_only(monkeypatch):
    asked = []
    monkeypatch.setattr(universe, "_http_get", lambda url, timeout, **k: asked.append(url) or OTHER)
    assert universe.fetch_other_listed() == [
        {"symbol": "A", "name": "Agilent Technologies, Inc. Common Stock", "sector": "", "yf": "A"},
        {"symbol": "IMO", "name": "Imperial Oil Limited Common Stock", "sector": "", "yf": "IMO"}]
    assert asked == ["https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"]
    assert [u["symbol"] for u in universe.fetch_other_listed(exchanges="N")] == ["A"]


def test_a_second_directory_that_does_not_answer_gives_nothing_and_says_why(monkeypatch, capsys):
    def down(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(universe, "_http_get", down)
    assert universe.fetch_other_listed() == [] and "www.nasdaqtrader.com - OSError: no route" in capsys.readouterr().out


def test_a_name_that_opens_with_a_quote_does_not_swallow_the_rows_after_it(monkeypatch):
    nasdaq = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
AAA|"Triple A" Holdings Inc. - Common Stock|Q|N|N|100|N|N
BBB|"Unclosed Inc. - Common Stock|Q|N|N|100|N|N
CCC|Five 5" Pipes Inc. - Common Stock|Q|N|N|100|N|N
DDD|Last Inc. - Common Stock|Q|N|N|100|N|N
File Creation Time: 1223202621:31|||||||
"""
    monkeypatch.setattr(universe, "_http_get", lambda *a, **k: nasdaq)
    assert [u["symbol"] for u in universe._fetch_nasdaq_listed("")] == ["AAA", "BBB", "CCC", "DDD"]
    monkeypatch.setattr(universe, "_http_get", lambda *a, **k: OTHER.replace("Agilent Technologies", '"Agilent Technologies'))
    assert [u["symbol"] for u in universe.fetch_other_listed()] == ["A", "IMO"]
