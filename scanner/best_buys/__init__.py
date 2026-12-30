"""BEST BUYS -- a watchlist of the chart shapes the owner picks by eye.

REPORT-ONLY (2026-12-26, docs/BEST_BUYS_BRIEF_2026-12-26.md). Two chart
shapes, STILL COILED and BROKE AND RETESTING, read on completed daily bars and
(since 2026-12-29) on the weekly bars made from them: a daily list and a weekly
list a market, grouped by sector on the page. It is not an edge and is never worded as one: his blind
chart tests of 26 Dec showed none. Nothing in the trade path, the grades,
confluence or the digest reads this package (tests/test_best_buys_fences.py),
and it leans on no other lens, so it is deleted with one `git rm -r`.

    engine.py   the rules: one frame in, one row or a skip reason out. Pure:
                no clock, no network, no files.
    thumbs.py   the page's mini-chart arrays (the Ignition sidecar's contract).
    run.py      the CLI: download, drop forming bars, screen, publish.
"""
from scanner.config import BEST_BUYS_RULESET_VERSION as RULESET_VERSION

__all__ = ["RULESET_VERSION"]
