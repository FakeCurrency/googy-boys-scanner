"""Can the ASX's lists of announcement headlines be had, and are there enough? A count.
(29 Dec 2026, the owner's "Yes to all"; the wide search's B)

    python3 scripts/asx_announcements_check.py --out DIR

The one idea left that reads something the price searches never saw: buy an ASX
share the day after a price-sensitive announcement whose headline says guidance or
a profit forecast was raised. Before any of that: whether the headlines can be had
at all, and whether there are enough. The words of an event and the three go lines
were written and pushed before a single headline was read
(docs/DECISIONS_2026-10-14.md, "B. ASX company announcements: a count first, with
no price in it"). The numbers are config.ASX_ANN_CHECK_*.

IT SCORES NO PRICE AND WORKS OUT NO RETURN. One thing is read off prices: which
names trade A$300,000 a day (the 20-session average of close x volume), in
`turnover_of`, and nothing else in this file touches a price. No trade rule,
grade, gate, page or book row reads anything it writes.

  1. THE PROBE. Twenty names fixed in config beforehand (ten listed before 2015,
     ten since 2020), for 2016, 2020 and 2025. GO LINE 1: at least 18 of the 20
     give a readable list (date, time, the price-sensitive mark, headline) for
     every year asked since they listed. Missed: the run stops there. A probe in
     which NO page gave a single row has shown nothing about the site: that is
     the reader's trouble (COULD NOT CHECK), never a NO GO. With the twenty it
     asks for two years that MUST be empty (config.ASX_ANN_CHECK_PROBE_EMPTY:
     PXA and JDO for 2016, before either listed). Both must read as an empty
     list; if either does not, the reader does not know what an empty year looks
     like and the run stops at the probe, COULD NOT CHECK, the page kept and
     shown in the log. They do not count toward the 18 of 20.
  2. WHOSE HEADLINES. Today's ASX names (data/universe_cache/asx.json) whose
     20-session average turnover is A$300,000 or more, funds and trusts left out
     by the bot's name rules as the Best buys lens carries them
     (scanner/best_buys/products.py is_product: it needs no broker import).
  3. THE COUNT. Each name, each year from 2019 to 2026. GO LINE 2: in each year a
     readable list for at least 95% of the names (a list with no rows is
     readable). GO LINE 3: at least 600 events from 1 Jan 2019 to the day of the
     run, in at least 60 different calendar months.

THE PAGE HAS NOT BEEN SEEN. The ASX refuses the machine this was written on, so
the reader was written from a description of the page (a table: date and time, a
price-sensitive mark, the headline with a link) and is tolerant on purpose. It
never guesses: a row it cannot read is counted as unread, a page with no table it
knows is "not a list", and the mark is only believed while the share of rows
carrying it sits inside config.ASX_ANN_CHECK_MARK_SHARE. The first pages fetched,
and the first that could not be read, are saved whole beside the report, so
whoever must mend the reader can do it from the artifact. A list the reader could
not read is never a NO GO: the last line then says COULD NOT CHECK. That holds for
the address too: the `year` in it has never been tried, so a page whose rows are
all another year's is the reader's trouble (COULD NOT CHECK), not the site's.

A NO GO DROPS THE IDEA FOR GOOD, so it is said only on a clear miss. Go line 3
missed is a NO GO only when the count is whole and the miss stands whatever the
lists that were not had could hold (`could_hold`: at most seven events a company a
year, by the 60-day rule, and one for each row the reader could not read). A page
that links to a further page is a list KNOWN to be cut short (the further pages are
not followed: their address has not been seen either): with one among the counted
names a missed line 3 is COULD NOT CHECK. A link to a further page is any link
whose words, arrows and spaces apart, start with next, more or older, or that is
marked rel="next" (`says_next`); a link in a dated row of a list is a headline
("More gold at ...") and is never one. Otherwise a miss within reach of the
missing lists is COULD NOT FETCH or COULD NOT CHECK, by whose lists they were.

THE LAST LINE is exactly one of
    ASX ANNOUNCEMENTS CHECK: GO                    all three go lines met
    ASX ANNOUNCEMENTS CHECK: NO GO (...)           a go line was clearly missed on lists that were read
    ASX ANNOUNCEMENTS CHECK: COULD NOT FETCH (...) the ASX refused, or did not answer
    ASX ANNOUNCEMENTS CHECK: COULD NOT CHECK (...) pages came that the reader could not read, or the
                                                   names could not be chosen
and the exit code is 0 for all four. Only a crash is a red run.

FAIR ACCESS. One request at a time, at least config.ASX_ANN_CHECK_GAP_S after the
last answer ended, to www.asx.com.au and nowhere else (a redirect to another host
is refused; nothing goes through anybody else's servers). The headers are the
browser-shaped ones the scanner already uses for the ASX's company list. A page is
tried again only after an HTTP 5xx or a timeout, twice at most; an answer that
began and was cut off part-way counts as a timeout. Anything else (a refused
connection, a name that does not resolve, a TLS error, a reset, an HTTP 4xx) fails
that page at once. An HTTP 403 or 429 is never tried again, and after config.ASX_ANN_CHECK_REFUSALS_STOP answers in a
row that are refusals or no list at all the whole run stops asking. No
announcement is ever opened: only the lists of headlines.

Stdlib only until the names are chosen: that one step asks scanner.data for a few
weeks of daily bars, so the job installs requirements.txt. ASCII only.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import html.parser
import http.client
import json
import math
import pathlib
import re
import socket
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Callable, Iterable, NamedTuple
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:            # runnable as `python3 scripts/asx_announcements_check.py`
    sys.path.insert(0, str(ROOT))
from scanner import config  # noqa: E402  (stdlib-only constants)
from scanner.best_buys.products import is_product  # noqa: E402  (stdlib-only: a name and a sector label)
from scanner.universe import _ASX_HEADERS  # noqa: E402  (stdlib-only: the browser-shaped headers)

LAST = "ASX ANNOUNCEMENTS CHECK"
TITLE = "ASX announcements check"        # the annotations' title
UNIVERSE = ROOT / "data" / "universe_cache" / "asx.json"

# what one asked page turned out to be
OK, EMPTY = "ok", "empty"                                # a readable list; a readable list with no rows
UNREAD, NOT_A_LIST = "unread", "not a list"              # the reader's trouble: rows it could not read; no table it knows
WRONG_YEAR = "wrong year"                                # the rows are another year's: the address's `year` has
                                                         # never been tried, so that is the READER's trouble
REFUSED, FAILED, NOT_ASKED = "refused", "failed", "not asked"     # the fetch's
READER, FETCH, SITE = "reader", "fetch", "site"          # whose trouble a page that is not readable is
CAUSE = {UNREAD: READER, NOT_A_LIST: READER, WRONG_YEAR: READER, REFUSED: FETCH, FAILED: FETCH, NOT_ASKED: FETCH}


def ascii_only(text: str) -> str:
    """Plain ASCII, one line: a headline can hold anything."""
    text = "".join(ch if ch >= " " else " " for ch in str(text))
    return text.encode("ascii", "replace").decode("ascii")


class Run:
    """Where every word goes. `say` is the report (the log now, the file at the
    end); `log` is progress, for the log only."""

    def __init__(self, out=None):
        self.out = out or sys.stdout
        self.report: list[str] = []
        self.counts: dict = {}
        self.rescue: Callable[[], None] | None = None

    def log(self, line="") -> None:
        print(ascii_only(line), file=self.out, flush=True)

    def say(self, line="") -> None:
        line = ascii_only(line)
        self.report.append(line)
        print(line, file=self.out, flush=True)

    def table(self, head: list[str], rows: Iterable[Iterable]) -> None:
        cell = lambda v: str(v).replace("|", "/")
        self.say("| " + " | ".join(head) + " |")
        self.say("|" + "|".join("---" for _ in head) + "|")
        for row in rows:
            self.say("| " + " | ".join(cell(v) for v in row) + " |")


def n(x) -> str:
    return f"{x:,}"


def pct(part, whole) -> str:
    return "n/a" if not whole else f"{100 * part / whole:.1f}%"


# --------------------------------------------------------------------------
# reading a page (written from a description: see the docstring)
# --------------------------------------------------------------------------

_VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "source", "area", "base", "col", "embed", "param", "track"}
_SKIP = {"script", "style", "noscript", "template"}
_SPACE = re.compile(r"[\s\u00a0\u200b]+")
_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DATE_SHAPES = (
    (re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)"), "dmy"),              # 24/12/2025, the Australian way
    (re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{1,2})[\s-]+([A-Za-z]{3,9})\.?,?[\s-]+(\d{4})(?!\d)"), "dMy"),
)
_TIME_12 = re.compile(r"(?<!\d)(\d{1,2})[:.](\d{2})(?::\d{2})?\s*([AaPp])\.?\s*[Mm]\b")
_TIME_24 = re.compile(r"(?<![\d:.])(\d{1,2}):(\d{2})(?::\d{2})?(?![\d:])")
_ARROWS = " \t\r\n\u00a0\u00ab\u00bb\u2039\u203a\u2190\u2192\u21d0\u21d2<>|[]()-"    # what a pager puts round its word
_FORWARD = set(">\u00bb\u203a\u2192\u21d2")                           # a link of nothing but these points on
_NEXT_WORD = re.compile(r"(?:next|more|older)(?![a-z])")
_TAIL = re.compile(r"\s*(?:\(?\b\d+\s+pages?\b\)?|\(?\b\d[\d.,]*\s*[KMG]B\b\)?|\bPDF\b)\s*$", re.I)


def tidy(text) -> str:
    return _SPACE.sub(" ", str(text or "")).strip()


def says_next(words: str, rel: str = "") -> bool:
    """Does a link say there is a further page? Its words, arrows and spaces
    stripped and capitals ignored, start with next, more or older (as a whole
    word: "Next", "next page >>", "More announcements", "<< Older"), or it is
    marked rel="next". A link that is nothing but forward arrows (">>") counts
    too. Nothing is guessed from an address."""
    if "next" in str(rel or "").lower().split():
        return True
    said = tidy(words).lower()
    bare = said.strip(_ARROWS)
    if _NEXT_WORD.match(bare):
        return True
    arrows = said.replace(" ", "")
    return bool(arrows) and not bare and set(arrows) <= _FORWARD


class _Cell:
    __slots__ = ("head", "cls", "parts", "pictures", "kids", "links")

    def __init__(self, head: bool, cls: str):
        self.head, self.cls = head, cls
        self.parts: list[str] = []
        self.pictures: list[str] = []          # what each <img> says of itself
        self.kids = 0                          # elements inside the cell, pictures and line breaks apart
        self.links: list[dict] = []

    @property
    def text(self) -> str:
        return tidy(" ".join(self.parts))


class _Tables(html.parser.HTMLParser):
    """Every table on the page as rows of cells, and nothing decided: each cell's
    words, its pictures, its links. A missing </td> or </tr> is closed by the
    next cell or row, as a browser does."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[_Cell]]] = []
        self._open: list[dict] = []            # the tables being read, the innermost last
        self._skip = 0
        self.words: list[str] = []             # the page's words outside every table
        self.next_link = False                 # a link that says there is a further page
        self._loose: list[str] | None = None   # the words of a link outside every table

    # -- helpers
    def _cur(self):
        return self._open[-1] if self._open else None

    def _says_next(self, words: list[str], rel: str = "") -> None:
        if says_next(" ".join(words), rel):
            self.next_link = True

    def _end_link(self, t) -> None:
        link = t.get("link")
        if link is not None:
            t["link"] = None               # judged when its row ends: a link in a dated row is a headline

    def _end_cell(self, t) -> None:
        self._end_link(t)
        if t.get("cell") is not None:
            t["row"].append(t["cell"])
            t["cell"] = None

    def _end_row(self, t) -> None:
        self._end_cell(t)
        if t.get("row") is not None:
            if t["row"]:
                t["rows"].append(t["row"])
                # A pager can sit in a row of the table. A row with a date in it is a row of the list,
                # and its link is a headline ("More gold at ...", "Next steps"): never a pager.
                # Only a cell that is a date and nothing else (a time aside) makes it one: a
                # sentence with a date in it ("Showing to 03/03/2025") does not.
                if not any(is_date_cell(c.text) for c in t["row"]):
                    for cell in t["row"]:
                        for link in cell.links:
                            self._says_next(link["all"], link["rel"])
            t["row"] = None

    # -- the parser's own
    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in _SKIP:
            self._skip += 1
            return
        if tag == "table":
            self._open.append({"rows": [], "row": None, "cell": None, "link": None})
            return
        if tag == "link" and says_next("", a.get("rel", "")):      # <link rel="next">: marked as the next page
            self.next_link = True
        t = self._cur()
        if t is None:
            if tag == "a":
                self._loose = []
                self._says_next([], a.get("rel", ""))
            return
        if tag == "tr":
            self._end_row(t)
            t["row"] = []
        elif tag in ("td", "th"):
            if t["row"] is None:
                t["row"] = []
            self._end_cell(t)
            t["cell"] = _Cell(tag == "th", a.get("class", ""))
        elif t["cell"] is not None:
            cell = t["cell"]
            if tag == "img":
                cell.pictures.append(" ".join(a.get(k, "") for k in ("alt", "title", "class", "src")))
            elif tag == "br":
                cell.parts.append(" ")
                if t["link"] is not None:
                    t["link"]["all"].append(" ")
                    t["link"]["own"].append(" ")
            elif tag == "a":
                self._end_link(t)
                t["link"] = {"href": a.get("href", ""), "rel": a.get("rel", ""), "own": [], "all": [], "depth": 0}
                cell.links.append(t["link"])
            else:
                if tag not in _VOID:
                    cell.kids += 1
                    if t["link"] is not None:
                        t["link"]["depth"] += 1

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
            return
        t = self._cur()
        if t is None:
            if tag == "a" and self._loose is not None:
                self._says_next(self._loose)
                self._loose = None
            return
        if tag == "table":
            self._end_row(t)
            self.tables.append(self._open.pop()["rows"])
        elif tag == "tr":
            self._end_row(t)
        elif tag in ("td", "th"):
            self._end_cell(t)
        elif tag == "a":
            self._end_link(t)
        elif t["link"] is not None and tag not in _VOID and t["link"]["depth"] > 0:
            t["link"]["depth"] -= 1

    def handle_data(self, data):
        if self._skip:
            return
        t = self._cur()
        if t is None or t["cell"] is None:
            if t is None:
                self.words.append(data)
                if self._loose is not None:
                    self._loose.append(data)
            return
        t["cell"].parts.append(data)
        link = t["link"]
        if link is not None:
            link["all"].append(data)
            if link["depth"] == 0:
                link["own"].append(data)

    def close(self):
        super().close()
        while self._open:                      # a table that was never closed
            t = self._open.pop()
            self._end_row(t)
            self.tables.append(t["rows"])


def read_date(text: str) -> tuple[dt.date | None, str]:
    """(the date in a cell, the cell's words without it)."""
    for shape, kind in _DATE_SHAPES:
        m = shape.search(text)
        if not m:
            continue
        try:
            if kind == "dmy":
                day = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            elif kind == "ymd":
                day = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            else:
                month = _MONTHS.get(m.group(2)[:3].lower())
                if not month:
                    continue
                day = dt.date(int(m.group(3)), month, int(m.group(1)))
        except ValueError:
            continue
        return day, text[:m.start()] + " " + text[m.end():]
    return None, text


def is_date_cell(text: str) -> bool:
    """A cell that holds a date and, at most, a time: the date column of a list row."""
    day, rest = read_date(text)
    if day is None:
        return False
    rest = _TIME_12.sub(" ", rest)
    rest = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", rest)
    return re.sub(r"[\s,.\-]", "", rest) == ""


def read_time(text: str) -> str | None:
    """"10:32 AM" or "14:05" as HH:MM on the 24-hour clock, or None."""
    m = _TIME_12.search(text)
    if m:
        hour, minute, half = int(m.group(1)), int(m.group(2)), m.group(3).lower()
        if 1 <= hour <= 12 and minute < 60:
            return f"{hour % 12 + (12 if half == 'p' else 0):02d}:{minute:02d}"
        return None
    m = _TIME_24.search(text)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    return None


def headline_of(cell: _Cell) -> tuple[str, bool]:
    """(the headline, whether it is a link). The link's own words first: the page
    count and the file size sit in elements inside it."""
    best, linked = "", False
    for link in cell.links:
        own = tidy(" ".join(link["own"])) or tidy(" ".join(link["all"]))
        if len(own) > len(best):
            best, linked = own, True
    if not best:
        best = cell.text
    while True:
        cut = _TAIL.sub("", best)              # a link that holds only "2 pages 96KB" has no headline
        if cut == best:
            break
        best = cut
    return tidy(best), linked


def mark_of(cell: _Cell) -> tuple[bool, str]:
    """(is the price-sensitive mark set, how it was seen). Anything in the cell is
    a mark, an empty cell is none: whether that reading is right is judged over
    many rows (config.ASX_ANN_CHECK_MARK_SHARE), never here."""
    if cell.pictures:
        return True, "a picture"
    if cell.text:
        return True, "words"
    if cell.kids:
        return True, "an element"
    return False, "empty"


def _columns(head: list[_Cell]) -> dict:
    cols = {}
    if any(read_date(c.text)[0] for c in head):
        return cols                            # a row of the list, not its heading
    for i, cell in enumerate(head):
        said = (cell.text + " " + " ".join(cell.pictures)).lower()
        if "date" in said and "date" not in cols:
            cols["date"] = i
        elif ("sens" in said or "price" in said) and "mark" not in cols:
            cols["mark"] = i
        elif any(w in said for w in ("headline", "announcement", "title", "document")) and "headline" not in cols:
            cols["headline"] = i
    return cols


class Page(NamedTuple):
    status: str
    rows: list            # {"date": ISO day, "time": HH:MM, "sens": bool, "headline": str}
    unread: int = 0       # rows of the list the reader could not read
    note: str = ""
    other_year: int = 0   # rows dated in another year than the one asked
    guessed: bool = False  # no header row: the columns were taken from the rows' own shape
    more: bool = False    # the page links to a further page
    seen: tuple = ()      # (how the mark was seen, rows) pairs
    why: tuple = ()       # (why a row was unread, rows) pairs


def _read_table(rows: list[list[_Cell]], year: int):
    """One table as a list of announcements, or None when it is not one."""
    cols, start = {}, 0
    for i, row in enumerate(rows[:5]):
        found = _columns(row)
        if "date" in found and "headline" in found:
            cols, start = found, i + 1
            break
    body = [r for r in rows[start:] if not all(c.head for c in r)]
    guessed = not cols
    if guessed and not any(read_date(c.text)[0] and len(r) >= 2 and any(x.links for x in r)
                           for r in body for c in r):
        return None
    out, unread, other = [], collections.Counter(), 0
    seen = collections.Counter()
    for row in body:
        if len(row) < 2:
            continue
        if guessed:                            # the row's own shape: the cell with a date, the cell with the link
            di = next((i for i, c in enumerate(row) if read_date(c.text)[0]), None)
            if di is None:
                continue                       # a spacer or a sub-heading, not a row of the list
            rest = [i for i in range(len(row)) if i != di]
            hi = max(rest, key=lambda i: (bool(row[i].links), len(row[i].text)))
            left = [i for i in rest if i != hi]
            mi = left[0] if len(left) == 1 else None
        else:
            di, hi, mi = cols["date"], cols["headline"], cols.get("mark")
            if max(di, hi) >= len(row):
                unread["a short row"] += 1
                continue
            if mi is None and len(row) == 3:   # a heading with no words over the mark: the one column left
                mi = ({0, 1, 2} - {di, hi}).pop()
        day, rest_text = read_date(row[di].text)
        if day is None:
            unread["no date"] += 1
            continue
        when = read_time(rest_text)
        if when is None:                       # the time in a cell of its own
            for i, c in enumerate(row):
                if i not in (di, hi, mi) and len(c.text) <= 12:
                    when = read_time(c.text)
                    if when:
                        break
        headline, _linked = headline_of(row[hi])
        if not headline:
            unread["no headline"] += 1
            continue
        if when is None:
            unread["no time"] += 1
            continue
        if mi is None or mi >= len(row):
            unread["no column for the price-sensitive mark"] += 1
            continue
        sens, how = mark_of(row[mi])
        if day.year != year:
            other += 1
            continue
        seen[how] += 1
        out.append({"date": day.isoformat(), "time": when, "sens": sens, "headline": headline})
    return {"rows": out, "unread": unread, "other": other, "guessed": guessed or "mark" not in cols,
            "known": bool(cols), "seen": seen}


def read_page(text: str, year: int) -> Page:
    """One yearly list. Never raises: a page it cannot read says so."""
    p = _Tables()
    try:
        p.feed(text)
        p.close()
    except Exception as e:  # noqa: BLE001 -- html.parser does not raise on bad markup; anything else is said
        return Page(NOT_A_LIST, [], note=f"the page could not be parsed ({type(e).__name__})")
    best = None
    for rows in p.tables:
        got = _read_table(rows, year)
        if got is None:
            continue
        size = (len(got["rows"]) + sum(got["unread"].values()) + got["other"], got["known"])
        if best is None or size > best[0]:
            best = (size, got)
    if best is None:
        said = tidy(" ".join(p.words)).lower()
        for phrase in config.ASX_ANN_CHECK_EMPTY_WORDS:
            if phrase in said:
                return Page(EMPTY, [], note=f'no table; the page says "{phrase}"')
        return Page(NOT_A_LIST, [], note=f"no table of announcements was found ({len(p.tables)} tables on the page)")
    got = best[1]
    rows, unread, other = got["rows"], sum(got["unread"].values()), got["other"]
    extra = dict(unread=unread, other_year=other, guessed=got["guessed"], more=p.next_link,
                 seen=tuple(sorted(got["seen"].items())),
                 why=tuple(sorted(got["unread"].items())))
    total = len(rows) + unread + other
    if total == 0:
        return Page(EMPTY, [], note="a table with its heading and no rows", **extra)
    if unread > config.ASX_ANN_CHECK_MAX_UNREAD_ROW_SHARE * total:
        return Page(UNREAD, rows, note=f"{unread} of {total} rows could not be read", **extra)
    if other > len(rows):
        return Page(WRONG_YEAR, rows, note=f"{other} of {total} rows are dated in another year than {year}", **extra)
    return Page(OK, rows, **extra)


# --------------------------------------------------------------------------
# asking the ASX
# --------------------------------------------------------------------------

class Fetched(NamedTuple):
    status: str          # OK, REFUSED or FAILED
    text: str = ""
    note: str = ""


class LeftTheAsx(OSError):
    """A redirect to a host that is not the ASX's."""


def asx_address(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and parts.hostname in config.ASX_ANN_CHECK_HOSTS


class _AsxOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not asx_address(newurl):
            raise LeftTheAsx("a redirect away from the ASX")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, headers: dict, timeout: float):
    return urllib.request.build_opener(_AsxOnly).open(urllib.request.Request(url, headers=headers), timeout=timeout)


def unpacked(raw: bytes, coding: str) -> bytes:
    coding = (coding or "").lower()
    if "gzip" in coding or raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    if "deflate" in coding:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


def headers() -> dict:
    """The scanner's own browser-shaped headers for the ASX, asking for a page."""
    return dict(_ASX_HEADERS, Accept=config.ASX_ANN_CHECK_ACCEPT)


def timed_out(e: BaseException) -> bool:
    """A timeout, bare or wrapped in urllib's URLError. Nothing else."""
    reason = getattr(e, "reason", None)
    return isinstance(e, (socket.timeout, TimeoutError)) or isinstance(reason, (socket.timeout, TimeoutError))


class Asx:
    """One request at a time, spaced; a page is tried again only after an HTTP 5xx
    or a timeout (an answer cut off part-way is one). Any other failure fails the
    page at once. It never opens anything but a yearly list of headlines, and no
    answer, however broken, gets out of `get` as an exception."""

    def __init__(self, log: Callable[[str], None], *, opener=_open, clock=time.monotonic, sleep=time.sleep):
        self.log, self.opener, self.clock, self.sleep = log, opener, clock, sleep
        self.requests = 0
        self._last_end: float | None = None

    def _wait(self) -> None:
        if self._last_end is not None:
            left = config.ASX_ANN_CHECK_GAP_S - (self.clock() - self._last_end)
            if left > 0:
                self.sleep(left)

    def get(self, code: str, year: int) -> Fetched:
        url = config.ASX_ANN_CHECK_URL.format(code=urllib.parse.quote(str(code), safe=""), year=int(year))
        if not asx_address(url):
            return Fetched(FAILED, note="not an ASX address")
        waits = list(config.ASX_ANN_CHECK_BACKOFF_S)
        while True:
            self._wait()
            self.requests += 1
            if self.requests % config.ASX_ANN_CHECK_PROGRESS_EVERY == 0:
                self.log(f"  ... {n(self.requests)} requests so far")
            again, note = False, ""
            try:
                with self.opener(url, headers(), config.ASX_ANN_CHECK_TIMEOUT_S) as resp:
                    raw = resp.read(config.ASX_ANN_CHECK_MAX_PAGE_BYTES + 1)
                    coding = resp.headers.get("Content-Encoding", "") if getattr(resp, "headers", None) else ""
                self._last_end = self.clock()
                if len(raw) > config.ASX_ANN_CHECK_MAX_PAGE_BYTES:
                    return Fetched(FAILED, note="the answer is too long to be a list")
                try:
                    return Fetched(OK, unpacked(raw, coding).decode("utf-8", "replace"))
                except (OSError, EOFError, zlib.error):
                    return Fetched(FAILED, note="the answer could not be unpacked")
            except urllib.error.HTTPError as e:
                self._last_end = self.clock()
                if e.code in (403, 429):
                    return Fetched(REFUSED, note=f"HTTP {e.code}")
                if e.code < 500:
                    return Fetched(FAILED, note=f"HTTP {e.code}")
                again, note = True, f"HTTP {e.code}"
            except LeftTheAsx:
                self._last_end = self.clock()
                return Fetched(REFUSED, note="sent to another host")
            except http.client.IncompleteRead:             # the answer began and was cut off part-way
                self._last_end = self.clock()
                again, note = True, "the answer was cut short"
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
                self._last_end = self.clock()
                if not timed_out(e):                       # refused, reset, no such name, TLS, a broken status
                    return Fetched(FAILED, note=type(e).__name__)      # line: not tried again
                again, note = True, "timed out"
            if again and waits:
                self.sleep(waits.pop(0))
                continue
            return Fetched(FAILED, note=f"{note} after {1 + len(config.ASX_ANN_CHECK_BACKOFF_S)} tries")


def raw_from(text: str) -> int:
    """Where the piece of a page shown in the log starts: the first "<table" AFTER
    "</head>" (after "<body" when there is no </head>), so it never begins inside
    a script's string in the head; with no table there, the text from <body on."""
    low = text.lower()
    head = low.find("</head>")
    body = low.find("<body", head + 7 if head >= 0 else 0)
    base = head + 7 if head >= 0 else max(body, 0)
    at = low.find("<table", base)
    if at >= 0:
        return at
    return body if body >= 0 else base


class Asker:
    """Fetch, read, remember. It keeps the first pages whole, counts answers in a
    row that were no list, and stops the whole run when there are too many or
    the time is up."""

    def __init__(self, run: Run, fetch: Callable[[str, int], Fetched], raw_dir: pathlib.Path | None,
                 *, clock=time.monotonic):
        self.run, self.fetch, self.raw_dir, self.clock = run, fetch, raw_dir, clock
        self.pages: dict[tuple[str, int], Page] = {}
        self.started = clock()
        self.streak: list[str] = []            # the statuses of the answers in a row that were no list
        self.stopped = ""                      # why the run stopped asking
        self.stop_cause = ""                   # FETCH or READER
        self.asked = 0
        self._kept = collections.Counter()

    def _keep(self, kind: str, code: str, year: int, text: str, *, show: bool = False) -> None:
        if self.raw_dir is None or self._kept[kind] >= config.ASX_ANN_CHECK_RAW_PAGES:
            return
        self._kept[kind] += 1
        if show or self._kept[kind] == 1:
            # A cloud session reads logs, never artifacts: the first page of each kind is
            # shown in the log too, from its first table on, so the reader can be mended.
            at = raw_from(text)
            piece = text[at:][:config.ASX_ANN_CHECK_LOG_RAW_CHARS]
            self.run.log(f"@@RAW BEGIN {kind} {code} {year} (from character {at} of {len(text)})")
            for line in piece.splitlines():
                if line.strip():
                    self.run.log("  | " + line.strip().encode("ascii", "backslashreplace").decode("ascii")[:400])
            self.run.log("@@RAW END")
        try:
            self.raw_dir.mkdir(parents=True, exist_ok=True)
            (self.raw_dir / f"{kind}_{self._kept[kind]}_{code}_{year}.html").write_text(text, encoding="utf-8")
        except OSError as e:
            self.run.log(f"  a raw page could not be saved ({type(e).__name__})")

    def ask(self, code: str, year: int, *, must_be_empty: bool = False) -> Page:
        """`must_be_empty`: a page that came and did not read as an empty list is kept
        whole (kind "not_empty") and shown in the log, every one of them."""
        key = (code, int(year))
        if key in self.pages:
            return self.pages[key]
        if not self.stopped and self.clock() - self.started > 60 * config.ASX_ANN_CHECK_MAX_RUN_MIN:
            self.stopped = f"out of time after {config.ASX_ANN_CHECK_MAX_RUN_MIN} minutes"
            self.stop_cause = FETCH
            self.run.log(f"::warning title={TITLE}::{self.stopped}: nothing more is asked")
        if self.stopped:
            self.pages[key] = Page(NOT_ASKED, [], note=self.stopped)       # the run asks for nothing more
            return self.pages[key]
        self.asked += 1
        got = self.fetch(code, int(year))
        if got.status == OK:
            self._keep("first", code, year, got.text)
            page = read_page(got.text, int(year))
            if page.status in (NOT_A_LIST, UNREAD):
                self._keep("unread", code, year, got.text)
            if must_be_empty and page.status != EMPTY:
                self._keep("not_empty", code, year, got.text, show=True)
        else:
            page = Page(got.status, [], note=got.note)
        self.pages[key] = page
        if page.status in (REFUSED, FAILED, NOT_A_LIST):
            self.streak.append(page.status)
            if len(self.streak) >= config.ASX_ANN_CHECK_REFUSALS_STOP:
                kinds = collections.Counter(self.streak)
                self.stop_cause = READER if kinds[NOT_A_LIST] > len(self.streak) / 2 else FETCH
                self.stopped = (f"{len(self.streak)} answers in a row were no list ("
                                + ", ".join(f"{k} x{v}" for k, v in kinds.most_common()) + ")")
                self.run.log(f"::warning title={TITLE}::{self.stopped}: nothing more is asked")
        else:
            self.streak = []
        return page


# --------------------------------------------------------------------------
# the words (frozen in the decision record before a headline was read)
# --------------------------------------------------------------------------

def _whole(words: Iterable[str]) -> re.Pattern:
    """Any of the words as a whole word, capitals ignored ("buy-back" is one word)."""
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(re.escape(w) for w in words) + r")(?![A-Za-z0-9])", re.I)


_A, _B, _NOT = (_whole(config.ASX_ANN_CHECK_WORDS_A), _whole(config.ASX_ANN_CHECK_WORDS_B),
                _whole(config.ASX_ANN_CHECK_WORDS_NOT))
_DESCRIBE = {w: _whole((w,)) for w in config.ASX_ANN_CHECK_DESCRIBE}


def starts_as_a_result(headline: str) -> bool:
    head = tidy(headline).lower()
    return any(head.startswith(p.lower()) for p in config.ASX_ANN_CHECK_NOT_STARTING)


def why_not_an_event(headline: str, sens: bool) -> str:
    """"" when the headline is an event by the frozen words, else the first step it fell at."""
    if not sens:
        return "not price-sensitive"
    if not _A.search(headline):
        return "no word of the first list"
    if not _B.search(headline):
        return "no word of the second list"
    if _NOT.search(headline):
        return "a word that rules it out"
    if starts_as_a_result(headline):
        return "starts as the result itself"
    return ""


def one_a_company(rows: list[dict], quiet_days: int) -> list[dict]:
    """One event a company in any `quiet_days`: a second inside that many days of a
    COUNTED one is not counted. Rows of one company, any order."""
    kept, last = [], None
    for row in sorted(rows, key=lambda r: (r["date"], r["time"], r["headline"])):
        day = dt.date.fromisoformat(row["date"])
        if last is not None and (day - last).days < quiet_days:
            continue
        kept.append(row)
        last = day
    return kept


def count_events(by_code: dict[str, list[dict]], first: dt.date, last: dt.date) -> dict:
    """The funnel from every price-sensitive headline to the counted events."""
    funnel = collections.Counter()
    events = []
    for code in sorted(by_code):
        seen, mine = set(), []
        for row in by_code[code]:
            key = (row["date"], row["time"], row["headline"])
            if key in seen:
                continue
            seen.add(key)
            funnel["headlines read"] += 1
            day = dt.date.fromisoformat(row["date"])
            if not (first <= day <= last):
                funnel["outside the days counted"] += 1
                continue
            why = why_not_an_event(row["headline"], row["sens"])
            if why:
                funnel[why] += 1
                continue
            mine.append(row)
        kept = one_a_company(mine, config.ASX_ANN_CHECK_QUIET_DAYS)
        funnel["a second inside the quiet days"] += len(mine) - len(kept)
        events += [{"code": code, "date": r["date"], "time": r["time"], "headline": r["headline"]} for r in kept]
    events.sort(key=lambda e: (e["date"], e["time"], e["code"]))
    return {"events": events, "funnel": dict(funnel),
            "by_year": dict(collections.Counter(e["date"][:4] for e in events)),
            "months": len({e["date"][:7] for e in events})}


def describe(by_code: dict[str, list[dict]]) -> dict:
    """Description only: price-sensitive headlines that hold each phrase at all."""
    out = collections.Counter()
    total = 0
    for rows in by_code.values():
        for key in {(r["date"], r["time"], r["headline"]) for r in rows if r["sens"]}:
            total += 1
            for phrase, shape in _DESCRIBE.items():
                if shape.search(key[2]):
                    out[phrase] += 1
    return {"price_sensitive": total, **{p: out[p] for p in config.ASX_ANN_CHECK_DESCRIBE}}


# --------------------------------------------------------------------------
# whose headlines (the one place a price is read)
# --------------------------------------------------------------------------

def load_universe(path: pathlib.Path) -> tuple[list[dict], str]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    items = [i for i in doc["items"] if str(i.get("symbol") or "").strip()]
    return items, str(doc.get("saved_at") or "")[:10]


def drop_forming(frame, now: dt.datetime):
    """The frame without today's bar while the ASX's day is not final."""
    zone, hour, minute = config.BAR_FINAL["asx"]
    local = now.astimezone(ZoneInfo(zone))
    if len(frame) and frame.index[-1].date() == local.date() and (local.hour, local.minute) < (hour, minute):
        return frame.iloc[:-1]
    return frame


def turnover_of(frame, sessions: int) -> float | None:
    """The average of close x volume over the last `sessions` daily bars: the ONLY
    thing this file works out from a price. None when there are too few bars."""
    try:
        both = frame[["Close", "Volume"]].dropna()
    except (KeyError, TypeError, AttributeError):
        return None
    if len(both) < sessions:
        return None
    last = both.iloc[-sessions:]
    value = float((last["Close"] * last["Volume"]).mean())
    return value if value == value else None


def average_turnover(tickers: list[str], now: dt.datetime) -> dict[str, float | None]:
    """{ticker: 20-session average turnover in A$} through the scanner's one fetch path."""
    from scanner import data  # the job installs requirements.txt for this one step
    frames, _report = data.fetch("asx", tickers, period=config.ASX_ANN_CHECK_PRICE_PERIOD)
    return {t: turnover_of(drop_forming(frames[t], now), config.ASX_ANN_CHECK_TURNOVER_SESSIONS)
            for t in tickers if t in frames}


def choose_names(items: list[dict], turnover: Callable[[list[str]], dict]) -> dict:
    """Today's names at the turnover floor, funds and trusts out."""
    shares = [i for i in items if not is_product(i.get("name"), i.get("sector"), i.get("symbol"), "asx")]
    ticker = {i["symbol"]: str(i.get("yf") or f'{i["symbol"]}.AX') for i in shares}
    got = turnover(sorted(ticker.values()))
    priced = {s: got[t] for s, t in ticker.items() if got.get(t) is not None}
    floor = config.ASX_ANN_CHECK_MIN_TURNOVER
    names = sorted(s for s, v in priced.items() if v >= floor)
    by_symbol = {i["symbol"]: i for i in shares}
    return {"listed": len(items), "products": len(items) - len(shares), "asked": len(shares), "priced": len(priced),
            "names": [{"code": s, "name": str(by_symbol[s].get("name") or ""), "turnover": round(priced[s])}
                      for s in names]}


# --------------------------------------------------------------------------
# the go lines
# --------------------------------------------------------------------------

def blame(missing_by_cause: dict, short: int) -> str:
    """Whose trouble a missed line is. `short` = how many more readable lists the
    line needed. If the lists the fetch lost would have covered it, the fetch;
    if those and the ones the reader could not read would have, the reader;
    else the line was missed on lists that were read."""
    if missing_by_cause.get(FETCH, 0) >= short:
        return FETCH
    if missing_by_cause.get(FETCH, 0) + missing_by_cause.get(READER, 0) >= short:
        return READER
    return SITE


def could_hold(asker: Asker, codes: list[str]) -> dict:
    """The most events the lists that were NOT had could add to the count, by whose
    trouble they are. A company's year holds at most ceil(366 / quiet days) counted
    events, and a row the reader could not read on a readable list at most one.
    `cut_short` = the counted names' pages that link to a further page: how much
    those leave out nobody can say."""
    a_year = math.ceil(366 / config.ASX_ANN_CHECK_QUIET_DAYS)
    out = {FETCH: 0, READER: 0, "cut_short": 0, "lists_missing": 0, "rows_unread": 0}
    for code in codes:
        for year in config.ASX_ANN_CHECK_YEARS:
            page = asker.pages[(code, year)]
            if page.status in (OK, EMPTY):
                out[READER] += page.unread
                out["rows_unread"] += page.unread
                out["cut_short"] += 1 if page.more else 0
            else:
                out[CAUSE[page.status]] += a_year
                out["lists_missing"] += 1
    return out


def probe(run: Run, asker: Asker) -> dict:
    """Stage 1, go line 1."""
    names = [(c, y, "before 2015") for c, y in config.ASX_ANN_CHECK_PROBE_OLD] + [
        (c, y, "since 2020") for c, y in config.ASX_ANN_CHECK_PROBE_NEW]
    table, good, lost = [], 0, collections.Counter()
    rows = marked = 0
    for code, listed, group in names:
        years = [y for y in config.ASX_ANN_CHECK_PROBE_YEARS if y >= listed]
        cells, worst = [], ""
        for year in config.ASX_ANN_CHECK_PROBE_YEARS:
            if year not in years:
                cells.append("not listed")
                continue
            page = asker.ask(code, year)
            rows += len(page.rows)
            marked += sum(1 for r in page.rows if r["sens"])
            if page.status == OK:
                cells.append(f"{n(len(page.rows))} rows")
                continue
            cells.append(f"{page.status}" + (f" ({page.note})" if page.note else ""))
            cause = SITE if page.status == EMPTY else CAUSE[page.status]
            if not worst or (FETCH, READER, SITE).index(cause) < (FETCH, READER, SITE).index(worst):
                worst = cause
        if worst:
            lost[worst] += 1
        else:
            good += 1
        table.append([code, listed, group, *cells])
    # Two years that MUST be empty (before either name listed). They count toward nothing above.
    empties, empty_cause = [], ""
    for code, year in config.ASX_ANN_CHECK_PROBE_EMPTY:
        page = asker.ask(code, year, must_be_empty=True)
        if page.status == EMPTY:
            read_as = "an empty list" + (f" ({page.note})" if page.note else "")
        elif page.status in (OK, UNREAD, WRONG_YEAR):
            in_all = len(page.rows) + page.unread + page.other_year
            read_as = f"NOT an empty list: {page.status}, {n(in_all)} rows" + (f" ({page.note})" if page.note else "")
        else:
            read_as = f"NOT an empty list: {page.status}" + (f" ({page.note})" if page.note else "")
        if page.status != EMPTY:
            mine = FETCH if page.status in (REFUSED, FAILED, NOT_ASKED) else READER
            empty_cause = READER if READER in (mine, empty_cause) else FETCH
        empties.append({"code": code, "year": year, "status": page.status, "empty": page.status == EMPTY,
                        "rows": len(page.rows) + page.unread + page.other_year, "read_as": read_as})
    run.say("## 1. The probe: does the ASX answer, and can the list be read? (go line 1)")
    run.say()
    run.say("Twenty names fixed in config before the first request. A year before a name listed is not asked. "
            "Here a list must have at least one row: these are large companies, and a year with nothing is the "
            "site not holding that year.")
    run.say()
    run.table(["code", "listed", "group", *(str(y) for y in config.ASX_ANN_CHECK_PROBE_YEARS)], table)
    run.say()
    low, high = config.ASX_ANN_CHECK_MARK_SHARE
    share = marked / rows if rows else None
    mark_ok = share is not None and low <= share <= high
    run.say(f"- Rows read: {n(rows)}; carrying the price-sensitive mark: {n(marked)} ({pct(marked, rows)}). "
            f"The mark is believed while that share is {low:.0%} to {high:.0%}"
            + ("." if mark_ok or not rows else ": **it is not, so the mark is not being read**."))
    run.say("- Two years that must be empty (before either name listed; they do not count toward the "
            f"{config.ASX_ANN_CHECK_PROBE_MIN_NAMES} of {len(names)}): "
            + "; ".join(f"{e['code']} {e['year']} read as {e['read_as']}" for e in empties) + "."
            + ("" if not empty_cause else " **Both must read as an empty list: the run stops at the probe.**"))
    need = config.ASX_ANN_CHECK_PROBE_MIN_NAMES
    met = good >= need and mark_ok
    cause = ""
    if not met:
        if asker.stopped:
            cause = asker.stop_cause
        elif good >= need:
            cause = READER                     # the lists read, the mark did not
        else:
            cause = blame(lost, need - good)
            if cause == SITE and rows == 0:
                # Not one row on any page: that has shown nothing about the site. A NO GO drops the
                # idea for good, so this is the reader's trouble, never the site's.
                cause = READER
    took = asker.clock() - asker.started
    each = took / asker.asked if asker.asked else None
    out = {"names": len(names), "readable": good, "needed": need, "lost": dict(lost), "rows": rows, "marked": marked,
           "mark_ok": mark_ok, "met": met, "cause": cause, "requests": asker.asked,
           "must_be_empty": empties, "empty_ok": not empty_cause, "empty_cause": empty_cause,
           "seconds_a_request": None if each is None else round(each, 2)}
    if each is not None:
        fits = int(60 * config.ASX_ANN_CHECK_MAX_RUN_MIN / each) if each > 0 else None
        run.say(f"- The pace: {n(asker.asked)} pages in {took:,.0f} seconds, {each:.2f} seconds a page"
                + ("" if fits is None else f". At that pace {n(fits)} pages fit in the "
                   f"{config.ASX_ANN_CHECK_MAX_RUN_MIN} minutes the run may ask for") + ".")
    run.say(f"- **GO LINE 1 {'MET' if met else 'MISSED'}**: {good} of {len(names)} names gave a readable list for "
            f"every year asked ({need} needed)"
            + ("" if not lost else "; not readable by whose trouble: " + ", ".join(f"{k} {v}" for k, v in sorted(lost.items())))
            + "."
            + ("" if met or rows or set(lost) - {SITE} else " No page gave a single row, which has shown nothing about the site: "
               "the reader's trouble, not a miss."))
    run.say()
    return out


def coverage(run: Run, asker: Asker, codes: list[str]) -> dict:
    """Stage 2, go line 2: every name, every year."""
    years = list(config.ASX_ANN_CHECK_YEARS)
    for i, code in enumerate(codes, 1):
        for year in years:
            asker.ask(code, year)
        if i % 50 == 0:
            run.log(f"  {n(i)} of {n(len(codes))} names asked")
    table, out, causes = [], {}, []
    for year in years:
        kinds = collections.Counter(asker.pages[(c, year)].status for c in codes)
        readable = kinds[OK] + kinds[EMPTY]
        need = math.ceil(len(codes) * config.ASX_ANN_CHECK_MIN_COVERAGE - 1e-9)        # the smallest count that is 95%
        met = bool(codes) and readable >= config.ASX_ANN_CHECK_MIN_COVERAGE * len(codes)
        by_cause = collections.Counter()
        for status, count in kinds.items():
            if status not in (OK, EMPTY):
                by_cause[CAUSE[status]] += count
        if not met:
            causes.append(blame(by_cause, need - readable))
        out[str(year)] = {"names": len(codes), "with_rows": kinds[OK], "no_rows": kinds[EMPTY], "readable": readable,
                          "not_readable": {k: v for k, v in kinds.items() if k not in (OK, EMPTY)}, "met": met}
        table.append([year, n(len(codes)), n(kinds[OK]), n(kinds[EMPTY]),
                      ", ".join(f"{k} {n(v)}" for k, v in sorted(kinds.items()) if k not in (OK, EMPTY)) or "-",
                      pct(readable, len(codes)), "MET" if met else "MISSED"])
    met = bool(years) and all(v["met"] for v in out.values())
    cause = ""
    if not met:
        cause = next((c for c in (FETCH, READER, SITE) if c in causes), SITE)
    run.say("## 3. Coverage by year (go line 2)")
    run.say()
    run.say(f"A readable list for at least {config.ASX_ANN_CHECK_MIN_COVERAGE:.0%} of the names in each year. "
            "A list with no rows is readable (a company that had not listed yet).")
    run.say()
    run.table(["year", "names", "lists with rows", "lists with no rows", "not readable", "readable", "line"], table)
    run.say()
    run.say(f"- **GO LINE 2 {'MET' if met else 'MISSED'}**: " + ", ".join(
        f"{y} {pct(v['readable'], v['names'])}" for y, v in out.items()) + ".")
    run.say()
    return {"by_year": out, "met": met, "cause": cause}


def reader_notes(run: Run, asker: Asker) -> dict:
    """What the reader could not read, said and never guessed."""
    pages = asker.pages
    unread = sum(p.unread for p in pages.values())
    why = collections.Counter()
    notes = collections.Counter()
    for p in pages.values():
        for reason, count in p.why:
            why[reason] += count
        if p.status in (NOT_A_LIST, UNREAD, WRONG_YEAR, EMPTY) and p.note:
            notes[f"{p.status}: " + re.sub(r"\d+", "N", p.note)] += 1
    seen = collections.Counter()
    for p in pages.values():
        for how, count in p.seen:
            seen[how] += count
    out = {"pages": len(pages), "requests_asked": asker.asked, "mark_seen_as": dict(seen),
           "rows": sum(len(p.rows) for p in pages.values()), "rows_unread": unread, "rows_unread_why": dict(why),
           "rows_other_year": sum(p.other_year for p in pages.values()),
           "pages_columns_guessed": sum(1 for p in pages.values() if p.guessed),
           "pages_with_a_further_page": sum(1 for p in pages.values() if p.more),
           "most_rows_on_a_page": max((len(p.rows) for p in pages.values()), default=0),
           "page_notes": dict(notes)}
    run.say("## What the reader could not read (it never guesses)")
    run.say()
    run.say(f"- Pages asked for: {n(out['pages'])}. Rows read: {n(out['rows'])}; rows it could not read: "
            f"{n(unread)}" + ("" if not why else " (" + ", ".join(f"{k} {n(v)}" for k, v in why.most_common()) + ")")
            + f"; rows dated in another year than the one asked, left out: {n(out['rows_other_year'])}.")
    run.say(f"- Pages with no heading row, their columns taken from the rows' own shape: "
            f"{n(out['pages_columns_guessed'])}. Pages that link to a further page, so their list may be cut "
            f"short and the counts low: {n(out['pages_with_a_further_page'])}. Most rows on one page: "
            f"{n(out['most_rows_on_a_page'])}.")
    run.say("- How the price-sensitive cell read, over every row: "
            + (", ".join(f"{k} {n(v)}" for k, v in seen.most_common()) or "no rows") + ".")
    for note, count in notes.most_common(8):
        run.say(f"- {n(count)} pages: {note}")
    if asker.stopped:
        run.say(f"- **The run stopped asking**: {asker.stopped}.")
    run.say()
    return out


# --------------------------------------------------------------------------
# the run
# --------------------------------------------------------------------------

def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Count the ASX's announcement headlines. No price scored, no return.")
    p.add_argument("--out", required=True, help="a folder for the report, the counts, the lists and the raw pages")
    p.add_argument("--universe", default=str(UNIVERSE), help="the scanner's ASX list")
    return p


def write_json(path: pathlib.Path, doc, *, packed: bool = False) -> None:
    text = json.dumps(doc, indent=None if packed else 1, sort_keys=True, default=str) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if packed:
        with gzip.open(path, "wt", encoding="ascii") as f:
            f.write(text)
    else:
        path.write_text(text, encoding="ascii")


def check(args, *, run: Run, fetch=None, turnover=None, today: dt.date | None = None, clock=time.monotonic) -> str:
    """The whole check. Returns the last line, already said."""
    now = dt.datetime.now(dt.timezone.utc)
    today = today or now.date()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if fetch is None:
        fetch = Asx(run.log).get
    if turnover is None:
        turnover = lambda tickers: average_turnover(tickers, now)
    asker = Asker(run, fetch, out / "raw", clock=clock)
    by_code: dict[str, list[dict]] = {}

    def sensitive() -> list[list]:
        seen = sorted({(code, r["date"], r["time"], r["headline"])
                       for (code, _y), page in asker.pages.items() for r in page.rows if r["sens"]})
        return [list(row) for row in seen]

    def end(line: str) -> str:
        if not line.endswith(": GO"):
            run.log(f"::warning title={TITLE}::{line}")
        run.say(line)
        run.counts["last_line"] = line
        (out / "asx_announcements_check.md").write_text("\n".join(run.report) + "\n", encoding="ascii")
        write_json(out / "asx_announcements_check.json", run.counts)
        write_json(out / "price_sensitive_headlines.json.gz",
                   {"made_on": today.isoformat(), "what": "every price-sensitive headline on every list this run read: "
                    "[code, date, time, headline]. No price, no return.", "rows": sensitive()}, packed=True)
        return line

    def rescue() -> None:                      # a crash keeps what was read
        (out / "asx_announcements_check.md").write_text("\n".join(run.report) + "\n", encoding="ascii")
        write_json(out / "price_sensitive_headlines.json.gz", {"made_on": today.isoformat(), "whole": False,
                                                               "rows": sensitive()}, packed=True)
    run.rescue = rescue

    run.say("# ASX announcements check")
    run.say()
    run.say(f"Run on {today.isoformat()} (UTC). Read-only: it asks the ASX for lists of announcement headlines "
            "and counts. **It scores no price and works out no return.** No announcement is opened.")
    run.say()

    one = probe(run, asker)
    run.counts["probe"] = one
    if not one["met"] or not one["empty_ok"]:
        run.counts["reader"] = reader_notes(run, asker)
        run.say("Go lines 2 and 3 were not asked: the run stops at the probe.")
        run.say()
        if not one["met"] and one["cause"] == FETCH:
            return end(f"{LAST}: COULD NOT FETCH (go line 1 missed: the ASX refused or did not answer; "
                       f"{one['readable']} of {one['names']} names readable)")
        if not one["met"] and one["cause"] == READER:
            if one["readable"] < one["needed"] and not one["rows"]:
                return end(f"{LAST}: COULD NOT CHECK (go line 1 not judged: no page gave a single row, which shows "
                           "nothing about the site; the raw pages are in the artifact)")
            return end(f"{LAST}: COULD NOT CHECK (go line 1 not judged: pages came that the reader could not read; "
                       "the raw pages are in the artifact)")
        if not one["empty_ok"]:                # before any NO GO: a reader that cannot tell an empty year judges nothing
            bad = ", ".join(f"{e['code']} {e['year']}" for e in one["must_be_empty"] if not e["empty"])
            if one["empty_cause"] == FETCH:
                return end(f"{LAST}: COULD NOT FETCH (the probe's years that must be empty were not had: {bad})")
            return end(f"{LAST}: COULD NOT CHECK (a year that must be empty did not read as an empty list: {bad}; "
                       "the raw page is in the log and the artifact)")
        return end(f"{LAST}: NO GO (go line 1 missed: {one['readable']} of {one['names']} names readable, "
                   f"{one['needed']} needed)")

    run.say("## 2. Whose headlines")
    run.say()
    try:
        items, saved = load_universe(pathlib.Path(args.universe))
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as e:
        run.counts["reader"] = reader_notes(run, asker)
        return end(f"{LAST}: COULD NOT CHECK (the scanner's ASX list could not be read: {type(e).__name__})")
    try:
        chosen = choose_names(items, turnover)
    except Exception as e:  # noqa: BLE001 -- the price download is somebody else's code: its failure is said, not a crash
        run.say(f"The prices for the turnover could not be had ({type(e).__name__}).")
        run.counts["reader"] = reader_notes(run, asker)
        return end(f"{LAST}: COULD NOT CHECK (the names could not be chosen: no prices for the turnover)")
    codes = [x["code"] for x in chosen["names"]]
    run.counts["names"] = {k: v for k, v in chosen.items() if k != "names"} | {"chosen": len(codes), "saved": saved}
    write_json(out / "names.json", {"made_on": today.isoformat(), "list_saved": saved,
                                    "floor_aud": config.ASX_ANN_CHECK_MIN_TURNOVER, "names": chosen["names"]})
    run.say(f"- The scanner's ASX list: {n(chosen['listed'])} lines (data/universe_cache/asx.json, saved "
            f"{saved or 'on an unknown day'}). Funds and trusts left out by the name rules: {n(chosen['products'])}.")
    run.say(f"- Of the other {n(chosen['asked'])}, {n(chosen['priced'])} had {config.ASX_ANN_CHECK_TURNOVER_SESSIONS} "
            f"daily bars to average ({pct(chosen['priced'], chosen['asked'])}). **{n(len(codes))} names** trade "
            f"A${config.ASX_ANN_CHECK_MIN_TURNOVER:,.0f} a day or more (close x volume, the only thing read off a "
            "price). They are today's survivors, so the count leans generous.")
    run.say()
    if not codes or chosen["priced"] < config.ASX_ANN_CHECK_MIN_PRICED_SHARE * chosen["asked"]:
        run.counts["reader"] = reader_notes(run, asker)
        return end(f"{LAST}: COULD NOT CHECK (the names could not be chosen: {chosen['priced']} of "
                   f"{chosen['asked']} names priced)")
    run.log(f"  asking for {n(len(codes))} names x {len(config.ASX_ANN_CHECK_YEARS)} years, one request at a time")

    two = coverage(run, asker, codes)
    run.counts["coverage"] = two

    for code in codes:
        by_code[code] = [r for y in config.ASX_ANN_CHECK_YEARS for r in asker.pages[(code, y)].rows]
    first = dt.date.fromisoformat(config.ASX_ANN_CHECK_FROM)
    counted = count_events(by_code, first, today + dt.timedelta(days=1))      # Sydney is ahead of UTC
    events, months = counted["events"], counted["months"]
    enough = len(events) >= config.ASX_ANN_CHECK_MIN_EVENTS and months >= config.ASX_ANN_CHECK_MIN_MONTHS
    run.counts["events"] = {"events": len(events), "months": months, "by_year": counted["by_year"],
                            "funnel": counted["funnel"], "met": enough}
    write_json(out / "events.json", {
        "made_on": today.isoformat(), "what": "the counted events: code, date, time, headline. No price, no return.",
        "words": {"one_of": config.ASX_ANN_CHECK_WORDS_A, "and_one_of": config.ASX_ANN_CHECK_WORDS_B,
                  "none_of": config.ASX_ANN_CHECK_WORDS_NOT, "not_starting": config.ASX_ANN_CHECK_NOT_STARTING,
                  "quiet_days": config.ASX_ANN_CHECK_QUIET_DAYS},
        "events": events})
    run.say("## 4. Events by the frozen words (go line 3)")
    run.say()
    run.say("An event: a price-sensitive headline holding a word of the first list AND one of the second, none of "
            "the words that rule it out, not starting as the result itself; one a company in any "
            f"{config.ASX_ANN_CHECK_QUIET_DAYS} days. From {first.isoformat()} to the day of the run.")
    run.say()
    run.table(["step", "headlines"], [[k, n(v)] for k, v in counted["funnel"].items()] + [["counted events", n(len(events))]])
    run.say()
    run.table(["year", "events"], [[y, n(counted["by_year"].get(str(y), 0))] for y in config.ASX_ANN_CHECK_YEARS])
    run.say()
    run.say(f"- **GO LINE 3 {'MET' if enough else 'MISSED'}**: {n(len(events))} events "
            f"({n(config.ASX_ANN_CHECK_MIN_EVENTS)} needed) in {months} different calendar months "
            f"({config.ASX_ANN_CHECK_MIN_MONTHS} needed).")
    run.say()

    said = describe(by_code)
    run.counts["description_only"] = said
    run.say("## 5. Description only: these figures can start nothing")
    run.say()
    run.say(f"Of {n(said['price_sensitive'])} price-sensitive headlines on the names' lists, how many hold the "
            "phrase at all, whichever way it points:")
    run.say()
    run.table(["phrase", "price-sensitive headlines"], [[p, n(said[p])] for p in config.ASX_ANN_CHECK_DESCRIBE])
    run.say()
    run.counts["reader"] = reader_notes(run, asker)

    run.say("## 6. The go lines")
    run.say()
    lowest = min((v["readable"] / v["names"] for v in two["by_year"].values() if v["names"]), default=0.0)
    lines = (("1. It answers", True, f"{one['readable']} of {one['names']} probe names readable"),
             ("2. It covers", two["met"], f"lowest year {100 * lowest:.1f}%"),
             ("3. There are enough", enough, f"{n(len(events))} events in {months} months"))
    run.table(["go line", "", "numbers"], [[name, "MET" if ok else "MISSED", nums] for name, ok, nums in lines])
    run.say()
    if two["met"] and enough:
        return end(f"{LAST}: GO")
    missed = " and ".join(name.split(".")[0] for name, ok, _nums in lines if not ok)
    if two["met"]:
        # Line 3 alone is missed. A NO GO drops the idea for good, so it is said only when the miss is clear.
        reach = could_hold(asker, codes)
        run.counts["events"]["could_hold"] = reach
        short = max(config.ASX_ANN_CHECK_MIN_EVENTS - len(events), config.ASX_ANN_CHECK_MIN_MONTHS - months)
        if reach["cut_short"]:
            return end(f"{LAST}: COULD NOT CHECK (go line 3 not judged: {n(reach['cut_short'])} of the names' lists "
                       "link to a further page, which the reader does not follow, so the count is cut short)")
        if reach[FETCH] >= short:
            return end(f"{LAST}: COULD NOT FETCH (go line 3 not judged: the {n(reach['lists_missing'])} lists that "
                       "were not had could hold the events it is short of)")
        if reach[FETCH] + reach[READER] >= short:
            return end(f"{LAST}: COULD NOT CHECK (go line 3 not judged: the lists and rows the reader could not "
                       "read could hold the events it is short of; the raw pages are in the artifact)")
        return end(f"{LAST}: NO GO (go line {missed} missed)")
    cause = asker.stop_cause if asker.stopped else two["cause"]
    if cause == FETCH:
        return end(f"{LAST}: COULD NOT FETCH (go line 2 missed for lists the ASX did not give"
                   + (f": {asker.stopped}" if asker.stopped else "") + ")")
    if cause == READER:
        return end(f"{LAST}: COULD NOT CHECK (go line 2 not judged: pages came that the reader could not read; "
                   "the raw pages are in the artifact)")
    return end(f"{LAST}: NO GO (go line {missed} missed)")


def main(argv=None, *, out=None, fetch=None, turnover=None, today=None) -> int:
    run = Run(out)
    try:
        check(parser().parse_args(argv), run=run, fetch=fetch, turnover=turnover, today=today)
    except Exception:  # noqa: BLE001 -- a crash is a red run
        for line in traceback.format_exc().splitlines():
            run.log(line)
        run.log(f"::error title={TITLE}::the check crashed; the traceback is above")
        try:
            if run.rescue:
                run.rescue()
        except Exception as e:  # noqa: BLE001
            run.log(f"what was read could not be saved ({type(e).__name__})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
