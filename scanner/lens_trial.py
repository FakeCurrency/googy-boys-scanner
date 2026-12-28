"""The four-way test, run in pieces (23 Dec 2026). SIMULATION ONLY.

PhaseMap, Momentum, Ignition and one plain rule, each against a similar share
bought the same day and an index fund held the same days, over every ASX and
NASDAQ name. The pass mark was written down and pushed before a price was run:
docs/DECISIONS_2026-10-14.md, "the other three screens take the same exam".

This file holds no rule and marks nothing. What a trade is lives in
lens_trial_rules.py, what a pass is in lens_trial_score.py; here is the running
of it on free runners (.github/workflows/lens_trial.yml), in the shape of
replay_pieces.py, and the report:

  python -m scanner.lens_trial plan  --out DIR/universe.json [--exam WORD]
      loads both markets' lists ONCE and writes them down with the commit and a
      digest of every setting the test reads. Every piece reads that file, and
      with it which exam is sat: the four-way test, or a word of the small-shares
      family of 28 December (small, early, bands, halt, bands-early, halt-early).
  python -m scanner.lens_trial piece --universe DIR/universe.json --piece 3 --out DIR
      piece p of n takes names [p-1::n] of each market, prices them, finds the
      three screens' trades and saves bars and trades. Piece 1 also fetches the
      two index funds.
  python -m scanner.lens_trial pool  --universe DIR/universe.json --pieces DIR --out REPORT
      puts the pieces back in the list's order, marks the blind runs FIRST and
      prints how they did, then the twelve answers, then writes the report.

  python -m scanner.lens_trial remark --universe DIR/universe.json --pieces DIR --out OUTDIR
      marks the SAVED pieces of an earlier run of the exams small or early again,
      with no new download: the whole report, with its section "With one price
      step charged" (28 Dec 2026, evening). It takes pieces made by another commit
      or other settings, which the pool refuses, and says so on the first screen.

The pool REFUSES (exit 2, one line a fault) rather than answer on part of the
list: a piece that is missing, unreadable or doubled, or one from another list,
commit, set of settings or period. What is not a fault but matters is said at the
top of the report: a piece that got too few prices, pieces priced on different
days. If the blind runs pass too often the marking itself is wrong: the figures
are still printed, but every verdict reads NO ANSWER.

ASCII only on every line printed and in the report.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import functools
import hashlib
import io
import json
import logging
import multiprocessing
import os
import pathlib
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import config, output
from . import replay_pieces as rp
from . import vivek_backtest as vb
from . import vivek_parity as vp
from .journal_common import atomic_write, utc_now_iso
from .replay_pieces import Refused

log = logging.getLogger("vivek.lens_trial")

SCHEMA = 1
LIST_KIND = "lens-trial-list"
PIECE_KIND = "lens-trial-piece"
REPORT_KIND = "lens-trial-report"
# What the test borrows from the rest of config: which names are on the list,
# which of them can be bought, and what a trade costs.
_BORROWED = ("MARKETS", "BAR_FINAL", "PRODUCT_NAME_PATTERNS", "VIVEK_BOT_EXCLUDE_FUNDS",
             "VIVEK_BOT_EXCLUDE_PRODUCTS", "VIVEK_BOT_MIN_PRICE", "VIVEK_BOT_MIN_ADV",
             "VIVEK_BOT_MAX_NOTIONAL_PCT_ADV", "VIVEK_BOT_MIN_STOP_PCT", "VIVEK_BOT_MAX_STOP_PCT",
             "VIVEK_BOT_POSITION_NOTIONAL", "VIVEK_SLIPPAGE_BPS", "VIVEK_COMMISSION_BPS",
             "VIVEK_ASSUMED_BROKER_MIN_FEE",
             # what Specs' own code reads beside its SPEC_ numbers (the small-shares exam)
             "STOP_BUFFER", "RESIST_LOOKBACK", "PIVOT_WINDOW", "MIN_TRADEABLE_RR", "DEMOTE_LOW_RR",
             # how long "back from the halt" holds: the insider exam's own month
             "INSIDER_TRIAL_HOLD")
# What a piece has to say about itself before the pool can judge it.
_HEAD = ("piece", "of", "list", "listed_at", "period", "commit", "settings", "minutes", "markets", "failed")
_EPOCH = dt.date(1970, 1, 1)


# ── which exam ───────────────────────────────────────────────────────────────
# "four" is the exam of 23 December. "small" (28 December) is the same marking on the
# small end of one market: Specs, Ignition and the plain rule, among shares that trade
# too little for the bot. The list says which one it was made for, so every piece and
# the pool sit the same one.
#
# Later on 28 December five more words joined "small" (config.LENS_TRIAL_SMALL_EXAMS;
# the decision doc, "the checks on the small-shares pass, a lower bar, and one
# left-field rule"). A word says WHO sits the exam ("small": the morning's three;
# "bands": Specs and the plain rule in each half of the band; "halt": back from the
# halt) and WHICH YEARS ("late": the morning's own, 2019 to 2026; "early": the years
# before 2019). Either set of years has a last day of prices, and every later price
# is cut off before anything is looked for.

def exam_of(doc: dict) -> str:
    return str(doc.get("exam") or "four")


def exams() -> tuple:
    """Every word an exam can be asked for by."""
    return ("four", *config.LENS_TRIAL_SMALL_EXAMS)


def kind_of(exam: str) -> str:
    """Who sits it: "four", or "small", "bands" or "halt" for a word of the small-shares
    family. A word that names no exam is refused."""
    if exam not in exams():
        raise Refused([f"there is no exam called {exam!r}: it is one of {', '.join(exams())}"])
    return "four" if exam == "four" else config.LENS_TRIAL_SMALL_EXAMS[exam][0]


def window_of(exam: str) -> dict | None:
    """The years a small-shares exam reads (config.LENS_TRIAL_SMALL_WINDOWS: first buy
    day, late years, last day of prices, first day of prices, what the download is
    asked for); None for the exam of 23 December."""
    return None if kind_of(exam) == "four" else config.LENS_TRIAL_SMALL_WINDOWS[config.LENS_TRIAL_SMALL_EXAMS[exam][1]]


def years_gone_by(window: dict | None) -> bool:
    """Is it a window of years the ten-year download does not hold (the years before
    2019)? Only those cut prices off at the front as well, and only of those does the
    law ask that the history reach back far enough, "or the run says so and stops"."""
    return bool(window and window["bars_from"])


def put_in_force(exam: str) -> None:
    """Put an exam's years in force FOR THIS PROCESS: the first buy day and the first
    day of the late years, which the rules, the marking and the report all read from
    config at the moment they need them. Called once by each command before anything
    else, and by every worker process as it starts (a spawned worker imports config
    afresh). The exam of 23 December has no window of its own and changes nothing."""
    window = window_of(exam)
    if window:
        config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM = window["from"], window["late_from"]


def _must_be_in_force(exam: str) -> None:
    """Refused when this process still reads another exam's years. Every part checks it,
    so that the years before 2019 can never be marked by the dates of the years after."""
    window = window_of(exam)
    if window and (config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM) != (window["from"], window["late_from"]):
        raise Refused([f"the exam {exam!r} reads buys from {window['from']}, but this process has "
                       f"{config.LENS_TRIAL_FROM} in force: put_in_force was not called"])


def markets_of(exam: str) -> tuple:
    return tuple(config.LENS_TRIAL_MARKETS if kind_of(exam) == "four" else config.LENS_TRIAL_SMALL_MARKETS)


def period_of(exam: str) -> str:
    """What the download is asked for."""
    window = window_of(exam)
    return window["period"] if window else config.LENS_TRIAL_PERIOD


def groups_of(exam: str) -> tuple[tuple, int]:
    """A small-shares exam: (who sits it and each printed row, how many of them are
    judged). The exam of 23 December keeps the marking's own."""
    kind = kind_of(exam)
    if kind == "bands":
        return ((("specs", "low"), ("specs", "high"), ("strongest", "low"), ("strongest", "high"),
                 ("specs", "over_split")), 4)
    if kind == "halt":
        return ((("halt", "judged"), ("halt", "down"), ("halt", "one_session"), ("halt", "any_turnover"),
                 ("halt", "no_specs")), 1)
    return ((("specs", "judged"), ("ignition", "judged"), ("strongest", "judged"),
             ("specs", "grade_b"), ("specs", "any_turnover")), 3)


# ── the doors to the other two parts ─────────────────────────────────────────
# Every call to them goes through one of these two. Imported only when asked for:
# `plan` needs neither, and a test can hand in stand-ins by replacing them.

def _rules():
    from . import lens_trial_rules
    return lens_trial_rules


def _score():
    from . import lens_trial_score
    return lens_trial_score


# ── small helpers ────────────────────────────────────────────────────────────

def _date(day) -> str:
    """A day number (whole days since 1970) as a date."""
    return (_EPOCH + dt.timedelta(days=int(day))).isoformat()


def _day(iso: str) -> int:
    return (dt.date.fromisoformat(iso) - _EPOCH).days


def _plain_text(s) -> str:
    """Any text as one plain ASCII line that cannot break a table or a log."""
    flat = " ".join(str(s).split()).replace("|", "/")
    return flat.encode("ascii", "replace").decode("ascii")


def _what_broke(e: Exception) -> str:
    return _plain_text(f"{type(e).__name__}: {e}")[:160]


def _each(fn, jobs, workers: int, init=None, initargs: tuple = ()):
    """``fn`` over ``jobs``, results in the jobs' order, on ``workers`` processes.
    ``spawn``, as vivek_parity: a download leaves threads behind, and forking a
    process that has threads can hang."""
    jobs = list(jobs)
    if workers <= 1 or len(jobs) <= 1:
        if init:
            init(*initargs)
        yield from map(fn, jobs)
        return
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=ctx,
                             initializer=init, initargs=initargs) as ex:
        yield from ex.map(fn, jobs)


# ── what every piece must agree on ───────────────────────────────────────────

def settings() -> dict:
    """The rules in force: each screen's own version, and one digest over every
    setting the test reads, so a number that moved under the same versions still
    tells two pieces (or two reports) apart."""
    import phasemap.config as pm

    from .momentum import config as mo
    ours = sorted(n for n in dir(config) if n.startswith(("LENS_TRIAL_", "IGNITION_", "SPEC_")))
    rulesets = {"phasemap": pm.RULESET_VERSION, "momentum": mo.RULESET_VERSION,
                "ignition": config.IGNITION_RULESET_VERSION}
    every = {"config": {n: rp._plain(getattr(config, n)) for n in (*ours, *_BORROWED)},
             # Momentum's defaults, its BT_* box and the floors its gate reads
             "momentum": {n: rp._plain(getattr(mo, n)) for n in dir(mo) if n.isupper() and n[0] != "_"},
             "phasemap": rp._plain(pm.CONFIG), "rulesets": rulesets}
    return {"digest": rp._digest(every), "rulesets": rulesets}


# ── the list ─────────────────────────────────────────────────────────────────

def pieces_for(asked: str | int = "auto") -> int:
    """How many pieces to cut the run into: config's answer, or one of the few
    other counts the button offers. It changes nothing in the test."""
    if str(asked) == "auto":
        return int(config.LENS_TRIAL_PIECES)
    if str(asked) not in {str(n) for n in config.LENS_TRIAL_PIECE_CHOICES}:
        raise Refused(["pieces must be auto or one of "
                       f"{', '.join(map(str, config.LENS_TRIAL_PIECE_CHOICES))}, got {asked!r}"])
    return int(asked)


def make_list(pieces: int, exam: str = "four") -> dict:
    """Load each market's list once and write down every name the test asks for
    (``market_names`` has already left out the funds and the listed products)."""
    from .universe import _CACHE_MIN
    _must_be_in_force(exam)
    out, problems, commit = {}, [], rp.code_commit()
    if not commit:
        problems.append("nobody can tell which commit this code is, so a piece made by another one would not be seen")
    for mk in markets_of(exam):
        names, facts = vp.market_names(mk, None)
        twice = sorted({s for key in ("symbol", "yf")
                        for s, n in Counter(str(u.get(key)) for u in names).items() if n > 1})
        if not names:
            problems.append(f"{mk}: the list came back empty")
        elif len(names) < _CACHE_MIN.get(mk, 0):
            # a directory that will not answer leaves a short bundled list
            problems.append(f"{mk}: only {len(names)} names came back; that is a fallback list, "
                            "not the market")
        if twice:
            problems.append(f"{mk}: {', '.join(twice[:10])} listed twice")
        out[mk] = {"names": [{k: str(u.get(k) or "") for k in ("symbol", "yf", "name", "sector")}
                             for u in names],
                   "products_out": int((facts.get("product_rule") or {}).get("universe_removed", 0))}
    if problems:
        raise Refused(problems)
    return {"kind": LIST_KIND, "schema": SCHEMA, "made_at": utc_now_iso(), "exam": exam,
            "period": period_of(exam), "pieces": int(pieces), "commit": commit,
            "settings": settings(), "digest": rp._digest(out), "markets": out}


def read_list(path) -> dict:
    """The list file, or Refused when it is not one or was edited by hand."""
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        ok = doc["kind"] == LIST_KIND and doc["schema"] == SCHEMA
        whole = rp._digest(doc["markets"]) == doc["digest"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Refused([f"the list file cannot be read ({_what_broke(e)})"]) from e
    if not ok:
        raise Refused(["the list file is not a four-way test list of this version"])
    if not whole:
        raise Refused(["the list file was changed after it was made (its digest does not match)"])
    return doc


# ── one piece ────────────────────────────────────────────────────────────────

def _share_job(job: tuple) -> tuple[list, dict, str | None]:
    """One share through the three screens: (trades, counts, what broke or None).
    One share the code cannot read must not cost the piece."""
    find, bars, sessions = job
    try:
        trades, counts = find(bars, sessions)
        return trades, counts, None
    except Exception as e:  # noqa: BLE001 - counted and named, never swallowed
        return [], {}, _what_broke(e)


def _add(total: dict, more: dict) -> dict:
    """Add one share's counts to the running ones, however deep they are nested.
    A tuple key becomes words, because JSON has no tuples."""
    for k, v in more.items():
        k = " ".join(map(str, k)) if isinstance(k, tuple) else str(k)
        if isinstance(v, dict):
            _add(total.setdefault(k, {}), v)
        else:
            total[k] = total.get(k, 0) + int(v)
    return total


def _in_order(counts: dict) -> dict:
    """The same counts with each row's reasons from A to Z: which share met a reason
    first hangs on how the list was cut, and nothing in the report may."""
    if any(isinstance(v, dict) for v in counts.values()):
        return {k: _in_order(v) for k, v in counts.items()}
    return dict(sorted(counts.items()))


def cut(bars: list, window: dict | None) -> list:
    """The bars a window lets anybody see: nothing after its last day of prices and
    nothing before its first (the years before 2019: the world ends on 31 December
    2018; the morning's own years, 2019 to 2026: on 31 December 2026, whatever a later
    download reaches). A share with no bar left is left out. Done right after the
    download and the cleaning, for the shares and for the fund, before anything is
    looked for."""
    if not window or (window["to"] is None and window["bars_from"] is None):
        return bars
    first = _day(window["bars_from"]) if window["bars_from"] else None
    last = _day(window["to"]) if window["to"] else None
    out = []
    for b in bars:
        keep = np.ones(len(b.day), dtype=bool)
        if first is not None:
            keep &= b.day >= first
        if last is not None:
            keep &= b.day <= last
        if keep.all():                         # nothing of it lies outside: the share is handed on as it came
            out.append(b)
        elif keep.any():
            out.append(dataclasses.replace(b, **{f.name: getattr(b, f.name)[keep] for f in dataclasses.fields(b)
                                                 if isinstance(getattr(b, f.name), np.ndarray)}))
    return out


def _bars(mk: str, names: list[dict], frames: dict) -> tuple[list, list[dict]]:
    """(the Bars of every name that got a usable price, the names whose bars broke
    the code)."""
    bars, broke = [], []
    for u in names:
        if u["yf"] not in frames:
            continue
        try:
            b = _rules().bars_of(u["yf"], mk, frames[u["yf"]], u["name"], u["sector"])
        except Exception as e:  # noqa: BLE001 - counted with the shares the screens broke on
            broke.append({"market": mk, "ticker": u["yf"], "error": _what_broke(e)})
            continue
        if b is not None and len(b.day):
            bars.append(b)
    return bars, broke


def _funds(doc: dict | None = None) -> list[tuple[str, str]]:
    """(market, ticker) of this test's index funds: one for each market on the list."""
    return [(mk, config.LENS_TRIAL_FUND[mk]) for mk in (doc["markets"] if doc else config.LENS_TRIAL_MARKETS)]


def fund_bars(period: str, funds: list[tuple[str, str]] | None = None, window: dict | None = None) -> list:
    """The two index funds' bars, or Refused: without them nothing can be marked.
    A fund whose bars start after the first buy day is a download that was cut
    short, not a fund (both are far older).

    ``window`` = a small-shares exam's years: the bars are cut to them, and where
    the exam is of years gone by (``years_gone_by``) the fund must have
    LENS_TRIAL_MIN_SESSIONS daily prices before the first buy day. If Yahoo's
    history does not reach back that far the run says so and stops: it is never
    moved to later dates."""
    out, problems = [], []
    for mk, ticker in funds or _funds():
        name = {"symbol": ticker, "yf": ticker, "name": "index fund", "sector": ""}
        frames, _ = vb.fetch_market_frames(mk, [name], period)
        bars, broke = _bars(mk, [name], frames)
        got, bars = len(bars), cut(bars, window)
        if not bars:
            why = f" ({broke[0]['error']})" if broke else " (none inside the exam's years)" if got else ""
            problems.append(f"no price for the {mk} index fund {ticker}{why}: run it again")
        elif bars[0].day[0] > _day(config.LENS_TRIAL_FROM):
            problems.append(f"the {mk} index fund {ticker} has bars only from {_date(bars[0].day[0])}, "
                            f"after the first buy day {config.LENS_TRIAL_FROM}: run it again")
        elif years_gone_by(window):
            before = int((bars[0].day < _day(window["from"])).sum())
            if before < int(config.LENS_TRIAL_MIN_SESSIONS):
                problems.append(
                    f"the {mk} index fund {ticker} has only {before} daily prices before the first buy day "
                    f"{window['from']} (its bars start {_date(bars[0].day[0])}) and the exam needs "
                    f"{config.LENS_TRIAL_MIN_SESSIONS}: its history does not reach back far enough. The exam "
                    "is not moved to later dates")
        out += bars
    if problems:
        raise Refused(problems)
    return out


def run_piece(doc: dict, piece: int, workers: int = 1) -> dict:
    """Price one piece's names and find the three screens' trades in them:
    {"head", "shares", "funds", "trades"}."""
    if not 1 <= piece <= int(doc["pieces"]):
        raise Refused([f"there is no piece {piece} in a run of {doc['pieces']}"])
    t0 = time.time()
    exam = exam_of(doc)
    _must_be_in_force(exam)
    window = window_of(exam)
    if doc["period"] != period_of(exam):
        raise Refused([f"the list asks for {doc['period']} of prices, the exam {exam!r} for {period_of(exam)}"])
    funds = fund_bars(doc["period"], _funds(doc), window) if piece == 1 else []
    markets, shares, failed = {}, [], []
    for mk, names in rp.piece_names(doc, piece).items():
        frames, sources = vb.fetch_market_frames(mk, names, doc["period"]) if names else ({}, {})
        bars, broke = _bars(mk, names, frames)
        # "priced" is what the download gave, so that a thin download is still seen as
        # one when the exam's years then leave out the names listed after them
        markets[mk] = {"asked": [u["yf"] for u in names], "priced": len(bars), "sources": sources,
                       "counts": {}}
        if window and (window["to"] or window["bars_from"]):
            later = sum(1 for b in bars if window["to"] and int(b.day[-1]) > _day(window["to"]))
            bars = cut(bars, window)
            if years_gone_by(window):
                markets[mk]["in_window"] = len(bars)
            elif later:
                # the morning's own years (2019 to 2026) on a download that reaches past them: said only when
                # it happened, so that a piece of a run that ends inside them is what it was
                markets[mk]["cut_after"] = later
        shares += bars
        failed += broke
    # Nothing at all from a market is an outage, not a thin download: stop here, so
    # that re-running the failed jobs asks again.
    dead = [mk for mk, m in markets.items() if m["asked"] and not m["priced"]]
    if dead:
        raise Refused([f"piece {piece} got no price at all for {mk}: run it again" for mk in dead])
    trades: list[dict] = []
    find = _rules().trades_of
    if exam != "four":
        find = functools.partial(find, exam=exam)
    sessions = {mk: _rules().sessions_of([b for b in shares if b.market == mk]) for mk in markets}
    log.info("[trial] piece %d: %d shares priced in %.1f min, looking for trades",
             piece, len(shares), (time.time() - t0) / 60)
    # a worker process starts from config as it is written: it is told which exam's years are in force
    started = (put_in_force, (exam,)) if window else (None, ())
    done = _each(_share_job, [(find, b, sessions[b.market]) for b in shares], workers, *started)
    for b, (found, counts, error) in zip(shares, done, strict=True):
        if error:
            failed.append({"market": b.market, "ticker": b.ticker, "error": error})
            continue
        trades += found
        _add(markets[b.market]["counts"], counts)
    most = float(config.LENS_TRIAL_PIECE_MAX_FAILED)
    if len(failed) > most * max(len(shares), 1):
        raise Refused([f"piece {piece}: the code broke on {len(failed)} of {len(shares)} shares, over the "
                       f"{100 * most:.0f}% line. That is a fault in the code, so running it again will "
                       "not help",
                       *(f"{f['market']} {f['ticker']}: {f['error']}" for f in failed[:10])])
    head = {"kind": PIECE_KIND, "schema": SCHEMA, "piece": piece, "of": int(doc["pieces"]),
            "list": doc["digest"], "listed_at": doc["made_at"], "period": doc["period"],
            "commit": rp.code_commit(), "settings": settings(), "made_at": utc_now_iso(),
            "workers": workers, "minutes": round((time.time() - t0) / 60, 2),
            "markets": markets, "failed": failed}
    if exam != "four":
        head["exam"] = exam
    return {"head": head, "shares": shares, "funds": funds, "trades": trades}


# ── a piece on disk ──────────────────────────────────────────────────────────

def pack(bars: list) -> tuple[dict[str, np.ndarray], list[dict]]:
    """(arrays, records) of some Bars: each array field end to end with every
    share's length in ``bars``, the words in the records. The fields are read off
    the class, so one added later is saved too."""
    n = np.array([len(b.day) for b in bars], dtype=np.int64)
    arrays, records = {"bars": n}, [{} for _ in bars]
    for f in [f.name for f in dataclasses.fields(bars[0])] if bars else []:
        parts = [getattr(b, f) for b in bars]
        if not isinstance(parts[0], np.ndarray):
            for rec, v in zip(records, parts):
                rec[f] = v
        elif [len(p) for p in parts] != n.tolist() or len({p.dtype for p in parts}) != 1:
            raise ValueError(f"the bars' {f!r} does not line up with their days")
        else:
            arrays[f] = np.concatenate(parts)
    return arrays, records


def unpack(arrays: dict, records: list[dict]) -> list:
    """``pack``'s inverse, to the last bit."""
    n, held = arrays["bars"], [f for f in arrays if f != "bars"]
    if len(n) != len(records) or any(len(arrays[f]) != int(n.sum()) for f in held):
        raise ValueError("the numbers do not cover every share")
    at = np.concatenate([[0], np.cumsum(n)]).tolist()
    return [_rules().Bars(**rec, **{f: arrays[f][at[i]:at[i + 1]] for f in held})
            for i, rec in enumerate(records)]


def write_pair(folder, piece: int, arrays: dict, words: dict) -> tuple[pathlib.Path, pathlib.Path]:
    """Write a piece's two files, each swapped in whole: the bars as numbers in the
    .npz, everything else in the .json, which names its .npz by digest so that a
    torn or swapped pair is seen."""
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    json_path, npz_path = rp.piece_paths(folder, piece)
    npz_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = npz_path.with_suffix(".npz.tmp")
    tmp.write_bytes(buf.getvalue())
    os.replace(tmp, npz_path)
    # Not output.write_json: that rounds nothing but turns a NaN into null, and a
    # piece must come back exactly as it went in. No page ever reads this file.
    text = json.dumps({"numbers": hashlib.sha256(buf.getvalue()).hexdigest(), **words}, default=rp._scalar)
    atomic_write(json_path, text)
    return json_path, npz_path


def save_piece(folder, got: dict) -> tuple[pathlib.Path, pathlib.Path]:
    arrays, records = pack(got["shares"] + got["funds"])
    n = len(got["shares"])
    return write_pair(folder, got["head"]["piece"], arrays, {
        **got["head"], "shares": records[:n], "funds": records[n:], "trades": got["trades"]})


def read_pair(folder, piece: int, kind: str, schema: int, what: str, rebuild) -> dict:
    """A saved piece as ``rebuild(its words, its arrays)`` gives it back; an error
    with a plain reason if the two files are not whole, or not ``what`` it is."""
    json_path, npz_path = rp.piece_paths(folder, piece)
    for p in (json_path, npz_path):
        if not p.is_file():
            raise FileNotFoundError(f"is missing ({p.name})")
    try:
        head = json.loads(json_path.read_text(encoding="utf-8"))
        if head.get("kind") != kind or head.get("schema") != schema:
            raise ValueError(f"not {what} of this version")
        gone = [k for k in _HEAD if k not in head]
        if gone:
            raise ValueError(f"it does not say its {', '.join(gone)}")
        raw = npz_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != head["numbers"]:
            raise ValueError(f"{npz_path.name} is not the file it was saved with")
        with np.load(io.BytesIO(raw), allow_pickle=False) as z:
            return rebuild(head, {k: z[k] for k in z.files})
    except Exception as e:  # noqa: BLE001 - whatever is wrong with it, it is unreadable
        raise ValueError(f"cannot be read ({_what_broke(e)})") from e


def _rebuilt(head: dict, arrays: dict) -> dict:
    shares, funds, trades = head.pop("shares"), head.pop("funds"), head.pop("trades")
    bars = unpack(arrays, shares + funds)
    return {"head": head, "shares": bars[:len(shares)], "funds": bars[len(shares):], "trades": trades}


def load_piece(folder, piece: int) -> dict:
    """A saved piece as ``run_piece`` made it; an error with a plain reason if not."""
    return read_pair(folder, piece, PIECE_KIND, SCHEMA, "a four-way test piece", _rebuilt)


# ── putting the pieces together ──────────────────────────────────────────────

def _faults(doc: dict, piece: int, got: dict, funds: list[tuple[str, str]] | None = None,
            again: bool = False) -> list[str]:
    """What stops one readable piece from being pooled with the others.

    ``again`` (``remark`` only): a piece whose head has NO "exam" key at all is taken as of the list's own exam. The
    morning run of the small-shares exam (28 Dec 2026) wrote the word into its list alone; pieces carry it only since
    the later exams of that day. Such a piece is still held to its list by the list's digest and day, its commit, its
    settings, its period and its names, and a head that NAMES another exam is refused as ever."""
    head, out = got["head"], []
    if head["piece"] != piece:
        out.append(f"says it is piece {head['piece']}: the same piece twice")
    if head["of"] != int(doc["pieces"]):
        out.append(f"was cut for a run of {head['of']}")
    if (head["list"], head["listed_at"]) != (doc["digest"], doc["made_at"]):
        out.append(f"was made for another list ({head['list']} of {head['listed_at']})")
    if head["period"] != doc["period"]:
        out.append(f"covers {head['period']}, not {doc['period']}")
    if exam_of(head) != exam_of(doc) and not (again and "exam" not in head):
        out.append(f"sat the exam {exam_of(head)!r}, not {exam_of(doc)!r}")
    if head["commit"] != doc["commit"]:
        out.append(f"ran on commit {head['commit']}, not {doc['commit']}")
    if head["settings"] != doc["settings"]:
        out.append(f"ran on other settings ({head['settings']['digest']}, not {doc['settings']['digest']})")
    asked = {mk: [u["yf"] for u in names] for mk, names in rp.piece_names(doc, piece).items()}
    if {mk: m["asked"] for mk, m in head["markets"].items()} != asked:
        out.append("did not ask for the names the list gives it")
    held = {(b.market, b.ticker) for b in got["shares"]}
    stray = sorted(held - {(mk, t) for mk, ts in asked.items() for t in ts})
    if stray:
        out.append("holds " + ", ".join(t for _, t in stray[:10]) + ", which the list does not give it")
    loose = sorted({(t["mk"], t["sym"]) for t in got["trades"]} - held)
    if loose:
        out.append("holds trades in " + ", ".join(t for _, t in loose[:10]) + " but no bars for them")
    want = [ticker for _mk, ticker in funds or _funds(doc)] if piece == 1 else []
    if [b.ticker for b in got["funds"]] != want:
        out.append("does not hold the two index funds" if want else "holds an index fund, piece 1's job")
    return out


def on_calendar(trades: list[dict], sessions: np.ndarray) -> tuple[list[dict], list[dict]]:
    """(the trades bought on the session right after their signal, the others). A
    piece reads its calendar off its own shares, so on an odd day it could differ
    from the calendar all the shares give together. (The small-shares exams find such
    a piece's trades again first, ``found_again``, so nothing of theirs lands here.)"""
    after = dict(zip(sessions[:-1].tolist(), sessions[1:].tolist()))
    kept, left = [], []
    for t in trades:
        (kept if after.get(t["sig"]) == t["day"] else left).append(t)
    return kept, left


def gather(doc: dict, folder, load=None, ours: dict | None = None,
           funds: list[tuple[str, str]] | None = None, again: bool = False) -> dict:
    """{piece: what it holds} for every piece of the list, or Refused with every
    fault found, not only the first. Another test that runs in pieces hands in how
    its own are read (``load``), its ``ours`` = settings() and its two funds.

    ``again`` = the saved pieces of an earlier run are marked again (``remark``): the
    list and its pieces may then have been made by another commit or other settings
    than this code's. Every other fault still refuses, and each piece must still be
    of the list's own commit and settings."""
    load, ours = load or load_piece, ours or settings()
    n, problems, got = int(doc["pieces"]), [], {}
    for key, value in {"commit": rp.code_commit(), "settings": ours}.items():
        if value != doc.get(key) and not again:
            problems.append(f"this code's {key} is {value!r}, the list's is {doc.get(key)!r}")
    for piece in range(1, n + 1):
        try:
            got[piece] = load(folder, piece)
        except (OSError, ValueError) as e:
            problems.append(f"piece {piece} of {n} {e}")
            continue
        problems += [f"piece {piece} of {n} {why}" for why in _faults(doc, piece, got[piece], funds, again)]
    ours = {rp.piece_paths(folder, k)[0].name for k in range(1, n + 1)}
    extra = sorted(p.name for p in pathlib.Path(folder).glob("piece-*.json") if p.name not in ours)
    if extra:
        problems.append(f"{', '.join(extra)}: not a piece of this run of {n}")
    where: dict[tuple, list[int]] = {}
    for piece, g in got.items():
        for b in g["shares"]:
            where.setdefault((b.market, b.ticker), []).append(piece)
    twice = [(k, ps) for k, ps in sorted(where.items()) if len(ps) > 1]
    problems += [f"{mk} {t} turns up {len(ps)} times (piece {' and '.join(map(str, ps))})"
                 for (mk, t), ps in twice[:10]]
    if len(twice) > 10:
        problems.append(f"{len(twice) - 10} more names turn up more than once")
    if problems:
        raise Refused(problems)
    return got


def found_again(exam: str, bars: list, days: np.ndarray, workers: int = 1) -> tuple[list[dict], dict, list[dict]]:
    """(the trades, the counts, the shares the code broke on) of one piece's shares, found
    again on ``days``, the calendar all the shares give together.

    The pass mark knows one calendar: "A session is a day on which at least a quarter of
    the market's listed shares trade" (change 9), and "A price on a day the market was
    shut fills nothing" (change 11). A piece reads its own off a sixteenth of the list.
    Where the two differ, the piece could buy or sell on a day the market was shut, miss
    the market's next session, and hold a later signal back behind a trade the pool then
    dropped. Settled on 28 Dec 2026, when two copies of the small-shares exam were laid
    side by side: such a piece's trades are found again here. A piece whose calendar IS
    the market's found exactly these trades already, and is left as it is."""
    find = functools.partial(_rules().trades_of, exam=exam)
    started = (put_in_force, (exam,)) if window_of(exam) else (None, ())
    trades, counts, failed = [], {}, []
    done = _each(_share_job, [(find, b, days) for b in bars], workers, *started)
    for b, (found, c, error) in zip(bars, done, strict=True):
        if error:
            failed.append({"market": b.market, "ticker": b.ticker, "error": error})
            continue
        trades += found
        _add(counts, c)
    return trades, counts, failed


def pool(doc: dict, folder, workers: int = 1, saved: bool = False) -> dict:
    """Every piece of the list, checked and put back in the list's own order. ``saved`` =
    they are the saved pieces of an earlier run, marked again (``gather``'s ``again``)."""
    exam = exam_of(doc)
    _must_be_in_force(exam)
    got = gather(doc, folder, again=saved)
    out = {"heads": {p: g["head"] for p, g in got.items()}, "shares": {}, "sessions": {}, "trades": {},
           "off_calendar": {}, "calendar_days_apart": {}, "counts": {},
           "funds": {b.market: b for b in got[1]["funds"]},
           "failed": [f for g in got.values() for f in g["head"]["failed"]]}
    for mk, listed in doc["markets"].items():
        place = {u["yf"]: i for i, u in enumerate(listed["names"])}
        mine = {p: [b for b in g["shares"] if b.market == mk] for p, g in got.items()}
        out["shares"][mk] = sorted((b for bs in mine.values() for b in bs), key=lambda b: place[b.ticker])
        out["sessions"][mk] = days = _rules().sessions_of(out["shares"][mk])
        apart = {p: len(np.setxor1d(_rules().sessions_of(bs), days)) for p, bs in mine.items() if bs}
        # The small-shares exams (not the exam of 23 December, which stays as it was run):
        # a piece whose own calendar is not the market's has its trades found again on the
        # market's, which is the pass mark's session.
        again = {p: found_again(exam, mine[p], days, workers)
                 for p in sorted(apart) if apart[p] and exam != "four"}
        if again:
            known = {(f["market"], f["ticker"]) for f in out["failed"]}
            out["failed"] += [f for p in again for f in again[p][2] if (f["market"], f["ticker"]) not in known]
            out.setdefault("found_again", {})[mk] = {"pieces": sorted(again),
                                                     "trades": [t for p in sorted(again) for t in again[p][0]]}
            # ... and the way the pool put this market together until 28 Dec 2026 is kept beside it: every
            # piece's own trades, less those not bought on the market's next session. The run of that
            # morning was marked so, and the law wants both answers printed (``first_way``).
            own = sorted((t for g in got.values() for t in g["trades"] if t["mk"] == mk), key=lambda t: place[t["sym"]])
            out.setdefault("first_way", {})[mk] = on_calendar(own, days)[0]
        # sorted() keeps one share's trades in the order its piece found them
        found = sorted((t for p, g in got.items()
                        for t in (again[p][0] if p in again else [t for t in g["trades"] if t["mk"] == mk])),
                       key=lambda t: place[t["sym"]])
        out["trades"][mk], out["off_calendar"][mk] = on_calendar(found, days)
        out["calendar_days_apart"][mk] = sum(apart.values())
        counts: dict = {}
        for p, g in got.items():
            _add(counts, again[p][1] if p in again else g["head"]["markets"][mk]["counts"])
        # the lower bar and the halt count their signals by year too: a table of its own
        by_year = counts.pop(_rules().BY_YEAR, None) if exam_of(doc) != "four" else None
        if by_year is not None:
            out.setdefault("by_year", {})[mk] = _in_order(by_year)
        out["counts"][mk] = _in_order(counts)
    return out


def reaches_back(doc: dict, got: dict) -> None:
    """An exam of years gone by (``years_gone_by``) needs LENS_TRIAL_MIN_SESSIONS
    sessions of the list before its first buy day, and prices that run to the month
    its window ends in. If Yahoo's history gives less, the run says so and stops
    (Refused): it is not moved to later dates."""
    window = window_of(exam_of(doc))
    if not years_gone_by(window):
        return
    need, problems = int(config.LENS_TRIAL_MIN_SESSIONS), []
    for mk, days in got["sessions"].items():
        before = int((days < _day(window["from"])).sum())
        if before < need:
            first = _date(days[0]) if len(days) else "nowhere"
            problems.append(f"{mk}: the list has only {before} sessions of prices before the first buy day "
                            f"{window['from']} (they start {first}) and the exam needs {need}: the history does "
                            "not reach back far enough. The exam is not moved to later dates")
        if not len(days) or _date(days[-1])[:7] != window["to"][:7]:
            problems.append(f"{mk}: the prices end {_date(days[-1]) if len(days) else 'nowhere'}, before the "
                            f"month the exam's years end in ({window['to']})")
        fund = got["funds"].get(mk)
        if fund is not None and int((fund.day < _day(window["from"])).sum()) < need:
            problems.append(f"{mk}: the index fund {fund.ticker} has fewer than {need} daily prices before "
                            f"{window['from']}")
    if problems:
        raise Refused(problems)


def names_by_year(bars: list) -> dict[str, int]:
    """{calendar year: how many names had at least one bar in it}."""
    seen: Counter = Counter()
    for b in bars:
        seen.update(np.unique(b.day.astype("datetime64[D]").astype("datetime64[Y]")).astype(str).tolist())
    return dict(sorted(seen.items()))


def thin_markets(head: dict) -> list[dict]:
    """The markets a piece got too few prices for."""
    floor = float(config.LENS_TRIAL_PIECE_MIN_PRICED)
    return [{"piece": head["piece"], "market": mk, "priced": m["priced"], "asked": len(m["asked"]),
             "floor": floor}
            for mk, m in head["markets"].items() if m["priced"] < floor * len(m["asked"])]


def bars_end(shares: dict[str, list], heads: dict) -> dict[str, dict[str, list[int]]]:
    """{market: {newest bar's date: [the pieces that end there]}}. One date a
    market is a run whose pieces were priced on the same day."""
    out: dict = {}
    for mk, bars in shares.items():
        last = {b.ticker: int(b.day[-1]) for b in bars}
        for p, h in sorted(heads.items()):
            ends = [last[t] for t in h["markets"][mk]["asked"] if t in last]
            if ends:
                out.setdefault(mk, {}).setdefault(_date(max(ends)), []).append(p)
    return {mk: dict(sorted(ends.items())) for mk, ends in out.items()}


# ── marking the whole list ───────────────────────────────────────────────────

def _buyable_of(mk: str, exam: str = "four") -> dict:
    """Which shares could be bought at a close: by the bot's own floors, and for
    Ignition's printed row by Ignition's own (no price floor, a lower turnover). The
    small-shares exam has its own rows, and the rules say which shares each may buy."""
    if exam != "four":
        return _rules().can_buy_of(mk, exam)
    can = _rules().buyable
    return {"judged": can,
            "own_floors": functools.partial(can, floors=(0.0, float(config.IGNITION_MIN_BASE_TURNOVER[mk])))}


def halves(m, trades: list[dict], kind: str) -> list[dict]:
    """The plain rule's trades for the lower bar: the very trades of the whole band,
    each put in the half of the band its share was in at the close it was picked on.
    Every other exam keeps them as they are."""
    if kind != "bands":
        return trades
    low, place = m.could_buy["low"], {t: j for j, t in enumerate(m.tickers)}
    at = np.searchsorted(m.sessions, [t["sig"] for t in trades])
    return [{**t, "row": "low" if low[d, place[t["sym"]]] else "high"} for t, d in zip(trades, at.tolist())]


def _exam(got: dict, exam: str = "four"):
    """The pooled shares and trades, the plain rule's trades added, ready to mark."""
    _must_be_in_force(exam)
    score, markets = _score(), {}
    try:
        for mk, shares in got["shares"].items():
            markets[mk] = score.build(mk, shares, got["funds"][mk], got["sessions"][mk], _buyable_of(mk, exam))
        trades = [t for found in got["trades"].values() for t in found]
        kind = kind_of(exam)
        if kind != "halt":                     # back from the halt sits alone
            trades += [t for m in markets.values() for t in halves(m, score.strongest_trades(m), kind)]
        if exam == "four":
            return score.prepare(markets, trades)
        groups, n_judged = groups_of(exam)
        return score.prepare(markets, trades, groups=groups, n_judged=n_judged)
    except ValueError as e:                    # a trade that does not fit the bars it came from
        raise Refused([f"the marking stopped: {_plain_text(e)}"]) from e


_HELD: list = []        # what a worker process is given once, not again with every run


def _hold(*what) -> None:
    _HELD[:] = what


def _hold_in_force(exam: str, *what) -> None:
    """``_hold`` for a worker of a small-shares exam: its years are put in force first."""
    put_in_force(exam)
    _hold(*what)


def _blind_job(k: int) -> dict:
    run, exam = _HELD
    return run(exam, k)


def blind_runs(exam, workers: int, word: str = "four") -> dict:
    """The contestants that pick names blindly: how many passed, where, how far
    their leads lean, and whether that leaves the marking fit to be believed.
    ``word`` = which exam, so that a worker process has its years in force.

    ``where`` = [who, place, how often], and a fourth word, the row, for a contestant
    judged in more than one (the halves of the lower bar)."""
    score = _score()
    started = (_hold, (score.blind_run, exam)) if word == "four" else (_hold_in_force, (word, score.blind_run, exam))
    runs = list(_each(_blind_job, range(int(config.LENS_TRIAL_BLIND_RUNS)), workers, *started))
    _hold()
    where = Counter(tuple(p) for r in runs for p in r["passes"])
    return {**score.blind_verdict(runs),
            "where": [[who, place, n, *row] for (who, place, *row), n in sorted(where.items())],
            "each": [{"k": r["k"], "bar": r["bar"], "passes": r["passes"]} for r in runs]}


def run_block(doc: dict, got: dict) -> dict:
    """The report's own record of what was run and how it was put together."""
    heads, markets = got["heads"], {}
    for mk, listed in doc["markets"].items():
        bars, fund, days = got["shares"][mk], got["funds"][mk], got["sessions"][mk]
        counted = days[days >= _day(config.LENS_TRIAL_FROM)]
        markets[mk] = {"asked": len(listed["names"]), "priced": len(bars),
                       "products_out": listed["products_out"], "sessions": len(days),
                       "first": _date(min(b.day[0] for b in bars)), "last": _date(max(b.day[-1] for b in bars)),
                       "fund": fund.ticker, "fund_first": _date(fund.day[0]), "fund_last": _date(fund.day[-1]),
                       "fund_gaps": int(np.setdiff1d(counted, fund.day).size),
                       "off_calendar": len(got["off_calendar"][mk]),
                       "calendar_days_apart": got["calendar_days_apart"][mk]}
        if mk in got.get("found_again", {}):   # only said when it happened: the report of a run without it is unchanged
            markets[mk]["found_again"] = got["found_again"][mk]["pieces"]
        later = sum(int(h["markets"].get(mk, {}).get("cut_after", 0)) for h in heads.values())
        if later:                              # likewise: only a download that reaches past the exam's years
            markets[mk]["cut_after"] = later
    return {"period": doc["period"], "pieces": int(doc["pieces"]), "list": doc["digest"],
            "listed_at": doc["made_at"], "commit": doc["commit"], "settings": doc["settings"],
            "minutes": round(sum(h["minutes"] for h in heads.values()), 1),
            "longest": max(h["minutes"] for h in heads.values()), "markets": markets,
            "thin": [t for p in sorted(heads) for t in thin_markets(heads[p])],
            "bars_end": bars_end(got["shares"], heads)}


REMARKED = ("small", "early")   # the exams whose saved pieces can be marked again, and that print the charged step


def pooled_report(doc: dict, folder, workers: int = 1, again: bool = False) -> dict:
    """The whole test: the pooled pieces, the blind runs, then the answers. ``again`` = the
    saved pieces of an earlier run of the exams small or early are marked again by this
    code, with no new download (``remark``); the report says so."""
    which = exam_of(doc)
    if again and which not in REMARKED:
        raise Refused([f"only the saved pieces of the exams {' and '.join(REMARKED)} are marked again, and this list "
                       f"was made for the exam {which!r}"])
    _must_be_in_force(which)
    got = pool(doc, folder, workers, again)
    reaches_back(doc, got)
    run = run_block(doc, got)
    if again:
        run["marked_again"] = {"commit": rp.code_commit(), "settings": settings()["digest"]}
    for t in run["thin"]:
        print(f"::warning::four-way test: {rp.thin_line(t)}", flush=True)
    run["exam"] = which
    kind = kind_of(which)
    if which not in ("four", "small"):         # the morning's two reports stay as they were, line for line
        run["window"] = dict(window_of(which))
        run["names_by_year"] = {mk: names_by_year(bars) for mk, bars in got["shares"].items()}
        for mk, by in run["names_by_year"].items():
            print(f"{mk}: names with a bar in each calendar year: " + ", ".join(f"{y} {n:,}" for y, n in by.items()),
                  flush=True)
    if "by_year" in got:
        run["signals_by_year"] = got["by_year"]
    exam = _exam(got, which)
    # Said before any answer is worked out, so that nobody can read an answer
    # first and then decide what to think of the marking.
    blind = blind_runs(exam, workers) if which == "four" else blind_runs(exam, workers, which)
    print(f"\n{blind_line(blind)}\n", flush=True)
    answer = _score().mark(exam)
    if len(doc["markets"]) == 1:
        # One market: "both" says the same as the market does, line for line (and the
        # same line twice moves no bar). It is printed once.
        one = lambda rows: [r for r in rows if (r["place"] if isinstance(r, dict) else r[1]) != "both"]
        answer["cells"], answer["printed"] = one(answer["cells"]), one(answer["printed"])
        blind["where"], blind["leans"] = one(blind["where"]), one(blind["leans"])
    if kind == "small":
        run["price_step"] = price_step(got)
    elif kind == "bands":
        run["price_steps"] = {row: price_step(got, ("specs", row)) for row in ("low", "high")}
    elif kind == "halt":
        run["price_step"] = price_step(got, ("halt", "judged"))
    if not blind["ok"]:
        print("::warning::four-way test: NO ANSWER, the marking itself failed its own check", flush=True)
        for c in answer["cells"]:
            c["verdict"] = NO_ANSWER
    rep = {"kind": REPORT_KIND, "schema": SCHEMA, "made_at": utc_now_iso(), "run": run, "blind": blind,
           "answer": answer, "refused": got["counts"], "failed": got["failed"],
           "off_calendar": got["off_calendar"], "trades": _score().per_trade(exam)}
    if "found_again" in got:
        # the trades that stand in place of those pieces' own, whole, so that a second copy
        # of the exam can lay every buy and every sale beside its own
        rep["found_again"] = got["found_again"]
        was = first_way(got, which)
        if len(doc["markets"]) == 1:
            was["cells"] = [c for c in was["cells"] if c["place"] != "both"]
        if not blind["ok"]:
            for c in was["cells"]:
                c["verdict"] = NO_ANSWER
        rep["first_way"] = was
    if which in REMARKED:
        # 28 Dec 2026, evening: Specs' judged row again with one price step charged. One more section and one
        # more key; nothing above reads it and nothing in it can pass.
        try:
            rep["step"] = _score().step_charged(exam, STEP_LINE, {mk: config.LENS_TRIAL_SMALL_TICKS for mk in doc["markets"]})
        except ValueError as e:
            raise Refused([f"the price step could not be charged: {_plain_text(e)}"]) from e
    return rep


STEP_LINE = ("specs", "judged")     # the one line the price step is charged on


def first_way(got: dict, exam: str) -> dict:
    """The same run marked the way it was put together before the correction of 28 Dec
    2026 (``found_again``): each piece's trades as that piece's own calendar gave them,
    less those the pool dropped. Only where the correction changed something, so that
    both answers are printed (the law: "If a test itself turns out wrong it is fixed
    and run again, and both answers are printed"). The corrected answer is the one that
    stands; this one has its own bar, as that run had, and no blind runs of its own."""
    old = _exam({**got, "trades": {mk: got["first_way"].get(mk, found) for mk, found in got["trades"].items()}}, exam)
    was = _score().mark(old)
    return {"bar": was["bar"], "pieces": {mk: g["pieces"] for mk, g in got["found_again"].items()},
            "trades_found": {mk: len(found) for mk, found in got["first_way"].items()},
            "cells": [{**{k: c[k] for k in ("who", "row", "place", "trades", "months_held", "bar", "verdict", "checks")},
                       "lead": {k: c["lead"][k] for k in ("per_trade", "error", "t")},
                       "scaled": {"t": c["scaled"]["t"]}} for c in was["cells"]]}


def price_step(got: dict, line: tuple = ("specs", "judged")) -> dict:
    """The size of one price step at the buys of one line (Specs' judged row unless
    another is named), as a share of the price paid (the ASSUMED schedule in config):
    printed here, and charged nowhere but in ``lens_trial_score.step_charged``."""
    steps = []
    for mk, trades in got["trades"].items():
        table = config.LENS_TRIAL_SMALL_TICKS if mk == "asx" else ()
        for t in trades:
            if (t["who"], t["row"]) == line:
                step = next((tick for below, tick in table if below is None or t["px"] < below), None)
                if step:
                    steps.append(step / t["px"])
    if not steps:
        return {"buys": 0}
    q = np.quantile(steps, [0.25, 0.5, 0.75])
    return {"buys": len(steps), "quarter": float(q[0]), "half": float(q[1]), "three_quarters": float(q[2])}


# ── the report ───────────────────────────────────────────────────────────────

NO_ANSWER = "NO ANSWER"
_NOTHING_CHARGES = "Nothing in this report charges for it."
_WHO = {"phasemap": "PhaseMap", "momentum": "Momentum", "ignition": "Ignition", "strongest": "Plain rule",
        "specs": "Specs", "halt": "Back from the halt"}
_ROW = {"watch": "PhaseMap, Watch cards", "rule_b": "Momentum, rule B", "own_floors": "Ignition, its own floors",
        "grade_b": "Specs, B cards", "any_turnover": "Specs, any turnover"}
_WHERE = {"both": "both", "asx": "ASX", "nasdaq": "NASDAQ"}
_CHECK = {"beats_luck": "1", "both_halves": "2", "beats_the_fund": "3", "same_past_year": "4",
          "same_jumpiness": "5", "no_wrong_prices": "6"}
_LISTED = 60            # wrong prices printed before the rest is left to the report file


def _table(head: list[str], rows: list[list]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|---" * len(head) + "|",
            *("| " + " | ".join(map(str, r)) + " |" for r in rows), ""]


def _num(x, places: int = 2, sign: bool = True) -> str:
    """A figure, or a dash where there is none. Never "-0.00"."""
    if x is None or x != x:
        return "-"
    text = f"{x:{'+' if sign else ''},.{places}f}"
    return text.lstrip("+-") if not float(text.replace(",", "")) else text


def _pct(x, places: int = 2, sign: bool = True) -> str:
    return _num(None if x is None else 100 * x, places, sign)


def _pct_fine(x, places: int = 2) -> str:
    """``_pct`` with its sign, and with as many more places as a figure that is not zero needs to show it (six at
    most): a lead of -0.0001% is printed as that, not as a bare "0.00" above a sentence that says "under zero"."""
    text = _pct(x, places)
    while x is not None and x == x and x != 0 and not float(text.replace(",", "")) and places < 6:
        places += 1
        text = _pct(x, places)
    return text


def _thousands(x) -> str:
    """A sum of gains (1 = the money put in one trade) in thousands of dollars."""
    return _num(None if x is None else x * float(config.VIVEK_BOT_POSITION_NOTIONAL) / 1000, 1)


def _lines() -> dict:
    """The names of the lines only the later exams of 28 December have: (who, row) -> what the report calls it."""
    (least, most), split = config.LENS_TRIAL_SMALL_DOLLARS, config.LENS_TRIAL_SMALL_SPLIT
    low, high = f"A${least:,.0f} to under A${split:,.0f}", f"A${split:,.0f} to under A${most:,.0f}"
    return {("specs", "low"): f"Specs, {low}", ("specs", "high"): f"Specs, {high}",
            ("strongest", "low"): f"Plain rule, {low}", ("strongest", "high"): f"Plain rule, {high}",
            ("specs", "over_split"): f"Specs, A${split:,.0f} a day or more",
            ("specs", "outside"): "Specs, outside the band",
            ("halt", "down"): "Halt, back down or flat", ("halt", "one_session"): "One session without a trade, back up",
            ("halt", "any_turnover"): f"Back from the halt, A${least:,.0f} a day or more",
            ("halt", "no_specs"): "Back from the halt, without the Specs days"}


def _name(c: dict) -> str:
    return _lines().get((c["who"], c["row"])) or _ROW.get(c["row"]) or _WHO[c["who"]]


def _dates(run: dict) -> tuple[str, str]:
    """(the first day a buy counts, the first day of the late years) of the exam a report is of."""
    window = run.get("window")
    return (window["from"], window["late_from"]) if window else (config.LENS_TRIAL_FROM, config.LENS_TRIAL_LATE_FROM)


def _counted(by: dict) -> str:
    """{name: how often} on one line, from A to Z."""
    return "; ".join(f"{k} ({n:,})" for k, n in sorted(by.items()))


def _failed_checks(c: dict) -> str:
    """The checks it failed, by number. The 6th asks the other five again, so it is named only where they all held."""
    failed = [_CHECK[k] for k, ok in c["checks"].items() if not ok]
    return ", ".join(failed if failed == ["6"] else [k for k in failed if k != "6"]) or "none"


def blind_line(blind: dict) -> str:
    """How the blind runs did, in one sentence."""
    head = (f"Blind runs: {blind['passed']} of {blind['runs']} passed somewhere; "
            f"up to {blind['most']} of {blind['asked']} is what luck does.")
    return head + (" The marking passed its own check." if blind["ok"] else " THE MARKING FAILED ITS OWN CHECK.")


def _opening(rep: dict) -> list[str]:
    """What a reader has to know before any figure."""
    run, blind, out = rep["run"], rep["blind"], []
    again = run.get("marked_again")
    if again:
        out.append(f"- **MARKED AGAIN**: no price was downloaded for this report. The saved pieces of an earlier run "
                   f"(made by commit {run['commit']} with settings {run['settings']['digest']}) are marked again here by "
                   f"this code (commit {again['commit'] or 'unknown'}, settings {again['settings']}). Every figure but "
                   "those under *With one price step charged* should be that run's own: lay them beside its log.")
    if not blind["ok"]:
        out.append(f"**{NO_ANSWER}.** {blind['passed']} of {blind['runs']} blind runs passed somewhere, and the most "
                   f"allowed is {blind['most']} of {blind['asked']}. Names picked blindly have no edge, so the marking "
                   "itself is wrong somewhere. No verdict below counts; the figures are printed only to help find the "
                   "fault.")
    out += [f"- **LOW PRICES**: {rp.thin_line(t)}. The names it missed are in no figure below: re-run that piece's "
            "job on the run's page (the pool follows by itself) before reading a verdict." for t in run["thin"]]
    out += [f"- **PRICED ON DIFFERENT DAYS**: {_WHERE[mk]} bars end on " + ", ".join(
                f"{day} in piece{'s' if len(ps) > 1 else ''} {', '.join(map(str, ps))}" for day, ps in ends.items())
            + ". The later ones carry extra days, so the last trades of the run are not all marked on the same day."
            for mk, ends in run["bars_end"].items() if len(ends) > 1]
    return [*out, ""] if out else []


def _printed_row(rep: dict, who: str, row: str) -> dict | None:
    """One of the rows that are only printed, or None when the report has none of that name."""
    return next((c for c in rep["answer"]["printed"] if (c["who"], c["row"]) == (who, row)), None)


def halt_reading(rep: dict) -> dict:
    """The two reading rules of the halt that a figure of the report settles, worked out:

    ``story_wrong``     the returns that closed down or flat lead, a trade, by as much as the judged ones or by
                        more ("the story is wrong ..., and that is said even on a pass"). None when either side
                        has no trade to read.
    ``not_apart``       the judged line passed, and without the days the Specs page also showed the share its
                        errors are under the bar, or nothing is left ("A pass that falls under the bar without
                        the Specs days is \"not apart from Specs\"").

    The law gives no margin for "as much", so the plain reading stands: at or above."""
    judged = next(c for c in rep["answer"]["cells"] if (c["who"], c["row"]) == ("halt", "judged"))
    down, rest = _printed_row(rep, "halt", "down"), _printed_row(rep, "halt", "no_specs")
    lead = lambda c: None if c is None else c["lead"]["per_trade"]
    errors = None if rest is None else rest["lead"]["t"]
    return {"judged": lead(judged), "down": lead(down), "down_trades": 0 if down is None else down["trades"],
            "story_wrong": None if lead(judged) is None or lead(down) is None else bool(lead(down) >= lead(judged)),
            "rest_errors": errors, "rest_trades": 0 if rest is None else rest["trades"], "bar": judged["bar"],
            "passed": judged["verdict"] == "PASS",
            "not_apart": judged["verdict"] == "PASS" and (errors is None or errors < judged["bar"])}


def _exam_word(rep: dict) -> str:
    return rep["run"].get("exam") or "four"


def _said(rep: dict) -> str:
    """The whole answer in one sentence. For the later exams of 28 December a pass is said
    with what the rules written first make of it: never a bare "Passed"."""
    if not rep["blind"]["ok"]:
        return f"{NO_ANSWER}: the blind runs say the marking is wrong."
    where = {**_WHERE, "both": "both markets together"}
    passed = [f"{_name(c)} ({where[c['place']]})" for c in rep["answer"]["cells"] if c["verdict"] == "PASS"]
    exam = _exam_word(rep)
    kind = "four" if exam in ("four", "small") else kind_of(exam)
    if kind == "halt":
        r = halt_reading(rep)
        wrong = " The returns that closed down or flat lead by as much: the story is wrong." if r["story_wrong"] else ""
        if not passed:
            return f"Nobody passed anywhere: the idea is dropped.{wrong}"
        apart = ", but not apart from Specs" if r["not_apart"] else ""
        return (f"Passed: {', '.join(passed)}{apart}.{wrong} A pass here is not an edge: a second copy and the years "
                "before 2019 come first.")
    if not passed:
        return "Nobody passed anywhere."
    if kind == "bands" and years_gone_by(rep["run"]["window"]):
        return (f"Passed: {', '.join(passed)}. These are the years before 2019, a half's second exam; a second copy is "
                "still owed before it counts.")
    if kind == "bands":
        return (f"Passed: {', '.join(passed)}. This is not a new exam and a pass in it is not new evidence: it says "
                "where the lead sits.")
    if kind == "small":                        # the morning's three on the years before 2019
        return (f"Passed: {', '.join(passed)}. A pass here means it agrees with this morning; a second copy goes "
                "through this run's prices before the answer counts.")
    return f"Passed: {', '.join(passed)}."


def _what_a_pass_earns(rep: dict) -> str:
    """The first screen's line on PASS. The exam of 23 December and this morning's keep their own words; each
    later exam of 28 December has what its own rules, written first, say a pass earns."""
    exam = _exam_word(rep)
    met = "- PASS: it met all of the conditions that were written down before the run. "
    if exam in ("four", "small"):
        return met + "That is not a go for real money: it earns a place on paper, and that is a ruling still to be made."
    gone_by = years_gone_by(rep["run"]["window"])
    kind = kind_of(exam)
    if kind == "small":
        return (met + "Here that means it agrees with this morning's pass, and no more: a second copy goes through this "
                "run's prices as well, before its answer counts. It is not a go for real money, and a place on paper is a "
                "ruling still to be made.")
    if kind == "bands" and gone_by:
        return (met + "These are the years before 2019: the second exam of a half that passed on 2019 to 2026, run once. "
                "A pass here counts only for such a half, and a second copy is still owed. It earns no place on paper "
                "and is not a go for real money.")
    if kind == "bands":
        return (met + "This is not a new exam and a pass in it is not new evidence: these are this morning's trades "
                "sorted into two piles. A pass says where the lead sits; the half has the years before 2019 as its second "
                "exam, run once, and a second copy. It earns no place on paper and is not a go for real money.")
    owed = ("this run is the years before 2019, and the second copy over the same prices is still owed" if gone_by else
            "a second copy over the same prices, and the years before 2019, each run once")
    return (met + f"That earns what Specs' pass earned and no more: {owed}. Until both agree it is not shown or worded "
            "as an edge and nothing in the bot moves. It earns no place on paper and is not a go for real money.")


def rules_applied(rep: dict) -> list[str]:
    """What the rules written first make of this run's figures, in sentences: the ones a figure of the report
    settles (``_reading_rules`` prints them all as they were written). Nothing for the two exams that have none,
    and nothing when the blind runs say the marking is wrong (no verdict counts then)."""
    exam = _exam_word(rep)
    if exam in ("four", "small") or not rep["blind"]["ok"]:
        return []
    kind, cells = kind_of(exam), rep["answer"]["cells"]
    passed = [c for c in cells if c["verdict"] == "PASS"]
    if kind == "small":
        out = []
        for c in cells:
            if c["who"] == "ignition":
                out.append(f"{_name(c)}: {c['verdict']}. It is judged again only because it sits in the same run.")
            elif c["verdict"] == "PASS":
                out.append(f"{_name(c)} AGREES: it passed all six conditions here too.")
            else:
                out.append(f"{_name(c)} is TURNED DOWN ({c['verdict']}): its pass of this morning then stands as luck or "
                           "as something that came and went, it is never shown or worded as an edge, and it is looked at "
                           "no more.")
        return out
    if kind == "bands" and years_gone_by(rep["run"]["window"]):
        return [f"{_name(c)} passed all six conditions on the years before 2019. If it passed on 2019 to 2026 too, this "
                "was its second exam, and a second copy is still owed." for c in passed] + [
                "A half that passed on 2019 to 2026 and reads NOT SHOWN or TOO FEW here has not passed its second exam."]
    if kind == "bands":
        if not passed:
            return ["No half passed. For a half, NOT SHOWN means only that it fell under the bar with about half the "
                    "trades: the lead in it can be as real as it was. Nothing here is new evidence either way."]
        low = [c for c in passed if c["row"] == "low"]
        out = [f"{_name(c)} passed all six conditions. That is not new evidence: it says where the lead sits."
               for c in passed]
        if low:
            out.append("A lead in the smallest half sits where one price step and a thin open cost most.")
        if len(low) < len(passed):
            out.append("A lead in the larger half is nearer to something that could be bought.")
        return out
    r = halt_reading(rep)
    out = []
    if r["story_wrong"] is None:
        out.append("The control could not be read: " + ("the judged line made no trade." if r["judged"] is None else
                                                         "no return that closed down or flat was found."))
    else:
        side = (f"The returns that closed down or flat led by {_pct(r['down'])}% a trade ({r['down_trades']:,} trades), "
                f"the judged ones by {_pct(r['judged'])}%.")
        out.append(side + (" That is as much or more, so THE STORY IS WRONG: it would be \"shares bounce after a halt\", "
                           "not \"good news is slow\". That is said even on a pass." if r["story_wrong"] else
                           " That is less, so this rule does not call the story wrong."))
    if r["passed"]:
        rest = ("no trade is left" if r["rest_errors"] is None else
                f"its {r['rest_trades']:,} trades lead by {_num(r['rest_errors'])} errors against a bar of "
                f"{_num(r['bar'], sign=False)}")
        out.append(f"Without the days the Specs page also showed the share, {rest}: "
                   + ("the pass is NOT APART FROM SPECS." if r["not_apart"] else "the pass stands apart from Specs."))
    else:
        out.append("It did not pass, so the idea is dropped. No second try with another number.")
    return out


def _in_short(rep: dict) -> list[str]:
    """The first screen: the answer, what its words mean, and a line a contestant."""
    by: dict = {}
    for c in rep["answer"]["cells"]:
        lead = c["lead"]["per_trade"]
        by.setdefault(_name(c), []).append(c["verdict"] + ("" if lead is None else f" ({_pct(lead)}%)"))
    applied = rules_applied(rep)
    if applied:
        applied = ["What the rules written before the run make of these figures (the rules themselves are printed "
                   "further down, as they were written):", "", *(f"- {line}" for line in applied), ""]
    both = []
    if rep.get("first_way"):
        differ = _ways_differ(rep)
        both = ["- Put together the way the first run of 28 Dec 2026 was, before a correction to the calendar, "
                + (f"THE VERDICT DIFFERS for {', '.join(differ)}" if differ else "every verdict is the same")
                + ": both answers are under *The same run, put together the first way*."]
    return ["## In short", "", f"**{_said(rep)}**", "",
            f"- {blind_line(rep['blind'])}",
            _what_a_pass_earns(rep),
            "- NOT SHOWN: it failed at least one of them. That does not prove that it is worth nothing.",
            "- TOO FEW: it held shares in too few months to be judged.", *both, "", *applied,
            "How to read it: the verdict, and in brackets how much more a trade made than similar shares bought the same "
            "day, of the money put in and before fees. *Both* is the two markets together.", "",
            *_table(["who", *dict.fromkeys(_WHERE[c["place"]] for c in rep["answer"]["cells"])],
                    [[who, *cells] for who, cells in by.items()])]


def _step_line(whose: str, step: dict) -> list[str]:
    """One price step at some buys, in a sentence; nothing when there were none."""
    if not step.get("buys"):
        return []
    return [f"One price step at {whose} {step['buys']:,} judged buys was {100 * step['half']:.1f}% of the price paid for "
            f"the middle one ({100 * step['quarter']:.1f}% to {100 * step['three_quarters']:.1f}% for the middle half). "
            "Nothing in this report charges for it.", ""]


def _title(run: dict) -> str:
    """The report's first line: which exam, and for the later ones of 28 December which years."""
    exam = run.get("exam") or "four"
    if exam in ("four", "small"):
        return "# The small end of the ASX" if exam == "small" else "# The four-way test"
    window, split = run["window"], config.LENS_TRIAL_SMALL_SPLIT
    what = {"small": "The small end of the ASX", "bands": f"The small end of the ASX, cut in two at A${split:,.0f} a day",
            "halt": "Back from the halt, small ASX shares"}[kind_of(exam)]
    years = f"buys {window['from']} to {window['to']}" if window["to"] else f"buys from {window['from']}"
    return f"# {what}, {years}"


def _which_exam(run: dict) -> list[str]:
    """The later exams of 28 December in plain words: who sits it, in which band or bands, over which years."""
    exam, window, c = run["exam"], run["window"], config
    kind, (least, most), split, over = kind_of(exam), c.LENS_TRIAL_SMALL_DOLLARS, c.LENS_TRIAL_SMALL_SPLIT, c.LENS_TRIAL_DOLLAR_SESSIONS
    band = f"A${least:,.0f} to under A${most:,.0f}"
    who = {
        "small": f"Specs' A+ and A cards, Ignition's triggers and the plain rule, on the ASX alone, and only among shares "
                 f"that traded {band} a day on average over the {over} sessions before. The similar shares come from the "
                 "same shares.",
        "bands": f"Specs' A+ and A cards and the plain rule, on the ASX alone, each judged twice: among shares that "
                 f"traded A${least:,.0f} to under A${split:,.0f} a day on average over the {over} sessions before, and "
                 f"among shares that traded A${split:,.0f} to under A${most:,.0f}. That is four judged lines, and the bar "
                 f"is drawn over the four. The trades are the ones the whole band ({band}) gives, each put in the half its "
                 "share was in at the close of its signal, and the similar shares of a trade come from its own half. No "
                 f"Ignition. Printed beside them, never judged: Specs on every share trading A${split:,.0f} a day or more.",
        "halt": f"One contestant, on the ASX alone, among shares that traded {band} a day on average over their last "
                f"{over} bars. A share that goes {c.LENS_TRIAL_SMALL_HALT_MIN} to {c.LENS_TRIAL_SMALL_HALT_MAX} market "
                "sessions in a row without a trade (no bar, or a bar with no volume, and every bar inside flat), after "
                f"trading on each of the {c.LENS_TRIAL_SMALL_HALT_CLEAN} sessions before, and on the first session it "
                f"trades again closes above its last close before the halt (by no more than {c.LENS_TRIAL_DAY_LIMIT:g} "
                "times) is bought at the next session's open. No stop and no target: it is sold at the first open it "
                f"trades after {c.INSIDER_TRIAL_HOLD} of its daily prices held, the buy day being the first. Printed "
                "beside it, never judged: the returns that closed down or flat (the control), gaps of one session that "
                f"closed up, the same rule on every share trading A${least:,.0f} a day or more, and the judged trades "
                "without the days the Specs page also showed the share as an A+ or an A.",
    }[kind]
    late = int(window["late_from"][:4])
    years = f"early years up to the end of {late - 1}, late years from {late}"
    when = f"Buys from {window['from']}; {years}."
    if window["to"]:
        front = f", and every price before {window['bars_from']} too" if window["bars_from"] else ""
        when = (f"Buys from {window['from']} to {window['to']}; {years}. Every price after {window['to']} was cut off "
                f"before anything was looked for{front}: a trade still open at the end counts at its last price, and "
                "nothing can see past it.")
    out = [f"**{_title(run)[2:]} (28 Dec 2026; the kick word was {exam}).** Not the four contestants described below. "
           f"{who} {when} The marking is the one described below.", ""]
    if kind == "bands":
        for row, step in (run.get("price_steps") or {}).items():
            out += _step_line(f"the {_lines()['specs', row]} line's", step)
    else:
        out += _step_line("the rule's" if kind == "halt" else "Specs'", run.get("price_step") or {})
    for mk, by in (run.get("names_by_year") or {}).items():
        out += [f"{_WHERE[mk]} names with at least one daily price in each calendar year: "
                + ", ".join(f"{year} {n:,}" for year, n in by.items()) + ".", ""]
    return out


def _years_months() -> int:
    """How many months the morning's own years hold (2019 to 2026: 96)."""
    late = config.LENS_TRIAL_SMALL_WINDOWS["late"]
    first, last = (np.datetime64(late[k], "M").astype(np.int64) for k in ("from", "to"))
    return int(last - first + 1)


def _what_was_run(rep: dict) -> list[str]:
    run, rules = rep["run"], rep["run"]["settings"]["rulesets"]
    first_buy, late = _dates(run)[0], _dates(run)[1][:4]
    small = _which_exam(run) if run.get("window") else []
    if run.get("exam") == "small":
        least, most = config.LENS_TRIAL_SMALL_DOLLARS
        small = [f"**The small end of the ASX (28 Dec 2026).** Not the four contestants described below: Specs' A+ "
                 f"and A cards, Ignition's triggers and the plain rule, on the ASX alone, and only among shares that "
                 f"traded A${least:,.0f} to under A${most:,.0f} a day on average over the 20 sessions before. The "
                 "similar shares come from the same shares. The marking is the one described below.", ""]
        step = run.get("price_step") or {}
        if step.get("buys"):
            small += [f"One price step at Specs' {step['buys']:,} judged buys was {100 * step['half']:.1f}% of the price "
                      f"paid for the middle one ({100 * step['quarter']:.1f}% to {100 * step['three_quarters']:.1f}% for "
                      "the middle half). Nothing in this report charges for it.", ""]
    out = ["## What was run", "", *small,
           "Three screens and one plain rule, longs only, every buy $"
           f"{float(config.VIVEK_BOT_POSITION_NOTIONAL):,.0f}. The plain rule holds the {config.LENS_TRIAL_STRONGEST_N} "
           "strongest shares of the past year on each market. Each is set against two opponents: a similar share (the "
           f"average of the {config.LENS_TRIAL_ALIKE_N} shares most like it) bought and sold on the same days, and an "
           "index fund held on the same days. What counts as a pass was written down before any price was run "
           "(docs/DECISIONS_2026-10-14.md). Report only: no trade rule moves.", ""]
    for mk, m in run["markets"].items():
        out.append(f"- {_WHERE[mk]}: prices for {m['priced']:,} of {m['asked']:,} names, bars from {m['first']} to "
                   f"{m['last']}; index fund {m['fund']}, {m['fund_first']} to {m['fund_last']}")
    out += [f"- buys from {first_buy}; early years up to the end of {int(late) - 1}, late years from {late}",
            f"- {run['pieces']} pieces from one list made {run['listed_at']} (the longest took {run['longest']} "
            f"minutes, all of them together {run['minutes']})",
            f"- commit {run['commit']}, settings {run['settings']['digest']}, list {run['list']}; the screens' own rules: "
            f"PhaseMap {rules['phasemap']}, Momentum {rules['momentum']}, Ignition {rules['ignition']}"]
    for mk, m in run["markets"].items():
        if m["fund_gaps"]:
            out.append(f"- {_WHERE[mk]}: the index fund has no price on {m['fund_gaps']} of the market's sessions since "
                       f"{first_buy}; its last close stands in for them")
        if m["off_calendar"]:
            out.append(f"- {_WHERE[mk]}: {m['off_calendar']} trades left out, not bought on the session right after "
                       "their signal by the calendar all the shares give together")
        if m.get("cut_after"):
            end = config.LENS_TRIAL_SMALL_WINDOWS["late"]["to"]
            out.append(f"- {_WHERE[mk]}: the exam's years end on {end} (2019 to 2026, {_years_months()} months). The "
                       f"download reached past them for {m['cut_after']:,} names, and every price after {end} was cut "
                       "off before anything was looked for: a trade still open then counts at its last price")
        if m["calendar_days_apart"] and m.get("found_again"):
            n = len(m["found_again"])
            out.append(f"- {_WHERE[mk]}: the pieces' own calendars and the one all the shares give together differ "
                       f"{m['calendar_days_apart']} times in all. A session is a day on which a quarter of the MARKET's "
                       f"shares trade, so the trades of piece{'s' if n > 1 else ''} {', '.join(map(str, m['found_again']))} "
                       "were found again on the calendar all the shares give together")
        elif m["calendar_days_apart"]:
            out.append(f"- {_WHERE[mk]}: the pieces' own calendars and the one all the shares give together differ "
                       f"{m['calendar_days_apart']} times in all, so a few trades round those days may be missing")
    return [*out, ""]


# Written and pushed before these exams were built or met a price, and printed as written: nothing in the
# report works them out. Each sentence stands word for word in docs/DECISIONS_2026-10-14.md, "the checks on
# the small-shares pass, a lower bar, and one left-field rule" (tests/test_small_trial_more.py).
READING_RULES = {
    "small": (
        "Specs agrees if it passes all six conditions here too. So does the plain rule. Either one that does not is "
        "turned down: its pass of this morning then stands as luck or as something that came and went, it is never "
        "shown or worded as an edge, and I stop looking at it. Ignition is judged again only because it sits in the "
        "same run.",
        "A second copy goes through this run's prices as well, before its answer counts.",
    ),
    "bands": (
        "This is not a new exam and a pass in it is not new evidence. These are this morning's trades sorted into two "
        "piles, on prices I have seen the answer to. What it can say is where the lead sits.",
        "Each half has about half the trades, so its error is about 1.4 times this morning's. A half can fall under the "
        "bar while the lead in it is as real as it was. \"NOT SHOWN\" for a half means only that.",
        "If the lead sits in the smallest half, that is the half where one price step and a thin open cost most. If it "
        "sits in the larger half, it is nearer to something that could be bought.",
        "The bar is drawn over the four lines (2.5 errors or more).",
        "A half that passes all six conditions has the years before 2019 as its second exam (same dates as check two), "
        "run once, and a second copy.",
    ),
    "halt": (
        "If the returns that closed down or flat lead by as much as the judged ones, the story is wrong (it would be "
        "\"shares bounce after a halt\", not \"good news is slow\"), and that is said even on a pass.",
        "A pass that falls under the bar without the Specs days is \"not apart from Specs\".",
        "If the early years show next to no signals, Yahoo was not filling halted days then and the answer covers only "
        "the years that have them.",
        "A pass earns what Specs' pass earned and no more: a second copy over the same prices, and the years before 2019 "
        "(same dates as check two), each run once. Until both agree it is not shown or worded as an edge and nothing in "
        "the bot moves.",
        "If it reads NOT SHOWN or TOO FEW, the idea is dropped. No second try with another number.",
    ),
}


def reading_rules(exam: str) -> tuple:
    """The sentences written first for an exam: the lower bar's and the halt's on either set of years, and what
    agreeing means for the morning's three on the years before 2019. None for the morning's own two exams."""
    if exam in ("four", "small"):
        return ()
    return READING_RULES[kind_of(exam)]


def _reading_rules(rep: dict) -> list[str]:
    rules = reading_rules(rep["run"].get("exam") or "four")
    if not rules:
        return []
    early = config.LENS_TRIAL_SMALL_WINDOWS["early"]
    return ["## How to read this one: the rules written first", "",
            "These sentences were written down and pushed before this exam was built or met a price "
            "(docs/DECISIONS_2026-10-14.md, 28 Dec 2026). They are printed as they were written. The verdicts in the "
            "tables below are the six conditions alone and do not apply them; what they make of this run, where a figure "
            "of the report settles it, is worked out under *In short*. *This morning* is the small-shares exam of 28 Dec "
            f"2026, and *check two* the same exam on buys from {early['from']} to {early['to']}.", "",
            *(f"- {line}" for line in rules), ""]


def _the_blind_runs(rep: dict) -> list[str]:
    b = rep["blind"]
    out = ["## Can the marking be trusted?", "",
           f"Before any answer was worked out, {b['runs']} contestants that pick names blindly went through the same "
           "marking: the four contestants' own days and holding times, every name drawn at random. They have no edge, so "
           "if many of them pass, the marking is wrong. They are marked on check 1 alone, the lead over similar shares: "
           "the other checks only make a pass harder, and a wrong marking could hide behind them.", "",
           f"- {blind_line(b)}"]
    line = lambda who, row: _name({"who": who, "row": row[0] if row else "judged"})
    if b["where"]:
        out.append("- they passed in: " + _counted({f"{line(who, row)} {_WHERE[place]}": n
                                                     for who, place, n, *row in b["where"]}))
    out.append(f"- all their leads together averaged {_num(b['errors_mean'])} errors with a spread of "
               f"{_num(b['errors_spread'], sign=False)}; fair marking gives about 0 and 1")
    rows = [[line(x["who"], [x["row"]] if "row" in x else []), _WHERE[x["place"]], _num(x["errors_mean"]),
             _num(x["errors_spread"], sign=False)] for x in b["leans"]]
    return [*out, "", "How to read it: the same by contestant. Each average should be near 0: luck alone moves it by "
            f"about {b['runs'] ** -0.5:.2f} either way. One several times further out would mean that the marking leans "
            "there.", "", *_table(["on the days of", "where", "average, in errors", "spread"], rows)]


def _the_answer(rep: dict) -> list[str]:
    a, size = rep["answer"], float(config.VIVEK_BOT_POSITION_NOTIONAL)
    rows = []
    for c in a["cells"]:
        lead, fund = c["lead"], c["fund"]
        rows.append([_name(c), _WHERE[c["place"]], f"{c['trades']:,}", c["months_held"], _pct(lead["per_trade"]),
                     _pct(lead["error"], sign=False), _num(lead["t"]), _num(c["bar"], sign=False),
                     _thousands(lead["early"]), _thousands(lead["late"]), _thousands(fund["early"]),
                     _thousands(fund["late"]),
                     _pct(c["year"]["per_trade"]) if "same_past_year" in c["checks"] else "not asked",
                     _num(c["scaled"]["t"]), c["verdict"], _failed_checks(c)])
    return ["## The answer", "", f"**{_said(rep)}**", "",
            "How to read it: *lead* is how much more a trade made than its similar shares, in % of the money put in (1% "
            f"of a ${size:,.0f} trade is ${size / 100:,.0f}). *Error* is how far luck alone usually moves that figure "
            "either way, and *errors* is the lead divided by it. *Early* and *late* are the whole lead of those years in "
            "thousands of dollars. *Both* is the two markets together, A$ and US$ added one for one.", "",
            "To PASS, all of these; anything else reads NOT SHOWN, and *failed* says which ones it missed:", "",
            f"1. *errors* is at or above *the bar*, which is {config.LENS_TRIAL_MIN_ERRORS:g}, or more when the months "
            "show that luck alone gets further",
            "2. *early* and *late* are both above zero",
            "3. both *fund* figures are above zero: the lead over the index fund, after the contestant's fees",
            "4. *check 4* is above zero: the lead over similar shares that had also risen or fallen about as much over the "
            "past year. The plain rule is not asked, because that rise is how it picks",
            "5. *check 5* is at or above the bar too: the errors of the lead when the similar shares have the same money at "
            "work, every morning as much as the trade is worth then, scaled so that they move as much in a day as the share "
            "bought. Otherwise a rule that keeps its winners, or buys jumpier shares, would lead in any market that rises",
            "6. all of that holds again, by the same bar, without the trades that held a wrong price (those figures are "
            "under *Wrong prices*). A 6 under *failed* means that this alone stopped a pass", "",
            f"**TOO FEW** means that it held something in fewer than {config.LENS_TRIAL_MIN_MONTHS} months (*months held*). "
            "That is too few to judge: it cannot pass, whatever its figures say, and it has no say in the bar.", "",
            *_table(["who", "where", "trades", "months held", "lead %", "error %", "errors", "the bar", "early $k",
                     "late $k", "fund early $k", "fund late $k", "check 4 %", "check 5 errors", "verdict", "failed"],
                    rows)]


def _ways_differ(rep: dict) -> list[str]:
    """The judged lines whose verdict is not the same put together the first way."""
    was = {(c["who"], c["row"], c["place"]): c["verdict"] for c in rep["first_way"]["cells"]}
    return [f"{_name(c)} ({_WHERE[c['place']]})" for c in rep["answer"]["cells"]
            if was.get((c["who"], c["row"], c["place"])) != c["verdict"]]


def _both_ways(rep: dict) -> list[str]:
    """Both answers, where the correction of 28 Dec 2026 changed which trades are marked."""
    was = rep.get("first_way")
    if not was:
        return []
    old = {(c["who"], c["row"], c["place"]): c for c in was["cells"]}
    rows = []
    for c in rep["answer"]["cells"]:
        o = old[c["who"], c["row"], c["place"]]
        rows.append([_name(c), _WHERE[c["place"]], f"{o['trades']:,}", f"{c['trades']:,}", _pct(o["lead"]["per_trade"]),
                     _pct(c["lead"]["per_trade"]), _num(o["lead"]["t"]), _num(c["lead"]["t"]), _num(o["bar"], sign=False),
                     _num(c["bar"], sign=False), _num(o["scaled"]["t"]), _num(c["scaled"]["t"]),
                     f"{o['verdict']} ({_failed_checks(o)})", f"{c['verdict']} ({_failed_checks(c)})"])
    pieces = "; ".join(f"{_WHERE[mk]} piece{'s' if len(ps) > 1 else ''} {', '.join(map(str, ps))}"
                       for mk, ps in was["pieces"].items())
    differ = _ways_differ(rep)
    return ["## The same run, put together the first way", "",
            "The first run of the small-shares exam (the morning of 28 Dec 2026) found each piece's trades on that "
            "piece's own calendar, and its pool then dropped the ones not bought on the market's next session. The pass "
            "mark knows one calendar, the market's, so the program was corrected that day (docs/DECISIONS_2026-10-14.md, "
            "*The words the earlier text left out*, A.3): a piece whose calendar is not the market's has its trades found "
            f"again on the market's. In this run that was {pieces}. The answer above is the corrected one, and it is the "
            "one that stands. So that both answers are printed, here is the same run marked the first way, with the bar "
            "that way gives. The blind runs were not run a second time for it.", "",
            ("**The verdict differs for " + ", ".join(differ) + ".**") if differ else
            "Every verdict is the same either way.", "",
            "How to read it: each pair is the first way, then the corrected way. In brackets after a verdict, the "
            "conditions it failed.", "",
            *_table(["who", "where", "trades, first", "trades", "lead %, first", "lead %", "errors, first", "errors",
                     "the bar, first", "the bar", "check 5 errors, first", "check 5 errors", "verdict, first", "verdict"],
                    rows)]


def _still_hiding(rep: dict) -> list[str]:
    rows = [[_name(c), _WHERE[c["place"]], *(_pct(c["scaled"][k]) for k in ("per_trade", "low", "high")),
             _pct(c.get("smallest_seen"), sign=False)] for c in rep["answer"]["cells"]]
    return ["## What could still be hiding", "",
            "How to read it: *lead %* is the one check 5 reads, the cleanest of them, for neither jumpier shares nor more "
            "money at work can make it. The true one is most likely somewhere between *from* and *to*. *Smallest seen*: if "
            "a contestant's true lead were that big, check 1 would see it 8 times in 10, and the other checks could still "
            "turn it down. A smaller lead can be real and still read NOT SHOWN. Where the verdict is TOO FEW, the months "
            "are too few to trust these figures either.", "",
            *_table(["who", "where", "lead %", "from %", "to %", "smallest seen %"], rows)]


def _cannot_tell(rep: dict) -> list[str]:
    fee = config.VIVEK_ASSUMED_BROKER_MIN_FEE
    return ["## What no figure here can tell", "",
            "- The list holds only companies that are still listed today. The ones that went under are missing, so "
            "everything here made more than it would have. A contestant and its similar shares are both flattered, though "
            "not always by the same amount (check 5 is there for that). The index fund is not flattered at all, so "
            "being ahead of it here is easier than in life.",
            "- A share's price moves in steps, and nothing here charges for them: one step on a 5 cent share is 2%. "
            "Whatever buys the cheapest shares looks better against the fund than it would be.",
            f"- The broker's minimum of A${fee['asx']:g} or US${fee['nasdaq']:g} a fill is assumed: no broker has been "
            "chosen.",
            "- Old prices are adjusted for later splits and dividends, so a price floor years ago is read off an adjusted "
            "price.",
            f"- A false price less than {config.LENS_TRIAL_DAY_LIMIT:g} times away from the close before is not seen.",
            "- A bad month that has not come yet cannot be seen either. A rule that earns a little most months and loses a "
            "lot once in some years looks good until then.", ""]


def _the_money(rep: dict) -> list[str]:
    rows = []
    for c in rep["answer"]["cells"]:
        m = c.get("money")
        if m:
            a_year = m["a_year_share"]
            rows.append([_name(c), _WHERE[c["place"]], _num(m["days_held"], 1, sign=False),
                         _num(m["at_once"], 1, sign=False), _num(m["dollars"], 0, sign=False),
                         *(_pct(a_year[k], 1) for k in ("own", "alike", "fund"))])
    return ["## The money", "",
            "How to read it: *sessions held* is an average trade's. *Open at once* counts the trades not yet sold in full, "
            "and *money in the market* is what was put into the parts still held; both are averages over every session "
            "since the first buy day. The last three columns are the gain a year on that money, not compounded: the "
            "contestant's after its fees, its similar shares' after the same fees, and the index fund's with no fees. "
            "On both markets A$ and US$ are added one for one.", "",
            *_table(["who", "where", "sessions held", "open at once", "money in the market $", "contestant % a year",
                     "similar shares % a year", "fund % a year"], rows)]


def _each_year(rep: dict) -> list[str]:
    cells = [c for c in rep["answer"]["cells"] if c.get("by_year")]
    years = sorted({y["year"] for c in cells for y in c["by_year"]})
    out = ["## Each year", ""]
    for key, how in (("lead", "How to read it: the average lead over similar shares, in %, of the trades bought that "
                              "year, with the number of trades in brackets."),
                     ("fund", "How to read it: the same trades' average lead over the index fund, after fees.")):
        rows = []
        for c in cells:
            by = {y["year"]: y for y in c["by_year"]}
            rows.append([_name(c), _WHERE[c["place"]], *(
                f"{_pct(by[y][key])} ({by[y]['trades']:,})" if y in by and by[y]["trades"] else "-" for y in years)])
        out += [how, "", *_table(["who", "where", *map(str, years)], rows)]
    return out


def _printed_only(rep: dict) -> list[str]:
    rows = [[_name(c), _WHERE[c["place"]], f"{c['trades']:,}", _pct(c["lead"]["per_trade"]),
             _pct(c["lead"]["error"], sign=False), _num(c["lead"]["t"]), _thousands(c["lead"]["early"]),
             _thousands(c["lead"]["late"]), _thousands(c["fund"]["early"]), _thousands(c["fund"]["late"]),
             _pct(c["year"]["per_trade"]), _num(c["scaled"]["t"])] for c in rep["answer"]["printed"]]
    how = ("How to read it: as the answer table, for three rows that sit no exam: PhaseMap's Watch cards, Momentum's "
           "second rule, and Ignition on its own lower turnover floors. They cannot pass, however good a figure looks: "
           "more rows are more chances to be lucky, and the bar does not allow for these.")
    if rep["run"].get("window"):               # the later exams of 28 December name their own printed rows
        how = ("How to read it: as the answer table, for the rows this exam only prints (they are named under *What was "
               "run*). They sit no exam and cannot pass, however good a figure looks: more rows are more chances to be "
               "lucky, and the bar does not allow for these. Where a rule written first reads one of "
               "them (the halt's control, and its trades without the Specs days), *In short* says what came of it.")
    return ["## Beside the answer, never judged", "", how, "",
            *_table(["who", "where", "trades", "lead %", "error %", "errors", "early $k", "late $k", "fund early $k",
                     "fund late $k", "check 4 %", "check 5 errors"], rows)]


def _other_ways(rep: dict) -> list[str]:
    """The same trades, asked four other ways."""
    cells = [c for c in rep["answer"]["cells"] if c["trades"]]
    low = [[_name(c), _WHERE[c["place"]], _pct(c["lead"]["per_trade"]), _pct(c["worst"]["per_trade"]),
            _num(c["worst"]["t"]), _thousands(c["worst_fund"]["early"]), _thousands(c["worst_fund"]["late"])]
           for c in cells if c["who"] not in ("strongest", "halt")]       # these two have no stop
    pays = [[_name(c), _WHERE[c["place"]], _pct(c["fund"]["per_trade"]), _pct(c["fund_pays"]["per_trade"]),
             _thousands(c["fund_pays"]["early"]), _thousands(c["fund_pays"]["late"])] for c in cells]
    days = [[_name(c), _WHERE[c["place"]], _pct(c["timing"]["per_trade"]), _pct(c["timing"]["error"], sign=False),
             _num(c["timing"]["t"])] for c in cells]
    best, n_best = [], 0
    for c in cells:
        b = c["without_best"]
        n_best = max(n_best, len(b["best"]))
        left = b["share_left"]
        best.append([_name(c), _WHERE[c["place"]], _pct(c["lead"]["per_trade"]), _pct(b["per_trade"]),
                     "none" if left is not None and left <= 0 else _pct(left, 0, sign=False),
                     ", ".join(f"{t['sym']} {_pct(t['lead'], 0)}" for t in b["best"])])
    at_the_low = _table(["who", "where", "lead %", "at the low %", "errors", "fund early $k", "fund late $k"], low)
    if not low and any(c["who"] == "halt" for c in cells):
        at_the_low = ["Back from the halt has no stop, so there is nothing to print here.", ""]
    return ["## Stops sold at the day's low", "",
            "How to read it: the lead again, with every stop sold at the worst price of its day in place of its own "
            "level. The truth is between the two. The plain rule has no stop.", "",
            *at_the_low,
            "## The fund paying fees too", "",
            "How to read it: the lead over the index fund a trade, first with the fund paying nothing (as judged), then "
            "with it paying the same kind of fees as the contestant.", "",
            *_table(["who", "where", "fund free %", "fund pays %", "fund pays, early $k", "late $k"], pays),
            "## Were the days good ones?", "",
            "How to read it: what the index fund made on the days a trade was held, less what it makes on an average "
            "day for as long. Above zero, the contestant was in the market on better days than most.", "",
            *_table(["who", "where", "better days, % a trade", "error %", "errors"], days),
            "## Without the best trades", "",
            f"How to read it: the lead a trade again with its best {n_best} taken out, and how much of the whole lead "
            "that leaves. A lead that hangs on a handful of trades is hard to tell from luck. *None* means those few "
            "were the whole lead; a dash, that there was no lead to begin with.", "",
            *_table(["who", "where", "lead %", "without them %", "share left %", "the best, each one's lead %"], best)]


def _steps_in_words(table) -> str:
    """A table of price steps as the law says it: "0.1c under 10c, 0.5c from 10c to under A$2, 1c from A$2"."""
    money = lambda x: f"{100 * x:g}c" if x < 1 else f"A${x:g}"
    out, last = [], None
    for below, step in table:
        where = (f"under {money(below)}" if last is None else f"from {money(last)} to under {money(below)}") \
            if below is not None else (f"from {money(last)}" if last is not None else "at every price")
        out.append(f"{money(step)} {where}")
        last = below
    return ", ".join(out)


STEP_TITLE = "With one price step charged"
#: The law's own sentences (docs/DECISIONS_2026-10-14.md, "28 Dec 2026, evening: Specs again, with the price step
#: charged"), printed as they were written; tests/test_small_trial_step.py holds each to the document.
STEP_WORDS = {
    "what": "Specs was turned down this afternoon by the years before 2019, and that stands whatever this says: "
            "nothing here can pass, and no verdict word is printed. It is not a second try with a kinder setting, "
            "because a cost can only take away. It answers one question: how much of Specs' lead over similar small "
            "shares is left once somebody really has to buy and sell them.",
    "trades": "No trade is added, dropped or moved to another day: every refusal (the stop 1% to 25% below the price "
              "paid, the open past the target, and the rest) was decided on the prices as they were, and stays decided.",
    "buy": "A buy is paid one step above its price. So A$2,500 buys fewer shares.",
    "sale": "Every sale gets one step less than its price: at the stop, at a target, at the open after the signal to "
            "leave, and at the last price of a trade still open when the prices end (it has to be sold one day). A sale "
            "price is never taken below one step: a share at one step is sold at half its price.",
    "fees": "The broker's fees are as before (A$6 a fill where the fund is the opponent).",
    "adjusted": "The stored prices are adjusted for later splits and dividends, so a step read off an old price is not "
                "always the step of the day. Nothing corrects for that.",
    "a": "The harshest: it sets a share really bought against shares nobody had to buy.",
    "b": "Each of the 20 similar shares is also bought one step up and sold one step down, each at its own price's "
         "step, on the same days. This asks whether the pick is better than another small share that also had to be "
         "bought.",
    "c": "Specs after its fees and the step, against the fund held the same days with no step charged (one cent on STW "
         "is about a seventieth of 1%).",
    "full": "A harsh but fair guess, not a measurement. A buy at the opening auction and a sale resting at a target can "
            "fill without paying a step; a stop usually pays one and sometimes more; A$2,500 at the open of a share "
            "that trades A$50,000 a day can move the price by itself. The truth is between the report without the "
            "charge and this one, and for stops it can be worse than this one.",
    "read": ("If reading A is at zero or under in either period, the lead is not money anybody could have taken out, "
             "and that is the end of Specs as a thing to trade.",
             "If reading A is above zero in both periods and reading B is too, Specs is still turned down (too few "
             "trades in the early years to rule out luck). It would say only that the cost alone did not kill it, and "
             "that the next honest test is new trades on paper, which is his ruling.",
             "Reading C under zero in either period: it did worse than an index fund there once costs are paid."),
}


def _step_charged(rep: dict) -> list[str]:
    """Specs' judged row again with one price step charged on every fill: three readings and what the step cost.
    No verdict word: nothing here can pass."""
    step = rep.get("step")
    if not step:
        return []
    w, n, a = STEP_WORDS, step["trades"], rep["answer"]
    out = [f"## {STEP_TITLE}", "",
           "Added on the evening of 28 Dec 2026 (docs/DECISIONS_2026-10-14.md, *Specs again, with the price step "
           f"charged*). Report only. {w['what']} Every figure outside this section is as it was, with nothing charged.", "",
           f"The trades: Specs' judged row only, the {n:,} trades of the answer table. {w['trades']}", ""]
    if not n:
        return [*out, "Specs' judged row has no trade here, so there is nothing to charge.", ""]
    table = next(iter(step["ticks"].values()))
    cost, fills = step["cost"], step["fills"]
    line = lambda name, x: [name, _pct_fine(x["per_trade"]), _pct(x["error"], sign=False), _num(x["t"], 4)]
    fund = lambda name, x: [name, _pct_fine(x["per_trade"]), _thousands(x["early"]), _thousands(x["late"])]
    zero = step["steps_to_zero"]
    sign = lambda x: "above zero" if x["per_trade"] > 0 else "at zero or under"
    late = a["months"][a["late_from"]] if a["late_from"] < len(a["months"]) else _dates(rep["run"])[1][:7]
    out += [f"The charge: one price step against the trade on every fill. The steps are the ASX's, as assumed in config: "
            f"{_steps_in_words(table)}. The step is read off the fill's own price. {w['buy']} {w['sale']} {w['fees']} "
            f"{w['adjusted']}", "",
            "How to read it: *before the charge* is the answer table's own lead. *A, Specs pays, similar shares do "
            f"not*: the lead a trade, its error and its errors, with only Specs charged. {w['a']} *B, both pay*: "
            f"{w['b']} *C, against the index fund*: {w['c']} A lead is a share of the money put in, a trade's average; "
            "the error and the errors are worked out from the months as everywhere in this report. No line here is "
            "held to the bar and none has a verdict.", "",
            *_table(["reading", "lead % a trade", "error %", "errors"],
                    [line("before the charge", step["before"]), line("A, Specs pays, similar shares do not", step["a"]),
                     line("B, both pay", step["b"])]),
            *_table(["against the index fund, after fees", "lead % a trade", f"before {late} $k", f"from {late} $k"],
                    [fund("before the charge", step["before_fund"]), fund("C, Specs pays the step, the fund does not",
                                                                          step["c"])]),
            f"What the step cost: {_pct(cost['average'], sign=False)}% of the money put in a trade on average, "
            f"{_pct(cost['middle'], sign=False)}% for the middle trade ({_pct(cost['quarter'], sign=False)}% to "
            f"{_pct(cost['three_quarters'], sign=False)}% for the middle half). That is one step on the way in and one "
            "on the way out. "
            + ("The step cost nothing here, so no number of steps takes reading A to zero." if zero is None else
               "The lead before the charge is already at zero or under, so reading A is there with no step charged at "
               "all." if not step["before"]["per_trade"] > 0 else
               "Reading A would be at zero at " + _num(zero, 2, sign=False) + " steps a side (the lead before the "
               "charge divided by the cost of one step a side).")
            + f" In reading B the similar shares paid {_pct(step['alike_cost']['average'], sign=False)}% a trade on "
            f"average ({_pct(step['alike_cost']['middle'], sign=False)}% for the middle trade).", "",
            f"The fills charged: {fills['buys']:,} buys and {fills['sales']:,} sales; by the size of the step, "
            + ", ".join(f"{100 * float(k):g}c {v:,}" for k, v in sorted(fills["by_step"].items(), key=lambda kv: float(kv[0])))
            + f". {fills['floored']:,} sales were under two steps and got half their price.", "",
            f"What a full step is. {w['full']}", "",
            "How it is read (written before anything was run; *either period* is this report's years and the other "
            "run's):", "", *(f"- {rule}" for rule in w["read"]), "",
            f"In these years: reading A is {sign(step['a'])}, reading B is {sign(step['b'])}, and reading C is "
            + ("under zero" if step["c"]["per_trade"] < 0 else "not under zero") + ".", "",
            "### The charged leads by month", "",
            "How to read it: as *Every month, to redo the marking* below. Each figure is that month's lead added up "
            "over Specs' judged trades, where 1 is the money put in one trade. A day's gain is booked to its month: the "
            "buy's step in the month of the buy (fewer shares from then on), each sale's step in the month of that "
            "sale.", "",
            *_table(["month", "before the charge", "A", "B", "fund, before", "C"],
                    [[month, *(f"{step[k]['months'][i]:.6f}" for k in ("before", "a", "b", "before_fund", "c"))]
                     for i, month in enumerate(a["months"])])]
    return out


def _how_alike(rep: dict) -> list[str]:
    rows = []
    for c in rep["answer"]["cells"]:
        like = c.get("likeness")
        if like and c["place"] != "both":                      # dollars of two currencies do not mix
            jumpy, dollars, year = like["jumpy"], like["dollars"], like["year"]
            rows.append([_name(c), _WHERE[c["place"]], *(_pct(x, 1, sign=False) for x in jumpy[:2]),
                         *(_num(None if x is None else x / 1e6, 1, sign=False) for x in dollars[:2]),
                         *(_pct(x, 0) for x in year), like["similar_wrong"]])
    return ["## How alike the similar shares were", "",
            "How to read it: each pair should be close: the shares bought, then their similar shares, on the day of the "
            "signal. *Move* is a usual day's move, *dollars* the millions traded a day, *year* the change over the past "
            "year. Check 4 compares with shares picked to have the same past year. The last column counts the trades "
            "with a wrong price among their similar shares.", "",
            *_table(["who", "where", "move %", "similar move %", "dollars m", "similar dollars m", "year %",
                     "similar year %", "check 4 year %", "wrong prices"], rows)]


def _leaves(counts: dict, path: tuple = ()):
    """(where it was counted, what, how many) for every figure in a nest of counts."""
    for k, v in counts.items():
        if isinstance(v, dict):
            yield from _leaves(v, (*path, k))
        else:
            yield path, k, v


def _no_trade(rep: dict) -> list[str]:
    """Signals, the trades they became, and every reason for the difference. What was
    bought and then left out is in here too, so that the trades less those are the
    trades of the answer table."""
    by: dict = {}
    for mk, counts in rep["refused"].items():
        for path, what, n in _leaves(counts):
            who, _, row = " ".join(path).partition(" ")
            by.setdefault((_name({"who": who, "row": row}), mk), Counter())[what] += n
    dropped = [(t, t["why"]) for t in rep["answer"]["left_out"]]
    dropped += [(t, "not the next session") for found in rep["off_calendar"].values() for t in found]
    for (name, mk, why), n in sorted(Counter((_name(t), t["mk"], why) for t, why in dropped).items()):
        by.setdefault((name, mk), Counter())[f"{why} (bought, then left out)"] += n
    rows = []
    for (name, mk), n in by.items():
        # the plain rule has no signals of its own to count
        first = [f"{n.pop(k):,}" if k in n else "-" for k in ("signals", "trades")]
        rows.append([name, _WHERE[mk], *first, "; ".join(
            f"{why.replace('_', ' ')} {k:,}" for why, k in sorted(n.items(), key=lambda x: (-x[1], x[0]))) or "-"])
    least, most = config.VIVEK_BOT_MIN_STOP_PCT, config.VIVEK_BOT_MAX_STOP_PCT
    return ["## Signals that made no trade", "",
            "How to read it: how many signals each screen gave, how many became a trade, and why the others did not. "
            f"*Not buyable*: under the price or turnover floor, or fewer than {config.LENS_TRIAL_MIN_SESSIONS} sessions "
            "of prices. *Trade open*: the share was already held. *Wide stop* and *stop too tight*: the stop was not "
            f"{least:g}% to {most:g}% below the price paid. *Gap below stop* and *past target*: the share opened beyond "
            "them. *No trade next session*: it did not trade then; *no next session*: the prices end there; *wrong "
            f"price*: it opened more than {config.LENS_TRIAL_DAY_LIMIT:g} times above or below its close before, and "
            "nothing is bought at such a price. *Not a session*: a bar on a day the market was shut. *Design case*: the "
            "chart Ignition's rule was drawn from. A trade *bought, then left out* is in no figure of this report: it has "
            f"too few shares to compare it with, or *a recent wrong price* in the {config.LENS_TRIAL_WRONG_SESSIONS} "
            "sessions up to its signal, so nobody can say how much that share really moves.", "",
            *_table(["who", "where", "signals", "trades", "why not, and how often"], rows)]


def _signals_by_year(rep: dict) -> list[str]:
    """The lower bar and the halt: every row's signals, and the trades they became, by calendar year."""
    by = rep["run"].get("signals_by_year")
    if not by:
        return []
    years = sorted({y for counts in by.values() for rows in counts.values() for row in rows.values() for y in row})
    groups = list(groups_of(rep["run"]["exam"])[0])         # the judged lines first, as everywhere
    place = lambda line: groups.index(line) if line in groups else len(groups)
    table = []
    for mk, counts in by.items():
        for who, row in sorted(((who, row) for who, rows in counts.items() for row in rows), key=place):
            mine = counts[who][row]
            table.append([_name({"who": who, "row": row}), _WHERE[mk], *(
                f"{mine[y]['signals']:,} ({mine[y]['trades']:,})" if y in mine else "-" for y in years)])
    return ["## Signals and trades by year", "",
            "How to read it: how many signals each row gave in each calendar year, and in brackets how many of them became "
            "a trade. The year is that of the session after the signal, the day of the buy. A row whose first years are "
            "next to empty had no such days in the prices then, and its answer covers only the years that have them. "
            "Counted before anything is left out of the marking.", "",
            *_table(["who", "where", *years], table)]


def _without_them(c: dict) -> list:
    """One contestant in one place without the trades that held a wrong price."""
    x = c["clean"]
    return [_name(c), _WHERE[c["place"]], f"{x['left_out']:,}", _pct(x["lead"]["per_trade"]), _num(x["lead"]["t"]),
            _thousands(x["lead"]["early"]), _thousands(x["lead"]["late"]), _thousands(x["fund"]["early"]),
            _thousands(x["fund"]["late"]),
            _pct(x["year"]["per_trade"]) if "same_past_year" in c["checks"] else "not asked", _num(x["scaled"]["t"])]


def _wrong_prices(rep: dict) -> list[str]:
    held: dict = {}
    for w in rep["answer"]["wrong_prices"]:
        for move in w["moves"]:
            row = held.setdefault((w["mk"], w["sym"], move["day"]), [move["times"], Counter()])
            row[1][_name(w)] += 1
    rows = [[_WHERE[mk], sym, day, f"x{times:,.2f}" if times >= 1 else f"x{times:.4f}", _counted(by)]
            for (mk, sym, day), (times, by) in sorted(held.items())]
    n, limit = len(rep["answer"]["wrong_prices"]), config.LENS_TRIAL_DAY_LIMIT
    out = ["## Wrong prices", "",
           f"How to read it: any of a day's four prices (open, high, low, close) more than {limit:g} times away from the "
           f"close before is taken as wrong. A move that big counts as {limit:g} times, on both sides, and no order fills "
           f"at such a price. {n:,} trades held such a day; each day is listed with how many times the close before it was, "
           "and the trades that held it.", ""]
    out += _table(["market", "share", "day", "moved", "held by"], rows[:_LISTED]) if rows else ["None.", ""]
    if len(rows) > _LISTED:
        out += [f"And {len(rows) - _LISTED:,} more, in the report file.", ""]
    return [*out, "### Without them (check 6)", "",
            "How to read it: the answer table's figures again, without the trades that held a wrong price. *Left out* is "
            "how many those were. A pass has to hold on these figures too, by the same bar.", "",
            *_table(["who", "where", "left out", "lead %", "errors", "early $k", "late $k", "fund early $k",
                     "fund late $k", "check 4 %", "check 5 errors"], [_without_them(c) for c in rep["answer"]["cells"]])]


def _broken_shares(rep: dict) -> list[str]:
    out = ["## Shares the code broke on", ""]
    if not rep["failed"]:
        return [*out, "None.", ""]
    return [*out, "How to read it: none of the three screens has a trade in these shares, with what went wrong. The "
            "plain rule and the similar shares may still use one whose prices could be read.", "",
            *_table(["market", "share", "what went wrong"],
                    [[_WHERE[f["market"]], f["ticker"], f["error"]] for f in rep["failed"]])]


def _every_month(rep: dict) -> list[str]:
    """The figures the verdicts were worked out from, so the marking can be redone."""
    a, cells = rep["answer"], rep["answer"]["cells"]
    head = ["month", *(f"{_name(c)} {_WHERE[c['place']]}" for c in cells)]
    out = ["## Every month, to redo the marking", "",
           "How to read it: each figure is that month's lead added up over all trades, where 1 is the money put in one "
           "trade. For any column: *errors* is the average month divided by (the spread of the months, counted with one "
           "less than their number, over the root of their number); *early* is the sum of the months before "
           f"{a['months'][a['late_from']] if a['late_from'] < len(a['months']) else _dates(rep['run'])[1][:7]}, "
           "*late* the rest; the lead a trade is the whole sum over the number of trades. *The bar* comes from the first "
           "table too, without the columns that held something in too few months: luck_bar in "
           f"scanner/lens_trial_score.py, seed {config.LENS_TRIAL_SEED}. Check 4 and check 6 have no months here: their "
           "figures are in the answer table and under *Wrong prices*.", ""]
    for key, title in (("lead", "Over the similar shares (checks 1 and 2)"),
                       ("fund", "Over the index fund, after fees (check 3)"),
                       ("scaled", "Over the similar shares with the same money at work (check 5)")):
        out += [f"### {title}", "", *_table(head, [
            [month, *(f"{c['months'][key][i]:.6f}" for c in cells)] for i, month in enumerate(a["months"])])]
    return out


def _only_one_charges(rep: dict) -> str:
    """What "Nothing in this report charges for it." becomes once the section is there. The sentence it ends counts
    every Specs buy the pieces found; the section charges the trades of the answer table, which can be fewer."""
    return (f"Only the section *{STEP_TITLE}* charges for it, and it charges the {rep['step']['trades']:,} trades of "
            "the answer table: the count in this sentence is of every buy found, those the marking leaves out included.")


def report_lines(rep: dict) -> list[str]:
    """The whole report as markdown, plain ASCII."""
    parts = (_opening, _in_short, _what_was_run, _reading_rules, _the_blind_runs, _the_answer, _both_ways, _still_hiding,
             _cannot_tell, _the_money, _each_year, _printed_only, _other_ways, _step_charged, _how_alike, _no_trade,
             _signals_by_year, _wrong_prices, _broken_shares, _every_month)
    lines = [_title(rep["run"]), "", *(line for part in parts for line in part(rep))]
    if rep.get("step"):                         # the one sentence the new section made untrue
        lines = [line.replace(_NOTHING_CHARGES, _only_one_charges(rep)) for line in lines]
    return [line.encode("ascii", "replace").decode("ascii") for line in lines]


# ── command line ─────────────────────────────────────────────────────────────

def _cmd_plan(a) -> None:
    pieces = pieces_for(a.pieces)
    put_in_force(a.exam)
    doc = make_list(pieces, a.exam)
    atomic_write(pathlib.Path(a.out), json.dumps(doc))
    for mk, b in doc["markets"].items():
        print(f"{mk}: {len(b['names'])} names ({b['products_out']} listed products left out, funds too)")
    print(f"{sum(len(b['names']) for b in doc['markets'].values())} names, {doc['period']}, {pieces} pieces; "
          f"list {doc['digest']}, commit {doc['commit']}, settings {doc['settings']['digest']}")
    window = window_of(a.exam)
    if window and a.exam != "small":
        print(f"exam {a.exam}: buys from {window['from']}" + (f" to {window['to']}" if window["to"] else "")
              + f", late years from {window['late_from']}"
              + (f"; prices kept from {window['bars_from'] or 'the start of the download'} to {window['to']}"
                 if window["to"] else ""))
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"pieces={json.dumps(list(range(1, pieces + 1)))}\ncount={pieces}\n")


def _cmd_piece(a) -> None:
    doc = read_list(a.universe)
    put_in_force(exam_of(doc))
    workers = a.workers if a.workers > 0 else vp.default_workers()
    got = run_piece(doc, a.piece, workers)
    head = got["head"]
    for mk, m in head["markets"].items():
        found = Counter(f"{t['who']} {t['row']}" for t in got["trades"] if t["mk"] == mk)
        print(f"piece {a.piece} of {head['of']}: {mk} {m['priced']} of {len(m['asked'])} priced; trades: "
              + (", ".join(f"{k} {v}" for k, v in sorted(found.items())) or "none"))
        gone = sorted(set(m["asked"]) - {b.ticker for b in got["shares"] if b.market == mk})
        if gone:
            print(f"  no price for {', '.join(gone)}")
    for f in head["failed"]:
        print(f"::warning::four-way test: {f['market']} {f['ticker']} left out, the code broke on it: "
              f"{f['error']}", flush=True)
    for t in thin_markets(head):
        print(f"::warning::four-way test: {rp.thin_line(t)}", flush=True)
    paths = save_piece(a.out, got)
    print(f"saved {', '.join(f'{p.name} ({p.stat().st_size / 1e6:.1f} MB)' for p in paths)} "
          f"after {head['minutes']} min on {workers} workers")


def _cmd_pool(a) -> None:
    doc = read_list(a.universe)
    put_in_force(exam_of(doc))
    report = pooled_report(doc, a.pieces, a.workers if a.workers > 0 else vp.default_workers())
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # one line of text: a figure a line would make it half as big again
    output.write_json(out, report, indent=None, separators=(",", ":"))
    text = "\n".join(report_lines(report))
    print(text)                                         # every table, in the log
    if a.summary_md:
        with open(a.summary_md, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(f"\nwrote {out}")


def _cmd_remark(a) -> None:
    """The saved pieces of an earlier run of the exams small or early, marked again."""
    doc = read_list(a.universe)
    exam = exam_of(doc)
    if exam not in REMARKED:
        raise Refused([f"only the saved pieces of the exams {' and '.join(REMARKED)} are marked again, and this list "
                       f"was made for the exam {exam!r}"])
    put_in_force(exam)
    ours = settings()["digest"]
    print(f"marking again, no download: exam {exam}, {doc['pieces']} pieces made by commit {doc['commit']} with "
          f"settings {doc['settings']['digest']}; this code is commit {rp.code_commit() or 'unknown'} with settings "
          f"{ours}", flush=True)
    report = pooled_report(doc, a.pieces, a.workers if a.workers > 0 else vp.default_workers(), again=True)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    output.write_json(out / "lens_trial.json", report, indent=None, separators=(",", ":"))
    text = "\n".join(report_lines(report))
    atomic_write(out / "report.md", text + "\n")
    print(text)
    if a.summary_md:
        with open(a.summary_md, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(f"\nwrote {out / 'lens_trial.json'} and {out / 'report.md'}")


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="The four-way test, in pieces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="write the one list every piece reads")
    p.add_argument("--pieces", default="auto", help="auto (config's count) or an allowed count")
    p.add_argument("--out", required=True)
    p.add_argument("--github-output", default=None, help="append pieces=[...] and count= here")
    p.add_argument("--exam", default="four", choices=list(exams()),
                   help="four = the exam of 23 Dec; small = the small end of the ASX (28 Dec); early, bands, halt, "
                        "bands-early, halt-early = the later exams of 28 Dec (config.LENS_TRIAL_SMALL_EXAMS)")
    p.set_defaults(run=_cmd_plan)
    p = sub.add_parser("piece", help="price one piece and find the screens' trades in it")
    p.add_argument("--universe", required=True)
    p.add_argument("--piece", type=int, required=True, help="counted from 1")
    p.add_argument("--workers", type=int, default=0, help="0 = every CPU")
    p.add_argument("--out", required=True, help="folder for the piece's two files")
    p.set_defaults(run=_cmd_piece)
    p = sub.add_parser("pool", help="put the pieces together, mark them and report")
    p.add_argument("--universe", required=True)
    p.add_argument("--pieces", required=True, help="folder holding every piece")
    # On the whole list a blind run takes under a second, and each extra process is
    # handed its own copy of every share: 3 GB while it starts. One is enough.
    p.add_argument("--workers", type=int, default=1, help="processes for the blind runs; 0 = every CPU")
    p.add_argument("--out", required=True)
    p.add_argument("--summary-md", default=None, help="APPEND the report to this file")
    p.set_defaults(run=_cmd_pool)
    p = sub.add_parser("remark", help="mark the SAVED pieces of an earlier run of small or early again (no download)")
    p.add_argument("--universe", required=True, help="that run's own list file")
    p.add_argument("--pieces", required=True, help="folder holding every piece of that run")
    p.add_argument("--workers", type=int, default=1, help="processes for the blind runs; 0 = every CPU")
    p.add_argument("--out", required=True, help="folder for lens_trial.json and report.md")
    p.add_argument("--summary-md", default=None, help="APPEND the report to this file")
    p.set_defaults(run=_cmd_remark)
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
        print(f"::error::four-way test {a.cmd}: {len(e.problems)} problem(s), nothing reported: "
              f"{why}{more}", flush=True)
        for line in e.problems:
            print(f"  - {line}", flush=True)
        if a.cmd == "pool":
            print("To heal it: on the run's page re-run the job of each piece named above (the pool "
                  "follows by itself), or start the run again.", flush=True)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
