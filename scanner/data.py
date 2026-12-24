"""Price history for every caller, through the one way in: ``fetch``.

Stocks are batched Yahoo downloads (``download``); crypto is the exchanges' own
daily candles (exchange_data.py). The frame cache lives here too.
"""

import datetime as dt
import gzip
import logging
import pathlib
import pickle
import random
import time
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from . import config

log = logging.getLogger(__name__)

# Last-good per-ticker frame cache. Yahoo throttling drops a variable slice of the
# universe every run; rather than letting those tickers vanish from the scan, we
# keep the last successful deep frame for each and reuse it (with honest aging)
# when a fresh download fails. The cache lives outside the committed tree and is
# restored across CI runs via actions/cache.
_CACHE_DIR = pathlib.Path(__file__).resolve().parents[1] / ".cache" / "frames"


def _cache_path(market_key: str) -> pathlib.Path:
    """One cache file per market -- and per SOURCE for crypto (2026-09-28).
    The pre-switch crypto cache holds Yahoo frames, including the wrong-token
    series the identity check now refuses (M, MNT: Yahoo priced different
    tokens at ~$0.0003). Reading it after the switch would back-fill them for
    up to FRAME_CACHE_MAX_AGE_DAYS, so exchange mode reads and writes its own
    file and starts clean; a revert to "yahoo" goes back to the old one."""
    if (market_key == "crypto" or market_key.endswith("-crypto")) and \
            str(getattr(config, "CRYPTO_DATA_SOURCE", "yahoo")) == "exchange":
        return _CACHE_DIR / f"{market_key}.exchange.pkl.gz"   # also ignition-crypto
    return _CACHE_DIR / f"{market_key}.pkl.gz"


def load_frame_cache(market_key: str) -> dict[str, pd.DataFrame]:
    """Last-good {ticker: DataFrame} for a market, or {} if no cache yet."""
    p = _cache_path(market_key)
    if not p.exists():
        return {}
    try:
        with gzip.open(p, "rb") as f:
            data = pickle.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        log.warning("frame cache: failed to load %s (%s) - ignoring", p, e)
        return {}


def save_frame_cache(market_key: str, frames: dict[str, pd.DataFrame]) -> None:
    """Persist the last-good frames for a market (atomic write). Gzip level 1:
    the default, 9, took ten times as long on every scan for a file 5% smaller."""
    if not frames:
        return
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = _cache_path(market_key)
    tmp = p.with_suffix(p.suffix + ".tmp")
    try:
        with gzip.open(tmp, "wb", compresslevel=1) as f:
            pickle.dump(frames, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(p)
    except Exception as e:
        log.warning("frame cache: failed to save %s (%s)", p, e)


def _frame_age_days(df: pd.DataFrame, tz: str | None = None) -> int:
    """How many days old the frame's most recent bar is (0 = today).

    MEASURED IN THE MARKET'S OWN CALENDAR when `tz` is given (2026-07-28,
    TOP100 #23). "Today" is a property of the exchange, not of whatever machine
    happens to be running the scan, and the bars are dated in exchange-local
    time — so comparing them against the runner's date compares two different
    calendars and is wrong by up to a day in BOTH directions:

      * ASX (UTC+10/+11) — a scan at 23:00 UTC Tuesday is Wednesday in Sydney.
        Tuesday's bar reads 0 days old against the UTC date and 1 against the
        ASX date. This is the dangerous direction: it UNDERSTATES staleness, and
        `vivek_bot`'s `stale_data` gate (VIVEK_BOT_MAX_DATA_AGE_DAYS) is what
        stops the bot opening a position on a cache-reused frame describing a
        market that has since moved.
      * NASDAQ (UTC-4/-5) — the mirror image: a scan at 01:00 UTC reads the
        session that closed four hours ago as a day old and can refuse a
        perfectly fresh frame.

    `tz` defaults to None, which keeps the old naive comparison, because the
    fallback has to be something and a wrong timezone would be worse than none.
    Every caller in the scan path passes the market's own zone; `scan.py`
    already had `ZoneInfo(market.timezone)` in hand one line away.
    """
    # Resolve the zone SEPARATELY from the arithmetic. Folding it into the block
    # below would make an unknown zone return 0 — i.e. "perfectly fresh" — which
    # is the one answer a freshness check must never give by accident.
    today = None
    if tz:
        try:
            today = dt.datetime.now(ZoneInfo(tz)).date()
        except Exception as e:                                    # noqa: BLE001
            log.warning("frame age: unusable timezone %r (%s) - falling back to "
                        "the runner's own date, which can be a day out", tz, e)
    if today is None:
        today = dt.datetime.now().date()
    try:
        last = df.index[-1]
        last = last.to_pydatetime() if hasattr(last, "to_pydatetime") else last
        return max(0, (today - last.date()).days)
    except Exception:
        return 0


def bar_is_forming(last_idx, now: dt.datetime, tz: str,
                   final_hm: tuple[int, int] | None) -> bool:
    """Is a daily bar dated `last_idx` still forming at `now`? One rule for the
    report-only lenses (Momentum, Ignition, Specs); each passes its market's
    zone and the local (hour, minute) its bar is final, or None when the bar
    forms all day (crypto, whose bar rolls at 00:00 UTC).

    A bar dated after the local date is forming by definition: the day rolled
    over while the download ran, or the source serves tomorrow's candle.
    """
    try:
        last = pd.Timestamp(last_idx).date()
    except Exception:
        return False
    local = now.astimezone(ZoneInfo(tz))
    if last != local.date():
        return last > local.date()
    return final_hm is None or (local.hour, local.minute) < final_hm


def completed_bars(df: pd.DataFrame, now: dt.datetime, tz: str,
                   final_hm: tuple[int, int] | None) -> pd.DataFrame:
    """`df` without its forming bars: the last one, or the last two when the
    source also served a bar dated tomorrow (Coinbase, 25 Nov to 14 Dec 2026).
    Dropping only one left today's half-day bar screened as a finished one."""
    n = len(df)
    while n and bar_is_forming(df.index[n - 1], now, tz, final_hm):
        n -= 1
    return df if n == len(df) else df.iloc[:n]


def merge_with_cache(market_key: str, fresh: dict[str, pd.DataFrame],
                     tickers: list[str],
                     refused=(), rejected_venues: dict | None = None
                     ) -> tuple[dict[str, pd.DataFrame], dict]:
    """Fill tickers Yahoo dropped this run from the last-good cache, then refresh
    the cache with everything we now hold (capped to the current universe).

    `refused` / `rejected_venues` (fetch()'s report): coins with no frame this
    run whose listings were REJECTED -- a same-ticker stranger (identity) or a
    delisted pair's frozen klines (age). The cache only knows a ticker is
    missing, not why, so for these it must not hand back a frame FROM A
    REJECTED VENUE (the stranger it just refused, or the same frozen klines),
    nor one whose venue it cannot tell: such a coin is not back-filled and is
    dropped from the saved cache (2026-09-28 reviews). A cached frame from a
    venue that was NOT rejected -- LIT's Yahoo series, on a run where Yahoo
    was merely throttled and only Binance's dead pair answered -- is the
    ordinary transient miss the cache exists for, and is reused as before.
    Without the venue map every refused coin is blocked.

    Returns (merged_frames, stats) where stats reports fresh vs reused counts so
    the scan can stamp honest coverage/aging.
    """
    cache = load_frame_cache(market_key)
    # Every frame fetched this run carries WHEN (config VIVEK_BOT_MAX_MARK_AGE_H):
    # the stamp is pickled with the frame, so a frame the cache hands back on a
    # later run still says how old its price is -- a re-save must never renew it.
    fetched_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for df in fresh.values():
        if df is not None:
            df.attrs[FETCHED_AT] = fetched_at
            df.attrs.pop(CACHE_REUSED, None)
    merged = dict(fresh)
    reused = 0
    rv = rejected_venues or {}
    blocked = set()
    for t in set(refused or ()):
        v = venue_of(cache, t)
        bad = rv.get(t)
        if bad is None or v is None or v in bad:
            blocked.add(t)
    wanted = set(tickers) - blocked
    # A cached frame is only DATA for so long (TOP100 #24). Past the ceiling it
    # is a fossil, and a fossil's last close is published as a live mark and used
    # to mark held positions and test their stops. See FRAME_CACHE_MAX_AGE_DAYS.
    max_age = int(getattr(config, "FRAME_CACHE_MAX_AGE_DAYS", 0) or 0)
    mkt = config.MARKETS.get(market_key) if hasattr(config, "MARKETS") else None
    tz = getattr(mkt, "timezone", None)
    fossils: list[str] = []
    for t in sorted(wanted):
        if t in merged or t not in cache:
            continue
        if max_age and _frame_age_days(cache[t], tz) > max_age:
            fossils.append(t)
            continue
        merged[t] = _as_reused(cache[t])
        reused += 1
    # Persist only current-universe tickers so the cache doesn't accumulate
    # delisted names forever; freshly downloaded frames overwrite stale ones.
    # A fossil is NOT re-saved: it is already excluded from `merged`, so a run
    # with anything at all to save is also the run that drops it from disk. Note
    # `save_frame_cache` refuses to write an EMPTY dict — so a run in which
    # Yahoo returned nothing leaves the fossil on disk rather than wiping a
    # cache that will be useful the moment Yahoo comes back. That guard wins on
    # purpose: the fossil is refused at read time on every later run regardless,
    # so nothing reaches the scanner off it and the only cost is disk.
    # A reused frame is saved as it was loaded (the untagged original), with its
    # ORIGINAL fetch stamp, so its age keeps growing for as long as it is reused.
    save_frame_cache(market_key, {t: (df if t in fresh else cache[t])
                                  for t, df in merged.items() if t in wanted})
    stats = {"fresh": len(fresh), "reused": reused, "merged": len(merged),
             "universe": len(tickers), "stale_dropped": len(fossils),
             "refused": len(blocked & set(tickers))}
    if reused:
        log.info("frame cache: reused %d cached tickers Yahoo dropped (now %d/%d)",
                 reused, len(merged), len(tickers))
    if fossils:
        # WARNING, not info: these names have silently left the scan. Named,
        # because "12 dropped" is not something anyone can act on.
        log.warning("frame cache [%s]: %d cached tickers are older than %dd and "
                    "were NOT reused - they leave this scan rather than be priced "
                    "off stale bars: %s", market_key, len(fossils), max_age,
                    ", ".join(fossils[:12]) + (" ..." if len(fossils) > 12 else ""))
    return merged, stats

# The full ASX universe has many thin/suspended names; silence yfinance's noisy
# per-ticker "possibly delisted" warnings — we skip those tickers anyway.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)


def _fetch_batch(batch: list[str], period: str, interval: str,
                 retries: int, backoff: list[float], **ask) -> pd.DataFrame | None:
    """Download one batch, retrying with an escalating back-off on failure.

    Yahoo throttles bursty requests (429). A short 2–4s wait isn't enough to
    recover, so each retry waits progressively longer (config.DATA_BACKOFF, with
    jitter) before re-requesting the SAME batch — patience keeps coverage high
    rather than discarding 100+ tickers at the first sign of throttling.

    `ask` = what else yfinance is asked for (download_seen); nothing, as
    download() calls it, is the prices adjusted for splits and dividends.
    """
    ask = dict(auto_adjust=True) | ask
    for attempt in range(retries + 1):
        try:
            data = yf.download(
                batch, period=period, interval=interval,
                group_by="ticker", threads=True, progress=False, **ask,
            )
            if data is not None and len(data):
                return data
            reason = "empty result (likely throttled)"
        except Exception as e:
            reason = f"{type(e).__name__}: {e}"
        if attempt < retries:
            wait = backoff[min(attempt, len(backoff) - 1)] * (0.8 + 0.4 * random.random())
            log.warning("batch attempt %d/%d failed (%s) - backing off %.1fs",
                        attempt + 1, retries + 1, reason, wait)
            time.sleep(wait)
    return None


def _download_pass(tickers: list[str], period: str, interval: str, chunk: int,
                   retries: int, backoff: list[float], pause: float,
                   label: str, take=pd.DataFrame.dropna, **ask) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """One pass over `tickers` in batches. Returns (frames, failed_tickers).
    `take` = what is kept of a ticker's frame: its rows without a gap, or the closes people saw.

    Fast by default — healthy batches incur only a tiny jittered pause. A longer
    cooldown is used ONLY after several consecutive batches fail (clear heavy
    throttling), so normal runs never pay for it.
    """
    frames: dict[str, pd.DataFrame] = {}
    failed: list[str] = []
    consecutive_fail = 0
    n_batches = (len(tickers) + chunk - 1) // chunk

    for bi, start in enumerate(range(0, len(tickers), chunk)):
        if start:
            time.sleep(pause * (0.6 + 0.8 * random.random()))
        batch = tickers[start:start + chunk]
        data = _fetch_batch(batch, period, interval, retries, backoff, **ask)

        if data is None or len(data) == 0:          # whole batch unavailable this pass
            failed.extend(batch)
            consecutive_fail += 1
            log.warning("[%s] batch %d/%d (%d tickers) no data after %d attempts",
                        label, bi + 1, n_batches, len(batch), retries + 1)
            if consecutive_fail >= config.DATA_HEAVY_AFTER and bi + 1 < n_batches:
                cooldown = config.DATA_HEAVY_COOLDOWN * (0.8 + 0.4 * random.random())
                log.warning("[%s] heavy throttling (%d batches failed in a row) - cooling %.0fs",
                            label, consecutive_fail, cooldown)
                time.sleep(cooldown)
            continue
        consecutive_fail = 0

        dropped_rows = 0
        dropped_tickers = 0
        for ticker in batch:
            try:
                df = data[ticker].copy() if isinstance(data.columns, pd.MultiIndex) else data.copy()
                # Count, never change, what dropna() removes (audit B30): a row
                # with ANY NaN field goes. All-NaN rows are batch padding (a
                # ticker with fewer sessions than its batch-mates); the rows
                # worth a line are the PARTIAL ones, a real bar with one field
                # missing (a NaN Volume, say), which the series is stitched over.
                # The count is observability only: it can never fail a ticker.
                try:
                    partial = int((df.isna().any(axis=1) & df.notna().any(axis=1)).sum())
                except Exception:
                    partial = 0
                df = take(df)
                if partial:
                    dropped_rows += partial
                    dropped_tickers += 1
                if len(df):
                    frames[ticker] = df
                else:
                    failed.append(ticker)          # empty → up for the recovery sweep
            except Exception as e:
                failed.append(ticker)
                log.warning("[%s] %s: %s: %s", label, ticker, type(e).__name__, e)
        if dropped_rows:
            log.info("[%s] batch %d/%d: dropna removed %d partly-NaN rows across %d tickers",
                     label, bi + 1, n_batches, dropped_rows, dropped_tickers)
    return frames, failed


def download(tickers: list[str], period: str | None = None,
             interval: str = "1d", chunk: int | None = None,
             retries: int | None = None, sweep: set | None = None) -> dict[str, pd.DataFrame]:
    """Download OHLCV for many tickers, returned as {ticker: DataFrame}.

    Strategy: a FAST main pass (short retry waits) gets the bulk quickly; then a
    single RECOVERY SWEEP re-tries only the tickers that failed — after a brief
    cooldown — to reclaim coverage lost to transient throttling. Healthy runs
    (no failures) skip the sweep entirely and stay fast; throttled runs recover
    most of what a slow-but-patient single pass would have, in less time.

    `sweep` = the tickers worth that second ask (None: every one that failed).
    A universe holds names Yahoo has never carried -- 216 on the ASX, about 30
    coins -- so no run was ever "healthy": each waited 45 to 90 s to ask for
    them again and got none (2026-12-21). The scan passes carried_by_yahoo().
    """
    period = period or config.DATA_PERIOD
    chunk = chunk or config.DATA_CHUNK
    retries = config.DATA_RETRIES if retries is None else retries
    backoff = config.DATA_BACKOFF
    pause = config.DATA_BATCH_PAUSE
    total = len(tickers)

    frames, failed = _download_pass(tickers, period, interval, chunk, retries, backoff, pause, "pass 1")

    # Recovery sweep: re-try the failed tickers once. Only worth it when this was
    # partial throttling (we got *some* data) rather than a total outage.
    again = failed if sweep is None else [t for t in failed if t in sweep]
    if again and frames and len(failed) < total:
        cooldown = config.DATA_RECOVERY_COOLDOWN * (0.8 + 0.4 * random.random())
        log.info("recovery sweep: %d/%d failed pass 1 - cooling %.0fs then retrying %d",
                 len(failed), total, cooldown, len(again))
        time.sleep(cooldown)
        more, _ = _download_pass(again, period, interval, chunk, retries, backoff, pause, "recovery")
        frames.update(more)
        log.info("recovery sweep: reclaimed %d/%d tickers", len(more), len(again))

    got = len(frames)
    cov = 100.0 * got / total if total else 0.0
    log.info("download: %d/%d tickers (%.0f%% coverage)", got, total, cov)
    if total and got == 0:
        log.error("download: ZERO tickers returned for %d requested - upstream data source likely down", total)

    return frames


def seen_closes(df: pd.DataFrame) -> pd.Series:
    """The close people saw on each day, from an unadjusted Yahoo frame.

    Yahoo's plain Close has no dividends taken off, but it is already divided by
    every later split. Multiplying by the ratio of every split dated AFTER a day
    gives that day's own price back (a 2-for-1 split has the ratio 2, a 1-for-10
    consolidation 0.1; the day of the split already trades at the new price). Read
    off the frame as it came: a split can stand on a row without a price (a halt, an
    empty row, a day after the last bar), and dropping that row first would lose it."""
    ratio = df["Stock Splits"].where(df["Stock Splits"] > 0, 1.0)
    after = ratio[::-1].cumprod()[::-1].shift(-1, fill_value=1.0)
    return (df["Close"] * after).dropna()


def download_seen(tickers: list[str], period: str) -> dict[str, pd.Series]:
    """{ticker: the close people saw on each day} (seen_closes), with download()'s
    batches, retries, pauses and recovery sweep. A SEPARATE request with the
    adjustment off and the splits asked for: nothing that scans, grades or trades
    calls it, only the insider rule's exam (scanner/insider_trial.py), which has to
    hold a price typed on a form years ago against that day's own price."""
    ask = {"auto_adjust": False, "actions": True}
    how = (period, "1d", config.DATA_CHUNK, config.DATA_RETRIES, config.DATA_BACKOFF, config.DATA_BATCH_PAUSE)
    closes, failed = _download_pass(tickers, *how, "seen", seen_closes, **ask)
    if failed and closes:
        cooldown = config.DATA_RECOVERY_COOLDOWN * (0.8 + 0.4 * random.random())
        log.info("seen closes: %d/%d failed - cooling %.0fs then retrying", len(failed), len(tickers), cooldown)
        time.sleep(cooldown)
        closes.update(_download_pass(failed, *how, "seen, recovery", seen_closes, **ask)[0])
    log.info("seen closes: %d/%d tickers", len(closes), len(tickers))
    return closes


# ── market-aware bars: the ONE entry point for anything that prices crypto ───

# A pinned venue -> the kline sources that ARE that venue (Binance's public
# API and its market-data mirror serve the same candles).
_PIN_SOURCES = {"binance_vision": ("binance_vision", "binance"),
                "binance": ("binance_vision", "binance"),
                "bybit": ("bybit",), "coinbase": ("coinbase",)}


def fetch(market_key: str, tickers: list[str], period: str | None = None,
          interval: str = "1d", ref_prices: dict | None = None,
          ref_tol: float | None = None, pin: dict | None = None,
          anchors: dict | None = None, require_identity: bool = False,
          **kw) -> tuple[dict[str, pd.DataFrame], dict]:
    """({ticker: frame}, source report) -- what the scan, the paper bot and
    the kill switch price through, so crypto can never come from two sources
    depending on which path asked (owner, 2026-09-28: "make the VIVEK crypto
    scan and paper bot go to the binance or bybit ... so it's all in SYNC").

    crypto with config.CRYPTO_DATA_SOURCE == "exchange": public exchange daily
    klines per coin (scanner/exchange_data.py -- exact 00:00 UTC closes, quote
    volume), Yahoo only for the coins no exchange lists (and only when
    CRYPTO_YAHOO_FALLBACK). Every other market, or "yahoo": `download()`
    exactly as before. Tickers keep their Yahoo spelling ("QNT-USD") either
    way, so every caller's keys are unchanged.

    `interval` "1d" (the scan, the bot, the lens) or "4h" (the display-only
    4H plans). Yahoo has no 4h, so a Yahoo leg asks for 1h and vivek's
    resampler buckets it -- the same bins an exchange's 4h candles already
    sit in.

    `ref_prices` {ticker: CoinGecko price} arms the IDENTITY CHECK
    (`ref_tol`, default config.CRYPTO_IDENTITY_TOL; build the kwargs with
    identity_kwargs, which anchors instead when the prices are old): a source --
    exchange OR Yahoo -- whose latest close is not that coin's price is
    rejected for it, and a coin no source confirms is left out rather than
    scanned as a same-ticker stranger. Such tickers -- and those whose only
    listing was a delisted pair's frozen klines -- are listed in
    report["refused"] so the frame cache never back-fills them.

    `anchors` {ticker: (YYYY-MM-DD, recorded price)} prove identity WITHOUT a
    current reference: a venue's frame must reproduce a price the system
    already recorded for the coin on that date (exchange_data.anchor_ok). An
    anchor beats a reference -- a real move since cannot fail it -- and is
    what the kill switch, the book's off-universe fetch and a CoinGecko-down
    universe use (held_price_kwargs / identity_kwargs). `require_identity`
    refuses a frame nothing vouches for. Each accepted frame records how it
    was checked in attrs["identity"] ("anchor" | "ref" | "none").

    `pin` {ticker: venue} asks that venue only (the 4H plans, drawn from the
    venue the daily bars came from). A pinned venue that fails gives no frame.

    The report: `source_of` {ticker: venue}, `by_source` counts, `dead`
    venues (refused the runner), `yahoo_fallback` count, `identity_rejected`,
    `stale_rejected` (a venue whose newest bar is too old: a delisted pair),
    `precision_rejected` (a Yahoo series too coarse to plan on: `quantised`),
    `refused`, and `unchecked` (tickers priced with no reference at all).
    """
    tickers = list(tickers)
    yahoo_iv = {"4h": "1h"}.get(interval, interval)
    # A daily Yahoo leg keeps the exact call shape `download` always had.
    ykw = dict(kw) if yahoo_iv == "1d" else {**kw, "interval": yahoo_iv}
    if market_key == "crypto" and str(getattr(config, "CRYPTO_DATA_SOURCE", "yahoo")) == "exchange":
        from . import exchange_data
        suffix = config.MARKETS["crypto"].suffix
        base = {t: (t[:-len(suffix)] if suffix and t.endswith(suffix) else t) for t in tickers}
        refs = {base[t]: v for t, v in (ref_prices or {}).items() if t in base}
        days = exchange_data.period_days(period or config.DATA_PERIOD)
        # Pinned tickers go to their venue ONLY; the rest walk every venue.
        pins = {t: str((pin or {}).get(t) or "") for t in tickers}
        groups: dict[tuple, list[str]] = {}
        to_yahoo: list[str] = []
        for t in tickers:
            v = pins[t]
            if v == "yahoo":
                to_yahoo.append(t)
            else:
                groups.setdefault(_PIN_SOURCES.get(v, ()), []).append(t)
        rejected: dict[str, list] = {}
        stale: dict[str, list] = {}
        precision: dict[str, list] = {}
        frames: dict[str, pd.DataFrame] = {}
        source_of: dict[str, str] = {}
        dead: dict = {}
        errors: dict = {}
        no_exchange: list = []
        for srcs, ts in groups.items():
            ex, rep = exchange_data.download_klines(
                [base[t] for t in ts], days=days, sources=srcs or None,
                interval=interval, ref_prices={base[t]: refs[base[t]] for t in ts if base[t] in refs},
                ref_tol=ref_tol, require_identity=require_identity,
                anchors={base[t]: (anchors or {})[t] for t in ts if (anchors or {}).get(t)})
            for k, v in (rep.get("identity_rejected") or {}).items():
                rejected.setdefault(k, []).extend(v)
            for k, v in (rep.get("stale_rejected") or {}).items():
                stale.setdefault(k, []).extend(v)
            for k, v in (rep.get("dead") or {}).items():
                dead.setdefault(k, v)
            for k, v in (rep.get("errors") or {}).items():
                errors[k] = errors.get(k, 0) + v
            for t in ts:
                f = ex.get(str(base[t]).upper())
                if f is not None and len(f):
                    frames[t] = f
                    source_of[t] = f.attrs.get("source", "exchange")
                elif not srcs:
                    # Unpinned and no exchange has it: the Yahoo fallback.
                    # A PINNED coin whose venue failed does not fall back.
                    no_exchange.append(base[t])
                    to_yahoo.append(t)
        fb: dict[str, pd.DataFrame] = {}
        if to_yahoo and getattr(config, "CRYPTO_YAHOO_FALLBACK", True):
            asked = set(to_yahoo)
            fb = {t: f for t, f in download(to_yahoo, period=period, **ykw).items()
                  if t in asked}
            for t, f in list(fb.items()):
                how = exchange_data.identity_of(f, (ref_prices or {}).get(t), (anchors or {}).get(t),
                                                ref_tol, require_identity)
                if how is None:
                    rejected.setdefault(base[t], []).append("yahoo")
                    del fb[t]
                    continue
                if quantised(f):
                    # Prices too fine for Yahoo's decimals (#135): refused like
                    # a stranger, and the cache must not refill it either.
                    precision.setdefault(base[t], []).append("yahoo")
                    del fb[t]
                    continue
                f.attrs["source"] = "yahoo"
                f.attrs["identity"] = how
                frames[t] = f
                source_of[t] = "yahoo"
        # Refused = no source is THIS coin (identity) or only a delisted pair
        # listed it (age gate). Either way the cache must not refill it: its
        # last frame is the stranger's, or the same frozen klines, 10 days on.
        no_live = ({str(k).upper() for k in rejected} | {str(k).upper() for k in stale}
                   | {str(k).upper() for k in precision})
        refused = sorted(t for t in tickers if t not in frames and base[t].upper() in no_live)
        bad_by = {str(k).upper(): set(v) for k, v in rejected.items()}
        for k, v in list(stale.items()) + list(precision.items()):
            bad_by.setdefault(str(k).upper(), set()).update(v)
        report = {"mode": "exchange", "dead": dead, "errors": errors,
                  "no_exchange": sorted(no_exchange),
                  "yahoo_fallback": len(fb), "source_of": source_of,
                  "identity_rejected": dict(sorted(rejected.items())),
                  "stale_rejected": dict(sorted(stale.items())),
                  "precision_rejected": dict(sorted(precision.items())),
                  "refused": refused,
                  "rejected_venues": {t: sorted(bad_by.get(base[t].upper(), ())) for t in refused},
                  "pinned_missing": sorted(t for t in tickers if pins[t] and t not in frames),
                  "unchecked": sum(1 for f in frames.values()
                                   if f.attrs.get("identity") == "none")}
    else:
        frames = download(tickers, period=period, **ykw)
        coarse = (sorted(t for t, f in frames.items() if quantised(f))
                  if market_key == "crypto" else [])
        for t in coarse:                      # #135, the same refusal on the Yahoo path
            del frames[t]
        report = {"mode": "yahoo", "dead": {}, "errors": {}, "no_exchange": [],
                  "yahoo_fallback": 0, "source_of": {t: "yahoo" for t in frames},
                  "identity_rejected": {}, "stale_rejected": {},
                  "precision_rejected": {t: ["yahoo"] for t in coarse}, "refused": coarse,
                  "rejected_venues": {t: ["yahoo"] for t in coarse},
                  "pinned_missing": [], "unchecked": 0}
    by: dict[str, int] = {}
    for v in report["source_of"].values():
        by[v] = by.get(v, 0) + 1
    report["by_source"] = dict(sorted(by.items(), key=lambda kv: -kv[1]))
    if report["mode"] == "exchange":
        log.info("fetch [%s]: %s; dead %s; yahoo fallback %d",
                 market_key, report["by_source"], report["dead"], report["yahoo_fallback"])
        if report["unchecked"]:
            log.warning("fetch [%s]: identity check OFF for %d coin(s) -- no reference "
                        "price (no CoinGecko price in the universe)", market_key,
                        report["unchecked"])
    return frames, report


def quantised(df) -> bool:
    """True when a frame's prices are too fine for the feed's decimals to carry
    (REFINE200 #135): its last CRYPTO_QUANTISED_BARS closes before the newest
    take CRYPTO_QUANTISED_MAX_DISTINCT or fewer values.

    Yahoo stores crypto at 6 decimals, so a coin under a millionth of a dollar
    (BTT 3.7e-7, HTX 1.65e-6) has a history of one or two repeated ticks while
    its NEWEST close -- the one the identity check reads -- carries full
    precision. Every plan built on that history is nonsense: HTX published
    entry = stop = 2e-06 with zero risk under a "3.0:1"; BTT a price 2.7x too
    high and a negative stop. The newest bar is left out because it is the one
    that still looks right. A frame too short to tell is not refused. Only
    ever removes a coin; no tradeable series repeats one price for 30 days."""
    bars = int(getattr(config, "CRYPTO_QUANTISED_BARS", 0) or 0)
    most = int(getattr(config, "CRYPTO_QUANTISED_MAX_DISTINCT", 0) or 0)
    if df is None or bars <= 0 or most <= 0:
        return False
    try:
        closes = df["Close"].astype(float).dropna().iloc[-(bars + 1):-1]
    except (KeyError, TypeError, ValueError):
        return False
    return len(closes) >= bars and int(closes.nunique()) <= most


def identity_kwargs(market_key: str, items: list, cache_key: str | None = None) -> dict:
    """fetch() kwargs that arm the identity check for a universe-wide fetch.

    Fresh universe: every coin is checked against CoinGecko's current price at
    CRYPTO_IDENTITY_TOL. Universe from the last-good SNAPSHOT (CoinGecko down,
    items flagged `cg_stale`): the prices may be hours old, and neither a
    wider band nor a venue pin is safe -- two pre-merge reviews (2026-09-28)
    broke both, each by pricing a HELD coin on a same-ticker stranger. So each
    coin whose last IDENTITY-CHECKED frame is in the frame cache gets a
    HISTORY ANCHOR instead: a venue's frame must reproduce that cached frame's
    last completed close (exchange_data.anchor_ok) -- a real move since cannot
    fail it, a stranger does, and an outage at one venue falls through to the
    next. A coin with no such frame keeps the tight band against the old
    price; one with neither is refused for the run (`require_identity`), so
    a snapshot with no prices at all admits nothing unchecked. `cache_key` is
    the frame cache to read (default: the market's)."""
    refs = {i["yf"]: i.get("cg_price") for i in items or [] if i.get("yf")}
    out = {"ref_prices": refs, "ref_tol": float(config.CRYPTO_IDENTITY_TOL),
           "anchors": {}, "require_identity": False}
    if market_key != "crypto" or not any(i.get("cg_stale") for i in items or []):
        return out
    cache = load_frame_cache(cache_key or market_key)
    anchors = {}
    for t in refs:
        a = anchor_of(cache.get(t))
        if a:
            anchors[t] = a
    out.update(anchors=anchors, require_identity=True,
               ref_prices={t: p for t, p in refs.items() if t not in anchors})
    log.warning("identity: CoinGecko snapshot in use -- %d coin(s) anchored to their last "
                "checked frame, %d checked against old prices, the rest refused",
                len(anchors), sum(1 for p in out["ref_prices"].values() if p))
    return out


def anchor_of(df) -> tuple | None:
    """(date, close) of a frame's last COMPLETED bar, if the frame was itself
    identity-checked (attrs["identity"] "ref"/"anchor"): an unchecked frame
    must never become the evidence the next check trusts. The second-to-last
    bar, because a frame is cached with its forming bar still on the end."""
    if df is None or len(df) < 2 or getattr(df, "attrs", {}).get("identity") not in ("ref", "anchor"):
        return None
    try:
        day = pd.Timestamp(df.index[-2]).strftime("%Y-%m-%d")
        px = float(df["Close"].iloc[-2])
    except Exception:  # noqa: BLE001
        return None
    return (day, px) if px > 0 else None


FETCHED_AT = "fetched_at"      # attrs: UTC ISO time the frame was downloaded
CACHE_REUSED = "cache_reused"  # attrs: True when merge_with_cache back-filled it


def _as_reused(df: pd.DataFrame) -> pd.DataFrame:
    """A cached frame handed back for a ticker the source skipped this run,
    tagged so a reader can tell it from a fresh one. A shallow copy: the
    object loaded from the cache stays untagged and is what gets re-saved."""
    out = df.copy(deep=False)
    out.attrs = {**(df.attrs or {}), CACHE_REUSED: True}
    return out


def mark_age_h(df, now: dt.datetime | None = None) -> float:
    """How old this frame's price is, in hours, for a reader about to treat
    its last close as the CURRENT price (config VIVEK_BOT_MAX_MARK_AGE_H).

    0.0 for any frame the frame cache did not back-fill -- fetched this run,
    or never through merge_with_cache at all. Hours since the ORIGINAL fetch
    for a frame the cache reused. inf for a reused frame whose age cannot be
    read (cached before fetch stamps existed): an unknown age must never read
    as fresh."""
    attrs = getattr(df, "attrs", None) or {}
    if not attrs.get(CACHE_REUSED):
        return 0.0
    try:
        t = pd.Timestamp(attrs.get(FETCHED_AT))
        if pd.isna(t):
            return float("inf")
        if t.tzinfo is None:
            t = t.tz_localize("UTC")
        ref = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
        if ref.tzinfo is None:
            ref = ref.tz_localize("UTC")
        return max(0.0, (ref - t).total_seconds() / 3600.0)
    except Exception:  # noqa: BLE001
        return float("inf")


def judged_at(df, now: dt.datetime) -> dt.datetime | None:
    """The moment a frame's LAST BAR is to be judged forming or final (owner,
    24 Dec 2026, his number 9).

    `now` for any frame the frame cache did not back-fill. For a REUSED frame,
    its ORIGINAL fetch time, on `now`'s own clock: the frame still ends on the
    bar it was downloaded with, so a price read at 13:10 is an intraday price
    however late the scan that reuses it runs, and must never be read as that
    day's close. A stamp later than `now` (a skewed clock) is judged at `now`.

    None for a reused frame whose fetch time cannot be read: the caller treats
    its last bar as FORMING (mark_age_h's rule: unknown is never fresh)."""
    attrs = getattr(df, "attrs", None) or {}
    if not attrs.get(CACHE_REUSED):
        return now
    try:
        t = pd.Timestamp(attrs.get(FETCHED_AT))
        if pd.isna(t):
            return None
        if t.tzinfo is None:
            t = t.tz_localize("UTC")
        at = t.to_pydatetime()
        if now.tzinfo is None:
            at = at.astimezone(dt.timezone.utc).replace(tzinfo=None)
        else:
            at = at.astimezone(now.tzinfo)
        return min(at, now)
    except Exception:  # noqa: BLE001
        return None


def carried_by_yahoo(market_key: str) -> set | None:
    """The tickers Yahoo has served this market before (their last-good frame
    came from it; a stock's names no venue): download()'s `sweep`. None with no
    cache to tell from, which sweeps every failure."""
    cache = load_frame_cache(market_key)
    if not cache:
        return None
    return {t for t in cache if venue_of(cache, t) in (None, "yahoo")}


def venue_of(frames: dict, ticker: str | None) -> str | None:
    """The venue a frame came from (fetch() stamps every crypto frame's
    attrs["source"]; the stamp survives the frame cache's pickle)."""
    df = frames.get(ticker) if ticker else None
    src = getattr(df, "attrs", {}).get("source") if df is not None else None
    return str(src) if src else None


def held_price_kwargs(positions: list) -> dict:
    """fetch() kwargs that price HELD crypto (the kill switch, the book's
    off-universe fetch) as ITS OWN coin, on whatever venue answers.

    The HISTORY ANCHOR is the position's stored `anchor` (the real last
    completed close of the frame that last priced it), else -- for a row
    stamped before anchors existed -- `day_marks[D]`, the mark it took into
    day D, i.e. roughly the D-1 close. A venue's frame must close within
    CRYPTO_ANCHOR_TOL of it on that date: a same-ticker stranger fails it,
    a real move since cannot. (Venue pins stood here for an hour; a review showed a pinned
    venue could re-list a different token with no check at all, and that a
    pinned venue's outage froze the mark.) A position opened today, or with
    no marks yet, is checked against its last accepted mark at the ordinary
    band; a quote either check refuses leaves it on its stamped mark (the
    kill switch's fallback) or unpriced (the book), never on a stranger."""
    suffix = config.MARKETS["crypto"].suffix
    anchors, refs = {}, {}
    for p in positions or []:
        if p.get("market") != "crypto" or not p.get("symbol"):
            continue
        yf = f"{p['symbol']}{suffix}"
        a = _stored_anchor(p) or _day_mark_anchor(p)
        if a:
            anchors[yf] = a
        elif (p.get("last_mark") or p.get("entry") or 0) > 0:
            refs[yf] = float(p.get("last_mark") or p.get("entry"))
    return {"anchors": anchors, "ref_prices": refs, "ref_tol": float(config.CRYPTO_IDENTITY_TOL)}


def _stored_anchor(pos: dict) -> tuple | None:
    """The position's `anchor` [date, close]: the last completed close of the
    identity-checked frame that last priced it (vivek_run._stamp_identity).
    Preferred over day_marks: it is a real close, so neither a lagging mark
    nor a venue that publishes yesterday late (Yahoo) can make the real coin
    fail it."""
    a = pos.get("anchor")
    try:
        day, px = str(a[0])[:10], float(a[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return (day, px) if px > 0 and len(day) == 10 else None


def held_fetch_period(kwargs: dict, floor_days: int = 5) -> str:
    """The shortest yfinance-valid period that still contains every anchor
    date (the kill switch asks for "5d"; an anchor older than that would make
    every held coin fail -- exactly when the bot has stopped marking)."""
    days = floor_days
    today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    for day, _ in (kwargs.get("anchors") or {}).values():
        try:
            days = max(days, int((today - pd.Timestamp(day)).days) + 2)
        except Exception:  # noqa: BLE001
            continue
    for cap, name in ((5, "5d"), (28, "1mo"), (88, "3mo"), (180, "6mo"), (360, "1y")):
        if days <= cap:
            return name
    return "2y"


def _day_mark_anchor(pos: dict) -> tuple | None:
    """(D-1, day_marks[D]) for the latest day D the position was ALREADY held
    going into (opened before D), else None."""
    marks = pos.get("day_marks") or {}
    opened = str(pos.get("opened_at") or pos.get("entry_date") or "")[:10]
    for day in sorted(marks, reverse=True):
        if opened and day <= opened:
            continue
        try:
            px = float(marks[day])
            prev = (pd.Timestamp(day) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            continue
        if px > 0:
            return (prev, px)
    return None


def source_summary(report: dict) -> dict:
    """The published half of a fetch() report (the per-ticker map stays out:
    rows carry their own `data_source`)."""
    return {"mode": report.get("mode"), "by_source": report.get("by_source") or {},
            "dead": report.get("dead") or {}, "errors": report.get("errors") or {},
            "no_exchange": list(report.get("no_exchange") or [])[:60],
            "yahoo_fallback": report.get("yahoo_fallback", 0),
            "identity_rejected": report.get("identity_rejected") or {},
            "stale_rejected": report.get("stale_rejected") or {},
            "precision_rejected": report.get("precision_rejected") or {},
            "refused": list(report.get("refused") or []),
            "pinned_missing": list(report.get("pinned_missing") or []),
            "unchecked": report.get("unchecked", 0)}

