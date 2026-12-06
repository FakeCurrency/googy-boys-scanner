#!/usr/bin/env node
/* Chart fixes from the 2026-12-02 audit (R3 R10 R11 R12 B11-B15 H3 L4 F2 F3,
   fetch deadlines, partial history, theme tokens).

   Every test runs the SHIPPED code: functions are sliced out of
   public/js/chart.js / chart-indicators.js by asking the parser where a
   declaration ends (the chart_refine pattern), never re-typed. Where a fix is
   wiring rather than arithmetic, the pin reads the line that does the work.

   Run with: node test/chart_fixes.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();
// chart.js colours every overlay through C(token) (CHART_TOKENS); sliced
// functions get the shipped table's fallbacks, which equal styles.css
// (test/chart_tokens.test.js).
globalThis.C = (() => {
  const src = require("fs").readFileSync(require("path").join(__dirname, "..", "public", "js", "chart.js"), "utf8");
  const a = src.indexOf("const CHART_TOKENS = {"), b = src.indexOf("\n  };", a);
  const T = new Function(src.slice(a, b + 5) + " return CHART_TOKENS;")();
  return (k) => (T[k] || [])[1];
})();

let passed = 0, failed = 0;
const QUEUE = [];
function test(name, fn) { QUEUE.push({ name, fn }); }
const suite = (name) => QUEUE.push({ suite: name });
async function runQueue() {
  for (const item of QUEUE) {
    if (item.suite) { console.log(`\n── ${item.suite} ──`); continue; }
    try { await item.fn(); console.log(`  ✓  ${item.name}`); passed++; }
    catch (e) { console.error(`  ✗  ${item.name}\n     ${e.stack || e.message}`); failed++; }
  }
}

const ROOT = path.join(__dirname, "..");
const CHART = fs.readFileSync(path.join(ROOT, "public", "js", "chart.js"), "utf8");
const IND = fs.readFileSync(path.join(ROOT, "public", "js", "chart-indicators.js"), "utf8");
const HTML = fs.readFileSync(path.join(ROOT, "public", "chart.html"), "utf8");
const CODE = CHART.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/[^\n]*/g, "$1");

function fnSrc(name, src = CHART) {
  const at = src.search(new RegExp(`\\b(async\\s+)?function\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no function ${name}`);
  for (let i = src.indexOf("{", at); i < src.length; i++) {
    if (src[i] !== "}") continue;
    const cand = src.slice(at, i + 1);
    try { new Function("return (" + cand + ");"); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error("slice " + name);
}
function constSrc(name, src = CHART) {
  const at = src.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `no const ${name}`);
  for (let i = src.indexOf(";", at); i > 0; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(cand); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error("slice const " + name);
}
const tick = () => new Promise((r) => setTimeout(r, 0));
const flush = async (n = 6) => { for (let i = 0; i < n; i++) await tick(); };

// The indicator module, executed as the page does.
const I = (() => { const win = {}; new Function("window", IND)(win); return win.ChartIndicators; })();

/* ═══════════════ R3 + B14: the live crypto stream ═══════════════════════════ */
suite("R3 one live socket, one interval, no stale REST loads");

function liveHarness(klines) {
  const sockets = [];
  class FakeWS {
    constructor(url) {
      this.url = url; this.closed = false;
      this.onopen = this.onmessage = this.onclose = this.onerror = null;
      sockets.push(this);
    }
    close() { this.closed = true; }
    frame(k) { if (this.onmessage) this.onmessage({ data: JSON.stringify({ k }) }); }
  }
  const painted = [];
  const series = (name) => ({
    setData: (rows) => painted.push({ name, kind: "set", rows }),
    update: (row) => painted.push({ name, kind: "update", row }),
    setMarkers: () => {},
  });
  const S = { chart: { timeScale: () => ({ fitContent() {} }) }, candle: series("candle"), vol: series("vol"),
    lineSeries: [], momSeries: null, shadeSeries: null, posDir: "long", entryEpoch: null };
  const els = {
    "#ct-live": { hidden: true, textContent: "● LIVE", title: "", style: {}, onclick: null,
      classList: { add() {}, remove() {} }, setAttribute() {}, removeAttribute() {} },
    "#ct-price": null,
  };
  const teardowns = [];
  const make = new Function("$", "liveState", "fmt", "C", "BINANCE_IV", "binanceKlines", "computeScalp",
    "shadeRows", "buildEntryMarker", "onRenderTeardown", "WebSocket",
    `${constSrc("WS_BACKOFF_BASE_MS")} ${constSrc("WS_BACKOFF_MAX_MS")} ${constSrc("WS_STABLE_MS")}
     ${constSrc("wsBackoffMs")} ${constSrc("wsNextFails")} ${fnSrc("makeLive")} return makeLive;`)(
    (sel) => els[sel] || null, { price: null, listeners: [] }, (v) => String(v), (k) => k,
    { "15M": "15m", "30M": "30m", "1H": "1h" }, klines,
    () => ({ lineData: [], hist: [], markers: [] }), () => [], () => null,
    (fn) => teardowns.push(fn), FakeWS);
  const live = make({ currency_symbol: "$" }, "BTCUSDT", S);
  return { live, sockets, painted, els, teardowns };
}
const barsFor = (iv) => [{ time: iv === "15m" ? 900 : iv === "30m" ? 1800 : 3600,
  open: 1, high: 2, low: 0.5, close: iv === "15m" ? 15 : iv === "30m" ? 30 : 60, volume: 5 }];

test("15m -> 30m -> 1h clicked fast: ONE open socket, on 1h, and only 1h bars painted", async () => {
  // Each REST load is held until we release it, so they can land out of order.
  const pending = [];
  const klines = (pair, iv) => new Promise((res) => pending.push({ iv, go: () => res(barsFor(iv)) }));
  const h = liveHarness(klines);
  h.live.start();                    // 1h (the default)
  h.live.switchTo("15M");
  h.live.switchTo("30M");
  h.live.switchTo("1H");
  assert.deepEqual(pending.map((p) => p.iv), ["1h", "15m", "30m", "1h"]);
  // Land them WORST order: the newest first, then the stale ones.
  pending[3].go(); await flush();
  pending[1].go(); pending[2].go(); pending[0].go(); await flush();
  const open = h.sockets.filter((s) => !s.closed);
  assert.equal(open.length, 1, `exactly one live socket, found ${open.length}`);
  assert.match(open[0].url, /@kline_1h$/, "and it streams the 1h interval");
  assert.equal(h.sockets.length, 1, "a superseded load never opened a socket at all");
  const sets = h.painted.filter((p) => p.name === "candle" && p.kind === "set");
  assert.equal(sets.length, 1, "only the newest load painted");
  assert.equal(sets[0].rows[0].close, 60, "the painted bars are the 1h bars");
});

test("a socket's handlers are detached BEFORE the next stream opens; late frames are inert", async () => {
  const h = liveHarness((pair, iv) => Promise.resolve(barsFor(iv)));
  await h.live.start(); await flush();
  const first = h.sockets[0];
  const keepMsg = first.onmessage;
  await h.live.switchTo("15M"); await flush();
  assert.ok(first.closed, "the 1h socket was closed");
  assert.equal(first.onmessage, null, "and its onmessage detached");
  assert.equal(first.onclose, null, "and its onclose (no retry armed for a dead stream)");
  assert.equal(first.onerror, null);
  const before = h.painted.length;
  keepMsg({ data: JSON.stringify({ k: { t: 7200000, i: "1h", o: "1", h: "2", l: "0", c: "99", v: "1", q: "50" } }) });
  assert.equal(h.painted.length, before, "a buffered 1h frame painted nothing into the 15m chart");
  assert.equal(h.sockets.filter((s) => !s.closed).length, 1);
});

test("a frame for another interval on the CURRENT socket paints nothing", async () => {
  const h = liveHarness((pair, iv) => Promise.resolve(barsFor(iv)));
  await h.live.start(); await flush();
  const sock = h.sockets[0];
  assert.match(sock.url, /@kline_1h$/);
  const before = h.painted.length;
  sock.frame({ t: 7200000, i: "15m", o: "1", h: "2", l: "0.5", c: "77", v: "3", q: "4" });
  assert.equal(h.painted.length, before, "a 15m frame never lands in the 1h bars");
  sock.frame({ t: 7200000, i: "1h", o: "1", h: "2", l: "0.5", c: "88", v: "3", q: "4" });
  const upd = h.painted.filter((p) => p.name === "candle" && p.kind === "update").pop();
  assert.equal(upd && upd.row.close, 88, "while its own interval's frame still paints");
});

test("B14: a live frame carries QUOTE volume (k.q), as the REST bars (k[7]) do", async () => {
  const h = liveHarness((pair, iv) => Promise.resolve(barsFor(iv)));
  await h.live.start(); await flush();
  h.sockets[0].frame({ t: 7200000, i: "1h", o: "1", h: "2", l: "0.5", c: "1.5", v: "3", q: "4.5" });
  const upd = h.painted.filter((p) => p.name === "vol" && p.kind === "update").pop();
  assert.equal(upd.row.value, Math.round(4.5), "USD volume, not the coin count (3)");
  assert.match(fnSrc("binanceKlines"), /volume: \+k\[7\] \|\| 0/);
  assert.ok(!/volume: \+k\[5\]/.test(fnSrc("binanceKlines")), "k[5] is the coin count");
});

test("a failed load shows a retryable error on the LIVE chip, and a retry recovers", async () => {
  let fail = true;
  const h = liveHarness((pair, iv) => (fail ? Promise.reject(new Error("451")) : Promise.resolve(barsFor(iv))));
  await h.live.start(); await flush();
  const chip = h.els["#ct-live"];
  assert.equal(chip.hidden, false);
  assert.match(chip.textContent, /feed failed/, "the failure is said, not swallowed");
  assert.equal(typeof chip.onclick, "function", "and the chip retries");
  assert.equal(h.sockets.length, 0, "no socket for a load that failed");
  fail = false;
  chip.onclick(); await flush();
  assert.equal(chip.textContent, "● LIVE");
  assert.equal(h.sockets.filter((s) => !s.closed).length, 1);
  assert.ok(!/\.catch\(\(\) => \{\}\)/.test(fnSrc("makeLive", CODE)), "no silent catch left in the live controller");
});

test("teardown stops the stream and drops a load still in flight", async () => {
  let release;
  const h = liveHarness(() => new Promise((res) => { release = () => res(barsFor("1h")); }));
  h.live.start();
  h.teardowns.forEach((f) => f());
  release(); await flush();
  assert.equal(h.sockets.length, 0, "a load that lands after teardown connects nothing");
  assert.equal(h.painted.length, 0);
});

/* ═══════════════ R10 + fetch deadlines ═══════════════════════════════════════ */
suite("R10 every fetch has a deadline; the quote poll has one request in flight");

const fetchShadow = () => `${constSrc("FETCH_TIMEOUT_MS")} ${constSrc("PRICE_FETCH_TIMEOUT_MS")}
  ${constSrc("isPriceApi")} ${constSrc("fetch")}`;

test("the IIFE's fetch passes a signal that aborts a hung request", async () => {
  const real = globalThis.fetch;
  const seen = [];
  globalThis.fetch = (url, o) => { seen.push(o); return new Promise((_, rej) => {
    if (o && o.signal) o.signal.addEventListener("abort", () => rej(Object.assign(new Error("aborted"), { name: "AbortError" })));
  }); };
  try {
    const f = new Function(`${fetchShadow()} return fetch;`)();
    // Node unrefs AbortSignal.timeout's timer: hold the loop open meanwhile.
    const hold = setTimeout(() => {}, 1000);
    await assert.rejects(f("/api/quote?sym=BHP.AX", { cache: "no-store" }, 20), /aborted/);
    clearTimeout(hold);
    assert.ok(seen[0].signal, "a signal is always attached");
    assert.equal(seen[0].cache, "no-store", "the caller's options are kept");
    // A caller's own signal is COMPOSED with the deadline, never used instead
    // of it (it used to switch the deadline off: the bug fixed 2026-12-02).
    const own = new AbortController();
    const hung = f("/x", { signal: own.signal }, 20);
    const hold2 = setTimeout(() => {}, 1000);
    await assert.rejects(hung, /aborted/, "the deadline still fires beside a caller's signal");
    clearTimeout(hold2);
    assert.equal(own.signal.aborted, false, "the caller's own controller is untouched by the deadline");
    const own2 = new AbortController();
    f("/y", { signal: own2.signal }).catch(() => {});
    assert.equal(seen[2].signal.aborted, false);
    own2.abort();
    assert.equal(seen[2].signal.aborted, true, "and the caller's abort still cancels the request");
  } finally { globalThis.fetch = real; }
  const ms = new Function(`${constSrc("FETCH_TIMEOUT_MS")} return FETCH_TIMEOUT_MS;`)();
  assert.ok(ms >= 12000 && ms <= 15000, "12-15 s");
});

test("/api/price waits past the server's own budget; everything else keeps 15 s", () => {
  const PRICE_JS = fs.readFileSync(path.join(ROOT, "functions", "api", "price.js"), "utf8");
  const budget = +(PRICE_JS.match(/const PRICE_BUDGET_MS = (\d+);/) || [])[1];
  assert.ok(budget > 0, "price.js PRICE_BUDGET_MS readable");
  const asked = [];
  const real = AbortSignal.timeout;
  AbortSignal.timeout = (ms) => { asked.push(ms); return new AbortController().signal; };
  const realFetch = globalThis.fetch;
  globalThis.fetch = () => Promise.resolve({ ok: true });
  try {
    const env = new Function(`${fetchShadow()} return { fetch, FETCH_TIMEOUT_MS, PRICE_FETCH_TIMEOUT_MS };`)();
    assert.ok(env.PRICE_FETCH_TIMEOUT_MS >= budget + 5000,
      `the /api/price deadline (${env.PRICE_FETCH_TIMEOUT_MS}) sits >= 5 s above the server budget (${budget})`);
    env.fetch("/api/price?symbol=BHP.AX&range=25y&interval=1d", { cache: "no-store" });
    env.fetch(`/api/price?symbol=${encodeURIComponent("BTC-USD")}&type=crypto&range=6mo&interval=1h`);
    env.fetch("/api/quote?sym=BHP.AX");
    env.fetch("data/phasemap/latest.json");
    env.fetch("/api/price?symbol=X", {}, 5000);
    assert.deepEqual(asked, [env.PRICE_FETCH_TIMEOUT_MS, env.PRICE_FETCH_TIMEOUT_MS,
      env.FETCH_TIMEOUT_MS, env.FETCH_TIMEOUT_MS, 5000]);
  } finally { AbortSignal.timeout = real; globalThis.fetch = realFetch; }
});

test("without AbortSignal.timeout the controller fallback still aborts", async () => {
  const orig = AbortSignal.timeout;
  AbortSignal.timeout = undefined;
  try {
    const sig = VivekUtil.timeoutSignal(15);   // read at call time: the shared helper (js/util.js)
    assert.equal(sig.aborted, false);
    await new Promise((r) => setTimeout(r, 40));
    assert.equal(sig.aborted, true);
  } finally { AbortSignal.timeout = orig; }
});

test("no call in chart.js reaches the global fetch except through the shadow", () => {
  const uses = CODE.match(/globalThis\.fetch\(/g) || [];
  assert.equal(uses.length, 1, "only the shadow itself calls the global fetch");
  assert.ok(!/window\.fetch\(/.test(CODE));
  assert.ok(CODE.indexOf("const fetch = (url, opts, ms)") < CODE.indexOf("fetch(`data/phasemap"),
    "declared before its first reader");
});

test("startStockLive: a hung quote blocks the next poll instead of stacking behind it", async () => {
  const calls = [];
  let release;
  const fetch = (u) => { calls.push(u); return new Promise((res) => { release = () => res({ ok: true, json: () => Promise.resolve({ price: 12.5 }) }); }); };
  let pollFn = null;
  const price = { textContent: "", classList: { add() {}, remove() {} }, offsetWidth: 0 };
  const teardowns = [];
  const start = new Function("yfTickerFor", "market", "VIVEK_CRYPTO_SRC", "$", "binanceDirectPrice", "fetch",
    "cryptoIdentityOk", "VIVEK_CRYPTO_REF", "liveState", "fmt", "onRenderTeardown", "document", "setInterval",
    `${fnSrc("startStockLive")} return startStockLive;`)(
    (s) => s + ".AX", "asx", "yahoo", (sel) => (sel === "#ct-price" ? price : null), null, fetch,
    () => true, null, { price: null, listeners: [] }, (v) => String(v), (f) => teardowns.push(f),
    { hidden: false }, (fn) => { pollFn = fn; return 1; });
  start({ currency_symbol: "A$" }, "BHP");
  await tick();
  pollFn(); pollFn(); await tick();
  assert.equal(calls.length, 1, "three ticks over a hung request = one request");
  release(); await flush();
  assert.equal(price.textContent, "12.5");
  pollFn(); await tick();
  assert.equal(calls.length, 2, "the slot frees once it lands");
  teardowns.forEach((f) => f());
  release(); await flush();
  assert.equal(price.textContent, "12.5", "a quote landing after teardown writes nothing");
});

/* ═══════════════ R11 / R12: last request wins, not last to land ═════════════ */
suite("R11 compare overlay and R12 picker: the newest request owns the result");

test("the compare overlay is generation-guarded, and a clear cancels a pending load", () => {
  const ic = fnSrc("initCompare");
  assert.match(ic, /function clearOverlay\(\) \{\s*rsGen\+\+;/, "a clear supersedes any load in flight");
  assert.match(ic, /const gen = \+\+rsGen;/, "each load stamps its own generation");
  assert.match(ic, /if \(gen !== rsGen\) return;\s*\/\/ superseded/, "a stale candidate stops trying");
  assert.match(ic, /\.then\(\(bars\) => \{\s*if \(gen !== rsGen\) return;/, "a stale answer paints and saves nothing");
});

test("the picker fills from the newest market only", async () => {
  const es = fnSrc("emptyState");
  assert.match(es, /const gen = \+\+fillGen;/);
  assert.match(es, /if \(gen !== fillGen\) return;\s*\/\/ the market changed meanwhile/);
  assert.match(es, /latest \$\{mkt\.toUpperCase\(\)\} scan/, "the hint names the market it counted");
  // fetchJsonOnce forgets a failure, so a retry asks again.
  let n = 0;
  const once = new Function("fetch", `${constSrc("_jsonOnce")} ${fnSrc("fetchJsonOnce")} return fetchJsonOnce;`)(
    () => { n++; return Promise.reject(new Error("timeout")); });
  const [a, b] = await Promise.all([once("data/asx_vivek.json"), once("data/asx_vivek.json")]);
  assert.equal(a, null); assert.equal(b, null);
  assert.equal(n, 1, "concurrent readers still share the one failed request");
  assert.equal(await once("data/asx_vivek.json"), null);
  assert.equal(n, 2, "a later reader retries instead of inheriting the failure");
});

/* ═══════════════ B11 B12 B13 L4 ═══════════════════════════════════════════════ */
suite("B11 B12 B13 L4");

test("B11 wireSizeCalc survives blocked storage", () => {
  const nodes = {};
  const node = (id) => (nodes[id] = nodes[id] || { hidden: true, innerHTML: "", textContent: "", value: "",
    addEventListener() {} });
  const host = node("#cf-mysize");
  const blocked = { getItem() { throw new Error("SecurityError"); }, setItem() { throw new Error("SecurityError"); } };
  const wire = new Function("$", "localStorage", "esc", `${fnSrc("wireSizeCalc")} return wireSizeCalc;`)(
    (sel) => node(sel), blocked, String);
  assert.doesNotThrow(() => wire({ entry: 10, stop: 9, currency_symbol: "$" }));
  assert.equal(host.hidden, false, "the calculator still renders");
});

test("S5 ruling: the chart's My-size reads the account as A$ and converts it on a US$ chart, with the rate's date", () => {
  const FXSRC = fs.readFileSync(path.join(__dirname, "..", "public", "js", "fx.js"), "utf8");
  const win = {};
  new Function("window", "localStorage", "fetch", FXSRC)(win, { getItem: () => null, setItem() {} },
    async () => ({ ok: false }));
  const now = Date.parse("2026-12-02T20:00:00Z");
  const FX = { ...win.VivekFx, current: () => win.VivekFx.fxPick({ audusd: 0.66, generated_at: "2026-12-02T16:25:30Z" }, null, now) };
  const sizeAcctIn = new Function(`${fnSrc("sizeAcctIn")} return sizeAcctIn;`)();
  const us = sizeAcctIn(10000, "$", FX);
  assert.equal(Math.round(us.amount), 6600);
  assert.equal(us.ccy, "US$");
  assert.equal(us.caption, "(A$10,000 acct = US$6,600 at AUDUSD 0.6600 (3 Dec))");
  const au = sizeAcctIn(10000, "A$", FX);
  assert.deepEqual([au.amount, au.ccy, au.caption], [10000, "A$", ""]);
  const bare = sizeAcctIn(10000, "$", null);
  assert.ok(/no FX rate loaded/.test(bare.caption), "without fx.js a US$ chart must say it did not convert");
  assert.match(fnSrc("wireSizeCalc"), /acct A\$<input id="ms-acct"/, "the account input lost its A$ label");
  assert.match(fnSrc("wireSizeCalc"), /const acctRow = sizeAcctIn\(acct, cur\);/);
});

test("B12 every boot chain ends in the error state; a record with no state cannot throw", () => {
  const boot = fnSrc("boot");
  assert.equal((boot.match(/\.catch\(bootFail\)/g) || []).length, 3,
    "momentum, VIVEK/PhaseMap and the held plan all land on bootFail");
  assert.match(fnSrc("fallbackFromLive"), /\.catch\(bootFail\)/);
  assert.match(fnSrc("bootFail"), /fail\(/, "bootFail shows the Retry state");
  const pm = fnSrc("pmOnlyFallback");
  assert.ok(!/rec\.state\.replace/.test(pm), "rec.state.replace is unguarded again");
  assert.match(pm, /String\(rec\.state \|\| ""\)\.replace/);
});

test("B13 the symbol is decoded once (by URLSearchParams), never again", () => {
  assert.ok(!/decodeURIComponent\(symbol/.test(CODE), "a second decode is back");
  const params = new URLSearchParams("?s=ABC%25");
  assert.equal(params.get("s"), "ABC%", "the value a reader now sees, which would have thrown");
});

test("L4 the price chart and everything in its box go with the render", () => {
  const r = fnSrc("render");
  assert.match(r, /onRenderTeardown\(\(\) => \{\s*try \{ chart\.remove\(\); \} catch \(_\) \{\}\s*try \{ el\.replaceChildren\(\); \} catch \(_\) \{\}/);
  const at = r.indexOf("const chart = LC.createChart(");
  const td = r.indexOf("chart.remove()");
  assert.ok(td > at && td - at < 1200, "registered right after the chart exists (LIFO: runs last)");
  assert.ok(!/every timeframe click is another call/.test(CHART), "the misleading comment is corrected");
});

/* ═══════════════ B15 / H3: indicator maths ═══════════════════════════════════ */
suite("B15 SMA holes and H3 the RSI signal length");

test("B15 smaPine matches pandas rolling(min_periods=n): a hole blanks its windows, then recovers", () => {
  const out = I.smaPine([1, 2, 3, NaN, 5, 6, 7, 8], 3);
  const want = [NaN, NaN, 2, NaN, NaN, NaN, 6, 7];
  out.forEach((v, i) => (Number.isNaN(want[i]) ? assert.ok(Number.isNaN(v), `bar ${i}`) : assert.equal(v, want[i], `bar ${i}`)));
  const nul = I.smaPine([3, 3, null, 3, 3, 3], 2);
  assert.ok(Number.isNaN(nul[2]) && Number.isNaN(nul[3]), "a null is a hole, never summed as 0");
  assert.equal(nul[4], 3, "and the average is not dragged down after it");
  assert.equal(nul[5], 3);
  const und = I.smaPine([1, undefined, 1, 1], 2);
  assert.ok(Number.isNaN(und[1]) && Number.isNaN(und[2]) && und[3] === 1);
});

test("B15 momentumMAs SMA mode recovers after a NaN close (was blank to the end)", () => {
  const cl = Array.from({ length: 60 }, (_, i) => 10 + i);
  cl[25] = NaN;
  const L = I.momentumMAs(cl, { ma_type: "SMA", fast_len: 5, mid_len: 10, slow_len: 20 });
  const fast = L[0].vals;
  assert.ok(Number.isNaN(fast[27]), "the windows holding the hole are blank");
  assert.equal(fast[59], (65 + 66 + 67 + 68 + 69) / 5, "and the line comes back");
  assert.equal(fast[30], (40 + 39 + 38 + 37 + 36) / 5);
  // EMA mode untouched.
  const ema = I.momentumMAs([1, 2, 3, 4, 5, 6], { ma_type: "EMA", fast_len: 2, mid_len: 2, slow_len: 2 });
  assert.equal(ema[0].vals[1], 1.5, "EMA seeding unchanged");
});

test("H3 momentumPanes reads rsi_ma_len / rsi_ma_type; default SMA 14 is unchanged", () => {
  const bars = Array.from({ length: 120 }, (_, i) => ({ time: i * 86400, close: 100 + 10 * Math.sin(i / 5) + i * 0.1 }));
  const rsi = I.rsiPine(bars.map((b) => b.close), I.TV_PLAN.rsiLen);
  const def = I.momentumPanes(bars).rsiSignal;
  const same = I.momentumPanes(bars, { rsi_ma_len: 14, rsi_ma_type: "SMA" }).rsiSignal;
  assert.deepEqual(def, same, "the defaults are the published defaults");
  // The default line is the SMA(14) of the RSI, value for value.
  const i = 80;
  let s = 0; for (let k = i - 13; k <= i; k++) s += rsi[k];
  assert.ok(Math.abs(def[i].value - s / 14) < 1e-9);
  const ten = I.momentumPanes(bars, { rsi_ma_len: 10 }).rsiSignal;
  let s10 = 0; for (let k = i - 9; k <= i; k++) s10 += rsi[k];
  assert.ok(Math.abs(ten[i].value - s10 / 10) < 1e-9, "a published length of 10 is honoured");
  const ema = I.momentumPanes(bars, { rsi_ma_len: 14, rsi_ma_type: "EMA" }).rsiSignal;
  assert.ok(Math.abs(ema[i].value - I.emaPine(rsi, 14)[i]) < 1e-12, "and an EMA type");
  assert.equal(def.length, bars.length, "one point per bar");
  assert.match(CHART, /tf\.panes = tintPanes\(momentumPanes\(bars, mp\)\);/, "the chart passes the payload params");
});

/* ═══════════════ F2 / F3: one price format, honest change ═════════════════════ */
suite("F2 one price precision and F3 the OHLC change");

const fmtApi = () => new Function(`${fnSrc("fmt")} ${fnSrc("fmtDp")} ${fnSrc("fmtSignedPct")} ${fnSrc("ohlcChange")}
  return { fmt, fmtDp, fmtSignedPct, ohlcChange };`)();

test("F2 sub-cent prices keep their digits; nothing tiny prints as 0", () => {
  const { fmt, fmtDp } = fmtApi();
  assert.equal(fmt(0.0000091), "0.00000910");
  assert.equal(fmt(4e-7), "0.000000400", "under 5e-7 used to print 0.00000000-ish");
  assert.equal(fmt(3e-10), "0.000000000300");
  assert.equal(fmt(45.678), "45.678");
  assert.equal(fmt(1234.5, "$"), "$1,234.50", "one fixed locale");
  assert.equal(fmt(null), "—");
  assert.equal(fmtDp(0.0000091), 8);
  assert.equal(fmtDp(250), 2);
  assert.equal(fmt(0.0000123, "", 0.00456), "0.000012", "ref picks the precision");
});

test("F2 the candle axis and the measure tool read the same helper", () => {
  const r = fnSrc("render");
  assert.match(r, /const prec = fmtDp\(Math\.abs\(d\.price \|\| 1\)\);/);
  assert.match(r, /fmt\(Math\.abs\(delta\), cur, a\.price\)/, "the measure tool formats through fmt");
  assert.ok(!/toFixed\(ad\)/.test(r), "the measure tool's own ladder is gone");
});

test("F3 a move that rounds to zero has no sign and no arrow", () => {
  const { fmtSignedPct, ohlcChange } = fmtApi();
  assert.equal(fmtSignedPct(-0.001), "0.00%");
  assert.equal(fmtSignedPct(0.004), "0.00%");
  assert.equal(fmtSignedPct(-1.234), "-1.23%");
  assert.equal(fmtSignedPct(2), "+2.00%");
  const cs = [{ time: 1, close: 100 }, { time: 2, close: 99.999 }];
  const ch = ohlcChange(cs, 2, { open: 100, close: 99.999 });
  assert.equal(ch.text, "0.00%");
  assert.equal(ch.cls, "flat");
  const dn = ohlcChange(cs, 2, { open: 100, close: 98 });
  assert.equal(dn.text, "▼ -2.00%");
});

test("F3 the first bar is measured against its open and SAYS so", () => {
  const { ohlcChange } = fmtApi();
  const cs = [{ time: 1, close: 110 }, { time: 2, close: 120 }];
  const first = ohlcChange(cs, 1, { open: 100, close: 110 });
  assert.equal(first.text, "▲ +10.00% vs open");
  assert.match(first.title, /no prior close/);
  const second = ohlcChange(cs, 2, { open: 111, close: 120 });
  assert.equal(second.text, "▲ +9.09%", "vs the prior close, not the open");
  assert.equal(second.title, "");
  assert.match(fnSrc("render"), /const ch = ohlcChange\(cs, param\.time, bar\);/);
});

/* ═══════════════ partial history ═════════════════════════════════════════════ */
suite("partial history is data, shown as a muted note");

test("a partial /api/price reply is drawn AND noted; a full one clears the note", async () => {
  const el = { hidden: true, textContent: "", title: "" };
  const calls = [];
  let reply = { ok: true, bars: 2, partial: true, missing_windows: 2,
    candles: [{ time: 1, open: 1, high: 1, low: 1, close: 1 }, { time: 2, open: 1, high: 1, low: 1, close: 1 }] };
  const fetch = (u) => { calls.push(u); return Promise.resolve({ ok: true, json: () => Promise.resolve(reply) }); };
  const api = new Function("fetch", "$", `let DATA_META = null;
    const tickerSession = () => null; const toExchangeDates = (b) => b;
    ${constSrc("DAILY_UP_INTERVAL")} ${fnSrc("yahooBars")} ${fnSrc("renderPartialHistory")}
    return { yahooBars, renderPartialHistory };`)(fetch, (s) => (s === "#ct-partial" ? el : null));
  const bars = await api.yahooBars("BHP.AX", "25y", "1d", true);
  assert.equal(bars.length, 2, "the bars that arrived are returned, not an error");
  api.renderPartialHistory();
  assert.equal(el.hidden, false);
  assert.equal(el.textContent, "partial history");
  assert.match(el.title, /2 older history windows/);
  reply = Object.assign({}, reply, { partial: false, missing_windows: 0 });
  await api.yahooBars("BHP.AX", "25y", "1d", true);
  api.renderPartialHistory();
  assert.equal(el.hidden, true, "a full reply clears it");
});

test("the note lives in the header extras, and every paint path renders it", () => {
  assert.match(HTML, /<span class="ct-delayed ct-partial" id="ct-partial" hidden><\/span>/);
  const paints = (CHART.match(/renderPartialHistory\(\); renderDataHonesty\(/g) || []).length;
  const honesty = (CODE.match(/renderDataHonesty\((true)?\);/g) || []).length;
  assert.equal(paints, honesty, "beside every DATA HONESTY render");
  assert.match(fnSrc("vivekCryptoBars"), /partial: !!j\.partial, missing_windows: \+j\.missing_windows \|\| 0/);
});

/* ═══════════════ theme tokens ═════════════════════════════════════════════════ */
suite("chart theme: tokens read at render time, re-applied on vivek:theme");

const themeApi = (vars) => new Function("getComputedStyle", "document",
  `${constSrc("CHART_TOKENS")} ${fnSrc("chartTheme")} ${constSrc("chartFrameOpts")} ${constSrc("candleColorOpts")}
   ${fnSrc("retintColors")} return { CHART_TOKENS, chartTheme, chartFrameOpts, candleColorOpts, retintColors };`)(
  () => ({ getPropertyValue: (n) => (vars[n] != null ? ` ${vars[n]} ` : "") }), { documentElement: {} });

test("fallbacks are the spec's values; a defined token wins", () => {
  const t = themeApi({}).chartTheme();
  // 2026-12-06: the pre-2-Dec chart colours (a transparent pane over the
  // page, #2fd07f / #ff5b5b candles) are back.
  const want = { bg: "transparent", text: "#aab4c5", grid: "rgba(110,125,150,0.10)", crosshair: "#758696",
    border: "rgba(110,125,150,0.22)", up: "#2fd07f", down: "#ff5b5b", volUp: "rgba(47,208,127,0.5)",
    volDown: "rgba(255,91,91,0.42)", accent: "#3b82f6", warn: "#ffb020" };
  for (const k of Object.keys(want)) assert.equal(t[k], want[k], k);
  // Indicators keep today's colours as their fallbacks.
  // Indicator and overlay fallbacks equal styles.css too (every one of them
  // is checked against the stylesheet in test/chart_tokens.test.js).
  assert.equal(t.sma10, "#e5e9f0"); assert.equal(t.sma200, "#ffb020");
  assert.equal(t.momFast, "#2196f3"); assert.equal(t.rsiSignal, "#f59e0b"); assert.equal(t.compare, "#ff6ad5");
  assert.equal(t.bullInk, "#2fd07f"); assert.equal(t.bearInk, "#ff5b5b");
  const t2 = themeApi({ "--chart-up": "#00ff00", "--chart-ind-sma10": "#111111" }).chartTheme();
  assert.equal(t2.up, "#00ff00", "trimmed token value");
  assert.equal(t2.sma10, "#111111");
});

test("frame + candle options are built from the theme; retint swaps baked colours", () => {
  const api = themeApi({});
  const t = api.chartTheme();
  const fr = api.chartFrameOpts(t);
  assert.equal(fr.layout.background.color, t.bg);
  assert.equal(fr.layout.textColor, t.text);
  assert.equal(fr.grid.vertLines.color, t.grid);
  assert.equal(fr.rightPriceScale.borderColor, t.border);
  assert.equal(fr.crosshair.vertLine.color, t.crosshair);
  assert.deepEqual(api.candleColorOpts(t), { upColor: t.up, downColor: t.down, wickUpColor: t.up, wickDownColor: t.down });
  const next = Object.assign({}, t, { volUp: "red", sma10: "blue", macdUp: "lime" });
  const tfs = { "1D": { volume: [{ color: t.volUp, tok: "volUp" }, { color: t.volDown, tok: "volDown" }],
    lines: [{ color: t.sma10, tok: "sma10" }, { color: "#123456" }],
    panes: { macdHist: [{ color: t.macdUp, tok: "macdUp" }] } } };
  api.retintColors(tfs, t, next);
  assert.equal(tfs["1D"].volume[0].color, "red");
  assert.equal(tfs["1D"].volume[1].color, t.volDown, "unchanged tokens stay");
  assert.equal(tfs["1D"].lines[0].color, "blue");
  assert.equal(tfs["1D"].lines[1].color, "#123456", "an untokened (scan JSON) line keeps its colour");
  assert.equal(tfs["1D"].panes.macdHist[0].color, "lime");
});

test("render() takes no hard-coded frame/candle colours and re-applies on vivek:theme", () => {
  const r = fnSrc("render");
  const created = r.slice(r.indexOf("const chart = LC.createChart("), r.indexOf("const vol = chart.addHistogramSeries"));
  for (const lit of ["#aab4c5", "rgba(110,125,150", "#2fd07f", "#ff5b5b", "transparent"]) {
    assert.ok(!created.includes(lit), `createChart/candles still hard-code ${lit}`);
  }
  assert.match(r, /THEME = chartTheme\(\);/, "read at render time");
  assert.match(r, /document\.addEventListener\("vivek:theme", reapplyChartTheme\);/);
  assert.match(r, /onRenderTeardown\(\(\) => document\.removeEventListener\("vivek:theme", reapplyChartTheme\)\);/);
  assert.match(r, /\[chart\]\.concat\(subCharts\)\.forEach\(\(c\) => \{ try \{ c\.applyOptions\(fr\); \}/,
    "every live chart instance, the sub-panes included");
  const panes = r.slice(r.indexOf("const paneOpts"), r.indexOf("subCharts = [macdChart, rsiChart];"));
  assert.ok(!/#aab4c5|rgba\(110,125,150/.test(panes), "the Momentum panes read the theme too");
  for (const k of ["macdLine", "macdSignal", "rsi", "rsiSignal"]) assert.match(r, new RegExp(`color: C\\("${k}"\\)`));
});

test("volume and indicator builders read tokens, not literals", () => {
  for (const fn of ["barsToTF", "barsToStockTF", "barsToVivekTF"]) {
    const f = fnSrc(fn);
    assert.ok(!/rgba\(47,208,127|rgba\(255,91,91|rgba\(0,210,255/.test(f), `${fn} still bakes a volume literal`);
    assert.match(f, /tc\(b\.close >= b\.open \? "volUp" : "volDown"\)|"volUp"/, `${fn} colours volume from the theme`);
  }
  assert.match(fnSrc("barsToVivekTF"), /"sma200"/);
  assert.match(fnSrc("barsToMomentumTF"), /MOM_MA_KEYS\[idx\]/);
});

// Builders run for real, then the theme splits two tokens that SHARE a
// fallback (momFast/macdLine #60A5FA, sma20/ema9 #FACC15, sma43/ema89
// #A78BFA, ema34/ema21 #34D399): each baked colour must follow its OWN token.
function builderEnv(vars) {
  let theme = null;
  const env = new Function("getComputedStyle", "document", "smaArr", "emaArr", "computeScalp", "momentumMAs",
    `${constSrc("CHART_TOKENS")} ${fnSrc("chartTheme")} ${fnSrc("retintColors")}
     let THEME = null; const C = (k) => (THEME || (THEME = chartTheme()))[k];
     ${constSrc("tc")} ${constSrc("MOM_MA_KEYS")}
     ${fnSrc("barsToTF")} ${fnSrc("barsToStockTF")} ${fnSrc("barsToVivekTF")} ${fnSrc("tintPanes")}
     ${fnSrc("barsToMomentumTF")}
     return { chartTheme, retintColors, barsToTF, barsToStockTF, barsToVivekTF, barsToMomentumTF, tintPanes,
              setTheme: (t) => { THEME = t; }, theme: () => THEME };`)(
    () => ({ getPropertyValue: (n) => (vars[n] != null ? vars[n] : "") }), { documentElement: {} },
    I.smaArr, I.emaArr, I.computeScalp, I.momentumMAs);
  return env;
}

test("retint follows the TOKEN when a theme splits two tokens that share a colour", () => {
  const vars = {};
  const env = builderEnv(vars);
  const bars = Array.from({ length: 240 }, (_, i) => ({ time: 86400 * (i + 1), open: 10 + Math.sin(i / 7),
    high: 11 + Math.sin(i / 7), low: 9 + Math.sin(i / 7), close: 10 + Math.sin(i / 5), volume: 1000 + (i % 9) * 400 }));
  const prev = env.chartTheme();
  env.setTheme(prev);
  assert.equal(prev.momFast, prev.macdLine, "the shared fallback this test is about");
  assert.equal(prev.sma20, prev.ema9); assert.equal(prev.sma43, prev.ema89); assert.equal(prev.ema34, prev.ema21);
  const tfs = { M: env.barsToMomentumTF(bars), V: env.barsToVivekTF(bars),
    S: env.barsToStockTF(bars), T: env.barsToTF(bars) };
  tfs.M.panes = env.tintPanes({ macdHist: [{ value: 1 }, { value: -1 }, { value: null }] });
  const next = Object.assign({}, prev, { momFast: "#0055ff", macdLine: "#ff0000", sma20: "#202020", ema9: "#090909",
    sma43: "#434343", ema89: "#898989", ema34: "#343434", ema21: "#212121", volUp: "#00aa00", volSpike: "#00ffff",
    macdUp: "#00ee00", macdDown: "#ee0000", bbBand: "#bbbbbb" });
  env.retintColors(tfs, prev, next);
  const by = (tf, name) => tfs[tf].lines.find((l) => l.name === name);
  const mom = tfs.M.lines;
  assert.ok(mom.length >= 1, "momentum MAs built");
  assert.equal(mom[0].color, "#0055ff", "Momentum fast EMA takes momFast, not the MACD colour");
  assert.equal(by("V", "SMA 20").color, "#202020");
  assert.equal(by("V", "SMA 43").color, "#434343");
  assert.equal(by("S", "EMA 89").color, "#898989");
  assert.equal(by("S", "EMA 34").color, "#343434");
  assert.equal(by("T", "EMA 9").color, "#090909");
  assert.equal(by("T", "EMA 21").color, "#212121");
  assert.equal(by("T", "BB Upper").color, "#bbbbbb");
  for (const tf of ["V", "S", "T", "M"]) {
    for (const v of tfs[tf].volume) {
      assert.ok(v.tok, `${tf} volume bar stamped with its token`);
      assert.equal(v.color, next[v.tok], `${tf} volume bar follows ${v.tok}`);
    }
  }
  assert.equal(tfs.M.panes.macdHist[0].color, "#00ee00");
  assert.equal(tfs.M.panes.macdHist[1].color, "#ee0000");
  assert.equal(tfs.M.panes.macdHist[2].color, undefined, "a null bar stays uncoloured");
});

// A test whose promise never settles (a missing timeout!) would otherwise let
// node exit 0 mid-queue with nothing reported.
let finished = false;
process.on("exit", () => { if (!finished) { console.error("chart_fixes.test.js: the queue never finished"); process.exitCode = 1; } });
runQueue().then(() => {
  finished = true;
  console.log(`\nchart_fixes.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
