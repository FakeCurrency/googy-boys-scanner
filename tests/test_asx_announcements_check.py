"""The ASX announcements count (29 Dec 2026, the owner's "Yes to all"; the wide
search's B): scripts/asx_announcements_check.py and its workflow.

The law is docs/DECISIONS_2026-10-14.md, "B. ASX company announcements: a count
first, with no price in it", written and pushed before a headline was read. This
suite holds config.ASX_ANN_CHECK_* to its words, and holds the script to:

* a reader that never guesses (the page has not been seen by whoever wrote it:
  every page here is MADE UP from a description, the fixture file included);
* fair access: one request at a time, a second apart, the ASX only, no second
  try of a refusal, a stop after ten answers in a row that are no list;
* no price scored and no return: close x volume, to choose the names, and nothing else;
* a green run on every answer, one last line, and a list the reader could not
  read never being a NO GO.

No test reaches the network: the fetch and the turnover are handed in.
"""
from __future__ import annotations

import ast
import datetime as dt
import gzip
import http.client
import io
import json
import math
import pathlib
import re
import shlex
import socket
import ssl
import subprocess
import urllib.error

import pandas as pd
import pytest
import yaml

from scanner import config, universe
from scripts import asx_announcements_check as aac
from tests.test_bare_python_jobs import bare_python_scripts

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "asx_announcements_check.py"
FOLDER = ROOT / ".github" / "workflows"
WF = (FOLDER / "asx_announcements_check.yml").read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]                 # PyYAML reads a bare `on:` as True
JOB = DOC["jobs"]["check"]
KICK = ".github/asx-announcements-kick"
FIXTURE = ROOT / "tests" / "fixtures" / "asx_announcements" / "EXAMPLE_2025.html"
LINES = ("ASX ANNOUNCEMENTS CHECK: GO", "ASX ANNOUNCEMENTS CHECK: NO GO (", "ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (",
         "ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (")
TODAY = dt.date(2026, 12, 29)
D = dt.date
C = config


# ── made-up pages (nobody here has seen the real one) ────────────────────────

MARK = '<img src="/images/icon-price-sensitive.svg" class="pricesens" alt="asterix" title="price sensitive">'


def row(day: dt.date, headline: str, sens: bool = False, clock: str = "9:30 AM") -> str:
    return (f'<tr><td>{day:%d/%m/%Y} <br><span class="dates-time">{clock}</span></td>'
            f'<td class="pricesens">{MARK if sens else "&nbsp;"}</td>'
            f'<td><a href="/asx/v2/statistics/displayAnnouncement.do?display=pdf&amp;idsId=1">{headline}<br>'
            f'<img class="pdf" src="/i.svg" alt="PDF"><span class="page">3 pages</span>'
            f'<span class="filesize">120.5KB</span></a></td></tr>')


HEAD = '<thead><tr><th>Date</th><th class="pricesens">Price sens.</th><th>Headline</th></tr></thead>'


def page(*rows: str, head: str = HEAD) -> str:
    return f"<html><body><h1>Announcements</h1><table>{head}<tbody>{''.join(rows)}</tbody></table></body></html>"


def plain(year: int, extra: tuple = ()) -> str:
    """An ordinary year: four routine notices and one price-sensitive report."""
    return page(row(D(year, 2, 20), "Half Year Accounts", True), row(D(year, 3, 3), "Change of Director's Interest Notice"),
                row(D(year, 6, 30), "Appendix 3Y"), row(D(year, 10, 1), "Notice of Annual General Meeting"),
                row(D(year, 11, 12), "Results of Meeting"), *extra)


BLOCKED = "<html><head><title>Access Denied</title></head><body><h1>Access Denied</h1><p>Reference 18.2f</p></body></html>"


# ── the reader ───────────────────────────────────────────────────────────────

def test_the_fixture_page_says_it_is_made_up_and_reads_whole():
    text = FIXTURE.read_text(encoding="utf-8")
    assert "MADE UP" in text and "NOT captured" in text, "nobody has seen the real page: the fixture must say so"
    got = aac.read_page(text, 2025)
    assert (got.status, got.unread, got.other_year, got.guessed, got.more) == (aac.OK, 0, 0, False, False)
    assert [(r["date"], r["time"], r["sens"], r["headline"]) for r in got.rows] == [
        ("2025-12-19", "16:41", False, "Change of Director's Interest Notice"),
        ("2025-10-27", "08:17", True, "EXM upgrades FY26 EBITDA guidance"),
        ("2025-08-21", "09:02", True, "Appendix 4E and Annual Report - profit increased"),
        ("2025-05-14", "12:30", True, "Trading Update & Outlook"),
        ("2025-03-03", "10:05", True, "Mineral Resource upgraded at Example Creek"),
        ("2025-01-02", "09:59", False, "Notification of cessation of securities - EXM")]
    assert dict(got.seen) == {"a picture": 4, "empty": 2}
    # the table in the navigation and the one inside a <script> are not the list
    assert [aac.why_not_an_event(r["headline"], r["sens"]) for r in got.rows] == [
        "not price-sensitive", "", "starts as the result itself", "no word of the first list",
        "no word of the second list", "not price-sensitive"]


def test_the_page_count_and_file_size_are_not_part_of_a_headline():
    got = aac.read_page(page(row(D(2025, 5, 1), "Profit guidance raised", True)), 2025)
    assert [r["headline"] for r in got.rows] == ["Profit guidance raised"]
    flat = page('<tr><td>01/05/2025 10:00 AM</td><td>*</td><td><a href="x.pdf">Profit guidance raised 3 pages 120.5KB</a></td></tr>')
    got = aac.read_page(flat, 2025)
    assert [(r["headline"], r["sens"]) for r in got.rows] == [("Profit guidance raised", True)]


@pytest.mark.parametrize("markup,want", [
    # the time in a cell of its own, the mark as a word, a date with the month's name, a 24-hour clock
    ('<table><tr><th>Date</th><th>Time</th><th>Price sensitive</th><th>Headline</th></tr>'
     '<tr><td>3 Mar 2025</td><td>14:05</td><td>Yes</td><td><a href="a.pdf">Guidance upgraded</a></td></tr>'
     '<tr><td>4 March 2025</td><td>9:00</td><td></td><td><a href="b.pdf">Appendix 3Y</a></td></tr></table>',
     [("2025-03-03", "14:05", True, "Guidance upgraded"), ("2025-03-04", "09:00", False, "Appendix 3Y")]),
    # cells and rows that are never closed, as browsers allow
    ('<table><tr><th>Date<th>Price sens.<th>Headline'
     '<tr><td>03/03/2025 2:05 pm<td><img alt="price sensitive"><td><a href="a.pdf">Guidance upgraded</a>'
     '<tr><td>04/03/2025 9:00 am<td>&nbsp;<td><a href="b.pdf">Appendix 3Y</a></table>',
     [("2025-03-03", "14:05", True, "Guidance upgraded"), ("2025-03-04", "09:00", False, "Appendix 3Y")]),
    # the heading over the mark is a picture with no words
    ('<table><tr><th>Date</th><th><img alt="price sensitive"></th><th>Headline</th></tr>'
     '<tr><td>2025-03-03 12:00 AM</td><td><span class="icon"></span></td><td>Guidance upgraded</td></tr></table>',
     [("2025-03-03", "00:00", True, "Guidance upgraded")]),
])
def test_the_reader_bears_a_layout_that_has_drifted(markup, want):
    got = aac.read_page(f"<html><body>{markup}</body></html>", 2025)
    assert got.status == aac.OK and got.unread == 0
    assert [(r["date"], r["time"], r["sens"], r["headline"]) for r in got.rows] == want


def test_with_no_heading_row_the_columns_come_from_the_rows_and_that_is_said():
    got = aac.read_page(page(row(D(2025, 3, 3), "Guidance upgraded", True), row(D(2025, 3, 4), "Appendix 3Y"), head=""), 2025)
    assert got.status == aac.OK and got.guessed is True
    assert [(r["sens"], r["headline"]) for r in got.rows] == [(True, "Guidance upgraded"), (False, "Appendix 3Y")]
    # four cells and no heading: which is the mark cannot be known, so no row is read and none is guessed
    wide = ('<table><tr><td>03/03/2025 9:00 AM</td><td>x</td><td></td><td><a href="a.pdf">Guidance upgraded</a></td></tr></table>')
    got = aac.read_page(wide, 2025)
    assert got.status == aac.UNREAD and got.rows == [] and dict(got.why) == {"no column for the price-sensitive mark": 1}


def test_a_row_it_cannot_read_is_counted_and_never_guessed():
    no_time = '<tr><td>05/03/2025</td><td>&nbsp;</td><td><a href="c.pdf">Appendix 2A</a></td></tr>'
    no_date = '<tr><td>yesterday 9:00 AM</td><td>&nbsp;</td><td><a href="c.pdf">Appendix 2A</a></td></tr>'
    no_words = '<tr><td>06/03/2025 9:00 AM</td><td>&nbsp;</td><td><a href="c.pdf"><span class="page">2 pages</span></a></td></tr>'
    got = aac.read_page(page(row(D(2025, 3, 3), "Guidance upgraded", True), no_time, no_date, no_words), 2025)
    assert got.status == aac.UNREAD and len(got.rows) == 1 and got.unread == 3
    assert dict(got.why) == {"no time": 1, "no date": 1, "no headline": 1}
    # one odd row in a long list is inside the tolerance written in config, and is still counted
    many = [row(D(2025, 1, 1) + dt.timedelta(days=i), f"Notice {i}") for i in range(60)]
    got = aac.read_page(page(*many, no_time), 2025)
    assert 1 / 61 <= C.ASX_ANN_CHECK_MAX_UNREAD_ROW_SHARE < 3 / 61
    assert (got.status, len(got.rows), got.unread) == (aac.OK, 60, 1)
    assert aac.read_page(page(*many, no_time, no_date, no_words), 2025).status == aac.UNREAD


def test_a_page_that_is_no_list_is_said_and_an_empty_list_is_readable():
    for text in (BLOCKED, "", "<html><body><table><tr><td>Home</td><td>Prices</td></tr></table></body></html>",
                 "\x00\x01 not html <<<>>>"):
        got = aac.read_page(text, 2025)
        assert got.status == aac.NOT_A_LIST and got.rows == [] and got.note, text[:30]
    assert aac.read_page(page(), 2025).status == aac.EMPTY, "the heading and no rows: a company not listed yet"
    said = aac.read_page("<html><body><p>There are No Announcements for this period.</p></body></html>", 2025)
    assert said.status == aac.EMPTY and "no announcements" in said.note
    assert all(w == w.lower() for w in C.ASX_ANN_CHECK_EMPTY_WORDS)


def test_rows_of_another_year_are_left_out_and_a_page_of_them_is_the_wrong_year():
    got = aac.read_page(page(row(D(2025, 3, 3), "A"), row(D(2025, 4, 3), "B"), row(D(2024, 12, 31), "C")), 2025)
    assert (got.status, len(got.rows), got.other_year) == (aac.OK, 2, 1)
    got = aac.read_page(plain(2026), 2016)
    assert got.status == aac.WRONG_YEAR and got.rows == [] and got.other_year == 5


def test_a_link_to_a_further_page_is_noticed():
    assert aac.read_page(page(row(D(2025, 3, 3), "A")) + '<a href="?page=2">Next</a>', 2025).more is True
    assert aac.read_page(page(row(D(2025, 3, 3), "A")) + '<a href="/next-steps">What comes next for you</a>', 2025).more is False


@pytest.mark.parametrize("link,want", [
    # the settled rule: its words, arrows and spaces apart and capitals ignored, START with next, more or older
    ('<a href="x">Next</a>', True), ('<a href="x">NEXT PAGE &raquo;</a>', True), ('<a href="x">next &gt;&gt;</a>', True),
    ('<a href="x"> &rsaquo; Next 20</a>', True), ('<a href="x">More announcements</a>', True), ('<a href="x">more&hellip;</a>', True),
    ('<a href="x">&laquo; Older</a>', True), ('<a href="x">Older announcements &rarr;</a>', True),
    ('<a href="x"><span>Next</span> <img src="a.svg"></a>', True),
    # ... or it is marked as the next page, whatever it says
    ('<a href="x" rel="next">2</a>', True), ('<a href="x" rel="nofollow NEXT">Page 2</a>', True),
    ('<link rel="next" href="x">', True),
    # a link of nothing but forward arrows was a further page before the rule was widened, and still is
    ('<a href="x">&gt;&gt;</a>', True), ('<a href="x">&raquo;</a>', True),
    # not one: the word is not at the start, is another word, or the link points back
    ('<a href="x">What comes next for you</a>', False), ('<a href="x">Read more</a>', False),
    ('<a href="x">Nextgen Limited</a>', False), ('<a href="x">Moreton Resources</a>', False),
    ('<a href="x">Previous</a>', False), ('<a href="x">&laquo;</a>', False), ('<a href="x">&lt;&lt;</a>', False),
    ('<a href="x" rel="prev">1</a>', False), ('<a href="x" rel="nextish">1</a>', False),
    # nothing is guessed from an address
    ('<a href="?page=2">2</a>', False), ('<a href="/next?more=1&amp;older=1">Home</a>', False),
])
def test_a_list_is_cut_short_on_any_link_that_says_next_more_or_older_or_is_marked_next(link, want):
    listed = page(row(D(2025, 3, 3), "A"))
    assert aac.read_page(listed + link, 2025).more is want, "a link outside every table"
    assert aac.read_page(link + listed, 2025).more is want, "before the list"
    if not link.startswith("<link"):
        pager = f"<tr><td colspan=3>1 {link}</td></tr>"
        assert aac.read_page(page(row(D(2025, 3, 3), "A"), pager), 2025).more is want, "a pager in a row of the table"
        inner = f"<table><tr><td>{link}</td></tr></table>"
        assert aac.read_page(page(row(D(2025, 3, 3), "A")).replace("</table>", "</table>" + inner), 2025).more is want
    law = " ".join((ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8").split())
    assert "A list counts as cut short on any link that says next, more or older, or is marked as the next page." in law


def test_a_headline_that_starts_with_more_or_next_is_a_headline_and_not_a_further_page():
    """With 470 names over 8 years some headline starts "More ..." or "Next ...". If that counted as a further
    page, a missed line 3 could never be a NO GO."""
    got = aac.read_page(page(row(D(2025, 3, 3), "More high grade gold at Example Creek", True),
                             row(D(2025, 4, 3), "Next steps for the Example project"), row(D(2025, 5, 3), "Older Persons Housing update")), 2025)
    assert (got.status, len(got.rows), got.more) == (aac.OK, 3, False)
    # the same words in a row with no date are a pager
    assert aac.read_page(page(row(D(2025, 3, 3), "A"), '<tr><td></td><td></td><td><a href="x">More announcements</a></td></tr>'), 2025).more


@pytest.mark.parametrize("text,want", [("10:32 AM", "10:32"), ("12:05 am", "00:05"), ("12:05 PM", "12:05"), ("4.41 p.m.", "16:41"),
                                       ("23:59", "23:59"), ("9:07:33", "09:07"), ("25:00", None), ("13:00 PM", None), ("", None)])
def test_a_time_is_read_onto_the_24_hour_clock(text, want):
    assert aac.read_time(text) == want


def test_a_date_is_read_the_australian_way_and_a_wrong_one_is_none():
    assert aac.read_date("03/04/2025 9:00 AM")[0] == D(2025, 4, 3)
    assert aac.read_date("31/02/2025")[0] is None and aac.read_date("12 Foo 2025")[0] is None
    assert aac.read_date("2025-04-03")[0] == D(2025, 4, 3) and aac.read_date("3-Apr-2025")[0] == D(2025, 4, 3)


# ── the words, frozen in the decision record ─────────────────────────────────

def _law() -> str:
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    head = "\n### B. ASX company announcements: a count first, with no price in it\n"
    assert text.count(head) == 1
    assert "\n## 29 Dec 2026: the wide search, and the three things he said yes to\n" in text.split(head)[0]
    return " ".join(re.split(r"\n##+ ", text.split(head, 1)[1])[0].replace("*", "").split())


def test_the_words_are_the_decision_records_word_for_word():
    law = _law()

    def listed(start: str, end: str) -> tuple:
        assert law.count(start) == 1, start
        return tuple(w.strip() for w in law.split(start, 1)[1].split(end, 1)[0].split(","))

    assert C.ASX_ANN_CHECK_WORDS_A == listed("- holds one of: ", ";")
    assert C.ASX_ANN_CHECK_WORDS_B == listed("- AND one of: ", ";")
    assert C.ASX_ANN_CHECK_WORDS_NOT == listed("- and holds none of: ", ";")
    assert C.ASX_ANN_CHECK_NOT_STARTING == listed("- and does not start with: ", " (the result itself")
    assert "with capitals ignored" in law and "Each word is matched as a whole word." in law
    assert "carries the ASX's price-sensitive mark" in law
    assert tuple(f'"{w}"' for w in C.ASX_ANN_CHECK_DESCRIBE) == tuple(
        w.strip() for w in re.split(r", | or ", law.split("how many price-sensitive headlines hold ", 1)[1].split(" at all.", 1)[0]))
    assert "Those figures can start nothing." in law


def test_every_number_in_config_is_the_one_the_decision_record_states():
    law = _law()
    first = dt.date.fromisoformat(C.ASX_ANN_CHECK_FROM)
    years, probe = C.ASX_ANN_CHECK_YEARS, C.ASX_ANN_CHECK_PROBE_YEARS
    names = len(C.ASX_ANN_CHECK_PROBE_OLD) + len(C.ASX_ANN_CHECK_PROBE_NEW)
    tens = {10: "ten"}
    said = {
        "QUIET_DAYS": f"One event a company in any {C.ASX_ANN_CHECK_QUIET_DAYS} days: a second inside "
                      f"{C.ASX_ANN_CHECK_QUIET_DAYS} days of a counted one is not counted.",
        "TURNOVER": f"ASX names whose {C.ASX_ANN_CHECK_TURNOVER_SESSIONS}-session average turnover is "
                    f"A${C.ASX_ANN_CHECK_MIN_TURNOVER:,.0f} or more on the day of the check, funds and trusts left out "
                    "by the bot's own name rules.",
        "GAP": "One request at a time, a second apart, the browser-shaped reader the scanner already uses for the "
               "ASX's company list.",
        "PROBE": f"It first asks for {names} names fixed in config beforehand ({tens[len(C.ASX_ANN_CHECK_PROBE_OLD)]} listed "
                 f"before 2015, {tens[len(C.ASX_ANN_CHECK_PROBE_NEW)]} since 2020) for {probe[0]}, {probe[1]} and {probe[2]}.",
        "LINE 1": f"at least {C.ASX_ANN_CHECK_PROBE_MIN_NAMES} of the {names} names give a readable list (date, time, the "
                  "price-sensitive mark, headline) for every year asked since they listed.",
        "LINE 2": f"for each year from {years[0]} to {years[-1]}, a readable list for at least "
                  f"{C.ASX_ANN_CHECK_MIN_COVERAGE:.0%} of the names.",
        "LINE 3": f"at least {C.ASX_ANN_CHECK_MIN_EVENTS} events from {first.day} {first:%b %Y} to the day of the run, falling "
                  f"in at least {C.ASX_ANN_CHECK_MIN_MONTHS} different calendar months.",
        "STOP": "If the site refuses, it stops there: nothing is retried through anybody else's servers.",
        "NO GO": "Any one missed: NO GO.",
        "NO PDF": "No announcement itself is opened, only the lists of headlines",
    }
    for what, sentence in said.items():
        assert sentence in law, f"{what}: the record does not say {sentence!r}"
    assert C.ASX_ANN_CHECK_GAP_S == 1.0 and years == tuple(range(years[0], years[-1] + 1))
    assert (first.month, first.day) == (1, 1) and first.year == years[0]


def test_the_probes_twenty_names_are_fixed_real_and_on_the_right_side_of_the_years():
    old, new = C.ASX_ANN_CHECK_PROBE_OLD, C.ASX_ANN_CHECK_PROBE_NEW
    assert len(old) == len(new) == 10 and len({c for c, _y in old + new}) == 20
    assert all(year < 2015 for _c, year in old) and all(2020 <= year <= min(C.ASX_ANN_CHECK_PROBE_YEARS[-1], 2025) for _c, year in new)
    listed = {i["symbol"]: i for i in json.loads(
        (ROOT / "data" / "universe_cache" / "asx.json").read_text(encoding="utf-8"))["items"]}
    # the list is rewritten by every scan and a company can leave it (a takeover): the go line's own 18 must be there
    here = [code for code, _year in old + new if code in listed]
    assert len(here) >= C.ASX_ANN_CHECK_PROBE_MIN_NAMES, f"only {here} are on the scanner's ASX list"
    for code in here:
        assert not aac.is_product(listed[code]["name"], listed[code]["sector"], code, "asx"), code
    # every name is asked at least one year, and an old name all three
    assert all(any(y >= year for y in C.ASX_ANN_CHECK_PROBE_YEARS) for _c, year in new)
    assert all(all(y >= year for y in C.ASX_ANN_CHECK_PROBE_YEARS) for _c, year in old)


@pytest.mark.parametrize("headline,why", [
    ("FY26 earnings guidance upgraded", ""),
    ("COMPANY RAISES PROFIT FORECAST", ""),
    ("Dividend increased; outlook unchanged", ""),
    ("Lifts NPAT guidance", ""),
    ("Upgrade to earnings guidance", ""),
    ("Upgrading earnings guidance", "no word of the first list"),            # "upgrading" is not on the list
    ("NPATA raised", "no word of the second list"),                          # NPATA is not NPAT
    ("Profits increased", "no word of the second list"),                     # nor is "profits" "profit"
    ("Trading Update", "no word of the first list"),
    ("Guidance upgrade follows placement", "a word that rules it out"),
    ("Earnings guidance raised and on-market buy-back", "a word that rules it out"),
    ("Earnings guidance raised, Buyback extended", "a word that rules it out"),
    ("Takeover offer increased - earnings accretive", "a word that rules it out"),
    ("Credit rating upgraded, outlook stable", "a word that rules it out"),
    ("Ore Reserve increased, earnings up", "a word that rules it out"),
    ("Mineral Resources lifts profit guidance", ""),                         # whole words: "Resources" is not "resource"
    ("Appendix 4D - profit increased", "starts as the result itself"),
    ("  half-year results: earnings increased", "starts as the result itself"),
    ("Full Year Results - Profit Increases", "no word of the first list"),   # "increases" is; this is "Increases": capitals ignored
    ("Preliminary Final Report, earnings increased", "starts as the result itself"),
    ("FY25 Annual Report - profit increased", ""),                           # it does not START with it
])
def test_an_event_is_what_the_frozen_words_say(headline, why):
    if headline.startswith("Full Year Results"):
        why = "starts as the result itself"                                  # the words match; the start rules it out
    assert aac.why_not_an_event(headline, True) == why
    assert aac.why_not_an_event(headline, False) == "not price-sensitive", "without the ASX's mark nothing is an event"


def _ev(day, headline="Earnings guidance upgraded", sens=True, clock="09:30"):
    return {"date": day.isoformat(), "time": clock, "sens": sens, "headline": headline}


def test_one_event_a_company_in_sixty_days_counted_from_the_last_counted_one():
    first = D(2020, 1, 10)
    rows = [_ev(first), _ev(first + dt.timedelta(days=59)), _ev(first + dt.timedelta(days=60)),
            _ev(first + dt.timedelta(days=100)), _ev(first + dt.timedelta(days=120))]
    kept = aac.one_a_company(list(reversed(rows)), C.ASX_ANN_CHECK_QUIET_DAYS)
    assert [r["date"] for r in kept] == [first.isoformat(), (first + dt.timedelta(days=60)).isoformat(),
                                         (first + dt.timedelta(days=120)).isoformat()]
    got = aac.count_events({"AAA": rows + [rows[0]], "BBB": [_ev(first), _ev(D(2018, 12, 31)), _ev(first, "Appendix 3Y")]},
                           D(2019, 1, 1), TODAY)
    assert [(e["code"], e["date"]) for e in got["events"]] == [
        ("AAA", "2020-01-10"), ("BBB", "2020-01-10"), ("AAA", "2020-03-10"), ("AAA", "2020-05-09")]
    assert got["funnel"]["a second inside the quiet days"] == 2 and got["funnel"]["outside the days counted"] == 1
    assert got["funnel"]["headlines read"] == 8, "the same row fetched twice is one headline"
    assert got["months"] == 3 and got["by_year"] == {"2020": 4}
    assert set(got["events"][0]) == {"code", "date", "time", "headline"}, "no price, no return, nothing else"


def test_the_description_counts_are_of_price_sensitive_headlines_only():
    rows = {"AAA": [_ev(D(2020, 1, 1), "Trading Update and Outlook"), _ev(D(2020, 2, 1), "Market update", sens=False),
                    _ev(D(2020, 3, 1), "FY21 Guidance"), _ev(D(2020, 4, 1), "Trading updates")]}
    assert aac.describe(rows) == {"price_sensitive": 3, "guidance": 1, "trading update": 1, "market update": 0, "outlook": 1}


# ── asking the ASX ───────────────────────────────────────────────────────────

class Clock:
    def __init__(self):
        self.now, self.slept = 1000.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(seconds, 3))
        self.now += seconds


class Answer:
    def __init__(self, body: bytes, coding: str = ""):
        self.body, self.headers = io.BytesIO(body), {"Content-Encoding": coding}

    def read(self, size=-1):
        return self.body.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http(code) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://www.asx.com.au/x", code, "x", {}, io.BytesIO(b""))


def _asx(script, took=0.25):
    """An Asx whose answers are played from `script` (bytes or an exception)."""
    clock, asked = Clock(), []

    def opener(url, headers, timeout):
        asked.append((url, dict(headers), timeout, clock.now))
        clock.now += took
        what = script.pop(0)
        if isinstance(what, Exception):
            raise what
        return Answer(what)

    logged = []
    return aac.Asx(logged.append, opener=opener, clock=clock, sleep=clock.sleep), asked, clock, logged


def test_it_asks_the_asx_only_with_the_scanners_own_browser_headers():
    asx, asked, _clock, _log = _asx([page(row(D(2025, 3, 3), "A")).encode()])
    got = asx.get("BHP", 2025)
    assert got.status == aac.OK and "<table>" in got.text
    url, headers, timeout, _at = asked[0]
    assert url == "https://www.asx.com.au/asx/v2/statistics/announcements.do?by=asxCode&asxCode=BHP&timeframe=Y&year=2025"
    assert C.ASX_ANN_CHECK_HOSTS == ("www.asx.com.au",) and timeout == C.ASX_ANN_CHECK_TIMEOUT_S
    want = dict(universe._ASX_HEADERS)
    assert {k: v for k, v in headers.items() if k != "Accept"} == {k: v for k, v in want.items() if k != "Accept"}
    assert headers["Accept"] == C.ASX_ANN_CHECK_ACCEPT and headers["Accept"].startswith("text/html")
    assert aac.asx_address(url) and not aac.asx_address(url.replace("https", "http"))
    for elsewhere in ("https://asx.com.au.example.org/x", "https://web.archive.org/web/https://www.asx.com.au/x",
                      "https://www.asx.com.au.example.org/"):
        assert not aac.asx_address(elsewhere)
    with pytest.raises(aac.LeftTheAsx):
        aac._AsxOnly().redirect_request(None, None, 302, "Found", {}, "https://login.example.org/")
    assert "displayAnnouncement" not in SCRIPT.read_text(encoding="utf-8") and ".pdf" not in SCRIPT.read_text(encoding="utf-8")


def test_requests_are_one_at_a_time_and_at_least_the_gap_after_the_last_answer():
    body = page(row(D(2025, 3, 3), "A")).encode()
    asx, asked, clock, _log = _asx([body, body, body])
    for year in (2023, 2024, 2025):
        asx.get("BHP", year)
    starts = [at for *_x, at in asked]
    assert [round(b - a, 3) for a, b in zip(starts, starts[1:])] == [0.25 + C.ASX_ANN_CHECK_GAP_S] * 2
    assert clock.slept == [C.ASX_ANN_CHECK_GAP_S] * 2 and C.ASX_ANN_CHECK_GAP_S >= 1.0
    assert "thread" not in SCRIPT.read_text(encoding="utf-8").lower() and "asyncio" not in SCRIPT.read_text(encoding="utf-8")


@pytest.mark.parametrize("code", [403, 429])
def test_a_refusal_is_never_tried_again(code):
    asx, asked, clock, _log = _asx([_http(code), b"never asked"])
    got = asx.get("BHP", 2025)
    assert (got.status, got.note, len(asked)) == (aac.REFUSED, f"HTTP {code}", 1) and clock.slept == []


def test_a_server_error_or_a_timeout_is_tried_twice_more_with_waits_and_nothing_else_is():
    assert len(C.ASX_ANN_CHECK_BACKOFF_S) == 2
    ok = page(row(D(2025, 3, 3), "A")).encode()
    asx, asked, clock, _log = _asx([_http(503), TimeoutError("slow"), ok])
    assert asx.get("BHP", 2025).status == aac.OK and len(asked) == 3
    assert [s for s in clock.slept if s in C.ASX_ANN_CHECK_BACKOFF_S] == list(C.ASX_ANN_CHECK_BACKOFF_S)
    # a timeout wrapped by urllib is a timeout; three tries and no more
    asx, asked, _clock, _log = _asx([_http(500), urllib.error.URLError(socket.timeout("timed out")), _http(502), ok])
    got = asx.get("BHP", 2025)
    assert got.status == aac.FAILED and "after 3 tries" in got.note and len(asked) == 3
    # the brief's "5xx and timeouts only": a refused or reset connection, a name that does not resolve and a TLS
    # error fail the page at once, with no wait
    for broken in (urllib.error.URLError(ConnectionRefusedError("refused")), ConnectionResetError("reset"),
                   urllib.error.URLError(socket.gaierror("no such name")), urllib.error.URLError(ssl.SSLError("tls")),
                   OSError("anything")):
        asx, asked, clock, _log = _asx([broken, ok])
        got = asx.get("BHP", 2025)
        assert (got.status, len(asked), clock.slept) == (aac.FAILED, 1, []), repr(broken)
        assert "tries" not in got.note
    doc = " ".join(aac.__doc__.split())
    assert "tried again only after an HTTP 5xx or a timeout, twice at most" in doc and "fails that page at once" in doc
    asx, asked, _clock, _log = _asx([_http(404), ok])
    assert asx.get("BHP", 2025) == aac.Fetched(aac.FAILED, note="HTTP 404") and len(asked) == 1
    asx, asked, _clock, _log = _asx([aac.LeftTheAsx("away"), ok])
    assert asx.get("BHP", 2025).status == aac.REFUSED and len(asked) == 1


class Cut(Answer):
    """An answer that begins and is cut off part-way."""

    def read(self, size=-1):
        raise http.client.IncompleteRead(b"abc", 10)


def played(script):
    """An Asx whose opener hands back the script's own answer objects (or raises its exceptions)."""
    asx, asked, clock, _log = _asx([])

    def opener(url, headers, timeout):
        asked.append(url)
        what = script.pop(0)
        if isinstance(what, Exception):
            raise what
        return what
    asx.opener = opener
    return asx, asked, clock


def test_no_broken_answer_gets_out_of_get_as_an_exception():
    """A body cut off mid-read and a status line that is not one are http.client's HTTPException, not OSError:
    one such answer in 4,000 used to end the whole count as a crash."""
    ok = page(row(D(2025, 3, 3), "A")).encode()
    assert not issubclass(http.client.IncompleteRead, OSError) and not issubclass(http.client.BadStatusLine, OSError)
    # cut off part-way three times: FAILED after the two further tries, never a raise
    asx, asked, clock = played([Cut(b""), Cut(b""), Cut(b"")])
    got = asx.get("BHP", 2025)
    assert got == aac.Fetched(aac.FAILED, note="the answer was cut short after 3 tries") and len(asked) == 3
    assert [s for s in clock.slept if s in C.ASX_ANN_CHECK_BACKOFF_S] == list(C.ASX_ANN_CHECK_BACKOFF_S)
    # cut off once, then whole: read; and the gap is still counted from the cut answer's end
    asx, asked, clock = played([Cut(b""), Answer(ok)])
    assert asx.get("BHP", 2025).status == aac.OK and len(asked) == 2 and asx._last_end is not None
    # any other HTTPException (a broken status line, a closed line) fails the page at once
    for broken in (http.client.BadStatusLine("x"), http.client.RemoteDisconnected("gone"), http.client.HTTPException("x")):
        asx, asked, clock = played([broken, Answer(ok)])
        got = asx.get("BHP", 2025)
        assert (got.status, len(asked)) == (aac.FAILED, 1), repr(broken)


def test_a_cut_short_answer_in_a_whole_run_is_a_failed_page_and_a_green_run(tmp_path):
    asx_cut, _asked, _clock = played([Cut(b""), Cut(b""), Cut(b"")])
    world = _world()
    code, lines, counts, _asked, _out = _run(
        tmp_path, lambda c, y: asx_cut.get(c, y) if (c, y) == (MADE_UP[7], 2021) else world(c, y))
    assert code == 0 and lines[-1] == "ASX ANNOUNCEMENTS CHECK: GO", lines[-1]
    assert counts["coverage"]["by_year"]["2021"]["not_readable"] == {"failed": 1}


def test_a_packed_answer_is_unpacked_and_an_endless_one_is_not_a_list(monkeypatch):
    asx, _asked, _clock, _log = _asx([gzip.compress(page(row(D(2025, 3, 3), "A")).encode())])
    assert "<table>" in asx.get("BHP", 2025).text
    monkeypatch.setattr(config, "ASX_ANN_CHECK_MAX_PAGE_BYTES", 50)
    asx, _asked, _clock, _log = _asx([b"x" * 51])
    assert asx.get("BHP", 2025).status == aac.FAILED


def test_progress_is_said_every_hundred_requests():
    body = page(row(D(2025, 3, 3), "A")).encode()
    asx, _asked, _clock, logged = _asx([body] * 205)
    for i in range(205):
        asx.get("BHP", 2025)
    assert C.ASX_ANN_CHECK_PROGRESS_EVERY == 100 and len(logged) == 2 and "200 requests" in logged[1]


def _asker(answers, tmp_path=None, clock=None):
    """An Asker over a function (code, year) -> Fetched; returns it and the list of what was asked."""
    asked = []

    def fetch(code, year):
        asked.append((code, year))
        return answers(code, year)

    out = io.StringIO()
    return aac.Asker(aac.Run(out), fetch, tmp_path, clock=clock or Clock()), asked, out


def test_after_ten_refusals_in_a_row_the_whole_run_stops_asking():
    assert C.ASX_ANN_CHECK_REFUSALS_STOP == 10
    asker, asked, out = _asker(lambda c, y: aac.Fetched(aac.REFUSED, note="HTTP 403"))
    got = [asker.ask("BHP", 1990 + i).status for i in range(15)]
    assert got == [aac.REFUSED] * 10 + [aac.NOT_ASKED] * 5 and len(asked) == 10
    assert asker.stop_cause == aac.FETCH and "10 answers in a row" in asker.stopped and "::warning" in out.getvalue()
    # nine, then a list, then nine more: never ten in a row
    plan = [aac.Fetched(aac.REFUSED)] * 9 + [aac.Fetched(aac.OK, plain(2025))] + [aac.Fetched(aac.FAILED)] * 9
    asker, asked, _out = _asker(lambda c, y: plan.pop(0))
    for i in range(19):
        asker.ask(f"N{i}", 2025)
    assert not asker.stopped and len(asked) == 19
    # pages that come but are no list stop it too, and that is the reader's trouble, not the fetch's
    asker, asked, _out = _asker(lambda c, y: aac.Fetched(aac.OK, BLOCKED))
    for i in range(12):
        asker.ask(f"N{i}", 2025)
    assert len(asked) == 10 and asker.stop_cause == aac.READER


def test_a_page_is_asked_once_and_the_run_stops_when_its_time_is_up():
    clock = Clock()
    asker, asked, _out = _asker(lambda c, y: aac.Fetched(aac.OK, plain(y)), clock=clock)
    assert asker.ask("BHP", 2025) is asker.ask("BHP", 2025) and asked == [("BHP", 2025)]
    clock.now += 60 * C.ASX_ANN_CHECK_MAX_RUN_MIN + 1
    assert asker.ask("CBA", 2025).status == aac.NOT_ASKED and asker.stop_cause == aac.FETCH and "out of time" in asker.stopped
    assert asker.ask("BHP", 2025).status == aac.OK, "what was read stays read"
    assert C.ASX_ANN_CHECK_MAX_RUN_MIN + 20 <= JOB["timeout-minutes"] <= 360
    # about 470 names x 8 years, each a second after the last answer ended: room for 4 seconds a page
    assert C.ASX_ANN_CHECK_MAX_RUN_MIN == 300 and 60 * C.ASX_ANN_CHECK_MAX_RUN_MIN / (470 * len(C.ASX_ANN_CHECK_YEARS) + 45) > 4


def test_the_first_pages_and_the_first_unread_ones_are_kept_whole(tmp_path):
    def answers(code, year):
        return aac.Fetched(aac.OK, BLOCKED if code.startswith("X") else plain(year))

    asker, _asked, _out = _asker(answers, tmp_path / "raw")
    for code in ("AAA", "BBB", "CCC", "DDD", "XAA", "EEE", "XBB", "XCC", "FFF", "XDD"):
        asker.ask(code, 2025)
    kept = sorted(p.name for p in (tmp_path / "raw").iterdir())
    assert C.ASX_ANN_CHECK_RAW_PAGES == 3
    assert kept == ["first_1_AAA_2025.html", "first_2_BBB_2025.html", "first_3_CCC_2025.html",
                    "unread_1_XAA_2025.html", "unread_2_XBB_2025.html", "unread_3_XCC_2025.html"]
    assert (tmp_path / "raw" / "unread_1_XAA_2025.html").read_text() == BLOCKED


HEADED = ('<!DOCTYPE html><html><head><title>t</title><script>var t = "<table><tr><td>in a script</td></tr></table>";</script>'
          '</head><body class="x"><div id="nav">menu</div>{body}</body></html>')


@pytest.mark.parametrize("text,starts", [
    (HEADED.format(body="<TABLE class='a'><tr><td>the list</td></tr></table>"), "<TABLE class='a'>"),     # the first table after </head>
    (HEADED.format(body="<p>Access Denied</p>"), '<body class="x">'),                                     # no table there: from <body on
    ('<html><script>var t = "<table>";</script><body><p>x</p><table id="b"><tr><td>1</td></tr></table></body></html>', '<table id="b">'),
    ('<html><script>var t = "<table>";</script><body><p>no list</p></body></html>', "<body>"),            # no </head>: after <body
    ("<html><head><script>var t = '<table>';</script></head>\n<!-- c --><body id='b'><p>no list</p></body></html>", "<body id='b'>"),
    ("<table><tr><td>bare</td></tr></table>", "<table>"), ("just words", "just words"), ("", ""),
])
def test_the_piece_of_a_page_shown_in_the_log_never_starts_inside_the_head(text, starts):
    at = aac.raw_from(text)
    assert 0 <= at <= len(text) and text[at:].startswith(starts), text[at:at + 40]


def test_the_log_shows_the_fixture_from_its_first_table_in_the_body(tmp_path):
    text = FIXTURE.read_text(encoding="utf-8")
    assert text.lower().find("<table") < text.lower().find("</head>"), "the fixture's first <table is in a script's string"
    asker, _asked, out = _asker(lambda c, y: aac.Fetched(aac.OK, text), tmp_path / "raw")
    asker.ask("EXM", 2025)
    logged = out.getvalue().splitlines()
    at = text.find('<table class="nav">')
    assert logged[0] == f"@@RAW BEGIN first EXM 2025 (from character {at} of {len(text)})" and "@@RAW END" in logged
    assert logged[1].startswith('  | <table class="nav">') and not any("not a row" in ln for ln in logged)
    assert any("EXM upgrades FY26 EBITDA guidance" in ln for ln in logged)


# ── the one thing read off a price ───────────────────────────────────────────

def _frame(closes, volumes, last=D(2026, 12, 24)):
    days = pd.bdate_range(end=pd.Timestamp(last), periods=len(closes))
    return pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": closes, "Volume": volumes}, index=days)


def test_turnover_is_the_average_of_close_times_volume_over_twenty_sessions_and_nothing_else():
    assert C.ASX_ANN_CHECK_TURNOVER_SESSIONS == 20 and C.ASX_ANN_CHECK_MIN_TURNOVER == 300_000.0
    flat = _frame([2.0] * 30, [100_000] * 30)
    assert aac.turnover_of(flat, 20) == 200_000.0
    # a share that doubled and one that halved, at the same money a day: the same answer, so no return is in it
    up = _frame([1.0 + i / 29 for i in range(30)], [200_000 / (1.0 + i / 29) for i in range(30)])
    down = _frame([2.0 - i / 29 for i in range(30)], [200_000 / (2.0 - i / 29) for i in range(30)])
    assert aac.turnover_of(up, 20) == pytest.approx(200_000.0) and aac.turnover_of(down, 20) == pytest.approx(200_000.0)
    # only the last twenty bars count
    late = _frame([2.0] * 30, [0] * 10 + [100_000] * 20)
    assert aac.turnover_of(late, 20) == 200_000.0
    assert aac.turnover_of(_frame([2.0] * 19, [1] * 19), 20) is None, "too few bars is not a turnover"
    assert aac.turnover_of(pd.DataFrame({"Close": [1.0]}), 20) is None and aac.turnover_of(None, 20) is None


def test_todays_bar_is_dropped_while_the_asx_day_is_not_final():
    sydney = dt.timezone(dt.timedelta(hours=11))
    frame = _frame([2.0] * 21, [1] * 21, last=D(2026, 12, 29))
    during = dt.datetime(2026, 12, 29, 14, 0, tzinfo=sydney)
    after = dt.datetime(2026, 12, 29, 16, 40, tzinfo=sydney)
    assert len(aac.drop_forming(frame, during)) == 20 and len(aac.drop_forming(frame, after)) == 21
    assert len(aac.drop_forming(frame, during + dt.timedelta(days=1))) == 21


def test_the_script_scores_no_price_and_works_out_no_return():
    src = SCRIPT.read_text(encoding="utf-8")
    assert src.isascii()
    tree = ast.parse(src)
    by_name = {f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}
    code = "\n".join(line.split("  #")[0] for line in src.split('"""', 2)[2].splitlines())
    # prices come in through one function, and one function reads them
    importers = [f.name for f in by_name.values() for node in ast.walk(f)
                 if isinstance(node, ast.ImportFrom) and node.module == "scanner" and any(a.name == "data" for a in node.names)]
    assert importers == ["average_turnover"] and src.count("data.fetch(") == 1
    top = {(n.module, a.name) for n in tree.body if isinstance(n, ast.ImportFrom) for a in n.names}
    assert {m for m, _a in top if m and m.split(".")[0] in ("scanner", "scripts", "phasemap")} == {
        "scanner", "scanner.best_buys.products", "scanner.universe"}
    assert ("scanner", "config") in top and ("scanner", "data") not in top, "the heavy import stays inside the one function"
    for column in ('"Close"', '"Volume"'):
        users = [name for name, f in by_name.items() if column in ast.get_source_segment(src, f)]
        assert users == ["turnover_of"], f"{column} is read in {users}"
    math = ast.get_source_segment(src, by_name["turnover_of"])
    assert '(last["Close"] * last["Volume"]).mean()' in math
    for word in ("pct_change", ".shift(", ".diff(", "cumprod", "np.log", "math.log", '"Open"', '"High"', '"Low"', "Adj Close",
                 "yfinance", "LENS_TRIAL", "lens_trial", "VIVEK_", "vivek", "broker", "public/data", "journal/"):
        assert word not in code, word
    # every number it reads is its own, plus the one bar-final table
    read = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
            and n.value.id == "config"}
    assert read and all(name.startswith("ASX_ANN_CHECK_") or name == "BAR_FINAL" for name in read), sorted(read)
    unread = {n for n in dir(config) if n.startswith("ASX_ANN_CHECK_")} - read
    assert unread == set(), f"config numbers nothing reads: {sorted(unread)}"
    others = [p.name for p in list((ROOT / "scanner").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
              if p not in (SCRIPT, ROOT / "scanner" / "config.py") and "ASX_ANN_CHECK" in p.read_text(encoding="utf-8")]
    assert others == [], f"nothing else reads the count's numbers: {others}"


def test_the_names_are_todays_liquid_shares_with_funds_and_trusts_out():
    items = [{"symbol": "AAA", "name": "Alpha Mining Limited", "sector": "Materials", "yf": "AAA.AX"},
             {"symbol": "BBB", "name": "Beta Retail Limited", "sector": "Retailing", "yf": "BBB.AX"},
             {"symbol": "CCC", "name": "Gamma Software Limited", "sector": "Software & Services"},          # no yf: CODE.AX
             {"symbol": "DDD", "name": "Delta Health Limited", "sector": "Health Care", "yf": "DDD.AX"},
             {"symbol": "ETF", "name": "Example Australian Shares ETF", "sector": "Not Applic", "yf": "ETF.AX"},
             {"symbol": "RRR", "name": "Example Property Trust", "sector": "Equity Real Estate Investment Trusts (REITs)",
              "yf": "RRR.AX"}]
    asked = []

    def turnover(tickers):
        asked.append(tickers)
        return {"AAA.AX": 300_000.0, "BBB.AX": 299_999.99, "CCC.AX": 5_000_000.0, "DDD.AX": None}

    got = aac.choose_names(items, turnover)
    assert asked == [["AAA.AX", "BBB.AX", "CCC.AX", "DDD.AX"]], "a fund's price is never asked for"
    assert [x["code"] for x in got["names"]] == ["AAA", "CCC"]
    assert (got["listed"], got["products"], got["asked"], got["priced"]) == (6, 2, 4, 3)
    assert aac.is_product.__module__ == "scanner.best_buys.products"


# ── a whole run, on made-up pages ────────────────────────────────────────────

PROBE = [c for c, _y in C.ASX_ANN_CHECK_PROBE_OLD + C.ASX_ANN_CHECK_PROBE_NEW]
MADE_UP = [f"Z{i:02d}" for i in range(40)]            # forty made-up companies beside the probe's twenty
LISTED = dict(C.ASX_ANN_CHECK_PROBE_OLD + C.ASX_ANN_CHECK_PROBE_NEW)


def _universe(tmp_path) -> pathlib.Path:
    items = [{"symbol": c, "name": f"{c} Holdings Limited", "sector": "Materials", "yf": f"{c}.AX"} for c in PROBE + MADE_UP]
    items.append({"symbol": "FND", "name": "Example Income Fund", "sector": "Not Applic", "yf": "FND.AX"})
    items.append({"symbol": "THN", "name": "Thin Limited", "sector": "Materials", "yf": "THN.AX"})
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "asx.json"
    path.write_text(json.dumps({"saved_at": "2026-12-28T05:41:10+00:00", "market": "asx", "items": items}))
    return path


def _turnover(tickers):
    return {t: (50_000.0 if t == "THN.AX" else 2_000_000.0) for t in tickers}


def _world(events_a_year=4, bad=None):
    """(code, year) -> Fetched. A made-up company raises its guidance `events_a_year` times a year, each company in
    its own months; a probe name has ordinary years from its listing on. `bad` may put another answer in."""
    def answers(code, year):
        if bad:
            other = bad(code, year)
            if other is not None:
                return other
        if code in LISTED:
            return aac.Fetched(aac.OK, plain(year) if year >= LISTED[code] else page())
        k = int(code[1:])
        rows = [row(D(year, 1 + (k % 3) + 3 * q, 15), f"{code} upgrades FY{year % 100} earnings guidance", True, "8:45 AM")
                for q in range(events_a_year)]
        return aac.Fetched(aac.OK, plain(year, tuple(rows)))
    return answers


def _run(tmp_path, answers, turnover=_turnover, today=TODAY):
    out, said, asked = tmp_path / "out", io.StringIO(), []

    def fetch(code, year):
        asked.append((code, year))
        return answers(code, year)

    code = aac.main(["--out", str(out), "--universe", str(_universe(tmp_path))], out=said, fetch=fetch, turnover=turnover, today=today)
    lines = said.getvalue().splitlines()
    counts = json.loads((out / "asx_announcements_check.json").read_text()) if (out / "asx_announcements_check.json").exists() else {}
    return code, lines, counts, asked, out


def test_a_whole_run_that_meets_all_three_lines_says_go_and_leaves_the_lists(tmp_path):
    code, lines, counts, asked, out = _run(tmp_path, _world())
    assert code == 0 and lines[-1] == "ASX ANNOUNCEMENTS CHECK: GO", lines[-1]
    report = (out / "asx_announcements_check.md").read_text(encoding="ascii")
    assert report.splitlines()[-1] == lines[-1] and counts["last_line"] == lines[-1]
    assert report.count("**GO LINE 1 MET**") == report.count("**GO LINE 2 MET**") == report.count("**GO LINE 3 MET**") == 1
    assert "It scores no price and works out no return" in report and "these figures can start nothing" in report
    # the probe: 10 old names x 3 years, 5 of 2020 x 2, 5 of 2021 x 1; never a year before a name listed
    probe = [(c, y) for c, y in asked[:45]]
    assert len(set(probe)) == 45 and all(c in LISTED and y in C.ASX_ANN_CHECK_PROBE_YEARS and y >= LISTED[c] for c, y in probe)
    assert counts["probe"]["readable"] == 20 and counts["probe"]["met"] is True
    # whose headlines: sixty names (the fund and the thin share out), every year, each page once
    assert counts["names"] == {"listed": 62, "products": 1, "asked": 61, "priced": 61, "chosen": 60, "saved": "2026-12-28"}
    names = json.loads((out / "names.json").read_text())
    assert [x["code"] for x in names["names"]] == sorted(PROBE + MADE_UP) and names["floor_aud"] == 300_000.0
    # ... then the two years that must be empty, which count toward nothing
    assert tuple(asked[45:47]) == C.ASX_ANN_CHECK_PROBE_EMPTY and counts["probe"]["empty_ok"] is True
    assert len(asked) == len(set(asked)) == 60 * 8 + 10 + 2, "the probe's 2020 and 2025 pages are not asked twice"
    assert all(v["met"] and v["readable"] == 60 for v in counts["coverage"]["by_year"].values())
    assert counts["coverage"]["by_year"]["2019"]["no_rows"] == 10, "a company not listed yet: a readable list with no rows"
    # the events: 40 companies x 4 a year x 8 years, in every month of every year
    events = json.loads((out / "events.json").read_text())
    assert len(events["events"]) == counts["events"]["events"] == 40 * 4 * 8 and counts["events"]["months"] == 96
    assert set(events["events"][0]) == {"code", "date", "time", "headline"} and events["events"][0]["time"] == "08:45"
    assert events["words"]["one_of"] == list(C.ASX_ANN_CHECK_WORDS_A)
    with gzip.open(out / "price_sensitive_headlines.json.gz", "rt") as f:
        sens = json.load(f)["rows"]
    assert len(sens) == 40 * 8 * 5 + sum(len([y for y in set(C.ASX_ANN_CHECK_YEARS) | set(C.ASX_ANN_CHECK_PROBE_YEARS)
                                              if y >= LISTED[c]]) for c in PROBE)
    assert all(len(r) == 4 for r in sens)
    assert len(list((out / "raw").iterdir())) == 3
    assert counts["description_only"]["guidance"] == 1280 and counts["description_only"]["trading update"] == 0
    assert counts["reader"]["rows_unread"] == 0 and counts["reader"]["mark_seen_as"]["a picture"] > 0
    for text in (report, json.dumps(counts), json.dumps(events)):
        for word in ("return", "close", "gain", "% a trade"):
            assert word not in text.lower().replace("close x volume", "").replace("works out no return", "").replace(
                "no price, no return", ""), word


def test_too_few_events_on_lists_that_were_read_is_a_no_go(tmp_path):
    code, lines, counts, _asked, _out = _run(tmp_path, _world(events_a_year=1))
    assert code == 0 and lines[-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 3 missed)"
    assert counts["events"] == counts["events"] | {"events": 320, "months": 24, "met": False}
    assert any("**GO LINE 3 MISSED**: 320 events (600 needed) in 24 different calendar months (60 needed)" in ln for ln in lines)
    assert any(ln.startswith("::warning title=ASX announcements check::ASX ANNOUNCEMENTS CHECK: NO GO") for ln in lines)


def test_enough_events_in_too_few_months_is_a_no_go_too(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ASX_ANN_CHECK_MIN_MONTHS", 97)
    assert _run(tmp_path, _world())[1][-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 3 missed)"


def test_a_site_that_refuses_stops_at_the_probe_after_ten_requests(tmp_path):
    code, lines, counts, asked, out = _run(tmp_path, lambda c, y: aac.Fetched(aac.REFUSED, note="HTTP 403"))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (go line 1 missed")
    assert len(asked) == C.ASX_ANN_CHECK_REFUSALS_STOP, "no hammering"
    assert "names" not in counts and "coverage" not in counts and not (out / "events.json").exists()
    assert any("Go lines 2 and 3 were not asked" in ln for ln in lines)


def test_pages_the_reader_cannot_read_are_never_a_no_go(tmp_path):
    code, lines, counts, asked, out = _run(tmp_path, lambda c, y: aac.Fetched(aac.OK, BLOCKED))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 1 not judged")
    assert len(asked) == 10 and sorted(p.name[:6] for p in (out / "raw").iterdir()) == ["first_"] * 3 + ["unread"] * 3
    assert counts["probe"]["cause"] == aac.READER


def test_a_site_that_does_not_hold_the_old_years_is_a_no_go_at_the_probe(tmp_path):
    def bad(code, year):
        return aac.Fetched(aac.OK, page()) if year == 2016 and code in ("BHP", "CBA", "CSL") else None

    code, lines, counts, asked, _out = _run(tmp_path, _world(bad=bad))
    assert code == 0 and lines[-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 1 missed: 17 of 20 names readable, 18 needed)"
    assert len(asked) == 47 and counts["probe"]["lost"] == {"site": 3}
    # two such names: 18 of 20 is the line, and the run goes on
    two = _run(tmp_path / "two", _world(bad=lambda c, y: aac.Fetched(aac.OK, page()) if year_is(y, c) else None))
    assert two[1][-1] == "ASX ANNOUNCEMENTS CHECK: GO" and two[2]["probe"]["readable"] == 18


def test_a_probe_in_which_no_page_gave_a_row_is_the_readers_trouble_and_never_a_no_go(tmp_path):
    """Every page an empty list: that has shown nothing about the site, and a NO GO would drop the idea for good."""
    code, lines, counts, asked, _out = _run(tmp_path, lambda c, y: aac.Fetched(aac.OK, page()))
    assert code == 0 and lines[-1] == ("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 1 not judged: no page gave a single "
                                       "row, which shows nothing about the site; the raw pages are in the artifact)"), lines[-1]
    assert len(asked) == 47 and counts["probe"] == counts["probe"] | {"rows": 0, "readable": 0, "cause": aac.READER, "met": False}
    assert counts["probe"]["lost"] == {"site": 20} and "coverage" not in counts
    assert any("No page gave a single row" in ln for ln in lines) and not any(": NO GO" in ln for ln in lines)
    said = "<html><body><p>No announcements for this period.</p></body></html>"
    assert _run(tmp_path / "said", lambda c, y: aac.Fetched(aac.OK, said))[1][-1] == lines[-1]
    # one row anywhere and the site HAS shown something: 1 of 20 readable is a clear miss
    one = _run(tmp_path / "one", lambda c, y: aac.Fetched(aac.OK, plain(y) if c == "BHP" else page()))
    assert one[1][-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 1 missed: 1 of 20 names readable, 18 needed)", one[1][-1]
    law = " ".join((ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8").split())
    assert "A probe in which no page gave a single row has shown nothing about the site: COULD NOT CHECK." in law


def test_the_two_years_that_must_be_empty_are_fixed_before_either_name_listed():
    empty = C.ASX_ANN_CHECK_PROBE_EMPTY
    assert empty == (("PXA", 2016), ("JDO", 2016))
    assert all(year < LISTED[code] and year in C.ASX_ANN_CHECK_PROBE_YEARS and year not in C.ASX_ANN_CHECK_YEARS
               for code, year in empty), "a year the probe and the count never ask of that name"
    law = " ".join((ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8").replace("*", "").split())
    assert ("The probe also asks for two years that must be empty (PXA and JDO for 2016, before either listed). Both must "
            "read as an empty list.") in law and "They do not count toward the 18 of 20." in law
    assert "PXA and JDO for 2016" in " ".join(aac.__doc__.split())


@pytest.mark.parametrize("answer,status,rows", [
    (aac.Fetched(aac.OK, plain(2016)), "ok", 5),               # rows where there can be none
    (aac.Fetched(aac.OK, plain(2025)), "wrong year", 5),       # the address's year ignored
    (aac.Fetched(aac.OK, BLOCKED), "not a list", 0),           # an empty year looks like nothing the reader knows
    (aac.Fetched(aac.OK, "<html><body><p>Nothing to show.</p></body></html>"), "not a list", 0),
])
def test_a_year_that_must_be_empty_and_is_not_stops_the_run_at_the_probe(tmp_path, answer, status, rows):
    for which in C.ASX_ANN_CHECK_PROBE_EMPTY:                  # EITHER one is enough
        where = tmp_path / which[0]
        code, lines, counts, asked, out = _run(where, _world(bad=lambda c, y: answer if (c, y) == which else None))
        name = f"{which[0]} {which[1]}"
        assert code == 0 and lines[-1] == ("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (a year that must be empty did not read "
                                           f"as an empty list: {name}; the raw page is in the log and the artifact)"), lines[-1]
        probe = counts["probe"]
        assert len(asked) == 47 and "names" not in counts and "coverage" not in counts and not (out / "events.json").exists()
        assert (probe["readable"], probe["met"], probe["empty_ok"], probe["empty_cause"]) == (20, True, False, aac.READER)
        got = {(e["code"], e["year"]): e for e in probe["must_be_empty"]}
        assert (got[which]["status"], got[which]["empty"], got[which]["rows"]) == (status, False, rows)
        assert all(e["empty"] and e["status"] == "empty" for k, e in got.items() if k != which)
        # the report says what each read as, and the raw page is kept and shown in the log
        said = next(ln for ln in lines if ln.startswith("- Two years that must be empty"))
        assert f"{name} read as NOT an empty list: {status}" in said and said.count(" 2016 read as an empty list") == 1
        assert "Both must read as an empty list: the run stops at the probe." in said
        assert any("Go lines 2 and 3 were not asked" in ln for ln in lines)
        kept = out / "raw" / f"not_empty_1_{which[0]}_{which[1]}.html"
        assert kept.read_text(encoding="utf-8") == answer.text
        assert any(ln.startswith(f"@@RAW BEGIN not_empty {name} ") for ln in lines)


def test_both_years_that_must_be_empty_are_shown_in_the_log_when_both_are_not(tmp_path):
    empty = set(C.ASX_ANN_CHECK_PROBE_EMPTY)
    _code, lines, _counts, _asked, out = _run(tmp_path, _world(bad=lambda c, y: aac.Fetched(aac.OK, plain(y)) if (c, y) in empty else None))
    assert lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (a year that must be empty did not read as an empty "
                                "list: PXA 2016, JDO 2016;"), lines[-1]
    assert sum(ln.startswith("@@RAW BEGIN not_empty ") for ln in lines) == 2
    assert sorted(p.name for p in (out / "raw").iterdir() if p.name.startswith("not_")) == [
        "not_empty_1_PXA_2016.html", "not_empty_2_JDO_2016.html"]


def test_the_years_that_must_be_empty_do_not_count_toward_the_eighteen_and_outrank_a_no_go(tmp_path):
    # read as empty, they add nothing: 20 of 20, and their rows are not in the mark's share
    _code, lines, counts, _asked, out = _run(tmp_path / "go", _world())
    assert lines[-1] == "ASX ANNOUNCEMENTS CHECK: GO" and counts["probe"]["names"] == 20 and counts["probe"]["rows"] == 45 * 5
    said = next(ln for ln in lines if ln.startswith("- Two years that must be empty"))
    assert "PXA 2016 read as an empty list" in said and "JDO 2016 read as an empty list" in said and "stops" not in said
    assert not any(p.name.startswith("not_empty") for p in (out / "raw").iterdir())
    # a page that was not had is the fetch's trouble, not the reader's
    lost = _run(tmp_path / "lost", _world(bad=lambda c, y: aac.Fetched(aac.FAILED, note="HTTP 500 after 3 tries")
                                          if (c, y) == ("JDO", 2016) else None))
    assert lost[1][-1] == "ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (the probe's years that must be empty were not had: JDO 2016)"
    assert lost[2]["probe"]["empty_cause"] == aac.FETCH and "coverage" not in lost[2]
    # 17 of 20 would be a NO GO, which drops the idea for good: a reader that cannot tell an empty year judges nothing
    def bad(code, year):
        if (code, year) == ("PXA", 2016):
            return aac.Fetched(aac.OK, plain(2016))
        return aac.Fetched(aac.OK, page()) if year == 2016 and code in ("BHP", "CBA", "CSL") else None
    got = _run(tmp_path / "both", _world(bad=bad))
    assert got[2]["probe"]["readable"] == 17 and got[1][-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (a year that must be empty")


def year_is(year, code) -> bool:
    return year == 2016 and code in ("BHP", "CBA")


def test_a_mark_that_no_row_or_every_row_carries_is_not_believed(tmp_path):
    def never(code, year):
        return aac.Fetched(aac.OK, page(row(D(year, 3, 3), "Half Year Accounts"), row(D(year, 6, 3), "Appendix 3Y")))

    def always(code, year):
        return aac.Fetched(aac.OK, page(row(D(year, 3, 3), "Half Year Accounts", True), row(D(year, 6, 3), "Appendix 3Y", True)))

    for answers in (never, always):
        _code, lines, counts, asked, _out = _run(tmp_path / answers.__name__, answers)
        assert lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 1 not judged"), lines[-1]
        assert len(asked) == 47 and counts["probe"]["readable"] == 20 and counts["probe"]["mark_ok"] is False
        assert any("the mark is not being read" in ln for ln in lines)
    low, high = C.ASX_ANN_CHECK_MARK_SHARE
    assert 0 < low < 0.2 < high < 1


def test_lists_the_asx_did_not_give_miss_line_two_as_could_not_fetch(tmp_path):
    lost = set(MADE_UP[::8])                       # 5 of 60 names: 91.7% readable in 2019, never ten in a row

    def bad(code, year):
        return aac.Fetched(aac.FAILED, note="TimeoutError after 3 tries") if year == 2019 and code in lost else None

    code, lines, counts, _asked, out = _run(tmp_path, _world(bad=bad))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (go line 2 missed")
    assert counts["coverage"]["by_year"]["2019"] == {"names": 60, "with_rows": 45, "no_rows": 10, "readable": 55,
                                                     "not_readable": {"failed": 5}, "met": False}
    assert counts["coverage"]["by_year"]["2020"]["met"] is True and (out / "events.json").exists()
    # three of sixty is 95%: the line is met
    three = _run(tmp_path / "three", _world(bad=lambda c, y: aac.Fetched(aac.FAILED) if y == 2019 and c in MADE_UP[:9:4] else None))
    assert three[1][-1] == "ASX ANNOUNCEMENTS CHECK: GO" and three[2]["coverage"]["by_year"]["2019"]["readable"] == 57


def test_lists_the_reader_could_not_read_miss_line_two_as_could_not_check(tmp_path):
    lost = set(MADE_UP[::8])
    code, lines, _counts, _asked, _out = _run(tmp_path, _world(
        bad=lambda c, y: aac.Fetched(aac.OK, BLOCKED) if y == 2019 and c in lost else None))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 2 not judged")


def test_lists_of_the_wrong_year_are_the_readers_trouble_and_never_a_no_go(tmp_path):
    """The `year` in the address has never been tried. A site that ignores it would otherwise drop the idea for good."""
    assert aac.CAUSE[aac.WRONG_YEAR] == aac.READER
    lost = set(MADE_UP[::8])
    code, lines, counts, _asked, _out = _run(tmp_path, _world(
        bad=lambda c, y: aac.Fetched(aac.OK, plain(2026)) if y == 2019 and c in lost else None))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 2 not judged")
    assert counts["coverage"]["by_year"]["2019"]["not_readable"] == {"wrong year": 5}
    # every page the same year whatever was asked: stopped at the probe, COULD NOT CHECK, the pages kept
    code, lines, counts, asked, out = _run(tmp_path / "probe", lambda c, y: aac.Fetched(aac.OK, plain(2026)))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 1 not judged"), lines[-1]
    assert len(asked) == 47 and counts["probe"]["readable"] == 0 and counts["probe"]["lost"] == {"reader": 20}
    assert any(p.name.startswith("first_") for p in (out / "raw").iterdir())


NEXT = '<a href="?page=2">Next</a>'


def test_a_missed_line_three_is_a_no_go_only_when_the_miss_is_clear(tmp_path):
    """A NO GO drops the idea for good. A count the reader knows is cut short, or one the lists that were not
    had could have filled, is not one."""
    thin = _world(events_a_year=1)                 # 320 events in 24 months: line 3 missed by 280 events, 36 months

    def with_next(code, year):                     # one counted name's list links to a further page
        got = thin(code, year)
        return aac.Fetched(aac.OK, got.text + NEXT) if (code, year) == (MADE_UP[3], 2022) else got

    code, lines, counts, _asked, _out = _run(tmp_path / "next", with_next)
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 3 not judged: 1 of"), lines[-1]
    assert "further page" in lines[-1] and counts["events"]["could_hold"]["cut_short"] == 1
    assert counts["reader"]["pages_with_a_further_page"] == 1
    # a further page on a PROBE-only page (2016 is not a counted year) cuts no counted list short
    def probe_next(code, year):
        got = thin(code, year)
        return aac.Fetched(aac.OK, got.text + NEXT) if year == 2016 else got
    assert _run(tmp_path / "probe", probe_next)[1][-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 3 missed)"
    # with every line met a further page changes nothing: the count can only be low
    full = _world()
    assert _run(tmp_path / "go", lambda c, y: aac.Fetched(aac.OK, full(c, y).text + NEXT))[1][-1] == "ASX ANNOUNCEMENTS CHECK: GO"

    # lists the ASX did not give, inside line 2's 5%: each could hold seven events (one a company in 60 days)
    a_year = math.ceil(366 / C.ASX_ANN_CHECK_QUIET_DAYS)
    assert a_year == 7

    def lost(codes, answer):
        gone = {(c, y) for y in C.ASX_ANN_CHECK_YEARS for c in codes}
        return lambda c, y: answer if (c, y) in gone else None

    # 2 names x 8 years lost: 304 events, short 296; 16 lists x 7 = 112 could not fill it: a clear miss
    code, lines, counts, _asked, _out = _run(tmp_path / "few", _world(1, lost(MADE_UP[5:30:20], aac.Fetched(aac.FAILED))))
    assert lines[-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 3 missed)", lines[-1]
    assert counts["events"]["events"] == 304
    assert counts["events"]["could_hold"] | {"cut_short": 0} == {"fetch": 112, "reader": 0, "cut_short": 0,
                                                                  "lists_missing": 16, "rows_unread": 0}
    # short by 40 events with 16 lists lost: they could hold them, so the fetch's trouble ...
    old = config.ASX_ANN_CHECK_MIN_EVENTS, config.ASX_ANN_CHECK_MIN_MONTHS
    try:
        config.ASX_ANN_CHECK_MIN_EVENTS, config.ASX_ANN_CHECK_MIN_MONTHS = 304 + 40, 24
        got = _run(tmp_path / "fetch", _world(1, lost(MADE_UP[5:30:20], aac.Fetched(aac.FAILED))))
        assert got[1][-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (go line 3 not judged: the 16 lists"), got[1][-1]
        # ... or the reader's, when they were pages it could not read
        got = _run(tmp_path / "reader", _world(1, lost(MADE_UP[5:30:20], aac.Fetched(aac.OK, "<html><p>hello</p></html>"))))
        assert got[1][-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (go line 3 not judged: the lists and rows"), got[1][-1]
        # one more than they could hold: a clear miss again
        config.ASX_ANN_CHECK_MIN_EVENTS = 304 + 16 * a_year + 1
        got = _run(tmp_path / "over", _world(1, lost(MADE_UP[5:30:20], aac.Fetched(aac.FAILED))))
        assert got[1][-1] == "ASX ANNOUNCEMENTS CHECK: NO GO (go line 3 missed)", got[1][-1]
    finally:
        config.ASX_ANN_CHECK_MIN_EVENTS, config.ASX_ANN_CHECK_MIN_MONTHS = old
    doc = " ".join(aac.__doc__.split())
    assert "A NO GO DROPS THE IDEA FOR GOOD, so it is said only on a clear miss" in doc


def test_the_probe_says_the_pace_it_measured(tmp_path):
    _code, lines, counts, _asked, _out = _run(tmp_path, _world())
    assert counts["probe"]["requests"] == 47 and "seconds_a_request" in counts["probe"]
    assert any(ln.startswith("- The pace: 47 pages in ") for ln in lines)


def test_a_stop_in_the_middle_of_the_count_keeps_what_was_read_and_says_could_not_fetch(tmp_path):
    seen = []

    def bad(code, year):
        seen.append(code)
        return aac.Fetched(aac.REFUSED, note="HTTP 429") if len(seen) > 200 else None

    code, lines, counts, asked, out = _run(tmp_path, _world(bad=bad))
    assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (go line 2 missed")
    assert "10 answers in a row were no list" in lines[-1] and len(asked) == 210
    with gzip.open(out / "price_sensitive_headlines.json.gz", "rt") as f:
        assert len(json.load(f)["rows"]) > 100
    assert counts["reader"]["requests_asked"] == 210


def test_names_that_cannot_be_chosen_are_could_not_check(tmp_path):
    def broken(tickers):
        raise RuntimeError("no prices today")

    for turnover, said in ((broken, "no prices for the turnover"), (lambda t: {}, "0 of 61 names priced"),
                           (lambda t: {x: 2_000_000.0 for x in t[:40]}, "40 of 61 names priced")):
        code, lines, counts, asked, _out = _run(tmp_path / said[:4].strip(), _world(), turnover=turnover)
        assert code == 0 and lines[-1].startswith("ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (the names could not be chosen")
        assert said in lines[-1] and len(asked) == 47 and "coverage" not in counts
    assert C.ASX_ANN_CHECK_MIN_PRICED_SHARE == 0.75


def test_a_crash_is_a_red_run_that_keeps_what_was_read(tmp_path):
    def bad(code, year):
        if code == "Z05":
            raise RuntimeError("boom")
        return None

    code, lines, _counts, _asked, out = _run(tmp_path, _world(bad=bad))
    assert code == 1 and any("Traceback" in ln for ln in lines) and lines[-1].startswith("::error title=ASX announcements check::")
    assert not any(ln.startswith("ASX ANNOUNCEMENTS CHECK:") for ln in lines)
    with gzip.open(out / "price_sensitive_headlines.json.gz", "rt") as f:
        kept = json.load(f)
    assert kept["whole"] is False and len(kept["rows"]) > 50
    assert "## 1. The probe" in (out / "asx_announcements_check.md").read_text()


def test_every_line_printed_is_plain_ascii(tmp_path):
    def bad(code, year):
        if code == "Z00" and year == 2025:
            return aac.Fetched(aac.OK, page(row(D(2025, 3, 3), "Caf\u00e9 \u2013 earnings guidance upgraded \u2122", True)))
        return None

    _code, lines, _counts, _asked, out = _run(tmp_path, _world(bad=bad))
    assert all(ln.isascii() for ln in lines) and (out / "asx_announcements_check.md").read_bytes().isascii()
    assert (out / "events.json").read_bytes().isascii()
    assert any("Caf\u00e9" in e["headline"] for e in json.loads((out / "events.json").read_text())["events"])


# ── the workflow ─────────────────────────────────────────────────────────────

def _runs() -> list[str]:
    return [s["run"] for s in JOB["steps"] if "run" in s]


def _step(name: str) -> dict:
    return next(s for s in JOB["steps"] if s.get("name") == name)


def test_it_reads_only_and_commits_nothing():
    assert DOC["permissions"] == {"contents": "read"} and set(DOC["jobs"]) == {"check"} and "permissions" not in JOB
    code = "\n".join(line for line in WF.splitlines() if not line.lstrip().startswith("#"))
    for banned in ("git add", "git commit", "git push", "contents: write", "assert_staged", "push_paths", "secrets.", "${{ env"):
        assert banned not in code, banned
    assert DOC["concurrency"] == {"group": "asx-announcements-check", "cancel-in-progress": False}, \
        "one run at a time, whatever the branch: never two readers on the ASX at once"
    assert "strategy" not in JOB, "no pieces side by side: one request at a time"
    assert JOB["timeout-minutes"] == 330, "a GitHub job may run 360"
    guard = JOB["steps"][-1]
    assert guard["name"] == "Nothing under public/data moved" and guard["if"] == "always()"
    assert "git status --porcelain -- public/data" in guard["run"] and "exit 1" in guard["run"]


def test_it_has_no_clock_so_the_watchdog_does_not_watch_it():
    assert "schedule" not in ON and "workflow_run" not in ON
    assert "asx_announcements" not in str(config.WATCHDOG_RUNS)
    assert "no WATCHDOG_RUNS entry" in re.sub(r"\n# ", " ", WF.split("\nname:")[0])


def test_it_starts_by_hand_or_by_its_own_kick_file_on_main():
    assert set(ON) == {"push", "workflow_dispatch"} and ON["push"] == {"branches": ["main"], "paths": [KICK]}
    assert not ON["workflow_dispatch"], "nothing on the button can move a go line"
    for wf in FOLDER.glob("*.yml"):
        if wf.name != "asx_announcements_check.yml":
            assert KICK not in wf.read_text(encoding="utf-8"), f"{wf.name} would fire with it"
    assert (ROOT / KICK).read_text(encoding="utf-8").strip()


def test_the_job_installs_the_production_file_and_runs_the_script_once_with_flags_it_takes():
    used = [s["uses"] for s in JOB["steps"] if "uses" in s]
    assert used == ["actions/checkout@v5", "actions/setup-python@v6", "actions/upload-artifact@v6"]
    assert JOB["steps"][1]["with"] == {"python-version": "3.12", "cache": "pip"}
    assert _step("Install dependencies")["run"] == "pip install -r requirements.txt"
    assert "scripts/asx_announcements_check.py" not in bare_python_scripts(), "it installs, so it is not a bare job"
    folded = re.sub(r"\\\n\s*", " ", "\n".join(_runs()))
    found = re.findall(r"python3 scripts/asx_announcements_check\.py ([^\n]*?) 2>&1 \| tee ", folded)
    assert len(found) == 1, "the script runs once, through tee"
    assert aac.parser().parse_args(shlex.split(found[0])).out == "$OUT"
    assert aac.parser().parse_args(["--out", "o"]).universe == str(ROOT / "data" / "universe_cache" / "asx.json")
    for run in _runs():
        assert "${{" not in run and "set -x" not in run
        assert subprocess.run(["bash", "-n"], input=run, text=True, capture_output=True).returncode == 0
        assert "| tee" not in run or "set -o pipefail" in run, "a tee'd crash must stay a crash"
        assert "public/data/" not in run


def test_the_report_goes_to_the_summary_the_log_and_a_ninety_day_artifact():
    summary, upload = _step("Step summary"), _step("Upload the report, the lists and the raw pages")
    assert summary["if"] == upload["if"] == "always()"
    assert 'cat "$REPORT" >> "$GITHUB_STEP_SUMMARY"' in summary["run"] and "/asx_announcements_check.md" in summary["run"]
    assert upload["with"] == {"name": "asx-announcements-check-${{ github.run_id }}",
                              "path": "${{ runner.temp }}/asx-announcements-check/",
                              "retention-days": 90, "if-no-files-found": "warn", "overwrite": True}
    run = _step("Ask, count, report")["run"]
    assert 'OUT="$RUNNER_TEMP/asx-announcements-check"' in run and '--out "$OUT"' in run
    assert '| tee "$OUT/asx_announcements_check.log"' in run, "the log sits beside the report, in the artifact"


def test_the_step_is_green_on_every_answer_and_red_on_a_crash(tmp_path):
    """The step's own shell the way GitHub runs it (bash -e), with a python that answers or crashes."""
    step = _step("Ask, count, report")["run"]

    def run(body: str):
        (tmp_path / "python3").write_text("#!/bin/sh\n" + body)
        (tmp_path / "python3").chmod(0o755)
        return subprocess.run(["bash", "-e", "-c", step], cwd=tmp_path, capture_output=True, text=True,
                              env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path)})

    for last in LINES:
        ok = run(f'echo "$@"\necho "{last.rstrip(" (")}"\nexit 0\n')
        assert ok.returncode == 0 and "--out" in ok.stdout
        log = (tmp_path / "asx-announcements-check" / "asx_announcements_check.log").read_text().splitlines()
        assert log[-1].startswith("ASX ANNOUNCEMENTS CHECK:")
    crash = run("echo Traceback\nexit 1\n")
    assert crash.returncode == 1 and "Traceback" in crash.stdout


def test_the_summary_step_says_so_when_no_report_was_written(tmp_path):
    step = _step("Step summary")["run"]
    env = {"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    assert subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True).returncode == 0
    assert "no report was written" in (tmp_path / "summary").read_text()
    report = tmp_path / "asx-announcements-check" / "asx_announcements_check.md"
    report.parent.mkdir(parents=True)
    report.write_text("# ASX announcements check\nASX ANNOUNCEMENTS CHECK: GO\n")
    assert subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True).returncode == 0
    assert (tmp_path / "summary").read_text().endswith("# ASX announcements check\nASX ANNOUNCEMENTS CHECK: GO\n")


def test_the_header_and_the_script_name_the_same_four_last_lines():
    head = re.sub(r"\n#\s*", " ", WF.split("\nname:")[0])
    doc = " ".join(aac.__doc__.split())
    for last in LINES:
        assert last in head and last in doc, last
    for want in ("IT SCORES NO PRICE AND WORKS OUT NO RETURN", "it changes nothing", "www.asx.com.au only",
                 "Only a crash of the script is a red run", "No announcement is opened",
                 "Nothing goes through anybody else's servers", "merging it starts the run"):
        assert want in head, want
    assert aac.LAST == "ASX ANNOUNCEMENTS CHECK"
    for other in ("lens_trial", "insider", "SEC_USER_AGENT", "sec_data_check"):
        assert other not in WF, other


def test_the_manuals_count_this_workflow():
    count = len(list(FOLDER.glob("*.yml")))
    for name in ("CLAUDE.md", "OPERATIONS.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert re.search(rf"Workflows \((?:all )?{count}\)", text), f"{name}: the heading's count is not {count}"
    assert f"{count} workflows" in (ROOT / "README.md").read_text(encoding="utf-8")
    ops = next(ln for ln in (ROOT / "OPERATIONS.md").read_text(encoding="utf-8").splitlines()
               if ln.startswith("| `asx_announcements_check.yml` |"))
    for want in (KICK, "starts the first run", "ONE at a time", f"{C.ASX_ANN_CHECK_MAX_RUN_MIN} minutes",
                 str(JOB["timeout-minutes"]), "no returns", "`ASX ANNOUNCEMENTS CHECK: GO`", "`NO GO (...)`",
                 "`COULD NOT FETCH (...)`", "`COULD NOT CHECK (...)`"):
        assert want in ops, want


def test_a_headline_is_not_a_pager_but_a_sentence_with_a_date_does_not_hide_one():
    rows = ('<tr><td>03/03/2025 10:32 AM</td><td></td><td><a href="x.pdf">More gold at Big Hill</a></td></tr>'
            '<tr><td>04/03/2025<br><span>9:01 am</span></td><td></td><td><a href="y.pdf">Next steps</a></td></tr>')
    wrap = lambda inner: "<html><head></head><body>" + inner + "</body></html>"
    assert aac.read_page(wrap("<table>" + rows + "</table>"), 2025).more is False
    outer = ('<table><tr><td>Announcements released between 01/01/2025 and 31/12/2025 <table>' + rows +
             '</table><a href="p2">Next</a></td></tr></table>')
    assert aac.read_page(wrap(outer), 2025).more is True
    foot = "<table>" + rows + '<tr><td colspan="3">Showing to 03/03/2025 <a href="p2">Older</a></td></tr></table>'
    assert aac.read_page(wrap(foot), 2025).more is True
    for text, want in (("03/03/2025", True), ("03/03/2025 10:32 AM", True), ("As at 24/12/2025", False), ("Next", False)):
        assert aac.is_date_cell(text) is want, text
