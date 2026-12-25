"""Words on screen and in the run log that restate the bot's rules stay true.

22 Dec 2026, cycle hc4-3. The bot went from four entry cells to three (the 3D
reclaim came out) and began refusing listed products (preferred lines, notes,
warrants, listed investment companies). Five places kept describing the rules
it replaced:

* the FUND / REIT chip's tooltip on the deck and on the chart page said "a
  preferred share or a LIC can still get through", the opposite of the rule
  for a new entry;
* the System page said "four HIGH-CONVICTION cells", listed the 3D reclaim,
  "fires on up to three cells" and "walked 1W -> 3D -> 1D" in three passages,
  and its rule table had no row for the product exclusion;
* the About page said "the four high-conviction cells";
* the status sheet said "the A/A+ four-cell rules" and "of 30 ... readout at
  the pre-registered count" for a cycle that has no register line;
* the bot's own no_cell_plan reason in the run log still listed the 3D
  reclaim.

Wording is typed by hand, so each test ties a sentence to the fact in Python
that it restates. When one fails the FACT moved: reword the place the message
names in the same change. What the pages do with a live bot_rules.json is run
in test/rule_wording.test.js.
"""
import ast
import datetime as dt
import pathlib
import re

import pytest

from scanner import config, conviction, scan
from scanner.broker import vivek_bot as vb

ROOT = pathlib.Path(__file__).resolve().parents[1]
PUB = ROOT / "public"
APP_JS = PUB / "js" / "app.js"
STATUS_JS = PUB / "js" / "status.js"
CHART_HTML = PUB / "chart.html"
SYSTEM_HTML = PUB / "system.html"
ABOUT_HTML = PUB / "about.html"

CELLS = config.VIVEK_BOT_ENTRY_CELLS
# The three ways the System page writes the cell table (its hydrator builds the
# same three from bot_rules.json entry_cells; test/rule_wording.test.js).
CELLS_TABLE = " · ".join(f"{tf} {'/'.join(ets)}" for tf, ets in CELLS.items())
CELLS_LIST = ", ".join(f"{tf} {et}" for tf, ets in CELLS.items() for et in ets)
CELLS_WALK = " → ".join(CELLS)


def _read(path):
    return path.read_text(encoding="utf-8")


def _js_code(path):
    """A script with its comments stripped: what it can put on screen."""
    js = re.sub(r"/\*.*?\*/", "", _read(path), flags=re.S)
    return re.sub(r"^\s*//.*$", "", js, flags=re.M)


def _html_text(path):
    """A page without its scripts, styles and comments: the words it shows."""
    html = re.sub(r"<!--.*?-->", "", _read(path), flags=re.S)
    return re.sub(r"<(script|style)\b.*?</\1>", "", html, flags=re.S)


# -- the FUND / REIT chip -----------------------------------------------------------

def _chip_titles():
    deck = re.findall(r'class="rbadge fundwarn" title="([^"]*)"', _read(APP_JS))
    chart = re.findall(r'id="ct-fundwarn" hidden title="([^"]*)"', _read(CHART_HTML))
    assert len(deck) == 1, f"app.js: expected one FUND / REIT chip tooltip, got {len(deck)}"
    assert len(chart) == 1, f"chart.html: expected one FUND / REIT chip tooltip, got {len(chart)}"
    return deck[0], chart[0]


def test_the_fund_chip_reads_the_same_on_the_deck_and_the_chart():
    deck, chart = _chip_titles()
    assert deck == chart, "the chip's tooltip differs between app.js vkBadges and chart.html"


def test_the_fund_chip_no_longer_says_a_product_can_get_through():
    for title in _chip_titles():
        assert "get through" not in title, (
            "the tooltip says a preferred share or a LIC can still be bought; "
            "the bot has refused them since hc4-3")


def test_the_fund_chip_says_the_bot_takes_none_only_while_both_exclusions_are_on():
    """The sentence restates two config switches. With either one off it is
    false, so this fails until app.js vkBadges and chart.html are reworded.
    It says "no new position", not "skips": the exclusions bind entries only,
    so the chip also sits on a row the book still holds from before them
    (HBANP, a preferred line taken under hc4-2, was open on 22 Dec 2026)."""
    claim = "The bot takes no new position in funds, REITs, LICs, preferred shares, notes or warrants"
    both_on = bool(config.VIVEK_BOT_EXCLUDE_FUNDS) and bool(config.VIVEK_BOT_EXCLUDE_PRODUCTS)
    for title in _chip_titles():
        assert (claim in title) is both_on, (
            f"VIVEK_BOT_EXCLUDE_FUNDS={config.VIVEK_BOT_EXCLUDE_FUNDS}, "
            f"VIVEK_BOT_EXCLUDE_PRODUCTS={config.VIVEK_BOT_EXCLUDE_PRODUCTS}, but the "
            f"FUND / REIT tooltip reads: {title!r}")


def _armed_row(name, sector):
    """An armed A+ long in the bot's first entry cell: takeable but for the name/sector."""
    tf, triggers = next(iter(CELLS.items()))
    plan = {"armed": True, "entry_trigger": triggers[0], "entry": 100.0, "stop": 96.0,
            "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "rr": 3.0,
            "scale": config.VIVEK_TP_SCALE_LONG}
    return {"symbol": "X", "name": name, "sector": sector, "dir": "LONG",
            "grade": config.VIVEK_BOT_GRADES[0], "plans": {tf: plan}}


# One real listing per way a row comes to wear the chip (scan._product_tag).
CHIP_ROWS = [
    ("Betashares Australian High Interest Cash ETF", "Not Applic"),         # keyword + no sector
    ("Goodman Group", "Equity Real Estate Investment Trusts (REITs)"),      # sector hint only
    ("WAM Active Limited", "Not Applic"),                                   # no-sector label only
    ("Charter Hall Long WALE REIT", "Real Estate"),                         # keyword only
    ("Hearts and Minds Investments Limited", "Financial Services"),         # LIC by name
    ("Australian Foundation Investment Company Limited", "Financial Services"),
    ("Huntington Bancshares Inc - Depositary Shares 5.70% Series C Preferred Stock", "Banks"),
    ("CHS Inc - Preferred Class B Series 2 Reset Rate", "Consumer Staples"),
    ("Some Co - 6.25% Notes due 2030", "Financial Services"),
    ("Acme Acquisition Corp - Warrants", "Financial Services"),
    ("Novanta Inc. - Tangible Equity Units", "Technology"),
]


@pytest.mark.parametrize("name, sector", CHIP_ROWS)
def test_a_row_that_wears_the_chip_is_one_the_bot_skips(name, sector):
    """The tooltip sits on rows the scanner tagged (`is_product`), and says the
    bot takes no new position in such rows. The tag and the bot's matcher are
    different code, so the claim holds only while every tagged row is also a
    row the bot refuses."""
    if not (config.VIVEK_BOT_EXCLUDE_FUNDS and config.VIVEK_BOT_EXCLUDE_PRODUCTS):
        pytest.skip("an exclusion is off: the tooltip test above owns the wording")
    row = _armed_row(name, sector)
    assert scan._product_tag(row) is True, f"{name!r} no longer wears the chip: fix the fixture"
    d = vb.evaluate_setup(row)
    assert d["take"] is False and d["code"] in ("fund_reit", "listed_product"), (
        f"{name!r} wears the FUND / REIT chip but the bot would take it ({d['code']}): "
        "the tooltip in app.js vkBadges and chart.html says the bot takes none of these")


def test_the_chip_fixture_row_is_takeable_when_it_is_an_ordinary_company():
    """The control: the same row under an ordinary name is tagged False and taken."""
    row = _armed_row("Operating Co Limited", "Industrials")
    assert scan._product_tag(row) is False
    assert vb.evaluate_setup(row)["take"] is True


def test_the_bot_cells_pill_does_not_call_every_row_it_counts_takeable():
    """The deck's "Bot cells" pill counts every armed A/A+ row in a cell on the
    side shown (longs, unless he picks another), funds and products included,
    because those are the rows pressing it leaves. It was titled "Rows the bot
    could take": on 22 Dec 2026 it counted 19 on the NASDAQ scan, nine of them
    shorts and five of the ten longs funds or preferred lines the bot refuses.
    The title names what the bot never takes, while the three switches that
    make it so stand."""
    js = _read(APP_JS)
    titles = re.findall(r'data-high="1" ` \+\s*`title="([^"]*)">Bot cells', js)
    assert len(titles) == 1, f"app.js: expected one Bot cells pill, got {len(titles)}"
    assert "const nHigh = left({ high: true });" in js, "the pill counts something else now"
    assert re.search(r"if \(v\.high\) \{\s+list = list\.filter\(isHighConviction\);", js), (
        "the button and the list no longer mean the same rows by a bot cell")
    assert "could take" not in titles[0]
    none_taken = (not config.VIVEK_BOT_ALLOW_SHORTS and config.VIVEK_BOT_EXCLUDE_FUNDS
                  and config.VIVEK_BOT_EXCLUDE_PRODUCTS)
    claim = ("on the side shown. Funds and listed products are counted too; "
             "the bot takes none of them, and no shorts.")
    assert (claim in titles[0]) is bool(none_taken), titles[0]
    cells = f"({', '.join(f'{tf} ' + '/'.join(ets) for tf, ets in CELLS.items())}"
    assert cells in titles[0], f"the pill's cells are not config's {cells!r}: {titles[0]!r}"


_SWITCHES = ("VIVEK_BOT_EXCLUDE_FUNDS", "VIVEK_BOT_EXCLUDE_PRODUCTS")
_MATCHERS = ("_is_fund_or_reit", "_is_listed_product")


def _reads(tree):
    """The exclusion switches and matchers a piece of code uses (comments are not code)."""
    hits = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _SWITCHES + _MATCHERS:
            hits.add(node.attr)
        elif isinstance(node, ast.Name) and node.id in _SWITCHES + _MATCHERS:
            hits.add(node.id)
        elif isinstance(node, ast.alias) and node.name in _SWITCHES + _MATCHERS:
            hits.add(node.name)
    return hits


def test_the_exclusions_bind_new_entries_only():
    """The chip says "no new position" and the System page's product row says
    "positions already open stay". Both are true while the entry decision is
    the only broker code that reads the two switches: nothing that manages or
    closes a held row looks at them."""
    broker = ROOT / "scanner" / "broker"
    others = {p.name: sorted(_reads(ast.parse(_read(p))))
              for p in sorted(broker.glob("*.py")) if p.name != "vivek_bot.py"}
    assert {k: v for k, v in others.items() if v} == {}, (
        "broker code outside the entry decision reads a fund/product exclusion: if it "
        "closes held rows, the chip tooltip and system.html's product row are false")
    tree = ast.parse(_read(broker / "vivek_bot.py"))
    owners = {fn.name for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef)
              and any(isinstance(n, ast.Attribute) and n.attr in _SWITCHES for n in ast.walk(fn))}
    assert owners == {"evaluate_setup"}, f"the exclusion switches are read in {sorted(owners)}"
    text = _html_text(SYSTEM_HTML)
    assert "positions already open stay" in text


# -- the System page ------------------------------------------------------------------

def _static(key):
    """Every static (pre-hydration) text the page carries for one data-r key."""
    return re.findall(r'data-r="%s">([^<]*)<' % re.escape(key), _read(SYSTEM_HTML))


def test_system_page_static_cells_are_the_config_cells():
    """What the page shows when bot_rules.json cannot be read, and the words
    its hydrator overwrites. A cell change in config turns this red and names
    the spans to retype."""
    assert _static("entry_cells") == [CELLS_TABLE]
    lists, walks = _static("entry_cells_list"), _static("entry_cells_walk")
    assert len(lists) >= 2 and set(lists) == {CELLS_LIST}, (
        f"system.html names the entry cells as {lists}; config trades {CELLS_LIST!r}")
    assert len(walks) >= 2 and set(walks) == {CELLS_WALK}, (
        f"system.html gives the walk order as {walks}; config walks {CELLS_WALK!r}")


def test_system_page_static_cycle_tag_is_the_config_tag():
    tags = _static("cycle_tag")
    assert tags and set(tags) == {config.VIVEK_BOT_CYCLE_TAG}, (
        f"system.html falls back to cycle {tags}; config trades {config.VIVEK_BOT_CYCLE_TAG!r}")


def test_system_page_names_the_rules_by_the_day_config_says_they_began():
    """The page names a set of rules by its first day. The typed one is what it
    shows when bot_rules.json cannot be read, and nothing else moves it."""
    began = dt.date.fromisoformat(dict(config.VIVEK_BOT_CYCLES)[config.VIVEK_BOT_CYCLE_TAG])
    days = _static("rules_day")
    assert len(days) >= 2 and set(days) == {f"{began.day} {began:%b}"}, (
        f"system.html calls them the {days} rules; config says they began on {began}")


def test_system_page_has_a_product_row_under_the_fund_row():
    word = lambda on: "excluded" if on else "allowed"  # noqa: E731
    assert _static("exclude_funds") == [word(config.VIVEK_BOT_EXCLUDE_FUNDS)]
    assert _static("exclude_products") == [word(config.VIVEK_BOT_EXCLUDE_PRODUCTS)], (
        "the rule table's product row is missing, or its static value is not config's")
    rows = re.findall(r"<tr>.*?</tr>", _read(SYSTEM_HTML), flags=re.S)
    at = [i for i, r in enumerate(rows) if 'data-r="exclude_funds"' in r]
    assert len(at) == 1 and 'data-r="exclude_products"' in rows[at[0] + 1], (
        "the product row belongs straight under the fund row it extends")


def _rule_rows():
    """{first cell: whole row} of the rulebook table (section 5)."""
    html = _read(SYSTEM_HTML)
    table = html[html.index('<section class="sys" id="bot">'):html.index('<section class="sys" id="sizing">')]
    rows = re.findall(r"<tr>.*?</tr>", table, flags=re.S)
    text = lambda cell: re.sub(r"<[^>]*>", "", cell)  # noqa: E731
    return {text(re.findall(r"<t[dh]>(.*?)</t[dh]>", r)[0]): text(r) for r in rows}


def test_the_rulebook_says_the_four_entry_rules_it_left_out():
    """Until 22 Dec 2026 the page called itself "every rule" and never mentioned
    one position per company, a break's reward measured again at the fill, the
    day with no price bar, or prices over 3 days old, all four live and in
    bot_rules.json. Each rides the row it belongs to; the typed words are what
    the page shows when the rules file cannot be read, so they are config's."""
    recheck, days = list(config.VIVEK_BOT_FILL_RECHECK_TRIGGERS or ()), config.VIVEK_BOT_MAX_DATA_AGE_DAYS
    assert _static("one_per_company") == ["always, and one per company" if config.VIVEK_BOT_ONE_PER_COMPANY else "always"]
    assert _static("fill_recheck_triggers") == [f", again at the fill on a {' or '.join(recheck)}" if recheck else ""]
    assert _static("skip_no_bar_today") == [
        ", or a day when no name on it has a price bar" if config.VIVEK_BOT_SKIP_NO_BAR_TODAY else ""]
    assert _static("max_data_age_days") == [f" or prices over {days} days old" if days else ""]
    rows = _rule_rows()
    assert "one per company" in rows["One per symbol"] and "crypto exempt" in rows["One per symbol"]
    assert "1.5, again at the fill on a break" in rows["Minimum R:R (to TP2)"].replace(str(config.VIVEK_BOT_MIN_RR), "1.5")
    assert "never a stale pre-market print or prices over" in rows["Entry timing"]
    assert "a listed public holiday, or a day when no name on it has a price bar) the bot opens, closes and time-stops nothing" in rows["Entry timing"]


def test_the_rulebook_says_hc4_4s_bar_rules_and_its_typed_words_are_configs():
    """24 Dec 2026, cycle hc4-4: the next-open fill and the own-bar rules each
    have a row, filled from bot_rules.json; the typed words are the fallback."""
    assert _static("post_bell_next_open") == [
        "bought at the next session’s open" if config.VIVEK_BOT_POST_BELL_NEXT_OPEN else "bought at the close"]
    buy, sell = config.VIVEK_BOT_FILL_NEEDS_OWN_BAR, config.VIVEK_BOT_SALE_NEEDS_OWN_BAR
    assert _static("own_bar") == ["needed to buy and to sell" if buy and sell else "needed to buy" if buy
                                  else "needed to sell" if sell else "not needed"]
    assert _static("stale_sale_sessions") == [str(config.VIVEK_BOT_STALE_SALE_SESSIONS)]
    html = _read(SYSTEM_HTML)
    for key in ("post_bell_next_open", "own_bar", "stale_sale_sessions"):
        assert f'set("{key}"' in html, f"system.html no longer fills data-r={key!r} from bot_rules.json"
    rows = _rule_rows()
    assert "A noted buy holds no slot" in rows["A signal after the bell"]
    assert "Hand closes are never held back" in rows["The share’s own price bar"]


def test_the_rulebook_says_which_sectors_the_cap_counts():
    """Since hc4-2 the cap counts GICS sectors, so banks and financial services share one."""
    gics = config.VIVEK_BOT_SECTOR_GICS
    n = len({v for v in gics.values() if v})
    assert gics["banks"] == gics["financial services"], "the row's example no longer holds"
    assert f"Stock sectors are the {n} GICS groups, so banks and financial services count as one" in _rule_rows()["Per-sector cap"]


# Published in bot_rules.json but not filled into the page, and why. A NEW key
# fails the test below until the rulebook says it or this list gives a reason:
# that is how four rules went missing (22 Dec 2026).
_NOT_ON_THE_PAGE = {
    "source": "where the file comes from", "closed_total": "a count, filled in section 8",
    "open_total": "state, not a rule",
    "capacity": "state, not a rule", "skips": "state, not a rule", "evidence_by_market": "section 8's card",
    "fail_open": "state, not a rule: the last run's checks that had no data to judge by",
    "not_enforced": "declared limits nothing enforces", "rules_exits": "which exits count as the rules'",
    "market_holidays": "in words: Entry timing, 'a listed public holiday'",
    "crypto_majors": "in words: Crypto correlation, 'majors vs alts buckets'",
    "sector_gics": "in words: Per-sector cap, 'the 11 GICS groups'", "tp_scale": "in words: the exit ladder",
    "fund_whole_words": "in words: the fund row, 'matched as whole words'",
    "lic_needs_sector": "in words: the product row, 'only when its sector is blank or financial services'",
    "exclude_listing_classes": "in words: the product row, 'listed only as Depositary Shares'",
    "refuse_symbols": "in words: the fund and product rows, 'by ticker'",
}


def test_every_published_rule_is_in_the_rulebook_or_has_a_reason_not_to_be(tmp_path, monkeypatch):
    from scanner import run
    from scanner.broker import vivek_run
    monkeypatch.setattr(vivek_run, "BOOK_DIR", tmp_path)
    monkeypatch.setattr(vivek_run, "UNASSIGNED_FILE", tmp_path / "vivek_bot_book.unassigned.json")
    html = _read(SYSTEM_HTML)
    missing = [k for k in run.bot_rules_payload() if not re.search(rf"\bj\.{k}\b", html) and k not in _NOT_ON_THE_PAGE]
    assert not missing, (f"bot_rules.json publishes {missing}, which the System page's rulebook never mentions: "
                         "say it in the row it belongs to, or give the reason in _NOT_ON_THE_PAGE")


def test_system_page_hydrates_every_cell_span_from_bot_rules():
    """The static words are only the fallback: the page's own script must fill
    each of these keys from bot_rules.json (run for real in the JS suite)."""
    html = _read(SYSTEM_HTML)
    for key in ("entry_cells", "entry_cells_list", "entry_cells_walk", "cycle_tag", "rules_day", "exclude_products"):
        assert f'set("{key}"' in html, f"system.html no longer fills data-r={key!r} from bot_rules.json"
    assert "j.exclude_products" in html and "j.cycle_tag" in html and "j.entry_cells" in html


@pytest.mark.parametrize("stale", [
    "four HIGH-CONVICTION cells",
    "inside the four cells since",
    "up to three cells",
    "1W → 3D → 1D",
    "the ONLY cells the bot trades",
    "wears one 🎯 per cell",
])
def test_system_page_dropped_the_sentences_hc4_3_made_false(stale):
    assert stale not in _html_text(SYSTEM_HTML), f"system.html says {stale!r} again"


def test_high_conviction_is_still_the_bots_cells():
    """The System page says High Conviction selects the bot's entry cells and
    fills both from one table; that needs the two definitions to be one."""
    assert conviction.HC_CELLS == {tf: tuple(ets) for tf, ets in CELLS.items()}
    assert conviction.MAX_MARKS == len(CELLS), (
        "system.html says a name sits in at most one cell per timeframe")


def test_the_system_page_does_not_call_an_older_replays_cohort_the_live_one():
    """Section 4 defines High Conviction by the live cells, then points at the
    backtest, whose own "High conviction" row is whatever rule THAT report was
    run under: on 22 Dec 2026 both published reports (run 2 and 20 Dec) still
    counted the 3D reclaim. Section 8 prints that rule beside the row
    (test/system_backtest.test.js), and section 4 has to say so."""
    text = " ".join(_html_text(SYSTEM_HTML).split())
    assert "each report prints the rule it was run under" in text
    assert "one run before 2026-12-22 still counts the 3D reclaim" in text
    assert 'row("🎯 High conviction", conv.high, rule)' in _read(PUB / "js" / "system-backtest.js"), (
        "section 8 no longer prints a report's rule beside its High conviction row")


def test_about_page_counts_no_cells():
    """A count typed into prose is what went stale ("the four high-conviction
    cells"). The About page points at the rulebook instead."""
    text = _html_text(ABOUT_HTML)
    assert not re.search(r"\b(two|three|four|five|six|\d+)\s+(high-conviction\s+|entry\s+|conviction\s+)?cells\b",
                         text, flags=re.I), "about.html counts the bot's cells in prose again"
    assert 'href="system.html#bot"' in text and 'id="bot"' in _read(SYSTEM_HTML)


def test_about_page_names_the_decks_own_buttons():
    """The sentence read "Filter by these under 200 SMA interaction", a heading
    the deck hides on every screen (styles.css `#toolbar .vkf-label`). It names
    the three buttons, spelled as the deck spells them."""
    js = _read(APP_JS)
    table = js[js.index("const VK_ENTRY = ["):]
    names = re.findall(r'\["\w+",\s+"(\w+)"', table[:table.index("];")])
    assert len(names) == 3
    text = " ".join(re.sub(r"<[^>]+>", "", _html_text(ABOUT_HTML)).split())
    assert f"Filter by these with the {names[0]}, {names[1]} and {names[2]} buttons on the deck." in text
    assert "SMA interaction" not in text


# -- the status sheet ---------------------------------------------------------------

def test_status_sheet_types_no_rule_and_no_close_target():
    """The sheet named "the A/A+ four-cell rules" and showed closes "of 30 ...
    readout at the pre-registered count". 30 was w3-1's read (evidence_brief
    keeps it for that cycle); no later cycle reads its whole cohort at 30, and
    the live one has no register line. The sheet states a count and points at
    the System doc for the rules."""
    code = _js_code(STATUS_JS)
    for stale in ("four-cell", "pre-registered", "CYCLE_TARGET"):
        assert stale not in code, f"status.js puts {stale!r} back on the sheet"
    assert not re.search(r'row\("Closes",[^\n]*\bof\b', code), "the Closes row states a target again"


# -- the bot's own reason in the run log --------------------------------------------

def test_the_no_cell_plan_reason_names_exactly_the_cells_the_bot_trades():
    """`SKIP  SYM [no_cell_plan] ...` is a line in every scan log. Its cell
    list is a literal in the ringfenced file, so it is held to config here."""
    stray = next(tf for tf in ("3D", "4H", "1D", "1W") if tf not in CELLS)
    row = _armed_row("Operating Co Limited", "Industrials")
    row["plans"] = {stray: next(iter(row["plans"].values()))}
    d = vb.evaluate_setup(row)
    assert d["take"] is False and d["code"] == "no_cell_plan"
    want = ", ".join(f"{tf} {'/'.join(ets)}" for tf, ets in CELLS.items())
    assert d["reason"].endswith(f"({want})"), (
        f"the no_cell_plan reason reads {d['reason']!r}; config trades ({want}). "
        "Reword the literal in scanner/broker/vivek_bot.py evaluate_setup (MECHANICAL)")


def test_the_bot_docstring_walks_the_config_cells():
    doc = vb.__doc__ or ""
    assert f"({' > '.join(CELLS)})" in doc, (
        "vivek_bot's rule 3 docstring gives a walk order config does not have")
