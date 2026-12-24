"""scripts/sec_data_check.py and sec_data_check.yml -- the pins (23 Dec 2026).

The first step of number 23 (a): one read-only run that counts what the SEC's
free files hold, before any rule built on them gets a pass mark. What is held
here:

* it reads every table BY HEADER NAME, and a column that is not there is a
  finding with the column's name, never a crash;
* the funnel, the cluster rule and the profit-jump pair count what the decision
  record says they count, and the go / no-go numbers are the ones written there;
* the owner's User-Agent goes to the SEC and nowhere else, and never into a
  line, a report, a count or a traceback;
* a refusal page is a refusal, never an empty data set, and the SEC is asked
  politely: one request at a time, spaced, with long waits and a limit;
* the list of purchases for the exam (--lines-out) holds the qualifying lines and
  every filer as a number, no name and no person's SEC number, and writing it
  moves none of the counts; a quarter that is not at its usual address is looked
  for on the SEC's own page, and only there;
* the workflow changes nothing, commits nothing and is green on every answer.

No test here reaches the network: the script's own reader is handed made-up
answers, and tiny zips built in tmp_path go through its real parsing functions.
"""
from __future__ import annotations

import ast
import datetime as dt
import gzip
import io
import json
import pathlib
import re
import shlex
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile

import pytest
import yaml

from scanner import config
from scripts import sec_data_check as sdc
from tests.test_bare_python_jobs import bare_python_scripts, third_party_imports

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "sec_data_check.py"
FOLDER = ROOT / ".github" / "workflows"
WF = (FOLDER / "sec_data_check.yml").read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]                 # PyYAML reads a bare `on:` as True
JOB = DOC["jobs"]["check"]
KICK = ".github/sec-data-check-kick"
LINES = ("SEC DATA CHECK: OK", "SEC DATA CHECK: PARTIAL (", "SEC DATA CHECK: COULD NOT FETCH (",
         "SEC DATA CHECK: COULD NOT CHECK (")
# A marked value in the shape the SEC asks for. It is put together here so that no
# address-shaped text stands in any file of the repository.
AT = chr(64)
UA = "Marked-Probe-Agent zz9plural" + AT + "marker-domain.invalid"
D = dt.date


@pytest.fixture(autouse=True)
def _no_sec(monkeypatch):
    """The real opener must never run under test."""
    def refuse(*a, **k):
        raise AssertionError("a test reached for the SEC")
    monkeypatch.setattr(sdc, "_open", refuse)
    monkeypatch.setattr(sdc.Sec.__init__, "__kwdefaults__", {**sdc.Sec.__init__.__kwdefaults__, "opener": refuse})


# ── made-up files ────────────────────────────────────────────────────────────

SUB = ["ACCESSION_NUMBER", "FILING_DATE", "PERIOD_OF_REPORT", "DOCUMENT_TYPE", "ISSUERCIK", "ISSUERNAME",
       "ISSUERTRADINGSYMBOL", "REMARKS"]
OWN = ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNERNAME", "RPTOWNER_RELATIONSHIP", "RPTOWNER_TITLE"]
TRN = ["ACCESSION_NUMBER", "NONDERIV_TRANS_SK", "SECURITY_TITLE", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES",
       "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD", "SHRS_OWND_FOLWNG_TRANS"]


def sec_day(day: dt.date) -> str:
    return f"{day.day:02d}-{day:%b}-{day.year}".upper()


def tsv(head: list[str], rows: list[dict]) -> str:
    return "\n".join(["\t".join(head)] + ["\t".join(str(r.get(h, "")) for h in head) for r in rows]) + "\n"


def form(acc, day, cik, sym, owners, lines, kind="4", flag=None):
    """One filing. owners: [(cik, relationship)]; lines: dicts of Table I columns (short keys)."""
    return {"acc": acc, "day": day, "cik": cik, "sym": sym, "owners": owners, "lines": lines, "kind": kind, "flag": flag}


def line(day, shares=1000, price=10.0, code="P", acq="A", title="Common Stock", flag=None):
    return {"day": day, "shares": shares, "price": price, "code": code, "acq": acq, "title": title, "flag": flag}


def insider_zip(path, forms, *, sub=SUB, own=OWN, trn=TRN, flag_in=None, others=True) -> pathlib.Path:
    """A quarter's zip. flag_in names the table that carries AFF10B5ONE, if any."""
    sub = sub + ["AFF10B5ONE"] if flag_in == "SUBMISSION" else sub
    trn = trn + ["AFF10B5ONE"] if flag_in == "NONDERIV_TRANS" else trn
    subs, owns, trns = [], [], []
    for f in forms:
        subs.append({"ACCESSION_NUMBER": f["acc"], "FILING_DATE": sec_day(f["day"]) if isinstance(f["day"], dt.date) else f["day"],
                     "DOCUMENT_TYPE": f["kind"], "ISSUERCIK": f["cik"], "ISSUERNAME": "Some Co",
                     "ISSUERTRADINGSYMBOL": f["sym"], "AFF10B5ONE": f["flag"] or "0", "REMARKS": ""})
        owns += [{"ACCESSION_NUMBER": f["acc"], "RPTOWNERCIK": c, "RPTOWNERNAME": "Somebody",
                  "RPTOWNER_RELATIONSHIP": role} for c, role in f["owners"]]
        trns += [{"ACCESSION_NUMBER": f["acc"], "NONDERIV_TRANS_SK": i, "SECURITY_TITLE": l["title"],
                  "TRANS_DATE": sec_day(l["day"]) if isinstance(l["day"], dt.date) else l["day"], "TRANS_CODE": l["code"],
                  "TRANS_SHARES": l["shares"], "TRANS_PRICEPERSHARE": l["price"],
                  "TRANS_ACQUIRED_DISP_CD": l["acq"], "AFF10B5ONE": l["flag"] or "0"} for i, l in enumerate(f["lines"])]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("SUBMISSION.tsv", tsv(sub, subs))
        zf.writestr("REPORTINGOWNER.tsv", tsv(own, owns))
        zf.writestr("NONDERIV_TRANS.tsv", tsv(trn, trns))
        if others:
            zf.writestr("DERIV_TRANS.tsv", "ACCESSION_NUMBER\tSECURITY_TITLE\n")
            zf.writestr("FORM_345_readme.htm", "<html>a readme</html>")
    return pathlib.Path(path)


SUBT = ["adsh", "cik", "name", "sic", "form", "period", "fy", "fp", "filed", "accepted"]
NUMT = ["adsh", "tag", "version", "ddate", "qtrs", "uom", "segments", "coreg", "value", "footnote"]


def fact(adsh, tag, ddate, qtrs, value, *, uom="USD", version="us-gaap/2019", segments="", coreg=""):
    return {"adsh": adsh, "tag": tag, "version": version, "ddate": ddate, "qtrs": qtrs, "uom": uom,
            "segments": segments, "coreg": coreg, "value": value}


def tenq(adsh, cik, period="20190630", now=120.0, ago=100.0, assets=1000.0, tag="NetIncomeLoss", kind="10-Q"):
    """A filing and the three rows of a clean pair (None leaves that row out)."""
    day = sdc.read_date(period)[0]
    ago_day = sdc.year_before(day).strftime("%Y%m%d") if day else "never"
    rows = [fact(adsh, tag, period, 1, now) if now is not None else None,
            fact(adsh, tag, ago_day, 1, ago) if ago is not None else None,
            fact(adsh, "Assets", period, 0, assets) if assets is not None else None]
    return ({"adsh": adsh, "cik": cik, "name": "Some Co", "form": kind, "period": period, "filed": "20190801",
             "accepted": "2019-08-01 16:31:00.0"}, [r for r in rows if r])


def fsds_zip(path, filings, *, extra=(), sub=SUBT, num=NUMT) -> pathlib.Path:
    subs = [s for s, _ in filings]
    nums = [r for _, rows in filings for r in rows] + list(extra)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("sub.txt", tsv(sub, subs))
        zf.writestr("num.txt", tsv(num, nums))
        zf.writestr("readme.htm", "<html>a readme</html>")
    return pathlib.Path(path)


def history(rows, files=()):
    """A company's filing history as the SEC's JSON has it: parallel lists. rows: (form, day, items)."""
    recent = {"accessionNumber": [f"a{i}" for i in range(len(rows))], "form": [r[0] for r in rows],
              "filingDate": [r[1] for r in rows], "items": [r[2] for r in rows]}
    return {"cik": "1", "filings": {"recent": recent, "files": [{"name": n} for n in files]}}


def history_zip(path, members: dict) -> pathlib.Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, doc in members.items():
            zf.writestr(name, json.dumps(doc))
    return pathlib.Path(path)


class Shelf:
    """Stands in for Sec.get: hands over a prepared file, or the answer it was told to give."""

    def __init__(self):
        self.files, self.answers, self.asked = {}, {}, []

    def __call__(self, url, dest, kind, **how):
        self.asked.append((url, kind, how))
        if url in self.files:
            shutil.copy(self.files[url], dest)
            return sdc.Fetched(sdc.OK, "", pathlib.Path(dest).stat().st_size)
        return self.answers.get(url, sdc.Fetched(sdc.MISSING, "HTTP 404"))


def names(**ciks) -> sdc.Names:
    return sdc.Names(sorted(ciks), {s: c for s, c in ciks.items() if c})


def buy(issuer, day, owners, usd=1000.0, symbol="AAA", acc="x") -> sdc.Filing:
    return sdc.Filing(issuer, day, frozenset(owners), usd, symbol, acc)


# ── the small readers ────────────────────────────────────────────────────────

def test_a_date_is_read_in_the_shape_it_comes_in_and_the_shape_is_named():
    assert sdc.read_date("31-MAR-2024") == (D(2024, 3, 31), "DD-MON-YYYY")
    assert sdc.read_date("05-jan-2019") == (D(2019, 1, 5), "DD-MON-YYYY")
    assert sdc.read_date("2024-03-31") == (D(2024, 3, 31), "YYYY-MM-DD")
    assert sdc.read_date("20240331") == (D(2024, 3, 31), "YYYYMMDD")
    assert sdc.read_date("3/31/2024") == (D(2024, 3, 31), "MM/DD/YYYY")
    for bad in ("31-FOO-2024", "30-FEB-2024", "yesterday"):
        assert sdc.read_date(bad) == (None, "unreadable"), bad
    assert sdc.read_date("  ") == (None, "blank")
    assert sdc.read_date("01-JAN-0025")[0].year == 25, "a typed year 0025 is a date, and the lag test turns it away"


def test_a_ticker_cell_is_tidied_and_none_is_no_ticker():
    assert sdc.symbol_tokens("aapl") == ["AAPL"]
    assert sdc.symbol_tokens(" NASDAQ: ABC ") == ["ABC"] and sdc.symbol_tokens("NYSE:ABC") == ["ABC"]
    assert sdc.symbol_tokens('"[GOOGL]"') == ["GOOGL"]
    assert sdc.symbol_tokens("BRK.B") == ["BRKB"] and sdc.symbol_tokens("BRK/A, BRK-B") == ["BRKA", "BRKB"]
    assert sdc.symbol_tokens("AAA and BBB") == ["AAA", "BBB"] and sdc.symbol_tokens("AAA; AAA") == ["AAA"]
    for nothing in ("", "NONE", "none", "N/A", "n.a.", "-", None):
        assert sdc.symbol_tokens(nothing) == [], nothing
    # words that read like "none", an exchange or a joining word can be a company's own ticker: the cell decides
    assert sdc.symbol_tokens("OR") == ["OR"] and sdc.symbol_tokens("NYSE: OR") == ["OR"], "Osisko, not a joining word"
    assert sdc.symbol_tokens("AAA or BBB") == ["AAA", "BBB"] and sdc.symbol_tokens("and") == ["AND"]
    assert sdc.symbol_tokens("CBOE") == ["CBOE"], "Cboe Global Markets trades under its exchange's name"
    assert sdc.symbol_tokens("CBOE: XYZ") == ["XYZ"] and sdc.symbol_tokens("CBOE XYZ") == ["XYZ"]
    for exchange in ("NASDAQ", "NYSE", "OTC", "otcqb"):
        assert sdc.symbol_tokens(exchange) == [], f"{exchange} alone is where it trades, not what"
    assert sdc.symbol_tokens("NASDAQ ABC") == ["ABC"]
    # a bare NA is "not applicable" unless the scanner's list holds a name NA; N/A never is one
    assert sdc.symbol_tokens("NA") == [] and sdc.symbol_tokens("NA", {"NA"}) == ["NA"]
    assert sdc.symbol_tokens("N/A", {"NA"}) == [] and sdc.symbol_tokens("NA, NA", {"NA"}) == []
    assert sdc.symbol_tokens("OTC", {"OTC"}) == ["OTC"] and sdc.symbol_tokens("OTC: ABC", {"OTC"}) == ["ABC"]
    listed = sdc.Names(["NA", "AAA"])
    got = sdc.match_filings([buy(5, D(2019, 3, 4), {"a"}, symbol="NA"), buy(6, D(2019, 3, 4), {"a"}, symbol="N/A")], listed)
    assert got["by_symbol"] == 1, "a list name called NA is found by its ticker; a cell that says N/A is not it"


def test_a_title_reads_as_common_shares_or_it_does_not():
    for yes in ("Common Stock", "Class A Common Stock, par value $0.01", "ORDINARY SHARES", "common shares"):
        assert sdc.is_common(yes), yes
    for no in ("Series A Preferred Stock", "Common Units", "Warrants to purchase Common Stock", "Stock Option (right to buy)",
               "5% Convertible Notes", "Class A Shares", "", "Depositary Shares each representing a Preference Share"):
        assert not sdc.is_common(no), no


def test_a_quarter_a_year_before_and_a_percentile():
    assert sdc.quarters("2018q4", "2019q2") == ["2018q4", "2019q1", "2019q2"]
    assert sdc.quarter_of(D(2026, 12, 23)) == "2026q4" and sdc.quarter_of(D(2019, 1, 1)) == "2019q1"
    assert sdc.year_before(D(2019, 6, 30)) == D(2018, 6, 30)
    assert sdc.year_before(D(2024, 2, 29)) == D(2023, 2, 28) and sdc.year_before(D(2023, 2, 28)) == D(2022, 2, 28)
    assert sdc.year_before(D(2021, 2, 28)) == D(2020, 2, 29), "a month end stays a month end"
    assert sdc.percentile([1, 2, 3, 4, 5], 80) == pytest.approx(4.2)
    assert sdc.percentile([5.0], 80) == 5.0 and sdc.percentile([], 80) is None
    # the newest results quarter is looked for newest first, never a first quarter, never before the floor
    assert sdc.newest_first(D(2026, 12, 23)) == ["2026q4", "2026q3", "2026q2", "2025q4", "2025q3", "2025q2"]
    assert config.SEC_CHECK_FSDS_NEWEST_FLOOR >= "2025q1"


def test_a_table_is_read_by_its_header_and_a_ragged_row_is_counted_not_trusted(tmp_path):
    text = "B\tA\tC\n2\t1\t3\n\nonly-one\n5\t4\t6\t\n8\t7\t9\textra\ttab\n"
    with zipfile.ZipFile(tmp_path / "t.zip", "w") as zf:
        zf.writestr("folder/Thing.TSV", "\ufeff" + text)
    with zipfile.ZipFile(tmp_path / "t.zip") as zf:
        member = sdc.members_by_name(zf, ".tsv")
        assert member == {"THING": "folder/Thing.TSV"}, "whatever folder, whatever case"
        t = sdc.Table(zf, member["THING"])
        assert t.header == ["B", "A", "C"], "a byte-order mark is not part of a name"
        assert t.missing(["a", "Z", "c"]) == ["Z"]
        a = t.col("a")
        assert [row[a] for row in t] == ["1", "4"], "a trailing tab is let through; a stray one is not"
        assert (t.rows, t.ragged) == (4, 2)
        t.close()


# ── A. the funnel ────────────────────────────────────────────────────────────

FILED = D(2019, 3, 8)
INSIDER = [("11", "Director")]


def _funnel_forms():
    """One filing a step: each is turned away exactly where its name says."""
    return [
        form("ok", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), 1000, 10.0), line(D(2019, 3, 8), 500, 20.0)]),
        form("amendment", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6))], kind="4/A"),
        form("form5", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6))], kind="5"),
        form("sale", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), code="S", acq="D")]),
        form("disposed", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), acq="D")]),
        form("no-price", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), price=0), line(D(2019, 3, 6), price="")]),
        form("no-shares", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), shares="")]),
        form("preferred", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), title="Series B Preferred Stock")]),
        form("late", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 2))]),                 # six days before
        form("on-the-edge", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 3))]),          # five: in
        form("after", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 9))]),
        form("typo", FILED, 1, "AAA", INSIDER, [line("06-MAR-0019")]),
        form("no-date", FILED, 1, "AAA", INSIDER, [line("soon")]),
        form("holder", FILED, 1, "AAA", [("31", "TenPercentOwner"), ("32", "Other")], [line(D(2019, 3, 6))]),
        form("planned", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6))], flag="1"),
        form("no-ticker", FILED, 2, "NONE", [("21", "Officer,Director")], [line(D(2019, 3, 6))]),
        form("two-tickers", FILED, 3, "CCC, CCCW", [("21", "director")], [line(D(2019, 3, 6))]),
        form("bad-cik", FILED, "n/a", "DDD", INSIDER, [line(D(2019, 3, 6))]),
    ]


def test_the_funnel_counts_each_step_and_each_problem(tmp_path):
    q = sdc.read_insider_quarter(insider_zip(tmp_path / "q.zip", _funnel_forms(), flag_in="SUBMISSION"))
    f, p = q["funnel"], q["problems"]
    assert q["missing"] == {} and q["tables"] == ["DERIV_TRANS", "NONDERIV_TRANS", "REPORTINGOWNER", "SUBMISSION"]
    assert (f["submissions"], f["form4"], f["form4a"]) == (18, 16, 1)
    assert f["lines_form4"] == 18, "the amendment's line and the Form 5's are not on a Form 4"
    assert f["code_p"] == 17 and f["acquired"] == 16
    assert f["priced"] == 13 and f["common"] == 12 and f["in_time"] == 8
    assert f["filings_in_time"] == 7 and f["filings_officer"] == 6 and f["filings_qualifying"] == 5
    assert f["lines_qualifying"] == 6
    assert p["p_on_amendments"] == 1 and p["p_not_acquired"] == 1
    assert (p["price_zero_or_blank"], p["shares_zero_or_blank"], p["title_not_common"]) == (2, 1, 1)
    assert (p["bought_long_before"], p["year_typo"], p["bought_after_filing"], p["trans_date_unreadable"]) == (2, 1, 1, 1)
    assert (p["no_officer_or_director"], p["plan_flagged"]) == (1, 1)
    assert (p["symbol_blank"], p["symbol_several"], p["issuer_cik_unreadable"]) == (1, 1, 1)
    assert q["titles_out"] == {"SERIES B PREFERRED STOCK": 1}
    assert q["flag_tables"] == ["SUBMISSION"] and q["flag_values"] == {"0": 15, "1": 1}
    assert q["dates"] == {"TRANS_DATE DD-MON-YYYY": 11, "TRANS_DATE unreadable": 1, "FILING_DATE DD-MON-YYYY": 11}
    got = {x.accession: x for x in q["filings"]}
    assert sorted(got) == ["no-ticker", "ok", "on-the-edge", "two-tickers"], "a CIK that is no number has no company"
    assert got["ok"] == sdc.Filing(1, FILED, frozenset({"11"}), 20_000.0, "AAA", "ok")
    assert got["no-ticker"].owners == {"21"} and got["two-tickers"].issuer == 3
    # every step of the funnel and every problem has its words in the report
    assert {k for k, _ in sdc.FUNNEL} <= set(f) | {"form4a"} and {k for k, _ in sdc.PROBLEMS} >= set(p)


def test_the_columns_can_stand_in_any_order(tmp_path):
    """Read by name: the same rows under shuffled headers give the same answer, whatever the SEC adds or moves."""
    straight = sdc.read_insider_quarter(insider_zip(tmp_path / "a.zip", _funnel_forms()))
    turned = sdc.read_insider_quarter(insider_zip(
        tmp_path / "b.zip", _funnel_forms(), sub=["NEW_COLUMN", *reversed(SUB)], own=list(reversed(OWN)),
        trn=[*reversed(TRN), "ANOTHER_NEW_ONE"], others=False))
    for key in ("funnel", "problems", "filings", "dates"):
        assert straight[key] == turned[key], key
    assert turned["headers"]["SUBMISSION"][0] == "NEW_COLUMN" and straight["flag_tables"] == []
    assert straight["funnel"]["filings_qualifying"] == 6, "with no 10b5-1 column nothing is left out as planned"


@pytest.mark.parametrize("table, column", [("SUBMISSION", "ISSUERCIK"), ("NONDERIV_TRANS", "TRANS_ACQUIRED_DISP_CD"),
                                           ("REPORTINGOWNER", "RPTOWNER_RELATIONSHIP")])
def test_a_missing_column_is_named_and_nothing_is_counted_from_that_quarter(tmp_path, table, column):
    heads = {"SUBMISSION": SUB, "REPORTINGOWNER": OWN, "NONDERIV_TRANS": TRN}
    heads[table] = [c for c in heads[table] if c != column]
    q = sdc.read_insider_quarter(insider_zip(tmp_path / "q.zip", _funnel_forms(), sub=heads["SUBMISSION"],
                                             own=heads["REPORTINGOWNER"], trn=heads["NONDERIV_TRANS"]))
    assert q["missing"] == {table: [column]} and q["filings"] == [] and not q["funnel"]
    assert column not in q["headers"][table] and len(q["headers"]) == 3, "the header found is still shown"


def test_a_missing_table_is_named_too(tmp_path):
    with zipfile.ZipFile(tmp_path / "q.zip", "w") as zf:
        zf.writestr("SUBMISSION.tsv", tsv(SUB, []))
        zf.writestr("NONDERIV_TRANS.tsv", tsv(TRN, []))
    assert sdc.read_insider_quarter(tmp_path / "q.zip")["missing"] == {"REPORTINGOWNER": ["(the table itself)"]}


def test_the_plan_box_is_read_on_the_filing_or_on_the_line(tmp_path):
    forms = [form("a", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), flag="1"), line(D(2019, 3, 7), 10, 5.0)]),
             form("b", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6), flag="1")]),
             form("c", FILED, 1, "AAA", INSIDER, [line(D(2019, 3, 6))], flag="1")]
    on_line = sdc.read_insider_quarter(insider_zip(tmp_path / "l.zip", forms, flag_in="NONDERIV_TRANS"))
    assert on_line["flag_tables"] == ["NONDERIV_TRANS"]
    assert {f.accession: f.usd for f in on_line["filings"]} == {"a": 50.0, "c": 10_000.0}, "the planned LINE is left out"
    assert on_line["problems"]["plan_flagged"] == 1
    on_form = sdc.read_insider_quarter(insider_zip(tmp_path / "f.zip", forms, flag_in="SUBMISSION"))
    assert sorted(f.accession for f in on_form["filings"]) == ["a", "b"] and on_form["problems"]["plan_flagged"] == 1
    assert on_form["filings"][0].usd == 10_050.0


# ── A. the cluster rule ──────────────────────────────────────────────────────

def _days(signals):
    return [(s["issuer"], s["day"]) for s in signals]


def test_two_different_people_inside_the_window_make_a_signal():
    w = config.SEC_CHECK_CLUSTER_WINDOW_DAYS
    first, rule = D(2019, 3, 4), dict(people=2, floor=0)
    pair = lambda gap: [buy(1, first, {"a"}), buy(1, first + dt.timedelta(days=gap), {"b"})]
    assert _days(sdc.cluster_signals(pair(w), **rule)) == [(1, first + dt.timedelta(days=w))], "on the day the second files"
    assert _days(sdc.cluster_signals(pair(0), **rule)) == [(1, first)]
    assert sdc.cluster_signals(pair(w + 1), **rule) == [], "a day outside the window"
    assert sdc.cluster_signals([buy(1, first, {"a"}), buy(1, first, {"a"})], **rule) == [], "one person twice is one person"
    assert sdc.cluster_signals([buy(1, first, {"a"}), buy(2, first, {"b"})], **rule) == [], "two companies"
    joint = sdc.cluster_signals([buy(1, first, {"a", "b"})], **rule)
    assert _days(joint) == [(1, first)] and joint[0]["filings"] == 1, "a joint filing counts, and is told apart"
    assert (w, config.SEC_CHECK_CLUSTER_PEOPLE) == (7, 2)


def test_the_dollar_floor_is_on_the_group_and_the_signal_waits_for_it():
    floor = config.SEC_CHECK_CLUSTER_MIN_USD
    a, b, c = D(2019, 3, 4), D(2019, 3, 6), D(2019, 3, 8)
    filings = [buy(1, a, {"a"}, floor * 0.4), buy(1, b, {"b"}, floor * 0.4), buy(1, c, {"a"}, floor * 0.2)]
    got = sdc.cluster_signals(filings, people=2, floor=floor)
    assert _days(got) == [(1, c)] and got[0]["usd"] == pytest.approx(floor) and got[0]["people"] == 2
    assert _days(sdc.cluster_signals(filings, people=2, floor=0)) == [(1, b)], "without the floor it fires two days sooner"
    assert sdc.cluster_signals(filings[:2], people=2, floor=floor) == []
    assert _days(sdc.cluster_signals(filings, people=1, floor=0)) == [(1, a)], "one buyer is enough only for the scale columns"


def test_no_second_signal_for_the_company_inside_the_quiet_days():
    quiet, first = config.SEC_CHECK_CLUSTER_QUIET_DAYS, D(2019, 3, 4)
    again = lambda gap: [buy(1, first, {"a", "b"}), buy(1, first + dt.timedelta(days=gap), {"c", "d"}),
                         buy(2, first + dt.timedelta(days=3), {"e", "f"})]
    assert _days(sdc.cluster_signals(again(quiet), people=2, floor=0)) == [(1, first), (2, first + dt.timedelta(days=3))]
    assert _days(sdc.cluster_signals(again(quiet + 1), people=2, floor=0)) == [
        (1, first), (1, first + dt.timedelta(days=quiet + 1)), (2, first + dt.timedelta(days=3))]
    assert quiet == 87
    # a signal late in 2018 keeps its quiet period into 2019: that is why the quarter before is read too
    late = [buy(1, D(2018, 12, 20), {"a", "b"}), buy(1, D(2019, 1, 15), {"c", "d"})]
    counted = sdc.count_signals(sdc.cluster_signals(late, people=2, floor=0), D(2019, 1, 1), D(2023, 1, 1))
    assert counted["total"] == 0
    assert config.SEC_CHECK_INSIDER_FIRST < sdc.quarter_of(dt.date.fromisoformat(config.SEC_CHECK_FROM))
    start = dt.date.fromisoformat(config.SEC_CHECK_FROM)
    first_read = D(int(config.SEC_CHECK_INSIDER_FIRST[:4]), 3 * int(config.SEC_CHECK_INSIDER_FIRST[-1]) - 2, 1)
    assert (start - first_read).days > quiet, "every signal that could still be quiet on the first counted day is read"


def test_signals_are_counted_by_year_month_and_half():
    signals = [{"issuer": i, "day": day, "people": 2, "usd": 1.0, "filings": 2 - (i == 3)} for i, day in enumerate(
        [D(2018, 12, 31), D(2019, 1, 1), D(2019, 1, 20), D(2022, 12, 31), D(2023, 1, 1), D(2026, 6, 1)])]
    got = sdc.count_signals(signals, D(2019, 1, 1), D(2023, 1, 1))
    assert got == {"total": 5, "by_year": {2019: 2, 2022: 1, 2023: 1, 2026: 1}, "months": 4, "early": 3, "late": 2,
                   "one_joint_filing": 1}
    assert sdc.months_between(D(2019, 1, 1), D(2026, 12, 23)) == 96


def test_a_company_lands_on_the_list_by_its_ticker_and_by_its_number_and_the_two_can_disagree():
    listed = names(AAA=1, BBB=2, GGA=4, GGB=4, ZZZ=None)
    assert listed.of_cik == {1: ["AAA"], 2: ["BBB"], 4: ["GGA", "GGB"]} and listed.has_ciks
    day = D(2019, 3, 4)
    filings = [
        buy(1, day, {"a"}, symbol="aaa"),                     # both ways, the same name
        buy(1, day, {"b"}, symbol="AAA"),                     # the same issuer-day
        buy(2, day, {"a"}, symbol="OLDB"),                    # renamed since: by number only
        buy(7, day, {"a"}, symbol="ZZZ"),                     # on the list, but the SEC's file has no number for it
        buy(4, day, {"a"}, symbol="GGB"),                     # a second share class: either name is right
        buy(1, D(2019, 3, 5), {"a"}, symbol="BBB"),           # the wrong ticker typed on the form
        buy(9, day, {"a"}, symbol="NYX"),                     # not on the list at all
        buy(9, D(2019, 3, 6), {"a"}, symbol="NYX"), buy(9, D(2019, 3, 6), {"b"}, symbol="NYXW"),
    ]
    assert sdc.match_filings(filings, listed) == {
        "issuer_days": 7, "by_symbol": 4, "by_cik": 4, "both": 3, "symbol_only": 1, "cik_only": 1, "disagree": 1,
        "two_tickers_one_day": 1}
    blind = sdc.match_filings(filings, sdc.Names(["AAA"]))
    assert blind["by_cik"] == 0 and blind["by_symbol"] == 1 and not sdc.Names(["AAA"]).has_ciks


def test_the_sec_ticker_file_is_read_by_field_name(tmp_path):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"fields": ["exchange", "name", "ticker", "cik"],
                             "data": [["Nasdaq", "A Co", "aaa", 1], ["NYSE", "N Co", "NYX", 9], ["Nasdaq", "", "", 3]]}))
    assert sdc.read_tickers(p) == ({"AAA": 1, "NYX": 9}, {"AAA": "Nasdaq", "NYX": "NYSE"}, [])
    p.write_text(json.dumps({"fields": ["cik", "name", "symbol"], "data": [[1, "A Co", "AAA"]]}))
    assert sdc.read_tickers(p) == ({}, {}, ["ticker"]), "the field that is not there is named"
    p.write_text(json.dumps({"0": {"cik_str": 1, "ticker": "AAA", "title": "A Co"}}))
    assert sdc.read_tickers(p)[0] == {"AAA": 1}, "the older file's shape is read by its keys"
    p.write_text(json.dumps([1, 2, 3]))
    assert sdc.read_tickers(p) == ({}, {}, ["fields", "data"])


# ── B. the profit jump ───────────────────────────────────────────────────────

def test_the_jump_needs_exactly_one_of_each_figure_from_the_one_filing():
    ni, pl, a = "NetIncomeLoss", "ProfitLoss", "Assets"
    clean = {(ni, "now"): [120.0], (ni, "ago"): [100.0], (a, "now"): [1000.0]}
    assert sdc.profit_jump(clean) == ("clean", pytest.approx(0.02), ni)
    assert sdc.profit_jump({(pl, "now"): [5.0], (pl, "ago"): [15.0], (a, "now"): [100.0]}) == ("clean", pytest.approx(-0.1), pl)
    # the same tag for both periods: a filing with NetIncomeLoss never borrows ProfitLoss for the other one
    assert sdc.profit_jump({(ni, "now"): [1.0], (pl, "ago"): [1.0], (a, "now"): [9.0]})[0] == "no_year_ago"
    assert sdc.profit_jump({(pl, "now"): [1.0], (ni, "ago"): [1.0], (a, "now"): [9.0]})[0] == "no_now"
    # ... but ProfitLoss for BOTH periods is a whole pair, and a stray NetIncomeLoss for one period does not spoil it
    stray = {(ni, "ago"): [1.0], (pl, "now"): [5.0], (pl, "ago"): [1.0], (a, "now"): [100.0]}
    assert sdc.profit_jump(stray) == ("clean", pytest.approx(0.04), pl)
    assert sdc.profit_jump({**stray, (ni, "now"): [5.0, 6.0]}) == ("two_rows", None, ni), "a doubled row is never passed over"
    assert sdc.profit_jump({(a, "now"): [9.0]})[0] == "no_profit" and sdc.profit_jump({})[0] == "no_profit"
    assert sdc.profit_jump({k: v for k, v in clean.items() if k[0] != a})[0] == "no_assets"
    for key in clean:
        assert sdc.profit_jump({**clean, key: clean[key] * 2})[0] == "two_rows", key
    assert sdc.profit_jump({**clean, (a, "now"): [0.0]})[0] == "assets_not_above_zero"
    assert sdc.profit_jump({**clean, (a, "now"): [float("nan")]})[0] == "assets_not_above_zero"
    assert sdc.profit_jump({**clean, (a, "now"): [19.9]})[0] == "jump_too_big"
    assert sdc.profit_jump({**clean, (a, "now"): [20.0]}) == ("clean", pytest.approx(1.0), ni), "exactly the limit is in"
    assert {k for k, _ in sdc.PAIR} >= {"clean", "no_profit", "no_now", "no_year_ago", "no_assets", "two_rows",
                                        "assets_not_above_zero", "jump_too_big", "bad_period"}


def _results_quarter():
    """Ten 10-Qs, six with a clean pair; jumps 0.02 (AAA), 0.05 (BBB), -0.10, 0.00, 0.30, 0.01."""
    listed = names(AAA=1, BBB=2, CCC=3, GGA=4, GGB=4, ZZZ=None)
    filings = [
        tenq("q1", 1), tenq("q2", 2, now=150.0),                               # on the list
        tenq("q3", 30, now=0.0), tenq("q4", 31, now=100.0),
        tenq("q5", 32, now=400.0), tenq("q6", 33, period="20190531", now=110.0, tag="ProfitLoss"),
        tenq("q7", 3, ago=None),                                               # on the list, no year-ago figure
        tenq("q8", 34, assets=None), tenq("q9", 35), tenq("q10", 36, period="2019-13-45"),
        tenq("k1", 4, kind="10-K"), tenq("a1", 37, kind="10-Q/A"),             # not a 10-Q
    ]
    extra = [
        fact("q1", "NetIncomeLoss", "20190630", 1, 999.0, segments="BusinessSegment=Retail;"),   # a segment's row
        fact("q1", "NetIncomeLoss", "20190630", 1, 999.0, coreg="Subsidiary"),                   # a co-registrant's
        fact("q1", "NetIncomeLoss", "20190630", 1, 999.0, version="0000000001-19-000001"),      # a custom tag
        fact("q1", "NetIncomeLoss", "20190630", 2, 999.0),                                       # year to date
        fact("q1", "NetIncomeLoss", "20180331", 1, 999.0),                                       # another quarter
        fact("q1", "NetIncomeLoss", "20190630", 1, 999.0, uom="EUR"),
        fact("q1", "Assets", "20181231", 0, 999.0), fact("q1", "Revenues", "20190630", 1, 999.0),
        fact("q9", "NetIncomeLoss", "20190630", 1, 121.0),                                       # a second row: skip q9
        fact("zz", "NetIncomeLoss", "20190630", 1, 999.0),                                       # no such filing
        fact("q2", "Assets", "20190630", 0, "n/a"),
    ]
    return listed, filings, extra


def test_a_results_quarter_is_streamed_and_only_clean_same_filing_pairs_count(tmp_path):
    listed, filings, extra = _results_quarter()
    q = sdc.read_fsds_quarter(fsds_zip(tmp_path / "f.zip", filings, extra=extra), listed)
    assert q["missing"] == {} and q["tenq"] == 10 and q["forms"] == {"10-Q": 10, "10-K": 1, "10-Q/A": 1}
    assert q["pair"] == {"clean": 6, "no_year_ago": 1, "no_assets": 1, "two_rows": 1, "bad_period": 1}
    assert q["tags"] == {"NetIncomeLoss": 5, "ProfitLoss": 1}
    assert q["dropped"] == {"a segment's row": 1, "a co-registrant's row": 1, "a company's own tag of the same name": 1,
                            "not in US dollars": 1, "a value that is not a number": 1}
    # jumps, sorted: -0.10 0.00 0.01 0.02 0.05 0.30; the 80th percentile is at rank 4 of 0..5: 0.05 exactly
    assert q["cutoff"] == pytest.approx(0.05) and q["median"] == pytest.approx(0.015)
    assert (q["listed_tenq"], q["listed_clean"], q["listed_above"]) == (3, 2, 1), "at the cutoff counts as at or above"
    assert q["names_with_tenq"] == 3, "AAA, BBB and CCC; the 10-K filer's two names and the name with no number do not"
    assert q["present"]["SUB"] == dict.fromkeys(["adsh", "cik", "form", "period", "filed", "accepted"], True)
    assert q["present"]["NUM"] == dict.fromkeys(["adsh", "tag", "ddate", "qtrs", "uom", "value", "version", "coreg",
                                                 "segments"], True)
    assert [name for name, _size in q["files"]] == ["sub.txt", "num.txt", "readme.htm"]


def test_an_older_results_file_without_the_segments_column_is_read_and_said(tmp_path):
    listed, filings, _extra = _results_quarter()
    num = [c for c in reversed(NUMT) if c != "segments"]
    q = sdc.read_fsds_quarter(fsds_zip(tmp_path / "f.zip", filings, num=num, sub=list(reversed(SUBT))), listed)
    assert q["pair"]["clean"] == 7 and q["present"]["NUM"]["segments"] is False and q["missing"] == {}
    gone = sdc.read_fsds_quarter(fsds_zip(tmp_path / "g.zip", filings, num=[c for c in NUMT if c != "qtrs"],
                                          sub=[c for c in SUBT if c != "period"]), listed)
    assert gone["missing"] == {"sub.txt": ["period"], "num.txt": ["qtrs"]} and not gone["pair"]


# ── C. was the news already out ──────────────────────────────────────────────

def test_a_report_is_stale_when_a_release_came_two_or_more_days_before_it():
    q = D(2019, 8, 6)
    back = lambda d: q - dt.timedelta(days=d)
    assert sdc.fresh_or_stale([q], []) == [(q, "fresh_none", None)]
    assert sdc.fresh_or_stale([q], [q]) == [(q, "fresh_with", 0)]
    assert sdc.fresh_or_stale([q], [back(1)]) == [(q, "fresh_with", 1)]
    assert sdc.fresh_or_stale([q], [back(2)]) == [(q, "stale", 2)]
    assert sdc.fresh_or_stale([q], [back(1), back(20)]) == [(q, "stale", 20)], "the FIRST time the news was out"
    window = config.SEC_CHECK_RELEASE_WINDOW_DAYS
    assert sdc.fresh_or_stale([q], [back(window)]) == [(q, "stale", window)]
    assert sdc.fresh_or_stale([q], [back(window + 1), q + dt.timedelta(days=1)]) == [(q, "fresh_none", None)]
    assert (window, config.SEC_CHECK_FRESH_MAX_GAP_DAYS, config.SEC_CHECK_RELEASE_ITEM) == (45, 1, "2.02")


def _histories():
    return {
        # AAA: a release two weeks before its first 10-Q (stale), one the same day as its second (fresh)
        "CIK0000000001.json": history([("10-Q", "2019-08-06", ""), ("8-K", "2019-07-23", "2.02,9.01"),
                                       ("10-Q", "2019-11-05", ""), ("8-K", "2019-11-05", "2.02"),
                                       ("8-K", "2019-10-01", "5.02"),                 # not a results release
                                       ("10-K", "2020-02-20", ""), ("10-Q", "2018-11-06", "")],
                                      files=["CIK0000000001-submissions-001.json"]),
        # the overflow file is the lists alone, and holds an older 10-Q with no release (fresh)
        "CIK0000000001-submissions-001.json": history([("10-Q", "2019-05-07", ""), ("8-K/A", "2019-05-01", "2.02")]
                                                      )["filings"]["recent"],
        "CIK0000000002.json": history([("10-Q", "2023-05-04", ""), ("8-K", "2023-05-02", "2.02")]),
        "CIK0000000004.json": history([("20-F", "2023-03-01", "")]),                  # files no 10-Q
    }


def test_the_filing_histories_are_read_for_the_lists_companies_only(tmp_path):
    listed = names(AAA=1, BBB=2, CCC=3, GGA=4, GGB=4, ZZZ=None)
    members = {**_histories(), "CIK0000000099.json": history([("10-Q", "2019-08-06", "")])}
    c = sdc.read_freshness(history_zip(tmp_path / "s.zip", members), listed)
    assert (c["companies"], c["no_member"], c["with_tenq"]) == (3, 1, 2), "CCC has no file; the foreign filer no 10-Q"
    assert {y: dict(k) for y, k in c["by_year"].items()} == {
        2019: {"fresh_none": 1, "stale": 1, "fresh_with": 1}, 2023: {"stale": 1}}
    assert sorted(c["gaps"]) == [0, 2, 14] and not c["lost_keys"]
    # in a folder, and with a key gone: found all the same, and the key is named
    moved = {f"submissions/{k}": v for k, v in _histories().items()}
    del moved["submissions/CIK0000000002.json"]["filings"]["recent"]["items"]
    c = sdc.read_freshness(history_zip(tmp_path / "m.zip", moved), listed)
    assert c["companies"] == 3 and c["lost_keys"] == {"items": 1} and 2023 not in c["by_year"]


# ── D. the lines written beforehand ──────────────────────────────────────────

def _counts(total, months=40):
    return {"total": total, "months": months, "by_year": {}, "early": 0, "late": 0, "one_joint_filing": 0}


def _a(rule, fallback, **more):
    return {"read": True, "months_possible": 95, "signals": {"rule": _counts(rule, **more), "fallback": _counts(fallback, **more)}}


def _b(above=(200, 240), matched=0.8, clean=(0.9, 0.88), newest="2026q3"):
    q = lambda i: {"listed_above": above[i], "matched_share": matched, "clean_share": clean[i], "names_with_tenq": 1000}
    return {"read": True, "newest": newest, "quarters": {"2019q3": q(0), newest: q(1)}}


def test_the_go_and_stop_lines_are_read_against_the_numbers_written_down():
    need = config.SEC_CHECK_MIN_SIGNALS
    said = lambda a, b=None, c=None: [(answer, figures) for _line, answer, figures in sdc.verdicts(a, b or _b(), c or {"fresh_share": 0.5})]
    assert said(_a(need, need + 50))[0] == ("GO", f"{need} with the dollar floor")
    answer, figures = said(_a(need - 1, need))[0]
    assert answer == "GO" and "THE FALLBACK NAMED BEFOREHAND (no dollar floor)" in figures
    assert said(_a(need - 1, need - 1))[0][0] == "STOP"
    months = config.SEC_CHECK_MIN_SIGNAL_MONTHS
    assert said(_a(need, need, months=months))[1] == ("GO", f"{months} of 95")
    assert said(_a(need, need, months=months - 1))[1][0] == "STOP"
    # the months are those of the rule that goes on: here the fallback's
    mixed = _a(need - 1, need)
    mixed["signals"]["rule"]["months"], mixed["signals"]["fallback"]["months"] = months, months - 1
    assert said(mixed)[1][0] == "STOP"
    assert [x[0] for x in said({"read": False})[:2]] == ["CANNOT SAY", "CANNOT SAY"]


def test_the_results_estimate_prints_its_sum_and_stops_under_the_line():
    # (200 + 240) / 2 = 220 a quarter; 2019q1 to 2026q3 is 31 quarters; x 0.75 = 5,115; x 0.6 fresh = 3,069
    got = sdc.verdicts(_a(0, 0), _b(), {"fresh_share": 0.6})
    answer, figures = got[2][1:]
    assert answer == "GO" and figures == ("(200 + 240) / 2 = 220.0 a quarter; x 31 quarters (2019q1 to 2026q3) x 0.75 "
                                         "(three reports in four are 10-Qs) = 5,115; x 0.600 fresh = 3,069")
    assert sdc.verdicts(_a(0, 0), _b(), {"fresh_share": 0.58})[2][1] == "STOP", "2,967 is under 3,000"
    assert sdc.verdicts(_a(0, 0), _b(), {"fresh_share": None})[2][1] == "CANNOT SAY"
    assert "5,115 before freshness" in sdc.verdicts(_a(0, 0), _b(), {})[2][2]
    one_quarter = {"read": True, "newest": None, "quarters": {"2019q3": _b()["quarters"]["2019q3"]}}
    assert [v[1] for v in sdc.verdicts(_a(0, 0), one_quarter, {"fresh_share": 0.6})[2:]] == ["CANNOT SAY", "CANNOT SAY", "GO"]
    assert [v[1] for v in sdc.verdicts(_a(0, 0), {"quarters": {}}, {})[2:]] == ["CANNOT SAY"] * 3
    m, c = config.SEC_CHECK_MIN_MATCHED, config.SEC_CHECK_MIN_CLEAN_PAIR
    assert sdc.verdicts(_a(0, 0), _b(matched=m), {})[3][1] == "GO" and sdc.verdicts(_a(0, 0), _b(matched=m - 0.001), {})[3][1] == "STOP"
    assert sdc.verdicts(_a(0, 0), _b(clean=(c, c)), {})[4][1] == "GO"
    assert sdc.verdicts(_a(0, 0), _b(clean=(0.99, c - 0.001)), {})[4][1] == "STOP", "in EACH quarter read"
    assert len(got) == 5
    # with no company numbers for the list, its 10-Qs cannot be told from the rest: no STOP is read off a zero
    blind = sdc.verdicts(_a(0, 0), {**_b(), "has_ciks": False}, {"fresh_share": 0.6})
    assert [v[1] for v in blind[2:]] == ["CANNOT SAY", "CANNOT SAY", "GO"]


def test_every_number_in_config_is_the_one_the_decision_record_states():
    """Each sentence is built from config and must stand in the record word for word, in the part written before the
    check was run, so that neither the number nor the sentence can move alone."""
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    head = "\n### Number 23 (a): the data check, and the lines written before it (23 Dec)\n"
    assert text.count(head) == 1
    law = " ".join(re.split(r"\n##+ ", text.split(head, 1)[1])[0].replace("*", "").split())
    c = config
    first = dt.date.fromisoformat(c.SEC_CHECK_FROM)
    early = {"1": "January to March", "2": "April to June", "3": "July to September", "4": "October to December"}
    place = {"1": "first", "2": "second", "3": "third", "4": "last"}
    said = {
        ("CLUSTER_PEOPLE",): f"at least {c.SEC_CHECK_CLUSTER_PEOPLE} different officers or directors",
        ("CLUSTER_MIN_USD",): f"together they paid US${c.SEC_CHECK_CLUSTER_MIN_USD:,} or more",
        ("MAX_FILING_LAG_DAYS",): f"the trade was 0 to {c.SEC_CHECK_MAX_FILING_LAG_DAYS} days before the filing",
        ("CLUSTER_WINDOW_DAYS", "CLUSTER_QUIET_DAYS"):
            f"It counts {c.SEC_CHECK_CLUSTER_WINDOW_DAYS} calendar days for the 5 sessions and "
            f"{c.SEC_CHECK_CLUSTER_QUIET_DAYS} calendar days for the 60.",
        ("INSIDER_FIRST",):
            f"from the {place[c.SEC_CHECK_INSIDER_FIRST[-1]]} quarter of {c.SEC_CHECK_INSIDER_FIRST[:4]} to the newest",
        ("FSDS_EARLY", "FSDS_NEWEST_FLOOR"):
            f"{early[c.SEC_CHECK_FSDS_EARLY[-1]]} {c.SEC_CHECK_FSDS_EARLY[:4]}, and the newest one from "
            f"{c.SEC_CHECK_FSDS_NEWEST_FLOOR[:4]} or {int(c.SEC_CHECK_FSDS_NEWEST_FLOOR[:4]) + 1}",
        ("PERCENTILE",): f"at or above the {c.SEC_CHECK_PERCENTILE}th percentile of every filer's jump",
        ("RELEASE_WINDOW_DAYS", "FRESH_MAX_GAP_DAYS"):
            f"no results press release from that company in the {c.SEC_CHECK_RELEASE_WINDOW_DAYS} days before, or one "
            "filed the same day or the day before",
        ("MIN_SIGNALS", "FROM"):
            f"at least {c.SEC_CHECK_MIN_SIGNALS} signals on the scanner's NASDAQ names from {first.day} {first:%B %Y}",
        ("(the fallback)", "MIN_SIGNALS"):
            "the fallback named now is the same rule with no dollar floor, if that gives at least "
            f"{c.SEC_CHECK_MIN_SIGNALS}",
        ("MIN_SIGNAL_MONTHS",): f"a signal in at least {c.SEC_CHECK_MIN_SIGNAL_MONTHS} calendar months",
        ("MIN_RESULT_EVENTS",):
            f"an estimated {c.SEC_CHECK_MIN_RESULT_EVENTS:,} or more fresh reports at or above the cutoff",
        ("10Q_SHARE",): "times three quarters (one report in four is an annual report), times the fresh share",
        ("MIN_MATCHED",): f"at least {c.SEC_CHECK_MIN_MATCHED:.0%} of the list's names to have filed a 10-Q",
        ("MIN_CLEAN_PAIR",): f"at least {c.SEC_CHECK_MIN_CLEAN_PAIR:.0%} of all 10-Qs must carry the three figures cleanly",
        ("(no price)",): "It reads no price and no return.",
        ("(what comes after)",):
            "The pass mark for the exam itself is written and pushed after the check and before any price is run.",
        ("(no loosening)",): "A rule that misses a line is not loosened to get its numbers up.",
    }
    for which, sentence in said.items():
        assert sentence in law, (which, sentence)
    assert c.SEC_CHECK_10Q_SHARE == 0.75 and c.SEC_CHECK_FRESH_MAX_GAP_DAYS == 1 and c.SEC_CHECK_MAX_JUMP == 1.0
    assert (c.SEC_CHECK_MIN_SIGNALS, c.SEC_CHECK_MIN_SIGNAL_MONTHS, c.SEC_CHECK_MIN_RESULT_EVENTS) == (300, 24, 3000)
    assert (c.SEC_CHECK_MIN_MATCHED, c.SEC_CHECK_MIN_CLEAN_PAIR) == (0.70, 0.85)
    # the same first day, the same halves and the same "too few" line as the exam the rules would sit
    assert (c.SEC_CHECK_FROM, c.SEC_CHECK_LATE_FROM) == (c.LENS_TRIAL_FROM, c.LENS_TRIAL_LATE_FROM)
    assert c.SEC_CHECK_MIN_SIGNAL_MONTHS == c.LENS_TRIAL_MIN_MONTHS
    # the report's own labels are built from the same numbers
    assert sdc.VARIANTS[0][1:] == ("2+ people, US$100,000+", c.SEC_CHECK_CLUSTER_PEOPLE, c.SEC_CHECK_CLUSTER_MIN_USD)
    assert sdc.VARIANTS[1][1:] == ("2+ people, no floor", c.SEC_CHECK_CLUSTER_PEOPLE, 0)


def test_the_new_part_of_the_record_does_not_cut_the_four_way_tests_pass_mark():
    """tests/test_lens_trial_score.py reads the pass mark up to the next "## " heading: this part is a "###" inside it,
    so no heading of that size may come between them."""
    text = (ROOT / "docs" / "DECISIONS_2026-10-14.md").read_text(encoding="utf-8")
    after = text.split("\n## 23 Dec 2026: the other three screens take the same exam\n", 1)[1].split("\n## ", 1)[0]
    assert "### Number 23 (a): the data check" in after
    assert after.index("### Number 23 (a): what is known before he picks") < after.index("### Number 23 (a): the data check")


# ── the whole run, on made-up files ──────────────────────────────────────────

TODAY = D(2025, 11, 15)          # so the insider files run 2018q4 to 2025q3 and the newest results file is 2025q3


def _world(tmp_path, *, tickers=True, histories=True, skip=()) -> tuple[Shelf, pathlib.Path]:
    """A shelf holding everything a whole run asks for."""
    made = tmp_path / "made"
    made.mkdir(parents=True)
    shelf = Shelf()
    universe = made / "nasdaq.json"
    universe.write_text(json.dumps({"saved_at": "2025-11-14T16:00:00+00:00", "market": "nasdaq", "items": [
        {"symbol": s, "name": f"{s} Inc. - Common Stock", "sector": "", "yf": s} for s in ("AAA", "BBB", "CCC", "GGA", "GGB", "ZZZ")]}))
    if tickers:
        t = made / "tickers.json"
        t.write_text(json.dumps({"fields": ["cik", "name", "ticker", "exchange"], "data": [
            [1, "A", "AAA", "Nasdaq"], [2, "B", "BBB", "Nasdaq"], [3, "C", "CCC", "Nasdaq"], [4, "G", "GGA", "Nasdaq"],
            [4, "G", "GGB", "Nasdaq"], [9, "N", "NYX", "NYSE"]]}))
        shelf.files[config.SEC_CHECK_TICKERS_URL] = t
    officer, director = "Officer", "Director"
    quarters = {
        "2018q4": [form("z1", D(2018, 12, 20), 3, "CCC", [("31", director), ("32", officer)], [line(D(2018, 12, 19), 20_000, 10.0)])],
        "2019q1": [
            form("a1", D(2019, 3, 4), 1, "AAA", [("11", director)], [line(D(2019, 3, 1), 6000, 10.0)]),
            form("a2", D(2019, 3, 8), 1, "AAA", [("12", officer)], [line(D(2019, 3, 7), 5000, 10.0)]),
            # CCC signalled on 20 Dec 2018: 15 Jan is inside its quiet period
            form("c1", D(2019, 1, 15), 3, "CCC", [("31", director), ("33", director)], [line(D(2019, 1, 14), 20_000, 10.0)]),
            form("n1", D(2019, 2, 5), 9, "NYX", [("91", director), ("92", director)], [line(D(2019, 2, 4), 50_000, 10.0)]),
        ],
        "2019q2": [
            form("b1", D(2019, 5, 6), 2, "OLDB", [("21", director)], [line(D(2019, 5, 3), 1000, 10.0)]),
            form("b2", D(2019, 5, 7), 2, "OLDB", [("22", officer)], [line(D(2019, 5, 6), 500, 10.0)]),
        ],
        "2023q1": [form("c2", D(2023, 2, 1), 3, "CCC", [("31", director)], [line(D(2023, 1, 31), 20_000, 10.0)], flag="0"),
                   form("c3", D(2023, 2, 2), 3, "CCC", [("34", director)], [line(D(2023, 2, 1), 90_000, 10.0)], flag="1")],
    }
    empty = insider_zip(made / "empty.zip", [])
    for quarter in sdc.quarters(config.SEC_CHECK_INSIDER_FIRST, "2025q3"):
        if quarter in skip:
            continue
        path = empty
        if quarter in quarters:
            path = insider_zip(made / f"{quarter}.zip", quarters[quarter], flag_in="SUBMISSION" if quarter >= "2023q1" else None)
        elif quarter >= "2023q1":
            path = insider_zip(made / "empty-flag.zip", [], flag_in="SUBMISSION")
        shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter=quarter)] = path
    listed, filings, extra = _results_quarter()
    shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter=config.SEC_CHECK_FSDS_EARLY)] = fsds_zip(made / "early.zip", filings, extra=extra)
    shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter="2025q3")] = fsds_zip(
        made / "new.zip", [tenq("n1", 1, period="20250630"), tenq("n2", 2, period="20250630", now=101.0),
                           tenq("n3", 3, period="20250630", now=None), tenq("n4", 40, period="20250630", now=90.0)])
    if histories:
        shelf.files[config.SEC_CHECK_SUBMISSIONS_URL] = history_zip(made / "histories.zip", _histories())
    return shelf, universe


def _run(tmp_path, shelf, universe, *, ua=UA, freshness="yes", today=TODAY, fetch="shelf", more=()):
    out, there = io.StringIO(), tmp_path / "out"
    code = sdc.main(["--work", str(tmp_path / "work"), "--report", str(there / "r.md"), "--json", str(there / "r.json"),
                     "--universe", str(universe), "--freshness", freshness, *more],
                    env={sdc.UA_ENV: ua} if ua is not None else {}, out=out, fetch=shelf if fetch == "shelf" else fetch,
                    today=today)
    report = (there / "r.md").read_text(encoding="ascii") if (there / "r.md").exists() else ""
    counts = json.loads((there / "r.json").read_text(encoding="ascii")) if (there / "r.json").exists() else {}
    return code, out.getvalue(), report, counts


def test_a_whole_run_counts_what_was_put_on_the_shelf(tmp_path):
    shelf, universe = _world(tmp_path)
    code, log, report, counts = _run(tmp_path, shelf, universe)
    assert code == 0 and log.splitlines()[-1] == report.splitlines()[-1] == "SEC DATA CHECK: OK", log[-1500:]
    assert counts["last_line"] == "SEC DATA CHECK: OK" and log.isascii() and report.isascii()
    assert "It reads no price and no return." in report.replace("*", "")
    assert counts["list"] == {"names": 6, "with_cik": 5, "companies": 4, "saved": "2025-11-14", "tickers_in_file": 6}

    # A. 28 quarters read; the file for the quarter in progress is not out, and that is said, not a fault
    a = counts["insider"]
    assert a["quarters_read"] == sdc.quarters("2018q4", "2025q3") and len(a["quarters_read"]) == 28
    assert "The series ends at 2025q3: 2025q4 gave HTTP 404." in report
    assert a["funnel"]["form4"] == 9 and a["funnel"]["filings_qualifying"] == 8 and a["problems"]["plan_flagged"] == 1
    assert a["plan_flag_first"] == ["2023q1", ["SUBMISSION"]] and "first seen in 2023q1, in SUBMISSION" in report
    assert a["matched_by"] == "cik"
    assert a["matched"]["issuer_days"] == 8 and a["matched"]["by_cik"] == 7 and a["matched"]["by_symbol"] == 5
    assert a["matched"]["cik_only"] == 2, "BBB filed under its old ticker: found by its number"
    sig = a["signals_on_list"]
    # the rule: AAA on 8 Mar 2019 (two people, US$110,000). CCC's pair of 15 Jan is inside the quiet period of its
    # 20 Dec 2018 signal, which itself is before the first counted day.
    assert sig["rule"]["total"] == 1 and sig["rule"]["by_year"] == {"2019": 1} and sig["rule"]["months"] == 1
    assert (sig["rule"]["early"], sig["rule"]["late"], sig["rule"]["one_joint_filing"]) == (1, 0, 0)
    assert sig["fallback"]["total"] == 2, "BBB's two small buyers count only without the floor"
    assert sig["one_floor"]["total"] == 2 and sig["one_floor"]["late"] == 1, "AAA again, and CCC's one buyer in 2023"
    assert sig["one"]["total"] == 3 and sig["one"]["by_year"] == {"2019": 2, "2023": 1}
    assert a["signals_every_issuer"]["total"] == 2, "and the NYSE company, which is not on the list"
    assert a["signals_by_ticker"]["total"] == 1
    assert a["months_possible"] == 50, "January 2019 to February 2023, the last filing read"
    assert "7 and 87 calendar days stand in for them" in report and "5 sessions and 60 sessions" in report

    # B. the two quarters, and the newest was found by asking newest first
    b = counts["results"]
    assert sorted(b) == ["2019q3", "2025q3"]
    assert (b["2019q3"]["tenq"], b["2019q3"]["clean"], b["2019q3"]["listed_above"], b["2019q3"]["names_with_tenq"]) == (10, 6, 1, 3)
    assert (b["2025q3"]["tenq"], b["2025q3"]["clean"], b["2025q3"]["names_with_tenq"]) == (4, 3, 3)
    assert b["2025q3"]["listed_above"] == 1, "jumps -0.01, 0.001, 0.02: the cutoff is 0.0124 and only AAA clears it"
    assert "Not published yet (HTTP 404): 2025q4. The newest that could be read is 2025q3." in report
    assert (a["files_fetched"], a["refused_recent"]) == (28, [])
    assert "stands in for it" in report

    # C. and D.
    assert counts["freshness"] == {"by_year": {"2019": {"fresh_none": 1, "stale": 1, "fresh_with": 1}, "2023": {"stale": 1}},
                                   "fresh": 2, "all": 4, "companies": 3, "no_member": 1, "median_gap": 2}
    answers = [(v["line"].split(":")[0], v["answer"]) for v in counts["verdicts"]]
    assert answers == [("Insiders", "STOP"), ("Insiders", "STOP"), ("Results", "STOP"), ("Results", "STOP"), ("Results", "STOP")]
    assert counts["verdicts"][3]["figures"] == "3 names, 50.0% (2025q3)", "three of the list's six names filed a 10-Q"
    assert counts["verdicts"][4]["figures"] == "2019q3 60.0%, 2025q3 75.0%"
    assert "(1 + 1) / 2 = 1.0 a quarter; x 27 quarters (2019q1 to 2025q3) x 0.75" in counts["verdicts"][2]["figures"]
    assert "1 with the dollar floor, 2 without" in counts["verdicts"][0]["figures"]

    # how the SEC was asked: every address is the SEC's, each file once, the big one with a time limit
    asked = [url for url, _kind, _how in shelf.asked]
    assert len(asked) == len(set(asked)) == 1 + 29 + 3 + 1 and all(sdc.sec_address(u) for u in asked)
    assert asked[0] == config.SEC_CHECK_TICKERS_URL and asked[-1] == config.SEC_CHECK_SUBMISSIONS_URL
    how = {url: how for url, _kind, how in shelf.asked}
    assert how[config.SEC_CHECK_SUBMISSIONS_URL] == {"max_seconds": config.SEC_CHECK_BIG_DOWNLOAD_MAX_S}
    assert how[config.SEC_CHECK_INSIDER_URL.format(quarter="2025q4")] == {"may_be_missing": True}
    assert how[config.SEC_CHECK_INSIDER_URL.format(quarter="2024q4")] == {"may_be_missing": False}
    assert how[config.SEC_CHECK_FSDS_URL.format(quarter="2019q3")] == {"may_be_missing": False}
    assert list((tmp_path / "work").iterdir()) == [], "every download is deleted once read"


def test_without_the_freshness_step_the_rest_stands_and_the_run_is_partial(tmp_path):
    shelf, universe = _world(tmp_path)
    code, log, report, counts = _run(tmp_path, shelf, universe, freshness="no")
    assert code == 0 and log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (the freshness step was not run)"
    assert config.SEC_CHECK_SUBMISSIONS_URL not in [u for u, _k, _h in shelf.asked]
    assert counts["insider"]["signals_on_list"]["rule"]["total"] == 1 and "freshness" not in counts
    assert counts["verdicts"][2]["answer"] == "CANNOT SAY" and "before freshness" in counts["verdicts"][2]["figures"]
    assert log.count("::warning title=SEC data check::") == 1
    # the same when the big file is refused, or breaks while it is read: parts A and B are in the report
    shelf, universe = _world(tmp_path / "2", histories=False)
    shelf.answers[config.SEC_CHECK_SUBMISSIONS_URL] = sdc.Fetched(sdc.REFUSED, "HTTP 403")
    _code, log, report, counts = _run(tmp_path / "2", shelf, universe)
    assert log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (the filing-history file could not be fetched)"
    assert "COULD NOT FETCH (HTTP 403). Parts A and B stand without it." in report.replace("*", "")
    shelf, universe = _world(tmp_path / "3")
    broken = tmp_path / "3" / "made" / "broken.zip"
    broken.write_bytes(b"PK\x03\x04 not really a zip")
    shelf.files[config.SEC_CHECK_SUBMISSIONS_URL] = broken
    code, log, report, counts = _run(tmp_path / "3", shelf, universe)
    assert code == 0 and log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (the freshness step failed)"
    assert "The step failed (BadZipFile). Parts A and B stand without it." in report
    assert counts["insider"]["signals_on_list"]["rule"]["total"] == 1 and sorted(counts["results"]) == ["2019q3", "2025q3"]


def test_a_refused_quarter_is_said_as_could_not_fetch_and_never_counted_as_empty(tmp_path):
    shelf, universe = _world(tmp_path, skip=("2019q1",))
    shelf.answers[config.SEC_CHECK_INSIDER_URL.format(quarter="2019q1")] = sdc.Fetched(sdc.REFUSED, "a web page came back, not the file")
    code, log, report, counts = _run(tmp_path, shelf, universe)
    assert code == 0 and log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (insider file 2019q1 could not be fetched)"
    assert "| 2019q1 | - | a web page came back, not the file |" in report
    assert "2019q1" not in counts["insider"]["quarters_read"] and len(counts["insider"]["quarters_read"]) == 27


def test_a_refused_recent_quarter_is_not_read_as_not_published_yet(tmp_path):
    """Only HTTP 404 says a file is not out. A refusal of a recent quarter used to end the series quietly, and the
    run still said OK on counts a quarter or two short."""
    # insiders: 2025q2 is refused, 2025q3 comes, 2025q4 is not out
    shelf, universe = _world(tmp_path, skip=("2025q2",))
    shelf.answers[config.SEC_CHECK_INSIDER_URL.format(quarter="2025q2")] = sdc.Fetched(sdc.REFUSED, "HTTP 503")
    code, log, report, counts = _run(tmp_path, shelf, universe)
    assert code == 0 and log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (insider file 2025q2 could not be fetched)"
    read = counts["insider"]["quarters_read"]
    assert "2025q2" not in read and read[-1] == "2025q3" and len(read) == 27, "the quarter after it is still asked for"
    assert counts["insider"]["refused_recent"] == ["2025q2"]
    assert "| 2025q2 | - | HTTP 503 |" in report and "The series ends at 2025q3: 2025q4 gave HTTP 404." in report
    assert "COULD NOT FETCH 2025q2: refused, not HTTP 404" in report.replace("*", "")
    assert shelf.asked[[u for u, _k, _h in shelf.asked].index(
        config.SEC_CHECK_INSIDER_URL.format(quarter="2025q2"))][2] == {"may_be_missing": True}
    # the newest one that is out is refused: the series is NOT said to end before it
    shelf, universe = _world(tmp_path / "2", skip=("2025q3",))
    shelf.answers[config.SEC_CHECK_INSIDER_URL.format(quarter="2025q3")] = sdc.Fetched(
        sdc.REFUSED, "a web page came back, not the file")
    _code, log, report, counts = _run(tmp_path / "2", shelf, universe)
    assert log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (insider file 2025q3 could not be fetched)"
    assert "The series ends at 2025q2" not in report and counts["insider"]["quarters_read"][-1] == "2025q2"
    assert config.SEC_CHECK_INSIDER_URL.format(quarter="2025q4") in [u for u, _k, _h in shelf.asked]
    # results: 2025q4 is not out (404), 2025q3 is refused, so 2025q2 stands in and the run says so
    shelf, universe = _world(tmp_path / "3")
    new = shelf.files.pop(config.SEC_CHECK_FSDS_URL.format(quarter="2025q3"))
    shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter="2025q2")] = new
    shelf.answers[config.SEC_CHECK_FSDS_URL.format(quarter="2025q3")] = sdc.Fetched(sdc.REFUSED, "HTTP 429")
    code, log, report, counts = _run(tmp_path / "3", shelf, universe)
    assert code == 0
    assert log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (results file 2025q3 was refused; the older 2025q2 stands in)"
    assert sorted(counts["results"]) == ["2019q3", "2025q2"]
    plain = report.replace("*", "")
    assert "- 2025q3: COULD NOT FETCH (HTTP 429)" in plain and "Not published yet (HTTP 404): 2025q4." in plain
    assert "2025q3 was refused, not HTTP 404, so the newest quarter read here (2025q2) may not be the newest" in plain
    assert "x 26 quarters (2019q1 to 2025q2)" in counts["verdicts"][2]["figures"]
    # every recent results quarter refused: no quarter stands in, and each refusal is named
    shelf, universe = _world(tmp_path / "4")
    del shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter="2025q3")]
    for quarter in sdc.newest_first(TODAY):
        shelf.answers[config.SEC_CHECK_FSDS_URL.format(quarter=quarter)] = sdc.Fetched(sdc.REFUSED, "HTTP 403")
    _code, log, report, counts = _run(tmp_path / "4", shelf, universe)
    assert log.splitlines()[-1] == "SEC DATA CHECK: PARTIAL (no recent results file could be fetched)"
    assert sorted(counts["results"]) == ["2019q3"] and report.replace("*", "").count("COULD NOT FETCH (HTTP 403)") == 3
    # once the run has stopped asking, the older quarters are not walked through one by one
    shelf, universe = _world(tmp_path / "5")
    del shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter="2025q3")]
    for quarter in sdc.newest_first(TODAY):
        shelf.answers[config.SEC_CHECK_FSDS_URL.format(quarter=quarter)] = sdc.Fetched(
            sdc.REFUSED, f"{sdc.NOT_ASKED}: the SEC had refused 2 files in this run")
    _run(tmp_path / "5", shelf, universe)
    assert [u for u, _k, _h in shelf.asked if "financial-statement" in u and "2025" in u] == [
        config.SEC_CHECK_FSDS_URL.format(quarter="2025q4")]


def test_files_that_came_but_could_not_be_counted_are_a_finding_not_a_refusal(tmp_path):
    """COULD NOT FETCH means the SEC gave no file. A renamed column in every file is PARTIAL, with the column's name:
    the owner's manual sends COULD NOT FETCH to "run it again later", which would bury the finding."""
    shelf, universe = _world(tmp_path)
    made = tmp_path / "made"
    renamed = insider_zip(made / "renamed.zip", [], trn=[c.replace("TRANS_CODE", "TRANSACTION_CODE") for c in TRN])
    for url in list(shelf.files):
        if "insider-transactions" in url:
            shelf.files[url] = renamed
    _listed, filings, extra = _results_quarter()
    no_ddate = fsds_zip(made / "no-ddate.zip", filings, num=[c.replace("ddate", "date") for c in NUMT])
    for quarter in (config.SEC_CHECK_FSDS_EARLY, "2025q3"):
        shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter=quarter)] = no_ddate
    code, log, report, counts = _run(tmp_path, shelf, universe)
    last = log.splitlines()[-1]
    assert code == 0 and last.startswith("SEC DATA CHECK: PARTIAL (insider file 2018q4 lacks a column the rule needs; "), last
    plain = report.replace("*", "")
    assert "COLUMN NOT FOUND NONDERIV_TRANS: TRANS_CODE (2018q4 to 2025q3, 28 quarters)" in plain
    assert "COLUMN NOT FOUND in num.txt: ddate. This quarter could not be counted." in plain
    assert [v["answer"] for v in counts["verdicts"]] == ["CANNOT SAY"] * 5
    # the same with the ticker file refused on top: files still came, so it is still not "the SEC gave no file"
    shelf.files.pop(config.SEC_CHECK_TICKERS_URL)
    shelf.answers[config.SEC_CHECK_TICKERS_URL] = sdc.Fetched(sdc.REFUSED, "HTTP 503")
    shelf.asked.clear()
    _code, log, _report, _counts = _run(tmp_path / "again", shelf, universe)
    assert log.splitlines()[-1].startswith("SEC DATA CHECK: PARTIAL (the SEC's ticker file could not be fetched; ")
    # no insider file at all (the address has moved: asked three times, not thirty), the ticker file refused, and
    # only the results files came, uncountable: files came, so still a finding
    for url in list(shelf.files):
        if "insider-transactions" in url:
            del shelf.files[url]
    shelf.asked.clear()
    _code, log, report, _counts = _run(tmp_path / "moved", shelf, universe)
    assert log.splitlines()[-1].startswith("SEC DATA CHECK: PARTIAL (the SEC's ticker file could not be fetched; ")
    assert len([u for u, _k, _h in shelf.asked if "_form345.zip" in u]) == config.SEC_CHECK_MAX_MISSING_IN_A_ROW == 3
    assert [u for u, _k, _h in shelf.asked].count(config.SEC_CHECK_INSIDER_PAGE) == 1, "and the SEC's page of them once"
    assert "3 files answered HTTP 404 before any was read: the address pattern may have changed." in report
    # the line's own rule, on its own
    run = sdc.Run(out=io.StringIO())
    assert sdc.last_line(run, {"read": False, "fetched": 3}, {"read": False}) == "SEC DATA CHECK: PARTIAL (no part could be counted)"
    assert sdc.last_line(run, {"read": False, "fetched": 0}, {"read": False, "fetched": 0}) == \
        "SEC DATA CHECK: PARTIAL (no part could be counted)", "nothing refused and nothing read is not a refusal either"
    run.unfetched.append("ticker file: HTTP 503")
    assert sdc.last_line(run, {"read": False, "fetched": 0}, {"read": False, "fetched": 0}) == \
        "SEC DATA CHECK: COULD NOT FETCH (ticker file: HTTP 503)"
    assert sdc.last_line(run, {"read": False, "fetched": 0}, {"read": False, "fetched": 1}).startswith("SEC DATA CHECK: PARTIAL (")


def test_when_the_sec_gives_nothing_the_last_line_says_could_not_fetch(tmp_path):
    _shelf, universe = _world(tmp_path)
    asked = []

    def refuse(url, dest, kind, **how):
        asked.append(url)
        if len(asked) > config.SEC_CHECK_MAX_REFUSALS:
            return sdc.Fetched(sdc.REFUSED, f"{sdc.NOT_ASKED}: the SEC had refused 2 files in this run")
        return sdc.Fetched(sdc.REFUSED, "HTTP 403")

    code, log, report, counts = _run(tmp_path, None, universe, fetch=refuse)
    assert code == 0, "a refusal is an answer, not a crash"
    assert log.splitlines()[-1].startswith("SEC DATA CHECK: COULD NOT FETCH (ticker file: HTTP 403; insider 2018q4: HTTP 403; ")
    assert report.splitlines()[-1] == log.splitlines()[-1]
    assert "Nothing could be counted for the insiders' rule." in report.replace("*", "")
    assert "Nothing could be counted for the results rule." in report.replace("*", "")
    assert [v["answer"] for v in counts["verdicts"]] == ["CANNOT SAY"] * 5
    assert len(asked) <= 6, "once the run has stopped asking, a part gives up after one more word, not thirty"
    assert "Stopped at 2019q1: not asked for: the SEC had refused 2 files in this run." in report


def test_a_missing_column_in_a_real_run_is_a_finding_with_its_name_not_a_crash(tmp_path):
    shelf, universe = _world(tmp_path)
    made = tmp_path / "made"
    forms = [form("a1", D(2019, 3, 4), 1, "AAA", [("11", "Director")], [line(D(2019, 3, 1))])]
    shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter="2019q1")] = insider_zip(
        made / "renamed.zip", forms, trn=[c.replace("TRANS_ACQUIRED_DISP_CD", "ACQUIRED_DISPOSED") for c in TRN])
    listed, filings, extra = _results_quarter()
    shelf.files[config.SEC_CHECK_FSDS_URL.format(quarter="2019q3")] = fsds_zip(
        made / "no-accepted.zip", filings, sub=[c for c in SUBT if c != "accepted"])
    code, log, report, counts = _run(tmp_path, shelf, universe)
    assert code == 0 and log.splitlines()[-1].startswith("SEC DATA CHECK: PARTIAL (")
    assert "COLUMN NOT FOUND NONDERIV_TRANS: TRANS_ACQUIRED_DISP_CD (2019q1)" in report.replace("*", "")
    assert "header change, 2019q1 NONDERIV_TRANS: added ACQUIRED_DISPOSED; dropped TRANS_ACQUIRED_DISP_CD" in report
    assert "insider file 2019q1 lacks a column the rule needs" in log.splitlines()[-1]
    assert "accepted NO" in report and "sub.txt of 2019q3 has no column named accepted" in "; ".join(
        w for w in log.splitlines() if w.startswith("SEC DATA CHECK")) + report + str(counts)
    assert "2019q1" not in counts["insider"]["quarters_read"]


def test_without_the_ticker_file_names_are_matched_by_ticker_and_that_is_said(tmp_path):
    shelf, universe = _world(tmp_path, tickers=False)
    shelf.answers[config.SEC_CHECK_TICKERS_URL] = sdc.Fetched(sdc.REFUSED, "HTTP 503")
    code, log, report, counts = _run(tmp_path, shelf, universe)
    assert code == 0 and "SEC DATA CHECK: PARTIAL (the SEC's ticker file could not be fetched" in log.splitlines()[-1]
    assert counts["insider"]["matched_by"] == "ticker" and "by the ticker as typed (the SEC's ticker file could not be read)" in report
    assert counts["insider"]["signals_on_list"]["rule"]["total"] == 1, "AAA is found by its ticker"
    assert counts["insider"]["signals_on_list"]["fallback"]["total"] == 1, "BBB, filed under its old ticker, is not"
    assert "Not run: without the SEC's ticker file" in report


# ── the list of purchases for the exam ───────────────────────────────────────

def _listed(tmp_path, shelf, universe, **how):
    """A whole run with --lines-out: (the log, the report, the counts, the list; None when none was written)."""
    path = tmp_path / "out" / "lines" / "insider_lines.json.gz"
    code, log, report, counts = _run(tmp_path, shelf, universe, more=["--lines-out", str(path)], **how)
    assert code == 0, log[-2000:]
    return log, report, counts, json.loads(gzip.decompress(path.read_bytes())) if path.exists() else None


def _put(shelf, tmp_path, quarter, forms, **how):
    shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter=quarter)] = insider_zip(
        tmp_path / "made" / f"own-{quarter}.zip", forms, **how)


def test_the_list_holds_every_qualifying_form_in_its_order(tmp_path):
    shelf, universe = _world(tmp_path)
    log, _report, _counts, doc = _listed(tmp_path, shelf, universe)
    assert list(doc) == ["kind", "schema", "made_at", "quarters", "first_filing", "last_filing", "whole", "missing",
                         "tickers", "forms"]
    assert (doc["kind"], doc["schema"]) == ("insider-lines", 1)
    assert dt.datetime.fromisoformat(doc["made_at"]).utcoffset() == dt.timedelta(0)
    assert doc["quarters"] == sdc.quarters("2018q4", "2025q3") and doc["whole"] is True
    assert doc["missing"] == [["2025q4", "HTTP 404; the quarter is not over"]], "said, and not held against the series"
    assert (doc["first_filing"], doc["last_filing"]) == ("2018-12-20", "2023-02-01")
    assert doc["tickers"] == [["AAA", 1, "Nasdaq"], ["BBB", 2, "Nasdaq"], ["CCC", 3, "Nasdaq"], ["GGA", 4, "Nasdaq"],
                              ["GGB", 4, "Nasdaq"], ["NYX", 9, "NYSE"]], "the SEC file's own order, every exchange"
    assert doc["forms"] == [
        [1, "2019-03-04", "a1", [[1, 1]], [["2019-03-01", 6000.0, 10.0]]],
        [1, "2019-03-08", "a2", [[2, 1]], [["2019-03-07", 5000.0, 10.0]]],
        [2, "2019-05-06", "b1", [[1, 1]], [["2019-05-03", 1000.0, 10.0]]],
        [2, "2019-05-07", "b2", [[2, 1]], [["2019-05-06", 500.0, 10.0]]],
        [3, "2018-12-20", "z1", [[1, 1], [2, 1]], [["2018-12-19", 20000.0, 10.0]]],
        [3, "2019-01-15", "c1", [[1, 1], [3, 1]], [["2019-01-14", 20000.0, 10.0]]],      # 1 is the person of z1
        [3, "2023-02-01", "c2", [[1, 1]], [["2023-01-31", 20000.0, 10.0]]],               # ... four years on too
        [9, "2019-02-05", "n1", [[1, 1], [2, 1]], [["2019-02-04", 50000.0, 10.0]]]], "NYX is not on the scanner's list"
    assert all(type(x) is float for form in doc["forms"] for line_ in form[4] for x in line_[1:])
    assert not list((tmp_path / "out" / "lines").glob("*.part")) and list((tmp_path / "work").iterdir()) == []


def test_only_the_lines_that_qualify_are_in_it_and_every_filer_is_with_a_tick_or_without(tmp_path):
    shelf, universe = _world(tmp_path)
    fund = [("900", "TenPercentOwner"), ("0011", "Director"), ("901", "Officer"), ("901", "Other")]
    _put(shelf, tmp_path, "2019q1", _funnel_forms() + [
        form("with-a-fund", D(2019, 3, 11), 1, "AAA", fund, [
            line(D(2019, 3, 8), 0.5, 10.123456789), line(D(2019, 3, 8), code="S", acq="D"),
            line(D(2019, 3, 1)), line(D(2019, 3, 9), 7, 8.0)])], flag_in="SUBMISSION")
    _log, _report, counts, doc = _listed(tmp_path, shelf, universe)
    first = [f for f in doc["forms"] if f[0] == 1]
    assert [f[2] for f in first] == ["ok", "on-the-edge", "with-a-fund"], (
        "no amendment, no Form 5, no sale, no plan, no holder alone, nothing late, untitled, unpriced or undated")
    assert first[0][4] == [["2019-03-06", 1000.0, 10.0], ["2019-03-08", 500.0, 20.0]]
    assert first[2][3] == [[2, 0], [1, 1], [3, 1]], "the fund is there without a tick; 0011 is the person 11; 901 is ticked once"
    assert first[2][4] == [["2019-03-08", 0.5, 10.123456789], ["2019-03-09", 7.0, 8.0]], "unrounded, and only those that qualify"
    assert [f[2] for f in doc["forms"] if f[0] in (2, 3) and f[1] == "2019-03-08"] == ["no-ticker", "two-tickers"]
    assert not any(f[2] in ("bad-cik", "holder", "planned", "amendment") for f in doc["forms"])
    # the list is the counts' own reading: a form for a form, a line for a line
    funnel = counts["insider"]["funnel"]
    assert len(doc["forms"]) == funnel["filings_qualifying"] - counts["insider"]["problems"]["issuer_cik_unreadable"]
    # a plan ticked on a LINE leaves that line out and keeps the other
    q = sdc.read_insider_quarter(insider_zip(tmp_path / "l.zip", [form("a", FILED, 1, "AAA", INSIDER, [
        line(D(2019, 3, 6), flag="1"), line(D(2019, 3, 7), 10, 5.0)])], flag_in="NONDERIV_TRANS"))
    assert [f.lines for f in q["forms"]] == [((D(2019, 3, 7), 10.0, 5.0),)]


def test_filers_are_numbered_by_first_filing_not_by_file_order_and_blanks_are_nobody():
    f = lambda cik, day, acc, *filers: sdc.Form(cik, day, acc, tuple((x, True) for x in filers), ((day, 1.0, 1.0),))
    a = {"forms": [f(5, D(2020, 1, 3), "b", "77", "66"), f(5, D(2020, 1, 2), "z", "88"), f(5, D(2020, 1, 3), "a", "66"),
                   f(4, D(2021, 1, 1), "k", "77"), f(5, D(2020, 1, 3), "a", "66")],
         "quarters_read": ["2020q1"], "missing": [], "whole": True}
    doc, twice = sdc.purchase_list(a, [], "now")
    assert [(x[0], x[2], [who for who, _ in x[3]]) for x in doc["forms"]] == [
        (4, "k", [1]), (5, "z", [1]), (5, "a", [2]), (5, "b", [3, 2])], "77 is 1 in one company and 3 in the other"
    assert twice == 1, "the same form in two files is one form"
    empty, _ = sdc.purchase_list({"forms": [], "quarters_read": [], "missing": [], "whole": False}, [], "now")
    assert (empty["first_filing"], empty["last_filing"], empty["forms"]) == (None, None, [])


def test_two_forms_with_a_blank_filer_number_do_not_share_a_person(tmp_path):
    q = sdc.read_insider_quarter(insider_zip(tmp_path / "q.zip", [
        form("a", FILED, 1, "AAA", [("", "Director")], [line(D(2019, 3, 6))]),
        form("b", FILED, 1, "AAA", [("", "Director")], [line(D(2019, 3, 7))])]))
    doc, _ = sdc.purchase_list({"forms": q["forms"], "quarters_read": [], "missing": [], "whole": True}, [], "now")
    assert [x[3] for x in doc["forms"]] == [[[1, 1]], [[2, 1]]]


def test_no_name_no_filer_number_and_no_user_agent_is_in_the_list_or_its_words(tmp_path):
    shelf, universe = _world(tmp_path)
    people = [("7700001", "Director"), ("0007700002", "TenPercentOwner")]
    _put(shelf, tmp_path, "2019q1", [form("p1", D(2019, 3, 4), 1, "AAA", people, [line(D(2019, 3, 1))])])
    log, _report, _counts, doc = _listed(tmp_path, shelf, universe)
    assert [f[3] for f in doc["forms"] if f[2] == "p1"] == [[[1, 1], [2, 0]]]
    for text in (json.dumps(doc), log):
        assert "77000" not in text and "Somebody" not in text and "Some Co" not in text and "nobody named" not in text
        assert _leaks(text) == []
    raw = (tmp_path / "out" / "lines" / "insider_lines.json.gz").read_bytes()
    assert raw[:2] == b"\x1f\x8b" and _leaks(gzip.decompress(raw).decode("ascii")) == []


def test_the_log_says_what_is_in_the_list_and_the_report_and_the_counts_do_not_move(tmp_path):
    shelf, universe = _world(tmp_path)
    _put(shelf, tmp_path, "2020q1", [
        form("r1", D(2020, 2, 3), 1, "AAA", [("11", "Director")], [line(D(2020, 1, 31), 10, 5.0), line(D(2020, 1, 31), 10, 5.0)]),
        form("r2", D(2020, 2, 3), 1, "AAA", [("900", "Other"), ("12", "Officer")], [line(D(2020, 1, 31), 10, 5.0)]),
        form("r3", D(2020, 2, 4), 1, "AAA", [("12", "Officer")], [line(D(2020, 1, 31), 10, 5.0), line(D(2020, 1, 31), 11, 5.0)]),
        form("r4", D(2020, 2, 4), 2, "BBB", [("12", "Officer")], [line(D(2020, 1, 31), 10, 5.0)])])
    log, report, counts, doc = _listed(tmp_path, shelf, universe)
    block = log.split("The list of purchases for the exam (counts only)\n", 1)[1].split("\n\n", 1)[0].splitlines()
    size = (tmp_path / "out" / "lines" / "insider_lines.json.gz").stat().st_size
    assert block[:11] == [
        "  quarters: 28 read, the series is whole", "  no file for 2025q4: HTTP 404; the quarter is not over",
        "  forms: 12, companies: 4, lines: 14, filers (counted company by company): 11",
        "  first filing day: 2018-12-20, last filing day: 2023-02-01",
        "  forms by year: 2018 1, 2019 6, 2020 4, 2023 1", "  forms that list more than one filer: 4",
        "  lines with the trade day, shares and price of a line on an earlier form of the same company: 2; "
        "forms left without a line once those are taken out: 1",        # r2 whole, one line of r3; two on r1 are r1's own
        "  tickers in the file: 6", f"  size of the file: {size / 1e6:.1f} MB",
        "  five rows as an example (company number, filing day, number of filers, lines as day / shares / price):",
        "    1, 2019-03-04, 1, 2019-03-01 / 6000 / 10"]
    assert len(block) == 15
    # without the option: the same report and the same counts to the letter, no block, no file
    shelf.asked.clear()
    code, plain_log, plain_report, plain_counts = _run(tmp_path / "plain", shelf, universe)
    assert code == 0 and plain_report == report and plain_counts == counts
    assert "The list of purchases" not in plain_log + report and not (tmp_path / "plain" / "out" / "lines").exists()


def test_no_list_is_left_when_no_insider_file_could_be_read(tmp_path):
    shelf, universe = _world(tmp_path)
    for url in [u for u in shelf.files if "_form345.zip" in u]:
        del shelf.files[url]
    old = tmp_path / "out" / "lines" / "insider_lines.json.gz"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"another run's list")
    log, _report, _counts, doc = _listed(tmp_path, shelf, universe)
    assert doc is None and "NOT written: no insider file could be read" in log


# ── a quarter that is not at its usual address ───────────────────────────────

CHRISTMAS = D(2026, 12, 24)      # 2026q4 is not over, 2026q3 ended 85 days ago, 2026q2 177 days ago
OLD = "https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/"


def _page(*hrefs) -> bytes:
    links = "".join(f'<li><a class="x" href="{h}">a file</a></li>' for h in hrefs)
    return f"<!DOCTYPE html>\n<html><head><title>Data Sets</title></head><body>{links}</body></html>".encode()


def _december(tmp_path, *hrefs, page=None):
    """The shelf as it stood on 24 Dec 2026: every quarter to 2026q1 at its address, 2026q2 and 2026q3 at none."""
    shelf, universe = _world(tmp_path)
    empty = insider_zip(tmp_path / "made" / "empty-late.zip", [], flag_in="SUBMISSION")
    for quarter in ("2025q4", "2026q1"):
        shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter=quarter)] = empty
    if hrefs or page is not None:
        (tmp_path / "made" / "page.html").write_bytes(page or _page(*hrefs))
        shelf.files[config.SEC_CHECK_INSIDER_PAGE] = tmp_path / "made" / "page.html"
    return shelf, universe


def _new_file(tmp_path, acc, day, cik=1):
    return insider_zip(tmp_path / "made" / f"{acc}.zip", [
        form(acc, day, cik, "AAA", [("11", "Director")], [line(day - dt.timedelta(days=1), 100, 10.0)])], flag_in="SUBMISSION")


def _asked(shelf):
    return [u for u, _k, _h in shelf.asked]


@pytest.mark.parametrize("name", ["2026q2_form345.zip", "2026Q2_form345.zip", "2026-q2-form345.zip", "2026_q2_form345_0.zip",
                                  "form345_q22026.zip", "insider%202026%20Q2%20345.zip"])
def test_a_quarters_file_is_known_by_its_name_in_any_usual_spelling(name):
    url = "https://www.sec.gov/files/elsewhere/" + name
    assert sdc.links_to(_page("/files/elsewhere/" + name).decode(), "2026q2") == ([url], 0)
    for other in ("2026q1", "2026q3", "2025q2", "2016q2"):
        assert sdc.links_to(_page("/files/elsewhere/" + name).decode(), other) == ([], 0), other


def test_only_the_secs_own_https_links_are_kept_in_the_pages_order():
    name = "2026q2_form345.zip"
    page = _page("/files/b/" + name, "https://www.sec.gov/files/a/" + name + "#top", "/files/b/" + name,          # the last is a repeat
                 "http://www.sec.gov/files/c/" + name, "https://example.org/" + name, "//example.org/" + name,
                 "https://www.sec.gov.example.org/" + name, "https://someone" + AT + "www.sec.gov/" + name,
                 "https://www.sec.gov:8443/" + name, "/files/12026q2_form345.zip", "/files/2026q2.zip",
                 "/files/2026q2_form345.pdf", "/2026q2_form345.zip/readme.htm", "https://[bad/" + name, "", "#")
    assert sdc.links_to(page.decode(), "2026q2") == (["https://www.sec.gov/files/b/" + name, "https://www.sec.gov/files/a/" + name], 6)
    amp = _page("/files/get/2026q2_form345.zip?a=1&amp;b=2").decode()
    assert sdc.links_to(amp, "2026q2") == (["https://www.sec.gov/files/get/2026q2_form345.zip?a=1&b=2"], 0)


def test_a_quarter_that_moved_is_found_through_the_secs_page(tmp_path):
    shelf, universe = _december(tmp_path, OLD + "2026q1_form345.zip", "/files/first/2026q2_form345.zip",
                                "/files/second/2026-q2-form345.zip", "/files/new/2026Q3_form345.zip")
    q2, q3 = "https://www.sec.gov/files/second/2026-q2-form345.zip", "https://www.sec.gov/files/new/2026Q3_form345.zip"
    shelf.files[q2], shelf.files[q3] = _new_file(tmp_path, "m2", D(2026, 5, 6)), _new_file(tmp_path, "m3", D(2026, 9, 30))
    log, report, counts, doc = _listed(tmp_path, shelf, universe, today=CHRISTMAS)
    asked = _asked(shelf)
    assert asked.count(config.SEC_CHECK_INSIDER_PAGE) == 1, "the page is fetched once a run"
    assert next(k for u, k, _h in shelf.asked if u == config.SEC_CHECK_INSIDER_PAGE) == "page"
    assert asked.index("https://www.sec.gov/files/first/2026q2_form345.zip") < asked.index(q2), "in the page's order"
    assert counts["insider"]["quarters_read"] == doc["quarters"] == sdc.quarters("2018q4", "2026q3")
    assert doc["whole"] is True and [m[0] for m in doc["missing"]] == ["2026q4"] and doc["last_filing"] == "2026-09-30"
    assert [f[3] for f in doc["forms"] if f[2] in ("m2", "m3")] == [[[1, 1]], [[1, 1]]], "11 has been filer 1 since 2019"
    for quarter, url in (("2026q2", q2), ("2026q3", q3)):
        assert f"{quarter} was not at that address (HTTP 404)." in report and f"it came from there: {url}" in report
        assert f"{quarter}: that page gives another address: {url}" in log
    assert "The series ends at 2026q3: 2026q4 gave HTTP 404." in report and "MISSING" not in report
    assert log.splitlines()[-1] == "SEC DATA CHECK: OK"


@pytest.mark.parametrize("what, said, whole_without_q3", [
    ("no page", "the SEC's page of these files could not be read (HTTP 404)", False),
    ("no link", "the SEC's page of these files has no link to it", True),
    ("same", "the SEC's page of these files gives the same address", True),
    ("elsewhere", "the SEC's page of these files links to it on another website, which this check does not ask", True),
    ("dead link", "the SEC's page of these files gives another address, and that one did not give the file either", True)])
def test_an_old_quarter_with_no_file_is_missing_and_never_called_not_out_yet(tmp_path, what, said, whole_without_q3):
    away = "https://example.org/2026q2_form345.zip"
    hrefs = {"no page": [], "no link": [OLD + "2026q1_form345.zip"], "same": [OLD + "2026q2_form345.zip"],
             "elsewhere": [away], "dead link": ["/files/x/2026q2_form345.zip"]}[what]
    shelf, universe = _december(tmp_path, *hrefs)
    log, report, counts, doc = _listed(tmp_path, shelf, universe, today=CHRISTMAS)
    plain = report.replace("*", "")
    assert "MISSING 2026q2: HTTP 404, and " in plain and f"Its address may have changed: {said}." in plain
    if what in ("no page", "no link"):
        assert "and the quarter ended 177 days ago, so its file should be out." in plain
    assert "| 2026q2 | - | HTTP 404 |" in report and "insider file 2026q2 is missing" in log.splitlines()[-1]
    assert doc["whole"] is False and dict(doc["missing"])["2026q2"] == f"HTTP 404; {said}"
    assert away not in _asked(shelf) and all(sdc.sec_address(u) for u in _asked(shelf))
    # 2026q3 was asked for all the same; 85 days after its end it may still be on its way
    assert config.SEC_CHECK_INSIDER_URL.format(quarter="2026q3") in _asked(shelf)
    expected = next(l for l in plain.splitlines() if "this is expected for the newest one or two" in l)
    assert expected.startswith("2026q3 gave HTTP 404, and so did 2026q4. ") and "2026q2" not in expected
    assert ("it cannot be told whether 2026q3 is out at another address" in expected) is (what == "no page")
    # the same day with 2026q2 at its usual address: is the series whole without 2026q3?
    shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter="2026q2")] = _new_file(tmp_path, "m2", D(2026, 5, 6))
    _log, report, _counts, doc = _listed(tmp_path / "again", shelf, universe, today=CHRISTMAS)
    assert doc["whole"] is whole_without_q3 and "The series ends at 2026q2: 2026q3 gave HTTP 404, and so did 2026q4." in report
    assert "MISSING" not in report


def test_the_quarter_after_a_missing_one_is_still_read(tmp_path):
    shelf, universe = _december(tmp_path, "/files/new/2026q3_form345.zip")
    shelf.files["https://www.sec.gov/files/new/2026q3_form345.zip"] = _new_file(tmp_path, "m3", D(2026, 9, 30))
    _log, report, counts, doc = _listed(tmp_path, shelf, universe, today=CHRISTMAS)
    assert counts["insider"]["quarters_read"][-2:] == ["2026q1", "2026q3"] and doc["last_filing"] == "2026-09-30"
    assert doc["whole"] is False and [m[0] for m in doc["missing"]] == ["2026q2", "2026q4"]
    assert report.index("| 2026q2 | - |") < report.index("| 2026q3 |")
    # a quarter young enough to be late is missing, not late, once a later one is out or the page lists it
    young = D(2026, 7, 1)            # 92 days after 2026q1 ended
    for i, hrefs in enumerate((["/files/x/2026q1_form345.zip"], [])):
        shelf, universe = _december(tmp_path / str(i), *hrefs)
        del shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter="2026q1")]
        if not hrefs:
            shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter="2026q2")] = _new_file(tmp_path / str(i), "m2", D(2026, 5, 6))
        _log, report, _counts, doc = _listed(tmp_path / str(i), shelf, universe, today=young)
        plain = report.replace("*", "")
        assert "MISSING 2026q1: HTTP 404, and " + (
            "the SEC's page lists it, so it is out" if hrefs else "a later quarter's file is out") in plain
        assert doc["whole"] is False and "2026q1" in dict(doc["missing"])


def test_a_quarter_that_is_not_over_is_not_looked_for_on_the_page(tmp_path):
    shelf, universe = _world(tmp_path)
    _run(tmp_path, shelf, universe)
    assert config.SEC_CHECK_INSIDER_PAGE not in _asked(shelf)
    assert (sdc.quarter_end("2025q4"), sdc.quarter_end("2026q1"), sdc.quarter_end("2024q2")) == (
        D(2025, 12, 31), D(2026, 3, 31), D(2024, 6, 30))
    assert config.SEC_CHECK_OUT_BY_DAYS == 100


def test_an_unreadable_or_refused_quarter_also_breaks_the_series(tmp_path):
    shelf, universe = _world(tmp_path, skip=("2019q1",))
    shelf.answers[config.SEC_CHECK_INSIDER_URL.format(quarter="2019q1")] = sdc.Fetched(sdc.REFUSED, "HTTP 503")
    broken = tmp_path / "made" / "broken.zip"
    broken.write_bytes(b"PK\x03\x04 not really a zip")
    shelf.files[config.SEC_CHECK_INSIDER_URL.format(quarter="2020q2")] = broken
    _put(shelf, tmp_path, "2021q1", [], trn=[c for c in TRN if c != "TRANS_CODE"])
    log, _report, _counts, doc = _listed(tmp_path, shelf, universe)
    assert doc["whole"] is False and "THE SERIES IS NOT WHOLE" in log and len(doc["quarters"]) == 25
    assert doc["missing"][:3] == [["2019q1", "HTTP 503"], ["2020q2", "could not be read (BadZipFile)"],
                                  ["2021q1", "lacks a column the rule needs"]]
    # the run stopped asking half way: every quarter it never asked for is named
    shelf, universe = _world(tmp_path / "2", skip=("2025q1",))
    shelf.answers[config.SEC_CHECK_INSIDER_URL.format(quarter="2025q1")] = sdc.Fetched(sdc.REFUSED, f"{sdc.NOT_ASKED}: enough")
    _log, _report, _counts, doc = _listed(tmp_path / "2", shelf, universe)
    assert doc["whole"] is False and [m[0] for m in doc["missing"]] == ["2025q1", "2025q2", "2025q3", "2025q4"]


def test_the_page_must_be_a_page_and_not_a_refusal(tmp_path):
    ask = lambda script: _sec(script)[0].get(config.SEC_CHECK_INSIDER_PAGE, tmp_path / "p.html", "page", may_be_missing=True)
    assert sdc.sec_address(config.SEC_CHECK_INSIDER_PAGE)
    assert ask([_page("/x.zip")]).status == sdc.OK and ask([b"\xef\xbb\xbf\n" + _page()]).status == sdc.OK
    assert ask([_zip_bytes()]).note == ask([b'{"a": 1}']).note == ask([b""]).note == "what came back is not a web page"
    for words in (b"Your Request Originates from an Undeclared Automated Tool", b"Request Rate Threshold Exceeded"):
        page = b"<html><body>" + b"filler " * 1000 + words + b"</body></html>"
        assert ask([page]) == sdc.Fetched(sdc.REFUSED, "a refusal page came back, not the page")
    sec, calls, _clock, _said = _sec([_http(403)])
    sec.get(config.SEC_CHECK_INSIDER_PAGE, tmp_path / "p.html", "page", may_be_missing=True)
    assert len(calls) == 2 and sec.refused == 0, "tried twice, and not held against the run"


# ── the owner's User-Agent ───────────────────────────────────────────────────

@pytest.mark.parametrize("env", [{}, {"SEC_USER_AGENT": ""}, {"SEC_USER_AGENT": "  \n"}, {"SEC_USER_AGENT": "\ufeff"}])
def test_with_no_user_agent_nothing_is_asked_and_the_run_is_green(tmp_path, env):
    asked, out = [], io.StringIO()
    code = sdc.main(["--work", str(tmp_path / "w"), "--report", str(tmp_path / "r.md"), "--json", str(tmp_path / "r.json")],
                    env=env, out=out, fetch=lambda *a, **k: asked.append(a))
    assert code == 0 and asked == []
    assert out.getvalue().splitlines()[-1] == "SEC DATA CHECK: COULD NOT CHECK (no SEC_USER_AGENT set)"
    assert (tmp_path / "r.md").read_text().splitlines()[-1] == "SEC DATA CHECK: COULD NOT CHECK (no SEC_USER_AGENT set)"
    assert "::warning title=SEC data check::" in out.getvalue() and "Owner steps" in out.getvalue()
    assert not (tmp_path / "w").exists(), "not even a folder is made"


@pytest.mark.parametrize("bad, why", [("Name\nInjected: header " + "x" + AT + "y.invalid", "line break"),
                                      ("N\u00e4me kontakt" + AT + "y.invalid", "cannot carry"), ("short", "too short")])
def test_a_user_agent_that_cannot_be_sent_is_refused_without_being_quoted(tmp_path, bad, why):
    asked, out = [], io.StringIO()
    code = sdc.main(["--work", str(tmp_path / "w"), "--report", str(tmp_path / "r.md"), "--json", str(tmp_path / "r.json")],
                    env={"SEC_USER_AGENT": bad}, out=out, fetch=lambda *a, **k: asked.append(a))
    last = out.getvalue().splitlines()[-1]
    assert code == 0 and asked == [] and last.startswith("SEC DATA CHECK: COULD NOT CHECK (the SEC_USER_AGENT secret") and why in last
    for text in (out.getvalue(), (tmp_path / "r.md").read_text(), (tmp_path / "r.json").read_text()):
        assert "Injected" not in text and "y.invalid" not in text and "kontakt" not in text


def _leaks(text: str) -> list[str]:
    return [part for part in (UA, UA.split()[0], UA.split()[1], "marker-domain", "zz9plural") if part in text]


def test_the_user_agent_is_in_no_line_no_report_and_no_count(tmp_path):
    shelf, universe = _world(tmp_path)
    code, log, report, counts = _run(tmp_path, shelf, universe)
    assert code == 0 and _leaks(log + report + json.dumps(counts)) == []
    for path in (tmp_path / "out").iterdir():
        assert _leaks(path.read_text(encoding="utf-8", errors="replace")) == [], path.name
    # and it is not kept from the reader by luck: a text that does hold it is scrubbed, the address and its domain too
    scrub = sdc.Scrub(UA)
    assert scrub(f"sent {UA!r} to the SEC") == "sent '[hidden]' to the SEC"
    assert _leaks(scrub("reach me at " + UA.split()[1] + " or anyone at marker-domain.invalid")) == []
    assert scrub("nothing of it here") == "nothing of it here"


def test_an_error_that_quotes_the_user_agent_is_named_by_its_type_only(tmp_path):
    """http.client puts a bad header's VALUE into its error. Whatever a request raises, only the type is said."""
    said = []

    def opener(url, headers, timeout):
        raise ValueError(f"Invalid header value {headers['User-Agent']!r}")

    clock = Clock()
    sec = sdc.Sec(UA, opener=opener, sleep=clock.sleep, clock=clock, log=said.append)
    got = sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "t.json", "json")
    assert got == sdc.Fetched(sdc.REFUSED, "no answer (ValueError)")
    assert _leaks(" ".join(said) + got.note) == [] and len(said) == len(config.SEC_CHECK_BACKOFF_S)


def test_a_crash_is_a_red_run_and_its_traceback_is_scrubbed(tmp_path):
    _shelf, universe = _world(tmp_path)

    def explode(url, dest, kind, **how):
        raise RuntimeError(f"something unforeseen while sending {UA}")

    code, log, report, counts = _run(tmp_path, None, universe, fetch=explode)
    assert code == 1 and "Traceback (most recent call last)" in log and "RuntimeError: something unforeseen while sending [hidden]" in log
    assert _leaks(log + report) == [] and "::error title=SEC data check::" in log.splitlines()[-1]
    assert not any(line.startswith("SEC DATA CHECK:") for line in log.splitlines()), "a crash has no verdict line"


# ── asking politely, and telling a refusal from a file ───────────────────────

class Clock:
    def __init__(self):
        self.now, self.slept = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class Answer:
    def __init__(self, body: bytes, status=200, headers=None):
        self.body, self.status, self.headers = io.BytesIO(body), status, headers or {}

    def read(self, size=-1):
        return self.body.read(size)

    def close(self):
        pass


def _zip_bytes() -> bytes:
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as zf:
        zf.writestr("a.txt", "hello")
    return raw.getvalue()


def _http(code, page=b"") -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://www.sec.gov/x", code, "refused", {}, io.BytesIO(page))


def _sec(script, clock=None):
    """A reader whose opener plays `script` (answers or errors) in order."""
    clock, calls, said = clock or Clock(), [], []

    def opener(url, headers, timeout):
        calls.append({"url": url, "headers": dict(headers), "timeout": timeout, "at": clock()})
        clock.now += 0.25                              # a request takes a moment
        step = script[min(len(calls), len(script)) - 1]
        if isinstance(step, Exception):
            raise step
        return Answer(*step) if isinstance(step, tuple) else Answer(step)

    return sdc.Sec(UA, opener=opener, sleep=clock.sleep, clock=clock, log=said.append), calls, clock, said


URL = config.SEC_CHECK_INSIDER_URL.format(quarter="2019q1")


def test_the_user_agent_goes_out_as_the_header_and_only_to_the_sec(tmp_path):
    sec, calls, _clock, _said = _sec([_zip_bytes()])
    got = sec.get(URL, tmp_path / "a.zip", "zip")
    assert got.status == sdc.OK and got.size == len(_zip_bytes()) and zipfile.is_zipfile(tmp_path / "a.zip")
    assert calls[0]["headers"]["User-Agent"] == UA and calls[0]["timeout"] == config.SEC_CHECK_TIMEOUT_S
    for elsewhere in ("https://example.org/x.zip", "http://www.sec.gov/x.zip", "https://www.sec.gov.example.org/x",
                      "https://data.sec.gov/x.json"):
        with pytest.raises(ValueError, match="not an SEC address"):
            sec.get(elsewhere, tmp_path / "b.zip", "zip")
    assert len(calls) == 1 and config.SEC_CHECK_HOSTS == ("www.sec.gov",)
    # every address the check knows is one it may ask
    for url in (config.SEC_CHECK_INSIDER_URL, config.SEC_CHECK_FSDS_URL, config.SEC_CHECK_TICKERS_URL, config.SEC_CHECK_SUBMISSIONS_URL):
        assert sdc.sec_address(url.format(quarter="2019q3")), url
    # a redirect off the SEC's host is refused before the header can follow it
    handler = sdc._SecOnly()
    with pytest.raises(sdc.LeftTheSec):
        handler.redirect_request(urllib.request.Request(URL, headers={"User-Agent": UA}), None, 302, "Found", {},
                                 "https://elsewhere.example.org/x.zip")
    onward = handler.redirect_request(urllib.request.Request(URL, headers={"User-Agent": UA}), None, 302, "Found", {},
                                      "https://www.sec.gov/moved/x.zip")
    assert onward.full_url == "https://www.sec.gov/moved/x.zip"


def test_requests_are_spaced_one_at_a_time(tmp_path):
    sec, calls, clock, _said = _sec([_zip_bytes()])
    for i in range(4):
        assert sec.get(URL, tmp_path / f"{i}.zip", "zip").status == sdc.OK
    gaps = [b["at"] - a["at"] for a, b in zip(calls, calls[1:])]
    assert all(gap >= config.SEC_CHECK_MIN_GAP_S for gap in gaps) and config.SEC_CHECK_MIN_GAP_S >= 1.0
    assert sec.requests == 4 and clock.slept == [1.0] * 3, "a whole gap after the last answer ENDED, however long it took"

    class Slow(Answer):                                 # a download that takes a minute
        def __init__(self, clock):
            super().__init__(_zip_bytes())
            self.clock = clock

        def read(self, size=-1):
            self.clock.now += 30
            return self.body.read(size)

    clock, starts = Clock(), []

    def opener(url, headers, timeout):
        starts.append(clock())
        return Slow(clock)

    sec = sdc.Sec(UA, opener=opener, sleep=clock.sleep, clock=clock)
    for i in range(3):
        assert sec.get(URL, tmp_path / f"s{i}.zip", "zip").status == sdc.OK
    assert clock.slept == [config.SEC_CHECK_MIN_GAP_S] * 2, "the next request still waits after a long download"


@pytest.mark.parametrize("page", [b"<!DOCTYPE html><html><body>Request Rate Threshold Exceeded</body></html>",
                                  b"\n\n  <html><head><title>SEC.gov | Request Rate Threshold Exceeded</title>",
                                  b"Your request has been blocked <HTML>", b""])
def test_a_page_that_came_back_in_place_of_the_file_is_a_refusal(tmp_path, page):
    sec, calls, clock, _said = _sec([page])
    got = sec.get(URL, tmp_path / "a.zip", "zip")
    assert got.status == sdc.REFUSED and not (tmp_path / "a.zip").exists(), "nothing is left to be read as data"
    assert got.note == ("a web page came back, not the file" if b"html" in page.lower() else "what came back is not a zip file")
    assert len(calls) == 1 + len(config.SEC_CHECK_BACKOFF_S), "it is asked again, after the long waits"
    assert [s for s in clock.slept if s > config.SEC_CHECK_MIN_GAP_S] == list(config.SEC_CHECK_BACKOFF_S)
    assert sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "t.json", "json").note in (
        "a web page came back, not the file", "what came back is not JSON")


def test_a_broken_zip_and_a_json_that_is_not_one_are_refusals_too(tmp_path):
    sec, _calls, _clock, _said = _sec([_zip_bytes()[:40]])
    assert sec.get(URL, tmp_path / "a.zip", "zip").note == "what came back is a broken zip file"
    sec, _calls, _clock, _said = _sec([b"ticker,cik\nAAA,1\n"])
    assert sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "t.json", "json").note == "what came back is not JSON"
    sec, _calls, _clock, _said = _sec([b'  {"fields": []}'])
    assert sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "t.json", "json").status == sdc.OK
    # a JSON cut short starts like one: it is a refusal, asked for again, never handed on as the file
    whole = b'{"fields": ["cik", "ticker"], "data": [[1, "AAA"], [2, "BBB"]]}'
    sec, calls, _clock, _said = _sec([whole[:30], whole])
    got = sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "t.json", "json")
    assert got.status == sdc.OK and len(calls) == 2 and (tmp_path / "t.json").read_bytes() == whole
    sec, calls, _clock, _said = _sec([whole[:30]])
    got = sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "u.json", "json")
    assert got == sdc.Fetched(sdc.REFUSED, "what came back is not whole JSON") and not (tmp_path / "u.json").exists()
    assert len(calls) == 1 + len(config.SEC_CHECK_BACKOFF_S)


def test_a_refusal_is_retried_after_long_waits_and_a_missing_file_is_not(tmp_path):
    sec, calls, clock, said = _sec([_http(403), _http(429), _http(503), _zip_bytes()])
    assert sec.get(URL, tmp_path / "a.zip", "zip").status == sdc.OK and len(calls) == 4
    assert [s for s in clock.slept if s > 1] == list(config.SEC_CHECK_BACKOFF_S) == [20, 90, 300]
    assert said == ["  waiting 20 s before try 2 (HTTP 403)", "  waiting 90 s before try 3 (HTTP 429)",
                    "  waiting 300 s before try 4 (HTTP 503)"]
    sec, calls, clock, _said = _sec([_http(404, b"<html>not found</html>")])
    assert sec.get(URL, tmp_path / "b.zip", "zip") == sdc.Fetched(sdc.MISSING, "HTTP 404")
    assert len(calls) == 1 and clock.slept == [] and sec.refused == 0, "a 404 is an answer: asked once, and not a refusal"
    sec, calls, _clock, _said = _sec([_http(400)])
    assert sec.get(URL, tmp_path / "c.zip", "zip") == sdc.Fetched(sdc.REFUSED, "HTTP 400") and len(calls) == 1
    sec, calls, _clock, _said = _sec([TimeoutError("timed out"), _zip_bytes()])
    assert sec.get(URL, tmp_path / "d.zip", "zip").status == sdc.OK and len(calls) == 2


def test_after_two_refused_files_the_run_asks_for_nothing_more(tmp_path):
    sec, calls, _clock, _said = _sec([_http(403)])
    for i in range(config.SEC_CHECK_MAX_REFUSALS):
        assert sec.get(URL, tmp_path / f"{i}.zip", "zip") == sdc.Fetched(sdc.REFUSED, "HTTP 403")
    asked = len(calls)
    assert asked == config.SEC_CHECK_MAX_REFUSALS * (1 + len(config.SEC_CHECK_BACKOFF_S))
    got = sec.get(URL, tmp_path / "more.zip", "zip")
    assert got.status == sdc.REFUSED and got.note.startswith(sdc.NOT_ASKED) and len(calls) == asked
    # a file that may not be published yet is tried twice, and its refusal is not held against the run
    sec, calls, clock, _said = _sec([_http(403)])
    for i in range(5):
        assert sec.get(URL, tmp_path / f"m{i}.zip", "zip", may_be_missing=True) == sdc.Fetched(sdc.REFUSED, "HTTP 403")
    assert len(calls) == 10 and sec.refused == 0 and max(clock.slept) == config.SEC_CHECK_BACKOFF_S[0]


def test_an_undeclared_tool_page_stops_the_run_at_once_and_says_what_to_fix(tmp_path):
    sec, calls, clock, _said = _sec([_http(403, b"<html><h1>Your Request Originates from an Undeclared Automated Tool</h1>")])
    got = sec.get(URL, tmp_path / "a.zip", "zip")
    assert got.status == sdc.REFUSED and "undeclared automated tool" in got.note and "SEC_USER_AGENT secret" in got.note
    assert len(calls) == 1 and clock.slept == [], "waiting does not mend a header"
    again = sec.get(URL, tmp_path / "b.zip", "zip")
    assert again.note.startswith(sdc.NOT_ASKED) and len(calls) == 1 and _leaks(got.note + again.note) == []
    # the script asks for gzip and urllib unpacks nothing: the page is found when it comes compressed too
    import zlib
    page = b"<html><body>" + b"filler " * 3000 + b"Your Request Originates from an Undeclared Automated Tool</body></html>"
    deflated = zlib.compress(page)
    for body, headers in ((gzip.compress(page), {"Content-Encoding": "gzip"}), (gzip.compress(page), {}),
                          (deflated, {"Content-Encoding": "deflate"}), (page, {"Content-Encoding": "identity"})):
        refusal = urllib.error.HTTPError("https://www.sec.gov/x", 403, "refused", headers, io.BytesIO(body))
        sec, calls, clock, _said = _sec([refusal])
        got = sec.get(URL, tmp_path / "c.zip", "zip")
        assert sec.undeclared and "undeclared automated tool" in got.note, headers
        assert len(calls) == 1 and clock.slept == [], "one request under a User-Agent the SEC has turned away, not four"
    assert sdc.unpacked(b"\x1f\x8b not gzip at all", "gzip") == b"\x1f\x8b not gzip at all" == sdc.unpacked(
        b"\x1f\x8b not gzip at all", ""), "what cannot be unpacked is handed back as it came"
    assert sdc.unpacked(b"plain", "deflate") == b"plain" and sdc.unpacked(gzip.compress(page)[:200], "gzip").startswith(b"<html>")
    # a compressed page that is some other refusal is still only a refusal, and one that cannot be unpacked is no crash
    for body in (gzip.compress(b"<html>Request Rate Threshold Exceeded</html>"), b"\x1f\x8b not gzip at all"):
        refusal = urllib.error.HTTPError("https://www.sec.gov/x", 403, "refused", {"Content-Encoding": "gzip"}, io.BytesIO(body))
        sec, calls, _clock, _said = _sec([refusal, _zip_bytes()])
        assert sec.get(URL, tmp_path / "d.zip", "zip").status == sdc.OK and len(calls) == 2 and not sec.undeclared


def test_a_compressed_answer_is_unpacked_and_a_slow_one_is_given_up(tmp_path):
    body = b'{"fields": ["cik", "ticker"], "data": [[1, "AAA"]]}'
    sec, _calls, _clock, _said = _sec([(gzip.compress(body), 200, {"Content-Encoding": "gzip"})])
    assert sec.get(config.SEC_CHECK_TICKERS_URL, tmp_path / "t.json", "json").status == sdc.OK
    assert (tmp_path / "t.json").read_bytes() == body

    class Slow(Answer):
        def __init__(self, clock):
            super().__init__(_zip_bytes())
            self.clock = clock

        def read(self, size=-1):
            self.clock.now += 1000
            return self.body.read(10)

    clock = Clock()
    sec = sdc.Sec(UA, opener=lambda *a: Slow(clock), sleep=clock.sleep, clock=clock)
    got = sec.get(config.SEC_CHECK_SUBMISSIONS_URL, tmp_path / "s.zip", "zip", max_seconds=1500)
    assert got == sdc.Fetched(sdc.REFUSED, "the download took longer than 1500 s") and not (tmp_path / "s.zip").exists()
    assert sec.requests == 1, "a file of over a gigabyte is not started a second time"

    # ... whatever went wrong: a connection that broke off, a zip that came short, a refusal
    class Broken(Answer):
        def read(self, size=-1):
            raise ConnectionResetError("reset by peer")

    limit = config.SEC_CHECK_BIG_DOWNLOAD_MAX_S
    for answer, note in ((lambda: Broken(b""), "the download broke off (ConnectionResetError)"),
                         (lambda: Answer(_zip_bytes()[:40]), "what came back is a broken zip file"),
                         (lambda: (_ for _ in ()).throw(_http(503)), "HTTP 503"),
                         (lambda: (_ for _ in ()).throw(TimeoutError("timed out")), "no answer (TimeoutError)")):
        clock = Clock()
        sec = sdc.Sec(UA, opener=lambda *a: answer(), sleep=clock.sleep, clock=clock)
        got = sec.get(config.SEC_CHECK_SUBMISSIONS_URL, tmp_path / "s.zip", "zip", max_seconds=limit)
        assert got == sdc.Fetched(sdc.REFUSED, note) and sec.requests == 1 and clock.slept == [], note
        assert not (tmp_path / "s.zip").exists() and sec.refused == 1
    # the same answers on an ordinary file are tried again: the one try is the big file's alone
    clock = Clock()
    sec = sdc.Sec(UA, opener=lambda *a: Broken(b""), sleep=clock.sleep, clock=clock)
    assert sec.get(URL, tmp_path / "o.zip", "zip").status == sdc.REFUSED and sec.requests == 1 + len(config.SEC_CHECK_BACKOFF_S)


# ── what the script may read and reach ───────────────────────────────────────

def test_the_script_is_standard_library_only_and_reads_no_price():
    assert third_party_imports(SCRIPT) == []
    src = SCRIPT.read_text(encoding="utf-8")
    assert src.isascii()
    tree = ast.parse(src)
    local = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert {m for m in local if m.split(".")[0] in ("scanner", "scripts", "phasemap")} == {"scanner"}
    read = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
            and n.value.id == "config"}
    assert read and all(name.startswith("SEC_CHECK_") or name == "clean_secret" for name in read), sorted(read)
    assert read >= {f"SEC_CHECK_{k}" for k in ("MIN_SIGNALS", "MIN_SIGNAL_MONTHS", "MIN_RESULT_EVENTS", "MIN_MATCHED",
                                               "MIN_CLEAN_PAIR", "MIN_GAP_S", "BACKOFF_S", "MAX_REFUSALS", "HOSTS")}
    unread = {n for n in dir(config) if n.startswith("SEC_CHECK_")} - read
    assert unread == set(), f"config numbers nothing reads: {sorted(unread)}"
    for word in ("yfinance", "yahoo", "LENS_TRIAL", "lens_trial", "VIVEK_", "public/data", "journal/"):
        assert word not in src, word
    # the secret's value is read in one place, cleaned, and handed on; it is never formatted into a text
    assert src.count("env.get(UA_ENV)") == 1 and src.count('"User-Agent": self.ua') == 1
    assert re.findall(r"\{[^{}]*\b(?:user_agent|self\.ua)\b[^{}]*\}", src) == ['{"User-Agent": self.ua, "Accept-Encoding": "gzip, deflate", "Accept": "*/*"}']


def test_no_address_stands_in_any_file_of_this_piece():
    """The owner's contact line lives in a GitHub secret. No file may hold an address, real or made up."""
    shape = re.compile(r"[\w.+-]+" + AT + r"[\w-]+\.[\w.-]+")
    for path in (SCRIPT, FOLDER / "sec_data_check.yml", pathlib.Path(__file__)):
        assert shape.findall(path.read_text(encoding="utf-8")) == [], path.name
    for doc, start in (("OPERATIONS.md", "### Step 5: the line that tells the SEC who is asking"),
                       ("docs/DECISIONS_2026-10-14.md", "### Number 23 (a): the data check"),
                       ("docs/YOUR_DECISIONS_2026-12-23.md", "## Number 23: what next?")):
        part = re.split(r"\n##+ ", (ROOT / doc).read_text(encoding="utf-8").split(start, 1)[1])[0]
        assert shape.findall(part) == [] and len(part) > 300, doc
    assert shape.findall(UA), "the test's own marked value is one, put together only when the test runs"


# ── the workflow ─────────────────────────────────────────────────────────────

def _runs() -> list[str]:
    return [s["run"] for s in JOB["steps"] if "run" in s]


def _step(name: str) -> dict:
    return next(s for s in JOB["steps"] if s.get("name") == name)


def test_it_reads_only_and_commits_nothing():
    assert DOC["permissions"] == {"contents": "read"} and set(DOC["jobs"]) == {"check"} and "permissions" not in JOB
    code = "\n".join(line for line in WF.splitlines() if not line.lstrip().startswith("#"))
    for banned in ("git add", "git commit", "git push", "contents: write", "assert_staged", "push_paths"):
        assert banned not in code, banned
    group = str(DOC["concurrency"]["group"])
    assert group.startswith("sec-data-check-") and "scan" not in group and DOC["concurrency"]["cancel-in-progress"] is False
    assert isinstance(JOB["timeout-minutes"], int) and 30 <= JOB["timeout-minutes"] <= 120
    guard = JOB["steps"][-1]
    assert guard["name"] == "Nothing under public/data moved" and guard["if"] == "always()"
    assert "git status --porcelain -- public/data" in guard["run"] and "exit 1" in guard["run"]
    # the waits after two refused files, and the ONE try of the big download, fit inside the job
    worst = (config.SEC_CHECK_MAX_REFUSALS * sum(config.SEC_CHECK_BACKOFF_S) + config.SEC_CHECK_BIG_DOWNLOAD_MAX_S
             + config.SEC_CHECK_TIMEOUT_S) / 60
    assert worst + 15 < JOB["timeout-minutes"]


def test_it_has_no_clock_so_the_watchdog_does_not_watch_it():
    assert "schedule" not in ON and "workflow_run" not in ON
    assert "sec_data_check" not in str(config.WATCHDOG_RUNS)
    assert "no WATCHDOG_RUNS entry" in re.sub(r"\n# ", " ", WF.split("\nname:")[0])


def test_it_starts_by_hand_or_by_its_own_kick_file_which_is_not_in_the_repo():
    assert set(ON) == {"push", "workflow_dispatch"} and ON["push"] == {"paths": [KICK]}
    for wf in FOLDER.glob("*.yml"):
        if wf.name != "sec_data_check.yml":
            assert KICK not in wf.read_text(encoding="utf-8"), f"{wf.name} would fire with it"
    assert not (ROOT / KICK).exists(), "pushing it is a decision: it asks the SEC for about forty files"
    inputs = ON["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"freshness"}, "nothing on the button can move a go / no-go number"
    assert inputs["freshness"] == {"description": inputs["freshness"]["description"], "type": "choice",
                                   "options": ["yes", "no"], "default": "yes"}


def test_the_secret_reaches_the_one_step_through_env_and_nothing_else_does():
    assert re.findall(r"\$\{\{\s*secrets\.(\w+)\s*\}\}", WF) == ["SEC_USER_AGENT"]
    step = _step("Download, count, report")
    assert step["env"] == {"SEC_USER_AGENT": "${{ secrets.SEC_USER_AGENT }}",
                           "IN_FRESHNESS": "${{ github.event.inputs.freshness }}"}
    assert [s.get("name") for s in JOB["steps"] if "SEC_USER_AGENT" in str(s.get("env", ""))] == [step["name"]]
    for run in _runs():
        assert "${{" not in run, "a value reaches the shell through env only"
        assert "SEC_USER_AGENT" not in run and "set -x" not in run and "printenv" not in run and "env |" not in run
        assert subprocess.run(["bash", "-n"], input=run, text=True, capture_output=True).returncode == 0
        assert "| tee" not in run or "set -o pipefail" in run, "a tee'd crash must stay a crash"
        assert "public/data/" not in run
    assert sdc.UA_ENV == "SEC_USER_AGENT"
    holders = {f.name for f in FOLDER.glob("*.yml") if "SEC_USER_AGENT" in f.read_text(encoding="utf-8")}
    assert holders == {"sec_data_check.yml"}


def test_the_job_installs_nothing_and_runs_the_script_once_with_flags_it_takes():
    assert bare_python_scripts().get("scripts/sec_data_check.py") == "sec_data_check.yml::check"
    used = [s["uses"] for s in JOB["steps"] if "uses" in s]
    assert used == ["actions/checkout@v5", "actions/setup-python@v6", "actions/upload-artifact@v6", "actions/upload-artifact@v6"]
    folded = re.sub(r"\\\n\s*", " ", "\n".join(_runs()))
    found = re.findall(r"python3 scripts/sec_data_check\.py ([^\n]*?) 2>&1 \| tee ", folded)
    assert len(found) == 1, "the script runs once, through tee"
    a = sdc.parser().parse_args([w.replace("$FRESH", "no") for w in shlex.split(found[0])])
    assert (a.work, a.report, a.json, a.freshness) == ("$OUT/work", "$OUT/report/sec_data_check.md",
                                                       "$OUT/report/sec_data_check.json", "no")
    assert a.lines_out == "$OUT/lines/insider_lines.json.gz"
    assert 'FRESH="${IN_FRESHNESS:-yes}"' in _step("Download, count, report")["run"], "a push of the kick file has no inputs"
    assert sdc.parser().parse_args(["--work", "w", "--report", "r", "--json", "j"]).freshness == "yes"
    assert sdc.parser().parse_args(["--work", "w", "--report", "r", "--json", "j"]).lines_out is None


def test_the_report_goes_to_the_summary_the_log_and_a_ninety_day_artifact():
    summary, upload = _step("Step summary"), _step("Upload the report")
    assert summary["if"] == upload["if"] == "always()"
    assert 'cat "$REPORT" >> "$GITHUB_STEP_SUMMARY"' in summary["run"] and "report/sec_data_check.md" in summary["run"]
    assert upload["with"] == {"name": "sec-data-check-${{ github.run_id }}", "path": "${{ runner.temp }}/sec-data-check/report/",
                              "retention-days": 90, "if-no-files-found": "warn", "overwrite": True}
    run = _step("Download, count, report")["run"]
    assert '"$OUT/work"' in run and 'OUT="$RUNNER_TEMP/sec-data-check"' in run
    assert "/work" not in upload["with"]["path"], "the downloads are never uploaded"
    lines = _step("Upload the list of purchases")
    assert lines["if"] == "always()" and '"$OUT/lines"' in run
    assert lines["with"] == {"name": "insider-lines-${{ github.run_id }}", "path": "${{ runner.temp }}/sec-data-check/lines/",
                             "retention-days": 90, "if-no-files-found": "warn", "overwrite": True}


def test_the_step_is_green_on_every_answer_and_red_on_a_crash(tmp_path):
    """The step's own shell the way GitHub runs it (bash -e), with a python that answers or crashes."""
    step = _step("Download, count, report")["run"]

    def run(body: str):
        (tmp_path / "python3").write_text("#!/bin/sh\n" + body)
        (tmp_path / "python3").chmod(0o755)
        return subprocess.run(["bash", "-e", "-c", step], cwd=tmp_path, capture_output=True, text=True,
                              env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path)})

    ok = run('echo "$@"\necho "SEC DATA CHECK: COULD NOT CHECK (no SEC_USER_AGENT set)"\nexit 0\n')
    assert ok.returncode == 0 and "--freshness yes" in ok.stdout and "freshness=yes" in ok.stdout
    assert (tmp_path / "sec-data-check" / "report" / "sec_data_check.log").read_text().splitlines()[-1].startswith("SEC DATA CHECK:")
    crash = run("echo Traceback\nexit 1\n")
    assert crash.returncode == 1 and "Traceback" in crash.stdout


def test_the_summary_step_says_so_when_no_report_was_written(tmp_path):
    step = _step("Step summary")["run"]
    env = {"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    assert subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True).returncode == 0
    assert "no report was written" in (tmp_path / "summary").read_text()
    report = tmp_path / "sec-data-check" / "report" / "sec_data_check.md"
    report.parent.mkdir(parents=True)
    report.write_text("# SEC data check\nSEC DATA CHECK: OK\n")
    assert subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True).returncode == 0
    assert (tmp_path / "summary").read_text().endswith("# SEC data check\nSEC DATA CHECK: OK\n")


def test_the_header_and_the_script_name_the_same_four_last_lines():
    head = re.sub(r"\n#\s*", " ", WF.split("\nname:")[0])
    doc = " ".join(sdc.__doc__.split())
    for last in LINES:
        assert last in head and last in doc, last
    for want in ("IT READS NO PRICE AND NO RETURN", "it changes nothing", "www.sec.gov only", "never prints it",
                 "Only a crash of the script is a red run", "take the file out before merging"):
        assert want in head, want
    assert sdc.LAST == "SEC DATA CHECK" and "lens_trial" not in WF


def test_the_manuals_list_it_once_each_and_tell_the_owner_how_to_set_the_secret():
    for name, start in (("CLAUDE.md", "| `sec_data_check.yml` | manual; push "), ("OPERATIONS.md", "| `sec_data_check.yml` | manual; push ")):
        text = (ROOT / name).read_text(encoding="utf-8")
        rows = [line for line in text.splitlines() if line.startswith(start)]
        assert len(rows) == 1 and "READ-ONLY" in rows[0] and "SEC_USER_AGENT" in rows[0] and "COULD NOT CHECK" in rows[0], name
        assert KICK in rows[0] and "no prices" in rows[0]
        count = len(list(FOLDER.glob("*.yml")))
        assert re.search(rf"Workflows \((?:all )?{count}\)", text), f"{name}: the heading's count is not {count}"
    ops = (ROOT / "OPERATIONS.md").read_text(encoding="utf-8")
    step = ops.split("### Step 5: the line that tells the SEC who is asking", 1)[1].split("\n---\n", 1)[0]
    for want in ("`SEC_USER_AGENT`", "a short name for the project, a space, and an email", "happy for the SEC to see",
                 "Never paste the line into a chat", "New repository secret", "SEC data check", *(last.rstrip(" (") for last in LINES)):
        assert want in " ".join(step.split()), want
    # He set it on 24 December, so his own list no longer asks for it.
    yours = (ROOT / "docs" / "YOUR_DECISIONS_2026-12-23.md").read_text(encoding="utf-8")
    assert "SEC_USER_AGENT" not in yours and "You saved the SEC line" in yours
    assert "`SEC_USER_AGENT`" in (ROOT / "CLAUDE.md").read_text(encoding="utf-8").split("## Secrets", 1)[1].split("\n## ", 1)[0]
