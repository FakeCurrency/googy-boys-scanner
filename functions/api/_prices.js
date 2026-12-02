/* Shared price/candle helpers for the API Functions (Cloudflare Workers runtime).
 *
 * This file exports helpers only — it has no request handler, so it is bundled
 * into the Functions that import it and is never itself a routable endpoint.
 *
 * Design goals (resilience + consistency):
 *   • Live prices never depend on a single upstream. Everything uses Yahoo
 *     across BOTH hosts (query1 → query2) before giving up. Crypto can ask
 *     Binance first, but only when PRICES_TRY_BINANCE=1 (see serverBinance).
 *   • Historical candles are trimmed to a target bar-count per range so every
 *     asset type returns a consistent-length series for the chart.
 *   • Every fetch has a timeout and is wrapped so one dead source can't hang or
 *     crash the caller — failures degrade to the next source, then to null.
 */

const UA = "Mozilla/5.0 (compatible; VivekBetaScanner/1.0)";
const YH_HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"];
// Binance's market-data mirror FIRST (2026-09-28): it is the host the scan
// engine itself reads (scanner/exchange_data.py) and the one measured to
// answer from everywhere -- api.binance.com geo-blocks some regions (451 from
// US hosts). Same klines, same prices; the main API is the fallback.
const BINANCE_HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"];
const BINANCE_PAGE = 1000;         // Binance's per-request kline cap
const BINANCE_MAX_PAGES = 4;       // 4000 bars: 5y daily / ~5.5 months hourly, bounded subrequests

/** Whether the SERVER-side Binance leg runs at all (REFINE200 #76, 2026-10-14).
 *
 *  MEASURED 2026-09-28 (ops.yml site-probe, paths=/api/price...): from
 *  Cloudflare's servers Binance never answers -- BNB and QNT asked src=binance
 *  came back source "yahoo", TAO came back 502. Every crypto chart and quote
 *  therefore paid for two dead Binance hosts before reaching Yahoo. The chart
 *  reads Binance from the BROWSER instead (chart.js binanceDirectBars /
 *  binanceDirectPrice) and this proxy is its fallback, so the leg is OFF unless
 *  PRICES_TRY_BINANCE=1 is set in Cloudflare Pages env vars -- re-measure with
 *  site-probe before setting it. */
export function serverBinance(env) {
  return Boolean(env && env.PRICES_TRY_BINANCE === "1");
}

/** True if the symbol is a crypto pair by its SUFFIX (-USD, -USDT, USDT).
 *
 *  A bare base used to count too, off a list of 30 common coins (REFINE200
 *  #167): ATOM, LINK, OP, LTC, SOL, TRX, APT and SEI are also US equity tickers
 *  (Atomera, Interlink Electronics, ...), so /api/quote?sym=LINK quoted
 *  Chainlink. Every crypto caller on the site already sends "<base>-USD" or
 *  type=crypto, so the suffix (or the type hint) is the whole rule. */
export function isCryptoSymbol(sym) {
  const s = String(sym || "").toUpperCase();
  return /-USD$/.test(s) || /USDT$/.test(s) || /-USDT$/.test(s);
}

/** Normalise any crypto symbol to its Binance USDT pair (BTC-USD → BTCUSDT). */
export function binanceSymbol(sym) {
  const base = String(sym || "").toUpperCase()
    .replace(/-USD$/, "").replace(/-USDT$/, "").replace(/USDT$/, "");
  return base + "USDT";
}

/** Normalise any crypto symbol to its Yahoo pair (BDX → BDX-USD, BDXUSDT → BDX-USD).
 * Crypto MUST be queried on Yahoo as "<base>-USD"; a bare base like "BDX" resolves
 * to a same-named EQUITY (BDX = Becton Dickinson), which is the wrong instrument. */
export function yahooCryptoSymbol(sym) {
  const base = String(sym || "").toUpperCase()
    .replace(/-USD$/, "").replace(/-USDT$/, "").replace(/USDT$/, "");
  return base + "-USD";
}

/** Map our chart intervals to Binance kline intervals. */
function binanceInterval(interval) {
  return ({
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "60m": "1h", "1h": "1h", "1d": "1d", "1wk": "1w", "1mo": "1M",
  })[interval] || "1d";
}

/** Target bar-count per range so all asset types return a consistent-length series.
 *
 * DEPTH (2026-08-15): 5y/10y/max used to cap at 1000 bars, which silently cut
 * every "5y" DAILY request to ~4 years (equities) and ~2.7 years (7-day crypto)
 * — the weekly view is resampled from this pull, so the flagship Weekly SMA-200
 * had ~11 valid points on ASX and could not be computed at all on crypto.
 * 1900 covers 5y of 7-day crypto (1827) and 5y of equity sessions (~1265) with
 * slack; 2600 gives 10y of equity sessions. Chart-page only (lazy), never on
 * the deck first-paint. Binance klines are hard-capped at 1000 by the exchange
 * (fetchBinanceCandles clamps) — VIVEK crypto charts use the Yahoo path. */
export function targetBars(range, interval) {
  // HOURLY IS RANGE-AWARE (2026-09-22). This branch returned a flat 750 for
  // every intraday interval regardless of the range asked for, so a `2y&1h`
  // request came back as ~750 hourly bars -- about 125 ASX sessions, five
  // months. Both the 5.0 and the Momentum charts bucket that into their 4H
  // pane, so BOTH have been drawing a 4H chart with roughly a fifth of the
  // history the caller asked for; the momentum chart just made it visible by
  // putting a 200 EMA on it.
  //
  // Yahoo serves ~730 days of 1h. Two years is ~504 ASX sessions x 6 hours =
  // ~3,024 bars (NASDAQ ~3,276 at 6.5), so 3,300 covers the deepest honest
  // request without inviting a trim. The finer intraday intervals stay at 750:
  // they are the scalp path, nothing asks them for two years, and deep 1m
  // history is a different cost question.
  if (interval === "1h" || interval === "60m") {
    return ({ "1d": 10, "5d": 40, "1mo": 160, "3mo": 450, "6mo": 900 })[range] || 3300;
  }
  if (["1m", "5m", "15m", "30m"].includes(interval)) return 750;
  return ({
    "1d": 2, "5d": 5, "1mo": 22, "3mo": 66, "6mo": 130,
    "1y": 260, "2y": 520, "5y": 1900,
    // Deep ranges are served by the STITCHER below, so their caps have to allow
    // the whole span (~252 sessions a year) instead of the old flat 2600, which
    // silently trimmed 25 years back to about ten.
    "10y": 2700, "15y": 4000, "20y": 5300, "25y": 6600, "max": 6600,
  })[range] || 260;
}

/* ── TIME BUDGET (audit A6, 2026-12-02) ──────────────────────────────────────
 * Every upstream call has its own timeout, but history() runs its legs one
 * after another (EODHD, the deep stitch at 2 hosts x 9 s, then the single-range
 * fallback at 2 hosts x 9 s), so a hanging Yahoo held a chart request ~36-45 s.
 * The endpoints now pass an absolute `deadline` (ms since the epoch) down every
 * leg: each call's timeout is clipped to what is left, and a call that would
 * start after the deadline throws instead -- which every caller already treats
 * as that source failing. No deadline = the old per-call behaviour. */
export function budgetMs(timeout, deadline = null) {
  if (deadline == null) return timeout;
  const left = deadline - Date.now();
  if (!(left > 0)) {
    const e = new Error("price deadline exceeded");
    e.name = "DeadlineError";
    throw e;
  }
  return Math.min(timeout, left);
}

/* AbortSignal.timeout, or the AbortController + setTimeout equivalent where a
 * runtime lacks it. */
function timeoutSignal(ms) {
  if (typeof AbortSignal !== "undefined" && AbortSignal && typeof AbortSignal.timeout === "function") {
    return AbortSignal.timeout(ms);
  }
  const ctrl = new AbortController();
  setTimeout(() => ctrl.abort(), ms);
  return ctrl.signal;
}

async function timedFetch(url, opts = {}, timeout = 9000, deadline = null) {
  const ms = budgetMs(timeout, deadline);
  return fetch(url, { ...opts, signal: timeoutSignal(ms), cf: { cacheTtl: 0 } });
}

/* Cancel a body nobody will read (audit A8): a non-OK upstream answer used to
 * be dropped with its stream still open. Never throws. */
export function discardBody(res) {
  try {
    const p = res && res.body && typeof res.body.cancel === "function" ? res.body.cancel() : null;
    if (p && typeof p.catch === "function") p.catch(() => {});
  } catch (_) { /* best-effort */ }
}

/** Fetch a Yahoo v8 chart result, trying both hosts before failing. */
export async function fetchYahooChart(sym, { interval = "1d", range = "1d", timeout = 9000, deadline = null } = {}) {
  let lastErr;
  for (const host of YH_HOSTS) {
    try {
      const url = `https://${host}/v8/finance/chart/${encodeURIComponent(sym)}` +
        `?interval=${interval}&range=${range}&events=div`;
      const res = await timedFetch(url, { headers: { "User-Agent": UA, "Accept": "application/json" } }, timeout, deadline);
      if (!res.ok) { discardBody(res); lastErr = new Error(`yahoo ${res.status}`); continue; }
      const data = await res.json();
      const result = data?.chart?.result?.[0];
      if (!result) { lastErr = new Error("yahoo: empty result"); continue; }
      return result;
    } catch (e) { lastErr = e; }
  }
  throw lastErr || new Error("yahoo: all hosts failed");
}

/** Live Binance spot price (or null on any failure). */
export async function fetchBinancePrice(sym, timeout = 6000, deadline = null) {
  for (const host of BINANCE_HOSTS) {
    try {
      const r = await timedFetch(`${host}/api/v3/ticker/price?symbol=` +
        encodeURIComponent(binanceSymbol(sym)), {}, timeout, deadline);
      if (!r.ok) { discardBody(r); continue; }
      const j = await r.json();
      if (j && j.price != null) return +j.price;
    } catch (_) { /* next host */ }
  }
  return null;
}

/** Binance klines → candle objects ({time:sec, o,h,l,c,volume}); [] on failure.
 *
 *  PAGED (2026-09-28): one request is capped at 1000 bars, which is ~2.7 years
 *  of daily candles -- short of the weekly 200-SMA the VIVEK chart reads. Now
 *  that the crypto scan reads Binance, its chart must too, at full depth: pages
 *  walk BACKWARD with endTime until `limit` bars or the listing date.
 *
 *  VOLUME IS QUOTE (USDT) VOLUME, k[7], unrounded (REFINE200 #168): the scan
 *  builds Volume from k[7] (scanner/exchange_data.py) and treats it as USD for
 *  liquidity and Ignition's 3x trigger, and Yahoo's crypto volume is USD too.
 *  k[5] is the BASE volume in coins, which understates a breakout's spike by
 *  the price move and changed units with the source. */
export async function fetchBinanceCandles(sym, { interval = "1d", limit = 260, timeout = 9000,
                                                  deadline = null } = {}) {
  const want = Math.max(1, Math.min(limit, BINANCE_PAGE * BINANCE_MAX_PAGES));
  const planned = Math.ceil(want / BINANCE_PAGE);
  // A LATER PAGE FAILING (audit A5, 2026-12-02) used to `break` and return the
  // pages already walked as if they were the whole request -- a 429 on page 2
  // served ~2.7 years labelled as five, ok:true and edge-cached -- while a
  // THROWN failure on the same page discarded them and tried the next host.
  // Now both shapes are the same: the walked pages are kept as a PARTIAL
  // series (the array carries `partial: true` and `missingPages`), the next
  // host is still tried for a complete one, and the longest partial is
  // returned only if no host completes. history() marks it partial, and
  // /api/price serves a partial answer no-store and never edge-caches it.
  let best = null;
  for (const host of BINANCE_HOSTS) {
    const got = [];
    let pages = 0;
    let broken = false;
    try {
      let endTime = null;
      for (let page = 0; page < BINANCE_MAX_PAGES && got.length < want; page++) {
        const n = Math.min(BINANCE_PAGE, want - got.length);
        const url = `${host}/api/v3/klines?symbol=${encodeURIComponent(binanceSymbol(sym))}` +
          `&interval=${binanceInterval(interval)}&limit=${n}` +
          (endTime == null ? "" : `&endTime=${endTime}`);
        let rows;
        try {
          const r = await timedFetch(url, {}, timeout, deadline);
          if (!r.ok) { discardBody(r); throw new Error(`binance ${r.status}`); }
          rows = await r.json();
          if (!Array.isArray(rows)) throw new Error("binance: not a kline list");
        } catch (e) {
          if (!got.length) throw e;                 // nothing yet: this host failed outright
          broken = true;                            // a later page failed: keep what was walked
          break;
        }
        if (!rows.length) break;                    // walked back past the listing date
        got.unshift(...rows);
        pages++;
        if (rows.length < n) break;                 // reached the listing date
        endTime = rows[0][0] - 1;
      }
    } catch (_) { /* next host */ }
    if (!got.length) continue;                      // this host had nothing: try the next
    const seen = new Set();
    const candles = got
      .filter((k) => (seen.has(k[0]) ? false : (seen.add(k[0]), true)))
      .sort((a, b) => a[0] - b[0])
      .map((k) => ({
        time: Math.floor(k[0] / 1000),
        open: +k[1], high: +k[2], low: +k[3], close: +k[4],
        volume: k[7] == null ? 0 : +k[7],
      }));
    if (!broken) return candles;
    candles.partial = true;
    candles.missingPages = Math.max(1, planned - pages);
    if (!best || candles.length > best.length) best = candles;
  }
  return best || [];
}

/* ── DEEP HISTORY (2026-09-19) ────────────────────────────────────────────────
 * Owner: the charts started in Sept 2021 on EVERY symbol and the weekly 200-SMA
 * had only ~52 of 251 bars to stand on, which is the level the whole lens is
 * built to read.
 *
 * Asking Yahoo for range=max does NOT fix it: measured on 14 symbols, 14 came
 * back COARSER than daily (BHP returned 156 bars to span 38.7 years, i.e.
 * quarterly candles). The coarsening is a function of the REQUESTED RANGE, not
 * of how old the data is -- so several shallow windows, asked for by explicit
 * date, come back at true 1d granularity where one deep window does not.
 * Measured: 5 x 5-year windows = 6345 daily bars over 25 years, 0 of 5 chunks
 * degraded, median bar spacing exactly 1.0 day.
 *
 * WHY PLAIN CONCATENATION IS SAFE, and it was not assumed. yahooCandles() below
 * rescales every bar by adjclose/close for basis parity with the engine. If
 * Yahoo back-adjusted each response relative to ITS OWN last bar, every seam
 * between windows would introduce a fake price jump -- fatal on a chart whose
 * purpose is reading levels. So it was tested first: two deliberately
 * overlapping windows were compared on the dates they share, and the ratio came
 * back 1.000000 (min, median and max) across 253 shared sessions on all six
 * symbols. The adjustment is ABSOLUTE, so windows agree about a date and can be
 * joined with no rescaling. scripts/data_depth.py holds that test; re-run it
 * before trusting this if Yahoo ever changes.
 */
const DEEP_YEARS = { "10y": 10, "15y": 15, "20y": 20, "25y": 25, "max": 25 };
const DEEP_CHUNK_YEARS = 5;          // the window size proven to stay at 1d

export function deepYears(range) {
  return DEEP_YEARS[range] || 0;
}

/* One Yahoo chart call for an explicit date window, both hosts:
 * { result, transient }. `transient` says whether the failure may pass on a
 * retry (a timeout, a network error, a 408/429/5xx) as opposed to Yahoo
 * answering that it has nothing for the window (another 4xx -- a symbol younger
 * than the window, which is not a gap). */
async function yahooWindowAttempt(sym, { p1, p2, interval = "1d", timeout = 9000, deadline = null } = {}) {
  let transient = false;
  for (const host of YH_HOSTS) {
    try {
      const url = `https://${host}/v8/finance/chart/${encodeURIComponent(sym)}` +
        `?interval=${interval}&period1=${Math.floor(p1)}&period2=${Math.floor(p2)}&events=div`;
      const res = await timedFetch(url, { headers: { "User-Agent": UA, "Accept": "application/json" } }, timeout, deadline);
      if (!res.ok) {
        discardBody(res);
        const st = Number(res.status);
        if (st === 408 || st === 429 || st >= 500) transient = true;
        continue;
      }
      const data = await res.json();
      const result = data?.chart?.result?.[0];
      if (result) return { result, transient: false };
    } catch (_) { transient = true; /* try the other host, then give up on this window */ }
  }
  return { result: null, transient };
}

/** One Yahoo chart call for an explicit date window. null on failure. */
export async function fetchYahooWindow(sym, opts = {}) {
  return (await yahooWindowAttempt(sym, opts)).result;
}

/** Deep daily history, stitched from chunked date windows.
 *
 * Windows are fetched IN PARALLEL (5 subrequests, well inside a Worker's
 * budget) because sequential chunks would add ~1.5s to every chart open.
 * An OLDER window that Yahoo says it has nothing for is SKIPPED, not fatal: a
 * symbol younger than the span legitimately 400s on the windows before it
 * existed, and half a chart beats none. The NEWEST window failing is fatal
 * (REFINE200 #160): the stitch would be the older windows alone -- a chart
 * that silently ends five years ago, served ok:true and edge-cached, with the
 * dividend chip and the basis read off a 2021 window -- so it returns no
 * candles and history() falls through to its single-range path. Bars are
 * deduped by timestamp (adjacent windows share their boundary session) and
 * sorted ascending, so a source that answers newest-first or repeats a seam
 * bar cannot double-count.
 *
 * A HOLE IS NOT A SKIP (audit A1, 2026-12-02). A MIDDLE window that timed out
 * on both hosts used to be dropped like a pre-listing one, so a 25y chart
 * came back as 2001-2011 joined to 2016-2026 with nothing flagged, served
 * ok:true and edge-cached, with long SMAs straddling the hole. Now:
 *   - a window that failed TRANSIENTLY (timeout, network, 408/429/5xx) is
 *     retried ONCE, the retries in parallel;
 *   - a window still failing after that is MISSING when it failed transiently
 *     (it may hold data) or when an OLDER window came back (it is a hole in
 *     the middle of a real series);
 *   - `missing` counts them, and history() marks the answer partial, which
 *     /api/price serves no-store and never edge-caches. */
export async function fetchYahooDeep(sym, { years = 25, interval = "1d",
                                            chunkYears = DEEP_CHUNK_YEARS, deadline = null } = {}) {
  const now = Math.floor(Date.now() / 1000);
  const yearSec = 365 * 86400;
  const spans = [];
  for (let k = 0; k < years; k += chunkYears) {
    // +1 day of overlap at each seam so a boundary session cannot fall between
    // two windows; the dedupe below removes the duplicate.
    const p2 = now - k * yearSec + 86400;
    const p1 = now - Math.min(k + chunkYears, years) * yearSec;
    spans.push({ p1, p2 });
  }
  const attempt = ({ p1, p2 }) => yahooWindowAttempt(sym, { p1, p2, interval, deadline });
  // Indexed by window, NEWEST FIRST (k = 0) -- never filtered before reading [0].
  const tries = await Promise.all(spans.map(attempt));
  const retry = tries.map((t, i) => (t.result || !t.transient ? null : i)).filter((i) => i != null);
  if (retry.length) {
    const again = await Promise.all(retry.map((i) => attempt(spans[i])));
    retry.forEach((i, j) => { tries[i] = again[j]; });
  }
  const windows = tries.map((t) => t.result);

  let oldestOk = -1;
  windows.forEach((w, i) => { if (w) oldestOk = i; });
  const missing = tries.filter((t, i) => !t.result && (t.transient || i < oldestOk)).length;

  const newest = windows[0];
  if (!newest) return { candles: [], result: null, chunks: 0, missing, windows: windows.length };
  const results = windows.filter(Boolean);

  const byTime = new Map();
  for (const r of results) {
    for (const c of yahooCandles(r)) {
      if (!byTime.has(c.time)) byTime.set(c.time, c);
    }
  }
  const candles = [...byTime.values()].sort((a, b) => a.time - b.time);
  // `result` is the NEWEST window — the one whose dividend events, adjusted
  // flag and live price describe the tape the chart is actually reading now.
  return { candles, result: newest, chunks: results.length, missing, windows: windows.length };
}

/** Yahoo chart result → clean candle objects (nulls dropped).
 *
 * BASIS PARITY (2026-08-15): the scanner computes every level on
 * dividend/split-ADJUSTED prices (yfinance auto_adjust=True, scanner/data.py),
 * while Yahoo's raw quote arrays are unadjusted — so raw bars put the engine's
 * levels on the wrong side of the chart's own SMAs. Measured the day this
 * shipped: RHC/AIA/SDF (all A+ weekly-lens) each drew price BELOW a raw-basis
 * weekly 200-SMA while the engine had it reacting from ABOVE (drift +2.9–4.9%).
 * Each bar is therefore scaled by adjclose/close so chart bars share the
 * engine's arithmetic. adjclose is absent on intraday intervals — those stay
 * raw, which is fine: the intraday window is too recent for adjustments to
 * matter, and the LAST bar's factor is 1 by construction either way (adjclose
 * back-adjusts history relative to the latest close). */
export function yahooCandles(result) {
  const ts = result?.timestamp || [];
  const q = result?.indicators?.quote?.[0] || {};
  const adj = result?.indicators?.adjclose?.[0]?.adjclose || null;
  const { open = [], high = [], low = [], close = [], volume = [] } = q;
  const out = [];
  for (let i = 0; i < ts.length; i++) {
    const o = open[i], h = high[i], l = low[i], c = close[i];
    if (o == null || h == null || l == null || c == null) continue;  // skip padded gaps
    let f = 1;
    if (adj) {
      const a = adj[i];
      // Guard: a missing/zero/absurd factor falls back to raw for THAT bar
      // rather than fabricating a price (f must be finite and positive).
      if (a != null && c > 0) { const r = a / c; if (Number.isFinite(r) && r > 0) f = r; }
    }
    out.push(f === 1
      ? { time: ts[i], open: +o, high: +h, low: +l, close: +c, volume: volume[i] == null ? 0 : Math.round(volume[i]) }
      : { time: ts[i], open: +(o * f).toFixed(8), high: +(h * f).toFixed(8),
          low: +(l * f).toFixed(8), close: +(c * f).toFixed(8),
          volume: volume[i] == null ? 0 : Math.round(volume[i]) });
  }
  return out;
}

/** True when a Yahoo chart result carries an adjusted-close series (i.e. the
 *  candles yahooCandles() built from it are on the scan's adjusted basis). */
export function isAdjusted(result) {
  return Boolean(result?.indicators?.adjclose?.[0]?.adjclose);
}

/** Median spacing (seconds) between consecutive bars, over the last ≤20 gaps.
 *  null with fewer than 3 bars (not enough evidence to judge). */
export function barSpacing(candles) {
  if (!candles || candles.length < 3) return null;
  const tail = candles.slice(-21);
  const gaps = [];
  for (let i = 1; i < tail.length; i++) gaps.push(tail[i].time - tail[i - 1].time);
  gaps.sort((a, b) => a - b);
  return gaps[Math.floor(gaps.length / 2)];
}

const INTERVAL_SEC = {
  "1m": 60, "5m": 300, "15m": 900, "30m": 1800, "60m": 3600, "1h": 3600,
  "1d": 86400, "1wk": 604800, "1mo": 2629800,
};

/** INTERVAL HONESTY (2026-08-15): Yahoo silently DEGRADES the interval when a
 *  range is too deep for it — measured live: CBA.AX range=max&interval=1d came
 *  back as 420 MONTHLY bars from 1991, labelled as if daily. The proxy could
 *  not tell, so neither could the chart. Median bar spacing > 1.8× the
 *  requested interval ⇒ the series is coarser than asked for. Weekend/holiday
 *  gaps do not trip this: the MEDIAN daily gap in a Mon–Fri run is still 86400. */
export function intervalDegraded(candles, interval) {
  const want = INTERVAL_SEC[interval];
  const got = barSpacing(candles);
  if (!want || !got) return false;
  return got > want * 1.8;
}

/** Trim a candle series to the last `n` bars (keeps lengths consistent). */
export function trimCandles(candles, n) {
  return n > 0 && candles.length > n ? candles.slice(candles.length - n) : candles;
}

/** The live price a Yahoo chart result carries in its meta (any request shape). */
function metaPrice(result) {
  const m = result?.meta;
  const px = m?.regularMarketPrice ?? m?.previousClose ?? null;
  return px == null ? null : +px;
}

/**
 * Resilient live price with a source-aware fallback chain. The Binance leg
 * runs only when the caller passes tryBinance (serverBinance(env)).
 * @returns {{price:number|null, source:string|null, delayed:boolean}}
 */
export async function livePrice(sym, assetType, prefer = null, { tryBinance = false, deadline = null } = {}) {
  const crypto = assetType ? assetType === "crypto" : isCryptoSymbol(sym);
  if (crypto && tryBinance && prefer !== "yahoo") {
    const b = await fetchBinancePrice(sym, 6000, deadline);
    if (b != null) return { price: +b, source: "binance", delayed: false };
  }
  // Crypto must be queried on Yahoo as "<base>-USD" (a bare base resolves to a
  // same-named equity); stocks/commodities use the symbol as-is.
  const ySym = crypto ? yahooCryptoSymbol(sym) : sym;
  try {
    const result = await fetchYahooChart(ySym, { interval: "1d", range: "1d", deadline });
    const px = metaPrice(result);
    if (px != null) return { price: px, source: "yahoo", delayed: !crypto };
  } catch (_) { /* give up */ }
  return { price: null, source: null, delayed: false };
}

/** EODHD symbol dialect: ASX is ".AU" (not Yahoo's ".AX"), bare US tickers get
 *  ".US". Indices (^…), forex (=X) and anything already odd return null →
 *  caller falls through to Yahoo. */
export function eodhdSymbol(sym) {
  const s = String(sym || "").toUpperCase();
  if (!s || /[\^=]/.test(s)) return null;
  if (/\.AX$/.test(s)) return s.replace(/\.AX$/, ".AU");
  if (/\./.test(s)) return null;          // other exchange suffixes: not mapped yet
  return s + ".US";
}

/** EODHD EOD candles on the SCAN's adjusted basis (o/h/l/c scaled by
 *  adjusted_close/close, the same maths as the Yahoo adjclose path). EOD data
 *  only — intraday intervals are not on this plan and return []. Any failure
 *  returns [] so the caller falls through to Yahoo (soft fail, incl. no key). */
export async function fetchEodhdCandles(sym, { range = "1y", interval = "1d", key = null, timeout = 9000,
                                               deadline = null } = {}) {
  if (!key || interval !== "1d") return [];
  const es = eodhdSymbol(sym);
  if (!es) return [];
  // 15y/20y/25y were missing and fell to `|| 1` (REFINE200 #161): every stock
  // chart asks for 25y, so installing the key would have cut them all to a year.
  const YEARS = { "1mo": 1, "3mo": 1, "6mo": 1, "1y": 1, "2y": 2, "5y": 5, "10y": 10,
                  "15y": 15, "20y": 20, "25y": 25, "max": 30 };
  const yrs = YEARS[range] || 1;
  const from = new Date(Date.now() - yrs * 365.25 * 86400 * 1000).toISOString().slice(0, 10);
  try {
    const url = `https://eodhd.com/api/eod/${encodeURIComponent(es)}?api_token=${encodeURIComponent(key)}` +
      `&fmt=json&period=d&from=${from}`;
    const r = await timedFetch(url, { headers: { "Accept": "application/json" } }, timeout, deadline);
    if (!r.ok) { discardBody(r); return []; }
    const rows = await r.json();
    if (!Array.isArray(rows)) return [];
    const out = [];
    for (const k of rows) {
      const { open: o, high: h, low: l, close: c, adjusted_close: a, volume: v, date } = k || {};
      if (o == null || h == null || l == null || c == null || !date) continue;
      let f = 1;
      if (a != null && c > 0) { const r2 = a / c; if (Number.isFinite(r2) && r2 > 0) f = r2; }
      out.push({ time: Math.floor(Date.parse(date + "T00:00:00Z") / 1000),
                 open: +(o * f).toFixed(8), high: +(h * f).toFixed(8),
                 low: +(l * f).toFixed(8), close: +(c * f).toFixed(8),
                 volume: v == null ? 0 : Math.round(+v) });
    }
    return out;
  } catch (_) { return []; }
}

/**
 * Resilient candle history, consistent-length across asset types.
 * Crypto → Binance klines when tryBinance (fallback Yahoo); stocks → EODHD
 * when a key is configured (CHART/HISTORY PATH ONLY — the live scan engine has
 * no access to this key by construction), falling back to Yahoo (dual host) on
 * any failure.
 *
 * `price` (REFINE200 #162) is the live price the Yahoo answer already carries,
 * so /api/price no longer spends a separate Yahoo call on it before history
 * even starts; null when the bars came from Binance or EODHD (the caller uses
 * the last close).
 *
 * `partial` (audit A1/A5, 2026-12-02): true when part of the requested span is
 * known to be missing -- a deep-stitch window that still failed after its one
 * retry, the single-range fallback standing in for a failed stitch, or a
 * Binance page walk that broke after its first page. `missing_windows` counts
 * the missing pieces. /api/price serves a partial answer with no-store and
 * never puts it in the edge cache. `deadline` is the caller's overall budget
 * (A6), passed to every leg.
 * @returns {{candles:Array, source:string|null, delayed:boolean, price:number|null,
 *            partial:boolean, missing_windows:number}}
 */
export async function history(sym, assetType, { range = "1y", interval = "1d", prefer = null,
                                                eodKey = null, tryBinance = false, deadline = null } = {}) {
  const crypto = assetType ? assetType === "crypto" : isCryptoSymbol(sym);
  const want = targetBars(range, interval);

  // `prefer:"yahoo"` skips the Binance pair guess — used by the VIVEK daily chart
  // so a thin coin (no/!=Binance pair) matches the scan's Yahoo <base>-USD series
  // exactly, instead of a wrong pair that throws the price scale off.
  if (crypto && tryBinance && prefer !== "yahoo") {
    const c = await fetchBinanceCandles(sym, { interval, limit: want, deadline });
    // Binance is raw exchange data, but crypto has no dividends/splits — its
    // raw and adjusted bases are the same thing, so "adj" is honest here.
    if (c.length) {
      return { candles: trimCandles(c, want), source: "binance", delayed: false, basis: "adj", price: null,
               partial: Boolean(c.partial), missing_windows: c.partial ? c.missingPages : 0 };
    }
  }
  // Stocks: EODHD first when the owner has installed a key (adjusted basis,
  // 30y depth, official actions). [] on any failure/miss → Yahoo, unchanged.
  if (!crypto && eodKey) {
    const c = await fetchEodhdCandles(sym, { range, interval, key: eodKey, deadline });
    if (c.length) {
      return { candles: trimCandles(c, want), source: "eodhd", delayed: !crypto, basis: "adj", price: null,
               partial: false, missing_windows: 0 };
    }
  }
  // Crypto on Yahoo MUST be "<base>-USD" (a bare base = a same-named equity).
  const ySym = crypto ? yahooCryptoSymbol(sym) : sym;

  // DEEP daily history: stitched date windows (see the block above). Only ever
  // reached by a range that did not exist before this shipped, so every caller
  // asking 1d..5y takes exactly the path it always did.
  const deep = interval === "1d" ? deepYears(range) : 0;
  let deepWindows = 0;
  if (deep) {
    try {
      const d = await fetchYahooDeep(ySym, { years: deep, interval, deadline });
      deepWindows = d.windows || 0;
      if (d.candles.length) {
        return { candles: trimCandles(d.candles, want), source: "yahoo-deep", delayed: !crypto,
                 basis: crypto ? "adj" : (isAdjusted(d.result) ? "adj" : "raw"),
                 recent_div: recentDividend(d.result), chunks: d.chunks, price: metaPrice(d.result),
                 partial: d.missing > 0, missing_windows: d.missing || 0 };
      }
    } catch (_) { /* fall through to the ordinary single-range path */ }
  }

  // A deep range reaching here means the stitcher failed (its newest window,
  // #160). Yahoo's range= has no "15y"/"20y"/"25y", so ask for the newest 5
  // years -- the window size proven to stay daily -- rather than a range Yahoo
  // rejects: a recent chart beats none.
  // That answer is PARTIAL (audit A1): it stands in for the newest window
  // only, so every older window of the asked span counts as missing.
  const yRange = deep ? "5y" : range;
  try {
    const result = await fetchYahooChart(ySym, { interval, range: yRange, deadline });
    const c = yahooCandles(result);
    if (c.length) {
      const missing = deep ? Math.max(1, (deepWindows || Math.ceil(deep / DEEP_CHUNK_YEARS)) - 1) : 0;
      return { candles: trimCandles(c, want), source: "yahoo", delayed: !crypto,
               basis: crypto ? "adj" : (isAdjusted(result) ? "adj" : "raw"),
               recent_div: recentDividend(result), price: metaPrice(result),
               partial: missing > 0, missing_windows: missing };
    }
  } catch (_) { /* fall through */ }
  return { candles: [], source: null, delayed: false, basis: "raw", price: null, partial: false, missing_windows: 0 };
}

/** Most recent dividend within ~45 days from a Yahoo chart result (events=div),
 *  or null. Recent dividends mean the ADJUSTED series (and every level derived
 *  from it) differs from the raw prices a broker shows. */
export function recentDividend(result, windowDays = 45) {
  const divs = result?.events?.dividends;
  if (!divs) return null;
  const cutoff = Date.now() / 1000 - windowDays * 86400;
  let latest = null;
  for (const k of Object.keys(divs)) {
    const d = divs[k];
    if (d && d.date >= cutoff && (!latest || d.date > latest.date)) latest = d;
  }
  return latest ? { date: latest.date, amount: +latest.amount || 0 } : null;
}
