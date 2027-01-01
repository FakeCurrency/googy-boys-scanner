"""The one word beside a ticker: GOLD, COPPER, FINANCIALS (owner, 2027-01-01).

DISPLAY ONLY. The pages read the published file; nothing that grades, sizes,
caps or trades may import this module or name its files, and it reads no rule
of the bot's and never touches the sector map the bot's 6-per-sector limit
counts on (tests/test_sector_labels.py, both ways).

Three files, ONE WRITER EACH:

  data/sector_labels.json         the table, checked by hand: one line a name.
                                  Changed in a pull request, NEVER by a
                                  workflow: scripts/push_paths.sh puts back a
                                  run's own copy of every path the run lists,
                                  changed or not, so a hand edit merged while
                                  a scan was running would be undone.
  data/sector_labels_new.json     the listings that are not in the table yet,
                                  each with a label worked out by rule. Written
                                  by scan.yml only. A name added to the table
                                  leaves this file by itself.
  public/data/sector_labels.json  what the pages read (public/js/sector-label.js):
                                  the two together, label -> tickers, and the
                                  exchange sector each word belongs under.
                                  Written only when its words change.

A line of the table: "asx:BHM": {"label", "also", "name", "why"}. `also` is what
else a miner digs, for the tooltip; `why` is the fact its main one rests on, for
whoever is asked about it later. Neither is needed.

    python -m scanner.sector_labels              # label what is new, publish
    python -m scanner.sector_labels --offline    # the same, asking Yahoo nothing
    python -m scanner.sector_labels --check      # write nothing: list what is new or renamed
    python -m scanner.sector_labels --format     # after a hand edit: sort the table, one line a name
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import time

from . import config, output
from .journal_common import atomic_write

ROOT = pathlib.Path(__file__).resolve().parents[1]
TABLE_FILE = ROOT / "data" / "sector_labels.json"
NEW_FILE = ROOT / "data" / "sector_labels_new.json"
PUBLIC_FILE = ROOT / "public" / "data" / "sector_labels.json"
LISTS_DIR = ROOT / "data" / "universe_cache"

# How a label in NEW_FILE was reached, best first. The last two are worked out
# again each run, because the exchange files a new listing under "Class Pend"
# for its first weeks and Yahoo's profile of one is often empty.
_WEAK = ("group", "none")

_WORDS = tuple((label, re.compile(rf"\b(?:{pat})\b", re.IGNORECASE))
               for label, pat in config.SECTOR_LABEL_WORDS)


# ── reading ──────────────────────────────────────────────────────────────────

def _read(path: pathlib.Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name} is not a table")
    return doc


def load_table() -> dict[str, dict]:
    """{"asx:BHM": {"label", "also", "name"}}. Raises when it cannot be read or
    is empty: with no table there is nothing worth publishing."""
    table = _read(TABLE_FILE)
    if not table:
        raise ValueError(f"{TABLE_FILE.name} is empty")
    return table


def load_new() -> dict[str, dict]:
    """The listings labelled by rule so far; {} when there are none or the file
    cannot be read (every one of them can be worked out again)."""
    try:
        whole = {"label", "by", "name", "group"}
        return {k: v for k, v in _read(NEW_FILE).items() if isinstance(v, dict) and whole <= set(v)}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print(f"  sector labels: WARNING {NEW_FILE.name} unreadable ({type(e).__name__}) - starting it again")
        return {}


def listed() -> dict[str, dict]:
    """{"asx:BHM": {"name", "group", "yf"}} off the saved lists of each market."""
    out: dict[str, dict] = {}
    for market in config.SECTOR_LABEL_MARKETS:
        for row in _read(LISTS_DIR / f"{market}.json").get("items") or []:
            sym = str(row.get("symbol") or "").strip().upper()
            if sym:
                out[f"{market}:{sym}"] = {"name": str(row.get("name") or sym), "yf": str(row.get("yf") or sym),
                                          "group": str(row.get("sector") or "").strip()}
    return out


# ── the rule for a name nobody has labelled ──────────────────────────────────

def words(text: str) -> list[str]:
    """Every label a text names, in the order it names them."""
    hits = sorted((m.start(), label) for label, rx in _WORDS if (m := rx.search(text or "")))
    return [label for _, label in hits]


def issuer(name: str) -> str:
    """The company behind a listed line: NASDAQ writes "Meta Platforms, Inc. -
    Class A Common Stock" and files its notes and preferred shares the same way."""
    return re.sub(r"[^a-z0-9]+", " ", name.split(" - ", 1)[0].lower()).strip()


def rule(name: str, group: str, profile: dict | None = None) -> tuple[str, str]:
    """(label, how it was reached) for one listing nobody has labelled.

    A metal is named only where the evidence earned it: on the 915 ASX names of
    these groups labelled by hand (1 Jan 2027) a metal in the company's name was
    right 91 times in 100, Yahoo's industry where its own description names the
    same metal first 91, a description that names one metal and no other 87, and
    the first of three or more only 49. Otherwise the broad word: MINING is never
    the wrong metal. "none" = nothing says, so the pages print no word."""
    p = profile or {}
    sector, industry = str(p.get("sector") or "").lower(), str(p.get("industry") or "").lower()
    broad = config.SECTOR_LABEL_GROUPS.get(group.lower(), "")
    by_industry = config.SECTOR_LABEL_INDUSTRIES.get(industry, "")
    if re.search(r"\bETF\b", name, re.IGNORECASE):       # the exchange files these with every other fund
        return "ETF", "name"
    if (group or sector).lower() in config.SECTOR_LABEL_DIG_GROUPS:
        in_name = words(name)
        if in_name:
            return in_name[0], "name"
        said = words(str(p.get("about") or "").replace(name, " "))
        if by_industry == "MINING":
            return (said[0] if len(said) == 1 else "MINING"), "yahoo"
        # A shop still waiting for its group is read by its industry alone, whatever metal its description sells.
        if by_industry and (broad or config.SECTOR_LABEL_HOMES[by_industry] in ("materials", "energy")):
            return (by_industry if not said or said[0] == by_industry else broad or "MINING"), "yahoo"
    told = by_industry or config.SECTOR_LABEL_GROUPS.get(sector, "")
    if told:
        return told, "yahoo"
    return (broad, "group") if broad else ("", "none")


def ask(yf_symbol: str) -> tuple[dict, str]:
    """(profile, outcome): one company profile from Yahoo, "ok", "none" (it
    answered and knows nothing of the company) or "failed" (it did not answer)."""
    try:
        import yfinance as yf
        info = yf.Ticker(yf_symbol).get_info() or {}
    except Exception:  # noqa: BLE001 - a label is never worth a failed run
        return {}, "failed"
    got = {"sector": str(info.get("sector") or "").strip(), "industry": str(info.get("industry") or "").strip(),
           "about": str(info.get("longBusinessSummary") or "")}
    return got, ("ok" if got["industry"] or got["sector"] else "none")


def _wants_profile(row: dict, entry: dict, today: dt.date) -> bool:
    """Worth a question: nothing better than its group is known, its group is
    one a profile adds to (or it has none), and it was not asked in the last week."""
    if entry["by"] not in _WEAK or (row["group"] and row["group"].lower() not in config.SECTOR_LABEL_DIG_GROUPS):
        return False
    try:
        return (today - dt.date.fromisoformat(entry.get("asked") or "")).days >= config.SECTOR_LABEL_REASK_DAYS
    except ValueError:
        return True


def by_rule(table: dict, new: dict, rows: dict) -> dict:
    """NEW_FILE's next content with nobody asked: the listings that are not in
    the table, each with the best word its name, company and group give."""
    owners: dict[str, str] = {}
    for key, entry in table.items():
        owners.setdefault(f"{key.split(':')[0]}:{issuer(entry.get('name') or '')}", entry["label"])
    out = {k: dict(v) for k, v in new.items() if k not in table}
    for key, row in rows.items():
        if key in table:
            continue
        was = out.get(key)
        own = owners.get(f"{key.split(':')[0]}:{issuer(row['name'])}")      # another line of a company on the table: its word
        label, by = (own, "company") if own else rule(row["name"], row["group"])
        if was and by in _WEAK and was["by"] not in (*_WEAK, "name") and issuer(was["name"]) == issuer(row["name"]):
            label, by = was["label"], was["by"]      # the same company: what Yahoo, or its own line, said still stands
        out[key] = {"label": label, "by": by, "name": row["name"], "group": row["group"],
                    **{k: was[k] for k in ("asked", "tried") if was and was.get(k)}}
    return out


def with_yahoo(new: dict, rows: dict, today: dt.date, ask_max: int) -> tuple[dict, dict]:
    """(NEW_FILE's next content, the counts) after at most `ask_max` questions,
    the longest waiting first. Two refusals, or SECTOR_LABEL_ASK_BUDGET_S gone,
    end the run's questions, and a name refused today goes to the back, so one
    Yahoo never answers blocks nobody."""
    out = {k: dict(v) for k, v in new.items()}
    due = sorted((e.get("tried") or "", e.get("asked") or "", k) for k, e in out.items()
                 if k in rows and _wants_profile(rows[k], e, today))
    asked = failed = 0
    began = time.monotonic()
    for _, _, key in due[:max(0, ask_max)]:
        if asked:
            if time.monotonic() - began > config.SECTOR_LABEL_ASK_BUDGET_S:
                break
            time.sleep(config.SECTOR_LABEL_ASK_PACE_S)
        profile, outcome = ask(rows[key]["yf"])
        asked += 1
        if outcome == "failed":
            failed += 1
            out[key]["tried"] = today.isoformat()
            if failed >= 2:
                break
            continue
        label, by = rule(rows[key]["name"], rows[key]["group"], profile)
        out[key].update(label=label, by=by, asked=today.isoformat())
        out[key].pop("tried", None)
    return out, {"new": len(out), "asked": asked, "failed": failed, "waiting": max(0, len(due) - asked),
                 "blank": sum(1 for e in out.values() if not e["label"])}


# ── writing ──────────────────────────────────────────────────────────────────

def table_text(table: dict) -> str:
    """The hand table as it is committed: one line a name, sorted, so a changed
    label is a one-line diff with the company's name on it."""
    lines = (f"{json.dumps(k)}: {output.dumps(table[k], indent=None, ensure_ascii=False)}" for k in sorted(table))
    return "{\n" + ",\n".join(lines) + "\n}\n"


def payload(table: dict, new: dict) -> dict:
    """What the pages read, without its date: {labels: {market: {label: "AAA BBB"}},
    also: {market: {ticker: "lead, zinc"}}, homes: {label: "materials"}}. The table
    wins over the new file. A name with no label is not in it: the page prints no word."""
    labels: dict = {m: {} for m in config.SECTOR_LABEL_MARKETS}
    also: dict = {m: {} for m in config.SECTOR_LABEL_MARKETS}
    for key, entry in sorted({**new, **table}.items()):
        market, sym = key.split(":", 1)
        if market not in labels or entry.get("label") not in config.SECTOR_LABELS:
            continue
        labels[market].setdefault(entry["label"], []).append(sym)
        if entry.get("also"):
            also[market][sym] = ", ".join(entry["also"])
    return {"labels": {m: {w: " ".join(got[w]) for w in config.SECTOR_LABELS if w in got}
                       for m, got in labels.items()},
            "also": also, "homes": {w: config.SECTOR_LABEL_HOMES[w] for w in config.SECTOR_LABELS}}


def publish(table: dict, new: dict, today: dt.date) -> bool:
    """Write PUBLIC_FILE if its words changed. True when it was written."""
    body = payload(table, new)
    try:
        was = _read(PUBLIC_FILE)
        was.pop("updated", None)
    except (OSError, ValueError):
        was = None
    if was == body:
        return False
    output.write_json(PUBLIC_FILE, {"updated": today.isoformat(), **body}, indent=1, newline=True)
    return True


def _save(table: dict, was: dict, now: dict, today: dt.date) -> bool:
    if now != was:
        output.write_json(NEW_FILE, now, indent=1, sort_keys=True, newline=True)
    return publish(table, now, today)


def refresh(ask_max: int | None = None, today: dt.date | None = None) -> dict:
    """One run: label what is new, keep it, publish. Returns the counts. What
    the rule knows is saved BEFORE Yahoo is asked, so a run cut off while it
    waits on Yahoo has still published."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    table, new, rows = load_table(), load_new(), listed()
    ruled = by_rule(table, new, rows)
    wrote = _save(table, new, ruled, today)
    after, counts = with_yahoo(ruled, rows, today, config.SECTOR_LABEL_ASK_MAX if ask_max is None else ask_max)
    wrote = _save(table, ruled, after, today) or wrote
    return {**counts, "table": len(table), "published": wrote}


def check() -> list[str]:
    """What a person should look at, one line each. Writes nothing."""
    table, new, rows = load_table(), load_new(), listed()
    out = [f"new      {k}  {e['label'] or '(none)'} by {e['by']}  {e['name']}" for k, e in sorted(new.items())]
    out += [f"renamed  {k}  {table[k]['label']}  was {table[k].get('name')!r}, now {rows[k]['name']!r}"
            for k in sorted(table) if k in rows and issuer(str(table[k].get("name") or "")) != issuer(rows[k]["name"])]
    return [line.encode("ascii", "backslashreplace").decode("ascii") for line in out]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One word beside each ticker (display only)")
    ap.add_argument("--offline", action="store_true", help="ask Yahoo nothing")
    ap.add_argument("--check", action="store_true", help="write nothing: list what is new or renamed")
    ap.add_argument("--format", action="store_true", help="rewrite the hand table sorted, one line a name")
    args = ap.parse_args(argv)
    try:
        if args.check:
            print("\n".join(check()) or "nothing to look at")
            return 0
        if args.format:
            atomic_write(TABLE_FILE, table_text(load_table()), newline="\n")
        c = refresh(ask_max=0 if args.offline or args.format else None)
    except Exception as e:  # noqa: BLE001 - whatever broke, the last published labels stand
        why = f"{type(e).__name__}: {e}".encode("ascii", "backslashreplace").decode("ascii")
        print(f"  sector labels: WARNING not refreshed ({why}) - the last published labels stand")
        return 1
    print(f"  sector labels: {c['table']} by hand, {c['new']} by rule ({c['blank']} with no word yet); "
          f"asked Yahoo {c['asked']}, failed {c['failed']}, waiting {c['waiting']}; "
          f"{'published' if c['published'] else 'nothing changed'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
