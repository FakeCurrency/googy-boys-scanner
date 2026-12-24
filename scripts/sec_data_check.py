"""Are the SEC's free files good enough to build a rule on? A count, nothing more.
(23 Dec 2026, the owner's number 23 (a): "do both")

    SEC_USER_AGENT=... python3 scripts/sec_data_check.py --work DIR --report R.md --json R.json \\
        [--lines-out insider_lines.json.gz]

Two rules built on US company news are IN DRAFT (docs/DECISIONS_2026-10-14.md,
"Number 23 (a): the data check, and the lines written before it"): several
officers or directors buying their own company's shares in the same week, and a
quarterly profit well up on the same quarter a year before. Before either gets a
pass mark and sits the four-way exam, this run counts what the data would give
them. IT READS NO PRICE AND NO RETURN: nothing here can say whether a rule makes
money, only whether there is enough clean data to ask.

  A. Insider Transactions Data Sets, one zip a quarter from 2018 Q4: what is in
     them, the funnel from every Form 4 down to a qualifying purchase, how many
     land on the scanner's NASDAQ names, and how many cluster signals that makes.
  B. Financial Statement Data Sets, two quarters: how many 10-Qs carry this
     quarter's profit, the same quarter's a year before and total assets in the
     one filing, and how many of the list's names file one.
  C. The filing-history file (well over 1 GB): was a results press release
     (form 8-K, item 2.02) out before the 10-Q? Optional: if it fails, A and B
     stand.
  D. The go / no-go lines, read against numbers written down beforehand
     (config.SEC_CHECK_*).

THE LIST OF PURCHASES (--lines-out, 24 Dec 2026). The insiders' rule goes on to the
exam, and this is the only program that may talk to the SEC, so it also writes the
file the exam reads: every qualifying purchase on every US company's Form 4s, the
people on a form given only as numbers that mean something inside that file. It is
part A's own reading written down; it changes none of the counts, and it holds no
name and no person's SEC number. `purchase_list` says what is in it.

A QUARTER THAT IS NOT AT ITS USUAL ADDRESS (HTTP 404) is looked for on the SEC's own
page of these files, fetched once a run and only then. Only links to www.sec.gov
over https are followed.

THE LAST LINE is exactly one of
    SEC DATA CHECK: OK                    every part was read; the GO and STOP lines are the answer
    SEC DATA CHECK: PARTIAL (...)         some part is missing; the report says which (a file that
                                          came but could not be counted is this, never the next)
    SEC DATA CHECK: COULD NOT FETCH (...) the SEC gave no file to count
    SEC DATA CHECK: COULD NOT CHECK (...) nothing was asked for (no User-Agent, no list)
and the exit code is 0 for all four. Only a crash is a red run.

THE USER-AGENT. The SEC asks automated tools to say who they are. The owner keeps
that line in the GitHub secret SEC_USER_AGENT and this file reads it from the
environment. Its value is sent to www.sec.gov and nowhere else (a redirect to any
other host is refused), and it is never printed: every line this file writes, the
report, the counts and a crash's traceback all pass through one scrubber, and a
failed request is described by its HTTP number or the error's type, never by the
error's own text. tests/test_sec_data_check.py sends a marked value down every
path.

FAIR ACCESS. One request at a time, at least config.SEC_CHECK_MIN_GAP_S after the
last answer ended, long waits after a refusal, and after
config.SEC_CHECK_MAX_REFUSALS refused files nothing more is asked. The file of
over a gigabyte is asked for once, never a second time. Every download is checked
to be a real zip or whole JSON: a web page that came back in its place is a
refusal, never an empty data set. Only an HTTP 404 says a recent quarter is not
published yet: a refusal of one is said, and the run is PARTIAL. So is a 404 for a
quarter that ended more than config.SEC_CHECK_OUT_BY_DAYS days ago: that file is
missing, not late.

EVERY TABLE IS READ BY ITS HEADER, never by position. A column that is not there
is named in the report: that is a finding of the check, not a crash.

Stdlib only: the job installs nothing. ASCII only.
"""
from __future__ import annotations

import argparse
import calendar
import collections
import csv
import datetime as dt
import gzip
import html.parser
import io
import json
import os
import pathlib
import re
import shutil
import statistics
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from typing import Callable, Iterable, NamedTuple

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:            # runnable as `python3 scripts/sec_data_check.py`
    sys.path.insert(0, str(ROOT))
from scanner import config  # noqa: E402  (stdlib-only constants)

UA_ENV = "SEC_USER_AGENT"
LAST = "SEC DATA CHECK"
TITLE = "SEC data check"                 # the annotations' title
UNIVERSE = ROOT / "data" / "universe_cache" / "nasdaq.json"
OK, MISSING, REFUSED = "ok", "missing", "refused"
UNDECLARED = "undeclared automated tool"  # the SEC's own words on its refusal page
RATE_PAGE = "request rate threshold"     # ... and on the page it sends to a reader that asks too fast
NOT_ASKED = "not asked for"              # how a note starts once this run has stopped asking

csv.field_size_limit(2**31 - 1)          # a remarks cell can be long


# --------------------------------------------------------------------------
# what may be printed
# --------------------------------------------------------------------------

def ascii_only(text: str) -> str:
    """Plain ASCII, one line: text from a filing can hold anything."""
    text = "".join(ch if ch >= " " else " " for ch in str(text))
    return text.encode("ascii", "replace").decode("ascii")


class Scrub:
    """Takes the User-Agent out of a text: the whole value, the address in it and
    the address's domain."""

    def __init__(self, secret: str):
        parts = {secret}
        for word in re.split(r"[\s()<>,;:]+", secret):
            if "@" in word:
                parts.add(word)
                domain = word.rsplit("@", 1)[-1].strip(".")
                if len(domain) >= 4:
                    parts.add(domain)
        self.parts = sorted((p for p in parts if p), key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for p in self.parts:
            text = text.replace(p, "[hidden]")
        return text


class Run:
    """Where every word goes. `say` is the report (the log now, the file at the
    end); `log` is progress, for the log only."""

    def __init__(self, scrub: Callable[[str], str] = lambda s: s, out=None):
        self.scrub, self.out = scrub, out or sys.stdout
        self.report: list[str] = []
        self.counts: dict = {}
        self.partial: list[str] = []      # why the check is not whole
        self.unfetched: list[str] = []    # what the SEC would not give

    def _clean(self, line) -> str:
        return ascii_only(self.scrub(str(line)))

    def log(self, line="") -> None:
        print(self._clean(line), file=self.out, flush=True)

    def say(self, line="") -> None:
        line = self._clean(line)
        self.report.append(line)
        print(line, file=self.out, flush=True)

    def table(self, head: list[str], rows: Iterable[Iterable]) -> None:
        cell = lambda v: str(v).replace("|", "/")
        self.say("| " + " | ".join(head) + " |")
        self.say("|" + "|".join("---" for _ in head) + "|")
        for row in rows:
            self.say("| " + " | ".join(cell(v) for v in row) + " |")

    def not_whole(self, why: str) -> None:
        if why not in self.partial:
            self.partial.append(why)


def n(x) -> str:
    return f"{x:,}"


def pct(part, whole) -> str:
    return "n/a" if not whole else f"{100 * part / whole:.1f}%"


def mb(size) -> str:
    return f"{size / 1e6:.1f}"


# --------------------------------------------------------------------------
# asking the SEC
# --------------------------------------------------------------------------

class Fetched(NamedTuple):
    status: str            # OK, MISSING (HTTP 404) or REFUSED
    note: str = ""         # this file's own words, never the SEC's or an error's
    size: int = 0


class LeftTheSec(OSError):
    """A redirect to a host that is not the SEC's. The User-Agent does not follow."""


def sec_address(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url))
    return parts.scheme == "https" and (parts.hostname or "").lower() in config.SEC_CHECK_HOSTS


class _SecOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not sec_address(newurl):
            raise LeftTheSec("redirected away from the SEC")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, headers: dict, timeout: float):
    opener = urllib.request.build_opener(_SecOnly)
    return opener.open(urllib.request.Request(url, headers=headers), timeout=timeout)


def looks_wrong(path: pathlib.Path, kind: str) -> str:
    """Why this is not the file asked for; "" when it is."""
    with open(path, "rb") as f:
        head = f.read(2048)
    low = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if kind == "page":                    # the one time a web page IS what was asked for: but not a refusal page
        if not (low.startswith((b"<!doctype html", b"<html")) or b"<html" in low):
            return "what came back is not a web page"
        page = path.read_bytes().lower()
        return "a refusal page came back, not the page" if UNDECLARED.encode() in page or RATE_PAGE.encode() in page else ""
    if kind == "zip" and head.startswith(b"PK"):
        return "" if zipfile.is_zipfile(path) else "what came back is a broken zip file"
    if low.startswith((b"<!doctype", b"<html", b"<?xml", b"<head", b"<body")) or b"<html" in low:
        return "a web page came back, not the file"
    if kind == "zip":
        return "what came back is not a zip file"
    if not low.startswith((b"{", b"[")):
        return "what came back is not JSON"
    try:                                  # a few MB at most: a file cut short must not pass as a whole one
        json.loads(path.read_bytes())
    except ValueError:
        return "what came back is not whole JSON"
    return ""


def unpacked(raw: bytes, coding: str) -> bytes:
    """A refusal page as text bytes, whether or not it came compressed (this file
    asks for gzip, and urllib unpacks nothing). What cannot be unpacked is given back."""
    try:
        if "gzip" in coding or raw[:2] == b"\x1f\x8b":
            return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw)
        if "deflate" in coding:
            return zlib.decompressobj().decompress(raw)
    except zlib.error:
        pass
    return raw


class Sec:
    """One polite reader. `opener(url, headers, timeout)` is urllib's by default;
    the tests hand in their own, with their own clock."""

    def __init__(self, user_agent: str, *, opener=_open, sleep=time.sleep, clock=time.monotonic,
                 log: Callable[[str], None] = lambda s: None):
        self.ua, self.opener, self.sleep, self.clock, self.log = user_agent, opener, sleep, clock, log
        self.last: float | None = None
        self.requests = 0
        self.refused = 0
        self.undeclared = False

    def _pace(self) -> None:
        """Wait out what is left of the gap since the last answer ENDED (a download
        that took a minute must not be followed at once by the next request)."""
        if self.last is not None:
            wait = config.SEC_CHECK_MIN_GAP_S - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)

    def get(self, url: str, dest: pathlib.Path, kind: str, *, may_be_missing: bool = False,
            max_seconds: float | None = None) -> Fetched:
        """Download `url` to `dest`. A file that may not be published yet is tried
        twice, not four times, and its refusal does not count towards the limit.
        A file with a time limit (the one of over a gigabyte) is asked for ONCE:
        whatever goes wrong, a second download of that size is never started."""
        if not sec_address(url):
            raise ValueError("not an SEC address")            # a fault in this file, never data
        if self.undeclared:
            return Fetched(REFUSED, f"{NOT_ASKED}: the SEC does not accept the User-Agent")
        if self.refused >= config.SEC_CHECK_MAX_REFUSALS:
            return Fetched(REFUSED, f"{NOT_ASKED}: the SEC had refused {self.refused} files in this run")
        waits = (0, *config.SEC_CHECK_BACKOFF_S)
        if may_be_missing:
            waits = waits[:2]
        if max_seconds:
            waits = waits[:1]
        status, note = REFUSED, ""
        for attempt, wait in enumerate(waits, 1):
            if wait:
                self.log(f"  waiting {wait} s before try {attempt} ({note})")
                self.sleep(wait)
            self._pace()
            self.requests += 1
            try:
                status, note, final = self._once(url, dest, kind, max_seconds)
            finally:
                self.last = self.clock()
            if status == OK:
                return Fetched(OK, "", dest.stat().st_size)
            if final:
                break
        dest.unlink(missing_ok=True)
        if status == MISSING:
            return Fetched(MISSING, note)
        if not may_be_missing:
            self.refused += 1
        return Fetched(REFUSED, note)

    def _once(self, url, dest, kind, max_seconds) -> tuple[str, str, bool]:
        """(status, note, is that final?) for one request."""
        headers = {"User-Agent": self.ua, "Accept-Encoding": "gzip, deflate", "Accept": "*/*"}
        started = self.clock()
        try:
            resp = self.opener(url, headers, config.SEC_CHECK_TIMEOUT_S)
        except urllib.error.HTTPError as e:
            code = int(e.code)
            if code == 404:
                return MISSING, "HTTP 404", True
            try:
                coding = str((e.headers.get("Content-Encoding") if e.headers else "") or "").lower()
                page = unpacked(e.read(config.SEC_CHECK_ERROR_PAGE_BYTES) or b"", coding).lower()
            except Exception:  # noqa: BLE001
                page = b""
            if UNDECLARED.encode() in page:
                self.undeclared = True
                return REFUSED, (f"HTTP {code}: the SEC calls the request an undeclared automated tool, so it "
                                 f"does not accept the {UA_ENV} secret as it is"), True
            return REFUSED, f"HTTP {code}", code not in (403, 429) and code < 500
        except Exception as e:  # noqa: BLE001 -- only its type is ever said: its text can quote a header
            return REFUSED, f"no answer ({type(e).__name__})", False
        try:
            code = int(getattr(resp, "status", 200) or 200)
            if code != 200:
                return REFUSED, f"HTTP {code}", False
            coding = str(resp.headers.get("Content-Encoding") or "").lower()
            unpack = (zlib.decompressobj(16 + zlib.MAX_WBITS) if "gzip" in coding
                      else zlib.decompressobj() if "deflate" in coding else None)
            with open(dest, "wb") as f:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    f.write(unpack.decompress(chunk) if unpack else chunk)
                    if max_seconds and self.clock() - started > max_seconds:
                        return REFUSED, f"the download took longer than {max_seconds:.0f} s", True
                if unpack:
                    f.write(unpack.flush())
        except Exception as e:  # noqa: BLE001
            return REFUSED, f"the download broke off ({type(e).__name__})", False
        finally:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass
        wrong = looks_wrong(dest, kind)
        return (REFUSED, wrong, False) if wrong else (OK, "", True)


# --------------------------------------------------------------------------
# small tools: quarters, dates, numbers, tables
# --------------------------------------------------------------------------

def quarter_of(day: dt.date) -> str:
    return f"{day.year}q{(day.month - 1) // 3 + 1}"


def quarter_index(q: str) -> int:
    m = re.fullmatch(r"(\d{4})q([1-4])", q)
    if not m:
        raise ValueError("not a quarter")
    return int(m[1]) * 4 + int(m[2]) - 1


def quarter_name(index: int) -> str:
    return f"{index // 4}q{index % 4 + 1}"


def quarters(first: str, last: str) -> list[str]:
    return [quarter_name(i) for i in range(quarter_index(first), quarter_index(last) + 1)]


def quarter_end(q: str) -> dt.date:
    """The quarter's last day."""
    year, k = divmod(quarter_index(q) + 1, 4)
    return dt.date(year, 3 * k + 1, 1) - dt.timedelta(days=1)


_MONTHS = {m.upper(): i for i, m in enumerate(calendar.month_abbr) if m}
_DATE_SHAPES = (
    ("DD-MON-YYYY", re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})$"), lambda g: (int(g[2]), _MONTHS.get(g[1].upper(), 0), int(g[0]))),
    ("YYYY-MM-DD", re.compile(r"(\d{4})-(\d{2})-(\d{2})$"), lambda g: (int(g[0]), int(g[1]), int(g[2]))),
    ("YYYYMMDD", re.compile(r"(\d{4})(\d{2})(\d{2})$"), lambda g: (int(g[0]), int(g[1]), int(g[2]))),
    ("MM/DD/YYYY", re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})$"), lambda g: (int(g[2]), int(g[0]), int(g[1]))),
)


def read_date(text) -> tuple[dt.date | None, str]:
    """(the day, the shape it was written in); (None, "unreadable") for neither."""
    text = str(text or "").strip()
    if not text:
        return None, "blank"
    for name, shape, order in _DATE_SHAPES:
        m = shape.match(text)
        if m:
            try:
                return dt.date(*order(m.groups())), name
            except ValueError:
                return None, "unreadable"
    return None, "unreadable"


def number(text) -> float | None:
    try:
        value = float(str(text).strip().replace(",", ""))
    except ValueError:
        return None
    return value if value == value and abs(value) != float("inf") else None


def whole(text) -> int | None:
    text = str(text or "").strip()
    return int(text) if text.isdigit() else None


def percentile(values: list[float], p: float) -> float | None:
    """Straight-line between the two nearest ranks (numpy's default)."""
    xs = sorted(values)
    if not xs:
        return None
    k = (len(xs) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def months_between(first: dt.date, last: dt.date) -> int:
    return max(0, (last.year - first.year) * 12 + last.month - first.month + 1)


class Table:
    """A tab-separated member of a zip, read row by row and BY HEADER NAME."""

    def __init__(self, zf: zipfile.ZipFile, member: str):
        self._raw = zf.open(member)
        self._text = io.TextIOWrapper(self._raw, encoding="utf-8", errors="replace", newline="")
        self._rows = csv.reader(self._text, delimiter="\t", quoting=csv.QUOTE_NONE)
        self.header = [h.strip().lstrip("\ufeff") for h in next(self._rows, [])]
        self.where = {h.upper(): i for i, h in enumerate(self.header)}
        self.rows = self.ragged = 0

    def col(self, name: str) -> int | None:
        return self.where.get(name.upper())

    def missing(self, names: Iterable[str]) -> list[str]:
        return [c for c in names if c.upper() not in self.where]

    def __iter__(self):
        width = len(self.header)
        for row in self._rows:
            if not row:                   # a blank line
                continue
            self.rows += 1
            if len(row) != width and not (len(row) == width + 1 and row[-1] == ""):
                self.ragged += 1          # a stray tab or line break: its columns cannot be trusted
                continue
            yield row

    def close(self) -> None:
        self._text.close()


def members_by_name(zf: zipfile.ZipFile, ending: str) -> dict[str, str]:
    """{TABLE NAME: member} for the members with this ending, whatever folder or case."""
    out = {}
    for member in zf.namelist():
        base = member.rsplit("/", 1)[-1]
        if base.lower().endswith(ending):
            out[base[: -len(ending)].upper()] = member
    return out


# --------------------------------------------------------------------------
# the scanner's NASDAQ list, and the SEC's ticker file
# --------------------------------------------------------------------------

def load_universe(path: pathlib.Path) -> tuple[list[str], str]:
    """(the list's symbols, when it was saved)."""
    doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    items = doc.get("items") if isinstance(doc, dict) else doc
    symbols = sorted({str(i.get("symbol") or "").strip().upper() for i in items or [] if isinstance(i, dict)} - {""})
    if not symbols:
        raise ValueError("no symbols")
    return symbols, str(doc.get("saved_at") or "")[:10] if isinstance(doc, dict) else ""


def read_tickers(path: pathlib.Path) -> tuple[dict[str, int], dict[str, str], list[str]]:
    """({TICKER: cik}, {TICKER: exchange}, the fields that are not there)."""
    doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    cik_of, exchange_of = {}, {}
    if isinstance(doc, dict) and isinstance(doc.get("fields"), list) and isinstance(doc.get("data"), list):
        where = {str(f).lower(): i for i, f in enumerate(doc["fields"])}
        lost = [f for f in ("cik", "ticker") if f not in where]
        if lost:
            return {}, {}, lost
        for row in doc["data"]:
            if not isinstance(row, list) or len(row) <= max(where["cik"], where["ticker"]):
                continue
            ticker, cik = str(row[where["ticker"]] or "").strip().upper(), whole(row[where["cik"]])
            if ticker and cik is not None:
                cik_of.setdefault(ticker, cik)
                if "exchange" in where and len(row) > where["exchange"]:
                    exchange_of.setdefault(ticker, str(row[where["exchange"]] or "none"))
        return cik_of, exchange_of, [] if "exchange" in where else ["exchange"]
    if isinstance(doc, dict) and doc and all(isinstance(v, dict) for v in doc.values()):   # company_tickers.json
        for row in doc.values():
            ticker, cik = str(row.get("ticker") or "").strip().upper(), whole(row.get("cik_str"))
            if ticker and cik is not None:
                cik_of.setdefault(ticker, cik)
        return cik_of, {}, [] if cik_of else ["cik_str", "ticker"]
    return {}, {}, ["fields", "data"]


class Names:
    """The scanner's NASDAQ list, and each name's CIK where the SEC's file gives one."""

    def __init__(self, symbols: list[str], cik_of: dict[str, int] | None = None):
        self.symbols = set(symbols)
        self.cik = {s: cik_of[s] for s in symbols if cik_of and s in cik_of}
        self.of_cik: dict[int, list[str]] = collections.defaultdict(list)
        for s, c in sorted(self.cik.items()):
            self.of_cik[c].append(s)
        self.has_ciks = bool(cik_of)


_NO_SYMBOL = {"NONE", "NULL", "NIL", "NOTAPPLICABLE"}
_EXCHANGES = {"NASDAQ", "NYSE", "NYSEAMERICAN", "NYSEMKT", "AMEX", "OTC", "OTCQB", "OTCQX", "OTCBB", "TSX", "CBOE"}
_ALSO_A_TICKER = {"CBOE"}                 # Cboe Global Markets trades under its exchange's name
_JOINS = {"AND", "OR"}                    # "AAA and BBB"; a cell that says only "OR" is Osisko's ticker


def symbol_tokens(raw, known: Iterable[str] = ()) -> list[str]:
    """The tickers typed in one ISSUERTRADINGSYMBOL cell: upper case, exchange
    prefixes and class marks taken off, "NONE" and its cousins dropped.

    Three kinds of word can be a ticker or not, and the cell decides:
    a joining word (AND, OR) is dropped only BETWEEN two others; an exchange's
    name is dropped as a prefix ("NYSE: ABC", "NASDAQ ABC") and, standing alone,
    is a ticker only if it is one (CBOE, or a name in `known`); "N/A" and "N.A."
    are never a ticker, and a bare "NA" is read as "not applicable" (non-traded
    companies type it all the time) unless `known`, the scanner's list, holds a
    name NA."""
    text = str(raw or "").upper().strip().strip("\"'[](){} ")
    typed = [p for p in re.split(r"[,;\s]+", text) if p]
    alone, out = len(typed) == 1, []
    for i, word in enumerate(typed):
        part = re.sub(r"[^A-Z0-9]", "", word.split(":")[-1])
        if not part or part in _NO_SYMBOL:
            continue
        if part in _JOINS and 0 < i < len(typed) - 1:
            continue
        if part == "NA" and not (alone and word == "NA" and part in known):
            continue
        if part in _EXCHANGES and not (alone and ":" not in word and (part in _ALSO_A_TICKER or part in known)):
            continue
        if part not in out:
            out.append(part)
    return out


# --------------------------------------------------------------------------
# A. insiders' purchases
# --------------------------------------------------------------------------

INSIDER_NEEDS = {
    "SUBMISSION": ("ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERTRADINGSYMBOL"),
    "REPORTINGOWNER": ("ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"),
    "NONDERIV_TRANS": ("ACCESSION_NUMBER", "SECURITY_TITLE", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES",
                       "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"),
}
PLAN_FLAG = "AFF10B5ONE"                  # the 10b5-1 box, on the form since April 2023
_FLAGGED = {"1", "TRUE", "Y", "YES", "X"}
FUNNEL = (
    ("submissions", "filings of any form (3, 4, 5 and their amendments)"),
    ("form4", "Form 4 filings (not 4/A)"),
    ("lines_form4", "Table I lines on those"),
    ("code_p", "... with TRANS_CODE P (an open-market or private purchase)"),
    ("acquired", "... and acquired (A)"),
    ("priced", "... and shares above 0 and price above 0"),
    ("common", "... and a title that reads as common or ordinary shares"),
    ("in_time", f"... and bought 0 to {config.SEC_CHECK_MAX_FILING_LAG_DAYS} calendar days before the filing"),
    ("filings_in_time", "filings holding at least one such line"),
    ("filings_officer", "... with an owner who is an Officer or a Director"),
    ("filings_qualifying", "... and not flagged as a 10b5-1 plan (where the box exists): QUALIFYING FILINGS"),
)
PROBLEMS = (
    ("symbol_blank", "qualifying filings with a blank or NONE ticker"),
    ("symbol_several", "qualifying filings with several tickers in the one cell"),
    ("issuer_cik_unreadable", "qualifying filings whose issuer CIK is not a number"),
    ("p_on_amendments", "code-P lines on amendments (4/A), left out"),
    ("p_not_acquired", "code-P lines not marked acquired (A)"),
    ("price_zero_or_blank", "code-P acquired lines with a price of zero or blank"),
    ("shares_zero_or_blank", "code-P acquired lines with shares of zero or blank"),
    ("title_not_common", "priced purchase lines whose title is not common or ordinary shares"),
    ("trans_date_unreadable", "common-share purchase lines with a trade date that cannot be read"),
    ("filing_date_unreadable", "... with a filing date that cannot be read"),
    ("bought_after_filing", "... dated AFTER the filing"),
    ("bought_long_before", f"... dated more than {config.SEC_CHECK_MAX_FILING_LAG_DAYS} days before the filing"),
    ("year_typo", f"... of those, with a trade year before {config.SEC_CHECK_YEAR_TYPO_BEFORE}"),
    ("no_officer_or_director", "filings in time with no Officer or Director among the owners"),
    ("plan_flagged", "officer or director filings flagged as a 10b5-1 plan, left out"),
)


class Filing(NamedTuple):
    issuer: int                  # ISSUERCIK
    day: dt.date                 # FILING_DATE
    owners: frozenset            # the Officers and Directors on it, by RPTOWNERCIK
    usd: float                   # shares x price over its qualifying lines
    symbol: str                  # ISSUERTRADINGSYMBOL as typed
    accession: str


class Form(NamedTuple):
    """The same filing as the exam's list needs it. `filers` are keys to tell people
    apart while this program runs; they are swapped for plain numbers before
    anything is written."""
    issuer: int
    day: dt.date
    accession: str
    filers: tuple                # (key, ticked as Officer or Director?) for EVERY owner on it, in the file's order
    lines: tuple                 # (trade day, shares, price) of its qualifying lines, in the file's order


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", str(text).lower()))


def is_common(title) -> bool:
    """Does a SECURITY_TITLE read as common or ordinary shares?"""
    words = _words(title)
    return bool(words & set(config.SEC_CHECK_COMMON_WORDS)) and not words & set(config.SEC_CHECK_NOT_COMMON_WORDS)


def read_insider_quarter(path: pathlib.Path) -> dict:
    """One quarter's zip: what is in it, the funnel, the qualifying filings."""
    q = {"tables": [], "headers": {}, "rows": {}, "ragged": {}, "missing": {}, "flag_tables": [],
         "dates": collections.Counter(), "funnel": collections.Counter(), "problems": collections.Counter(),
         "titles_out": collections.Counter(), "flag_values": collections.Counter(), "filings": [], "forms": []}
    funnel, problems = q["funnel"], q["problems"]
    with zipfile.ZipFile(path) as zf:
        members = members_by_name(zf, ".tsv")
        q["tables"] = sorted(members)
        tables: dict[str, Table] = {}
        try:
            for name, member in members.items():
                t = Table(zf, member)
                if PLAN_FLAG in t.where:
                    q["flag_tables"].append(name)
                if name in INSIDER_NEEDS:
                    tables[name], q["headers"][name] = t, t.header
                else:
                    t.close()
            for name, needs in INSIDER_NEEDS.items():
                lost = tables[name].missing(needs) if name in tables else ["(the table itself)"]
                if lost:
                    q["missing"][name] = lost
            if q["missing"]:
                return q

            # every filing: its form, issuer and day
            t = tables["SUBMISSION"]
            acc, day, form, cik, sym, flag = (t.col(c) for c in (*INSIDER_NEEDS["SUBMISSION"], PLAN_FLAG))
            form4: dict[str, tuple] = {}
            amended: set[str] = set()
            for row in t:
                funnel["submissions"] += 1
                kind = row[form].strip().upper()
                if kind == "4":
                    funnel["form4"] += 1
                    marked = row[flag].strip().upper() if flag is not None else ""
                    if flag is not None:
                        q["flag_values"][marked[:12] or "(blank)"] += 1
                    form4[row[acc]] = (row[cik], row[day], row[sym], marked in _FLAGGED)
                elif kind == "4/A":
                    funnel["form4a"] += 1
                    amended.add(row[acc])

            # Table I: one line a transaction
            t = tables["NONDERIV_TRANS"]
            acc, title, tday, code, shares, price, acq, flag = (
                t.col(c) for c in (*INSIDER_NEEDS["NONDERIV_TRANS"], PLAN_FLAG))
            lines: dict[str, list] = collections.defaultdict(list)
            filed: dict[str, dt.date | None] = {}
            for row in t:
                a = row[acc]
                sub = form4.get(a)
                if sub is None:
                    if a in amended and row[code].strip().upper() == "P":
                        problems["p_on_amendments"] += 1
                    continue
                funnel["lines_form4"] += 1
                if row[code].strip().upper() != "P":
                    continue
                funnel["code_p"] += 1
                if row[acq].strip().upper() != "A":
                    problems["p_not_acquired"] += 1
                    continue
                funnel["acquired"] += 1
                count, paid = number(row[shares]), number(row[price])
                if not (count is not None and count > 0):
                    problems["shares_zero_or_blank"] += 1
                if not (paid is not None and paid > 0):
                    problems["price_zero_or_blank"] += 1
                if not (count is not None and count > 0 and paid is not None and paid > 0):
                    continue
                funnel["priced"] += 1
                if not is_common(row[title]):
                    problems["title_not_common"] += 1
                    q["titles_out"][" ".join(row[title].upper().split())[:48] or "(blank)"] += 1
                    continue
                funnel["common"] += 1
                bought, shape = read_date(row[tday])
                q["dates"]["TRANS_DATE " + shape] += 1
                if a not in filed:
                    filed[a], shape = read_date(sub[1])
                    q["dates"]["FILING_DATE " + shape] += 1
                if bought is None:
                    problems["trans_date_unreadable"] += 1
                    continue
                if filed[a] is None:
                    problems["filing_date_unreadable"] += 1
                    continue
                lag = (filed[a] - bought).days
                if lag < 0:
                    problems["bought_after_filing"] += 1
                    continue
                if lag > config.SEC_CHECK_MAX_FILING_LAG_DAYS:
                    problems["bought_long_before"] += 1
                    problems["year_typo"] += bought.year < config.SEC_CHECK_YEAR_TYPO_BEFORE
                    continue
                funnel["in_time"] += 1
                marked = flag is not None and row[flag].strip().upper() in _FLAGGED
                if flag is not None:
                    q["flag_values"][row[flag].strip().upper()[:12] or "(blank)"] += 1
                lines[a].append((count * paid, marked, (bought, count, paid)))
            funnel["filings_in_time"] = len(lines)

            # who filed: the Officers and Directors for the counts, everybody for the exam's list
            t = tables["REPORTINGOWNER"]
            acc, owner, role = (t.col(c) for c in INSIDER_NEEDS["REPORTINGOWNER"])
            insiders: dict[str, set] = collections.defaultdict(set)
            filers: dict[str, dict] = collections.defaultdict(dict)
            for row in t:
                a = row[acc]
                if a in lines:
                    what, who = row[role].lower(), row[owner].strip().lstrip("0")
                    ticked = "officer" in what or "director" in what
                    if ticked:
                        insiders[a].add(who or "0")
                    key = who or f"nobody named on {a}"           # a blank is never the same person as another form's blank
                    filers[a][key] = filers[a].get(key, False) or ticked

            for a, bought in lines.items():
                if not insiders[a]:
                    problems["no_officer_or_director"] += 1
                    continue
                funnel["filings_officer"] += 1
                raw_cik, _day, symbol, plan = form4[a]
                kept = [(usd, trade) for usd, marked, trade in bought if not marked]
                if plan or not kept:
                    problems["plan_flagged"] += 1
                    continue
                funnel["filings_qualifying"] += 1
                funnel["lines_qualifying"] += len(kept)
                tokens = symbol_tokens(symbol)
                problems["symbol_blank"] += not tokens
                problems["symbol_several"] += len(tokens) > 1
                issuer = whole(raw_cik)
                if issuer is None:
                    problems["issuer_cik_unreadable"] += 1
                    continue
                q["filings"].append(Filing(issuer, filed[a], frozenset(insiders[a]), sum(usd for usd, _ in kept), symbol, a))
                q["forms"].append(Form(issuer, filed[a], a, tuple(filers[a].items()), tuple(trade for _, trade in kept)))
        finally:
            for name, t in tables.items():
                q["rows"][name], q["ragged"][name] = t.rows, t.ragged
                t.close()
    return q


def cluster_signals(filings: Iterable[Filing], *, people: int, floor: float,
                    window: int | None = None, quiet: int | None = None) -> list[dict]:
    """The draft rule's signals. On filing day D a company signals when at least
    `people` different Officers or Directors have qualifying filings on D or in
    the `window` calendar days before it and those filings add up to `floor`
    dollars or more. Then nothing for that company for `quiet` calendar days."""
    window = config.SEC_CHECK_CLUSTER_WINDOW_DAYS if window is None else window
    quiet = config.SEC_CHECK_CLUSTER_QUIET_DAYS if quiet is None else quiet
    by_issuer: dict[int, list[Filing]] = collections.defaultdict(list)
    for f in filings:
        by_issuer[f.issuer].append(f)
    out = []
    for issuer, theirs in sorted(by_issuer.items()):
        last = None
        for day in sorted({f.day for f in theirs}):
            if last is not None and (day - last).days <= quiet:
                continue
            near = [f for f in theirs if 0 <= (day - f.day).days <= window]
            who = set().union(*(f.owners for f in near))
            usd = sum(f.usd for f in near)
            if len(who) >= people and usd >= floor:
                out.append({"issuer": issuer, "day": day, "people": len(who), "usd": usd, "filings": len(near)})
                last = day
    return out


def count_signals(signals: list[dict], first: dt.date, late: dt.date) -> dict:
    kept = [s for s in signals if s["day"] >= first]
    return {"total": len(kept),
            "by_year": dict(sorted(collections.Counter(s["day"].year for s in kept).items())),
            "months": len({(s["day"].year, s["day"].month) for s in kept}),
            "early": sum(s["day"] < late for s in kept), "late": sum(s["day"] >= late for s in kept),
            "one_joint_filing": sum(s["filings"] == 1 for s in kept)}


#: The four counts printed side by side. The first is the draft rule; the second is its fallback, named beforehand.
VARIANTS = (
    ("rule", f"{config.SEC_CHECK_CLUSTER_PEOPLE}+ people, US${config.SEC_CHECK_CLUSTER_MIN_USD:,}+",
     config.SEC_CHECK_CLUSTER_PEOPLE, config.SEC_CHECK_CLUSTER_MIN_USD),
    ("fallback", f"{config.SEC_CHECK_CLUSTER_PEOPLE}+ people, no floor", config.SEC_CHECK_CLUSTER_PEOPLE, 0),
    ("one_floor", f"1+ person, US${config.SEC_CHECK_CLUSTER_MIN_USD:,}+", 1, config.SEC_CHECK_CLUSTER_MIN_USD),
    ("one", "1+ person, no floor", 1, 0),
)


def match_filings(filings: list[Filing], names: Names) -> dict:
    """Issuer-days, and how they land on the list by ticker as typed and by CIK."""
    days: dict[tuple, set] = collections.defaultdict(set)
    for f in filings:
        days[(f.issuer, f.day)].add(f.symbol)
    out = collections.Counter(issuer_days=len(days))
    for (issuer, _day), typed in days.items():
        tokens = [t for raw in typed for t in symbol_tokens(raw, names.symbols)]
        out["two_tickers_one_day"] += len(set(tokens)) > 1
        by_symbol = next((t for t in tokens if t in names.symbols), None)
        by_cik = names.of_cik.get(issuer)
        out["by_symbol"] += by_symbol is not None
        out["by_cik"] += bool(by_cik)
        out["both"] += by_symbol is not None and bool(by_cik)
        out["symbol_only"] += by_symbol is not None and not by_cik
        out["cik_only"] += by_symbol is None and bool(by_cik)
        out["disagree"] += by_symbol is not None and bool(by_cik) and by_symbol not in by_cik
    return dict(out)


class _Links(html.parser.HTMLParser):
    """The address of every link on a page, in the page's order."""

    def __init__(self):
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.found += [value for name, value in attrs if name == "href" and value]


def names_quarter(file_name: str, quarter: str) -> bool:
    """Is this file name this quarter's insider zip? 2026q2, 2026Q2, 2026-q2, 2026_q2 and q22026 all say 2026 Q2."""
    low, (year, k) = file_name.lower(), quarter.split("q")
    return (low.endswith(".zip") and "345" in low
            and re.search(rf"(?<!\d){year}[-_. ]?q{k}(?!\d)|q{k}[-_. ]?{year}(?!\d)", low) is not None)


def links_to(page: str, quarter: str) -> tuple[list[str], int]:
    """(the SEC addresses of this quarter's file on the page, in the page's order; how many
    links to it lead to another website or are not https, and so are not followed)."""
    reader = _Links()
    reader.feed(page)
    good, elsewhere = [], 0
    for href in reader.found:
        try:
            url = urllib.parse.urldefrag(urllib.parse.urljoin(config.SEC_CHECK_INSIDER_PAGE, href.strip())).url
            parts = urllib.parse.urlsplit(url)
            if not names_quarter(urllib.parse.unquote(parts.path).rsplit("/", 1)[-1], quarter):
                continue
            ours = sec_address(url) and parts.netloc.lower() in config.SEC_CHECK_HOSTS      # no port, no log-in part
        except ValueError:                # not an address at all
            continue
        url = urllib.parse.quote(url, safe="%/:=&?~+!$,;'@()*[]")
        if not ours:
            elsewhere += 1
        elif url not in good:
            good.append(url)
    return good, elsewhere


class InsiderPage:
    """The SEC's own page of the insider files. Fetched once a run, and only when a
    quarter is not at its usual address."""

    def __init__(self, run: Run, fetch, work: pathlib.Path):
        self.run, self.fetch, self.dest = run, fetch, work / "insider_page.html"
        self.text: str | None = None
        self.note = ""                    # why it could not be read

    def read(self) -> bool:
        if self.text is None and not self.note:
            got = self.fetch(config.SEC_CHECK_INSIDER_PAGE, self.dest, "page", may_be_missing=True)
            self.run.log(f"  the SEC's page of these files: {got.status} {got.note}".rstrip())
            if got.status == OK:
                self.text = self.dest.read_text(encoding="utf-8", errors="replace")
            else:
                self.note = got.note or got.status
            self.dest.unlink(missing_ok=True)
        return self.text is not None

    def look_up(self, quarter: str, first: Fetched, dest: pathlib.Path, recent: bool) -> tuple[Fetched, str, bool, str]:
        """(the answer, the address the file came from, does the page list the quarter?, what the page
        said) for a quarter whose usual address gave `first`, an HTTP 404."""
        if not self.read():
            return first, "", False, f"the SEC's page of these files could not be read ({self.note})"
        found, elsewhere = links_to(self.text, quarter)
        others = [u for u in found if u != config.SEC_CHECK_INSIDER_URL.format(quarter=quarter)]
        if elsewhere:
            self.run.log(f"  {quarter}: {elsewhere} links on that page lead away from {config.SEC_CHECK_HOSTS[0]}: not followed")
        got = first
        for url in others:
            self.run.log(f"  {quarter}: that page gives another address: {url}")
            answer = self.fetch(url, dest, "zip", may_be_missing=recent)
            self.run.log(f"  {quarter}: {answer.status} {answer.note} {mb(answer.size)} MB".rstrip())
            if answer.status == OK:
                return answer, url, True, ""
            if answer.status != MISSING:
                got = answer
        if others:
            said = "the SEC's page of these files gives another address, and that one did not give the file either"
        elif found:
            said = "the SEC's page of these files gives the same address"
        elif elsewhere:
            said = "the SEC's page of these files links to it on another website, which this check does not ask"
        else:
            said = "the SEC's page of these files has no link to it"
        return got, "", bool(found or elsewhere), said


def part_a(run: Run, fetch, work: pathlib.Path, names: Names, today: dt.date) -> dict:
    """Download each quarter, read it, drop it. Returns what part D needs."""
    run.say("## A. Insiders' purchases (Insider Transactions Data Sets)")
    run.say()
    first, late = dt.date.fromisoformat(config.SEC_CHECK_FROM), dt.date.fromisoformat(config.SEC_CHECK_LATE_FROM)
    current = quarter_index(quarter_of(today))
    rows, read, filings = [], [], []
    funnel, problems, titles, dates, flags = (collections.Counter() for _ in range(5))
    headers: dict[str, list[str]] = {}
    changes, flag_first, ended, gone, fetched = [], None, "", 0, 0
    lost_columns: dict[str, list[str]] = {}
    refused_recent: list[str] = []
    page, forms = InsiderPage(run, fetch, work), []
    why: dict[str, str] = {}              # every quarter that gave nothing to read, and why
    excused: set[str] = set()             # ... those of them that are not out yet, as far as can be told
    pending: dict[str, tuple[str, str]] = {}  # recent 404s: missing or not out yet? Told once the later ones were tried
    moved: dict[str, str] = {}            # quarters found through the SEC's page, and where
    gaps: list[str] = []                  # what is said of a file that is plainly missing
    newest_out = -1                       # the newest quarter whose file is known to be out
    wanted = quarters(config.SEC_CHECK_INSIDER_FIRST, quarter_name(current))

    def not_there(quarter: str, note: str, because: str, said: str) -> None:
        """A file that should be there and is not."""
        rows.append((quarter, "-", note, "", "", "", "", "", ""))
        run.not_whole(f"insider file {quarter} is missing")
        why[quarter] = f"{note}; {said}" if said else note
        if because:
            gaps.append(f"**MISSING** {quarter}: {note}, and {because}. Its address may have changed"
                        + (f": {said}." if said else "."))

    for quarter in wanted:
        recent = current - quarter_index(quarter) < config.SEC_CHECK_RECENT_QUARTERS
        dest = work / f"{quarter}_form345.zip"
        got = fetch(config.SEC_CHECK_INSIDER_URL.format(quarter=quarter), dest, "zip", may_be_missing=recent)
        run.log(f"  {quarter}: {got.status} {got.note} {mb(got.size)} MB".rstrip())
        since_end = (today - quarter_end(quarter)).days          # below 1: the quarter is not over, so no file can exist
        listed, said = False, ""
        if got.status == MISSING and since_end > 0:
            got, address, listed, said = page.look_up(quarter, got, dest, recent)
            if address:
                moved[quarter] = address
        if got.status == OK or listed:
            newest_out = quarter_index(quarter)
        if got.status != OK:
            if since_end <= 0:
                excused.add(quarter)
            if got.note.startswith(NOT_ASKED):
                ended = f"Stopped at {quarter}: {got.note}."
                run.unfetched.append(f"insider {quarter}: {got.note}")
                run.not_whole(f"the insider files from {quarter} on were not fetched")
                why.update((later, got.note) for later in wanted[wanted.index(quarter):])
                break
            if got.status == MISSING:
                if read and since_end <= config.SEC_CHECK_OUT_BY_DAYS and not listed:
                    pending[quarter] = got.note, said         # only a 404 can say "not published yet"
                    continue
                gone += 1
                not_there(quarter, got.note, "" if not read else "the SEC's page lists it, so it is out" if listed else
                          f"the quarter ended {since_end} days ago, so its file should be out", said)
                if gone >= config.SEC_CHECK_MAX_MISSING_IN_A_ROW and not read:
                    ended = (f"{gone} files answered HTTP 404 before any was read: the address pattern may "
                             "have changed.")
                    why.update((later, f"{NOT_ASKED}: {ended}") for later in wanted[wanted.index(quarter) + 1:])
                    break
            else:                                             # a refusal is never read as the end of the series
                rows.append((quarter, "-", got.note, "", "", "", "", "", ""))
                why[quarter] = got.note
                run.unfetched.append(f"insider {quarter}: {got.note}")
                run.not_whole(f"insider file {quarter} could not be fetched")
                if recent:
                    refused_recent.append(quarter)
            continue
        fetched += 1
        try:
            q = read_insider_quarter(dest)
        except (zipfile.BadZipFile, OSError, EOFError, zlib.error, UnicodeError) as e:
            rows.append((quarter, mb(got.size), f"could not be read ({type(e).__name__})", "", "", "", "", "", ""))
            why[quarter] = f"could not be read ({type(e).__name__})"
            run.not_whole(f"insider file {quarter} could not be read")
            continue
        finally:
            dest.unlink(missing_ok=True)
        for table, header in q["headers"].items():
            if table not in headers:
                headers[table] = header
            elif header != headers[table]:
                more = [c for c in header if c not in headers[table]]
                less = [c for c in headers[table] if c not in header]
                changes.append(f"{quarter} {table}: " + "; ".join(
                    x for x in ("added " + ", ".join(more) if more else "", "dropped " + ", ".join(less) if less else "",
                                "" if more or less else "the order changed") if x))
                headers[table] = header
        if q["flag_tables"] and flag_first is None:
            flag_first = (quarter, sorted(q["flag_tables"]))
        if q["missing"]:
            for table, lost in q["missing"].items():
                lost_columns.setdefault(f"{table}: {', '.join(lost)}", []).append(quarter)
            rows.append((quarter, mb(got.size), "columns missing (below)", "", "", "", "", "", ""))
            run.not_whole(f"insider file {quarter} lacks a column the rule needs")
            why[quarter] = "lacks a column the rule needs"
            continue
        read.append(quarter)
        filings += q["filings"]
        forms += q["forms"]
        for total, part in ((funnel, q["funnel"]), (problems, q["problems"]), (titles, q["titles_out"]),
                            (dates, q["dates"]), (flags, q["flag_values"])):
            total.update(part)
        ragged = sum(q["ragged"].values())
        rows.append((quarter, mb(got.size), n(q["funnel"]["submissions"]), n(q["funnel"]["form4"]),
                     n(q["funnel"]["code_p"]), n(q["funnel"]["filings_qualifying"]),
                     n(len({(f.issuer, f.day) for f in q["filings"]})),
                     ", ".join(sorted(q["flag_tables"])) or "no", n(ragged) if ragged else "0"))

    # a recent 404 with a later quarter out is a missing file; with nothing later out it is "not published yet"
    waiting = [quarter for quarter in pending if quarter_index(quarter) > newest_out]
    for quarter, (note, said) in pending.items():
        if quarter not in waiting:
            not_there(quarter, note, "a later quarter's file is out", said)
    if waiting:
        before = quarter_name(quarter_index(waiting[0]) - 1)
        over = [quarter for quarter in waiting if quarter_end(quarter) < today]
        notes = ("" if f"insider file {before} is missing" in run.partial else f"The series ends at {before}: ")
        notes += f"{waiting[0]} gave {pending[waiting[0]][0]}" + "".join(f", and so did {q}" for q in waiting[1:]) + ". "
        notes += ("A quarter's file comes out some weeks after the quarter ends, so this is expected for the newest "
                  "one or two.")
        if over and page.note:
            notes += (f" The SEC's page of these files could not be read ({page.note}), so it cannot be told whether "
                      f"{' and '.join(over)} is out at another address.")
        ended = notes + (" " + ended if ended else "")
        for quarter in waiting:
            note, said = pending[quarter]
            if quarter not in over:
                why[quarter] = f"{note}; the quarter is not over"
            elif page.note:                                   # with the page unread nobody can say it is not out
                why[quarter] = f"{note}; {said}"
            else:
                why[quarter] = f"{note}; not out yet: {said}"
                excused.add(quarter)
    rows.sort(key=lambda row: row[0])

    out = {"quarters_read": read, "signals": {}, "read": bool(read), "filings": len(filings), "fetched": fetched,
           "forms": forms, "missing": sorted(why.items()), "whole": set(why) <= excused}
    run.say(f"Address: {config.SEC_CHECK_INSIDER_URL.format(quarter='YYYYqN')}")
    run.say(f"Quarters read: {len(read)}" + (f" ({read[0]} to {read[-1]})." if read else "."))
    if ended:
        run.say(ended)
    for quarter, address in moved.items():
        run.say(f"{quarter} was not at that address (HTTP 404). The SEC's page of these files "
                f"({config.SEC_CHECK_INSIDER_PAGE}) gives another, and it came from there: {address}")
    for gap in gaps:
        run.say(gap)
    if refused_recent:
        run.say(f"**COULD NOT FETCH** {', '.join(refused_recent)}: refused, not HTTP 404, so it cannot be told "
                "whether the file is out yet. The counts below may be a quarter or two short at the newest end.")
    run.say()
    run.table(["quarter", "zip MB", "filings", "Form 4", "code-P lines", "qualifying filings", "issuer-days",
               "10b5-1 column in", "ragged rows"], rows)
    run.say()
    for miss, where in lost_columns.items():
        run.say(f"- **COLUMN NOT FOUND** {miss} ({where[0]}" + (f" to {where[-1]}, {len(where)} quarters" if len(where) > 1 else "") + ")")
    if lost_columns:
        run.say()
    if headers:
        run.say("**The tables' columns** (first quarter read; changes after it are listed below):")
        run.say()
        for table in INSIDER_NEEDS:
            if table in headers or table in {m.split(":")[0] for m in lost_columns}:
                run.say(f"- {table}: " + (", ".join(headers.get(table) or []) or "(not in the zip)"))
        run.say()
    for change in changes:
        run.say(f"- header change, {change}")
    run.say("- 10b5-1 column (" + PLAN_FLAG + "): " + (
        f"first seen in {flag_first[0]}, in {', '.join(flag_first[1])}. Values seen: "
        + ", ".join(f"{k} x{n(v)}" for k, v in flags.most_common(6)) if flag_first
        else "not seen in any quarter read") + ".")
    run.say("- Date shapes found: " + (", ".join(f"{k} x{n(v)}" for k, v in sorted(dates.items())) or "none read") + ".")
    run.say()
    if not read:
        run.say("**Nothing could be counted for the insiders' rule.**")
        run.say()
        run.counts["insider"] = {"quarters_read": [], "rows": rows, "files_fetched": fetched}
        return out

    run.say("**The funnel** (all quarters read, every US issuer):")
    run.say()
    run.table(["step", "count"], [(words, n(funnel[key])) for key, words in FUNNEL])
    run.say()
    matched = match_filings(filings, names)
    days = matched["issuer_days"]
    run.say(f"**Issuer-days** (a company on a filing day, qualifying filings only): {n(days)}.")
    run.say()
    run.table(["landing on the scanner's NASDAQ list", "issuer-days", "share"], [
        ("by the ticker as typed (ISSUERTRADINGSYMBOL, tidied)", n(matched.get("by_symbol", 0)), pct(matched.get("by_symbol", 0), days)),
        ("by the company number (ISSUERCIK, through the SEC's ticker file)",
         n(matched.get("by_cik", 0)) if names.has_ciks else "could not be done", pct(matched.get("by_cik", 0), days) if names.has_ciks else ""),
        ("by both", n(matched.get("both", 0)), ""),
        ("by the ticker only", n(matched.get("symbol_only", 0)), ""),
        ("by the company number only", n(matched.get("cik_only", 0)), ""),
        ("by both, but to different names (they disagree)", n(matched.get("disagree", 0)),
         pct(matched.get("disagree", 0), matched.get("both", 0))),
    ])
    run.say()

    on_list = [f for f in filings if f.issuer in names.of_cik] if names.has_ciks else []
    typed = [f for f in filings if any(t in names.symbols for t in symbol_tokens(f.symbol, names.symbols))]
    judged = on_list if names.has_ciks else typed
    for key, _label, people, floor in VARIANTS:
        out["signals"][key] = count_signals(cluster_signals(judged, people=people, floor=floor), first, late)
    everyone = count_signals(cluster_signals(filings, people=VARIANTS[0][2], floor=VARIANTS[0][3]), first, late)
    by_ticker = count_signals(cluster_signals(typed, people=VARIANTS[0][2], floor=VARIANTS[0][3]), first, late)
    last_day = max(f.day for f in filings) if filings else today
    span = months_between(first, last_day)
    out["months_possible"] = span
    how = "by company number" if names.has_ciks else "by the ticker as typed (the SEC's ticker file could not be read)"
    run.say(f"**Cluster signals from {first.isoformat()} on the scanner's NASDAQ names** ({how}).")
    run.say(f"On filing day D, at least {config.SEC_CHECK_CLUSTER_PEOPLE} different officers or directors have "
            f"qualifying filings on D or in the {config.SEC_CHECK_CLUSTER_WINDOW_DAYS} calendar days before it, "
            f"together worth US${config.SEC_CHECK_CLUSTER_MIN_USD:,} or more; then no second signal for that "
            f"company for {config.SEC_CHECK_CLUSTER_QUIET_DAYS} calendar days.")
    run.say(f"The real rule will say 5 sessions and 60 sessions. {config.SEC_CHECK_CLUSTER_WINDOW_DAYS} and "
            f"{config.SEC_CHECK_CLUSTER_QUIET_DAYS} calendar days stand in for them, because this check reads no "
            "prices and so has no list of sessions. For the same reason no price typed on a form was checked "
            "against the market, and a share's price and turnover floors are not applied: the exam's count "
            "will be lower.")
    run.say()
    sig = out["signals"]
    years = sorted({y for v in sig.values() for y in v["by_year"]})
    run.table(["", *(label for _k, label, _p, _f in VARIANTS)], [
        ("**total**", *(n(sig[k]["total"]) for k, *_ in VARIANTS)),
        *((str(y), *(n(sig[k]["by_year"].get(y, 0)) for k, *_ in VARIANTS)) for y in years),
        (f"months with at least one (of {span})", *(n(sig[k]["months"]) for k, *_ in VARIANTS)),
        (f"early years ({first.year} to {late.year - 1})", *(n(sig[k]["early"]) for k, *_ in VARIANTS)),
        (f"late years ({late.year} on)", *(n(sig[k]["late"]) for k, *_ in VARIANTS)),
    ])
    run.say()
    run.say("- The first column is the rule in draft; the second is its fallback, named beforehand. The "
            "single-buyer columns are for scale only: no rule is planned on them.")
    run.say(f"- Of the rule's {n(sig['rule']['total'])} signals, {n(sig['rule']['one_joint_filing'])} come from one "
            "filing that names two or more officers or directors (a joint filing).")
    run.say(f"- The same rule over every US issuer, on the list or not: {n(everyone['total'])} signals. "
            f"On the list by the ticker as typed: {n(by_ticker['total'])}.")
    if not flag_first:
        run.say("- No quarter carried a 10b5-1 column, so no planned purchase was left out.")
    else:
        run.say(f"- The 10b5-1 box exists from {flag_first[0]} only, so the rule is a little stricter from then on.")
    run.say()
    run.say("**Data problems counted on the way:**")
    run.say()
    run.table(["problem", "count"], [(words, n(problems[key])) for key, words in PROBLEMS] + [
        ("issuer-days with two different tickers typed for one company", n(matched.get("two_tickers_one_day", 0)))])
    run.say()
    if titles:
        run.say("The titles most often turned away as not common shares: " + "; ".join(
            f"{t} x{n(c)}" for t, c in titles.most_common(12)) + ".")
        run.say()
    run.counts["insider"] = {
        "quarters_read": read, "funnel": dict(funnel), "problems": dict(problems), "matched": matched,
        "signals_on_list": sig, "signals_every_issuer": everyone, "signals_by_ticker": by_ticker,
        "months_possible": span, "plan_flag_first": flag_first, "date_shapes": dict(dates),
        "files_fetched": fetched, "refused_recent": refused_recent,
        "matched_by": "cik" if names.has_ciks else "ticker", "titles_out": dict(titles.most_common(12)),
        "from_the_page": moved, "missing": why}
    return out


# --------------------------------------------------------------------------
# the list of purchases, for the exam
# --------------------------------------------------------------------------

LIST_KIND, LIST_SCHEMA = "insider-lines", 1


def purchase_list(a: dict, tickers: list[list], made_at: str) -> tuple[dict, int]:
    """(the file the exam reads, how many forms came twice and were kept once).

    A form is in it when it is a Form 4, not flagged as a 10b5-1 plan, with an Officer
    or Director among its filers and at least one line that passed the whole funnel;
    only those lines are kept. EVERY filer of the form is listed, the fund that files
    with its partner too, as [number, 1 if ticked as Officer or Director else 0].
    Inside one company the filers are numbered 1, 2, 3 ... as they first appear, and
    a person keeps the number over all quarters. No name and no SEC number of a
    person is in it."""
    forms, seen, twice = [], set(), 0
    numbers: dict[int, dict[str, int]] = collections.defaultdict(dict)
    for f in sorted(a["forms"], key=lambda f: (f.issuer, f.day, f.accession)):
        if (f.issuer, f.accession) in seen:
            twice += 1
            continue
        seen.add((f.issuer, f.accession))
        known = numbers[f.issuer]
        forms.append([f.issuer, f.day.isoformat(), f.accession,
                      [[known.setdefault(key, len(known) + 1), int(ticked)] for key, ticked in f.filers],
                      [[day.isoformat(), shares, price] for day, shares, price in f.lines]])
    days = [form[1] for form in forms]
    return {"kind": LIST_KIND, "schema": LIST_SCHEMA, "made_at": made_at, "quarters": list(a["quarters_read"]),
            "first_filing": min(days, default=None), "last_filing": max(days, default=None), "whole": a["whole"],
            "missing": [list(m) for m in a["missing"]], "tickers": tickers, "forms": forms}, twice


def repeats(forms: list[list]) -> tuple[int, int]:
    """(lines with the trade day, shares and price of a line on an EARLIER form of the
    same company, forms left without a line once those are taken out). `forms` in the
    list's order. Two equal lines on one form are not a repeat."""
    lines = empty = 0
    company, before = None, set()
    for cik, _day, _accession, _filers, bought in forms:
        if cik != company:
            company, before = cik, set()
        here = [tuple(line) for line in bought]
        again = sum(line in before for line in here)
        lines += again
        empty += again == len(here)
        before.update(here)
    return lines, empty


def write_list(run: Run, path: pathlib.Path, doc: dict, twice: int) -> None:
    """Write the file whole or not at all, and say in the LOG what is in it (the report does not change)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with open(part, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as z:
        z.write(json.dumps(doc, separators=(",", ":"), allow_nan=False).encode("ascii"))
    os.replace(part, path)

    forms = doc["forms"]
    again, empty = repeats(forms)
    years = collections.Counter(form[1][:4] for form in forms)
    run.log()
    run.log("The list of purchases for the exam (counts only)")
    run.log(f"  quarters: {len(doc['quarters'])} read, {'the series is whole' if doc['whole'] else 'THE SERIES IS NOT WHOLE'}")
    for quarter, reason in doc["missing"]:
        run.log(f"  no file for {quarter}: {reason}")
    run.log(f"  forms: {n(len(forms))}, companies: {n(len({form[0] for form in forms}))}, "
            f"lines: {n(sum(len(form[4]) for form in forms))}, "
            f"filers (counted company by company): {n(len({(form[0], who) for form in forms for who, _ in form[3]}))}")
    run.log(f"  first filing day: {doc['first_filing'] or 'none'}, last filing day: {doc['last_filing'] or 'none'}")
    run.log("  forms by year: " + (", ".join(f"{year} {n(count)}" for year, count in sorted(years.items())) or "none"))
    run.log(f"  forms that list more than one filer: {n(sum(len(form[3]) > 1 for form in forms))}")
    run.log(f"  lines with the trade day, shares and price of a line on an earlier form of the same company: {n(again)}; "
            f"forms left without a line once those are taken out: {n(empty)}")
    if twice:
        run.log(f"  forms that came twice and were kept once: {n(twice)}")
    run.log(f"  tickers in the file: {n(len(doc['tickers']))}")
    run.log(f"  size of the file: {mb(path.stat().st_size)} MB")
    run.log("  five rows as an example (company number, filing day, number of filers, lines as day / shares / price):")
    for i in sorted({len(forms) * k // 5 for k in range(5)} if forms else ()):
        cik, day, _accession, filers, lines = forms[i]
        shown = "; ".join(f"{d} / {shares:g} / {price:g}" for d, shares, price in lines[:3])
        run.log(f"    {cik}, {day}, {len(filers)}, {shown}" + (f"; and {len(lines) - 3} more" if len(lines) > 3 else ""))
    run.log()


# --------------------------------------------------------------------------
# B. quarterly results
# --------------------------------------------------------------------------

SUB_NEEDS = ("adsh", "cik", "form", "period")
SUB_ALSO = ("filed", "accepted")
NUM_NEEDS = ("adsh", "tag", "ddate", "qtrs", "uom", "value")
NUM_ALSO = ("version", "coreg", "segments")
PROFIT_TAGS = ("NetIncomeLoss", "ProfitLoss")     # the first that the filing carries for BOTH periods (one tag,
                                                  # never one period from each); a doubled row is never passed over
ASSETS = "Assets"
PAIR = (
    ("clean", "a clean pair: one profit now, one a year before, one total assets"),
    ("no_profit", "no NetIncomeLoss or ProfitLoss for one quarter at either date"),
    ("no_now", "no profit for the quarter that ends at the filing's period"),
    ("no_year_ago", "no profit for the same quarter a year before"),
    ("no_assets", "no total assets at the period"),
    ("two_rows", "two or more rows where one was wanted"),
    ("assets_not_above_zero", "total assets not above zero"),
    ("jump_too_big", "a jump bigger than the company's assets (taken as an error)"),
    ("bad_period", "a period that is not a date"),
)


def year_before(day: dt.date) -> dt.date:
    """The same month end a year earlier (the files round a period to its month end)."""
    last = calendar.monthrange(day.year - 1, day.month)[1]
    return dt.date(day.year - 1, day.month, last if day.day == calendar.monthrange(day.year, day.month)[1]
                   else min(day.day, last))


def profit_jump(facts: dict) -> tuple[str, float | None, str]:
    """(which PAIR row, the jump S, the tag used) for one 10-Q's rows.
    S = (profit now - profit a year before) / total assets, all from the one filing."""
    tag = (next((t for t in PROFIT_TAGS if (t, "now") in facts and (t, "ago") in facts), None)      # a whole pair
           or next((t for t in PROFIT_TAGS if (t, "now") in facts or (t, "ago") in facts), None))  # else name the gap
    if tag is None:
        return "no_profit", None, ""
    now, ago, assets = facts.get((tag, "now"), []), facts.get((tag, "ago"), []), facts.get((ASSETS, "now"), [])
    if not now:
        return "no_now", None, tag
    if not ago:
        return "no_year_ago", None, tag
    if not assets:
        return "no_assets", None, tag
    if len(now) > 1 or len(ago) > 1 or len(assets) > 1:
        return "two_rows", None, tag
    if not (assets[0] > 0):
        return "assets_not_above_zero", None, tag
    jump = (now[0] - ago[0]) / assets[0]
    if not (abs(jump) <= config.SEC_CHECK_MAX_JUMP):
        return "jump_too_big", None, tag
    return "clean", jump, tag


def read_fsds_quarter(path: pathlib.Path, names: Names) -> dict:
    """One quarter's zip, num.txt streamed line by line."""
    q = {"files": [], "headers": {}, "missing": {}, "present": {}, "forms": collections.Counter(),
         "pair": collections.Counter(), "tags": collections.Counter(), "dropped": collections.Counter(),
         "rows": {}, "ragged": {}}
    with zipfile.ZipFile(path) as zf:
        q["files"] = [(i.filename, i.file_size) for i in zf.infolist()]
        members = members_by_name(zf, ".txt")
        for name, needs, also in (("SUB", SUB_NEEDS, SUB_ALSO), ("NUM", NUM_NEEDS, NUM_ALSO)):
            if name not in members:
                q["missing"][name.lower() + ".txt"] = ["(the file itself)"]
                continue
            t = Table(zf, members[name])
            q["headers"][name], q["present"][name] = t.header, {c: t.col(c) is not None for c in (*needs, *also)}
            if t.missing(needs):
                q["missing"][name.lower() + ".txt"] = t.missing(needs)
            t.close()
        if q["missing"]:
            return q

        t = Table(zf, members["SUB"])
        adsh, cik, form, period = (t.col(c) for c in SUB_NEEDS)
        tenq: dict[str, tuple] = {}
        for row in t:
            q["forms"][row[form].strip()] += 1
            if row[form].strip() == "10-Q":
                day, _shape = read_date(row[period])
                tenq[row[adsh]] = (whole(row[cik]), day.strftime("%Y%m%d") if day else None,
                                   year_before(day).strftime("%Y%m%d") if day else None)
        q["rows"]["SUB"], q["ragged"]["SUB"] = t.rows, t.ragged
        t.close()

        t = Table(zf, members["NUM"])
        adsh, tag, ddate, qtrs, uom, value = (t.col(c) for c in NUM_NEEDS)
        version, coreg, segments = (t.col(c) for c in NUM_ALSO)
        wanted, dropped = {*PROFIT_TAGS, ASSETS}, q["dropped"]
        facts: dict[str, dict] = collections.defaultdict(dict)
        for row in t:
            filing = tenq.get(row[adsh])
            if filing is None or row[tag] not in wanted:
                continue
            if version is not None and not row[version].startswith("us-gaap/"):
                dropped["a company's own tag of the same name"] += 1
                continue
            if row[uom].strip().upper() != "USD":
                dropped["not in US dollars"] += 1
                continue
            if coreg is not None and row[coreg].strip():
                dropped["a co-registrant's row"] += 1
                continue
            if segments is not None and row[segments].strip():
                dropped["a segment's row"] += 1
                continue
            length = number(row[qtrs])
            when = row[ddate].strip()
            if row[tag] == ASSETS:
                slot = "now" if length == 0 and when == filing[1] else None
            else:
                slot = None if length != 1 else "now" if when == filing[1] else "ago" if when == filing[2] else None
            if slot is None:
                continue
            amount = number(row[value])
            if amount is None:
                dropped["a value that is not a number"] += 1
                continue
            facts[row[adsh]].setdefault((row[tag], slot), []).append(amount)
        q["rows"]["NUM"], q["ragged"]["NUM"] = t.rows, t.ragged
        t.close()

    jumps, listed = [], []
    filers = set()
    for a, (company, period_s, _ago) in tenq.items():
        filers.add(company)
        which, jump, tag = ("bad_period", None, "") if period_s is None else profit_jump(facts.get(a, {}))
        q["pair"][which] += 1
        if which == "clean":
            q["tags"][tag] += 1
            jumps.append(jump)
            if company in names.of_cik:
                listed.append(jump)
    q["tenq"] = len(tenq)
    q["cutoff"] = percentile(jumps, config.SEC_CHECK_PERCENTILE)
    q["median"] = statistics.median(jumps) if jumps else None
    q["listed_tenq"] = sum(1 for company, *_ in tenq.values() if company in names.of_cik)
    q["listed_clean"] = len(listed)
    q["listed_above"] = sum(j >= q["cutoff"] for j in listed) if q["cutoff"] is not None else 0
    q["names_with_tenq"] = sum(1 for s, c in names.cik.items() if c in filers)
    return q


def newest_first(today: dt.date) -> list[str]:
    """The quarters the newest results file may be, newest first, first quarters left out."""
    last, floor = quarter_index(quarter_of(today)), quarter_index(config.SEC_CHECK_FSDS_NEWEST_FLOOR)
    return [quarter_name(i) for i in range(last, floor - 1, -1) if i % 4 != 0]


def part_b(run: Run, fetch, work: pathlib.Path, names: Names, today: dt.date) -> dict:
    run.say("## B. Quarterly results (Financial Statement Data Sets)")
    run.say()
    run.say(f"Address: {config.SEC_CHECK_FSDS_URL.format(quarter='YYYYqN')}")
    run.say()
    out = {"quarters": {}, "read": False, "has_ciks": names.has_ciks, "fetched": 0}
    answers: dict[str, Fetched] = {}

    def one(quarter: str, may_be_missing: bool) -> dict | None:
        dest = work / f"fsds_{quarter}.zip"
        got = answers[quarter] = fetch(config.SEC_CHECK_FSDS_URL.format(quarter=quarter), dest, "zip",
                                       may_be_missing=may_be_missing)
        run.log(f"  results {quarter}: {got.status} {got.note} {mb(got.size)} MB".rstrip())
        if got.status != OK:
            if not may_be_missing:
                run.say(f"- {quarter}: **COULD NOT FETCH** ({got.note})")
                run.unfetched.append(f"results {quarter}: {got.note}")
                run.not_whole(f"results file {quarter} could not be fetched")
            return None
        out["fetched"] += 1
        try:
            q = read_fsds_quarter(dest, names)
        except (zipfile.BadZipFile, OSError, EOFError, zlib.error, UnicodeError) as e:
            run.say(f"- {quarter}: could not be read ({type(e).__name__})")
            run.not_whole(f"results file {quarter} could not be read")
            return {"unreadable": True}
        finally:
            dest.unlink(missing_ok=True)
        q["size"] = got.size
        return q

    chosen = [(config.SEC_CHECK_FSDS_EARLY, one(config.SEC_CHECK_FSDS_EARLY, False))]
    if chosen[0][1] is not None:
        tried, refused = [], []
        for quarter in newest_first(today):
            q = one(quarter, True)
            if q is not None:
                chosen.append((quarter, q))
                break
            tried.append(quarter)
            got = answers[quarter]
            if got.status == MISSING:                         # only a 404 says "not published yet"
                continue
            refused.append(quarter)                           # a refusal is said, never read as "not out yet"
            run.say(f"- {quarter}: **COULD NOT FETCH** ({got.note})")
            run.unfetched.append(f"results {quarter}: {got.note}")
            if got.note.startswith(NOT_ASKED):
                break
        else:
            run.say(f"- No newer quarter could be fetched (tried {', '.join(tried) or 'none'}): **COULD NOT FETCH**.")
            run.unfetched.append("results: no quarter from " + config.SEC_CHECK_FSDS_NEWEST_FLOOR + " on")
        if len(chosen) < 2:
            run.not_whole("no recent results file could be fetched")
        elif refused:
            run.not_whole(f"results file {', '.join(refused)} was refused; the older {chosen[-1][0]} stands in")
        unpublished = [quarter for quarter in tried if quarter not in refused]
        if unpublished and len(chosen) > 1:
            run.say(f"- Not published yet (HTTP 404): {', '.join(unpublished)}. The newest that could be read "
                    f"is {chosen[-1][0]}.")
        if refused and len(chosen) > 1:
            run.say(f"- {', '.join(refused)} was refused, not HTTP 404, so the newest quarter read here "
                    f"({chosen[-1][0]}) may not be the newest that exists.")

    counts = run.counts.setdefault("results", {})
    for quarter, q in chosen:
        if q is None or q.get("unreadable"):
            continue
        run.say(f"### {quarter} ({mb(q['size'])} MB zipped)")
        run.say()
        run.say("- Files: " + ", ".join(f"{name} {mb(size)} MB" for name, size in q["files"]) + ".")
        for name in ("SUB", "NUM"):
            if name in q["headers"]:
                run.say(f"- {name.lower()}.txt columns: " + ", ".join(q["headers"][name]) + ".")
                run.say(f"- {name.lower()}.txt has: " + ", ".join(
                    f"{c} {'yes' if there else 'NO'}" for c, there in q["present"][name].items()) + ".")
                for c, there in q["present"][name].items():
                    if not there:
                        run.not_whole(f"{name.lower()}.txt of {quarter} has no column named {c}")
        if q["missing"]:
            for where, lost in q["missing"].items():
                run.say(f"- **COLUMN NOT FOUND** in {where}: {', '.join(lost)}. This quarter could not be counted.")
            run.not_whole(f"results file {quarter} lacks a column the rule needs")
            run.say()
            continue
        tenq = q["tenq"]
        run.say(f"- Rows: sub.txt {n(q['rows']['SUB'])} (ragged {n(q['ragged']['SUB'])}), num.txt "
                f"{n(q['rows']['NUM'])} (ragged {n(q['ragged']['NUM'])}).")
        run.say("- Forms: " + ", ".join(f"{k or '(blank)'} x{n(v)}" for k, v in q["forms"].most_common(8)) + ".")
        run.say("- Rows of the three tags left out: " + (", ".join(
            f"{k} x{n(v)}" for k, v in q["dropped"].most_common()) or "none") + ".")
        run.say()
        run.table([f"10-Qs filed in {quarter} (form exactly 10-Q)", "count", "share"],
                  [("all", n(tenq), "")] + [(words, n(q["pair"][key]), pct(q["pair"][key], tenq)) for key, words in PAIR])
        run.say()
        run.say("- Profit tag used for the clean pairs: " + (", ".join(
            f"{k} x{n(v)}" for k, v in q["tags"].most_common()) or "none") + ".")
        if q["cutoff"] is not None:
            run.say(f"- The jump S = (profit now - profit a year before) / total assets, over all "
                    f"{n(q['pair']['clean'])} clean 10-Qs: median {q['median']:+.4f}, "
                    f"{config.SEC_CHECK_PERCENTILE}th percentile {q['cutoff']:+.4f}.")
        total, with_cik = len(names.symbols), len(names.cik)
        run.say(f"- Of the list's {n(total)} names, {n(with_cik)} have a company number in the SEC's ticker file, "
                f"and {n(q['names_with_tenq'])} ({pct(q['names_with_tenq'], total)} of the list, "
                f"{pct(q['names_with_tenq'], with_cik)} of those with a number) filed a 10-Q in this quarter.")
        run.say(f"- 10-Qs from the list's companies: {n(q['listed_tenq'])}; with a clean pair {n(q['listed_clean'])} "
                f"({pct(q['listed_clean'], q['listed_tenq'])}); at or above the cutoff **{n(q['listed_above'])}**.")
        run.say()
        out["quarters"][quarter] = {
            "tenq": tenq, "clean": q["pair"]["clean"], "clean_share": q["pair"]["clean"] / tenq if tenq else None,
            "names_with_tenq": q["names_with_tenq"], "listed_above": q["listed_above"],
            "matched_share": q["names_with_tenq"] / total if total else None}
        counts[quarter] = {**out["quarters"][quarter], "pair": dict(q["pair"]), "tags": dict(q["tags"]),
                           "cutoff": q["cutoff"], "listed_tenq": q["listed_tenq"], "listed_clean": q["listed_clean"],
                           "present": q["present"], "size": q["size"], "dropped": dict(q["dropped"])}
    if out["quarters"]:
        out["read"] = True
        run.say(f"The real rule takes its cutoff from the four quarters BEFORE a filing. Here the "
                f"{config.SEC_CHECK_PERCENTILE}th percentile of the filing's own quarter stands in for it, so "
                "these counts are close to, not equal to, what the rule would take.")
    else:
        run.say("**Nothing could be counted for the results rule.**")
    run.say()
    out["newest"] = chosen[-1][0] if len(chosen) > 1 and chosen[-1][0] in out["quarters"] else None
    return out


# --------------------------------------------------------------------------
# C. was the news already out?
# --------------------------------------------------------------------------

HISTORY_KEYS = ("form", "filingDate", "items")


def _history(doc) -> tuple[list[tuple[str, str, str]], list[str], list[str]]:
    """((form, filing date, items) rows, the overflow files' names, keys not there)."""
    filings = doc.get("filings") if isinstance(doc, dict) else None
    recent = filings.get("recent") if isinstance(filings, dict) else doc      # an overflow file is the arrays alone
    if not isinstance(recent, dict):
        return [], [], ["filings.recent"]
    lost = [k for k in HISTORY_KEYS if not isinstance(recent.get(k), list)]
    if lost:
        return [], [], lost
    more = [str(f.get("name")) for f in (filings.get("files") or []) if isinstance(f, dict) and f.get("name")] \
        if isinstance(filings, dict) else []
    rows = list(zip((str(x) for x in recent["form"]), (str(x) for x in recent["filingDate"]),
                    (str(x or "") for x in recent["items"])))
    return rows, more, []


def fresh_or_stale(tenq_days: Iterable[dt.date], release_days: Iterable[dt.date]) -> list[tuple[dt.date, str, int | None]]:
    """For each 10-Q: ("stale", gap) when a results release was filed 2 to 45 calendar days before it,
    ("fresh_with", gap) when only on the day or the day before, ("fresh_none", None) with none in the window.
    The gap is to the FIRST release in the window: the day the news was first out."""
    releases = sorted(set(release_days))
    out = []
    for day in sorted(set(tenq_days)):
        gaps = [(day - r).days for r in releases if 0 <= (day - r).days <= config.SEC_CHECK_RELEASE_WINDOW_DAYS]
        if not gaps:
            out.append((day, "fresh_none", None))
        else:
            out.append((day, "stale" if max(gaps) > config.SEC_CHECK_FRESH_MAX_GAP_DAYS else "fresh_with", max(gaps)))
    return out


def read_freshness(path: pathlib.Path, names: Names) -> dict:
    """Only the members of the list's companies are opened."""
    first = dt.date.fromisoformat(config.SEC_CHECK_FROM)
    out = {"by_year": collections.defaultdict(collections.Counter), "gaps": [], "no_member": 0, "companies": 0,
           "with_tenq": 0, "lost_keys": collections.Counter(), "unreadable": 0}
    with zipfile.ZipFile(path) as zf:
        folder: dict[str, str] | None = None

        def member(name: str) -> str | None:
            nonlocal folder
            try:
                zf.getinfo(name)
                return name
            except KeyError:
                if folder is None:           # the members may sit in a folder: look once
                    folder = {m.rsplit("/", 1)[-1]: m for m in zf.namelist() if "/" in m}
                return folder.get(name)

        for cik in sorted(names.of_cik):
            main = member(f"CIK{cik:010d}.json")
            if main is None:
                out["no_member"] += 1
                continue
            out["companies"] += 1
            rows, todo, seen = [], [main], set()
            while todo:
                name = todo.pop()
                if name in seen:
                    continue
                seen.add(name)
                try:
                    with zf.open(name) as f:
                        got, more, lost = _history(json.load(f))
                except (ValueError, OSError, zlib.error, zipfile.BadZipFile):
                    out["unreadable"] += 1
                    continue
                out["lost_keys"].update(lost)
                rows += got
                todo += [m for m in (member(x) for x in more) if m]
            tenq = [d for form, day, _items in rows if form == "10-Q" for d in [read_date(day)[0]] if d and d >= first]
            releases = [d for form, day, items in rows
                        if form == "8-K" and config.SEC_CHECK_RELEASE_ITEM in re.split(r"[,\s]+", items)
                        for d in [read_date(day)[0]] if d]
            out["with_tenq"] += bool(tenq)
            for day, what, gap in fresh_or_stale(tenq, releases):
                out["by_year"][day.year][what] += 1
                if gap is not None:
                    out["gaps"].append(gap)
    return out


def part_c(run: Run, fetch, work: pathlib.Path, names: Names, wanted: bool) -> dict:
    run.say("## C. Was the news already out? (the filing-history file)")
    run.say()
    out = {"read": False, "fresh_share": None}
    if not wanted:
        run.say("Not run: the freshness step was switched off for this run.")
        run.say()
        run.not_whole("the freshness step was not run")
        return out
    if not names.has_ciks:
        run.say("Not run: without the SEC's ticker file the list's companies have no numbers to look up.")
        run.say()
        run.not_whole("the freshness step could not run")
        return out
    free = shutil.disk_usage(work).free / 1e9
    if free < config.SEC_CHECK_BIG_FREE_GB:
        run.say(f"Not run: {free:.1f} GB of disk free, and the file needs {config.SEC_CHECK_BIG_FREE_GB}.")
        run.say()
        run.not_whole("the freshness step could not run (disk)")
        return out
    dest = work / "submissions.zip"
    try:
        got = fetch(config.SEC_CHECK_SUBMISSIONS_URL, dest, "zip", max_seconds=config.SEC_CHECK_BIG_DOWNLOAD_MAX_S)
        run.log(f"  filing history: {got.status} {got.note} {mb(got.size)} MB".rstrip())
        if got.status != OK:
            run.say(f"**COULD NOT FETCH** ({got.note}). Parts A and B stand without it.")
            run.say()
            run.unfetched.append(f"filing history: {got.note}")
            run.not_whole("the filing-history file could not be fetched")
            return out
        c = read_freshness(dest, names)
    except Exception as e:  # noqa: BLE001 -- this part may fail without taking A and B with it
        run.say(f"The step failed ({type(e).__name__}). Parts A and B stand without it.")
        run.say()
        run.not_whole("the freshness step failed")
        return out
    finally:
        dest.unlink(missing_ok=True)
    run.say(f"Address: {config.SEC_CHECK_SUBMISSIONS_URL} ({mb(got.size)} MB zipped).")
    run.say(f"Companies of the list looked up: {n(c['companies'])} of {n(len(names.of_cik))} "
            f"({n(c['no_member'])} have no file in it); {n(c['with_tenq'])} filed a 10-Q since "
            f"{config.SEC_CHECK_FROM}.")
    for key, count in c["lost_keys"].items():
        run.say(f"- **KEY NOT FOUND** {key}, in {n(count)} files.")
        run.not_whole(f"the filing history has no key named {key}")
    if c["unreadable"]:
        run.say(f"- {n(c['unreadable'])} files could not be read.")
    run.say()
    total = collections.Counter()
    rows = []
    for year, k in sorted(c["by_year"].items()):
        total.update(k)
        fresh = k["fresh_none"] + k["fresh_with"]
        rows.append((year, n(fresh + k["stale"]), n(k["fresh_none"]), n(k["fresh_with"]), n(k["stale"]),
                     pct(fresh, fresh + k["stale"])))
    fresh, every = total["fresh_none"] + total["fresh_with"], sum(total.values())
    rows.append(("**all**", n(every), n(total["fresh_none"]), n(total["fresh_with"]), n(total["stale"]), pct(fresh, every)))
    run.table(["10-Q filed in", "10-Qs", "fresh: no release in the window", "fresh: release the same day or the day before",
               "stale: release earlier", "fresh share"], rows)
    run.say()
    run.say(f"- A release is a form 8-K whose items include {config.SEC_CHECK_RELEASE_ITEM}, by the same company, "
            f"filed in the {config.SEC_CHECK_RELEASE_WINDOW_DAYS} calendar days before the 10-Q. Days are filing "
            "dates: the file's time of day was not read.")
    if c["gaps"]:
        run.say(f"- Where there was a release, it came a median of {statistics.median(c['gaps']):g} days before "
                f"the 10-Q ({n(len(c['gaps']))} 10-Qs; counted from the first release in the window).")
    run.say()
    if every:
        out.update(read=True, fresh_share=fresh / every)
    else:
        run.not_whole("the filing history gave no 10-Q to count")
    run.counts["freshness"] = {"by_year": {str(y): dict(k) for y, k in sorted(c["by_year"].items())},
                               "fresh": fresh, "all": every, "companies": c["companies"],
                               "no_member": c["no_member"],
                               "median_gap": statistics.median(c["gaps"]) if c["gaps"] else None}
    return out


# --------------------------------------------------------------------------
# D. the lines written beforehand
# --------------------------------------------------------------------------

GO, STOP, CANNOT = "GO", "STOP", "CANNOT SAY"


def verdicts(a: dict, b: dict, c: dict) -> list[tuple[str, str, str]]:
    """(the line, GO / STOP / CANNOT SAY, the figures) for each go / no-go line."""
    out = []
    need, months = config.SEC_CHECK_MIN_SIGNALS, config.SEC_CHECK_MIN_SIGNAL_MONTHS
    sig = a.get("signals") or {}
    line = f"Insiders: at least {need} cluster signals"
    if not a.get("read") or "rule" not in sig:
        out.append((line, CANNOT, "the insider files were not read"))
        out.append((f"Insiders: at least {months} months with a signal", CANNOT, "the insider files were not read"))
    else:
        rule, fallback = sig["rule"], sig["fallback"]
        if rule["total"] >= need:
            use, said = rule, f"{n(rule['total'])} with the dollar floor"
            out.append((line, GO, said))
        elif fallback["total"] >= need:
            use, said = fallback, (f"{n(rule['total'])} with the dollar floor, {n(fallback['total'])} without: THE "
                                   "FALLBACK NAMED BEFOREHAND (no dollar floor) is the rule that goes on")
            out.append((line, GO, said))
        else:
            use = rule
            out.append((line, STOP, f"{n(rule['total'])} with the dollar floor, {n(fallback['total'])} without"))
        out.append((f"Insiders: at least {months} months with a signal",
                    GO if use["months"] >= months else STOP, f"{n(use['months'])} of {n(a.get('months_possible', 0))}"))

    quarters_b = b.get("quarters") or {}
    events, matched, clean = (config.SEC_CHECK_MIN_RESULT_EVENTS, config.SEC_CHECK_MIN_MATCHED,
                              config.SEC_CHECK_MIN_CLEAN_PAIR)
    line = f"Results: an estimated {events:,} or more fresh 10-Qs at or above the cutoff"
    newest = b.get("newest")
    no_numbers = "the list's company numbers were not read, so its 10-Qs could not be told from the rest"
    if quarters_b and b.get("has_ciks") is False:
        out.append((line, CANNOT, no_numbers))
    elif len(quarters_b) < 2 or not newest:
        out.append((line, CANNOT, "two quarters of results are needed and were not both read"))
    else:
        above = [q["listed_above"] for q in quarters_b.values()]
        span = quarter_index(newest) - quarter_index(quarter_of(dt.date.fromisoformat(config.SEC_CHECK_FROM))) + 1
        before = sum(above) / len(above) * span * config.SEC_CHECK_10Q_SHARE
        sums = (f"({' + '.join(map(str, above))}) / {len(above)} = {sum(above) / len(above):,.1f} a quarter; "
                f"x {span} quarters ({quarter_of(dt.date.fromisoformat(config.SEC_CHECK_FROM))} to {newest}) "
                f"x {config.SEC_CHECK_10Q_SHARE:g} (three reports in four are 10-Qs) = {before:,.0f}")
        if c.get("fresh_share") is None:
            out.append((line, CANNOT, sums + " before freshness; the fresh share was not measured"))
        else:
            est = before * c["fresh_share"]
            out.append((line, GO if est >= events else STOP,
                        sums + f"; x {c['fresh_share']:.3f} fresh = {est:,.0f}"))
    line = f"Results: at least {matched:.0%} of the list's names with a 10-Q in the newest quarter read"
    if quarters_b and b.get("has_ciks") is False:
        out.append((line, CANNOT, no_numbers))
    elif not newest:
        out.append((line, CANNOT, "no recent quarter of results was read"))
    else:
        share = quarters_b[newest]["matched_share"]
        out.append((line, GO if share is not None and share >= matched else STOP,
                    f"{quarters_b[newest]['names_with_tenq']:,} names, {pct(share or 0, 1)} ({newest})"))
    line = f"Results: at least {clean:.0%} of 10-Qs with a clean pair, in each quarter read"
    shares = {k: q["clean_share"] for k, q in quarters_b.items()}
    if not shares:
        out.append((line, CANNOT, "no quarter of results was read"))
    else:
        out.append((line, GO if all(s is not None and s >= clean for s in shares.values()) else STOP,
                    ", ".join(f"{k} {pct(s or 0, 1)}" for k, s in shares.items())))
    return out


def part_d(run: Run, a: dict, b: dict, c: dict) -> None:
    run.say("## D. The go / no-go lines (written before this run)")
    run.say()
    lines = verdicts(a, b, c)
    run.table(["line", "answer", "figures"], [(line, f"**{answer}**", figures) for line, answer, figures in lines])
    run.say()
    run.say("A GO says the data are enough to ask the question. It says nothing about whether the rule makes "
            "money: no price and no return was read. The pass mark for the exam itself is written and pushed "
            "after this check and before any price is run.")
    run.say()
    run.counts["verdicts"] = [{"line": line, "answer": answer, "figures": figures} for line, answer, figures in lines]


# --------------------------------------------------------------------------
# the run
# --------------------------------------------------------------------------

def last_line(run: Run, a: dict, b: dict) -> str:
    def few(items: list[str]) -> str:
        return "; ".join(items[:3]) + (f"; and {len(items) - 3} more" if len(items) > 3 else "")
    if not a.get("read") and not b.get("read"):
        if run.unfetched and not a.get("fetched") and not b.get("fetched"):
            return f"{LAST}: COULD NOT FETCH ({few(run.unfetched)})"
        # files came back and could not be counted (a renamed column, say): that is a finding, not a refusal
        return f"{LAST}: PARTIAL ({few(run.partial or ['no part could be counted'])})"
    if run.partial:
        return f"{LAST}: PARTIAL ({few(run.partial)})"
    return f"{LAST}: OK"


def bad_user_agent(value: str) -> str:
    """Why this cannot be sent as a header; "" when it can. Never quotes it."""
    if not value:
        return f"no {UA_ENV} set"
    if not value.isascii() or any(ch < " " or ch == "\x7f" for ch in value):
        return f"the {UA_ENV} secret holds a line break or a character a header cannot carry"
    if len(value) < config.SEC_CHECK_UA_MIN_LENGTH:
        return f"the {UA_ENV} secret is too short to say who is asking"
    return ""


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Count what the SEC's free files hold. No prices, no returns.")
    p.add_argument("--work", required=True, help="a folder for the downloads; each is deleted once read")
    p.add_argument("--report", required=True, help="where the report (markdown) is written")
    p.add_argument("--json", required=True, help="where the counts are written")
    p.add_argument("--lines-out", default=None,
                   help="also write the list of insiders' purchases the exam reads (gzipped JSON)")
    p.add_argument("--universe", default=str(UNIVERSE), help="the scanner's NASDAQ list")
    p.add_argument("--freshness", choices=("yes", "no"), default="yes",
                   help="also read the filing-history file (well over 1 GB)")
    return p


def check(args, *, user_agent: str, run: Run, fetch=None, today: dt.date | None = None) -> str:
    """The whole check. Returns the last line, already said."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    report, counts = pathlib.Path(args.report), pathlib.Path(args.json)

    def write() -> None:
        for path, text in ((report, "\n".join(run.report) + "\n"),
                           (counts, run.scrub(json.dumps(run.counts, indent=1, sort_keys=True, default=str)) + "\n")):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(ascii_only_lines(text), encoding="ascii")

    def end(line: str, note: str = "") -> str:
        if not line.endswith(": OK"):
            run.log(f"::warning title={TITLE}::{note or line}")
        run.say(line)
        run.counts["last_line"] = line
        write()
        return line

    run.say("# SEC data check")
    run.say()
    run.say(f"Run on {today.isoformat()} (UTC). Read-only: it downloads the SEC's free files and counts. "
            "**It reads no price and no return.**")
    wrong = bad_user_agent(user_agent)
    if wrong:
        run.say()
        return end(f"{LAST}: COULD NOT CHECK ({wrong})",
                   f"nothing was asked of the SEC: {wrong}. OPERATIONS.md, Owner steps, says how to set it")
    try:
        symbols, saved = load_universe(pathlib.Path(args.universe))
    except (OSError, ValueError, AttributeError, TypeError) as e:
        run.say()
        return end(f"{LAST}: COULD NOT CHECK (the scanner's NASDAQ list could not be read: {type(e).__name__})")
    run.say(f"The scanner's NASDAQ list: {n(len(symbols))} names (data/universe_cache/nasdaq.json, saved "
            f"{saved or 'on an unknown day'}). The four-way test's own list also leaves out funds and listed "
            "products; this check does not, so its counts run a little high.")
    run.say()

    work = pathlib.Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    if fetch is None:
        fetch = Sec(user_agent, log=run.log).get

    # the SEC's own ticker file: which company number is each name
    dest = work / "company_tickers_exchange.json"
    got = fetch(config.SEC_CHECK_TICKERS_URL, dest, "json")
    run.log(f"  ticker file: {got.status} {got.note} {mb(got.size)} MB".rstrip())
    cik_of, exchange_of, lost = {}, {}, []
    if got.status == OK:
        try:
            cik_of, exchange_of, lost = read_tickers(dest)
        except (ValueError, OSError, AttributeError, TypeError):
            lost = ["(the file could not be read)"]
        dest.unlink(missing_ok=True)
    names = Names(symbols, cik_of)
    run.say("## The list's company numbers (the SEC's ticker file)")
    run.say()
    run.say(f"Address: {config.SEC_CHECK_TICKERS_URL}")
    if got.status != OK:
        run.say(f"**COULD NOT FETCH** ({got.note}). Names are matched by the ticker as typed only.")
        run.unfetched.append(f"ticker file: {got.note}")
        run.not_whole("the SEC's ticker file could not be fetched")
    else:
        if lost and not cik_of:
            run.say(f"**FIELD NOT FOUND**: {', '.join(lost)}. Names are matched by the ticker as typed only.")
            run.not_whole("the SEC's ticker file lacks a field")
        else:
            shared = sum(1 for v in names.of_cik.values() if len(v) > 1)
            where = collections.Counter(exchange_of.get(s, "none") for s in names.cik)
            run.say(f"- {n(len(cik_of))} tickers in the file. {n(len(names.cik))} of the list's {n(len(symbols))} names "
                    f"({pct(len(names.cik), len(symbols))}) have a company number; {n(len(names.of_cik))} different "
                    f"companies, {n(shared)} of them with two or more names on the list (share classes).")
            if exchange_of:
                run.say("- The exchange the file gives for them: " + ", ".join(
                    f"{k} x{n(v)}" for k, v in where.most_common(6)) + ".")
            run.say("- The file holds today's tickers only: a company that changed its ticker is found by its "
                    "number, one that has left the market is not in the scanner's list at all.")
    run.say()
    run.counts["list"] = {"names": len(symbols), "with_cik": len(names.cik), "companies": len(names.of_cik),
                          "saved": saved, "tickers_in_file": len(cik_of)}

    a = part_a(run, fetch, work, names, today)
    write()
    if args.lines_out:
        path = pathlib.Path(args.lines_out)
        path.unlink(missing_ok=True)           # an older list must not pass for this run's
        if a["read"]:
            write_list(run, path, *purchase_list(
                a, [[t, cik, exchange_of.get(t, "none")] for t, cik in cik_of.items()],
                dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")))
        else:
            run.log("The list of purchases for the exam was NOT written: no insider file could be read.")
    b = part_b(run, fetch, work, names, today)
    write()                                    # A and B are on disk before the big download starts
    c = part_c(run, fetch, work, names, args.freshness == "yes")
    part_d(run, a, b, c)
    return end(last_line(run, a, b))


def ascii_only_lines(text: str) -> str:
    return "\n".join(ascii_only(line) for line in text.split("\n"))


def main(argv=None, *, env=None, out=None, fetch=None, today=None) -> int:
    env = os.environ if env is None else env
    user_agent = config.clean_secret(env.get(UA_ENV))
    scrub = Scrub(user_agent) if len(user_agent) >= config.SEC_CHECK_UA_MIN_LENGTH else (lambda s: s)
    run = Run(scrub, out)
    try:
        check(parser().parse_args(argv), user_agent=user_agent, run=run, fetch=fetch, today=today)
    except Exception:  # noqa: BLE001 -- a crash is a red run, and its traceback goes through the scrubber too
        for line in traceback.format_exc().splitlines():
            run.log(line)
        run.log(f"::error title={TITLE}::the check crashed; the traceback is above")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
