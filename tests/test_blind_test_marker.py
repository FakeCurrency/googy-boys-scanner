"""The second marking program for the blind chart test does what the rules' text says.

docs/DECISIONS_2026-10-14.md, 25 Dec 2026. Made-up charts only: the real ones are sealed in the page.
"""
import base64
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("blind_test_marker", ROOT / "scripts/research/blind_test_marker.py")
bt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bt)


def charts(n, y=lambda i: 0.0):
    return [{"m": i % 2, "y": y(i), "p": y(i), "q": 0.0} for i in range(n)]


def test_only_first_showings_of_full_rounds_count_and_no_known_share():
    # 120 places, 110 charts: the last ten places show charts 0 to 9 again
    sealed = {"pos": list(range(110)) + list(range(10)), "charts": charts(110)}
    answers = {i: (1 + i % 4, False) for i in range(120)}
    assert len(bt.counted(sealed, answers, 0, 2)) == 110
    assert len(bt.counted(sealed, answers, 0, 1)) == 60                  # an early finish: full rounds only
    answers[3] = (4, True)                                               # known on its first showing
    answers[115] = (4, True)                                             # and one only on its second
    rows = bt.counted(sealed, answers, 0, 2)
    assert len(rows) == 108
    answers[110] = (4, False)                                            # what he says the second time never counts
    assert bt.counted(sealed, answers, 0, 2) == rows
    assert {where for _, where, _ in rows} == {(0, m, r) for m in (0, 1) for r in (0, 1)}


def test_luck_is_the_share_of_shuffles_that_line_up_as_well():
    rows = [(a, "one group", {"y": r}) for a, r in ((1, 1.0), (2, 2.0), (3, 3.0))]
    seen, luck = bt.lined_up(rows, ("y",), shuffles=20_000)["y"]
    assert seen == pytest.approx(2.0)
    assert luck == pytest.approx(1 / 6, abs=0.01)                        # 1 of the 6 orders does as well
    seen, luck = bt.lined_up([(2, "g", {"y": r}) for r in (1.0, 5.0, 9.0)], ("y",), shuffles=500)["y"]
    assert (seen, luck) == (0.0, 1.0)                                    # one button on everything: nothing measured


def test_market_and_round_are_taken_out_of_both_sides():
    # he liked everything in round 2 and round 2 did better: that is the round, not his eye
    rows = [(3 if r else 1, (0, 0, r), {"y": 5.0 * r + (i % 2)}) for r in (0, 1) for i in range(10)]
    assert bt.lined_up(rows, ("y",), shuffles=200)["y"][1] == 1.0


@pytest.mark.parametrize("y, p, q, said", [
    (0.01, 1, 0.5, "YES"), (0.0101, 1, 0.5, "HINT"), (0.005, -1, 0.5, "HINT"), (0.005, 0, 0.5, "HINT"),
    (0.20, 1, 0.5, "HINT"), (0.2001, 1, 0.5, "NO EDGE SHOWN"), (0.9, -1, 0.01, "HINT"), (0.9, 1, 0.0101, "NO EDGE SHOWN"),
])
def test_the_first_set(y, p, q, said):
    assert bt.verdict({"y": (1, y), "p": (p, 0.5), "q": (1, q)}) == said


@pytest.mark.parametrize("y, p, qa, qb, said", [
    (0.01, 1, 0.5, 0.5, "YES"), (0.0101, 1, 0.5, 0.001, "NO EDGE SHOWN"), (0.005, -1, 0.5, 0.5, "NO EDGE SHOWN"),
    (0.3, 1, 0.01, 0.01, "YES, AT THREE MONTHS"), (0.3, 1, 0.01, 0.02, "NO EDGE SHOWN"), (0.3, 1, 0.02, 0.01, "NO EDGE SHOWN"),
])
def test_both_sets(y, p, qa, qb, said):
    one = {"y": (1, 0.1), "p": (1, 0.5), "q": (1, qa)}
    assert bt.verdict(one, {"y": (1, y), "p": (p, 0.5), "q": (1, 0.5)}, {"q": (1, qb)}) == said


def test_it_reads_the_saved_rounds_and_nothing_else():
    lines = ["<untrusted-document-1>\n", json.dumps({"id": "r1", "data": {"v": {"0": {"a": 3, "ms": 900}, "1": {"a": 1, "k": True}}}}),
             json.dumps({"id": "r7", "data": {"v": {"360": {"a": 4}}}}), '{"count": 2}', "not json"]
    assert bt.read_answers(lines) == {0: (3, False), 1: (1, True), 360: (4, False)}


def test_a_whole_made_up_test_from_files(tmp_path):
    y = lambda i: ((i * 7919) % 101) / 50 - 1
    plain = json.dumps({"pos": list(range(340)) + list(range(20)), "charts": charts(340, y)}).encode()
    a, key, mask = bt.SEED, bytearray(), 0xFFFFFFFF
    for _ in plain:                                                      # the scramble, written out once more
        a = (a + 0x6D2B79F5) & mask
        t = ((a ^ (a >> 15)) * (1 | a)) & mask
        t = ((t + (((t ^ (t >> 7)) * (61 | t)) & mask)) & mask) ^ t
        key.append(((t ^ (t >> 14)) & mask) >> 24)
    (tmp_path / "a.json").write_text(json.dumps({"x": base64.b64encode(bytes(p ^ k for p, k in zip(plain, key))).decode()}))
    taps = {str(i): {"a": 1 + min(3, int(2 * (y(i % 340) + 1)))} for i in range(360)}
    (tmp_path / "answers.txt").write_text(json.dumps({"id": "r1", "data": {"v": taps}}))
    said, n, got, three = bt.mark(bt.read_answers([(tmp_path / "answers.txt").read_text()]),
                                  bt.unscramble(json.loads((tmp_path / "a.json").read_text())["x"]), shuffles=300)
    assert (said, n, three) == ("YES", 340, None) and got["y"][1] == pytest.approx(1 / 301)


def test_test_two_counts_every_round_and_leaves_out_known_shares():
    rounds = [[{"m": k % 2, "y": float((k * 7 + r) % 5), "p": float((k * 7 + r) % 5), "q": 0.0} for k in range(30)] for r in range(8)]
    answers = {r * 30 + k: (1 + min(2, int(rounds[r][k]["y"] // 2)), False) for r in range(8) for k in range(30)}
    said, n, got = bt.mark2(answers, rounds, shuffles=300)
    assert (said, n) == ("YES", 240) and got["y"][1] == pytest.approx(1 / 301)
    answers[5] = (3, True)
    assert bt.mark2(answers, rounds, shuffles=50)[1] == 239
    flat = {p: (2, False) for p in range(240)}
    assert bt.mark2(flat, rounds, shuffles=50)[0] == "NO EDGE SHOWN"
