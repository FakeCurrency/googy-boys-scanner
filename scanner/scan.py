"""Orchestration for the VIVEK scan: download -> 200-SMA reaction -> trigger ->
per-timeframe plan -> grade -> rank, per market."""

import datetime as dt
import json
import math
import os
import pathlib
import re
import subprocess
from collections import Counter
from zoneinfo import ZoneInfo

from . import config, scanerrors
from .data import download, fetch, judged_at, _frame_age_days
from .universe import load_universe, not_priceable


def _bars(market_key: str, tickers: list, period: str, interval: str = "1d",
          ref_prices: dict | None = None, ref_tol: float | None = None,
          pin: dict | None = None, **identity) -> dict:
    """The scan's own downloads, market-aware. Crypto goes through
    `data.fetch` -- the exchange klines the runner, the bot and the kill
    switch price with (config.CRYPTO_DATA_SOURCE, owner 2026-09-28: "so it's
    all in SYNC") -- WITH an identity reference and/or a venue pin, since the
    first venue that lists a ticker can be a different token; stocks keep
    calling `download` exactly as before."""
    if market_key == "crypto":
        return fetch(market_key, tickers, period=period, interval=interval,
                     ref_prices=ref_prices, ref_tol=ref_tol, pin=pin, **identity)[0]
    return download(tickers, period=period, interval=interval)


def _code_sha() -> str:
    """Short (7-char) SHA of the commit whose code RAN this scan, stamped into
    the output for the freshness box's "built from <sha>" tooltip (app.js; the
    only reader, display-only).

    The checked-out HEAD is asked FIRST, and GITHUB_SHA is only the fallback
    (2026-09-28). GITHUB_SHA is the commit the run was TRIGGERED on, fixed when
    the run is created; the scan.yml / crypto_bot.yml writer jobs now check out
    ``ref: github.ref`` -- the branch tip when the job STARTS -- so a run that
    queued behind the ``scan`` mutex while main moved executes newer code than
    GITHUB_SHA names. Preferring GITHUB_SHA would stamp that newer data with an
    older commit.

    Order: ``git rev-parse HEAD`` in the repo root (3s timeout; any failure,
    timeout, non-zero exit or non-hex output falls through) -> GITHUB_SHA ->
    "". The full SHA is sliced to 7 rather than asking for ``--short``, which
    may return MORE than 7 chars when a prefix is ambiguous -- so both sources
    produce the same shape the stamp has always had."""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=3,
                             cwd=pathlib.Path(__file__).resolve().parents[1])
        head = out.stdout.strip() if out.returncode == 0 else ""
        if re.fullmatch(r"[0-9a-f]{7,64}", head):
            return head[:7]
    except Exception:                                  # noqa: BLE001
        pass
    return (os.environ.get("GITHUB_SHA") or "").strip()[:7]


def _fund_tag(info: dict) -> bool:
    """The SAME fund/REIT detection the bot's EXCLUDE_FUNDS rule uses — imported,
    never re-typed (the repo's mirror-drift rule). Fail-open to False: a broken
    import must not take the scan down, and an untagged fund in a REPORT-ONLY
    file is a cosmetic miss, not a position."""
    try:
        from .broker.vivek_bot import _is_fund_or_reit
        return bool(_is_fund_or_reit(info))
    except Exception:                                  # noqa: BLE001
        return False


# Compiled once at import; a bad pattern in config fails HERE, at import time,
# loudly — not silently per-row inside the scan loop.
_PRODUCT_RES = tuple(re.compile(p) for p in config.PRODUCT_NAME_PATTERNS)


def _product_kw_re():
    """The bot's fund KEYWORD LIST under WORD-BOUNDARY matching.

    The lists are imported from vivek_bot (never re-typed — the mirror-drift
    rule), but the MATCHING is deliberately the front end's, not the bot's:
    `_is_fund_or_reit` tests `kw in name`, and `"ETF" in "NETFLIX"` is True —
    the exact substring bug the deck fixed with `\b` on 2026-08-13 while the
    bot's copy stayed as-is (it is ringfenced; changing what it excludes is a
    trade change). Delegating this DISPLAY flag to the bot's matcher would
    have re-dimmed NFLX and silently reverted that front-end fix, so the flag
    borrows the bot's words and the front end's discipline. Found by test,
    not by reading: the first draft called _fund_tag() and the NFLX case in
    tests/test_product_flag.py went red.

    hc4-4 (owner, 2026-12-24): the bot's own matcher now reads whole words too
    (config.VIVEK_BOT_FUND_WHOLE_WORDS), so the two agree on NFLX while that
    switch is on. This stays as it is: it must not follow the switch off."""
    from .broker import vivek_bot as _vb
    return re.compile(r"\b(" + "|".join(re.escape(k) for k in _vb._FUND_NAME_KEYWORDS) + r")\b")


def _product_tag(info: dict) -> bool:
    """DISPLAY-ONLY product flag (2026-08-19, owner-ordered).

    True for every non-operating instrument the UI should dim/mark: the fund /
    REIT / no-sector classes the bot's own test describes (matched with word
    boundaries — see _product_kw_re), PLUS the listing classes its keyword list
    structurally misses (LICs named "…Investments Limited", preferred lines,
    baby bonds, warrants — see config.PRODUCT_NAME_PATTERNS for the measured
    rationale per pattern). Published as `is_product` on every result row.

    THE FENCE: nothing in scanner/broker/ reads this field or those patterns.
    The bot's eligibility is _is_fund_or_reit, byte-untouched — display honesty
    must not become a mid-cycle rule change. Pinned by tests/test_product_flag.py
    in both directions. Fail-open to False for the same reason _fund_tag is:
    a missed tag in a display field is a cosmetic miss, not a position."""
    try:
        from .broker import vivek_bot as _vb
        name = str(info.get("name") or "").upper()
        sector = str(info.get("sector") or "").strip().lower()
        if any(h in sector for h in _vb._FUND_SECTOR_HINTS):
            return True
        if sector in _vb._NON_OPERATING_SECTORS:
            return True
        global _KW_RE_CACHE
        if _KW_RE_CACHE is None:
            _KW_RE_CACHE = _product_kw_re()
        if _KW_RE_CACHE.search(name):
            return True
        return any(rx.search(name) for rx in _PRODUCT_RES)
    except Exception:                                  # noqa: BLE001
        return False


_KW_RE_CACHE = None


def _liquidity(df, market) -> float:
    # Crypto: Yahoo "Volume" is already USD dollar-volume; stocks: price * shares.
    if getattr(market, "volume_is_usd", False):
        return float(df["Volume"].iloc[-config.LIQUIDITY_LOOKBACK:].mean())
    turnover = (df["Close"] * df["Volume"]).iloc[-config.LIQUIDITY_LOOKBACK:].mean()
    return float(turnover)


def _turnover_today(df, market) -> float:
    """The LAST bar's turnover in the quote currency, by the same rule as
    `_liquidity` (and vivek_run._enrich_adv): a `volume_is_usd` market's
    Volume already IS dollar volume; anything else is Close x Volume.
    REFINE200 #22: the "liquidity arriving" leg multiplied Close x Volume on
    crypto too -- price x dollar-volume -- so a coin under $1 read far below
    the floor it had cleared and one over $1 far above it."""
    vol = float(df["Volume"].iloc[-1])
    if getattr(market, "volume_is_usd", False):
        return vol
    return float(df["Close"].iloc[-1]) * vol


def _degenerate(plan: dict, direction: str) -> bool:
    """A plan no price can trade (REFINE200 #135): risk, entry or a long's
    stop not above zero as published. HTX's sub-millionth Yahoo series gave
    entry = stop = 2e-06 (risk 0.0 under "3.0:1"); BTT's a negative stop."""
    def pos(k):
        try:
            return float(plan.get(k)) > 0
        except (TypeError, ValueError):
            return False
    return not (pos("risk") and pos("entry") and (direction != "long" or pos("stop")))


def _dollar_peg(df) -> bool:
    """True when the last CRYPTO_PEG_BARS closes all sit within CRYPTO_PEG_BAND
    of $1.00 -- a dollar peg the universe's ticker/name rules missed
    (REFINE200 #136). A frame too short to tell is not called a peg."""
    bars, band = config.CRYPTO_PEG_BARS, config.CRYPTO_PEG_BAND
    if bars <= 0 or band <= 0:
        return False
    try:
        closes = df["Close"].astype(float).dropna().iloc[-bars:]
    except (KeyError, TypeError, ValueError):
        return False
    if len(closes) < bars:
        return False
    return bool(((closes - 1.0).abs() <= band).all())


def _spark(df) -> list[float]:
    """The last SPARK_BARS closes for the row's thumbnail, at SPARK_SIG_FIGS
    significant figures (REFINE200 #66): rounding to 8 DECIMALS shipped the
    float noise of a float32 close (23.55999947) on every point of every row,
    and is too coarse for a sub-millionth coin. A thumbnail only."""
    closes = df["Close"].iloc[-config.SPARK_BARS:].tolist()
    return [float(f"{float(c):.{config.SPARK_SIG_FIGS}g}") for c in closes]


def _load_prev_grades(out_root: str | None, market_key: str) -> dict:
    """{symbol: {grade, dir, held}} from the PREVIOUS scan's JSON (read before
    it's overwritten) so grade hysteresis can hold a borderline name's prior
    grade across scans — direction-aware and with a bounded hold count."""
    if not out_root:
        return {}
    p = pathlib.Path(out_root) / f"{market_key}_vivek.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {r["symbol"]: {"grade": r["grade"], "dir": r.get("dir"),
                              "held": int(r.get("grade_held_runs") or 0)}
                for r in data.get("results", [])
                if r.get("symbol") and r.get("grade")}
    except Exception:
        return {}


def _bar_is_forming(market_key: str, last_date, now: dt.datetime) -> bool:
    """Is the trailing daily bar still forming (the current session's incomplete
    bar)? True only when the last bar is TODAY in the market tz and today's session
    has not yet closed; crypto (no session) forms until UTC midnight (all day)."""
    if last_date > now.date():
        return True                        # dated after today: never a completed bar (hc4-3)
    if last_date != now.date():
        return False                       # a prior, completed day's bar
    sess = config.VIVEK_JOURNAL_SESSION.get(market_key)
    if not sess:
        return True                        # crypto: today's bar forms until UTC midnight
    ch, cm = sess[2], sess[3]
    return (now.hour * 60 + now.minute) < (ch * 60 + cm)


def _completed(market_key: str, df, now: dt.datetime):
    """`df` without a still-forming trailing bar (VIVEK_DROP_FORMING_BAR).

    A frame the cache REUSED is judged at its own original fetch time, never at
    `now` (data.judged_at; owner, 24 Dec 2026, his number 9): after the bell a
    closing scan used to read the earlier intraday price such a frame ends on
    as the day's close. A reused frame whose fetch time cannot be read loses
    its last bar: unknown is treated as forming."""
    if not (config.VIVEK_DROP_FORMING_BAR and len(df)):
        return df
    at = judged_at(df, now)
    if at is None or _bar_is_forming(market_key, df.index[-1].date(), at):
        return df.iloc[:-1]
    return df


# The plans a deck row shows as dots (app.js TF_DOTS; pinned by
# tests/test_sma_proxy_plans.py).
_SHOWN_PLAN_TFS = ("1W", "3D", "1D")


def _short_history_plans(plans: dict | None) -> dict:
    """{timeframe: sma_window} for each SHOWN plan (1W / 3D / 1D) whose "200
    SMA" stands on fewer bars than a true 200. Sparse: {} when none does.

    DISPLAY ONLY (finding #55, 2026-12-22). The summary file's per-timeframe
    plans are pruned to config.VIVEK_SUMMARY_PLAN_FIELDS, so the deck could say
    "SMA proxy" for the headline plan alone (the row's sma_proxy / sma_window
    pair). This row-level map lets the collapsed row say it for any plan it
    shows, without touching the five-field plan pin. Nothing in the grade, the
    gates or the bot reads it."""
    out: dict = {}
    for tf in _SHOWN_PLAN_TFS:
        p = (plans or {}).get(tf)
        if isinstance(p, dict) and p.get("sma_proxy") is True:
            w = p.get("sma_window")
            ok = isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0
            out[tf] = int(w) if ok else None
    return out


# VIVEK grade ordering (A+/A/B+/WATCH).
_VIVEK_RANK = {"A+": 0, "A": 1, "B+": 2, "WATCH": 3}


def scan_vivek_market(market_key: str, limit: int | None = None, full: bool = True,
                      out_root: str | None = None, progress: bool = True,
                      universe: list | None = None,
                      frames: dict | None = None,
                      from_cache: int = 0) -> dict:
    """VIVEK (5.0-style) scan: 200 SMA reactions on the higher timeframes.

    Uses a long (VIVEK_DATA_PERIOD) daily history so a real Weekly 200 SMA can be
    computed. Produces rows carrying Entry / SL / TP1 / TP2 / TP3 + scale-outs and
    an A+/A/B+/WATCH grade with a plain-English reason.

    `frames` (deep daily history) may be passed in by the caller to AVOID a second
    download — run.py fetches this market's 5y history once, tops it up from the
    frame cache, and hands the same frames to the paper bot afterwards.
    """
    from . import vivek
    market = config.MARKETS[market_key]
    if universe is None:
        universe = load_universe(market_key, full=full)
        if limit:
            universe = universe[:limit]
    meta = {u["yf"]: u for u in universe}

    if frames is None:
        if progress:
            print(f"  downloading {len(universe)} {market.label} tickers "
                  f"({config.VIVEK_DATA_PERIOD}) for VIVEK ...", flush=True)
        from .data import identity_kwargs
        frames = _bars(market_key, [u["yf"] for u in universe], config.VIVEK_DATA_PERIOD,
                       **identity_kwargs(market_key, universe))

    now = dt.datetime.now(ZoneInfo(market.timezone))
    prev_grades = _load_prev_grades(out_root, market_key)   # for grade hysteresis

    results: list[dict] = []
    prices: dict[str, float] = {}        # last close for EVERY scanned symbol
    # ...and how old each of those closes is, in the MARKET's own calendar
    # (TOP100 #24). SPARSE ON PURPOSE: only symbols with age > 0 are recorded.
    # A scan publishes ~2,200 ASX marks and on a healthy run every one of them
    # is 0, so writing the zeros would roughly double the slim prices file to
    # say nothing. Absent therefore means fresh, which is also what every
    # existing reader assumes today — so an old page keeps working unchanged.
    price_age: dict[str, int] = {}
    # Per-ticker failures used to print behind `if progress:` and the only
    # production caller (run.py) passes progress=False, so a scheduled scan said
    # NOTHING about a name that threw every session (TOP100 #60). The print
    # below is kept for interactive runs; this counts them for the log line and
    # the payload regardless of who is watching.
    errors = scanerrors.ErrorLog(f"vivek [{market_key}]")
    # Separate log, because it is a separate failure with a separate blast
    # radius. A throw here does not cost a SETUP — the name is still scored
    # below — it costs the published MARK, and a held position with no mark is
    # priced off a stale one by the journal without saying so. A column rename
    # would empty `prices` for all 2,212 names at once and publish `{}`.
    price_errors = scanerrors.ErrorLog(f"vivek prices [{market_key}]")
    scanned = 0
    # Pipeline funnel (2026-07-29): how many names each stage dropped, so "is
    # a filter too restrictive?" is a number instead of a feeling. Counted at
    # the loop's own `continue` points — pure observation, no gate moves. The
    # stages are SEQUENTIAL (a name dropped for no_setup was never liquidity-
    # checked), so illiquid_setup counts names that HAD a setup and were too
    # thin — the exact rows a too-tight liquidity floor would be killing.
    funnel = {"no_setup": 0, "illiquid_setup": 0, "below_score": 0, "no_plan": 0}
    illiquid_sample: list[dict] = []   # the floor's kills, with volume context
    arriving: list[dict] = []          # the fenced two-leg subset (owner-ruled)
    for yf_ticker, df in frames.items():
        scanned += 1
        symbol = meta.get(yf_ticker, {}).get("symbol", yf_ticker)
        # Freshness measured on the RAW frame, in the MARKET's calendar
        # (TOP100 #23) — `now` above is already the market's local time.
        # Computed BEFORE the price snapshot (TOP100 #24) so that the mark and
        # its age are stamped from the same frame in the same breath. It used to
        # live below, inside the scoring block, which meant a name that failed
        # `evaluate` published a price and NO age — and a held position that has
        # dropped out of the setup list is exactly the row that gets priced off
        # cache for weeks. The mark's age must not depend on whether the name
        # happens to be a setup today.
        age = _frame_age_days(df, market.timezone)
        # Snapshot the latest close for the whole universe (not just setups), so
        # the journal can price any open position — including held names that are
        # no longer a current setup — straight from the scan, every run.
        try:
            if len(df):
                prices[symbol] = round(float(df["Close"].iloc[-1]), 8)
                if age > 0:
                    price_age[symbol] = age
        except Exception as e:
            price_errors.record(symbol, e)   # was a bare `pass` (TOP100 #60)
        try:
            # Pin to COMPLETED bars: drop a still-forming trailing bar so a name's
            # grade/plan doesn't wobble as the current session's bar fills in.
            df = _completed(market_key, df, now)
            if market_key == "crypto" and _dollar_peg(df):
                funnel["no_setup"] += 1      # a peg has no setup (#136)
                continue
            # evaluate() leaves its 3-Day frame here for build_plans (#97).
            resampled: dict = {}
            sig = vivek.evaluate(df, resampled=resampled)
            if sig is None:
                funnel["no_setup"] += 1
                continue
            turnover = _liquidity(df, market)
            if not math.isfinite(turnover):
                # NaN < floor is False: it would clear this floor, and the bot
                # exempts a row with no average from its own volume gates.
                raise ValueError("20-day turnover is not a number")
            if turnover < market.liquidity_min:
                funnel["illiquid_setup"] += 1
                # Volume context for the strategy audit (2026-07-29): is volume
                # ARRIVING in this thin name today? today's volume over the
                # name's own 20-day average. The except names the EXPECTED
                # frame defects (missing/renamed Volume column, empty tail,
                # unparseable values) and skipping the REPORT row on them is a
                # decision — the scan row was already dropped for liquidity a
                # line above, so nothing tradeable is lost. A broad handler
                # here would trip the repo's own bare-pass guard (TOP100 #60).
                try:
                    vol = df["Volume"].astype(float)
                    avg20 = float(vol.tail(20).mean() or 0.0)
                    rvol = round(float(vol.iloc[-1]) / avg20, 1) if avg20 > 0 else 0.0
                    illiquid_sample.append({
                        "symbol": symbol,
                        "dir": "LONG" if sig["direction"] == "long" else "SHORT",
                        "turnover": int(turnover),
                        "rvol": rvol,
                    })
                    # The "liquidity arriving" list (owner-ruled 2026-07-30):
                    # of the floor's kills, the two-leg subset where today's
                    # turnover ALONE clears the untouched floor AND today's
                    # volume is >= SCAN_ARRIVING_MIN_RVOL x the name's own
                    # average. The name is STILL DROPPED (this branch ends in
                    # `continue` exactly as before) — it is recorded for the
                    # fenced report file only, with no grade/plan/entry fields.
                    today_turnover = _turnover_today(df, market)
                    if (today_turnover >= market.liquidity_min
                            and rvol >= config.SCAN_ARRIVING_MIN_RVOL):
                        info = meta.get(yf_ticker, {})
                        arriving.append({
                            "symbol": symbol,
                            "name": info.get("name", symbol),
                            "sector": info.get("sector", ""),
                            "dir": "LONG" if sig["direction"] == "long" else "SHORT",
                            "price": round(float(df["Close"].iloc[-1]), 8),
                            "turnover_avg20": int(turnover),
                            "turnover_today": int(today_turnover),
                            "rvol": rvol,
                            # Same value as turnover_avg20, under the bot-gate
                            # field name (20d avg dollar volume, quote ccy) —
                            # the standing thin-row rule from the brief. The
                            # bot never reads this FILE; the field is here so
                            # no thin row anywhere lacks it.
                            "adv_usd": round(float(turnover), 2),
                            "fund": _fund_tag(info),
                            "is_product": _product_tag(info),
                        })
                except (KeyError, IndexError, TypeError, ValueError):
                    pass
                continue
            points, raw_grade, fired = vivek.score_and_grade(sig)
            if raw_grade is None:
                funnel["below_score"] += 1
                continue
            # Hysteresis: hold the prior (higher) grade through small score wobble.
            # Applied BEFORE the gate so a genuine un-arm / low-R:R still demotes.
            # Direction-aware (a LONG badge never survives onto a SHORT read) and
            # bounded (a hold can't renew itself forever off its own output).
            # DISPLAY-ONLY as of 2026-07-20 (review H2): the held grade is what
            # the row shows, but the bot buys off grade_raw below — a smoothing
            # device must never authorise an entry on a decayed setup.
            prev = prev_grades.get(symbol) or {}
            grade, held_runs = vivek.apply_grade_hysteresis(
                points, raw_grade, prev.get("grade"),
                prev_dir=prev.get("dir"),
                cur_dir="LONG" if sig["direction"] == "long" else "SHORT",
                held_runs=prev.get("held", 0))
            # Per-timeframe plans (Daily + 3-Day + Weekly) from the ONE engine.
            plans = vivek.build_plans(df, sig, resampled=resampled)
            if plans and all(_degenerate(p, sig["direction"]) for p in plans.values()):
                # Not one sane plan (#135): zero risk or a stop at/below zero on
                # every timeframe -- prices finer than the data's decimals. The
                # bot could take none of them either; the row is not published.
                funnel["no_plan"] += 1
                continue
            lv = plans.get("1D")
            # #7 (hc4-2): grade and headline the plan the BOT walks to -- the
            # first armed, complete plan in an entry cell -- when the row has
            # one; otherwise the first armed plan of any trigger, as before.
            gate_tf = (vivek.first_cell_tf(plans, config.VIVEK_BOT_ENTRY_CELLS)
                       or next((tf for tf in ("1W", "3D", "1D")
                                if (plans.get(tf) or {}).get("armed")), None))
            gate_plan = plans.get(gate_tf) if gate_tf else None
            armed = gate_plan is not None
            # H1 (2026-07-20): the row HEADLINE is the plan the system actually
            # trades — the gated timeframe when armed (1W > 3D > 1D, the same
            # order the bot prefers), falling back to the Daily plan when merely
            # watching. Before this the row always showed 1D numbers while the
            # gate/bot read the armed TF: a weekly-armed A+ displayed a different
            # entry/stop/R:R than the trade actually taken, and a weekly-armed
            # setup whose 1D plan was missing/bad was dropped from the scan
            # entirely.
            hp = gate_plan or lv
            if not hp or float(hp.get("rr") or 0) <= 0:
                funnel["no_plan"] += 1
                continue
            gate_rr = float(hp.get("rr") or 0)
            markers = vivek.build_markers(plans)
            # Selectivity gate: only ARMED setups (a trigger fired) earn A/A+;
            # otherwise the setup is WATCHING and capped at B+. Also demote on low
            # R:R. Applied to BOTH grades: `grade` (held, displayed) and
            # `grade_raw` (unsmoothed — what the bot is allowed to buy).
            grade, gate_notes = vivek.gate_grade(grade, gate_rr, armed)
            grade_raw, _ = vivek.gate_grade(raw_grade, gate_rr, armed)
            fired = fired + gate_notes
            # Entry-type chips reflect the FIRED trigger when armed; fall back to
            # the descriptive heuristic for watching setups.
            entry_types = ([gate_plan["entry_trigger"]] if armed and gate_plan.get("entry_trigger")
                           else vivek.entry_types(sig))

            info = meta.get(yf_ticker, {})
            close = sig["close"]
            detail = vivek.build_detail(sig, hp)
            is_long = sig["direction"] == "long"
            short_plans = _short_history_plans(plans)
            results.append({
                "symbol": info.get("symbol", yf_ticker),
                "name": info.get("name", yf_ticker),
                "sector": info.get("sector", ""),
                # DISPLAY-ONLY product flag — see _product_tag. The bot buys
                # off grade_raw and its own fund test; it never reads this.
                "is_product": _product_tag(info),
                "dir": "LONG" if is_long else "SHORT",
                "setup_type": "vivek",
                "grade": grade,                    # displayed (hysteresis-held, gated)
                "grade_raw": grade_raw,            # unsmoothed, gated — the bot buys off THIS
                "score": points,
                "score_max": config.VIVEK_SCORE_MAX,
                "chips": fired,
                "level_tf": sig["level_tf"],
                "level": sig["level"],
                "at_level": sig["at_level"],
                "reaction": sig["reaction"],
                "entry_types": entry_types,
                "armed": armed,
                "grade_held_runs": held_runs,      # hysteresis state, read back next scan
                "entry_trigger": hp.get("entry_trigger"),
                "trigger_bar": hp.get("trigger_bar"),
                # TOP100 #72 — is this row's HEADLINE level a real 200 SMA, or a
                # short-history stand-in? Taken from `hp`, the plan the row shows
                # and the bot reads, not from 1D, so it describes the number on
                # screen. The payload's top-level "sma": 200 is a config echo and
                # was the only thing saying 200 before this.
                "sma_proxy": bool(hp.get("sma_proxy")),
                "sma_window": hp.get("sma_window"),
                # Finding #55 -- the same, for every plan the row shows; sparse
                # (absent when each is a true 200). Display only.
                **({"sma_proxy_plans": short_plans} if short_plans else {}),
                "plans": plans,
                "markers": markers,
                "confluence": sig["confluence"],
                "price": round(close, 8),
                # Headline numbers = the TRADED plan (hp): gated TF when armed,
                # 1D fallback when watching. headline_tf labels the source.
                "headline_tf": gate_tf or "1D",
                "entry": hp["entry"], "stop": hp["stop"],
                "tp1": hp["tp1"], "tp2": hp["tp2"], "tp3": hp["tp3"],
                "scale": hp["scale"], "risk": hp["risk"],
                "rr": hp["rr"],
                "rr_text": f"{hp['rr']:.2f}:1",
                "data_age_days": age,   # 0 = fresh; >0 = reused cache (raw-frame age)
                "spark": _spark(df),
                "detail": detail,
                "analysis": vivek.narrative(info.get("symbol", yf_ticker), sig, hp,
                                            market.currency_symbol),
            })
        except Exception as e:
            errors.record(symbol, e)
            if progress:
                print(f"  warning: VIVEK {yf_ticker} -> {e}", flush=True)

    # Printed on EVERY run, including a clean one: "no line" and "the accounting
    # never ran" look identical in a log, and a standing `0 failed of 2212` is
    # what makes a jump to `41 failed` legible at a glance (TOP100 #60).
    errors.report(scanned)
    price_errors.report(scanned)
    _report_sma_proxies(results)
    # AFTER scoring/grading/gating, so a 4H plan cannot influence any of them.
    # The market KEY, not the MarketConfig: the 4H leg picks its source and
    # its ticker suffix off it (2026-09-28 review -- see _attach_h4_plans).
    _attach_h4_plans(results, market_key, frames)

    # Rank by VIVEK grade, then score, then R:R.
    _finalize_vivek(results)
    downloaded = len(frames)
    # Coverage over the lines a feed can price (finding #106, 2026-12-22). The
    # ASX directory lists about 208 codes, mostly debt, that no scan since
    # August has priced, so `coverage_pct` reads 90 on a perfect download. They
    # are left out of THIS figure only: `coverage_pct`, `universe_size` and the
    # funnel keep their meaning, and nothing is dropped from the universe.
    left_out = not_priceable(universe, frames)
    priceable = len(universe) - len(left_out)
    with_data = sum(1 for u in universe if u.get("yf") in frames)
    priceable_pct = round(100 * with_data / max(priceable, 1), 1)
    # Printed on every run, like the lines above: the scan log is where a
    # check-in reads coverage, and run.py's own line counts every line. It
    # names the two directory labels because "no industry class" would be
    # untrue on NASDAQ and crypto: every line there has a blank class, and one
    # with no data counts as missing, it is not left out.
    print(f"  priceable: {with_data}/{priceable} lines have data ({priceable_pct}%); "
          f"{len(left_out)} of {len(universe)} left out (filed Not Applic or "
          f"Class Pend, no data) [{market_key}]")

    # The "liquidity arriving" report file (owner-ruled 2026-07-30) — its OWN
    # artefact, never a payload key: the bot's entire input surface is this
    # function's RETURN VALUE, so a separate file cannot reach it by
    # construction. Present-and-empty when nothing qualifies (absent means an
    # older build; empty means "checked, none today" — different claims).
    # Written only when out_root is provided (run.py always provides it;
    # unit tests pass a tmp dir and read it back).
    if out_root:
        from . import output as _output
        _output.write_json(
            pathlib.Path(out_root) / f"{market_key}_arriving.json",
            {
                "schema_version": 1,
                "market": market_key,
                "generated_at": now.isoformat(timespec="seconds"),
                "rule": {
                    "floor": market.liquidity_min,
                    "min_rvol": config.SCAN_ARRIVING_MIN_RVOL,
                    "note": ("today's turnover alone >= floor AND today's volume >= "
                             "min_rvol x own 20d avg; report-only, never traded"),
                },
                "results": sorted(arriving, key=lambda r: -r["turnover_today"])[
                    :config.SCAN_ARRIVING_MAX],
            }, newline=True)

    return {
        "market": market.key,
        "label": market.label,
        "setup_type": "vivek",
        # Freshness + version stamp so the UI can show data age / coverage and
        # detect when committed data is a build behind the running code, instead
        # of silently hiding features that depend on newer fields.
        "schema_version": config.VIVEK_SCHEMA_VERSION,
        "code_sha": _code_sha(),
        "currency": market.currency,
        "currency_symbol": market.currency_symbol,
        "timezone": market.timezone,
        # The zone's abbreviation at the scan instant (AEDT in summer, AEST in
        # winter; EDT/EST); app.js reads it only as a key to the zone.
        "tz_label": now.tzname(),
        "generated_at": now.isoformat(timespec="seconds"),
        "scanned": scanned,
        "downloaded": downloaded,
        "from_cache": from_cache,                 # tickers reused from last-good cache
        "fresh": max(0, downloaded - from_cache),
        "universe_size": len(universe),
        "coverage_pct": round(100 * downloaded / max(len(universe), 1)),
        # Additive like `funnel` and `errors` below (no schema bump). The same
        # coverage over the lines a feed can price: universe_size = priceable +
        # not_priceable, where not_priceable counts the lines the directory
        # files under a no-class label that have no data this scan
        # (universe.not_priceable). 99.6 on a healthy ASX scan; on NASDAQ and
        # crypto, whose lines carry no such label, it is coverage_pct to one
        # decimal. A frame reused from the cache counts as data in both (see
        # `from_cache`). REPORT ONLY.
        "priceable": priceable,
        "not_priceable": len(left_out),
        "coverage_priceable_pct": priceable_pct,
        "score_max": config.VIVEK_SCORE_MAX,
        "sma": config.VIVEK_SMA,
        # Pipeline funnel (2026-07-29, additive like `errors` below — no schema
        # bump). Self-contained on purpose: a reader gets the whole story from
        # this one key without joining scanned/downloaded/errors themselves.
        # Identity, pinned by tests: with_data = no_setup + illiquid_setup +
        # below_score + no_plan + errors + setups.
        "funnel": {
            "universe": len(universe),
            "with_data": downloaded,
            **funnel,
            "errors": errors.payload()["errors"],
            "setups": len(results),
            "grades": dict(Counter(r["grade"] for r in results)),
            # The floor's kills where volume is ARRIVING (sorted by today's
            # multiple of the name's own 20-day average, capped) — evidence
            # for the owner's liquidity-exception decision, never a gate.
            "illiquid_sample": sorted(illiquid_sample,
                                      key=lambda r: -r["rvol"])[
                :config.SCAN_FUNNEL_ILLIQUID_SAMPLE_MAX],
            # COUNT only — the rows live in <market>_arriving.json, the fenced
            # report file nothing in scanner/broker/ opens (owner-ruled).
            "arriving": len(arriving),
        },
        "results": results,
        # Universe-wide last-close snapshot, for the RUNNER: run.py copies it
        # (and price_age) into the slim <market>_prices.json the journal reads,
        # and `published()` leaves both out of <market>_vivek.json, where
        # nothing reads them (REFINE200 #72).
        "prices": prices,
        # Sparse {symbol: days} for the marks above that are NOT from today's
        # session (TOP100 #24). Absent symbol = fresh. Lets the journal say a
        # mark is stale instead of drawing a cache-reused close as a live price.
        "price_age": price_age,
        # `errors` (int) + `error_sample` (capped list) — TOP100 #60. Additive,
        # so no VIVEK_SCHEMA_VERSION bump: the CI schema gates read
        # `schema_version` alone and every consumer reads named keys. Bumping
        # would mark every already-committed scan file as a build behind and
        # show a stale-data warning on the site until all three markets rescan.
        # Published even at zero, because "present and 0" is what distinguishes
        # "accounted for, none failed" from "this file predates the accounting".
        **errors.payload(),
        **price_errors.payload("price_"),
    }


def _attach_h4_plans(results: list[dict], market: str, frames: dict | None = None) -> None:
    """Give every published row a REAL 4H plan (owner, 2026-09-19).

    "I need to see genuine set ups forming on d and weekly 3d and then if i
    toggle down i want to see a genuine set up on the 4hr."

    Until this, the chart's 4H toggle drew real 4H candles and real 4H SMAs but
    borrowed the DAILY plan for its entry/stop/targets, and said so in a tooltip.
    So the 4H chip in the multi-timeframe strip echoed the Daily numbers and
    confirmed nothing. Now the 4H toggle shows a plan built from 4H bars.

    DISPLAY ONLY, and the fence is deliberate. This runs AFTER scoring, grading
    and `gate_tf`, and writes into ONE key -- `row["plans"]["4H"]`. `gate_tf`
    still considers only ("1W", "3D", "1D"), the headline plan `hp` is already
    chosen, and no score, grade, arming decision or bot input can see this. The
    engine's own "h4" LEVEL inside evaluate() is still the Daily-200 proxy;
    changing THAT moves scores and grades and is the owner's call, not this
    function's.

    DEGRADES, NEVER FAILS. Yahoo's intraday endpoint is flakier than its daily
    one and this runs inside a scheduled scan that commits the book. Any failure
    -- the whole download, one ticker, one resample -- leaves the row exactly as
    it was, which is today's behaviour: the chart falls back to the Daily plan
    and labels it. A 4H plan is a nicety; a scan that dies trying to draw one is
    not.
    """
    import time
    from . import vivek                 # deferred, matching scan_vivek_market

    if not config.VIVEK_H4_PLANS or not results:
        return
    rows = [r for r in results if r.get("yf") or r.get("symbol")]
    rows = rows[:config.VIVEK_H4_MAX_SYMBOLS]
    if not rows:
        return
    # The YAHOO/exchange ticker, not the bare symbol. Until 2026-09-28 this read
    # `r.get("yf") or r["symbol"]`, rows carry no "yf", and every ASX and crypto
    # 4H plan was drawn off a DIFFERENT instrument: "BHP" is the NYSE ADR, not
    # BHP.AX, and "ETH" is Ethan Allen (a 25.7 entry on a $2,695 coin). The
    # caller also passed the MarketConfig, so `market == "crypto"` never held.
    mkt = config.MARKETS.get(market)
    suffix = getattr(mkt, "suffix", "") or ""

    def yf_of(r):
        return r.get("yf") or f"{r['symbol']}{suffix}"

    tickers = [yf_of(r) for r in rows]
    # Crypto: each coin's 4h candles come from the venue its DAILY bars came
    # from (pinned), checked against the row's own price -- a first-listed
    # same-ticker token must not draw the plan. Stocks: Yahoo 1h, bucketed.
    # A venue with no 4h candles (Coinbase) is NOT pinned: those coins walk
    # the venues under the same price check instead of getting no plan.
    from .exchange_data import supports
    pin = {}
    for t in tickers:
        v = getattr((frames or {}).get(t), "attrs", {}).get("source")
        if v and supports(v, "4h"):
            pin[t] = v
    refs = {yf_of(r): r.get("price") for r in rows}
    t0 = time.time()
    try:
        frames = _bars(market, tickers, config.VIVEK_H4_PERIOD,
                       "4h" if market == "crypto" else config.VIVEK_H4_INTERVAL,
                       ref_prices=refs, pin=pin)
    except Exception as exc:                       # noqa: BLE001 - see DEGRADES above
        print(f"  h4: download failed ({type(exc).__name__}) - 4H toggles keep the Daily plan")
        return

    built = skipped = 0
    for row in rows:
        try:
            df = frames.get(yf_of(row))
            if df is None or df.empty:
                skipped += 1
                continue
            direction = "long" if str(row.get("dir") or "").upper() == "LONG" else "short"
            plan = vivek.build_h4_plan(df, direction)
            if not plan:
                skipped += 1
                continue
            row.setdefault("plans", {})["4H"] = plan
            # build_markers() already ran (before this pass, by design), so the
            # 4H entry has to bring its own or the toggle would draw a real plan
            # with no reaction/trigger marks on it.
            m4 = vivek.build_markers({"4H": plan}).get("4H") or []
            if m4:
                row.setdefault("markers", {})["4H"] = m4
            built += 1
        except Exception:                          # noqa: BLE001 - one bad ticker is not a scan
            skipped += 1
    armed = sum(1 for r in rows if (r.get("plans", {}).get("4H") or {}).get("armed"))
    print(f"  h4: {built}/{len(rows)} rows carry a real 4H plan ({armed} armed on 4H), "
          f"{skipped} fell back to the Daily plan - {time.time() - t0:.0f}s [{market}]")


def _report_sma_proxies(results: list[dict]) -> None:
    """Say how many of this market's levels are a real 200 SMA and how many aren't.

    TOP100 #72. `build_tf_plan` falls back to `min(VIVEK_SMA, bars)` when a frame
    is short, so a "200 SMA" level can be a 30-period one and the payload's
    top-level `"sma": 200` is a config echo that cannot contradict it. The count
    is printed on EVERY run, clean ones included: a standing `0 use a shorter
    proxy` is what makes the day it becomes 300 legible, and a line that only
    appears when something is wrong is a line nobody has a baseline for.

    The WARNING is scoped to `grade_raw` in TRADEABLE_GRADES rather than to every
    proxy, because that is the set the bot is allowed to buy — a WATCH-grade
    short-history name is a curiosity, an A+ one is a position sized off a level
    that is not the level the strategy is named after. Reporting only; nothing
    here filters, demotes or reorders anything.
    """
    if not results:
        return
    proxies = [r for r in results if r.get("sma_proxy")]
    print(f"  sma: {len(results) - len(proxies)}/{len(results)} setups key off a full "
          f"{config.VIVEK_SMA}-period level; {len(proxies)} use a shorter proxy")
    if not proxies:
        return
    windows = [int(r.get("sma_window") or 0) for r in proxies]
    buyable = sorted({str(r.get("symbol") or "?") for r in proxies
                      if r.get("grade_raw") in config.TRADEABLE_GRADES})
    print(f"    proxy windows {min(windows)}-{max(windows)} bars")
    if buyable:
        shown = ", ".join(buyable[:12]) + (" ..." if len(buyable) > 12 else "")
        print(f"    WARNING {len(buyable)} tradeable-grade setup(s) priced off a "
              f"proxy level: {shown}")


# Top-level keys the RUNNER holds and never publishes in <market>_vivek.json as
# they are: run.py copies the first two into the slim <market>_prices.json, the
# one file the journal reads them from (REFINE200 #72, ~27KB a market);
# `plan_odds` is stamped on the published rows below.
_RUNNER_ONLY_KEYS = ("prices", "price_age", "plan_odds")


def published(vk: dict, market_key: str, caps: dict | None = None,
              sectors: dict | None = None) -> dict:
    """The payload as PUBLISHED to <market>_vivek.json -- a copy, never `vk`.

    run.py hands `vk`'s in-memory rows to the paper bot AFTER the publish, so
    this NEVER mutates `vk` or any row in it: each row is copied before it is
    stamped. Two DISPLAY-ONLY stamps (REFINE200 #73/#157), so the deck can stop
    downloading the two cache sidecars to draw them:

      * `mcap` (whole currency units) + `mcap_asof` (YYYY-MM-DD the cap was
        fetched) from the market-cap cache (scanner/marketcaps.py), when it
        holds one -- the date travels with the number, so an old cap can be
        shown as old instead of passing for today's;
      * `sector`, ONLY where the row's own is blank, from the sector cache
        (scanner/sectorcache.py) -- the same fill app.js did in the browser.
        The bot's per-sector cap reads its OWN copy of the rows, enriched by
        vivek_run from the same cache; this copy never reaches it.

    A third, `odds` (owner, 2026-12-25): {"w", "t", "s"}, how many in 100 plans
    of this shape make money, reach target 1 or hit the stop first, off
    `vk["plan_odds"]`, which run.py works out beside the rows (scanner/plan_odds.py).
    Sparse: only a row the test behind them judged. Never on `vk`'s own rows.

    And it leaves out `_RUNNER_ONLY_KEYS`. `caps` / `sectors` default to the
    committed caches; tests pass their own."""
    from . import marketcaps, sectorcache
    caps = marketcaps.load_cache() if caps is None else caps
    smap = sectorcache.sector_map_for(market_key, sectors)
    odds = vk.get("plan_odds") or {}
    rows = []
    for r in vk.get("results") or []:
        if not isinstance(r, dict):
            rows.append(r)
            continue
        row = dict(r)
        sym = str(row.get("symbol") or "")
        if sym in odds:
            row["odds"] = odds[sym]
        if not str(row.get("sector") or "").strip():
            sec = smap.get(sym.upper())
            if sec:
                row["sector"] = sec
        ent = caps.get(f"{market_key}:{sym}") if isinstance(caps, dict) else None
        mc = marketcaps.mcap_for(caps, market_key, sym) if isinstance(ent, dict) else 0.0
        if mc > 0:
            row["mcap"] = int(round(mc))
            asof = str(ent.get("ts") or "")[:10]
            if asof:
                row["mcap_asof"] = asof
        rows.append(row)
    out = {k: v for k, v in vk.items() if k not in _RUNNER_ONLY_KEYS}
    out["results"] = rows
    return out


def _finalize_vivek(results: list[dict]) -> None:
    results.sort(key=lambda r: (_VIVEK_RANK.get(r["grade"], 9), -r["score"], -r["rr"]))


