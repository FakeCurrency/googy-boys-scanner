"""The index dip rule, part one: SPY from 2008 to 2018, where it can only fail.
(29 Dec 2026, his "Yes to all"; docs/DECISIONS_2026-10-14.md, "29 Dec 2026: the
wide search, and the three things he said yes to", section D)

    python3 scripts/dip_rule_check.py --report R.md --json R.json [--bars-out bars.csv]

It downloads SPY's daily bars through the scanner's own download
(scanner.data.download: Yahoo, prices adjusted for splits and dividends), hands
them to scanner/dip_rule.py, and prints what that says. The rule, the opponent
and the answer are all in that module; this file only fetches, prints and saves.
Every bar after config.DIP_RULE_CUT_OFF is cut off there before anything is
worked out. REPORT ONLY: it writes where it is told to and nowhere else, and no
trade rule, grade, gate, page or book row reads any of it.

THE LAST LINE is exactly one of
    DIP RULE CHECK: FAILED                 the rule is dropped, and not tried again
    DIP RULE CHECK: NOT FAILED             that starts part two and says nothing else
    DIP RULE CHECK: COULD NOT CHECK (...)  the bars are not the ones asked for; nothing was worked out
    DIP RULE CHECK: COULD NOT FETCH (...)  no bars came
and the exit code is 0 for all four. Only a crash is a red run. These years are in
print, so there is no better answer than NOT FAILED here.

Before the last line the log holds every trade (entry, exit, sessions held, return
after costs) between @@BEGIN and @@END, so a second copy can be laid beside it.
--bars-out saves the bars the rule saw (date, open, close), because Yahoo re-bases
every adjusted price with each later dividend: a later download differs in the
last digits, and the saved bars are what this run was marked on.

The download's own chatter is turned down to errors: its warnings name its two
rounds by a word this report must not print.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner import config, dip_rule  # noqa: E402


def fetch_bars():
    """The fund's daily frame as the scanner's own download returns it, or None."""
    from scanner import data
    chatter = logging.getLogger("scanner.data")
    before = chatter.level
    chatter.setLevel(logging.ERROR)
    try:
        frames = data.download([config.DIP_RULE_SYMBOL], period=config.DIP_RULE_PERIOD)
    finally:
        chatter.setLevel(before)
    return frames.get(config.DIP_RULE_SYMBOL)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="The index dip rule on 2008 to 2018: it can fail here, nothing else.")
    p.add_argument("--report", required=True, help="where the report (markdown) is written")
    p.add_argument("--json", required=True, help="where the figures are written")
    p.add_argument("--bars-out", default=None, help="where the bars the rule saw are written (csv)")
    return p


def _clean(value):
    """JSON has no NaN: a figure that could not be worked out is null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def _write(path: str, text: str) -> None:
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="ascii")


def _save_bars(path: str, frame) -> int:
    bars, _ = dip_rule.prepare(frame, first=dip_rule._day(config.DIP_RULE_BARS_FROM),
                               last=dip_rule._day(config.DIP_RULE_CUT_OFF), edge_days=config.DIP_RULE_EDGE_DAYS)
    if bars is None:
        return 0
    rows = ["date,open,close"] + [f"{d.isoformat()},{o!r},{c!r}" for d, o, c in
                                  zip(bars.dates, bars.open.tolist(), bars.close.tolist())]
    _write(path, "\n".join(rows) + "\n")
    return len(bars.dates)


def main(argv=None, *, fetch=None, out=None) -> int:
    args = parser().parse_args(argv)
    say = out or (lambda text: print(text, flush=True))
    say(f"index dip rule, part one: {config.DIP_RULE_SYMBOL}, signals {config.DIP_RULE_SIGNALS_FROM} "
        f"to {config.DIP_RULE_CUT_OFF}")
    frame, why = None, ""
    try:
        frame = (fetch or fetch_bars)()
    except Exception as exc:                # described by its type, never by its own text
        why = f"the download stopped: {type(exc).__name__}"
    if frame is None or not len(frame):
        why = why or "no bars came back"
        last = dip_rule.last_line(dip_rule.COULD_NOT_FETCH, why)
        text = ("# Index dip rule, part one\n\nNo bars came, so nothing was looked at: " + why + ".\n\n" + last + "\n")
        _write(args.report, text)
        _write(args.json, json.dumps({"answer": dip_rule.COULD_NOT_FETCH, "reason": why}, indent=1) + "\n")
        say(text.rstrip("\n"))
        return 0
    say(f"downloaded {len(frame)} daily bars (adjusted for splits and dividends); the cut-off is applied first")
    result = dip_rule.check(frame)
    text = dip_rule.render(result)
    _write(args.report, text)
    _write(args.json, json.dumps(_clean(result), indent=1) + "\n")
    if args.bars_out:
        say(f"saved the {_save_bars(args.bars_out, frame)} bars the rule saw")
    say(text.rstrip("\n"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
