/* VivekFx — the site's ONE reader of the AUD/USD rate (audit S5, owner ruling
 * 2026-12-02). Loaded by the deck (app.js), the chart (chart.js) and the
 * journal (journal.js).
 *
 * THE RULING. Trade metrics and sizing stay in each market's own currency (A$
 * on the ASX, US$ on NASDAQ and crypto) and in R. FX is applied only where a
 * figure CROSSES currencies: a combined cross-market $ total (the journal), or
 * the "My size" account figure (an A$ account, the owner's) read against a
 * US$ row. Every converted figure carries a caption naming the rate and its
 * date ("AUDUSD 0.6637 (2 Dec)"), and nothing ever waits on, or is blocked by,
 * FX: the rate is known synchronously at all times, and a later load only
 * refines it.
 *
 * THE RATE, in order:
 *   1. public/data/fx.json { audusd, generated_at } -- written by every scan
 *      run (scanner/run.py), inside the config sanity band;
 *   2. the last good published rate this browser saw (localStorage
 *      "gbs:fx-last" -- a per-viewer convenience; it can be empty or throw);
 *   3. config.FX_AUDUSD_FALLBACK, captioned as a fallback.
 * Of 1 and 2 the NEWER is used, so a stale published file never beats a newer
 * rate this browser already holds. A rate older than FX_AUDUSD_STALE_DAYS is
 * still used (last-known-good) and its caption says "stale".
 *
 * Every number below mirrors scanner/config.py and is pinned by
 * tests/test_js_config_mirrors.py.
 */
window.VivekFx = (() => {
  "use strict";

  const FX_AUDUSD_FALLBACK = 0.66;     // config.FX_AUDUSD_FALLBACK
  const FX_AUDUSD_SANITY_MIN = 0.4;    // config.FX_AUDUSD_SANITY_MIN
  const FX_AUDUSD_SANITY_MAX = 1.2;    // config.FX_AUDUSD_SANITY_MAX
  const FX_AUDUSD_STALE_DAYS = 3;      // config.FX_AUDUSD_STALE_DAYS
  const FX_LS_KEY = "gbs:fx-last";
  const FX_URL = "data/fx.json";
  const FX_TIMEOUT_MS = 8000;

  // A usable rate: a finite number strictly inside the config sanity band.
  const saneRate = (r) => typeof r === "number" && isFinite(r)
    && r > FX_AUDUSD_SANITY_MIN && r < FX_AUDUSD_SANITY_MAX;

  /* The rate to use. `pub` is fx.json's body (or null), `last` the stored
   * {rate, asOf} (or null), `nowMs` the clock. Pure: tests run it directly.
   * -> { rate, asOf: ISO|null, source: "published"|"last-good"|"fallback", stale } */
  function fxPick(pub, last, nowMs) {
    const cands = [];
    if (pub && saneRate(+pub.audusd)) {
      cands.push({ rate: +pub.audusd, asOf: pub.generated_at ? String(pub.generated_at) : null, source: "published" });
    }
    if (last && saneRate(+last.rate)) {
      cands.push({ rate: +last.rate, asOf: last.asOf ? String(last.asOf) : null, source: "last-good" });
    }
    const t = (c) => { const v = Date.parse(c.asOf || ""); return isFinite(v) ? v : -Infinity; };
    // Newest first; a tie keeps the published file (it is listed first).
    cands.sort((a, b) => t(b) - t(a));
    const best = cands[0];
    if (!best) return { rate: FX_AUDUSD_FALLBACK, asOf: null, source: "fallback", stale: false };
    const at = t(best);
    return { ...best, stale: !(at > -Infinity) || nowMs - at > FX_AUDUSD_STALE_DAYS * 864e5 };
  }

  // "2 Dec" on the Melbourne calendar (the site's on-screen clock).
  function fxDate(iso) {
    const t = Date.parse(iso || "");
    if (!isFinite(t)) return "";
    try {
      return new Date(t).toLocaleDateString("en-AU", { day: "numeric", month: "short", timeZone: "Australia/Melbourne" });
    } catch (_) {
      return new Date(t).toISOString().slice(0, 10);
    }
  }

  /* The caption every converted figure carries:
   *   "AUDUSD 0.6637 (2 Dec)" · "AUDUSD 0.6637 (2 Dec, stale)" ·
   *   "AUDUSD 0.6600 (fallback, no published rate)" */
  function fxCaption(fx) {
    const f = fx || fxPick(null, null, Date.now());
    const rate = `AUDUSD ${(+f.rate).toFixed(4)}`;
    if (f.source === "fallback") return `${rate} (fallback, no published rate)`;
    const d = fxDate(f.asOf);
    const bits = [d || "date unknown"];
    if (f.stale) bits.push("stale");
    return `${rate} (${bits.join(", ")})`;
  }

  /* An A$ amount in a row's currency: unchanged on an A$ row, x AUDUSD on a
   * US$ row. -> { amount, converted } */
  function audIn(amountAud, rowIsAud, fx) {
    const f = fx || fxPick(null, null, Date.now());
    return rowIsAud ? { amount: amountAud, converted: false }
      : { amount: amountAud * f.rate, converted: true };
  }

  // The row's currency label: the scan's "A$" stays; a bare "$" is US$.
  const curLabel = (sym) => (sym === "A$" ? "A$" : sym === "$" || !sym ? "US$" : String(sym));

  function readLast() {
    try {
      const j = JSON.parse(localStorage.getItem(FX_LS_KEY) || "null");
      return j && typeof j === "object" ? j : null;
    } catch (_) { return null; }
  }
  function writeLast(fx) {
    try { localStorage.setItem(FX_LS_KEY, JSON.stringify({ rate: fx.rate, asOf: fx.asOf })); } catch (_) { /* per-viewer only */ }
  }

  let memo = null;
  let inflight = null;

  // What is known RIGHT NOW, synchronously (never blocks a render).
  function current() {
    return memo || fxPick(null, readLast(), Date.now());
  }

  // Fetch fx.json once per page; resolves to the picked rate, never rejects.
  function load() {
    if (inflight) return inflight;
    inflight = (async () => {
      let pub = null;
      try {
        const ac = typeof AbortController === "function" ? new AbortController() : null;
        const timer = ac ? setTimeout(() => ac.abort(), FX_TIMEOUT_MS) : null;
        try {
          const r = await fetch(FX_URL, { cache: "no-cache", ...(ac ? { signal: ac.signal } : {}) });
          if (r.ok) pub = await r.json();
        } finally { if (timer) clearTimeout(timer); }
      } catch (_) { pub = null; }
      const fx = fxPick(pub, readLast(), Date.now());
      if (fx.source === "published") writeLast(fx);
      memo = fx;
      return fx;
    })();
    return inflight;
  }

  return { fxPick, fxCaption, fxDate, audIn, curLabel, current, load, saneRate,
           FX_AUDUSD_FALLBACK, FX_AUDUSD_STALE_DAYS };
})();
