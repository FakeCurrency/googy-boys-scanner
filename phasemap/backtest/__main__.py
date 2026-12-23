"""PhaseMap backtest CLI.

    python -m phasemap.backtest --market asx --period 5y
    python -m phasemap.backtest --market nasdaq --period 5y --write-stats
    python -m phasemap.backtest --market asx --limit 300      # quick pass (scratch dir)

Writes phasemap/backtest/reports/<market>.md, the Insights page's
public/data/phasemap/stats/<market>.json and (with --write-stats)
phasemap/backtest/stats/<market>.json, which the nightly scan reads to fill
the narration {stats} slot. Exit 4 = refused, as in phasemap.run: too few
tickers came back to replay, and the last good files are kept.
"""

import argparse
import datetime
import json
import os
import sys
import tempfile

from phasemap.backtest.harness import (buy_hold_baseline, random_baseline,
                                       run_ticker)
from phasemap.backtest.report import (fills, r_summary, write_public_stats,
                                      write_report, write_stats)
from phasemap.config import PRODUCT_NAME, PUBLISH_MIN_COVERAGE, RULESET_VERSION
from phasemap.data.provider import YFinanceProvider
from phasemap.run import EXIT_CODES, REFUSED, hand_over_frames, load_symbols


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog=f"{PRODUCT_NAME} backtest")
    ap.add_argument("--market", default="asx", choices=["asx", "nasdaq", "crypto"])
    ap.add_argument("--period", default="5y", help="history depth (yfinance range)")
    ap.add_argument("--limit", type=int, help="first N tickers only (quick pass)")
    ap.add_argument("--write-stats", action="store_true",
                    help="also write the {stats} artefact for the nightly scan")
    ap.add_argument("--frames-out", metavar="DIR",
                    help="leave the bars here for scanner.spec_backtest --frames-in")
    args = ap.parse_args(argv)

    symbols = load_symbols(args.market)
    if args.limit:
        symbols = dict(sorted(symbols.items())[:args.limit])
    print(f"{PRODUCT_NAME} backtest v{RULESET_VERSION} - {args.market} "
          f"({len(symbols)} tickers, {args.period})")

    provider = YFinanceProvider({t: v["yf"] for t, v in symbols.items()},
                                period=args.period)
    provider.fetch_all()
    fetched = provider.fetched()
    if fetched == 0 or fetched < PUBLISH_MIN_COVERAGE * len(symbols):
        print(f"[{args.market}] REFUSED: fetched {fetched}/{len(symbols)} tickers "
              f"(floor {PUBLISH_MIN_COVERAGE:.0%}) - the last good report and stats "
              f"files are kept")
        return EXIT_CODES[REFUSED]
    if args.frames_out and not args.limit:
        hand_over_frames(args.frames_out, args.market, provider, symbols,
                         datetime.datetime.now(datetime.timezone.utc))

    frames, signals = {}, []
    for t in provider.universe():
        df = provider.get_daily_bars(t)
        if df is None:
            continue
        frames[t] = df
        signals.extend(run_ticker(t, df, args.market,
                                  volume_is_usd=(args.market == "crypto")))
    signals.sort(key=lambda s: (s["signal_date"], s["ticker"], s["direction"]))

    rnd = random_baseline(frames, signals)
    bh = buy_hold_baseline(frames)
    # A quick pass is a test: it never replaces the published evidence.
    scratch = tempfile.mkdtemp(prefix="phasemap-backtest-") if args.limit else None

    def out(sub):
        return os.path.join(scratch, sub) if scratch else None
    report = write_report(args.market, signals, rnd, bh, universe_size=len(symbols),
                          priced=fetched, period=args.period, out_dir=out("reports"))
    public = write_public_stats(args.market, signals, rnd, bh, universe_size=len(symbols),
                                priced=fetched, period=args.period, out_dir=out("public"))
    f = fills(signals)
    print(f"signals: {len(signals)} ({f['filled']} filled, {f['never_filled']} never came back, "
          f"{f['waiting']} waiting)  report: {report}  public: {public}")
    if args.write_stats:
        print("stats:", write_stats(args.market, signals, out_dir=out("stats")))

    from scanner.config import LENS_BACKTEST_NOTIONAL
    r = r_summary(signals)["long_graded"]
    print(f"R model, long A+/A: {r['trades']} trades  win {r['win_pct']}%  "
          f"R won {r['r_won']:+.1f}  R lost {r['r_lost']:+.1f}  net {r['net_r']:+.1f}R  "
          f"({r['expectancy_r']}R/trade)  ${r.get('net_usd', 0):+,.0f} at "
          f"${LENS_BACKTEST_NOTIONAL:,.0f}/position")

    graded = [s for s in signals if s["tier"] in ("A+", "A")]
    hit = sum(1 for s in graded if s.get("t1_hit"))
    print(json.dumps({"signals": len(signals), "graded": len(graded),
                      "t1_hit_pct": round(100 * hit / len(graded), 1) if graded else None},
                     indent=None))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)      # as phasemap.run: a job log's own times
    sys.exit(main())
