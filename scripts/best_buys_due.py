"""Which Best buys market is DUE -- the gate at the top of best_buys.yml.

Best buys is a report-only watchlist of daily-bar setups for the ASX and
NASDAQ, one market a run, after that market's close. Which market a wake-up
screens is decided by the DATA, never by which cron fired: GitHub's scheduler
drops crons without a trace (2026-09-23: almost no scheduled run repo-wide for
three hours), so every wake-up asks the same question -- "is this market's
published list older than the close it owes?" -- and the first one to arrive
does the work. The rest find nothing due and stop in seconds.

THE WINDOW, per market: from its BAR-FINAL instant on a weekday
(config.BAR_FINAL, the repo's one table: ASX 16:40 Sydney, NASDAQ 16:30 New
York) until the NEXT session opens (config.VIVEK_JOURNAL_SESSION). Never
inside a session: the screen drops a bar that is still forming, so a run
during trading would publish yesterday's bars as the file that owes today's
close. If a whole window is missed the market waits for the next close; the
page's own stamp says how old the list is. Exchange holidays are not modelled
here: a holiday weekday reads as a session, the run finds no newer bar and
publishes the same list again with a new stamp.

ONE market per run, the one whose due instant is NEWEST, so a market that
keeps failing (its `generated_at` never moves, so it stays due) cannot starve
one that has just become due.

STDLIB ONLY, and pinned (tests/test_best_buys_due.py): it runs on the runner's
own python3 BEFORE `pip install`, so a no-op wake-up costs a checkout and a
second. It imports scanner.config (constants only) and the stdlib-only
scripts/_marketclock.py, nothing else, and never the lens package itself
(that one imports pandas).

Deleted with the lens: `git rm scripts/best_buys_due.py
tests/test_best_buys_due.py` alongside `scanner/best_buys`.

    python3 scripts/best_buys_due.py --dir DIR [--now 2026-12-28T07:00:00Z]

DIR holds <market>.json as committed on main. Prints one ASCII line per market
and writes `market=<name or empty>` to $GITHUB_OUTPUT when that is set.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner import config as scfg  # noqa: E402
from scripts import _marketclock as clock  # noqa: E402

MARKETS: Tuple[str, ...] = tuple(scfg.BEST_BUYS_MARKETS)
WEEKDAYS = frozenset(range(5))   # Mon..Fri; exchange holidays are not modelled
UTC = dt.timezone.utc


def _tz(market: str):
    return ZoneInfo(scfg.MARKETS[market].timezone)


def due_point(market: str, now: dt.datetime) -> dt.datetime:
    """The latest instant <= now after which `market` owes a fresh list."""
    return clock.latest_weekday_at(now, *scfg.BAR_FINAL[market])


def next_open(market: str, after: dt.datetime) -> dt.datetime:
    """The first session open strictly after `after`."""
    open_h, open_m = scfg.VIVEK_JOURNAL_SESSION[market][:2]
    tz = _tz(market)
    start = after.astimezone(tz).date()
    for fwd in range(8):
        day = start + dt.timedelta(days=fwd)
        if day.weekday() not in WEEKDAYS:
            continue
        o = dt.datetime.combine(day, dt.time(open_h, open_m), tzinfo=tz)
        if o > after:
            return o
    raise AssertionError("no weekday in the next eight days")  # unreachable


def parse_stamp(value) -> Optional[dt.datetime]:
    """A published `generated_at`, or None when absent or unreadable.

    None counts as DUE: a missing or corrupt file is the one that most needs
    rewriting. A naive stamp is read as UTC, which is what run.py writes.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def status(market: str, generated_at: Optional[dt.datetime],
           now: dt.datetime) -> Tuple[bool, dt.datetime, str]:
    """(due, due_point, one-line reason)."""
    point = due_point(market, now)
    if generated_at is not None and generated_at >= point:
        return False, point, "fresh"
    if now >= next_open(market, point):
        return False, point, "session open - a forming bar would be screened; waits for the next close"
    if generated_at is None:
        return True, point, "no readable file on main"
    return True, point, "file predates the close it owes"


def pick(stamps: Dict[str, Optional[dt.datetime]],
         now: dt.datetime) -> Tuple[Optional[str], List[str]]:
    """The market to screen now (newest due instant first), plus a report."""
    lines, due = [], []
    for order, market in enumerate(MARKETS):
        stamp = stamps.get(market)
        is_due, point, why = status(market, stamp, now)
        seen = stamp.astimezone(UTC).strftime("%Y-%m-%d %H:%MZ") if stamp else "none"
        lines.append(f"{market:<7} {'DUE ' if is_due else 'skip'} "
                     f"owes {point.astimezone(UTC):%Y-%m-%d %H:%MZ} "
                     f"file {seen} - {why}")
        if is_due:
            due.append((point, -order, market))
    chosen = max(due)[2] if due else None
    lines.append(f"picked: {chosen or 'nothing due'}")
    return chosen, lines


def read_stamps(directory: pathlib.Path) -> Dict[str, Optional[dt.datetime]]:
    stamps: Dict[str, Optional[dt.datetime]] = {}
    for market in MARKETS:
        try:
            doc = json.loads((directory / f"{market}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        stamps[market] = parse_stamp(doc.get("generated_at") if isinstance(doc, dict) else None)
    return stamps


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", required=True, type=pathlib.Path,
                    help="directory holding <market>.json as committed on main")
    ap.add_argument("--now", default=None, help="ISO instant (tests); default: the clock")
    args = ap.parse_args(argv)

    now = parse_stamp(args.now) if args.now else dt.datetime.now(UTC)
    if now is None:
        ap.error(f"unreadable --now {args.now!r}")
    chosen, lines = pick(read_stamps(args.dir), now)
    print("\n".join(lines))

    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"market={chosen or ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
