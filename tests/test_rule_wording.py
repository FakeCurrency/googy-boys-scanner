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
    """The deck's "Bot cells" pill counts every armed A/A+ row in a cell, both
    sides, funds and products included. It was titled "Rows the bot could
    take": on 22 Dec 2026 it counted 19 on the NASDAQ scan, nine of them shorts
    and five of the ten longs funds or preferred lines the bot refuses. The
    title names what is counted but never taken, while the three switches that
    make it so stand."""
    js = _read(APP_JS)
    titles = re.findall(r'data-high="1" ` \+\s*`title="([^"]*)">Bot cells', js)
    assert len(titles) == 1, f"app.js: expected one Bot cells pill, got {len(titles)}"
    assert "const nHigh = all.filter(isHighConviction).length;" in js, "the pill counts something else now"
    assert "could take" not in titles[0]
    none_taken = (not config.VIVEK_BOT_ALLOW_SHORTS and config.VIVEK_BOT_EXCLUDE_FUNDS
                  and config.VIVEK_BOT_EXCLUDE_PRODUCTS)
    claim = "Shorts, funds and listed products are counted too, and the bot takes none of them."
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


def test_system_page_has_a_product_row_under_the_fund_row():
    word = lambda on: "excluded" if on else "allowed"  # noqa: E731
    assert _static("exclude_funds") == [word(config.VIVEK_BOT_EXCLUDE_FUNDS)]
    assert _static("exclude_products") == [word(config.VIVEK_BOT_EXCLUDE_PRODUCTS)], (
        "the rule table's product row is missing, or its static value is not config's")
    rows = re.findall(r"<tr>.*?</tr>", _read(SYSTEM_HTML), flags=re.S)
    at = [i for i, r in enumerate(rows) if 'data-r="exclude_funds"' in r]
    assert len(at) == 1 and 'data-r="exclude_products"' in rows[at[0] + 1], (
        "the product row belongs straight under the fund row it extends")


def test_system_page_hydrates_every_cell_span_from_bot_rules():
    """The static words are only the fallback: the page's own script must fill
    each of these keys from bot_rules.json (run for real in the JS suite)."""
    html = _read(SYSTEM_HTML)
    for key in ("entry_cells", "entry_cells_list", "entry_cells_walk", "cycle_tag", "exclude_products"):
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
