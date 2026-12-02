/* Cloudflare Pages Function — GET /api/price?symbol=BTC-USD
 *
 * Resilient price + history proxy. Everything reads Yahoo across both hosts
 * (crypto as "<base>-USD"); crypto asks Binance first only when
 * PRICES_TRY_BINANCE=1 (_prices.js serverBinance: Cloudflare cannot reach
 * Binance, so the chart reads it from the browser and this is the fallback).
 * Stocks read EODHD first when EODHD_API_TOKEN is set. History is trimmed to a
 * consistent bar-count per range so every asset type returns a
 * comparable-length series for the chart.
 *
 *   GET /api/price?symbol=AAPL
 *     → { ok, price, symbol, source }
 *   GET /api/price?symbol=BTC-USD&range=1y&interval=1d&type=crypto
 *     → { ok, price, symbol, source, delayed, bars, candles:[{time,open,high,low,close,volume}] }
 */
import { livePrice, history, intervalDegraded, serverBinance } from "./_prices.js";
import { overPxLimit, cacheMatch, cachePut } from "./_relay_guard.js";
// (cacheMatch/cachePut take `cacheFields`, the normalised edge-cache key, A7.)
import { cleanSecret } from "./_secrets.js";

// Successful responses edge-cache for ~20s via the Cache API (cachePut below —
// a Cache-Control header alone does NOT edge-cache a Function response) — chart
// opens and journal refreshes re-request the same symbols in bursts; a short
// shared cache absorbs those instead of hammering Yahoo into throttling.
// Errors are never cached, and neither is a candle request that got no candles
// (REFINE200 #163: that used to be a cached 200 ok:true with bars:0). The per-IP guard is in-memory — zero KV operations
// on this hot path (the old KV counter burned the daily write quota by itself).
//
// A PARTIAL history (audit A1/A5: a deep-history window or a Binance page still
// missing after its retry) is a 200 the chart can draw, flagged `partial:true`
// with `missing_windows:n`, but it is sent no-store and NEVER cachePut: the
// next request retries the upstream instead of being served the hole.
//
// ONE DEADLINE (audit A6): the whole request gets PRICE_BUDGET_MS, passed to
// every upstream leg, so a hanging Yahoo answers within ~20 s instead of the
// ~36-45 s the chained per-call timeouts allowed.
const PRICE_BUDGET_MS = 20000;

const json = (status, body, { noStore = false } = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json",
      "Cache-Control": status === 200 && !noStore ? "public, max-age=15, s-maxage=20" : "no-store",
    },
  });

export const onRequestGet = async (ctx) => {
  const { request } = ctx;
  const url = new URL(request.url);
  const symbol = url.searchParams.get("symbol") || "";

  // Whitelist the ranges / intervals we actually use so the param can't craft
  // arbitrary upstream requests.
  const RANGES = new Set(["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y",
                          "10y", "15y", "20y", "25y", "max"]);
  const INTERVALS = new Set(["1m", "5m", "15m", "30m", "60m", "1h", "1d", "1wk", "1mo"]);
  const range = RANGES.has(url.searchParams.get("range")) ? url.searchParams.get("range") : null;
  const interval = INTERVALS.has(url.searchParams.get("interval")) ? url.searchParams.get("interval") : null;
  const assetType = (url.searchParams.get("type") || "").toLowerCase() || null;  // optional hint
  // Optional source override: "yahoo" forces the Yahoo path (skips the Binance
  // pair guess) so VIVEK crypto charts match the scan's <base>-USD series.
  const prefer = ["yahoo", "binance"].includes((url.searchParams.get("src") || "").toLowerCase())
    ? url.searchParams.get("src").toLowerCase() : null;
  const wantCandles = Boolean(range && interval);

  /* THE REVERSE SWITCH (owner, 2026-09-19: "Give me the option in a day or 2 to
   * reverse to where it is now").
   *
   * Set CHART_MAX_YEARS in Cloudflare Pages env vars to cap how deep any chart
   * may go, without a code change, a deploy or a version bump. CHART_MAX_YEARS=5
   * restores the exact behaviour that shipped before deep history existed, for
   * every visitor, on the next request. Unset (the default) means no cap.
   *
   * It clamps rather than rejects, so an old cached page still asking for 25y
   * gets 5y of real bars instead of an error. */
  const capYears = Math.floor(Number((ctx.env && ctx.env.CHART_MAX_YEARS) || 0));
  const RANGE_YEARS = { "1y": 1, "2y": 2, "5y": 5, "10y": 10, "15y": 15, "20y": 20, "25y": 25, "max": 25 };
  let effRange = range;
  if (capYears > 0 && range && RANGE_YEARS[range] > capYears) {
    // step down to the deepest whitelisted range still inside the cap
    const allowed = Object.keys(RANGE_YEARS)
      .filter((r) => RANGE_YEARS[r] <= capYears)
      .sort((a, b) => RANGE_YEARS[b] - RANGE_YEARS[a]);
    effRange = allowed[0] || "5y";
  }

  if (!symbol || symbol.length > 30 || !/^[\w.\-^=]+$/i.test(symbol)) {
    return json(400, { ok: false, error: "Invalid symbol" });
  }

  // The edge-cache key: the params this handler acts on, as it reads them (A7).
  const cacheFields = { symbol, range, interval, type: assetType, src: prefer };
  const hit = await cacheMatch(request, cacheFields);
  if (hit) return hit;

  if (overPxLimit(request)) {
    return json(429, { ok: false, error: "Too many price requests — slow down." });
  }

  const tryBinance = serverBinance(ctx.env);
  const deadline = Date.now() + PRICE_BUDGET_MS;
  try {
    if (!wantCandles) {
      const live = await livePrice(symbol, assetType, prefer, { tryBinance, deadline });
      if (live.price == null) return json(502, { ok: false, error: "no price from any source", symbol });
      return cachePut(ctx, json(200, { ok: true, price: +live.price.toFixed(8), symbol, source: live.source }),
                      cacheFields);
    }

    // EODHD (owner-installed Cloudflare env var EODHD_API_TOKEN) feeds the
    // CHART/HISTORY path only. The key exists solely in Cloudflare Pages, so
    // the GitHub-Actions scan engine cannot read it even by accident — that
    // is the live-grade-path fence, structural rather than promised.
    //
    // ONE upstream round (REFINE200 #162): the candle path used to await a
    // separate live-price call (one more Yahoo hit per chart request, before
    // history even started) for a `price` no chart reads. history() now hands
    // back the live price Yahoo already put in its answer.
    const hist = await history(symbol, assetType,
      { range: effRange, interval, prefer, tryBinance, deadline,
        eodKey: ctx.env && ctx.env.EODHD_API_TOKEN ? cleanSecret(ctx.env.EODHD_API_TOKEN) || null : null });

    // A candle request with no candles failed, whatever else came back (#163).
    if (!hist.candles.length) {
      return json(502, { ok: false, error: "no history from any source", symbol });
    }
    const lastClose = hist.candles[hist.candles.length - 1].close;
    const price = hist.price != null ? +hist.price : lastClose;

    // DATA HONESTY (2026-08-15) — three facts the chart needs to stop
    // presenting a series as something it is not:
    //   basis    "adj" = bars share the scan's dividend/split-adjusted
    //            arithmetic (levels line up); "raw" = unadjusted (intraday, or
    //            Yahoo returned no adjclose).
    //   flat     bars in the served window with open==high==low==close — on
    //            thin ASX names Yahoo pads no-trade sessions with carried
    //            closes (measured: RML 49% of its "5y"), and structure-TA on a
    //            padded tape is fiction the chart must label.
    //   degraded true when the bars came back COARSER than the requested
    //            interval (Yahoo degrades deep ranges silently — max/1d has
    //            been observed returning monthly bars).
    const flat = hist.candles.reduce(
      (n, b) => n + (b.open === b.high && b.high === b.low && b.low === b.close ? 1 : 0), 0);
    const partial = Boolean(hist.partial);
    const body = {
      ok: true,
      symbol,
      price: price == null ? null : +price.toFixed(8),
      source: hist.source,
      delayed: hist.delayed,
      bars: hist.candles.length,
      candles: hist.candles,
      basis: hist.basis || "raw",
      flat,
      degraded: intervalDegraded(hist.candles, interval),
      // dividend within ~45d → the adjustment is RECENT, so the gap between
      // these (adjusted) bars and the raw prices a broker quotes is fresh and
      // visible; the chart surfaces this as a chip
      recent_div: hist.recent_div || null,
    };
    if (partial) {
      // Served, flagged, never cached (A1/A5).
      body.partial = true;
      body.missing_windows = hist.missing_windows || 1;
      return json(200, body, { noStore: true });
    }
    return cachePut(ctx, json(200, body), cacheFields);
  } catch (err) {
    return json(502, { ok: false, error: String(err && err.message ? err.message : err), symbol });
  }
};
