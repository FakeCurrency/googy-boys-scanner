"""The four-way test, run in pieces (23 Dec 2026). SIMULATION ONLY.

PhaseMap, Momentum, Ignition and one plain rule, each against a similar share
bought the same day and an index fund held the same days, over every ASX and
NASDAQ name. The pass mark was written down and pushed before a price was run:
docs/DECISIONS_2026-10-14.md, "the other three screens take the same exam".

This file holds no rule and marks nothing. What a trade is lives in
lens_trial_rules.py, what a pass is in lens_trial_score.py; here is the running
of it on free runners (.github/workflows/lens_trial.yml), in the shape of
replay_pieces.py, and the report:

  python -m scanner.lens_trial plan  --out DIR/universe.json
      loads both markets' lists ONCE and writes them down with the commit and a
      digest of every setting the test reads. Every piece reads that file.
  python -m scanner.lens_trial piece --universe DIR/universe.json --piece 3 --out DIR
      piece p of n takes names [p-1::n] of each market, prices them, finds the
      three screens' trades and saves bars and trades. Piece 1 also fetches the
      two index funds.
  python -m scanner.lens_trial pool  --universe DIR/universe.json --pieces DIR --out REPORT
      puts the pieces back in the list's order, marks the blind runs FIRST and
      prints how they did, then the twelve answers, then writes the report.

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
             "STOP_BUFFER", "RESIST_LOOKBACK", "PIVOT_WINDOW", "MIN_TRADEABLE_RR", "DEMOTE_LOW_RR")
# What a piece has to say about itself before the pool can judge it.
_HEAD = ("piece", "of", "list", "listed_at", "period", "commit", "settings", "minutes", "markets", "failed")
_EPOCH = dt.date(1970, 1, 1)


# ── which exam ───────────────────────────────────────────────────────────────
# "four" is the exam of 23 December. "small" (28 December) is the same marking on the
# small end of one market: Specs, Ignition and the plain rule, among shares that trade
# too little for the bot. The list says which one it was made for, so every piece and
# the pool sit the same one.

def exam_of(doc: dict) -> str:
    return str(doc.get("exam") or "four")


def markets_of(exam: str) -> tuple:
    return tuple(config.LENS_TRIAL_SMALL_MARKETS if exam == "small" else config.LENS_TRIAL_MARKETS)


def groups_of(exam: str) -> tuple[tuple, int]:
    """The small-shares exam: (who sits it and each printed row, how many of them are
    judged). The exam of 23 December keeps the marking's own."""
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
            "period": config.LENS_TRIAL_PERIOD, "pieces": int(pieces), "commit": commit,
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


def fund_bars(period: str, funds: list[tuple[str, str]] | None = None) -> list:
    """The two index funds' bars, or Refused: without them nothing can be marked.
    A fund whose bars start after the first buy day is a download that was cut
    short, not a fund (both are far older)."""
    out, problems = [], []
    for mk, ticker in funds or _funds():
        name = {"symbol": ticker, "yf": ticker, "name": "index fund", "sector": ""}
        frames, _ = vb.fetch_market_frames(mk, [name], period)
        bars, broke = _bars(mk, [name], frames)
        if not bars:
            why = f" ({broke[0]['error']})" if broke else ""
            problems.append(f"no price for the {mk} index fund {ticker}{why}: run it again")
        elif bars[0].day[0] > _day(config.LENS_TRIAL_FROM):
            problems.append(f"the {mk} index fund {ticker} has bars only from {_date(bars[0].day[0])}, "
                            f"after the first buy day {config.LENS_TRIAL_FROM}: run it again")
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
    funds = fund_bars(doc["period"], _funds(doc)) if piece == 1 else []
    markets, shares, failed = {}, [], []
    for mk, names in rp.piece_names(doc, piece).items():
        frames, sources = vb.fetch_market_frames(mk, names, doc["period"]) if names else ({}, {})
        bars, broke = _bars(mk, names, frames)
        markets[mk] = {"asked": [u["yf"] for u in names], "priced": len(bars), "sources": sources,
                       "counts": {}}
        shares += bars
        failed += broke
    # Nothing at all from a market is an outage, not a thin download: stop here, so
    # that re-running the failed jobs asks again.
    dead = [mk for mk, m in markets.items() if m["asked"] and not m["priced"]]
    if dead:
        raise Refused([f"piece {piece} got no price at all for {mk}: run it again" for mk in dead])
    trades: list[dict] = []
    find = _rules().trades_of
    if exam_of(doc) != "four":
        find = functools.partial(find, exam=exam_of(doc))
    sessions = {mk: _rules().sessions_of([b for b in shares if b.market == mk]) for mk in markets}
    log.info("[trial] piece %d: %d shares priced in %.1f min, looking for trades",
             piece, len(shares), (time.time() - t0) / 60)
    done = _each(_share_job, [(find, b, sessions[b.market]) for b in shares], workers)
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

def _faults(doc: dict, piece: int, got: dict, funds: list[tuple[str, str]] | None = None) -> list[str]:
    """What stops one readable piece from being pooled with the others."""
    head, out = got["head"], []
    if head["piece"] != piece:
        out.append(f"says it is piece {head['piece']}: the same piece twice")
    if head["of"] != int(doc["pieces"]):
        out.append(f"was cut for a run of {head['of']}")
    if (head["list"], head["listed_at"]) != (doc["digest"], doc["made_at"]):
        out.append(f"was made for another list ({head['list']} of {head['listed_at']})")
    if head["period"] != doc["period"]:
        out.append(f"covers {head['period']}, not {doc['period']}")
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
    from the calendar all the shares give together."""
    after = dict(zip(sessions[:-1].tolist(), sessions[1:].tolist()))
    kept, left = [], []
    for t in trades:
        (kept if after.get(t["sig"]) == t["day"] else left).append(t)
    return kept, left


def gather(doc: dict, folder, load=None, ours: dict | None = None,
           funds: list[tuple[str, str]] | None = None) -> dict:
    """{piece: what it holds} for every piece of the list, or Refused with every
    fault found, not only the first. Another test that runs in pieces hands in how
    its own are read (``load``), its ``ours`` = settings() and its two funds."""
    load, ours = load or load_piece, ours or settings()
    n, problems, got = int(doc["pieces"]), [], {}
    for key, value in {"commit": rp.code_commit(), "settings": ours}.items():
        if value != doc.get(key):
            problems.append(f"this code's {key} is {value!r}, the list's is {doc.get(key)!r}")
    for piece in range(1, n + 1):
        try:
            got[piece] = load(folder, piece)
        except (OSError, ValueError) as e:
            problems.append(f"piece {piece} of {n} {e}")
            continue
        problems += [f"piece {piece} of {n} {why}" for why in _faults(doc, piece, got[piece], funds)]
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


def pool(doc: dict, folder) -> dict:
    """Every piece of the list, checked and put back in the list's own order."""
    got = gather(doc, folder)
    out = {"heads": {p: g["head"] for p, g in got.items()}, "shares": {}, "sessions": {}, "trades": {},
           "off_calendar": {}, "calendar_days_apart": {}, "counts": {},
           "funds": {b.market: b for b in got[1]["funds"]},
           "failed": [f for g in got.values() for f in g["head"]["failed"]]}
    for mk, listed in doc["markets"].items():
        place = {u["yf"]: i for i, u in enumerate(listed["names"])}
        mine = {p: [b for b in g["shares"] if b.market == mk] for p, g in got.items()}
        out["shares"][mk] = sorted((b for bs in mine.values() for b in bs), key=lambda b: place[b.ticker])
        out["sessions"][mk] = days = _rules().sessions_of(out["shares"][mk])
        # sorted() keeps one share's trades in the order its piece found them
        found = sorted((t for g in got.values() for t in g["trades"] if t["mk"] == mk),
                       key=lambda t: place[t["sym"]])
        out["trades"][mk], out["off_calendar"][mk] = on_calendar(found, days)
        out["calendar_days_apart"][mk] = sum(
            len(np.setxor1d(_rules().sessions_of(bs), days)) for bs in mine.values() if bs)
        counts: dict = {}
        for g in got.values():
            _add(counts, g["head"]["markets"][mk]["counts"])
        out["counts"][mk] = _in_order(counts)
    return out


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


def _exam(got: dict, exam: str = "four"):
    """The pooled shares and trades, the plain rule's trades added, ready to mark."""
    score, markets = _score(), {}
    try:
        for mk, shares in got["shares"].items():
            markets[mk] = score.build(mk, shares, got["funds"][mk], got["sessions"][mk], _buyable_of(mk, exam))
        trades = [t for found in got["trades"].values() for t in found]
        trades += [t for m in markets.values() for t in score.strongest_trades(m)]
        if exam == "four":
            return score.prepare(markets, trades)
        groups, n_judged = groups_of(exam)
        return score.prepare(markets, trades, groups=groups, n_judged=n_judged)
    except ValueError as e:                    # a trade that does not fit the bars it came from
        raise Refused([f"the marking stopped: {_plain_text(e)}"]) from e


_HELD: list = []        # what a worker process is given once, not again with every run


def _hold(*what) -> None:
    _HELD[:] = what


def _blind_job(k: int) -> dict:
    run, exam = _HELD
    return run(exam, k)


def blind_runs(exam, workers: int) -> dict:
    """The contestants that pick names blindly: how many passed, where, how far
    their leads lean, and whether that leaves the marking fit to be believed."""
    score = _score()
    runs = list(_each(_blind_job, range(int(config.LENS_TRIAL_BLIND_RUNS)), workers, _hold,
                      (score.blind_run, exam)))
    _hold()
    where = Counter(tuple(p) for r in runs for p in r["passes"])
    return {**score.blind_verdict(runs),
            "where": [[who, place, n] for (who, place), n in sorted(where.items())],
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
    return {"period": doc["period"], "pieces": int(doc["pieces"]), "list": doc["digest"],
            "listed_at": doc["made_at"], "commit": doc["commit"], "settings": doc["settings"],
            "minutes": round(sum(h["minutes"] for h in heads.values()), 1),
            "longest": max(h["minutes"] for h in heads.values()), "markets": markets,
            "thin": [t for p in sorted(heads) for t in thin_markets(heads[p])],
            "bars_end": bars_end(got["shares"], heads)}


def pooled_report(doc: dict, folder, workers: int = 1) -> dict:
    """The whole test: the pooled pieces, the blind runs, then the answers."""
    got = pool(doc, folder)
    run = run_block(doc, got)
    for t in run["thin"]:
        print(f"::warning::four-way test: {rp.thin_line(t)}", flush=True)
    which = exam_of(doc)
    run["exam"] = which
    exam = _exam(got, which)
    # Said before any answer is worked out, so that nobody can read an answer
    # first and then decide what to think of the marking.
    blind = blind_runs(exam, workers)
    print(f"\n{blind_line(blind)}\n", flush=True)
    answer = _score().mark(exam)
    if len(doc["markets"]) == 1:
        # One market: "both" says the same as the market does, line for line (and the
        # same line twice moves no bar). It is printed once.
        one = lambda rows: [r for r in rows if (r["place"] if isinstance(r, dict) else r[1]) != "both"]
        answer["cells"], answer["printed"] = one(answer["cells"]), one(answer["printed"])
        blind["where"], blind["leans"] = one(blind["where"]), one(blind["leans"])
    if which == "small":
        run["price_step"] = price_step(got)
    if not blind["ok"]:
        print("::warning::four-way test: NO ANSWER, the marking itself failed its own check", flush=True)
        for c in answer["cells"]:
            c["verdict"] = NO_ANSWER
    return {"kind": REPORT_KIND, "schema": SCHEMA, "made_at": utc_now_iso(), "run": run, "blind": blind,
            "answer": answer, "refused": got["counts"], "failed": got["failed"],
            "off_calendar": got["off_calendar"], "trades": _score().per_trade(exam)}


def price_step(got: dict) -> dict:
    """The size of one price step at the buys of Specs' judged row, as a share of the
    price paid (the ASSUMED schedule in config): printed, never charged."""
    steps = []
    for mk, trades in got["trades"].items():
        table = config.LENS_TRIAL_SMALL_TICKS if mk == "asx" else ()
        for t in trades:
            if (t["who"], t["row"]) == ("specs", "judged"):
                step = next((tick for below, tick in table if below is None or t["px"] < below), None)
                if step:
                    steps.append(step / t["px"])
    if not steps:
        return {"buys": 0}
    q = np.quantile(steps, [0.25, 0.5, 0.75])
    return {"buys": len(steps), "quarter": float(q[0]), "half": float(q[1]), "three_quarters": float(q[2])}


# ── the report ───────────────────────────────────────────────────────────────

NO_ANSWER = "NO ANSWER"
_WHO = {"phasemap": "PhaseMap", "momentum": "Momentum", "ignition": "Ignition", "strongest": "Plain rule",
        "specs": "Specs"}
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


def _thousands(x) -> str:
    """A sum of gains (1 = the money put in one trade) in thousands of dollars."""
    return _num(None if x is None else x * float(config.VIVEK_BOT_POSITION_NOTIONAL) / 1000, 1)


def _name(c: dict) -> str:
    return _ROW.get(c["row"]) or _WHO[c["who"]]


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


def _said(rep: dict) -> str:
    """The whole answer in one sentence."""
    if not rep["blind"]["ok"]:
        return f"{NO_ANSWER}: the blind runs say the marking is wrong."
    where = {**_WHERE, "both": "both markets together"}
    passed = [f"{_name(c)} ({where[c['place']]})" for c in rep["answer"]["cells"] if c["verdict"] == "PASS"]
    return f"Passed: {', '.join(passed)}." if passed else "Nobody passed anywhere."


def _in_short(rep: dict) -> list[str]:
    """The first screen: the answer, what its words mean, and a line a contestant."""
    by: dict = {}
    for c in rep["answer"]["cells"]:
        lead = c["lead"]["per_trade"]
        by.setdefault(_name(c), []).append(c["verdict"] + ("" if lead is None else f" ({_pct(lead)}%)"))
    return ["## In short", "", f"**{_said(rep)}**", "",
            f"- {blind_line(rep['blind'])}",
            "- PASS: it met all of the conditions that were written down before the run. That is not a go for real money: "
            "it earns a place on paper, and that is a ruling still to be made.",
            "- NOT SHOWN: it failed at least one of them. That does not prove that it is worth nothing.",
            "- TOO FEW: it held shares in too few months to be judged.", "",
            "How to read it: the verdict, and in brackets how much more a trade made than similar shares bought the same "
            "day, of the money put in and before fees. *Both* is the two markets together.", "",
            *_table(["who", *dict.fromkeys(_WHERE[c["place"]] for c in rep["answer"]["cells"])],
                    [[who, *cells] for who, cells in by.items()])]


def _what_was_run(rep: dict) -> list[str]:
    run, rules = rep["run"], rep["run"]["settings"]["rulesets"]
    late = config.LENS_TRIAL_LATE_FROM[:4]
    small = []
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
    out += [f"- buys from {config.LENS_TRIAL_FROM}; early years up to the end of {int(late) - 1}, late years from {late}",
            f"- {run['pieces']} pieces from one list made {run['listed_at']} (the longest took {run['longest']} "
            f"minutes, all of them together {run['minutes']})",
            f"- commit {run['commit']}, settings {run['settings']['digest']}, list {run['list']}; the screens' own rules: "
            f"PhaseMap {rules['phasemap']}, Momentum {rules['momentum']}, Ignition {rules['ignition']}"]
    for mk, m in run["markets"].items():
        if m["fund_gaps"]:
            out.append(f"- {_WHERE[mk]}: the index fund has no price on {m['fund_gaps']} of the market's sessions since "
                       f"{config.LENS_TRIAL_FROM}; its last close stands in for them")
        if m["off_calendar"]:
            out.append(f"- {_WHERE[mk]}: {m['off_calendar']} trades left out, not bought on the session right after "
                       "their signal by the calendar all the shares give together")
        if m["calendar_days_apart"]:
            out.append(f"- {_WHERE[mk]}: the pieces' own calendars and the one all the shares give together differ "
                       f"{m['calendar_days_apart']} times in all, so a few trades round those days may be missing")
    return [*out, ""]


def _the_blind_runs(rep: dict) -> list[str]:
    b = rep["blind"]
    out = ["## Can the marking be trusted?", "",
           f"Before any answer was worked out, {b['runs']} contestants that pick names blindly went through the same "
           "marking: the four contestants' own days and holding times, every name drawn at random. They have no edge, so "
           "if many of them pass, the marking is wrong. They are marked on check 1 alone, the lead over similar shares: "
           "the other checks only make a pass harder, and a wrong marking could hide behind them.", "",
           f"- {blind_line(b)}"]
    if b["where"]:
        out.append("- they passed in: " + _counted({f"{_WHO[who]} {_WHERE[place]}": n for who, place, n in b["where"]}))
    out.append(f"- all their leads together averaged {_num(b['errors_mean'])} errors with a spread of "
               f"{_num(b['errors_spread'], sign=False)}; fair marking gives about 0 and 1")
    rows = [[_WHO[x["who"]], _WHERE[x["place"]], _num(x["errors_mean"]), _num(x["errors_spread"], sign=False)]
            for x in b["leans"]]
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
    return ["## Beside the answer, never judged", "",
            "How to read it: as the answer table, for three rows that sit no exam: PhaseMap's Watch cards, Momentum's "
            "second rule, and Ignition on its own lower turnover floors. They cannot pass, however good a figure looks: "
            "more rows are more chances to be lucky, and the bar does not allow for these.", "",
            *_table(["who", "where", "trades", "lead %", "error %", "errors", "early $k", "late $k", "fund early $k",
                     "fund late $k", "check 4 %", "check 5 errors"], rows)]


def _other_ways(rep: dict) -> list[str]:
    """The same trades, asked four other ways."""
    cells = [c for c in rep["answer"]["cells"] if c["trades"]]
    low = [[_name(c), _WHERE[c["place"]], _pct(c["lead"]["per_trade"]), _pct(c["worst"]["per_trade"]),
            _num(c["worst"]["t"]), _thousands(c["worst_fund"]["early"]), _thousands(c["worst_fund"]["late"])]
           for c in cells if c["who"] != "strongest"]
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
    return ["## Stops sold at the day's low", "",
            "How to read it: the lead again, with every stop sold at the worst price of its day in place of its own "
            "level. The truth is between the two. The plain rule has no stop.", "",
            *_table(["who", "where", "lead %", "at the low %", "errors", "fund early $k", "fund late $k"], low),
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
           f"{a['months'][a['late_from']] if a['late_from'] < len(a['months']) else config.LENS_TRIAL_LATE_FROM[:7]}, "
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


def report_lines(rep: dict) -> list[str]:
    """The whole report as markdown, plain ASCII."""
    parts = (_opening, _in_short, _what_was_run, _the_blind_runs, _the_answer, _still_hiding, _cannot_tell,
             _the_money, _each_year, _printed_only, _other_ways, _how_alike, _no_trade, _wrong_prices,
             _broken_shares, _every_month)
    title = "# The small end of the ASX" if rep["run"].get("exam") == "small" else "# The four-way test"
    lines = [title, "", *(line for part in parts for line in part(rep))]
    return [line.encode("ascii", "replace").decode("ascii") for line in lines]


# ── command line ─────────────────────────────────────────────────────────────

def _cmd_plan(a) -> None:
    pieces = pieces_for(a.pieces)
    doc = make_list(pieces, a.exam)
    atomic_write(pathlib.Path(a.out), json.dumps(doc))
    for mk, b in doc["markets"].items():
        print(f"{mk}: {len(b['names'])} names ({b['products_out']} listed products left out, funds too)")
    print(f"{sum(len(b['names']) for b in doc['markets'].values())} names, {doc['period']}, {pieces} pieces; "
          f"list {doc['digest']}, commit {doc['commit']}, settings {doc['settings']['digest']}")
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"pieces={json.dumps(list(range(1, pieces + 1)))}\ncount={pieces}\n")


def _cmd_piece(a) -> None:
    doc = read_list(a.universe)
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


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="The four-way test, in pieces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="write the one list every piece reads")
    p.add_argument("--pieces", default="auto", help="auto (config's count) or an allowed count")
    p.add_argument("--out", required=True)
    p.add_argument("--github-output", default=None, help="append pieces=[...] and count= here")
    p.add_argument("--exam", default="four", choices=["four", "small"],
                   help="four = the exam of 23 Dec; small = the small end of the ASX (28 Dec)")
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
