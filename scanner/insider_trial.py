"""The insider rule's exam, run in pieces (24 Dec 2026). SIMULATION ONLY.

Buy a US share when two or more of its company's officers or directors have reported buying it, and hold it for a
month: does that beat similar shares bought the same day, and an index fund? On two lists, judged apart: the NASDAQ
names the bot scans, and all US shares. The pass mark was written down and pushed before a price was run:
docs/DECISIONS_2026-10-14.md, "24 Dec 2026: the insider rule takes the same exam".

What a signal and a trade are lives in insider_rule.py. The marking is that of the exam of 23 December
(lens_trial_score.py), and so is the way of running it in pieces (lens_trial.py), whose functions are used here.

  python -m scanner.insider_trial plan  --lines insider_lines.json.gz --out DIR/universe.json
      checks the list of insiders' purchases (written by scripts/sec_data_check.py), reads both of Nasdaq Trader's
      files once and writes every name down. Every piece reads that file.
  python -m scanner.insider_trial piece --universe DIR/universe.json --piece 3 --out DIR
      downloads the bars of names [2::n], and for companies with an insider's purchase the closes people saw on the
      day (no dividends taken off, every later split undone). Piece 1 also fetches the two index funds.
  python -m scanner.insider_trial pool  --universe DIR/universe.json --lines F --pieces DIR --out DIR
      puts the pieces back together, finds the signals and the trades, marks 200 blind runs FIRST and prints how
      they did, then the two answers. It writes the report, and marks.json for a second copy of the exam to be laid
      beside. Every trade is also packed into the log, for a session that can read a log and never a file.

Each command REFUSES (exit 2, one line a fault) rather than answer on part of the lists. If the blind runs say that
the marking leans, the figures are still printed, but both verdicts read NO ANSWER.

ASCII only on every line printed and in the report.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import logging
import pathlib
import sys
import time
from collections import Counter
from dataclasses import dataclass

import numpy as np

from . import config, output
from . import insider_rule as rule
from . import lens_trial as lt
from . import lens_trial_rules as rules
from . import lens_trial_score as score
from . import replay_pieces as rp
from . import vivek_backtest as vb
from . import vivek_parity as vp
from .journal_common import atomic_write, utc_now_iso
from .lens_trial import _num, _pct, _table, _thousands
from .replay_pieces import Refused

log = logging.getLogger("vivek.insider_trial")

SCHEMA = 1
LIST_KIND = "insider-trial-list"
PIECE_KIND = "insider-trial-piece"
REPORT_KIND = "insider-trial-report"
LINES_KIND, LINES_SCHEMA = "insider-lines", 1               # scripts/sec_data_check.py writes it
OLD_LINES = pathlib.Path(__file__).resolve().parents[1] / "data" / "research" / "lens_trial" / "leads_2026-12-23.json"
MK = rule.MARKET
FUNDS = [(MK, ticker) for ticker in config.INSIDER_TRIAL_FUND.values()]
KINDS = ("all", "near")         # a blind name comes from all the shares the 20 were picked from, or from the 20
NO_ANSWER = lt.NO_ANSWER


def _iso(day) -> str:
    return lt._date(day)


# ── what every step must agree on ────────────────────────────────────────────

def settings() -> dict:
    """One digest over every setting the exam reads, so that a number that moved tells two pieces apart."""
    ours = sorted(n for n in dir(config) if n.startswith(("INSIDER_TRIAL_", "LENS_TRIAL_", "SEC_CHECK_")))
    return {"digest": rp._digest({n: rp._plain(getattr(config, n)) for n in (*ours, *lt._BORROWED)})}


def old_lines() -> tuple[list[str], list[str], np.ndarray]:
    """(the months, the names, a line per name) of the twelve leads of 23 December that share the bar."""
    doc = json.loads(OLD_LINES.read_text(encoding="utf-8"))
    table = np.array(list(doc["lines"].values()), dtype=float)
    if table.shape != (config.INSIDER_TRIAL_OLD_LINES, len(doc["months"])):
        raise Refused([f"{OLD_LINES.name} does not hold {config.INSIDER_TRIAL_OLD_LINES} lines of {len(doc['months'])} months"])
    return doc["months"], list(doc["lines"]), table


def last_day() -> int:
    """The last day of the months all fourteen lines cover."""
    month = np.datetime64(old_lines()[0][-1], "M") + 1
    return int(month.astype("datetime64[D]").astype(np.int64)) - 1


def read_lines(path) -> tuple[dict, str]:
    """(the list of insiders' purchases, the sha256 of its file), or Refused when the exam may not run on it."""
    try:
        raw = pathlib.Path(path).read_bytes()
        doc = json.loads(gzip.decompress(raw))
        kind, whole, last, missing = (doc["kind"], doc["schema"]), doc["whole"], doc["last_filing"], doc["missing"]
        n = len(doc["forms"]), len(doc["tickers"])
    except (OSError, EOFError, ValueError, KeyError, TypeError) as e:
        raise Refused([f"the list of insiders' purchases cannot be read ({lt._what_broke(e)})"]) from e
    if kind != (LINES_KIND, LINES_SCHEMA):
        raise Refused(["that file is not a list of insiders' purchases of this version"])
    problems = []
    if whole is not True:
        problems.append("the list of insiders' purchases is not whole: " + ("; ".join(
            f"no file for {quarter} ({why})" for quarter, why in missing) or "its series of quarters has a gap"))
    if str(last)[:7] != config.INSIDER_TRIAL_TO[:7]:
        problems.append(f"the last filing in the list of insiders' purchases is of {last}; the exam's forms end on "
                        f"{config.INSIDER_TRIAL_TO}, so it has to be in that month")
    if not all(n):
        problems.append(f"the list of insiders' purchases holds {n[0]} forms and {n[1]} tickers")
    if problems:
        raise Refused(problems)
    return doc, hashlib.sha256(raw).hexdigest()


# ── the lists ────────────────────────────────────────────────────────────────

def _bot_refuses(u: dict) -> bool:
    """The bot's two name tests (funds, listed products). No sector is used."""
    bare = {"name": u["name"], "sector": ""}
    return vb._is_fund_or_reit(bare) or vb._is_listed_product(bare)


def make_list(lines: dict, sha: str, pieces: int) -> dict:
    """Both lists, read from Nasdaq Trader once, with each share's company. There is no fallback here: a file that did
    not answer, or one cut short, stops the run."""
    from . import universe

    problems, commit = [], rp.code_commit()
    if not commit:
        problems.append("nobody can tell which commit this code is, so a piece made by another one would not be seen")
    files = {"nasdaq": universe._fetch_nasdaq_listed("", tiers="QGS"), "other": universe.fetch_other_listed("")}
    for name, got in files.items():
        least = config.INSIDER_TRIAL_LISTED_MIN[name]
        if len(got) < least:
            problems.append(f"Nasdaq Trader's {name} file gave {len(got)} shares, under {least}: run it again")
    # what the bot itself loads: when its own read fails it falls back on an older list and says so only in the log
    scanned = [u for u in universe._fetch_nasdaq_listed("") if not _bot_refuses(u)]
    names, _facts = vp.market_names(MK, None)
    if len(scanned) < universe._CACHE_MIN[MK] or {u["symbol"] for u in names} != {u["symbol"] for u in scanned}:
        problems.append(f"the bot's own list came back with {len(names)} names and the directory gives {len(scanned)}: "
                        "it is a fallback list or the directory changed in between, run it again")
    if problems:
        raise Refused(problems)

    ours, seen, twice, refused = {u["symbol"] for u in names}, set(), 0, 0
    cik_of: dict[str, int] = {}
    for ticker, cik, _exchange in lines["tickers"]:
        cik_of.setdefault(str(ticker).upper(), int(cik))
    filed = {int(form[0]) for form in lines["forms"]}
    listed = []
    for u in (*files["nasdaq"], *files["other"]):
        if u["symbol"] in seen:
            twice += 1                                      # it moved from one exchange to the other between two reads
        elif _bot_refuses(u):
            refused += 1
        else:
            cik = cik_of.get(u["symbol"])
            listed.append({"symbol": u["symbol"], "yf": u["yf"], "name": u["name"], "sector": "", "cik": cik,
                           "scanner": u["symbol"] in ours, "filed": cik in filed})
        seen.add(u["symbol"])
    counts = {"nasdaq": len(files["nasdaq"]), "other": len(files["other"]), "refused": refused, "twice": twice,
              "us": len(listed), "scanner": sum(u["scanner"] for u in listed),
              "with_company": sum(u["cik"] is not None for u in listed), "filed": sum(u["filed"] for u in listed)}
    if counts["scanner"] != len(ours):
        gone = sorted(ours - {u["symbol"] for u in listed})
        problems.append(f"{len(gone)} names of the scanner's list are not on the long one ({', '.join(gone[:10])}): run it again")
    if counts["with_company"] < config.INSIDER_TRIAL_MATCHED_MIN * len(listed):
        problems.append(f"only {counts['with_company']} of {len(listed)} names have a company number in the SEC's ticker file")
    if problems:
        raise Refused(problems)
    about = {"made_at": lines["made_at"], "last_filing": lines["last_filing"], "whole": lines["whole"], "sha256": sha}
    return {"kind": LIST_KIND, "schema": SCHEMA, "made_at": utc_now_iso(), "period": config.LENS_TRIAL_PERIOD,
            "pieces": int(pieces), "commit": commit, "settings": settings(),
            "digest": rp._digest({"names": listed, "lines": about}), "lines": about, "names": listed, "counts": counts}


def read_list(path) -> dict:
    """The list file, or Refused when it is not one or was edited by hand."""
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        ok = doc["kind"] == LIST_KIND and doc["schema"] == SCHEMA
        whole = not ok or rp._digest({"names": doc["names"], "lines": doc["lines"]}) == doc["digest"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Refused([f"the list file cannot be read ({lt._what_broke(e)})"]) from e
    if not ok:
        raise Refused(["the list file is not an insider exam's list of this version"])
    if not whole:
        raise Refused(["the list file was changed after it was made (its digest does not match)"])
    return doc


def _one_market(doc: dict) -> dict:
    """The list the way lens_trial's pieces read one: all of it is one market."""
    return {**doc, "markets": {MK: {"names": doc["names"]}}}


# ── one piece ────────────────────────────────────────────────────────────────

def _on_its_days(b: rules.Bars, closes) -> np.ndarray:
    """The closes people saw, on the days of a share's bars; NaN where there is none."""
    out = np.full(len(b.day), np.nan)
    if closes is None or not len(closes):
        return out
    when = closes.index if closes.index.tz is None else closes.index.tz_localize(None)
    of = dict(zip(when.to_numpy().astype("datetime64[D]").astype(np.int64).tolist(), closes.to_numpy(dtype=float)))
    out[:] = [of.get(d, np.nan) for d in b.day.tolist()]
    return np.where(np.isfinite(out) & (out > 0), out, np.nan)


def _until(b: rules.Bars, seen: np.ndarray, last: int) -> tuple[rules.Bars, np.ndarray]:
    """A share's bars up to and with that day."""
    keep = b.day <= last
    if keep.all():
        return b, seen
    return rules.Bars(b.ticker, b.market, b.name, b.sector, *(getattr(b, k)[keep] for k in ("day", "o", "h", "l", "c", "v"))), seen[keep]


def run_piece(doc: dict, piece: int) -> dict:
    """Price one piece's names: {"head", "shares", "funds", "seen"}, ``seen`` one array a share and a fund, in order."""
    from . import data

    if not 1 <= piece <= int(doc["pieces"]):
        raise Refused([f"there is no piece {piece} in a run of {doc['pieces']}"])
    t0 = time.time()
    funds = lt.fund_bars(doc["period"], FUNDS) if piece == 1 else []
    names = rp.piece_names(_one_market(doc), piece)[MK]
    frames, sources = vb.fetch_market_frames(MK, names, doc["period"])
    shares, broke = lt._bars(MK, names, frames)
    if not shares:
        raise Refused([f"piece {piece} got no price at all: run it again"])
    if len(broke) > config.LENS_TRIAL_PIECE_MAX_FAILED * len(names):
        raise Refused([f"piece {piece}: the code broke on {len(broke)} of {len(names)} shares; running it again will not help",
                       *(f"{f['ticker']}: {f['error']}" for f in broke[:10])])
    filed = {u["yf"] for u in names if u["filed"]}
    ask = [b.ticker for b in shares if b.ticker in filed]
    closes = data.download_seen(ask, doc["period"]) if ask else {}
    if ask and not closes:
        raise Refused([f"piece {piece} got none of the closes people saw on the day: run it again"])
    # All fourteen lines cover the same months, so nothing after the last of them is saved.
    cut = [_until(b, _on_its_days(b, closes.get(b.ticker)), last_day()) for b in (*shares, *funds)]
    cut = [(b, seen) for b, seen in cut if len(b.day)]
    bars, seen = [b for b, _ in cut], [s for _, s in cut]
    n = len(bars) - len(funds)
    gone = sorted(b.ticker for b, s in cut[:n] if b.ticker in filed and np.isfinite(s).mean() < config.LENS_TRIAL_PIECE_MIN_PRICED)
    head = {"kind": PIECE_KIND, "schema": SCHEMA, "piece": piece, "of": int(doc["pieces"]), "list": doc["digest"],
            "listed_at": doc["made_at"], "period": doc["period"], "commit": rp.code_commit(), "settings": settings(),
            "made_at": utc_now_iso(), "minutes": round((time.time() - t0) / 60, 2), "failed": broke,
            "markets": {MK: {"asked": [u["yf"] for u in names], "priced": n, "sources": sources}},
            "seen": {"asked": len(ask), "got": len(ask) - len(gone), "missing": gone}}
    return {"head": head, "shares": bars[:n], "funds": bars[n:], "seen": seen}


def save_piece(folder, got: dict) -> tuple[pathlib.Path, pathlib.Path]:
    arrays, records = lt.pack(got["shares"] + got["funds"])
    n = len(got["shares"])
    return lt.write_pair(folder, got["head"]["piece"], {**arrays, "seen": np.concatenate(got["seen"])},
                         {**got["head"], "shares": records[:n], "funds": records[n:]})


def _rebuilt(head: dict, arrays: dict) -> dict:
    shares, funds, seen = head.pop("shares"), head.pop("funds"), arrays.pop("seen")
    bars = lt.unpack(arrays, shares + funds)
    if len(seen) != int(arrays["bars"].sum()):
        raise ValueError("the closes people saw do not cover every share")
    return {"head": head, "shares": bars[:len(shares)], "funds": bars[len(shares):], "trades": [],
            "seen": np.split(seen, np.cumsum(arrays["bars"])[:-1])}


def load_piece(folder, piece: int) -> dict:
    """A saved piece as ``run_piece`` made it; an error with a plain reason if not."""
    return lt.read_pair(folder, piece, PIECE_KIND, SCHEMA, "an insider exam's piece", _rebuilt)


# ── putting the pieces together ──────────────────────────────────────────────

def pool(doc: dict, folder) -> dict:
    """Every piece, checked the way lens_trial checks its own, as the long list in the list's order."""
    got = lt.gather(_one_market(doc), folder, load_piece, settings(), FUNDS)
    about = {u["yf"]: (i, u) for i, u in enumerate(doc["names"])}
    shares = [rule.Share(b, about[b.ticker][1]["cik"], seen)
              for g in got.values() for b, seen in zip(g["shares"], g["seen"])]
    shares.sort(key=lambda s: about[s.bars.ticker][0])
    return {"heads": {p: g["head"] for p, g in got.items()}, "shares": shares,
            "funds": {b.ticker: b for b in got[1]["funds"]},
            "sessions": rules.sessions_of([s.bars for s in shares])}


@dataclass
class Side:
    """One of the two lists, ready to be marked."""
    exam: score.Exam
    trades: list                # every row's, as insider_rule made them
    fates: dict                 # what became of each signal, by row
    priced: int                 # its shares with a price


def sit(doc: dict, lines: dict, got: dict) -> tuple[list, dict, dict[str, Side]]:
    """(the signals, what was left out of the forms on the way, the two lists as two exams of one market each)."""
    sessions = got["sessions"]
    forms, left = rule.counted_forms(lines["forms"], got["shares"])
    found = rule.signals(forms, sessions)
    months, sides = len(old_lines()[0]), {}
    for key, ticker in config.INSIDER_TRIAL_FUND.items():
        company = {u["yf"]: u["cik"] for u in doc["names"] if key == "us" or u["scanner"]}      # priced or not
        listed = [s for s in got["shares"] if s.bars.ticker in company]
        try:
            trades, fates = rule.trades_of(found, listed, sessions, set(company.values()) - {None})
            m = score.build(MK, [s.bars for s in listed], got["funds"][ticker], sessions, rules.buyable)
            exam = score.prepare({MK: m}, trades, groups=rule.GROUPS, n_judged=1)
        except ValueError as e:                             # a trade that does not fit the bars it came from
            raise Refused([f"the marking stopped on the list {key!r}: {lt._plain_text(e)}"]) from e
        if exam.n_months != months:
            raise Refused([f"the prices end on {_iso(sessions[-1])}, but all fourteen lines have to cover the same {months} months"])
        sides[key] = Side(exam, trades, fates, len(listed))
    return found, left, sides


# ── the marking ──────────────────────────────────────────────────────────────

def _bar(lines: list[tuple], rng: np.random.Generator) -> dict:
    """The bar of fourteen lines: the twelve of 23 December and these (lead by month, trades held by month), the ones
    too few to judge left out."""
    return score.luck_bar(np.array([*old_lines()[2], *(lead for lead, held in lines if score._enough(held))]), rng)


def blind_run(exams: dict, k: int) -> dict:
    """Blind run ``k`` over both lists: the judged trades' own days and holding times under other names, from all the
    shares the 20 were picked from in the first half of the runs, from the 20 themselves in the second. Marked on
    condition 1, by a bar made from the twelve old lines and its own two."""
    kind = KINDS[k >= config.INSIDER_TRIAL_BLIND_RUNS // 2]
    rng = np.random.default_rng([int(config.LENS_TRIAL_SEED), int(k)])
    lines = {}
    for key, exam in exams.items():
        lead, held = score.blind_leads(exam, rng, near=kind == "near")
        lines[key] = lead[MK][0], held[MK][0]
    bar = _bar(list(lines.values()), rng)
    cells = {}
    for key, (lead, held) in lines.items():
        t = float(score._errors(lead))
        cells[key] = {"t": t if t == t else None, "pass": bool(score._enough(held)) and score.beats_luck(lead, bar["bar"])}
    return {"k": int(k), "kind": kind, **bar, "cells": cells}


def blind_verdict(runs: list[dict]) -> dict:
    """Is the marking fair? Not when more than 8 of the 200 runs pass on either list, nor when the leads of either
    kind on either list, each in its own errors, average more than half an error from zero, nor with runs missing."""
    asked, most = int(config.INSIDER_TRIAL_BLIND_RUNS), int(config.INSIDER_TRIAL_BLIND_MAX_PASSES)
    lean = float(config.INSIDER_TRIAL_BLIND_MAX_LEAN)
    passed = {key: sum(r["cells"][key]["pass"] for r in runs) for key in config.INSIDER_TRIAL_FUND}
    leans = []
    for key in config.INSIDER_TRIAL_FUND:
        for kind in KINDS:
            mine = [r["cells"][key] for r in runs if r["kind"] == kind]
            t = [c["t"] for c in mine if c["t"] is not None]
            mean = float(np.mean(t)) if t else None
            leans.append({"list": key, "kind": kind, "runs": len(t), "passed": sum(c["pass"] for c in mine),
                          "mean": mean, "spread": float(np.std(t, ddof=1)) if len(t) > 1 else None,
                          "ok": mean is None or abs(mean) <= lean})
    ok = len({r["k"] for r in runs}) >= asked and max(passed.values()) <= most and all(x["ok"] for x in leans)
    return {"runs": len(runs), "asked": asked, "most": most, "max_lean": lean, "passed": passed, "leans": leans, "ok": ok}


def blind_runs(sides: dict[str, Side], workers: int) -> dict:
    exams = {key: s.exam for key, s in sides.items()}
    runs = list(lt._each(lt._blind_job, range(int(config.INSIDER_TRIAL_BLIND_RUNS)), workers, lt._hold, (blind_run, exams)))
    lt._hold()
    return {**blind_verdict(runs), "each": runs}


def answer(sides: dict[str, Side], fair: bool) -> dict:
    """Both lists marked: the bar, and for each list the judged row (``cell``), the printed ones and the trades that
    held a wrong price. ``fair`` = what the blind runs say of the marking."""
    leads = {key: score._by_place(s.exam)[MK] for key, s in sides.items()}
    bar = _bar([(x["lead"][0], x["held"][0]) for x in leads.values()], np.random.default_rng(int(config.LENS_TRIAL_SEED)))
    out: dict = {**bar, "lists": {}}
    for key, s in sides.items():
        a = score.mark(s.exam, bar)
        mine = lambda cells: [c for c in cells if c["place"] == MK]  # noqa: B023 - one market: "both" says the same
        cell = mine(a["cells"])[0]
        cell["months"]["held"] = [int(x) for x in leads[key]["held"][0]]
        cell["as_marked"] = cell["verdict"]                 # what the six conditions say, whatever the blind runs did
        if not fair:
            cell["verdict"] = NO_ANSWER
        out |= {"months": a["months"], "late_from": a["late_from"]}
        out["lists"][key] = {"cell": cell, "printed": mine(a["printed"]), "market": a["markets"][MK],
                             "wrong_prices": a["wrong_prices"], "left_out": a["left_out"]}
    return out


# ── what is laid beside the second copy ──────────────────────────────────────

def _fate(found: list, side: Side) -> list[tuple]:
    """(ticker or None, why there is no marked trade or "") of every signal: the reasons before the buy, and the ones
    for which a trade cannot be compared with anything."""
    bought = {(t["sym"], t["sig"]): _iso(t["day"]) for t in side.trades if t["row"] == "judged"}
    left = {(t["sym"], t["bought"]): t["why"] for t in side.exam.left_out if t["row"] == "judged"}
    return [(ticker, why or left.get((ticker, bought[ticker, s.day]), "")) for s, (ticker, why) in
            zip(found, side.fates["judged"], strict=True)]


def _five(months: dict) -> dict:
    return {k: [int(x) if k == "held" else float(x) for x in months[k][0]] for k in ("lead", "fund", "year", "scaled", "held")}


def marks(found: list, sides: dict[str, Side], told: dict) -> dict:
    """The answer in the shape both copies of the exam write: signals, trades, months, checks and verdicts. The
    verdict is the six conditions' own; that no answer counts when the blind runs fail is said in the report."""
    out: dict = {"copy": "first", "lists": {}}
    for key, side in sides.items():
        exam, cell = side.exam, told["lists"][key]["cell"]
        s, made = exam.judged(MK), score._booked(exam, MK)[1]
        rows = np.flatnonzero(exam.sheets[MK].group == 0)
        odd = score._wrong_prices(s)
        trades = []
        for i, (t, q) in enumerate(zip(s.trades, rows, strict=True)):
            own, year = float(made["own"][q]), float(made["year_lead"][q])
            day, how, price = t["legs"][-1][:3]
            day = s.m.sessions[np.searchsorted(s.m.sessions, day)]      # a last price from a day the market was shut: the session after it
            trades.append({"cik": t["cik"], "sym": t["sym"], "signal": _iso(t["sig"]), "buy": _iso(t["day"]), "paid": t["px"],
                           "sale": _iso(day), "price": price, "how": how, "own": own, "alike": float(made["alike"][q]),
                           "scaled": float(made["alike_scaled"][q]), "year": own - year if year == year else None,
                           "fund": float(made["fund"][q]), "fees": float(made["fees"][q]),
                           "similar": sorted(s.m.tickers[j] for j in s.alike.names[i][: s.alike.n[i]]),
                           "wrong": [x["day"] for x in odd.get(i, [])]})
        clean = score._without(exam, {MK: score._wrong_prices(exam.sheets[MK])})
        out["lists"][key] = {
            "signals": [[f.cik, _iso(f.day), f.buyers, f.dollars, ticker, why]
                        for f, (ticker, why) in zip(found, _fate(found, side), strict=True)],
            "trades": sorted(trades, key=lambda t: (t["signal"], t["sym"])),
            "months": _five(score._by_place(exam)[MK]), "clean": _five(score._by_place(clean)[MK]),
            "bar": cell["bar"], "checks": cell["checks"], "verdict": cell["as_marked"]}
    return out


def _cell(v) -> str:
    if isinstance(v, list):
        return " ".join(map(str, v))
    return "" if v is None else f"{v:.8g}" if isinstance(v, float) else str(v).replace(",", ";")


def packed(name: str, columns: list[str], rows: list[list]) -> list[str]:
    """A table as log lines: comma separated, gzip, base64, cut into numbered parts between @@BEGIN and @@END. A
    session outside can read a log and never a file."""
    raw = ("\n".join([",".join(columns), *(",".join(map(_cell, r)) for r in rows)]) + "\n").encode("ascii", "replace")
    text = base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode("ascii")
    parts = [text[i:i + 2000] for i in range(0, len(text), 2000)]
    return [f"@@BEGIN {name} rows={len(rows)} sha={hashlib.sha256(raw).hexdigest()[:16]} parts={len(parts)}",
            *(f"@@{name} {i} {part}" for i, part in enumerate(parts)), f"@@END {name}"]


_TRADE = ("signal", "buy", "paid", "sale", "price", "how", "own", "alike", "scaled", "year", "fund", "fees", "similar", "wrong")


def packed_marks(m: dict) -> list[str]:
    """Every signal, every trade and every month of both lists, packed: ``clean`` = without the trades that held a wrong
    price, which condition 6 is asked of and no table shows by month."""
    lists, five = m["lists"].items(), ("lead", "fund", "year", "scaled", "held")
    return [*packed("trades", ["list", "cik", "sym", *_TRADE],
                    [[key, t["cik"], t["sym"], *(t[k] for k in _TRADE)] for key, x in lists for t in x["trades"]]),
            *packed("signals", ["list", "cik", "signal", "buyers", "dollars", "sym", "why"],
                    [[key, *s] for key, x in lists for s in x["signals"]]),
            *packed("months", ["list", "which", "month", *five],
                    [[key, which, month, *(x[which][k][i] for k in five)] for key, x in lists for which in ("months", "clean")
                     for i, month in enumerate(old_lines()[0])])]


# ── the whole exam ───────────────────────────────────────────────────────────

def thin_closes(head: dict) -> list[dict]:
    """A piece that got the closes people saw for too few of its shares: their companies' purchases count for nothing."""
    s = head["seen"]
    return [{"piece": head["piece"], "got": s["got"], "asked": s["asked"]}] if s["got"] < config.LENS_TRIAL_PIECE_MIN_PRICED * s["asked"] else []


def closes_line(t: dict) -> str:
    return f"piece {t['piece']} got the closes people saw on the day for only {t['got']:,} of the {t['asked']:,} shares it asked for"


def run_block(doc: dict, lines: dict, got: dict, sides: dict[str, Side]) -> dict:
    """The report's own record of what was run."""
    heads, sessions, shares = got["heads"], got["sessions"], got["shares"]
    funds = {}
    for key, ticker in config.INSIDER_TRIAL_FUND.items():
        b = got["funds"][ticker]
        counted = sessions[sessions >= lt._day(config.LENS_TRIAL_FROM)]
        funds[key] = {"ticker": ticker, "first": _iso(b.day[0]), "last": _iso(b.day[-1]),
                      "gaps": int(np.setdiff1d(counted, b.day).size)}
    seen = [h["seen"] for h in heads.values()]
    return {"period": doc["period"], "pieces": int(doc["pieces"]), "list": doc["digest"], "listed_at": doc["made_at"],
            "commit": doc["commit"], "settings": doc["settings"], "counts": doc["counts"], "lines": doc["lines"],
            "quarters": lines["quarters"], "minutes": round(sum(h["minutes"] for h in heads.values()), 1),
            "longest": max(h["minutes"] for h in heads.values()), "sessions": len(sessions),
            "first": _iso(min(s.bars.day[0] for s in shares)), "last": _iso(max(s.bars.day[-1] for s in shares)),
            "asked": {"scanner": doc["counts"]["scanner"], "us": doc["counts"]["us"]},
            "priced": {key: s.priced for key, s in sides.items()}, "funds": funds,
            "seen": {"asked": sum(x["asked"] for x in seen), "got": sum(x["got"] for x in seen),
                     "missing": sorted(t for x in seen for t in x["missing"])},
            "failed": [f for h in heads.values() for f in h["failed"]],
            "thin": [{**t, "market": "US"} for p in sorted(heads) for t in lt.thin_markets(heads[p])],
            "thin_closes": [t for p in sorted(heads) for t in thin_closes(heads[p])],
            "bars_end": lt.bars_end({MK: [s.bars for s in shares]}, heads).get(MK, {})}


def pooled(doc: dict, lines: dict, folder, workers: int = 1) -> tuple[dict, dict]:
    """(the report, the marks): the pooled pieces, the blind runs, then the answers."""
    got = pool(doc, folder)
    found, left, sides = sit(doc, lines, got)
    run = run_block(doc, lines, got, sides)
    for t in run["thin"]:
        print(f"::warning::insider exam: {rp.thin_line(t)}", flush=True)
    for t in run["thin_closes"]:
        print(f"::warning::insider exam: {closes_line(t)}", flush=True)
    # Said before any answer is worked out, so that nobody can read an answer first and then decide what to think of
    # the marking.
    blind = blind_runs(sides, workers)
    print(f"\n{blind_line(blind)}\n", flush=True)
    if not blind["ok"]:
        print("::warning::insider exam: NO ANSWER, the marking itself failed its own check", flush=True)
    told = answer(sides, blind["ok"])
    m = marks(found, sides, told)
    reasons = {key: dict(Counter(why for *_, why in x["signals"] if why)) for key, x in m["lists"].items()}
    rows = {key: {row: dict(Counter(why or "bought" for _t, why in fates)) for row, fates in s.fates.items()}
            for key, s in sides.items()}
    return {"kind": REPORT_KIND, "schema": SCHEMA, "made_at": utc_now_iso(), "run": run, "forms": left,
            "signals": {"count": len(found), "companies": len({f.cik for f in found}), "small_second": rule.small_seconds(found),
                        "first": _iso(found[0].day) if found else None, "last": _iso(found[-1].day) if found else None,
                        "no_trade": reasons, "by_row": rows},
            "blind": blind, "answer": told}, m


# ── the report ───────────────────────────────────────────────────────────────

_LIST = {"scanner": "The scanner's list", "us": "All US shares"}
_ROWS = {**{f"hold_{n}": f"sold after {n} daily prices" for n in config.INSIDER_TRIAL_OTHER_HOLDS},
         rule.STOP_ROW: f"with an order resting {config.VIVEK_BOT_MAX_STOP_PCT:g}% under the price paid"}
_WHY = {
    "no_share_on_list": "the company has no share on this list",
    "few_prices": f"every share of it on this list had fewer than {config.LENS_TRIAL_DOLLAR_SESSIONS} prices, or none",
    "not_buyable": f"under the bot's price or turnover floor, fewer than {config.LENS_TRIAL_MIN_SESSIONS} prices, or it did "
                   "not trade that day",
    "trade_open": "the share was still held",
    "no_next_session": "the prices end there",
    "no_trade_next_session": "the share did not trade the next session",
    "wrong_price": f"it opened more than {config.LENS_TRIAL_DAY_LIMIT:g} times above or below its close before",
    "a recent wrong price": f"bought, then left out: a wrong price in the {config.LENS_TRIAL_WRONG_SESSIONS} sessions up to "
                            "the signal, so nobody can say how much that share really moves",
    "too few similar shares": f"bought, then left out: fewer than {config.LENS_TRIAL_ALIKE_MIN} shares to compare it with",
    "too little history to rank it": f"bought, then left out: fewer than {config.LENS_TRIAL_JUMPY_MIN} daily moves to say how "
                                     "much it moves",
}


def _cells(rep: dict) -> list[tuple[str, dict]]:
    return [(_LIST[key], x["cell"]) for key, x in rep["answer"]["lists"].items()]


def blind_line(blind: dict) -> str:
    """How the blind runs did, in three short sentences."""
    passed = " and ".join(f"{n}{'' if i else ' passed'} on {_LIST[key][0].lower() + _LIST[key][1:]}"
                          for i, (key, n) in enumerate(blind["passed"].items()))
    means = [x["mean"] for x in blind["leans"] if x["mean"] is not None]
    lay = f"between {_num(min(means))} and {_num(max(means))}" if means else "nowhere (they held nothing), counted in"
    return (f"Blind runs, {blind['runs']} with names picked blindly: {passed}, where up to {blind['most']} of {blind['asked']} is allowed "
            f"on each. Their average leads, by list and kind, lay {lay} errors, where up to {blind['max_lean']:g} either way is allowed. "
            + ("The marking passed its own check." if blind["ok"] else "THE MARKING FAILED ITS OWN CHECK."))


def _opening(rep: dict) -> list[str]:
    """What a reader has to know before any figure."""
    run, left, out = rep["run"], rep["forms"], []
    again = "re-run that piece's job on the run's page (the pool follows by itself) before reading a verdict"
    if not rep["blind"]["ok"]:
        out.append(f"**{NO_ANSWER}.** Names picked blindly have no edge, and here too many of them passed or their leads lay too "
                   "far from zero. So the marking cannot be trusted, and no verdict counts. That stands: the exam is run again "
                   "only if a plain mistake is found, and then both answers are printed. The figures below are there only to help "
                   "find one.")
    out += [f"- **LOW PRICES**: {rp.thin_line(t)}. The names it missed are in no figure below: {again}." for t in run["thin"]]
    out += [f"- **CLOSES MISSING**: {closes_line(t)}. The prices on their insiders' forms cannot be checked, so those companies "
            f"give no signal unless another share of theirs fits: {again}." for t in run["thin_closes"]]
    asked = left["lines"] - left["lines_no_company"]
    if left["lines_no_close"] > (1 - config.LENS_TRIAL_PIECE_MIN_PRICED) * asked:
        out.append(f"- **PURCHASES NOT CHECKED**: {left['lines_no_close']:,} of the {asked:,} purchases in companies with a priced "
                   f"share ({left['lines_no_close'] / asked:.0%}) had no close to hold their price against, so they count for nothing.")
    if len(run["bars_end"]) > 1:
        out.append("- **PRICED ON DIFFERENT DAYS**: the bars end on " + "; on ".join(
            f"{day} in piece{'s' if len(ps) > 1 else ''} {', '.join(map(str, ps))}" for day, ps in run["bars_end"].items())
            + f". The last signal that counts is of {config.INSIDER_TRIAL_TO} and its share is sold a month later, so this can move "
            "only the rows sold later and a share that stopped trading.")
    return [*out, ""] if out else []


def _said(rep: dict) -> str:
    """The whole answer in one sentence."""
    if not rep["blind"]["ok"]:
        return f"{NO_ANSWER}: the marking failed its own check, so no verdict counts."
    return " ".join(f"{name}: {c['verdict']}." for name, c in _cells(rep))


def _in_short(rep: dict) -> list[str]:
    rows = [[name, c["verdict"], f"{c['trades']:,}", _pct(c["lead"]["per_trade"]),
             "-" if c["lead"]["low"] is None else f"{_pct(c['lead']['low'])} to {_pct(c['lead']['high'])}", _pct(c["fund"]["per_trade"])]
            for name, c in _cells(rep)]
    return ["## In short", "", f"**{_said(rep)}**", "",
            *_table(["list", "verdict", "trades", "lead %", "most likely between %", "against the fund %"], rows),
            "How to read it: *lead* is how much more a trade made than similar shares bought the same day, in % of the money "
            f"put in and before fees; the true lead is *most likely between* the next two figures, {config.LENS_TRIAL_RANGE_ERRORS:g} "
            "errors either side (an error is no mistake here: it is how far luck alone usually moves a figure); *against the fund* is "
            "the lead over the list's index fund, after the trade's fees.", "",
            "This is the first of two copies of the exam. No answer counts until the second, on the same prices, finds the same "
            "trades and the same verdicts and says the same of the blind runs. The exam is run once: nothing in the rule or the "
            "lists is changed and tried again.", "",
            f"- {blind_line(rep['blind'])}",
            "- PASS: it met all six conditions that were written down before the run. That is not a go for real money, and not yet a "
            "place on paper. Two more checks come first, each with a pass mark written before it is run: the years before 2019, and "
            "similar shares in the same kind of business. Missing one turns it down. After both, a place on paper is the owner's ruling.",
            "- NOT SHOWN: it failed at least one of the six. That does not prove that it is worth nothing: the gain can also be too "
            "small to see here.",
            f"- TOO FEW: it held shares in fewer than {config.LENS_TRIAL_MIN_MONTHS} of the {len(rep['answer']['months'])} months, too "
            "few to be judged.",
            "- The long list contains the short one, so a pass on both is not two proofs, and a pass on the long list alone is "
            "nothing the bot can trade: it does not scan NYSE.", ""]


def _what_was_run(rep: dict) -> list[str]:
    run, left, sig, late = rep["run"], rep["forms"], rep["signals"], config.LENS_TRIAL_LATE_FROM[:4]
    out = ["## What was run", "",
           f"When at least {config.INSIDER_TRIAL_BUYERS} officers or directors of a US company had reported buying its shares "
           f"on the forms of one session and the {config.INSIDER_TRIAL_BEFORE_SESSIONS} before it, and together they paid "
           f"US${config.INSIDER_TRIAL_USD:,} or more, its share was bought at the next open and sold at the first open after "
           f"{config.INSIDER_TRIAL_HOLD} daily prices. No stop, no target, ${float(config.VIVEK_BOT_POSITION_NOTIONAL):,.0f} a "
           "trade. What counts as a pass was written down before any price was run (docs/DECISIONS_2026-10-14.md). Report only: "
           "no trade rule moves.", ""]
    for key, name in _LIST.items():
        f = run["funds"][key]
        out.append(f"- {name}: prices for {run['priced'][key]:,} of {run['asked'][key]:,} names; index fund {f['ticker']}, "
                   f"{f['first']} to {f['last']}")
        if f["gaps"]:
            out.append(f"- {f['ticker']} has no price on {f['gaps']} of the sessions since {config.LENS_TRIAL_FROM}; its last "
                       "close stands in for them")
    n = run["counts"]
    out += [f"- bars from {run['first']} to {run['last']}, {run['sessions']:,} sessions; signals from {config.LENS_TRIAL_FROM} "
            f"to {config.INSIDER_TRIAL_TO}; early years up to the end of {int(late) - 1}, late years from {late}",
            f"- the long list: {n['nasdaq']:,} shares in Nasdaq Trader's NASDAQ file and {n['other']:,} on NYSE and NYSE American, "
            f"less {n['refused']:,} names that the bot's two name tests refuse (funds, listed products); {n['with_company']:,} of the "
            f"{n['us']:,} left have a company number in the SEC's ticker file",
            f"- the insiders' forms: the SEC's files of {run['quarters'][0]} to {run['quarters'][-1]} ({len(run['quarters'])} "
            f"quarters, none missing), read {run['lines']['made_at']}, last filing day {run['lines']['last_filing']}, file "
            f"{run['lines']['sha256'][:16]}. In it are Form 4s that are no correction and not marked as a planned purchase, with an "
            f"officer or a director among the filers, and their purchases of common shares filed within "
            f"{config.SEC_CHECK_MAX_FILING_LAG_DAYS} days",
            "- to check the prices typed on the forms: the closes people saw on the day (dividends and later splits put back) came "
            f"for {run['seen']['got']:,} of the {run['seen']['asked']:,} priced shares whose company has such a form",
            f"- {run['pieces']} pieces from one list made {run['listed_at']} (the longest took {run['longest']} minutes, all of them "
            f"together {run['minutes']}); commit {run['commit']}, settings {run['settings']['digest']}, list {run['list']}", "",
            "How to read it: from the forms in that file to the signals. A line is one purchase on a form, and it is counted under "
            "the first reason that leaves it out.", ""]
    lines = [["in the file", left["forms"], left["lines"]],
             ["of a company with no priced share on the long list", left["forms_no_company"], left["lines_no_company"]],
             [f"no close that day or in the {config.INSIDER_TRIAL_PRICE_DAYS} days before", "", left["lines_no_close"]],
             [f"price more than {config.INSIDER_TRIAL_PRICE_AWAY:.0%} away from that close", "", left["lines_price_away"]],
             ["a copy of a line on an earlier form", "", left["lines_copies"]],
             ["left with no line that counts", left["forms_no_line_left"], ""],
             ["used", left["forms_used"], left["lines_used"]]]
    out += _table(["step", "forms", "lines"], [[a, *(f"{x:,}" if x != "" else "" for x in b)] for a, *b in lines])
    out += [f"They gave **{sig['count']:,} signals** in {sig['companies']:,} companies"
            + (f", the first on {sig['first']} and the last on {sig['last']}" if sig["count"] else "")
            + f". In {sig['small_second']:,} of them the second-biggest buyer paid less than US${config.INSIDER_TRIAL_SMALL_SECOND_USD:,}.", "",
            "### The check against the close, by the year of the purchase", "",
            "How to read it: the purchases of companies with a priced share. *Too far* are those over "
            f"{config.INSIDER_TRIAL_PRICE_AWAY:.0%} away from the close people saw, in % of the ones that have such a close. If that falls "
            "steadily from the early years to the late ones, later splits are still in some of the closes: honest purchases are then "
            "missing, most of them in shares that later fell so low that they were consolidated.", ""]
    rows = []
    for year, by in left["by_year"].items():
        lines, none, far = sum(by.values()), by.get("lines_no_close", 0), by.get("lines_price_away", 0)
        rows.append([year, f"{lines:,}", f"{none:,}", f"{far:,}", _pct(far / (lines - none) if lines > none else None, 1, sign=False)])
    return [*out, *_table(["bought in", "lines", "no close", "too far", "too far %"], rows)]


def _the_blind_runs(rep: dict) -> list[str]:
    b, from_ = rep["blind"], {"all": "all the shares the similar ones were picked from", "near": "the similar shares themselves"}
    half = b["asked"] // 2
    rows = [[_LIST[x["list"]], from_[x["kind"]], x["runs"], x["passed"], _num(x["mean"]), _num(x["spread"], sign=False),
             "yes" if x["ok"] else "NO"] for x in b["leans"]]
    return ["## Can the marking be trusted?", "",
            f"Before any answer was worked out, {b['runs']} blind runs went through the same marking: the same days and holding "
            f"times on both lists, but other names. In {half} of them each name was drawn from all the shares the "
            f"{config.LENS_TRIAL_ALIKE_N} similar ones were picked from, in the others from those {config.LENS_TRIAL_ALIKE_N} "
            "themselves, which is the harder check. They have no edge, so if many pass, or if their leads lean one way, the marking "
            "is wrong. They are marked on condition 1 alone, each by a bar of its own.", "", f"- {blind_line(b)}", "",
            "How to read it: the average lead of the runs of one kind on one list, each counted in its own errors. Fair marking "
            f"gives about 0 with a spread of about 1. An average more than {b['max_lean']:g} from 0 fails it, and so do more than "
            f"{b['most']} passes on one list, both kinds together.", "",
            *_table(["list", "names drawn from", "runs", "passed", "average, in errors", "spread", f"within {b['max_lean']:g} of 0"], rows)]


def _the_answer(rep: dict) -> list[str]:
    a, size = rep["answer"], float(config.VIVEK_BOT_POSITION_NOTIONAL)
    rows = [[name, f"{c['trades']:,}", c["months_held"], _pct(c["lead"]["per_trade"]), _pct(c["lead"]["error"], sign=False),
             _num(c["lead"]["t"]), _num(c["bar"], sign=False), *(_thousands(c[w][h]) for w in ("lead", "fund") for h in ("early", "late")),
             _pct(c["year"]["per_trade"]), _num(c["scaled"]["t"]), c["verdict"], lt._failed_checks(c)] for name, c in _cells(rep)]
    return ["## The answer", "", f"**{_said(rep)}**", "",
            "How to read it: *lead* is how much more a trade made than its similar shares, in % of the money put in (1% of a "
            f"${size:,.0f} trade is ${size / 100:,.0f}). *Error* is how far luck alone usually moves that figure either way, and "
            "*errors* is the lead divided by it. *Early* and *late* are the whole lead of those years in thousands of dollars.", "",
            "To PASS on a list, all six have to hold there. If one does not, it reads NOT SHOWN, and *failed* says which:", "",
            "1. *errors* is at or above *the bar*. Fourteen lines have sat this exam (twelve on 23 December and these two), and one of "
            "fourteen can look good by luck alone. So the bar is what the luckiest of them reaches in 1 history out of 20 when the "
            f"real leads are taken out and the months drawn again, and never under {config.LENS_TRIAL_MIN_ERRORS:g}. Here that luck "
            f"reached {_num(a['luck'], sign=False)}",
            "2. *early* and *late* are both above zero",
            "3. both *fund* figures are above zero: the lead over that list's index fund, after the trades' fees",
            "4. *check 4* is above zero: the lead over similar shares that had also risen or fallen about as much over the past year",
            "5. *check 5* is at or above the bar too: the errors of the lead when the similar shares are scaled to swing as much as "
            "the share bought, with as much money in them each day",
            "6. all of that holds again, by the same bar, without the trades that held a wrong price (those figures are under *Wrong "
            "prices*). A 6 under *failed* means that this alone stopped a pass", "",
            f"**TOO FEW** means that it held something in fewer than {config.LENS_TRIAL_MIN_MONTHS} of the {len(a['months'])} months "
            "(*months held*). It cannot pass then and has no say in the bar.", "",
            *_table(["list", "trades", "months held", "lead %", "error %", "errors", "the bar", "early $k", "late $k", "fund early $k",
                     "fund late $k", "check 4 %", "check 5 errors", "verdict", "failed"], rows)]


def _still_hiding(rep: dict) -> list[str]:
    rows = [[name, *(_pct(c["lead"][k]) for k in ("per_trade", "low", "high")), *(_pct(c["scaled"][k]) for k in ("low", "high")),
             _pct(c["smallest_seen"], sign=False)] for name, c in _cells(rep)]
    return ["## What could still be hiding", "",
            "How to read it: the true lead a trade is most likely somewhere between *from* and *to* "
            f"({config.LENS_TRIAL_RANGE_ERRORS:g} errors either side), and the next two are the same range for the lead check 5 "
            "reads. *Smallest seen*: if the true lead were that big, condition 1 would see it 8 times in 10, and the other "
            "conditions could still turn it down. A smaller lead can be real and still read NOT SHOWN. Where the verdict is TOO FEW or "
            f"{NO_ANSWER}, these figures cannot be trusted either.", "",
            *_table(["list", "lead %", "from %", "to %", "check 5 from %", "check 5 to %", "smallest seen %"], rows)]


def _the_money(rep: dict) -> list[str]:
    rows = []
    for name, c in _cells(rep):
        if m := c.get("money"):
            rows.append([name, _num(m["days_held"], 1, sign=False), _num(m["at_once"], 1, sign=False),
                         _num(m["dollars"], 0, sign=False), *(_pct(m["a_year_share"][k], 1) for k in ("own", "alike", "fund"))])
    return ["## The money", "",
            "How to read it: *sessions held* is an average trade's. *Open at once* and *money in the market* are averages over every "
            "session since the first day that counts. The last three columns are the gain a year on that money, not compounded: the "
            "rule's after its fees, its similar shares' after the same fees, and the index fund's with no fees. It is the gain on the "
            "money at work, not what an account would have made.", "",
            *_table(["list", "sessions held", "open at once", "money in the market $", "rule % a year", "similar shares % a year",
                     "fund % a year"], rows)]


def _each_year(rep: dict) -> list[str]:
    cells = [(name, {y["year"]: y for y in c["by_year"]}) for name, c in _cells(rep) if c.get("by_year")]
    years = sorted({y for _, by in cells for y in by})
    out = ["## Each year", ""]
    for key, how in (("lead", "How to read it: the average lead over similar shares, in %, of the trades bought that year, with the "
                              "number of trades in brackets."),
                     ("fund", "How to read it: the same trades' average lead over the index fund, after fees.")):
        out += [how, "", *_table(["list", *map(str, years)], [[name, *(
            f"{_pct(by[y][key])} ({by[y]['trades']:,})" if by[y]["trades"] else "-" for y in years)] for name, by in cells])]
    return out


def _printed_only(rep: dict) -> list[str]:
    rows = [[_LIST[key], _ROWS[c["row"]], f"{c['trades']:,}", _pct(c["lead"]["per_trade"]), _pct(c["lead"]["error"], sign=False),
             _num(c["lead"]["t"]), *(_thousands(c[w][h]) for w in ("lead", "fund") for h in ("early", "late")),
             _pct(c["year"]["per_trade"]), _num(c["scaled"]["t"]), _pct(c["worst"]["per_trade"])]
            for key, x in rep["answer"]["lists"].items() for c in x["printed"]]
    return ["## Beside the answer, never judged", "",
            "How to read it: as the answer table, for the same signals sold later (a share still held is not bought again), and for "
            "the same trades with the widest stop the bot allows, filled at its level or at the open when the price opened below it. "
            "They cannot pass, however good a figure looks: more rows are more chances to be lucky, and the bar does not allow for "
            "these. *At the low* is the lead with every stop filled at the day's lowest price; the truth is between the two. A share still "
            "held when the prices end counts at its last price, so the newest of the rows sold later were held for less.", "",
            *_table(["list", "what", "trades", "lead %", "error %", "errors", "early $k", "late $k", "fund early $k", "fund late $k",
                     "check 4 %", "check 5 errors", "at the low %"], rows)]


def _without_the_best(rep: dict) -> list[str]:
    rows = []
    for name, c in _cells(rep):
        if b := c.get("without_best"):
            left = b["share_left"]
            rows.append([name, _pct(c["lead"]["per_trade"]), _pct(b["per_trade"]),
                         "none" if left is not None and left <= 0 else _pct(left, 0, sign=False),
                         ", ".join(f"{t['sym']} {t['bought']} {_pct(t['lead'], 0)}" for t in b["best"])])
    return ["## Without the best trades", "",
            f"How to read it: the lead a trade again with its best {config.LENS_TRIAL_BEST_TRADES} taken out, and how much of the "
            "whole lead that leaves. A lead that hangs on a handful of trades is hard to tell from luck. *None* means those few were "
            "the whole lead; a dash, that there was no lead to begin with.", "",
            *_table(["list", "lead %", "without them %", "share left %", "the best, the day of the buy and each one's lead %"], rows)]


def _how_alike(rep: dict) -> list[str]:
    rows = []
    for name, c in _cells(rep):
        if like := c.get("likeness"):
            rows.append([name, *(_pct(x, 1, sign=False) for x in like["jumpy"][:2]),
                         *(_num(None if x is None else x / 1e6, 1, sign=False) for x in like["dollars"][:2]),
                         *(_pct(x, 0) for x in like["year"]), like["similar_wrong"]])
    return ["## How alike the similar shares were", "",
            "How to read it: each pair should be close: the shares bought, then their similar shares, on the day of the signal. *Move* "
            "is a usual day's move, *dollars* the millions traded a day, *year* the change over the past year. Bosses often buy after "
            "a fall, so the two *year* figures may lie apart; check 4 compares with shares picked to have the same past year. The last "
            "column counts the trades with a wrong price among their similar shares.", "",
            *_table(["list", "move %", "similar move %", "dollars m", "similar dollars m", "year %", "similar year %", "check 4 year %",
                     "wrong prices"], rows)]


def _no_trade(rep: dict) -> list[str]:
    sig = rep["signals"]
    order = {why: i for i, why in enumerate(_WHY)}
    whys = sorted({why for by in sig["no_trade"].values() for why in by}, key=order.__getitem__)
    rows = [["signals", *(f"{sig['count']:,}" for _ in _LIST), ""],
            *([why.replace("_", " "), *(f"{sig['no_trade'][key].get(why, 0):,}" for key in _LIST), _WHY[why]] for why in whys),
            ["trades marked", *(f"{sig['count'] - sum(sig['no_trade'][key].values()):,}" for key in _LIST), ""]]
    later = [[_LIST[key], _ROWS[row], f"{by.get('bought', 0):,}", f"{by.get('trade_open', 0):,}"]
             for key, x in sig["by_row"].items() for row, by in x.items() if row != "judged"]
    return ["## Signals that made no trade", "",
            "How to read it: every signal, why some became no trade on a list, and the trades that are left. They are the trades of the "
            "answer table.", "", *_table(["", *_LIST.values(), "what it means"], rows),
            "How to read it: the same signals in the rows sold later, where a share is held longer and so blocks more of them. "
            "*Bought* counts the trades later left out too, so it can be more than the trades under *Beside the answer*.", "",
            *_table(["list", "what", "bought", "share still held"], later)]


def _wrong_prices(rep: dict) -> list[str]:
    limit = config.LENS_TRIAL_DAY_LIMIT
    held: dict = {}
    for key, x in rep["answer"]["lists"].items():
        for w in x["wrong_prices"]:
            if w["row"] == "judged":
                for move in w["moves"]:
                    held.setdefault((w["sym"], move["day"], move["times"]), []).append(_LIST[key])
    rows = [[sym, day, f"x{times:,.2f}" if times >= 1 else f"x{times:.4f}", "; ".join(names)]
            for (sym, day, times), names in sorted(held.items())]
    without = []
    for name, c in _cells(rep):
        x = c["clean"]
        without.append([name, f"{x['left_out']:,}", _pct(x["lead"]["per_trade"]), _num(x["lead"]["t"]),
                        *(_thousands(x[w][h]) for w in ("lead", "fund") for h in ("early", "late")),
                        _pct(x["year"]["per_trade"]), _num(x["scaled"]["t"])])
    out = ["## Wrong prices", "",
           f"How to read it: any of a day's four prices (open, high, low, close) more than {limit:g} times away from the close before "
           f"is taken as wrong. A move that big counts as {limit:g} times, on both sides, and no order fills at such a price. Each "
           "such day that a judged trade held is listed, with how many times the close before it was.", "",
           *(_table(["share", "day", "moved", "on"], rows[:lt._LISTED]) if rows else ["None.", ""])]
    if len(rows) > lt._LISTED:
        out += [f"And {len(rows) - lt._LISTED:,} more, in the report file.", ""]
    return [*out, "### Without them (check 6)", "",
            "How to read it: the answer table's figures again, without the trades that held a wrong price. *Left out* is how many those "
            "were. A pass has to hold on these figures too, by the same bar.", "",
            *_table(["list", "left out", "lead %", "errors", "early $k", "late $k", "fund early $k", "fund late $k", "check 4 %",
                     "check 5 errors"], without)]


def _broken_shares(rep: dict) -> list[str]:
    run, out = rep["run"], ["## Shares with something missing", ""]
    gone, broke = run["seen"]["missing"], run["failed"]
    out.append(f"- no closes as people saw them, or for under {config.LENS_TRIAL_PIECE_MIN_PRICED:.0%} of their days, so purchases of their "
               "company could not be checked against them: "
               + (", ".join(gone[:lt._LISTED]) + (f" and {len(gone) - lt._LISTED} more" if len(gone) > lt._LISTED else "") if gone else "none"))
    odd = rep["forms"]["misfits"]
    out.append(f"- closes that may be wrong: {len(odd)} companies, none of whose bosses' purchases on the first 3 days they bought fits the close "
               "people saw" + (": " + ", ".join(odd[:lt._LISTED]) + (" ..." if len(odd) > lt._LISTED else "") if odd else ""))
    out.append("- the code broke on: " + ("; ".join(f"{f['ticker']} ({f['error']})" for f in broke) if broke else "none"))
    return [*out, ""]


def _cannot_tell(rep: dict) -> list[str]:
    return ["## What no figure here can tell", "",
            "- Both lists hold only companies that are listed today. That may be kinder to the rule than to its similar shares: bosses "
            "often buy after a fall, and the fallen that went under are gone. The missing takeovers pull the other way. Nobody has "
            "measured which is bigger here; check 4 should take out part of it. The index fund is not flattered at all, so being ahead "
            "of it here is easier than in life.",
            "- A pass can still be false: luck does that up to 1 time in 20.",
            "- Some purchases are no opinion: a director's fund taking part in a share sale, a board's regular buying plan, a second "
            "boss who bought for a few dollars. The forms do not mark them.",
            f"- Thin shares cost more to trade than the {config.VIVEK_SLIPPAGE_BPS[MK] / 100:g}% slippage charged here on each fill, "
            f"and the broker's minimum of US${config.VIVEK_ASSUMED_BROKER_MIN_FEE[MK]:g} a fill is assumed: no broker has been chosen.",
            "- Most foreign companies did not have to file these forms before March 2026. They are on the lists as similar shares and "
            "hardly ever give a signal.",
            "- The SEC's files come out weeks after a quarter ends. Trading this would need the daily forms, and that is not tested here.",
            "- Prices are adjusted for later splits and dividends, so a price floor years ago is read off an adjusted price, and a false "
            f"price less than {config.LENS_TRIAL_DAY_LIMIT:g} times away from the close before is not seen.",
            "- A bad month that has not come yet cannot be seen either.", ""]


def _every_month(rep: dict) -> list[str]:
    """The figures the verdicts were worked out from, so the marking can be redone."""
    a, cells = rep["answer"], _cells(rep)
    kinds = (("lead", "over similar shares"), ("fund", "over the fund"), ("year", "same past year"), ("scaled", "same swing and money"))
    out = ["## Every month, to redo the marking", "",
           "How to read it: each figure is that month's lead added up over all trades, where 1 is the money put in one trade: over the "
           "similar shares (conditions 1 and 2), over the index fund after fees (3), over similar shares with the same past year (4), "
           "and over the similar shares with the same swing and the same money at work (5). *Held* counts the trades held at some time "
           "in the month. *Errors* is the average month divided by (the spread of the months, counted with one less than their number, "
           "over the root of their number); the late years begin with "
           f"{a['months'][a['late_from']]}. *The bar* is luck_bar in scanner/lens_trial_score.py, seed {config.LENS_TRIAL_SEED}, over "
           f"the twelve lines in data/research/lens_trial/{OLD_LINES.name} and then the first column of each table here, without a list "
           "that is too few to judge. The same columns without the trades that held a wrong price (6), and all of these to more "
           "digits, are packed at the end of the log, in the table *months*.", ""]
    for name, c in cells:
        m = c["months"]
        out += [f"### {name}", "", *_table(["month", *(title for _, title in kinds), "held"], [
            [month, *(f"{m[k][i]:.6f}" for k, _ in kinds), m["held"][i]] for i, month in enumerate(a["months"])])]
    return out


def report_lines(rep: dict) -> list[str]:
    """The whole report as markdown, plain ASCII."""
    parts = (_opening, _in_short, _what_was_run, _the_blind_runs, _the_answer, _still_hiding, _the_money, _each_year, _printed_only,
             _without_the_best, _how_alike, _no_trade, _wrong_prices, _broken_shares, _cannot_tell, _every_month)
    lines = ["# The insider rule's exam", "", *(line for part in parts for line in part(rep))]
    return [line.encode("ascii", "replace").decode("ascii") for line in lines]


# ── command line ─────────────────────────────────────────────────────────────

def _cmd_plan(a) -> None:
    pieces = lt.pieces_for(a.pieces)
    lines, sha = read_lines(a.lines)
    doc = make_list(lines, sha, pieces)
    atomic_write(pathlib.Path(a.out), json.dumps(doc))
    n = doc["counts"]
    print(f"insiders' purchases: {len(lines['forms']):,} forms, read {lines['made_at']}, last filing day {lines['last_filing']}")
    print(f"the long list: {n['us']:,} names ({n['refused']:,} funds and listed products left out), {n['scanner']:,} of them on the "
          f"scanner's list; {n['with_company']:,} have a company number, {n['filed']:,} an insider's purchase")
    print(f"{doc['period']}, {pieces} pieces; list {doc['digest']}, commit {doc['commit']}, settings {doc['settings']['digest']}")
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"pieces={json.dumps(list(range(1, pieces + 1)))}\ncount={pieces}\n")


def _cmd_piece(a) -> None:
    doc = read_list(a.universe)
    got = run_piece(doc, a.piece)
    head = got["head"]
    m, seen = head["markets"][MK], head["seen"]
    print(f"piece {a.piece} of {head['of']}: {m['priced']} of {len(m['asked'])} priced; the closes people saw came for "
          f"{seen['got']} of {seen['asked']}")
    gone = sorted(set(m["asked"]) - {b.ticker for b in got["shares"]})
    if gone:
        print(f"  no price for {', '.join(gone)}")
    if seen["missing"]:
        print(f"  no closes as people saw them, or not for enough days, for {', '.join(seen['missing'])}")
    for f in head["failed"]:
        print(f"::warning::insider exam: {f['ticker']} left out, the code broke on it: {f['error']}", flush=True)
    for t in lt.thin_markets(head):
        print(f"::warning::insider exam: {rp.thin_line({**t, 'market': 'US'})}", flush=True)
    for t in thin_closes(head):
        print(f"::warning::insider exam: {closes_line(t)}", flush=True)
    paths = save_piece(a.out, got)
    print(f"saved {', '.join(f'{p.name} ({p.stat().st_size / 1e6:.1f} MB)' for p in paths)} after {head['minutes']} min")


def _cmd_pool(a) -> None:
    doc = read_list(a.universe)
    lines, sha = read_lines(a.lines)
    if sha != doc["lines"]["sha256"]:
        raise Refused(["the list of insiders' purchases is not the file the names were listed with"])
    report, m = pooled(doc, lines, a.pieces, a.workers if a.workers > 0 else vp.default_workers())
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    text = "\n".join(report_lines(report)) + "\n"
    output.write_json(out / "insider_trial.json", report, indent=None, separators=(",", ":"))
    output.write_json(out / "marks.json", m, indent=None, separators=(",", ":"))
    atomic_write(out / "insider_trial.md", text)
    print(text)                                             # every table, in the log
    if a.summary_md:
        with open(a.summary_md, "a", encoding="utf-8") as fh:
            fh.write(text)
    print("\n".join(packed_marks(m)), flush=True)
    print(f"\nwrote {', '.join(sorted(p.name for p in out.glob('*.*')))} to {out}")
    print(f"INSIDER EXAM, first copy: {_said(report)}", flush=True)     # the last line, for whoever reads only the end


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="The insider rule's exam, in pieces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="check the forms and write the one list every piece reads")
    p.add_argument("--lines", required=True, help="insider_lines.json.gz of the SEC data check")
    p.add_argument("--pieces", default="auto", help="auto (config's count) or an allowed count")
    p.add_argument("--out", required=True)
    p.add_argument("--github-output", default=None, help="append pieces=[...] and count= here")
    p.set_defaults(run=_cmd_plan)
    p = sub.add_parser("piece", help="price one piece")
    p.add_argument("--universe", required=True)
    p.add_argument("--piece", type=int, required=True, help="counted from 1")
    p.add_argument("--workers", type=int, default=0, help="taken like the other exam's; a piece is all download and needs none")
    p.add_argument("--out", required=True, help="folder for the piece's two files")
    p.set_defaults(run=_cmd_piece)
    p = sub.add_parser("pool", help="put the pieces together, mark them and report")
    p.add_argument("--universe", required=True)
    p.add_argument("--lines", required=True, help="the same file the plan was given")
    p.add_argument("--pieces", required=True, help="folder holding every piece")
    p.add_argument("--workers", type=int, default=1, help="processes for the blind runs; 0 = every CPU")
    p.add_argument("--out", required=True, help="folder for the report, its figures and marks.json")
    p.add_argument("--summary-md", default=None, help="APPEND the report to this file")
    p.set_defaults(run=_cmd_pool)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        a.run(a)
    except Refused as e:
        # The run's page shows only the ::error:: line, so the reasons go in it.
        why = " ".join("; ".join(e.problems[:3]).split())
        more = f"; and {len(e.problems) - 3} more" if len(e.problems) > 3 else ""
        print(f"::error::insider exam {a.cmd}: {len(e.problems)} problem(s), nothing reported: {why}{more}", flush=True)
        for line in e.problems:
            print(f"  - {line}", flush=True)
        if a.cmd == "pool":
            print("To heal it: on the run's page re-run the job of each piece named above (the pool follows by itself), or start "
                  "the run again.", flush=True)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
