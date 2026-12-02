// Cloudflare Pages Function — resilient single-quote proxy.
// GET /api/quote?sym=BHP.AX  → { price, currency, time, source }
// GET /api/quote?sym=BTC-USD → { price, currency, time, source }
//
// Everything reads Yahoo across both hosts (crypto as "<base>-USD"); crypto asks
// Binance first only when PRICES_TRY_BINANCE=1 (see _prices.js serverBinance --
// Cloudflare cannot reach Binance, so the chart reads it from the browser).
// Crypto is recognised by its -USD/USDT suffix only (REFINE200 #167: LINK is
// Interlink Electronics, not Chainlink). Currency is preserved from Yahoo meta
// (so ASX returns AUD).
import { isCryptoSymbol, fetchBinancePrice, fetchYahooChart, yahooCryptoSymbol,
         serverBinance } from "./_prices.js";
import { overPxLimit, cacheMatch, cachePut } from "./_relay_guard.js";

// Successful quotes are edge-cached for ~20s via the Cache API (cachePut below —
// a Cache-Control header alone does NOT edge-cache a Function response): the
// journal opens with a batch of per-symbol fetches, so a short shared cache
// absorbs repeat opens (and multiple devices) instead of hammering Yahoo into
// throttling us. Errors are never cached. The per-IP guard is in-memory —
// zero KV operations on this hot path (the old KV counter burned the daily
// write quota by itself).
// ONE DEADLINE (audit A6): Binance (2 hosts x 6 s) then Yahoo (2 hosts x 9 s)
// could hold a quote ~30 s; the whole request now gets QUOTE_BUDGET_MS.
const QUOTE_BUDGET_MS = 15000;

const json = (status, body) =>
  new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json",
      "Cache-Control": status === 200 ? "public, max-age=15, s-maxage=20" : "no-store",
    },
  });

export async function onRequestGet(ctx) {
  const url = new URL(ctx.request.url);
  const sym = url.searchParams.get("sym") || "";
  // src=yahoo forces the Yahoo path (skips the Binance pair guess) so a VIVEK
  // crypto header price matches its chart's scan-consistent <base>-USD series.
  const prefer = url.searchParams.get("src") === "yahoo" ? "yahoo" : null;

  if (!/^[A-Za-z0-9.\^=\-_]{1,20}$/.test(sym)) {
    return json(400, { error: "Invalid symbol" });
  }

  // The edge-cache key: the params this handler acts on (audit A7).
  const cacheFields = { sym, src: prefer };
  const hit = await cacheMatch(ctx.request, cacheFields);
  if (hit) return hit;

  if (overPxLimit(ctx.request)) {
    return json(429, { error: "Too many quote requests — slow down." });
  }

  const now = Math.floor(Date.now() / 1000);
  const deadline = Date.now() + QUOTE_BUDGET_MS;

  // Crypto: Binance first when enabled (keyless, real-time), Yahoo as a backstop.
  const crypto = isCryptoSymbol(sym);
  if (crypto && prefer !== "yahoo" && serverBinance(ctx.env)) {
    const px = await fetchBinancePrice(sym, 6000, deadline);
    if (px != null) {
      return cachePut(ctx, json(200, { price: px, currency: "USD", time: now, source: "binance" }), cacheFields);
    }
  }

  // Stocks / commodities (and crypto fallback): Yahoo across both hosts. Crypto
  // must use "<base>-USD" so a bare base can't resolve to a same-named equity.
  try {
    const result = await fetchYahooChart(crypto ? yahooCryptoSymbol(sym) : sym, { interval: "1m", range: "1d", deadline });
    const meta = result?.meta;
    if (!meta) return json(502, { error: "No data returned for " + sym });
    const price = meta.regularMarketPrice ?? meta.previousClose ?? null;
    if (price == null) return json(502, { error: "No price for " + sym });
    return cachePut(ctx, json(200, {
      price,
      currency: meta.currency ?? "USD",
      time: meta.regularMarketTime ?? now,
      source: "yahoo",
    }), cacheFields);
  } catch (err) {
    return json(502, { error: "Upstream failed: " + String(err && err.message ? err.message : err) });
  }
}
