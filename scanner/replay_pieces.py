"""The full-size decision replay, cut into pieces (22 Dec 2026). SIMULATION ONLY.

A 300-name replay cannot settle a rule: two draws shared 33 names and
disagreed. This replays EVERY name instead, on several free runners at once
(.github/workflows/full_replay.yml), and prints the same tables.

Only phase 1 is cut up (``vivek_parity.symbol_signals``: one name at a time,
nearly all of the running time, no book read). Phase 2 needs every name's
signals in ONE chronological book, so it runs once, at the end, over all of
them. Three commands:

  python -m scanner.replay_pieces plan  --market all --out DIR/universe.json
      loads each market's list ONCE, takes out what the replay takes out, fills
      the sectors and writes the list down. Every piece reads that file, so two
      pieces can never see two different lists.
  python -m scanner.replay_pieces piece --universe DIR/universe.json --piece 3 --out DIR
      piece p of n takes names [p-1::n] of each market: prices them, finds
      their signals and saves both (an .npz of numbers and a .json of the rest;
      nothing is pickled and nothing is rounded).
  python -m scanner.replay_pieces pool  --universe DIR/universe.json --pieces DIR --out REPORT
      puts the pieces back in the list's order and hands them to
      ``vivek_parity.run_parity``, which then does what it does for any replay,
      plus the check on two halves of the list (scanner/replay_halves.py).

The pool REFUSES (exit 2, one line per fault) rather than report on less than
the whole list: a piece that is missing, cannot be read, or came from another
list, another period, another ruleset or another commit, and a name that turns
up twice. A piece is tied to the one list FILE it was cut from, so a piece of
yesterday's run is refused even when the names have not changed since.

A piece whose download came back thin is not a fault but it is never silent:
every piece's priced and asked counts are in the report, and one under
``VIVEK_PARITY_PIECE_MIN_PRICED`` is called out at the top. A piece that priced
NOTHING in a market (of ``VIVEK_PARITY_PIECE_DEAD_FROM`` names or more) fails on
the spot, so re-running the failed jobs asks again. The report also says on
which day each market's bars end, and calls it out when the pieces do not agree:
a piece re-run on a later day carries later bars than the rest.

ASCII only on every line printed.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import io
import json
import logging
import os
import pathlib
import sys
import time
from collections import Counter

import numpy as np

from . import config, output
from . import vivek_parity as vp
from .journal_common import atomic_write, utc_now_iso

log = logging.getLogger("vivek.replay_pieces")

SCHEMA = 1
LIST_KIND = "vivek-full-replay-list"
PIECE_KIND = "vivek-full-replay-piece"
TAG = "full_replay"
# Settings outside VIVEK_* that change what a piece finds in the same bars.
_OTHER_RULES = ("MARKETS", "LIQUIDITY_LOOKBACK", "BAR_FINAL", "PRODUCT_NAME_PATTERNS",
                "CRYPTO_DATA_SOURCE", "CRYPTO_IDENTITY_TOL")


class Refused(Exception):
    """The run cannot go on; ``problems`` says why, one plain line each."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


# ── what a piece must agree on ───────────────────────────────────────────────

def _plain(v):
    """A setting as plain JSON, the same text in every process (a set has no
    order of its own, so it is sorted)."""
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        v = dataclasses.asdict(v)
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (set, frozenset)):
        return sorted((_plain(x) for x in v), key=lambda x: json.dumps(x, sort_keys=True))
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if v is None or isinstance(v, (str, int, float)):
        return v
    if isinstance(v, (dt.date, dt.time, pathlib.PurePath)):
        return str(v)
    raise TypeError(f"no stable text for a setting of type {type(v).__name__}")


def _digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def ruleset() -> dict:
    """The rules in force: the live cycle's tag and a digest of every VIVEK_*
    setting (and the few others the engine reads), so a setting that moved
    under the same tag still tells two pieces apart."""
    names = [n for n in dir(config) if n.startswith("VIVEK_")] + list(_OTHER_RULES)
    return {"cycle": config.VIVEK_BOT_CYCLE_TAG,
            "digest": _digest({n: _plain(getattr(config, n)) for n in names})}


def code_commit() -> str:
    """The commit this code came from, as the scan stamps it."""
    from .scan import _code_sha
    return _code_sha()


# ── the list ─────────────────────────────────────────────────────────────────

def pieces_for(markets: str, period: str, asked: str | int = "auto") -> int:
    """How many pieces a run is cut into: the fixed table's answer, or one of the
    few other counts allowed (config says how they were worked out)."""
    table = config.VIVEK_PARITY_PIECES
    if period not in table:
        raise Refused([f"period must be one of {', '.join(table)}, got {period!r}"])
    if markets not in table[period]:
        raise Refused([f"markets must be one of {', '.join(table[period])}, got {markets!r}"])
    if str(asked) == "auto":
        return int(table[period][markets])
    if str(asked) not in {str(n) for n in config.VIVEK_PARITY_PIECE_CHOICES}:
        raise Refused(["pieces must be auto or one of "
                       f"{', '.join(map(str, config.VIVEK_PARITY_PIECE_CHOICES))}, got {asked!r}"])
    return int(asked)


def make_list(markets: list[str], period: str, pieces: int) -> dict:
    """Load each market's list once and write down every name the replay will
    ask for, with the coverage facts of the whole market."""
    out, problems = {}, []
    for mk in markets:
        names, facts = vp.market_names(mk, None)
        twice = sorted({s for key in ("symbol", "yf")
                        for s, n in Counter(str(u.get(key)) for u in names).items() if n > 1})
        if not names:
            problems.append(f"{mk}: the list came back empty")
        if twice:
            problems.append(f"{mk}: {', '.join(twice[:10])} listed twice")
        out[mk] = {"names": names, "facts": facts}
    if problems:
        raise Refused(problems)
    return {"kind": LIST_KIND, "schema": SCHEMA, "made_at": utc_now_iso(), "period": period,
            "pieces": int(pieces), "commit": code_commit(), "ruleset": ruleset(),
            "digest": _digest(out), "markets": out}


def read_list(path) -> dict:
    """The list file, or Refused when it is not one or was edited by hand."""
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        ok = doc["kind"] == LIST_KIND and doc["schema"] == SCHEMA
        whole = _digest(doc["markets"]) == doc["digest"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Refused([f"the list file cannot be read ({type(e).__name__}: {e})"]) from e
    if not ok:
        raise Refused(["the list file is not a full-replay list of this version"])
    if not whole:
        raise Refused(["the list file was changed after it was made (its digest does not match)"])
    return doc


def piece_names(doc: dict, piece: int) -> dict[str, list[dict]]:
    """{market: the names piece ``piece`` (counted from 1) takes}: every n-th
    one, so each piece gets the same mix and no name falls between two."""
    n = int(doc["pieces"])
    return {mk: block["names"][piece - 1::n] for mk, block in doc["markets"].items()}


# ── one piece ────────────────────────────────────────────────────────────────

def _scalar(v):
    """numpy's own numbers as Python's; anything else JSON cannot hold is an
    error, never a string."""
    if isinstance(v, (np.integer, np.floating, np.bool_)):
        return v.item()
    raise TypeError(f"a signal holds a {type(v).__name__}, which a piece cannot save")


def pack(series: list) -> tuple[dict[str, np.ndarray], list[dict]]:
    """(arrays, records): every field of every SymbolSeries. An array field goes
    end to end into one array with its lengths beside it, everything else into
    the record. The fields are read off the class, so one added later is saved
    too."""
    fields = [f.name for f in dataclasses.fields(vp.SymbolSeries)]
    arrays: dict[str, np.ndarray] = {}
    held = [f for f in fields if any(isinstance(getattr(s, f), np.ndarray) for s in series)]
    for f in held:
        parts = [getattr(s, f) for s in series]
        if any(not isinstance(p, np.ndarray) or p.ndim != 1 for p in parts) \
                or len({p.dtype for p in parts}) != 1:
            raise TypeError(f"the series do not all hold {f!r} as the same kind of array")
        arrays[f] = np.concatenate(parts)
        arrays[f + ".n"] = np.array([len(p) for p in parts], dtype=np.int64)
    return arrays, [{f: getattr(s, f) for f in fields if f not in held} for s in series]


def unpack(arrays, records: list[dict]) -> list:
    """``pack``'s inverse, to the last bit."""
    cut = {}
    for f in [k[:-2] for k in arrays if k.endswith(".n")]:
        parts = np.split(arrays[f], np.cumsum(arrays[f + ".n"])[:-1])
        if len(parts) != len(records) or sum(map(len, parts)) != int(arrays[f + ".n"].sum()):
            raise ValueError(f"{f!r} does not cover every name")
        cut[f] = parts
    out = []
    for i, rec in enumerate(records):
        s = vp.SymbolSeries(**rec, **{f: parts[i] for f, parts in cut.items()})
        s.signals = [(j, sig) for j, sig in s.signals]          # JSON has no tuples
        out.append(s)
    return out


def piece_paths(folder, piece: int) -> tuple[pathlib.Path, pathlib.Path]:
    folder = pathlib.Path(folder)
    return folder / f"piece-{piece:02d}.json", folder / f"piece-{piece:02d}.npz"


def run_piece(doc: dict, piece: int, workers: int = 1) -> tuple[dict, list]:
    """Price and evaluate one piece. Returns (its header, its series)."""
    if not 1 <= piece <= int(doc["pieces"]):
        raise Refused([f"there is no piece {piece} in a run of {doc['pieces']}"])
    t0, series, markets = time.time(), [], {}
    for mk, names in piece_names(doc, piece).items():
        counts = {"priced": 0, "replayed": 0, "signals": 0, "engine_calls": 0,
                  "phase1_minutes": 0.0, "data_sources": {}}
        if names:
            got, counts = vp.price_and_signal(mk, [dict(u) for u in names], doc["period"], workers)
            series += got
        markets[mk] = {"asked": [u["symbol"] for u in names], "counts": counts}
    return {"kind": PIECE_KIND, "schema": SCHEMA, "piece": piece, "of": int(doc["pieces"]),
            "period": doc["period"], "list": doc["digest"], "listed_at": doc["made_at"],
            "commit": code_commit(),
            "ruleset": ruleset(), "made_at": utc_now_iso(), "workers": workers,
            "minutes": round((time.time() - t0) / 60, 2), "markets": markets}, series


def save_piece(folder, head: dict, series: list) -> tuple[pathlib.Path, pathlib.Path]:
    """Write a piece's two files (each swapped in whole). The .json names the
    .npz it belongs to by its digest, so a torn or swapped pair is seen."""
    arrays, records = pack(series)
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    json_path, npz_path = piece_paths(folder, head["piece"])
    npz_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = npz_path.with_suffix(".npz.tmp")
    tmp.write_bytes(buf.getvalue())
    os.replace(tmp, npz_path)
    # Not output.write_json: that turns a NaN into null, and a piece must come
    # back exactly as it went in. No page ever reads this file.
    text = json.dumps({**head, "numbers": hashlib.sha256(buf.getvalue()).hexdigest(),
                       "series": records}, default=_scalar)
    atomic_write(json_path, text)
    return json_path, npz_path


def load_piece(folder, piece: int) -> tuple[dict, list]:
    """(header, series) of a saved piece; ValueError with a plain reason."""
    json_path, npz_path = piece_paths(folder, piece)
    for p in (json_path, npz_path):
        if not p.is_file():
            raise FileNotFoundError(f"is missing ({p.name})")
    try:
        head = json.loads(json_path.read_text(encoding="utf-8"))
        if head.get("kind") != PIECE_KIND or head.get("schema") != SCHEMA:
            raise ValueError("not a full-replay piece of this version")
        raw = npz_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != head["numbers"]:
            raise ValueError(f"{npz_path.name} is not the file it was saved with")
        with np.load(io.BytesIO(raw), allow_pickle=False) as z:
            series = unpack({k: z[k] for k in z.files}, head.pop("series"))
    except Exception as e:  # noqa: BLE001 - whatever is wrong with it, it is unreadable
        raise ValueError(f"cannot be read ({type(e).__name__}: {e})") from e
    return head, series


# ── the pool ─────────────────────────────────────────────────────────────────

def _faults(doc: dict, piece: int, head: dict, series: list) -> list[str]:
    """Why this piece does not belong to this run (empty = it does)."""
    out = []
    for key, want, what in (("piece", piece, "is labelled piece"),
                            ("of", int(doc["pieces"]), "was cut for a run of"),
                            ("list", doc["digest"], "came from another list of names:"),
                            ("listed_at", doc["made_at"], "was cut from another run's list, made"),
                            ("period", doc["period"], "covers another period:"),
                            ("commit", doc["commit"], "was made by another commit:"),
                            ("ruleset", doc["ruleset"], "was made under another ruleset:")):
        if head.get(key) != want or not head.get(key):
            out.append(f"{what} {head.get(key)!r}, not {want!r}")
    if out:                               # another run's names would only repeat the same fault
        return out
    asked = {mk: [u["symbol"] for u in names] for mk, names in piece_names(doc, piece).items()}
    if {mk: m.get("asked") for mk, m in (head.get("markets") or {}).items()} != asked:
        out.append("was not asked for the names the list gives it")
    stray = sorted(f"{s.market} {s.symbol}" for s in series if s.symbol not in asked.get(s.market, ()))
    if stray:
        out.append(f"holds names it was not asked for: {', '.join(stray[:10])}")
    return out


def _sum_sources(parts: list[dict]) -> dict:
    """fetch_market_frames' compact source report, added up over the pieces."""
    out: dict = {}
    for p in parts:
        for k, v in p.items():
            if isinstance(v, dict):
                out[k] = dict(Counter(out.get(k) or {}) + Counter(v))
            elif isinstance(v, int) and not isinstance(v, bool):
                out[k] = out.get(k, 0) + v
            elif v is not None and str(v) not in str(out.get(k) or ""):
                out[k] = f"{out[k]}+{v}" if out.get(k) else v
    return out


def pool(doc: dict, folder) -> tuple[dict, dict]:
    """Every piece, checked and put back together.

    Returns (loaded, block): ``loaded`` = {market: (series in the list's own
    order, coverage)}, exactly what ``run_parity`` would have made itself;
    ``block`` = how the run was cut and what each piece priced. Raises Refused
    with every fault found, not only the first."""
    n, problems, heads, all_series = int(doc["pieces"]), [], {}, []
    here = {"commit": code_commit(), "ruleset": ruleset()}
    for key, value in here.items():
        if value != doc.get(key):
            problems.append(f"this code's {key} is {value!r}, the list's is {doc.get(key)!r}")
    for piece in range(1, n + 1):
        try:
            head, series = load_piece(folder, piece)
        except (OSError, ValueError) as e:
            problems.append(f"piece {piece} of {n} {e}")
            continue
        problems += [f"piece {piece} of {n} {why}" for why in _faults(doc, piece, head, series)]
        heads[piece] = head
        all_series += [(piece, s) for s in series]
    extra = sorted(p.name for p in pathlib.Path(folder).glob("piece-*.json")
                   if p not in {piece_paths(folder, k)[0] for k in range(1, n + 1)})
    if extra:
        problems.append(f"{', '.join(extra)}: not a piece of this run of {n}")
    seen: dict[tuple, list[int]] = {}
    for piece, s in all_series:
        seen.setdefault((s.market, s.symbol), []).append(piece)
    twice = [(k, where) for k, where in sorted(seen.items()) if len(where) > 1]
    problems += [f"{mk} {sym} turns up {len(where)} times (piece {' and '.join(map(str, where))})"
                 for (mk, sym), where in twice[:10]]
    if len(twice) > 10:
        problems.append(f"{len(twice) - 10} more names turn up more than once")
    if problems:
        raise Refused(problems)

    loaded = {}
    for mk, listed in doc["markets"].items():
        place = {u["symbol"]: i for i, u in enumerate(listed["names"])}
        series = sorted((s for _, s in all_series if s.market == mk), key=lambda s: place[s.symbol])
        counts = [heads[p]["markets"][mk]["counts"] for p in sorted(heads)]
        total = {k: sum(c[k] for c in counts)
                 for k in ("priced", "replayed", "signals", "engine_calls")}
        total["phase1_minutes"] = round(sum(c["phase1_minutes"] for c in counts), 2)
        total["data_sources"] = _sum_sources([c["data_sources"] for c in counts])
        loaded[mk] = (series, vp.coverage_entry(listed["facts"], total))
    return loaded, {**pieces_block(doc, heads), "bars_end": bars_end(all_series)}


def bars_end(all_series: list[tuple]) -> dict[str, dict[str, list[int]]]:
    """{market: {newest bar's date: [pieces whose names reach it and no further]}}.
    One date a market is a run whose pieces were priced on the same day."""
    newest: dict[tuple, int] = {}
    for piece, s in all_series:
        if len(s.days):
            key = (s.market, piece)
            newest[key] = max(newest.get(key, int(s.days[-1])), int(s.days[-1]))
    out: dict[str, dict[str, list[int]]] = {}
    for (mk, piece), day in sorted(newest.items()):
        out.setdefault(mk, {}).setdefault((vp._EPOCH + dt.timedelta(days=day)).isoformat(), []).append(piece)
    return {mk: dict(sorted(ends.items())) for mk, ends in out.items()}


def thin_markets(head: dict) -> list[dict]:
    """The markets a piece priced under the floor (a market it asked nothing in
    cannot be thin)."""
    out = []
    for mk, m in head["markets"].items():
        asked, priced = len(m["asked"]), int(m["counts"]["priced"])
        floor = float(config.VIVEK_PARITY_PIECE_MIN_PRICED.get(mk, 0))
        if asked and priced < floor * asked:
            out.append({"piece": head["piece"], "market": mk, "priced": priced, "asked": asked,
                        "floor": floor})
    return out


def pieces_block(doc: dict, heads: dict[int, dict]) -> dict:
    """The report's own record of how it was put together."""
    rows = [{"piece": p, "minutes": h["minutes"], "workers": h["workers"],
             "priced": {mk: int(m["counts"]["priced"]) for mk, m in h["markets"].items()},
             "asked": {mk: len(m["asked"]) for mk, m in h["markets"].items()}}
            for p, h in sorted(heads.items())]
    return {"of": int(doc["pieces"]), "listed_at": doc["made_at"], "list": doc["digest"],
            "commit": doc["commit"], "ruleset": doc["ruleset"],
            "priced": sum(sum(r["priced"].values()) for r in rows),
            "asked": sum(sum(r["asked"].values()) for r in rows),
            "runner_minutes": round(sum(r["minutes"] for r in rows), 2),
            "longest_minutes": max(r["minutes"] for r in rows),
            "thin": [t for p in sorted(heads) for t in thin_markets(heads[p])], "pieces": rows}


def thin_line(t: dict) -> str:
    return (f"piece {t['piece']} got prices for only {t['priced']} of the {t['asked']} {t['market']} "
            f"names it asked for ({100 * t['priced'] / t['asked']:.0f}%, under the "
            f"{100 * t['floor']:.0f}% line)")


def pieces_lines(block: dict) -> list[str]:
    """The header's lines: how the run was cut, and what each piece priced."""
    out = [f"- **LOW PRICES**: {thin_line(t)}. The names it missed are in no figure below: re-run "
           "that piece's job on the run's page (the pool follows by itself) before reading a verdict."
           for t in block["thin"]]
    ends = block["bars_end"]
    out += [f"- **PRICED ON DIFFERENT DAYS**: {mk} bars end on " + ", ".join(
                f"{day} in piece{'s' if len(ps) > 1 else ''} {', '.join(map(str, ps))}"
                for day, ps in days.items())
            + ". The later ones carry extra days, so the last trades of the run are not all marked on "
              "the same day." for mk, days in ends.items() if len(days) > 1]
    asked, rules = block["asked"], block["ruleset"]
    out.append(f"- in pieces: {len(block['pieces'])} of {block['of']} pooled from one list made "
               f"{block['listed_at']} (commit {block['commit']}, ruleset {rules['cycle']} "
               f"{rules['digest'][:8]}); prices for {block['priced']} of {asked} names "
               f"({100 * block['priced'] / max(asked, 1):.1f}%); {block['runner_minutes']} "
               f"runner-minutes in all, the longest piece {block['longest_minutes']}")
    out.append("- newest bar: " + ", ".join(f"{mk} {max(days)}" for mk, days in ends.items()))
    out.append("- priced of asked, piece by piece: " + "; ".join(
        f"{r['piece']}: " + ", ".join(f"{mk} {r['priced'][mk]}/{r['asked'][mk]}" for mk in r["asked"])
        for r in block["pieces"]))
    return out


def pooled_report(doc: dict, folder, summary_dir=None) -> dict:
    """The whole report: the pooled pieces through ``run_parity``."""
    loaded, block = pool(doc, folder)
    for t in block["thin"]:
        print(f"::warning::full replay: {thin_line(t)}", flush=True)
    report = vp.run_parity(list(doc["markets"]), None, doc["period"], tag=TAG,
                           workers=max(r["workers"] for r in block["pieces"]),
                           summary_dir=summary_dir, loaded=loaded, halves=True)
    report["pieces"] = block
    return report


# ── command line ─────────────────────────────────────────────────────────────

def _cmd_plan(a) -> None:
    from .universe import _CACHE_MIN
    pieces = pieces_for(a.market, a.period, a.pieces)
    markets = list(config.MARKETS) if a.market == "all" else [a.market]
    doc = make_list(markets, a.period, pieces)
    # A directory that will not answer leaves the last good full list, and with
    # that unreadable too a short bundled one (99 NASDAQ names, 60 coins). That
    # is not "every name", so the run stops before it costs anything. The coin
    # floor of the list cache (40) would let the 60 through, hence its own.
    floor = {**_CACHE_MIN, "crypto": max(_CACHE_MIN.get("crypto", 0), config.CRYPTO_UNIVERSE_SIZE // 2)}
    short = [f"{mk}: only {len(b['names'])} names came back; that is a fallback list, not the market"
             for mk, b in doc["markets"].items() if len(b["names"]) < floor.get(mk, 0)]
    if short:
        raise Refused(short)
    atomic_write(pathlib.Path(a.out), json.dumps(doc))
    for mk, b in doc["markets"].items():
        f = b["facts"]
        gone = (f.get("product_rule") or {}).get("universe_removed", 0)
        print(f"{mk}: {len(b['names'])} names ({gone} listed products left out; sectors "
              f"{f['sectors']['named']}/{f['sectors']['total']} named)")
    print(f"{sum(len(b['names']) for b in doc['markets'].values())} names, {a.period}, "
          f"{pieces} pieces; list {doc['digest']}, commit {doc['commit']}, "
          f"ruleset {doc['ruleset']['cycle']} {doc['ruleset']['digest']}")
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as fh:
            fh.write(f"pieces={json.dumps(list(range(1, pieces + 1)))}\ncount={pieces}\n")


def _cmd_piece(a) -> None:
    doc = read_list(a.universe)
    workers = a.workers if a.workers > 0 else vp.default_workers()
    head, series = run_piece(doc, a.piece, workers)
    for mk, m in head["markets"].items():
        print(f"piece {a.piece} of {head['of']}: {mk} {m['counts']['priced']} of {len(m['asked'])} "
              f"priced, {m['counts']['replayed']} replayed, {m['counts']['signals']} signal bars, "
              f"{m['counts']['engine_calls']} engine calls")
    # Nothing at all from a market is an outage, not a thin download: stop here
    # so that re-running the failed jobs asks again. Not over one or two names:
    # a coin nobody lists would then fail its piece for ever.
    dead = [mk for mk, m in head["markets"].items()
            if len(m["asked"]) >= config.VIVEK_PARITY_PIECE_DEAD_FROM and not m["counts"]["priced"]]
    if dead:
        raise Refused([f"piece {a.piece} got no price at all for {mk}: run it again" for mk in dead])
    for t in thin_markets(head):
        print(f"::warning::full replay: {thin_line(t)}", flush=True)
    paths = save_piece(a.out, head, series)
    print(f"saved {', '.join(f'{p.name} ({p.stat().st_size / 1e6:.1f} MB)' for p in paths)} "
          f"after {head['minutes']} min on {workers} workers")


def _cmd_pool(a) -> None:
    from .vivek_backtest import set_fx_path
    doc = read_list(a.universe)
    set_fx_path(a.out)                                  # fx.json sits beside the report
    report = pooled_report(doc, a.pieces, a.summary_dir)
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    output.write_json(out, report)
    vp.print_parity(report)                             # every table, in the log
    if a.summary_md:
        with open(a.summary_md, "a", encoding="utf-8") as fh:
            fh.write(vp.summary_markdown(report) + "\n")
    print(f"\nwrote {out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The full-size decision replay, in pieces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="write the one list every piece reads")
    p.add_argument("--market", default="all", help="all or one market")
    p.add_argument("--period", default=config.VIVEK_PARITY_DEFAULT_PERIOD)
    p.add_argument("--pieces", default="auto", help="auto (the table in config) or an allowed count")
    p.add_argument("--out", required=True)
    p.add_argument("--github-output", default=None, help="append pieces=[...] and count= here")
    p.set_defaults(run=_cmd_plan)
    p = sub.add_parser("piece", help="price and evaluate one piece")
    p.add_argument("--universe", required=True)
    p.add_argument("--piece", type=int, required=True, help="counted from 1")
    p.add_argument("--workers", type=int, default=0, help="0 = every CPU")
    p.add_argument("--out", required=True, help="folder for the piece's two files")
    p.set_defaults(run=_cmd_piece)
    p = sub.add_parser("pool", help="put the pieces together and report")
    p.add_argument("--universe", required=True)
    p.add_argument("--pieces", required=True, help="folder holding every piece")
    p.add_argument("--out", required=True)
    p.add_argument("--summary-md", default=None, help="APPEND the tables to this file")
    p.add_argument("--summary-dir", default=None, help="also write summary.json + inputs.json here")
    p.set_defaults(run=_cmd_pool)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # As vivek_backtest.main: a replayed trade's TP hits are not the live book's.
    logging.getLogger("vivek_bot").setLevel(logging.WARNING)
    try:
        a.run(a)
    except Refused as e:
        # The run's page shows only the ::error:: line, so the reasons go in it.
        why = " ".join("; ".join(e.problems[:3]).split())
        more = f"; and {len(e.problems) - 3} more" if len(e.problems) > 3 else ""
        print(f"::error::full replay {a.cmd}: {len(e.problems)} problem(s), nothing reported: "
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
