"""The second marking program for Viv's blind chart test (docs/DECISIONS_2026-10-14.md, 25 Dec 2026).

The page marks the test itself. This says the same thing from the rules' text and not from the page's code, so
that no slip in the page can decide the answer. Run it only AFTER the page has shown him the result (rule 9).

    python3 scripts/research/blind_test_marker.py --answers answers.txt --sealed-a sealed-a.json [--sealed-b sealed-b.json] [--rounds 6]

answers.txt holds the page's saved rounds, one JSON object a line, {"id": "r1", "data": {"v": {"0": {"a": 3}, ...}}}
(the artifact's `answers` collection as db_list saves it; other lines are skipped). --sealed-b is for a second
set, asked for after a hint. Test two (26 Dec): --answers answers.txt --test2 s1.json ... s8.json. --rounds is how many full rounds of the first set he did (3 to 6). Stdlib only,
reads files, writes nothing. Its shuffles are its own, so its luck differs from the page's by their noise:
about 0.002 in the middle, 0.0004 near 1 in 100.
"""
import argparse
import base64
import json
import random
import sys
from operator import mul

SEED, SHUFFLES, ROUND, SET = 20261225, 100_000, 60, 360


def unscramble(text):
    """The sealed file: JSON under one byte a step (the top one) of the mulberry32 stream of the seed."""
    raw, a, mask = bytearray(base64.b64decode(text)), SEED, 0xFFFFFFFF
    for i in range(len(raw)):
        a = (a + 0x6D2B79F5) & mask
        t = ((a ^ (a >> 15)) * (a | 1)) & mask
        t = (t ^ (t + (((t ^ (t >> 7)) * (t | 61)) & mask))) & mask
        raw[i] ^= ((t ^ (t >> 14)) & mask) >> 24
    return json.loads(raw.decode())


def read_answers(lines):
    """{place 0..719: (answer 1..4, knows the share)} from the saved rounds."""
    out = {}
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        rows = row if isinstance(row, list) else [row]
        for r in rows:
            saved = r.get("data", {}).get("v") if isinstance(r, dict) else None
            for place, tap in (saved or {}).items():
                out[int(place)] = (int(tap["a"]), bool(tap.get("k")))
    return out


def counted(sealed, answers, start, rounds):
    """Rule 4: a chart's first showing only, no share he knows (on either showing), full rounds only."""
    pos, first, known = sealed["pos"], {}, set()
    for i, chart in enumerate(pos):
        if answers.get(start + i, (0, False))[1]:
            known.add(chart)
        if chart not in first and i < rounds * ROUND and start + i in answers:
            first[chart] = (answers[start + i][0], (start, sealed["charts"][chart]["m"], i // ROUND))
        first.setdefault(chart, None)
    return [(tap[0], tap[1], sealed["charts"][c]) for c, tap in first.items() if tap and c not in known]


def lined_up(rows, keys, shuffles=SHUFFLES, seed=SEED):
    """{key: (the sum, the luck)}: answers and results less their market and round's average, times each other."""
    groups = {}
    for answer, where, chart in rows:
        groups.setdefault(where, []).append((answer, chart))
    parts = []
    for where in sorted(groups):
        g = groups[where]
        mean = sum(a for a, _ in g) / len(g)
        cols = []
        for k in keys:
            m = sum(c[k] for _, c in g) / len(g)
            cols.append([c[k] - m for _, c in g])
        parts.append(([a - mean for a, _ in g], cols))
    seen = [sum(sum(map(mul, a, cols[i])) for a, cols in parts) for i in range(len(keys))]
    rng, as_good = random.Random(seed), [0] * len(keys)
    for _ in range(shuffles):
        total = [0.0] * len(keys)
        for a, cols in parts:
            rng.shuffle(a)
            for i, col in enumerate(cols):
                total[i] += sum(map(mul, a, col))
        for i, t in enumerate(total):
            as_good[i] += t >= seen[i] - 1e-9
    return {k: (seen[i], (1 + as_good[i]) / (shuffles + 1)) for i, k in enumerate(keys)}


def verdict(first, both=None, second=None):
    """Rules 5 and 6. y = the result in R, p = in %, q = the three-month hold, all with the plain facts taken out."""
    if both is None:
        if first["y"][1] <= 0.01 and first["p"][0] > 0:
            return "YES"
        return "HINT" if first["y"][1] <= 0.20 or first["q"][1] <= 0.01 else "NO EDGE SHOWN"
    if both["y"][1] <= 0.01 and both["p"][0] > 0:
        return "YES"
    return "YES, AT THREE MONTHS" if first["q"][1] <= 0.01 and second["q"][1] <= 0.01 else "NO EDGE SHOWN"


def mark(answers, sealed_a, sealed_b=None, rounds=6, shuffles=SHUFFLES):
    keys = ("y", "p", "q")
    a = counted(sealed_a, answers, 0, rounds)
    first = lined_up(a, keys, shuffles)
    if sealed_b is None:
        return verdict(first), len(a), first, None
    b = counted(sealed_b, answers, SET, 6)
    both, second = lined_up(a + b, keys, shuffles), lined_up(b, keys, shuffles)
    return verdict(first, both, second), len(a) + len(b), both, (first["q"][1], second["q"][1])


def mark2(answers, rounds, shuffles=SHUFFLES):
    """Test two: 8 rounds of 30, answers Pass 1, Buy 2, Best 3. rounds[r] is round r+1's 30 sealed charts, in the
    order shown. Luck as in rule 4, inside each market and round. YES, HINT (luck up to 20 in 100) or NO EDGE SHOWN."""
    rows = []
    for r, charts in enumerate(rounds):
        for k, chart in enumerate(charts):
            tap = answers.get(r * len(charts) + k)
            if tap and not tap[1]:
                rows.append((tap[0], (chart["m"], r), chart))
    got = lined_up(rows, ("y", "p", "q"), shuffles)
    said = "YES" if got["y"][1] <= 0.01 and got["p"][0] > 0 else "HINT" if got["y"][1] <= 0.20 else "NO EDGE SHOWN"
    return said, len(rows), got


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--answers", required=True)
    ap.add_argument("--sealed-a")
    ap.add_argument("--test2", nargs=8, metavar="S", help="test two: its eight sealed round files, s1.json to s8.json")
    ap.add_argument("--sealed-b")
    ap.add_argument("--rounds", type=int, default=6, choices=(3, 4, 5, 6))
    args = ap.parse_args(argv)
    with open(args.answers, encoding="utf-8") as f:
        answers = read_answers(f)
    if args.test2:
        rounds = []
        for name in args.test2:
            with open(name, encoding="utf-8") as f:
                rounds.append(unscramble(json.load(f)["x"]))
        said, n, got = mark2(answers, rounds)
        print("%s | charts counted %d | luck %.5f | the %% sum is %s zero | three months %.5f" % (
            said, n, got["y"][1], "above" if got["p"][0] > 0 else "not above", got["q"][1]))
        return 0
    if not args.sealed_a:
        ap.error("--sealed-a or --test2 is needed")
    sets = []
    for name in (args.sealed_a, args.sealed_b):
        if name:
            with open(name, encoding="utf-8") as f:
                sets.append(unscramble(json.load(f)["x"]))
    said, n, got, three = mark(answers, *sets, rounds=args.rounds)
    print("%s | charts counted %d | luck %.5f | the %% sum is %s zero | three months %s" % (
        said, n, got["y"][1], "above" if got["p"][0] > 0 else "not above",
        "%.5f" % got["q"][1] if three is None else "%.5f and %.5f" % three))
    return 0


if __name__ == "__main__":
    sys.exit(main())
