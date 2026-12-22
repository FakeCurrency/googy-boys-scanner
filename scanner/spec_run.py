"""Specs scanner runner — the third lens, rebuilt 2026-07-02.

The engine (spec.py: volume-spike breakouts from a base) survived the VIVEK
5.0 overhaul; its orchestration didn't. This module is that orchestration,
kept OFF the 30-minute hot path: it runs in phasemap.yml, after the ASX scan
that follows the close and again overnight if that one did not land, and writes
public/data/<market>_spec.json for the SPECS page and the chart page's
`mode=spec` fallback (which expects the legacy row shape).

    python -m scanner.spec_run                 # asx + nasdaq
    python -m scanner.spec_run --market asx
    python -m scanner.spec_run --limit 200     # quick test

Crypto is excluded: SPEC_MAX_PRICE is a market-currency cents filter that
has no meaning for coins (see config note).

A MARKET WITH NO DATA KEEPS ITS LAST GOOD FILE (the momentum and Ignition
lenses' rule, REFINE200 #179): a download covering under SPEC_MIN_COVERAGE of
the universe writes nothing -- not the spec file, not a single chart prune --
and the CLI exits 3, which phasemap.yml's Specs step reports as a failure
(the files on the site are last night's) and its must-change gate skips.

A NAME YAHOO DROPPED IS SCREENED OFF ITS LAST GOOD BARS (2026-12-22). A
throttled night can clear that floor and still lack four ASX names in ten, and
a name that missed one used to vanish from the list and come back the night
after. The frame cache (data.merge_with_cache) fills those in while their last
bar is at most SPEC_MAX_DATA_AGE_DAYS old, and a row priced off an older close
than the rest of the list carries an AS OF chip.

THE NAMES ARE DOWNLOADED ONCE A SESSION (2026-12-22). With --frames-in and
nothing in the folder, a list that already reads to the newest finished session
is left as it is: the night after a day's after-close scan, PhaseMap carries the
ASX without a download, and this used to ask Yahoo for all ~2,000 names again.
Only `checked_at` moves: the page's age badge reads it, so a list from Friday is
not called old on Sunday while the nightly still finds nothing newer.
--no-download leaves it whatever it reads to: the after-close run passes it, and
the nightly behind that one downloads a list that is still behind.

EXIT CODES
    0  every requested market published
    3  at least one market had no (or too little) data; its last file stands
    5  nothing to do: every requested list was left as it is (see above)
    1  a real failure (an exception)
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pickle
import sys
import zoneinfo

from . import config, data, output, scanerrors, spec, universe
from .time_stop import no_session

# ASX only since 2026-12-22 (owner: "Drop the tab"): the NASDAQ half listed
# nothing on any of 100 published nights (12 Sep - 22 Dec), because almost no
# Global Select share trades under US$0.50. public/data/nasdaq_spec.json stays
# as its last empty file, so the deck, chart and confluence readers still load.
MARKETS = ("asx",)
# No "C": the minimum score is 4 (a volume spike 2 + a breakout 2, both
# mandatory), which already grades B (REFINE200 #182).
GRADE_RANK = {"A+": 0, "A": 1, "B": 2}
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "public", "data")


def build_row(sym: str, info: dict, df, cur: str) -> dict | None:
    sig = spec.evaluate(df, max_price=config.SPEC_MAX_PRICE)
    if not sig:
        return None
    score, grade, fired = spec.score_and_grade(sig)
    if not grade:
        return None
    lv = spec.compute_levels(df, sig)
    if not lv or lv.get("rr", 0) <= 0:
        return None
    grade = spec.published_grade(grade, lv["rr"])
    chips = spec.build_chips(fired, sig)
    spike_date = str(df["Date"].iloc[-1 - sig["spike_ago"]])[:10]
    return {
        "symbol": sym,
        "name": info.get("name", sym),
        "sector": info.get("sector", ""),
        "setup_type": "spec",
        "grade": grade,
        "score": score,
        "score_max": config.SPEC_SCORE_MAX,
        "chips": chips,
        "price": round(sig["close"], 8),
        "entry": lv["entry"],
        "stop": lv["stop"],
        "target": lv["target"],
        "rr": lv["rr"],
        "low_rr": lv["rr"] < config.LOW_RR_THRESHOLD,
        "spike_ratio": round(sig["spike_ratio"], 1),
        "spike_date": spike_date,
        "last_bar": str(df["Date"].iloc[-1])[:10],
        "off_high_pct": round(sig["off_high"] * 100, 1),
        "analysis": spec.spec_narrative(sym, sig, lv, _day(spike_date), cur),
    }


def _day(iso: str) -> str:
    """'2026-12-16' -> '16 Dec' (no %-d: Windows has none)."""
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def _with_date_column(df):
    """data.download frames carry the date in a DatetimeIndex — normalise to a
    'Date' column so downstream code can use it uniformly."""
    if "Date" in df.columns:
        return df
    out = df.reset_index()
    if "Date" not in out.columns:
        out = out.rename(columns={out.columns[0]: "Date"})
    return out


def write_chart_json(market_key: str, sym: str, df) -> None:
    """Last ~220 daily candles for the chart page (works offline/deterministic;
    the live feed is only an enrichment on top)."""
    out_dir = os.path.join(OUT_DIR, "spec_charts", market_key)
    os.makedirs(out_dir, exist_ok=True)
    tail = df.tail(220)
    candles = [
        {"t": str(r.Date)[:10],
         "o": round(float(r.Open), 8), "h": round(float(r.High), 8),
         "l": round(float(r.Low), 8), "c": round(float(r.Close), 8),
         "v": int(r.Volume) if r.Volume == r.Volume else 0}
        for r in tail.itertuples()
    ]
    # TOP100 #62: this was already atomic (temp + os.replace) so #64 left it
    # alone, but it kept json's default allow_nan=True — one NaN bar would emit
    # a bare `NaN` token, which JSON.parse rejects, blanking the WHOLE chart
    # page rather than one candle. Same formatting arguments, so the published
    # bytes are unchanged.
    output.write_json(os.path.join(out_dir, f"{sym}.json"),
                      {"ticker": sym, "candles": candles},
                      indent=None, separators=(",", ":"),
                      ensure_ascii=False, newline=True)


def _bar_final(market_key: str) -> tuple:
    """(zone, the local (hour, minute) its daily bar is final in the free feed),
    from config.BAR_FINAL: ASX 16:40 Sydney, NASDAQ 16:30 New York."""
    zone, hh, mm = config.BAR_FINAL[market_key]
    return zone, (hh, mm)


def bar_is_forming(market_key: str, last_idx, now: datetime.datetime) -> bool:
    """Is a daily bar dated `last_idx` still FORMING at `now`, in the market's own
    calendar? The nightly is timed after every close, but a late or manual run
    used to screen a half-day NASDAQ bar as complete (REFINE200 #180)."""
    return data.bar_is_forming(last_idx, now, *_bar_final(market_key))


def _completed(market_key: str, frames: dict, now: datetime.datetime) -> tuple:
    """({yf: frame without its forming bars}, how many frames had one)."""
    out, forming = {}, 0
    for yf_sym, df in frames.items():
        if df is None or df.empty:
            continue
        done = data.completed_bars(df, now, *_bar_final(market_key))
        forming += len(done) < len(df)
        if len(done):
            out[yf_sym] = done
    return out, forming


def _fresh_enough(market_key: str, frames: dict) -> tuple:
    """({yf: frame}, how many were skipped): a frame past SPEC_MAX_DATA_AGE_DAYS
    is not screened at all."""
    tz = getattr(config.MARKETS.get(market_key), "timezone", None)
    out, stale = {}, 0
    for yf_sym, df in frames.items():
        try:
            age = data._frame_age_days(df, tz)
        except Exception:
            age = 10 ** 6                       # unknown is never fresh
        if age > config.SPEC_MAX_DATA_AGE_DAYS:
            stale += 1
            continue
        out[yf_sym] = df
    return out, stale


def newest_session(market_key: str, now: datetime.datetime | None = None) -> datetime.date:
    """The newest day whose daily bar is final at `now`, back over weekends and
    the exchange's shut days."""
    zone, final = _bar_final(market_key)
    local = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(zoneinfo.ZoneInfo(zone))
    day = local.date()
    if (local.hour, local.minute) < final:
        day -= datetime.timedelta(days=1)
    while no_session(market_key, day):
        day -= datetime.timedelta(days=1)
    return day


def published(market_key: str) -> dict:
    """The list as it stands on the site ({} when it cannot be read)."""
    try:
        with open(os.path.join(OUT_DIR, f"{market_key}_spec.json"), encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def load_frames(folder: str, market_key: str, now: datetime.datetime | None = None,
                otherwise: str = "downloading") -> dict:
    """scan_market's `frames` and `now` from the bars PhaseMap's --frames-out
    left in this job's own temp folder, or {} when there are none fit to use
    (missing, unreadable, over SPEC_FRAMES_MAX_AGE_H old): `otherwise` says what
    the caller does then. `now` is the clock they were asked at, not the reader's.
    The weekly replay (spec_backtest) reads PhaseMap's 5-year bars the same way."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        with open(os.path.join(folder, f"{market_key}.pkl"), "rb") as f:
            handed = pickle.load(f)
        at = datetime.datetime.fromisoformat(handed["fetched_at"])
        frames = handed["frames"]
        age_h = (now - at).total_seconds() / 3600
    except Exception as e:
        print(f"[{market_key}] specs: no bars handed over ({type(e).__name__}) - {otherwise}")
        return {}
    if not 0 <= age_h <= config.SPEC_FRAMES_MAX_AGE_H:
        print(f"[{market_key}] specs: the bars handed over are {age_h:.1f}h old - {otherwise}")
        return {}
    print(f"[{market_key}] specs: reading the {len(frames)} names PhaseMap downloaded")
    return {"frames": frames, "now": at}


def scan_market(market_key: str, limit: int | None = None, *,
                frames: dict | None = None, items: list | None = None,
                now: datetime.datetime | None = None) -> dict | None:
    """Scan one market and publish it, or return None (writing NOTHING) when
    the download covers under SPEC_MIN_COVERAGE of the universe. `frames`,
    `items` and `now` are injectable so the guard is testable offline."""
    mk = config.MARKETS[market_key]
    cur = mk.currency_symbol
    if items is None:
        items = universe.load_universe(market_key, full=True)
    if limit:
        items = items[:limit]
    yf_map = {it["yf"]: it for it in items}
    if frames is None:
        frames = data.download(list(yf_map), period="2y", interval="1d")
    else:
        frames = {s: frames[s] for s in yf_map if s in frames}
    now = now or datetime.datetime.now(datetime.timezone.utc)
    downloaded = sum(1 for df in frames.values() if df is not None and not df.empty)
    if not items or downloaded < config.SPEC_MIN_COVERAGE * len(items):
        print(f"[{market_key}] specs: no usable data ({downloaded} of {len(items)} names "
              f"downloaded, floor {config.SPEC_MIN_COVERAGE:.0%}) - keeping the existing "
              f"file and charts", flush=True)
        return None
    fresh, forming_dropped = _completed(market_key, frames, now)
    frames, _ = data.merge_with_cache(f"specs-{market_key}", fresh, list(yf_map))
    frames, stale_frames = _fresh_enough(market_key, frames)
    cached = sum(yf_sym not in fresh for yf_sym in frames)
    newest = max((str(df.index[-1])[:10] for df in frames.values()), default=None)

    results = []
    # TOP100 #66 — TWO logs, because these are two different failures and
    # merging them would destroy the distinction that makes them worth counting.
    # A `build_row` throw means the name is ABSENT from the page (indistinguish-
    # able from "never set up", which is the whole defect). A `write_chart_json`
    # throw is worse in a quieter way: the row IS published, so the site lists
    # the name and its chart page then has no candles.
    errors = scanerrors.ErrorLog(f"specs [{market_key}]")
    chart_errors = scanerrors.ErrorLog(f"spec charts [{market_key}]")
    for yf_sym, df in frames.items():
        info = yf_map.get(yf_sym)
        if info is None or df is None or df.empty:
            continue
        df = _with_date_column(df)
        try:
            row = build_row(info.get("symbol", yf_sym), info, df, cur)
        except Exception as e:
            # one bad frame never kills the scan — but it is no longer silent
            errors.record(info.get("symbol", yf_sym), e)
            continue
        if row:
            if row["last_bar"] < newest:
                row["chips"].insert(0, f"AS OF {_day(row['last_bar']).upper()}")
            results.append(row)
            try:
                write_chart_json(market_key, row["symbol"], df)
            except Exception as e:
                chart_errors.record(row["symbol"], e)
    results.sort(key=lambda r: (GRADE_RANK.get(r["grade"], 9), -r["score"], -r["rr"]))
    # Both printed unconditionally: a standing pair of zeros is what makes a
    # jump legible. `scanned` differs per log on purpose — build_row is offered
    # every usable frame, write_chart_json only the names that produced a
    # row, so sharing one denominator would understate the chart failure rate.
    errors.report(len(frames))
    chart_errors.report(len(results))

    tz = zoneinfo.ZoneInfo("Australia/Melbourne")
    payload = {
        "generated_at": datetime.datetime.now(tz).isoformat(timespec="seconds"),
        "market": market_key,
        "setup_type": "spec",
        "currency_symbol": cur,
        "universe_size": len(items),
        # REFINE200 #179/#180: how much of the universe the night really saw.
        # The page prints "N of M downloaded" instead of calling the universe
        # size "names scanned".
        "downloaded": downloaded,
        "cached": cached,              # screened off their last good bars
        "last_closed_bar": newest,
        "stale_frames": stale_frames,
        "forming_dropped": forming_dropped,
        "results": results,
        # TOP100 #66. `errors`/`error_sample` carry the SAME meaning as in the
        # vivek payload — a name that failed to produce a row — so a reader does
        # not have to learn two vocabularies. `chart_*` is the second failure
        # mode above, kept separate rather than summed.
        **errors.payload(),
        **chart_errors.payload("chart_"),
    }
    path = os.path.join(OUT_DIR, f"{market_key}_spec.json")
    # TOP100 #62 — see write_chart_json above; already atomic, still allow_nan.
    output.write_json(path, payload, indent=1, ensure_ascii=False, newline=True)
    # repo hygiene: drop chart candles for names no longer in the results
    chart_dir = os.path.join(OUT_DIR, "spec_charts", market_key)
    keep = {r["symbol"] for r in results}
    removed = 0
    try:
        for name in os.listdir(chart_dir):
            if name.endswith(".json") and name[:-5] not in keep:
                os.remove(os.path.join(chart_dir, name))
                removed += 1
    except FileNotFoundError:
        pass
    print(f"[{market_key}] specs: {len(results)} setups from {downloaded} of {len(items)} "
          f"names downloaded ({cached} more off their last good bars, {stale_frames} stale, "
          f"{forming_dropped} forming bars dropped) "
          f"-> {path}" + (f" (pruned {removed})" if removed else ""))
    return payload


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="specs scanner")
    ap.add_argument("--market", default="all", help="asx | nasdaq | all")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--frames-in", metavar="DIR",
                    help="read the bars phasemap.run --frames-out left here in this job")
    ap.add_argument("--no-download", action="store_true",
                    help="with --frames-in: no bars there = leave the list as it is")
    args = ap.parse_args(argv)
    markets = MARKETS if args.market == "all" else tuple(args.market.split(","))
    for m in markets:
        if m not in MARKETS:
            print(f"unknown/unsupported market: {m}")
            return 2
    rc = left = 0
    for m in markets:
        handed = {}
        if args.frames_in:
            held = published(m)
            reads_to = str(held.get("last_closed_bar") or "")
            current = reads_to >= newest_session(m).isoformat()
            keep = (f"the list already reads to {reads_to}, the newest finished session"
                    if current else
                    "the list stands, this run may not download" if args.no_download else "")
            handed = load_frames(args.frames_in, m, otherwise=keep or "downloading")
            if keep and not handed:
                if current:
                    held["checked_at"] = datetime.datetime.now(
                        zoneinfo.ZoneInfo("Australia/Melbourne")).isoformat(timespec="seconds")
                    output.write_json(os.path.join(OUT_DIR, f"{m}_spec.json"), held,
                                      indent=1, ensure_ascii=False, newline=True)
                left += 1
                continue
        payload = scan_market(m, limit=args.limit, **handed)
        if payload is None:
            rc = 3                     # its last good file stands; say so
            continue
        # Specs -> VIVEK graduation watch (owner-ruled, 2026-07-31): fold the
        # published results into the report-only registry, AFTER the specs
        # publish so it records what actually shipped. Same posture as
        # run.py's funnel-history hook — a report artefact must never kill
        # the scan, so the failure is named and the loop walks on.
        try:
            from . import specgrad
            specgrad.update(m, OUT_DIR, payload)
        except (OSError, ValueError, TypeError, KeyError) as e:  # report-only
            print(f"[{m}] WARNING spec graduation update failed: "
                  f"{e.__class__.__name__}: {e}")
    return 5 if left == len(markets) else rc


if __name__ == "__main__":
    sys.exit(main())
