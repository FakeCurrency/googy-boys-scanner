#!/usr/bin/env node
/* Chart refinements, REFINE200 #101-#118 (2026-10-14).

   Eighteen chart findings, each reproduced in a headless browser before it was
   fixed. Every test here runs the SHIPPED code: functions are sliced out of
   public/js/chart.js by asking the parser where a declaration ends (the
   momentum/deep_history pattern), never re-typed, so a fixture cannot drift in
   step with the bug it is meant to catch. Where a fix is wiring rather than
   arithmetic, the pin reads the line that does the work.

   Run with: node test/chart_refine.test.js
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
const CSS = fs.readFileSync(path.join(ROOT, "public", "css", "chart.css"), "utf8");
// Comments stripped, for pins that must not pass on prose.
const CODE = CHART.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/[^\n]*/g, "$1");

function fnSrc(name, src = CHART) {
  // `async function` included, so an awaiting body still parses on its own.
  const at = src.search(new RegExp(`\\b(async\\s+)?function\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `chart.js no longer defines ${name}`);
  for (let i = src.indexOf("{", at); i < src.length; i++) {
    if (src[i] !== "}") continue;
    const cand = src.slice(at, i + 1);
    try { new Function("return (" + cand + ");"); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error("slice " + name);
}
function constSrc(name, src = CHART) {
  const at = src.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `chart.js no longer declares ${name}`);
  for (let i = src.indexOf(";", at); i > 0; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(cand); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error("slice const " + name);
}
// The body of a render()-scoped function (nested, so fnSrc's file-wide search
// still finds it -- names are unique in chart.js).
const body = (name) => fnSrc(name);

/* ═══════════════ #101 the 200-SMA tag names the timeframe it is ═══════════ */
suite("#101 the 200-SMA line and the TF tooltips say which plan is drawn");

test("the on-chart tag and the footer share one rule: W / 3D / 4H / D, or D·ref", () => {
  const f = new Function(`${constSrc("SMA_TF_CODE")} ${constSrc("smaTfCode")} return smaTfCode;`)();
  assert.equal(f("1W", false), "W");
  assert.equal(f("3D", false), "3D", "a REAL 3-Day plan was labelled D");
  assert.equal(f("4H", false), "4H", "a REAL 4H plan was labelled D (ref)");
  assert.equal(f("1D", false), "D");
  assert.equal(f("4H", true), "D·ref", "a 4H view that borrowed the Daily plan says so");
  assert.equal(f("3D", true), "D·ref");
  // Both name the level through smaLevelName since 2026-12-22 ("200 SMA", or
  // "SMA 86" on a short-history proxy: test/chart_honesty.test.js) and still
  // take the timeframe code from the one helper.
  assert.match(body("applyVivekLevels"), /const lvlLabel = smaLevelName\(lv\) \+ "·" \+ smaTfCode\(key, !!\(tfs\[key\] \|\| \{\}\)\.approx\) \+/);
  assert.match(body("renderVivekFooter"), /\$\{smaLevelName\(lv\)\} \(\$\{smaTfCode\(tfKey, isRef\)\}/,
    "the footer reads the same helpers, so the two cannot disagree again");
  const name = new Function(`${constSrc("smaProxyWin")} ${constSrc("smaLevelName")} return smaLevelName;`)();
  assert.equal(name({ level: 1 }), "200 SMA", "a plan that does not say proxy is the 200 SMA, as before");
  assert.equal(name(null), "200 SMA");
});

test("'trade levels are the Daily plan' is said only where it is true", () => {
  const f = new Function(`${constSrc("TF_TITLE")} ${fnSrc("tfTitle")} return tfTitle;`)();
  assert.ok(!/Daily plan/.test(f("4H", { approx: false }, false)), "a real 4H plan is its own");
  assert.ok(!/Daily plan/.test(f("3D", { approx: false }, false)), "a real 3-Day plan is its own");
  assert.match(f("4H", { approx: true }, false), /trade levels are the Daily plan/);
  assert.match(f("3D", { approx: true }, false), /^3-day candles · trade levels are the Daily plan$/);
  assert.match(f("4H", null, false), /^≈2y max history/);
  assert.equal(f("1D", { approx: false }, false), "", "no tooltip where there is nothing to say");
  assert.match(f("3D", {}, true), /3-session/, "Momentum's 3D counts sessions, and says so");
  assert.ok(!Object.values(new Function(`${constSrc("TF_TITLE")} return TF_TITLE;`)())
    .some((t) => /Daily plan/.test(t)), "no fixed tooltip claims the Daily plan");
});

/* ═══════════════ #107 the FUND / REIT chip honours is_product ═══════════════ */
suite("#107 the chart's FUND / REIT chip reads the scanner's verdict first");

// The real PM factory in a DOM-less sandbox, as staleview.test.js does.
const SHARED = fs.readFileSync(path.join(ROOT, "public", "js", "phasemap-shared.js"), "utf8");
const PM = (() => {
  const sandbox = { window: {}, localStorage: { getItem: () => null, setItem: () => {} },
    document: undefined, fetch: () => Promise.reject(new Error("no net in tests")),
    console, JSON, Math, Date, String, Number, Array, Object, Promise, RegExp, parseFloat, parseInt };
  sandbox.globalThis = sandbox;
  require("vm").createContext(sandbox);
  require("vm").runInContext(SHARED, sandbox);
  return sandbox.window.PM;
})();
const chartFund = (pm) => new Function("window", `${fnSrc("isFundReit")} return isFundReit;`)({ PM: pm });

test("is_product false beats a fund-looking name: TRMK (Trustmark) is a bank", () => {
  const f = chartFund(PM);
  assert.equal(f({ symbol: "TRMK", name: "Trustmark Corporation - Common Stock", is_product: false }), false,
    "the old substring rule matched TRUST inside Trustmark");
});

test("is_product true beats a clean name: the A+ preferreds and LICs wear the chip", () => {
  const f = chartFund(PM);
  for (const [symbol, name] of [["STRK", "Strategy Inc - 8.00% Series A Perpetual Strike Preferred Stock"],
                                 ["HBANP", "Huntington Bancshares Incorporated - Depositary Shares"],
                                 ["AFI", "Australian Foundation Investment Company Limited"]]) {
    assert.equal(f({ symbol, name, is_product: true }), true, symbol);
  }
});

test("absent verdict -> WORD-BOUNDARY keywords (NETFLIX is not an ETF)", () => {
  const f = chartFund(PM);
  assert.equal(f({ symbol: "NFLX", name: "Netflix, Inc. - Common Stock" }), false);
  assert.equal(f({ symbol: "CQR", name: "Charter Hall Retail REIT" }), true);
  assert.equal(f({ symbol: "XYZ", name: "XYZ", sector: "Real Estate Investment Trust" }), true);
  assert.equal(f({ symbol: "EVT", name: "EVT" }), false, "a held position with only a ticker");
});

test("no shared helpers loaded -> only an explicit true is a product", () => {
  const f = chartFund(undefined);
  assert.equal(f({ name: "Charter Hall Retail REIT" }), false, "no guessing without the shared rule");
  assert.equal(f({ name: "x", is_product: true }), true);
});

test("the chart keeps no keyword list of its own, and every fallback carries the flag", () => {
  assert.ok(!/FUND_NAME_KW|FUND_SECTOR_HINTS|NON_OP_SECTORS/.test(CODE), "a second keyword copy drifts");
  for (const fb of ["vivekFallback", "pmOnlyFallback", "momentumFallback", "liveFallback"]) {
    assert.match(fnSrc(fb), /is_product: /, `${fb} must copy is_product onto d`);
  }
  const html = fs.readFileSync(path.join(ROOT, "public", "chart.html"), "utf8");
  assert.ok(html.indexOf("js/phasemap-shared.js") > 0 &&
            html.indexOf("js/phasemap-shared.js") < html.indexOf("js/chart.js"),
    "PM must load before chart.js for the shared rule to be there");
});

suite("WP16 the PhaseMap zone labels share PM.fmtPrice");

test("PhaseMap zone labels use PM.fmtPrice, not a stale copy of it (REFINE200 WP16)", () => {
  // The chart carried the old 8-dp-and-strip rule that printed BONK-class
  // bands as "0." — one formatter now, the shared one.
  assert.ok(!/toFixed\(8\)\.replace\(\/0\+\$\//.test(CODE), "a private copy of the old sub-0.001 rule is back");
  assert.match(CODE, /const pf = \(x\) => \(window\.PM && window\.PM\.fmtPrice \? window\.PM\.fmtPrice\(x\)/);
  assert.equal(PM.fmtPrice(2.05331e-5), "0.00002053");
});

/* ═══════════════ #109 one TradingView link for every mode ═══════════════ */
suite("#109 'Open in TradingView' is set on every chart, exchange-prefixed");

test("footer() sets #cf-tv before any branch returns, from tvSymbolFor", () => {
  const f = fnSrc("footer");
  const set = f.indexOf("tvSymbolFor(d.symbol, d.asset_type)");
  assert.ok(set > 0, "footer must build the link from tvSymbolFor");
  assert.ok(set < f.indexOf("if (d._vivek)") && set < f.indexOf("if (d._momentum)"),
    "the Momentum and VIVEK branches return early; the link must be set first");
  assert.ok(!/tv_symbol/.test(CODE), "no payload carries tv_symbol; the fallback linked bare BHP (the NYSE ADR)");
});

test("the link a PhaseMap-only ASX chart and a Momentum chart now get", () => {
  const run = (market, d) => {
    const el = { href: null };
    const $ = (sel) => (sel === "#cf-tv" ? el : { set innerHTML(_) {}, set textContent(_) {}, hidden: true,
      classList: { add() {}, remove() {} } });
    const fn = new Function("market", "$", "renderVivekFooter", "renderMomentumFooter", "fmt",
      `const isCryptoMarket = (t) => t === "crypto" || market === "crypto";
       ${fnSrc("tvSymbolFor")} ${fnSrc("footer")} return footer;`)(market, $, () => {}, () => {}, String);
    fn(d);
    return el.href;
  };
  assert.equal(run("asx", { symbol: "BHP", asset_type: null, _pm: true }),
    "https://www.tradingview.com/chart/?symbol=ASX%3ABHP");
  assert.equal(run("asx", { symbol: "EOS", asset_type: null, _momentum: true }),
    "https://www.tradingview.com/chart/?symbol=ASX%3AEOS", "Momentum used to leave href unset");
  assert.equal(run("crypto", { symbol: "JUP", asset_type: "crypto", _vivek: true }),
    "https://www.tradingview.com/chart/?symbol=CRYPTO%3AJUPUSD");
  assert.equal(run("nasdaq", { symbol: "AAPL", asset_type: null }),
    "https://www.tradingview.com/chart/?symbol=AAPL");
});

/* ═══════════════ #104 Momentum's prev/next reads the Momentum list ═══════════ */
suite("#104 a Momentum chart steps the Momentum list, not a 404");

const sourceFor = (market, mode) => new Function("market", "mode", "isMomentum",
  `${fnSrc("scanSource")} return scanSource();`)(market, mode, mode === "momentum");

test("each mode reads the file that exists", () => {
  assert.equal(sourceFor("asx", "momentum").file, "data/momentum/asx.json", "was data/asx.json (404)");
  assert.equal(sourceFor("nasdaq", "momentum").file, "data/momentum/nasdaq.json");
  assert.equal(sourceFor("asx", "vivek").file, "data/asx_vivek.json");
  assert.equal(sourceFor("nasdaq", "spec").file, "data/nasdaq_spec.json");
  assert.equal(sourceFor("scalp", "scalp").file, "data/scalp.json");
  assert.equal(sourceFor("asx", "momentum").sOf({ symbol: "EOS" }), "EOS");
  for (const [m, mode] of [["asx", "momentum"], ["asx", "vivek"], ["nasdaq", "spec"]]) {
    assert.ok(fs.existsSync(path.join(ROOT, "public", sourceFor(m, mode).file)), `${m}/${mode} file is published`);
  }
});

test("the arrows keep the reader in Momentum, and the dead lens suffixes are gone", () => {
  const nav = fnSrc("wireScanNav");
  assert.match(nav, /let \{ file, sOf \} = scanSource\(\);/);
  assert.match(nav, /isMomentum \? `chart\.html\?m=\$\{market\}&s=\$\{encodeURIComponent\(s\)\}&src=momentum`/);
  assert.match(fnSrc("fetchResultMeta"), /const \{ file, sOf \} = scanSource\(\);/, "one answer for both readers");
  assert.ok(!/_reversal|"_short"/.test(CODE), "reversal/short lenses were removed months ago");
});

test("a crypto Momentum chart keeps its own timeframes (no 15M/30M/1H stream)", () => {
  assert.match(CODE, /const pair = \(!d\._vivek && !d\._heldPlan && !d\._pm && !d\._momentum &&/,
    "measured: BTC&src=momentum drew 15M/30M/1H scalp bars with two empty panes");
});

/* ═══════════════ #116 one request per data file ═══════════════ */
suite("#116 opening a chart fetches each scan file once");

test("fetchJsonOnce: one request per URL, shared; a failure resolves null", async () => {
  const calls = [];
  const fetch = (u) => { calls.push(u); return Promise.resolve(u.includes("bad")
    ? { ok: false, status: 404 } : { ok: true, json: () => Promise.resolve({ u }) }); };
  const once = new Function("fetch", `${constSrc("_jsonOnce")} ${fnSrc("fetchJsonOnce")} return fetchJsonOnce;`)(fetch);
  const [a, b, c] = await Promise.all([once("data/asx_vivek.json"), once("data/asx_vivek.json"), once("data/asx_vivek.json")]);
  assert.equal(calls.length, 1, "three readers, one request");
  assert.ok(a === b && b === c, "and one parsed object");
  assert.equal(await once("data/bad.json"), null);
  const boom = new Function("fetch", `${constSrc("_jsonOnce")} ${fnSrc("fetchJsonOnce")} return fetchJsonOnce;`)(
    () => Promise.reject(new Error("offline")));
  assert.equal(await boom("x"), null, "a network failure must not reject into a second reader");
});

test("the summary, the book and the momentum file have no direct fetch left", () => {
  assert.ok(!/fetch\(\s*`data\/\$\{market\}_vivek\.json`/.test(CODE), "<market>_vivek.json fetched outside fetchJsonOnce");
  assert.ok(!/fetch\(\s*"data\/vivek_bot_book\.json"/.test(CODE), "the bot book fetched outside fetchJsonOnce");
  assert.ok(!/fetch\(\s*`data\/momentum\//.test(CODE), "the momentum file fetched twice (row + arrows)");
  for (const fn of ["fetchResultMeta", "wireScanNav", "wireBotPosBanner", "momentumRow", "pmChartBars"]) {
    assert.match(fnSrc(fn), /fetchJsonOnce\(/, `${fn} must share the request`);
  }
});

test("fetchResultMeta stamps currency on a COPY, never on the shared row", () => {
  const f = fnSrc("fetchResultMeta");
  assert.ok(!/row\.currency_symbol = /.test(f), "mutating the shared parsed file leaks into other readers");
  assert.match(f, /Object\.assign\(\{\}, found, \{ currency_symbol:/);
});

/* ═══════════════ 22 Dec 2026: the prices are asked for first ═══════════════
 * A stock chart asked for its prices only after its scan row AND the plan file
 * had arrived, one after the other. boot() now starts the two price requests
 * the chart opens on at once. Same addresses, same options, and each early
 * reply is read once. (The plan file still follows the scan row: loading it
 * beside the scan file was measured and gained nothing.) */
suite("a stock chart asks for its prices before the scan file lands");

const settle = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r)); };
// The SHIPPED boot(), its readers and the constants that read the address bar,
// on a network the test answers by hand. The three drawing routes are stand-ins
// that make the reads the real ones make (chart_engine_parity pins those).
function bootHarness(qs) {
  const seen = [], open = {}, drew = [], fails = [];
  const fetch = (url, opts) => { seen.push({ url, opts });
    return new Promise((res, rej) => { (open[url] = open[url] || []).push({ res, rej }); }); };
  const timers = [];
  const consts = ["params", "VALID_MARKETS", "marketRaw", "market", "symbol", "urlMode", "srcParam", "wantsMomentum", "mode",
    "isVivek", "isMomentum", "fewPlans", "pmDirWanted", "YF_TICKER", "isCryptoMarket", "MOM_SESSION", "_sessFmt",
    "DAILY_UP_INTERVAL", "DAILY_RANGE", "_jsonOnce", "pmTickerUrl", "heldPlan", "baseSymbol"].map((n) => constSrc(n)).join("\n");
  const fns = ["sessionClock", "exchangeDay", "tickerSession", "toExchangeDates", "yfTickerFor", "yahooBars", "fetchJsonOnce",
    "scanSource", "fetchResultMeta", "fetchPhaseMapRec", "pmRecFromTickerFile", "pmRecFromLatest", "momentumRow", "ignitionMeta",
    "startStockPrices", "bootFail", "boot"].map((n) => fnSrc(n)).join("\n");
  const api = new Function("location", "fetch", "setTimeout", "drew", "fails", "console", `
    let DATA_META = null, pmRec = null;
    ${consts}\n${fns}
    const fail = (m) => fails.push(m);
    const [initOffline, initHeaderMore, initMobileSheet, wireShare, emptyState, wireScanNav, wireBotPosBanner] = Array(7).fill(() => {});
    const read = (route, daily) => { const got = { route }; drew.push(got);
      if (market === "crypto") return;
      if (daily) yahooBars(yfTickerFor(baseSymbol, null), DAILY_RANGE, "1d", true).then((b) => { got.daily = b; }, (e) => { got.dailyErr = e.message; });
      yahooBars(yfTickerFor(baseSymbol, null), "2y", "1h").then((b) => { got.hourly = b; }, (e) => { got.hourlyErr = e.message; }); };
    const vivekFallback = (s, meta) => { read("vivek", true); drew[0].meta = meta; }, momentumFallback = () => read("momentum", true);
    const pmOnlyFallback = () => read("phasemap", false), heldPlanFallback = () => read("held", true), fallbackFromLive = () => {};
    return { boot, yahooBars, DAILY_RANGE, meta: () => DATA_META };`)(
    { search: qs }, fetch, (fn, ms) => { timers.push({ fn, ms }); }, drew, fails, { error() {} });
  // answer the oldest open request whose address holds `part`
  const answer = async (part, body, status) => {
    const url = Object.keys(open).find((u) => u.includes(part) && open[u].length);
    assert.ok(url, `nothing asked for "${part}"; asked: ${seen.map((x) => x.url).join(" ")}`);
    const q = open[url].shift();
    if (body instanceof Error) q.rej(body);
    else q.res({ ok: !status || status === 200, status: status || 200, json: async () => body });
    await settle();
  };
  return { api, seen, urls: () => seen.map((x) => x.url), drew, fails, timers, answer };
}
const DAY = "/api/price?symbol=LOV.AX&range=25y&interval=1d", HOUR = "/api/price?symbol=LOV.AX&range=2y&interval=1h";
const BARS = (t, c) => ({ ok: true, bars: 1, candles: [{ time: t, open: c, high: c, low: c, close: c, volume: 1 }] });
const ROW = { symbol: "LOV", entry: 1, stop: 0.9, tp1: 1.2, plans: { "1D": { lite: 1 } } };
const SCAN = { schema_version: 5, currency_symbol: "A$", results: [ROW] };
const PLANS = { rows: { LOV: { plans: { "1D": { full: 1 } } } } };

test("a deck link: the prices go out with the scan file, and nothing is asked twice", async () => {
  const h = bootHarness("?m=asx&s=LOV&mode=vivek");
  h.api.boot();
  const first = ["data/asx_vivek.json", "data/phasemap/charts/asx/LOV.json", DAY, HOUR];
  assert.deepEqual([...h.urls()].sort(), [...first].sort(), "all four before any of them has answered");
  for (const u of [DAY, HOUR]) assert.deepEqual(h.seen.find((x) => x.url === u).opts, { cache: "no-store" }, "the request itself is unchanged");
  await h.answer("range=25y", BARS(Date.parse("2026-12-20T23:00:00Z") / 1000, 30));   // prices first: they wait for the row
  assert.equal(h.api.meta(), null, "an early reply describes no chart until a chart reads it");
  await h.answer("charts/asx", null, 404);
  await h.answer("asx_vivek.json", SCAN);
  assert.equal(h.drew.length, 0);
  await h.answer("asx_vivek_detail", PLANS);
  await h.answer("range=2y", BARS(1790000000, 29));
  assert.deepEqual(h.drew[0].meta.plans, { "1D": { full: 1 } }, "the plan file is joined as before");
  assert.equal(h.drew[0].daily[0].time, Date.parse("2026-12-21T00:00:00Z") / 1000, "dated on the exchange, as before");
  assert.equal(h.drew[0].hourly[0].close, 29);
  assert.equal(h.api.meta().yf, "LOV.AX");
  assert.equal(h.seen.length, first.length + 1, "the plan file, and no second request for anything");
});

test("an early reply is read once: the next read of the same address asks again", async () => {
  const h = bootHarness("?m=asx&s=LOV&mode=vivek");
  h.api.yahooBars("LOV.AX", "25y", "1d", false, true);
  const a = h.api.yahooBars("LOV.AX", "25y", "1d", true), b = h.api.yahooBars("LOV.AX", "25y", "1d", true);
  assert.equal(h.seen.length, 2);
  await h.answer("range=25y", BARS(86400 * 20000, 1)); await h.answer("range=25y", BARS(86400 * 20001, 2));
  assert.deepEqual([(await a)[0].close, (await b)[0].close], [1, 2]);
});

test("a reply nobody read is let go after 20 seconds, the edge cache's own limit", () => {
  const h = bootHarness("?m=asx&s=LOV&mode=vivek");
  h.api.yahooBars("LOV.AX", "25y", "1d", false, true);
  assert.deepEqual(h.timers.map((t) => t.ms), [20000]);
  h.timers[0].fn();
  h.api.yahooBars("LOV.AX", "25y", "1d", true);
  assert.equal(h.seen.length, 2, "an old reply was drawn as the live one");
});

test("an early request that fails is reported by the read that needed it, and by nothing else", async () => {
  let loud = null;
  const on = (e) => { loud = e; };
  process.on("unhandledRejection", on);
  const h = bootHarness("?m=asx&s=LOV&mode=vivek");
  h.api.boot();
  await h.answer("range=25y", null, 502);
  await h.answer("range=2y", new Error("offline"));
  assert.equal(h.fails.length, 0);
  await h.answer("charts/asx", null, 404); await h.answer("asx_vivek.json", SCAN); await h.answer("asx_vivek_detail", null, 404);
  process.off("unhandledRejection", on);
  assert.equal(loud, null);
  assert.deepEqual([h.drew[0].dailyErr, h.drew[0].hourlyErr], ["502", "offline"], "as if it had been asked now");
  assert.deepEqual(h.drew[0].meta.plans, ROW.plans, "no plan file: the scan row's own plans");
  assert.equal(h.seen.length, 5, "and a failed price read is not asked for twice");
});

test("a PhaseMap or Ignition link starts only the hourly prices: few of those names have a plan", async () => {
  for (const qs of ["&src=phasemap&dir=bullish", "&pm=1", "&src=ignition"]) {
    const h = bootHarness("?m=asx&s=LOV" + qs);
    h.api.boot();
    assert.deepEqual([...h.urls()].sort(), ["/api/price?symbol=LOV.AX&range=2y&interval=1h", "data/asx_vivek.json", "data/phasemap/charts/asx/LOV.json"], qs);
    await h.answer("charts/asx", null, 404); await h.answer("asx_vivek.json", { schema_version: 5, results: [] });
    assert.equal(h.drew[0].route, "phasemap");
    assert.equal(h.seen.length, 3, "the saved candles are drawn: no daily pull that nobody would read");
    // ... and one that does have a plan still gets its daily prices
    const p = bootHarness("?m=asx&s=LOV" + qs);
    p.api.boot();
    await p.answer("charts/asx", null, 404); await p.answer("asx_vivek.json", SCAN); await p.answer("asx_vivek_detail", PLANS);
    assert.equal(p.drew[0].route, "vivek");
    assert.deepEqual(p.urls().filter((u) => u.startsWith("/api")).sort(), [HOUR, DAY].sort());
  }
});

test("Momentum gets the same start; crypto, Specs and a held position ask exactly as before", () => {
  const at = (qs) => { const h = bootHarness(qs); h.api.boot(); return h.urls().filter((u) => u.startsWith("/api")); };
  assert.deepEqual(at("?m=nasdaq&s=AAPL&src=momentum").sort(),
    ["/api/price?symbol=AAPL&range=25y&interval=1d", "/api/price?symbol=AAPL&range=2y&interval=1h"]);
  assert.deepEqual(at("?m=crypto&s=TAO&mode=vivek"), [], "a coin's venue comes from its scan row");
  assert.deepEqual(at("?m=asx&s=LOV&mode=spec&src=specs"), []);
  assert.equal(at("?m=asx&s=LOV&src=journal&he=1&hs=0.9&ht1=1.2").length, 2, "the held chart's own two reads, once each");
});

/* ═══════════════ #71 a chart reads ONE PhaseMap record, not the market ═══════════ */
suite("#71 the PhaseMap record comes from the per-ticker file when it carries one");

function pmHarness(files, dir = "") {
  const calls = [];
  const fetch = (u) => {
    calls.push(u);
    const key = u.replace(/\?.*$/, "");
    return Promise.resolve(key in files
      ? { ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(files[key]))) }
      : { ok: false, status: 404, json: () => Promise.reject(new Error("404")) });
  };
  const api = new Function("fetch", "market", "symbol", "isMomentum", "params", "pmDirWanted",
    `${constSrc("_jsonOnce")} ${fnSrc("fetchJsonOnce")} ${constSrc("pmTickerUrl")}
     ${fnSrc("pmRecFromTickerFile")} ${fnSrc("pmRecFromLatest")} ${fnSrc("fetchPhaseMapRec")}
     return { fetchPhaseMapRec, pmRecFromTickerFile };`)(
    fetch, "asx", "abc", false, new URLSearchParams(""), dir);
  return { api, calls };
}
const PMREC = (dir, extra) => Object.assign({ ticker: "ABC", direction: dir, state: "RUNNING", zones: [] }, extra || {});

test("a per-ticker file WITH the record: one small request, no 1 MB market file", async () => {
  const h = pmHarness({ "data/phasemap/charts/asx/ABC.json":
    { ticker: "ABC", candles: [], records: [PMREC("bullish"), PMREC("bearish")],
      narrations: { "ABC|bullish": "up story", "ABC|bearish": "down story" } } }, "bearish");
  const rec = await h.api.fetchPhaseMapRec();
  assert.equal(rec.direction, "bearish", "?dir= still picks the side");
  assert.equal(rec.narration, "down story");
  assert.deepEqual(h.calls, ["data/phasemap/charts/asx/ABC.json"]);
});

test("the record shapes the writer may use all read", () => {
  const { api } = pmHarness({});
  const one = api.pmRecFromTickerFile({ record: PMREC("bullish"), narration: "n" }, "ABC", "");
  assert.equal(one.narration, "n");
  const keyed = api.pmRecFromTickerFile({ record: [PMREC("bullish")], narration: { bullish: "b" } }, "ABC", "");
  assert.equal(keyed.narration, "b");
  const inline = api.pmRecFromTickerFile({ records: [PMREC("bullish", { narration: "own" })] }, "ABC", "");
  assert.equal(inline.narration, "own");
  assert.equal(api.pmRecFromTickerFile({ record: null }, "ABC", ""), null, "the file says: no record");
  assert.equal(api.pmRecFromTickerFile({ ticker: "ABC", candles: [] }, "ABC", ""), undefined,
    "a file from before the record keys -> the caller reads latest.json");
  const src = { records: [PMREC("bullish")] };
  api.pmRecFromTickerFile(src, "ABC", "");
  assert.ok(!("narration" in src.records[0]), "the shared parsed file is not mutated");
});

test("the writer's two-direction shape: records = [{record, narration}]", () => {
  // phasemap/run.py _chart_payload; WEB (asx) on 2026-10-15 never left
  // "Loading chart..." because the wrapper was read as the record.
  const { api } = pmHarness({});
  const tj = { ticker: "ABC", candles: [], record: PMREC("bullish"), narration: "up",
    records: [{ record: PMREC("bullish"), narration: "up" }, { record: PMREC("bearish"), narration: "down" }] };
  const bear = api.pmRecFromTickerFile(tj, "ABC", "bearish");
  assert.equal(bear.state, "RUNNING");
  assert.equal(bear.direction, "bearish");
  assert.equal(bear.narration, "down");
  const first = api.pmRecFromTickerFile(tj, "ABC", "");
  assert.equal(first.direction, "bullish");
  assert.equal(first.narration, "up");
  assert.ok(!("narration" in tj.records[1].record), "the shared parsed file is not mutated");
});

test("an old per-ticker file falls back to latest.json + narrations, as before", async () => {
  const h = pmHarness({
    "data/phasemap/charts/asx/ABC.json": { ticker: "ABC", candles: [] },
    "data/phasemap/asx/latest.json": { run_date: "2026-10-14", results: [PMREC("bullish")] },
    "data/phasemap/asx/narrations.json": { run_date: "2026-10-14", narrations: { "ABC|bullish": "old path" } },
  });
  const rec = await h.api.fetchPhaseMapRec();
  assert.equal(rec.narration, "old path");
  assert.deepEqual(h.calls.slice(1).sort(), ["data/phasemap/asx/latest.json", "data/phasemap/asx/narrations.json"]);
});

test("no per-ticker file = no PhaseMap record, and nothing else is downloaded", async () => {
  const h = pmHarness({ "data/phasemap/asx/latest.json": { results: [PMREC("bullish")] } });
  assert.equal(await h.api.fetchPhaseMapRec(), null);
  assert.deepEqual(h.calls, ["data/phasemap/charts/asx/ABC.json"],
    "phasemap/run.py writes the file for every ticker with a record and prunes the rest");
});

/* ═══════════════ #103 the Auto box shows on the day its signal fires ═══════════ */
suite("#103 a signal on the newest bar still draws its box");

test("momBoxSpan never returns a one-point span", () => {
  const span = new Function(`${fnSrc("momBoxSpan")} return momBoxSpan;`)();
  const cs = [10, 20, 30, 40].map((time) => ({ time }));
  assert.deepEqual(span({ bar: { time: 20 } }, cs), [20, 40], "an older signal: signal bar -> last bar");
  assert.deepEqual(span({ bar: { time: 40 } }, cs), [30, 40],
    "age 0: x0 === xN drew NOTHING (LWC renders a one-point series as no line)");
  assert.deepEqual(span({}, cs), [10, 40]);
  assert.deepEqual(span({ bar: { time: 10 } }, []), [null, null]);
  for (const fn of ["applyMomentumPlan", "paintMomentumZones"]) {
    assert.match(fnSrc(fn), /= momBoxSpan\(pl, cs\);/, `${fn} must use the same span`);
  }
});

/* ═══════════════ #102 the MACD / RSI panes follow the window ═══════════ */
suite("#102 the Momentum panes resize with the page");

test("a ResizeObserver resizes both panes and is torn down with the render", () => {
  const at = CHART.indexOf("let macdHistS = null");   // bound FORWARD: the heading also names shadeRows earlier
  const pane = CHART.slice(at, CHART.indexOf("// ── Session / weekend shading", at));
  assert.ok(pane.length > 1000, "the pane slice is non-empty");
  assert.match(pane, /const paneRo = new ResizeObserver\(/);
  assert.match(pane, /\[\[macdChart, macdBox\], \[rsiChart, rsiBox\]\]\.forEach\(\(\[c, b\]\) => \{\s*try \{ c\.applyOptions\(\{ width: b\.clientWidth, height: b\.clientHeight \}\);/);
  assert.match(pane, /paneRo\.observe\(macdBox\);\s*paneRo\.observe\(rsiBox\);/);
  assert.match(pane, /onRenderTeardown\(\(\) => paneRo\.disconnect\(\)\);/);
  assert.match(CODE, /onRenderTeardown\(\(\) => ro\.disconnect\(\)\);/, "the price chart's observer too");
  assert.match(CODE, /onRenderTeardown\(\(\) => cro\.disconnect\(\)\);/, "and the drawing layer's");
});

/* ═══════════════ #110 My size and ⧉ Plan follow the Momentum timeframe ═══════════ */
suite("#110 Momentum: the size and the plan copy belong to the timeframe on screen");

test("applyMomentumPlan names the TF and recomputes the size on EVERY timeframe", () => {
  const f = fnSrc("applyMomentumPlan");
  const tf = f.indexOf("d._activeTf = key;"), noPlan = f.indexOf("if (!pl) {");
  assert.ok(tf > 0 && tf < noPlan, "the TF must be set before the no-plan branch returns");
  assert.equal((f.match(/d\._recalcMySize\(\)/g) || []).length, 2, "both branches recompute My size");
  assert.match(f, /dir: pl\.dir === 1 \? "LONG" : "SHORT"/, "a TF's box can face the other way from the 1D header");
});

test("no plan on this TF sizes nothing and copies nothing; no disclaimer, no '· ·'", () => {
  assert.match(fnSrc("wireSizeCalc"), /if \(d\._activeTf && d\._activeLevels === null\) \{\s*out\.textContent = `No plan on \$\{d\._activeTf\}/);
  const click = CHART.slice(CHART.indexOf("if (planBtn) planBtn.onclick"), CHART.indexOf("// ── Drawing tools + measure"));
  assert.match(click, /const noPlanHere = !!d\._activeTf && d\._activeLevels === null;/);
  assert.match(click, /`— no plan on \$\{d\._activeTf\}`/);
  assert.ok(!/not advice/.test(CHART), "the owner ruled disclaimers out (2026-09-28)");
  assert.match(click, /\.filter\(Boolean\)\s*\.join\(" · "\)/, "an empty grade leaves no empty slot");
  assert.match(click, /\(lv\.dir \|\| d\.dir \|\| "LONG"\)/);
});

/* ═══════════════ #111 "confirmed" counts back from the SCAN's last bar ═══════════ */
suite("#111 the Rule A confirmation mark sits on a session the scan evaluated");

test("a live feed one session ahead does not move the confirmation", () => {
  const barAtDate = new Function(`return (${fnSrc("barAtDate")});`)();
  const mm = new Function("barAtDate", `${fnSrc("momentumMarkers")} return momentumMarkers;`)(barAtDate);
  const DAY = 86400, t0 = Date.UTC(2026, 9, 1) / 1000;
  const bars = Array.from({ length: 14 }, (_, i) => ({ time: t0 + i * DAY, close: 1 }));   // 1..14 Oct
  const iso = (t) => new Date(t * 1000).toISOString().slice(0, 10);
  // EOS on the committed scan: last bar 13 Oct, confirmed 0 bars ago, pivot 5 back.
  const row = { rule_a: true, rule_a_direction: "bear", rule_a_bars_ago: 0, rule_a_pivot_bars_ago: 5,
                rule_a_pivot_bar: "2026-10-08 00:00:00", last_bar: "2026-10-13 00:00:00" };
  const m = mm(row, bars);
  assert.deepEqual(m.map((x) => [x.text, iso(x.time)]), [["BEAR DIV", "2026-10-08"], ["confirmed", "2026-10-13"]],
    "was 'confirmed' on 14 Oct, a session the scan never saw");
  const noDate = Object.assign({}, row, { rule_a_pivot_bar: "" });
  assert.equal(iso(mm(noDate, bars)[0].time), "2026-10-08", "the pivot COUNT anchors on last_bar too");
  const old = Object.assign({}, row, { last_bar: undefined });
  assert.equal(iso(mm(old, bars)[1].time), "2026-10-14", "no last_bar: the chart's last bar, as before");
  const behind = mm(row, bars.slice(0, 12));                                        // chart ends 12 Oct
  assert.equal(iso(behind[1].time), "2026-10-12", "a chart BEHIND the scan snaps to its newest bar");
});

/* ═══════════════ #114 3D groups do not move when the window slides ═══════════ */
suite("#114 Momentum 3D candles are anchored, so a new day regroups nothing");

test("two loads one session apart build the SAME 3D candles", () => {
  const sg = new Function(`${constSrc("MOM_3D_ANCHOR")} ${fnSrc("sessionGroups")} return { sessionGroups, MOM_3D_ANCHOR };`)();
  const days = [];
  for (let t = Date.UTC(2001, 9, 15); t <= Date.UTC(2026, 9, 13); t += 86400000) {
    const d = new Date(t).getUTCDay();
    if (d && d !== 6) days.push({ time: t / 1000, open: t, high: t, low: t, close: t, volume: 1 });
  }
  const iso = (b) => new Date(b.time * 1000).toISOString().slice(0, 10);
  const a = sg.sessionGroups(days.slice(0, -1), 3, sg.MOM_3D_ANCHOR);   // the load on 12 Oct
  const b = sg.sessionGroups(days.slice(1), 3, sg.MOM_3D_ANCHOR);       // 13 Oct: start slid one session
  const recent = (g) => g.filter((x) => iso(x) >= "2025-01-01" && iso(x) <= "2026-10-01").map(iso);
  assert.deepEqual(recent(a), recent(b), "every shared 3D candle starts on the same session");
  const old = (w) => sg.sessionGroups(w, 3).slice(-3).map(iso);
  assert.notDeepEqual(old(days.slice(0, -1)), old(days.slice(1)), "the un-anchored count did regroup (the bug)");
  assert.ok(b.every((x) => x.volume <= 3), "still at most three sessions a candle");
  const young = days.filter((x) => iso(x) >= "2023-03-01");
  assert.deepEqual(sg.sessionGroups(young, 3, sg.MOM_3D_ANCHOR).map(iso), sg.sessionGroups(young, 3).map(iso),
    "a series that starts after the anchor counts from its own (fixed) first bar");
  assert.match(fnSrc("momentumFallback"), /sessionGroups\(daily, 3, MOM_3D_ANCHOR\)/);
});

/* ═══════════════ #112 REPLAY on a Momentum chart shows only the knowable ═══════════ */
suite("#112 Momentum replay clips the panes, tags, labels, box and ATH");

function momMarksHarness(tfs) {
  return new Function("tfs", "el", `const NARROW_CHART_PX = 560;
    ${constSrc("MOM_VIEW_MONTHS")} ${constSrc("MOM_REGIME_MULT")} ${constSrc("MOM_VIEW_MIN_BARS")}
    ${fnSrc("momentumViewStart")} ${fnSrc("momRsiMarks")} ${fnSrc("momPriceMarks")}
    return { momRsiMarks, momPriceMarks };`)(tfs, { clientWidth: 1200 });
}

test("a divergence appears only once its confirming pivot has closed", () => {
  const cs = Array.from({ length: 40 }, (_, i) => ({ time: 1000 + i, close: 1 }));
  const h = momMarksHarness({ "1D": { candles: cs, divs: [
    { bull: true, pivot: 10, confirm: 15 }, { bull: false, pivot: 30, confirm: 35 }] } });
  assert.equal(h.momRsiMarks("1D").length, 2, "outside replay: every divergence");
  assert.deepEqual(h.momRsiMarks("1D", 1033).map((m) => m.text), ["Bull"],
    "at bar 33 the Bear pivot (30) exists but is not CONFIRMED until bar 35");
  assert.deepEqual(h.momRsiMarks("1D", 1035).map((m) => m.text), ["Bull", "Bear"]);
});

test("cross labels stop at the cut; the Rule A pair waits for its confirmation", () => {
  const cs = Array.from({ length: 40 }, (_, i) => ({ time: 1000 + i, close: 1 }));
  const ruleA = [{ time: 1020, text: "BULL DIV" }, { time: 1025, text: "confirmed" }];
  const h = momMarksHarness({ "1D": { candles: cs, markers: ruleA,
    crosses: [{ i: 5, bull: true, score: 2 }, { i: 22, bull: false, score: 3 }, { i: 38, bull: true, score: 1 }] } });
  const at = (t) => h.momPriceMarks("1D", t).map((m) => m.time);
  assert.deepEqual(at(undefined), [1005, 1020, 1022, 1025, 1038], "no cut: everything");
  assert.deepEqual(at(1023), [1005, 1022], "Rule A not yet confirmed at 1023; the 1038 cross not yet printed");
  assert.deepEqual(at(1030), [1005, 1020, 1022, 1025]);
});

test("rApply re-cuts every Momentum series and recomputes the box and ATH at the scrub point", () => {
  const r = fnSrc("rApply");
  for (const s of ["macdHistS", "macdLineS", "macdSigS", "rsiSigS"]) {
    assert.match(r, new RegExp(`${s}\\.setData\\(pn \\? upTo\\(`), `${s} must be clipped in replay`);
  }
  assert.match(r, /rsiS\.setData\(pn \? upTo\(pn\.rsi\) : \[\]\)/);
  assert.match(r, /rsiS\.setMarkers\(momRsiMarks\(curTF, tCut\)\)/);
  assert.match(r, /candle\.setMarkers\(momPriceMarks\(curTF, tCut\)\)/);
  assert.match(r, /applyMomentumPlan\(curTF, idx\)/);
  const a = fnSrc("applyMomentumPlan");
  assert.match(a, /const pl = upto \? momentumPlan\(cs, tfNow\.mp\) : tfNow\.plan;/, "the box as of the cut");
  assert.match(a, /const ath = upto \? cs\.reduce\(/, "the high as of the cut");
  assert.match(fnSrc("momentumFallback"), /tf\.mp = mp;/, "the replay plan uses the scan's own params");
});

/* ═══════════════ #113 the phone sheet survives a rotation ═══════════════ */
suite("#113 the tools FAB follows the sheet, not the viewport width");

test("the sheet marks the body, and the FAB rule keys off that mark", () => {
  assert.match(fnSrc("initMobileSheet"), /document\.body\.classList\.add\("ct-has-sheet"\);/);
  const css = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /body\.ct-has-sheet:not\(\.is-replay\) #ct-fab \{ display: grid; place-items: center; \}/);
  const phone = css.slice(css.indexOf("@media (max-width: 560px) {", css.indexOf("#ct-sheet .draw-btn.is-active::after")));
  assert.ok(!/^\s*#ct-fab \{ display: grid/m.test(phone.slice(0, 400)),
    "a width-only FAB rule hid it in landscape (844x390) with every tool moved into the sheet");
  assert.match(css, /body\.is-replay #ct-fab \{ display: none; \}/, "replay still hides it");
});

/* ═══════════════ #117 the DIV-ADJ chip reads the daily response ═══════════ */
suite("#117 no second Yahoo pull for the dividend chip");

function divHarness(recentDiv, withKey = true) {
  const calls = [];
  const fetch = (url) => {
    calls.push(url);
    const j = { ok: true, bars: 2, candles: [{ time: 1790000000, open: 1, high: 1, low: 1, close: 1 }] };
    if (withKey) j.recent_div = recentDiv;
    return Promise.resolve({ ok: true, json: () => Promise.resolve(url.includes("1mo")
      ? { ok: true, candles: [], recent_div: { date: 1790000000, amount: 0.5 } } : j) });
  };
  const el = { textContent: "", title: "", hidden: true };
  const fns = ["sessionClock", "exchangeDay", "tickerSession", "toExchangeDates", "yahooBars", "yfTickerFor", "checkRecentDividend"];
  const api = new Function("fetch", "market", "$", `let DATA_META = null;
    ${["MOM_SESSION", "_sessFmt", "DAILY_UP_INTERVAL", "YF_TICKER"].map((n) => constSrc(n)).join("\n")}
    ${fns.map((n) => fnSrc(n)).join("\n")}
    return { yahooBars, checkRecentDividend, meta: () => DATA_META };`)(fetch, "asx", (sel) => (sel === "#ct-divadj" ? el : null));
  return { api, calls, el };
}
const tick = () => new Promise((r) => setTimeout(r, 0));

test("the 25y daily response's recent_div drives the chip -- one request, not two", async () => {
  const h = divHarness({ date: Date.parse("2026-10-04T23:00:00Z") / 1000, amount: 0.26 });
  await h.api.yahooBars("BHP.AX", "25y", "1d", true);
  h.api.checkRecentDividend({ symbol: "BHP", asset_type: null });
  await tick(); await tick();
  assert.deepEqual(h.calls, ["/api/price?symbol=BHP.AX&range=25y&interval=1d"], "the 1mo pull is gone");
  assert.equal(h.el.textContent, "Ⓓ DIV-ADJ 5 Oct", "still named on the exchange's calendar");
  assert.equal(h.el.hidden, false);
});

test("an explicit null means no recent dividend: no chip and no second request", async () => {
  const h = divHarness(null);
  await h.api.yahooBars("BHP.AX", "25y", "1d", true);
  h.api.checkRecentDividend({ symbol: "BHP", asset_type: null });
  await tick(); await tick();
  assert.equal(h.calls.length, 1);
  assert.equal(h.el.hidden, true);
});

test("a response that did not say (old payload), or another ticker's capture, still asks", async () => {
  let h = divHarness(null, false);
  await h.api.yahooBars("BHP.AX", "25y", "1d", true);
  h.api.checkRecentDividend({ symbol: "BHP", asset_type: null });
  await tick(); await tick();
  assert.deepEqual(h.calls.slice(1), ["/api/price?symbol=BHP.AX&range=1mo&interval=1d"]);
  h = divHarness(null);
  await h.api.yahooBars("RIO.AX", "25y", "1d", true);
  h.api.checkRecentDividend({ symbol: "BHP", asset_type: null });
  await tick(); await tick();
  assert.equal(h.calls.length, 2, "a capture of a different ticker is not this ticker's answer");
});

/* ═══════════════ #118 ENTRY's distance is measured from the live quote ═══════════ */
suite("#118 the ENTRY tag's '% vs live' follows the live quote");

test("vsLive measures from the live price, says 'scan' until one lands", () => {
  const at = CHART.indexOf("const vsLive = (price) =>");
  assert.ok(at > 0, "render() no longer defines vsLive");
  const src = CHART.slice(at, CHART.indexOf("};", at) + 2);
  const mk = (live, scan) => new Function("liveState", "d", `${src} return vsLive;`)({ price: live }, { price: scan });
  assert.equal(mk(null, 10)(11), " +10.00% vs scan", "before the first quote it is the scan price, and says so");
  assert.equal(mk(12.5, 10)(11), " -12.00% vs live", "after a quote, the quote the header shows");
  assert.equal(mk(11, 10)(11), "", "on the price: nothing to say");
  assert.equal(mk(null, null)(11), "");
});

test("every ENTRY line is re-titled on each tick, through onLiveTick", () => {
  assert.match(CODE, /onLiveTick\(\(\) => entryTags\.forEach\(\(t\) => \{\s*try \{ t\.handle\.applyOptions\(\{ title: t\.base \+ vsLive\(t\.price\) \}\);/);
  const lv = fnSrc("applyVivekLevels");
  assert.match(lv, /entryTags\.length = 0;/, "a TF switch drops the old line's tag");
  assert.match(lv, /if \(isEntry\) entryTags\.push\(\{ handle, price, base: t \}\);/);
  assert.ok(!/\(price - d\.price\) \/ d\.price/.test(CODE) && !/\(L\.price - d\.price\) \/ d\.price/.test(CODE),
    "no ENTRY distance is computed from the frozen scan price any more");
});

/* ═══ (coordinator, from WP5) the browser Binance series reads QUOTE volume ═══ */
test("binanceDirectBars takes k[7] (USD volume), as the proxy and the scan do", () => {
  const f = fnSrc("binanceDirectBars");
  assert.match(f, /volume: \+k\[7\] \|\| 0/);
  assert.ok(!/volume: \+k\[5\]/.test(f), "k[5] is the coin count, not dollars");
});

/* ═══════════════ #108 a journal link draws Claude's position AS TAKEN ═══════════ */
suite("#108 the held-position chart: the stop as taken, the trail named as a trail");

const held = (market) => new Function("market", `${fnSrc("bookRowFor")} ${fnSrc("heldPlanChart")}
  return { bookRowFor, heldPlanChart };`)(market);
// The live book's EVT and INTR rows (2026-10-14), as journal.js links them.
const EVT = { symbol: "EVT", market: "asx", direction: "long", entry: 13.67000008, stop: 13.67000008,
  risk: 1.3630476, tp1: 14.54730805, tp2: 15.88599822, tp3: 17.16973447, grade: "A+",
  exits: [{ reason: "tp1", price: 14.54730805, pct: 0.25 }] };
const INTR = { symbol: "INTR", market: "nasdaq", direction: "long", entry: 5.45499992, stop: 6.59550714,
  risk: 1.00154523, tp1: 6.59550714, tp2: 7.62179885, tp3: 10.09225067,
  exits: [{ reason: "tp1" }, { reason: "tp2" }] };
const linkPlan = (r) => ({ entry: r.entry, stop: r.stop, tp1: r.tp1, tp2: r.tp2, tp3: r.tp3,
  dir: r.direction === "short" ? "SHORT" : "LONG" });

test("EVT (stop trailed to entry): SL as taken = entry - 1R, a real R:R, TRAIL SL at entry", () => {
  const H = held("asx");
  const row = H.bookRowFor({ open: [EVT], closed: [] }, "evt", linkPlan(EVT));
  assert.equal(row, EVT, "found by symbol, market, direction and entry");
  const d = H.heldPlanChart("EVT", linkPlan(EVT), row);
  assert.ok(Math.abs(d.stop - (13.67000008 - 1.3630476)) < 1e-9, "the stop the trade was TAKEN with");
  assert.equal(d.trail_stop, 13.67000008);
  assert.ok(d.rr > 1.5, `R:R off the as-taken stop, not 0.00 (got ${d.rr})`);
  const titles = d.level_lines.map((l) => l.title);
  assert.deepEqual(titles, ["SL (as taken)", "TRAIL SL", "ENTRY", "TP1 ✓", "TP2", "TP3"]);
  assert.match(d.analysis, /^Claude's position \(bot book\)/);
  assert.ok(!/your position/i.test(d.analysis), "the book is Claude's, not the reader's");
});

test("INTR (a long whose stop is ABOVE entry): the trail is a trail, the R ladder is the fill's", () => {
  const H = held("nasdaq");
  const d = H.heldPlanChart("INTR", linkPlan(INTR), H.bookRowFor({ open: [INTR] }, "INTR", linkPlan(INTR)));
  assert.ok(d.stop < d.entry, "a long's SL (as taken) sits below its entry");
  assert.ok(d.trail_stop > d.entry, "the trailed stop is drawn separately");
  assert.deepEqual(d.level_lines.map((l) => l.title).slice(3), ["TP1 ✓", "TP2 ✓", "TP3"]);
});

test("no book row (another market, another fill): today's behaviour, said honestly", () => {
  const H = held("nasdaq");
  assert.equal(H.bookRowFor({ open: [EVT] }, "EVT", linkPlan(EVT)), null, "EVT is an ASX row");
  assert.equal(held("asx").bookRowFor({ open: [EVT] }, "EVT", Object.assign(linkPlan(EVT), { entry: 13.5 })), null);
  assert.equal(held("asx").bookRowFor({ open: [EVT] }, "EVT", Object.assign(linkPlan(EVT), { dir: "SHORT" })), null);
  const d = H.heldPlanChart("EVT", linkPlan(EVT), null);
  assert.equal(d.stop, EVT.stop);
  assert.equal(d.trail_stop, null);
  assert.equal(d.level_lines[0].title, "STOP");
  assert.match(d.analysis, /may already have been trailed/);
});

test("the generic footer prints only the fields a chart has; the banner names a trail", () => {
  const f = fnSrc("footer");
  assert.match(f, /d\.score_max \? metric\("Score"/, "no 'Score 0/0' on a held or PhaseMap chart");
  assert.match(f, /d\.risk_pct != null \? metric\("Risk"/, "no 'Risk —'");
  assert.match(f, /metric\("Trail SL", d\.trail_stop != null/);
  assert.match(fnSrc("wireBotPosBanner"), /trail SL \$\{fp\(pos\.stop\)\} \(\$\{fp\(taken\)\} as taken\)/);
  assert.match(CODE, /note\.textContent = "Claude's position";/);
  assert.match(fnSrc("heldPlanFallback"), /fetchJsonOnce\("data\/vivek_bot_book\.json"\)/, "shares the banner's request");
});

/* ═══════════════ #115 the chart refuses a stranger's series ═══════════════ */
suite("#115 a crypto chart draws only an identity-checked series");

test("CRYPTO_IDENTITY_TOL mirrors scanner/config.py, and the band is identity_ok's", () => {
  const cfg = fs.readFileSync(path.join(ROOT, "scanner", "config.py"), "utf8");
  const py = +(/^CRYPTO_IDENTITY_TOL = ([\d.]+)\s*$/m.exec(cfg) || [])[1];
  const js = +(/const CRYPTO_IDENTITY_TOL = ([\d.]+);/.exec(CHART) || [])[1];
  assert.ok(py > 0, "config.py no longer declares CRYPTO_IDENTITY_TOL");
  assert.equal(js, py, "chart.js and scanner/config.py must agree on the identity band");
  const ex = fs.readFileSync(path.join(ROOT, "scanner", "exchange_data.py"), "utf8");
  assert.match(ex, /return 1\.0 \/ \(1\.0 \+ tol\) <= ratio <= 1\.0 \+ tol/, "the band the chart mirrors moved in Python");
  const ok = new Function(`${constSrc("CRYPTO_IDENTITY_TOL")} ${fnSrc("cryptoIdentityOk")} return cryptoIdentityOk;`)();
  assert.equal(ok(0.331, 0.331), true);
  assert.equal(ok(0.331 * 1.4, 0.331), true, "1.40x is inside");
  assert.equal(ok(0.331 / 1.4, 0.331), true, "1/1.40x is inside");
  assert.equal(ok(0.331 * 1.41, 0.331), false);
  assert.equal(ok(0.00026, 0.331), false, "Yahoo's JUP-USD against Binance's JUP");
  assert.equal(ok(0.00026, null), true, "no reference price: no check (as before)");
  assert.equal(ok(0, 0.331), false);
});

function venueHarness(handler) {
  const body = CHART.slice(CHART.indexOf("const BINANCE_DIRECT_HOSTS"), CHART.indexOf("// ── PhaseMap-only chart"));
  const calls = [];
  const fetch = (url) => { calls.push(url); return Promise.resolve(handler(url)); };
  const api = new Function("fetch", `let VIVEK_CRYPTO_SRC = "binance"; let DATA_META = null;
    ${body}
    return { vivekCryptoBars, setRef: (v) => { VIVEK_CRYPTO_REF = v; }, meta: () => DATA_META };`)(fetch);
  return { api, calls };
}
const notBinance = { ok: false, status: 451, json: () => Promise.resolve({}) };
const proxyCloses = (close) => ({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, bars: 7,
  candles: Array.from({ length: 7 }, (_, i) => ({ time: 1790000000 + i * 86400, open: close, high: close, low: close, close })) }) });

test("browser cannot reach Binance + the proxy answers a stranger -> refused, not drawn", async () => {
  const h = venueHarness((u) => (u.startsWith("/api/price") ? proxyCloses(0.00026) : notBinance));
  h.api.setRef(0.331);
  await assert.rejects(h.api.vivekCryptoBars("JUP", "5y", "1d", true), (e) =>
    e.venueRefused === true && e.got === 0.00026 && e.ref === 0.331 && e.venue === "binance");
  assert.equal(h.api.meta(), null, "a refused series records no honesty metadata either");
});

test("the proxy's answer IS the coin -> drawn, exactly as before", async () => {
  const h = venueHarness((u) => (u.startsWith("/api/price") ? proxyCloses(0.35) : notBinance));
  h.api.setRef(0.331);
  assert.equal((await h.api.vivekCryptoBars("JUP", "5y", "1d", true)).length, 7);
  const n = venueHarness((u) => (u.startsWith("/api/price") ? proxyCloses(0.00026) : notBinance));
  assert.equal((await n.api.vivekCryptoBars("JUP", "5y", "1d")).length, 7, "no row price: unchecked, as before");
});

test("the refusal reaches the reader as its own message; the quote is checked too", () => {
  const msg = new Function("fmt", `${fnSrc("chartFailMsg")} return chartFailMsg;`)((v) => String(v));
  const t = msg({ venueRefused: true, got: 0.00026, ref: 0.331, venue: "binance" }, "jup");
  assert.match(t, /^Price source unavailable for JUP\./);
  assert.match(t, /could not reach Binance/);
  assert.match(t, /\(last 0\.00026\) is a different instrument from the one the scan priced \(0\.331\)/);
  assert.match(msg(new Error("thin"), "x"), /^No chart data for X yet/);
  for (const fb of ["vivekFallback", "pmOnlyFallback"]) {
    assert.match(fnSrc(fb), /VIVEK_CRYPTO_REF = isCryptoMarket\(assetType\) && \+m\.price > 0 \? \+m\.price : null;/, fb);
    assert.match(fnSrc(fb), /\.catch\(\(e\) => fail\(chartFailMsg\(e, SYM\)\)\)/, fb);
  }
  assert.match(fnSrc("startStockLive"), /if \(isCryptoQuote && !cryptoIdentityOk\(px, VIVEK_CRYPTO_REF\)\) return;/);
  assert.match(fnSrc("pmOnlyFallback"), /cryptoIdentityOk\(\+bars\[bars\.length - 1\]\.close, VIVEK_CRYPTO_REF\)/,
    "PhaseMap's committed crypto candles are Yahoo's too");
});

/* ═══════════════ #105 ASX intraday bars on the exchange's calendar ═══════════ */
suite("#105 intraday stock bars are tinted, banded and labelled on the exchange's clock");

function tzHarness(market) {
  const names = ["sessionClock", "bucketBars", "shadeRows", "barDateStr", "barTimeStr", "intradayFormatters"];
  return new Function("market", `${constSrc("MOM_SESSION")} ${constSrc("_sessFmt")} ${constSrc("INTRADAY_TF")}
    ${names.map((n) => fnSrc(n)).join("\n")} return { ${names.join(", ")}, MOM_SESSION };`)(market);
}
// ASX hourly bars as Yahoo stamps them: 10:00..15:00 Sydney, AEDT (UTC+11)
// from Sun 4 Oct 2026. Mon 12 Oct's 10:00 is 2026-10-11T23:00Z.
const asxHours = (days) => days.flatMap((d) => [10, 11, 12, 13, 14, 15].map((h) =>
  ({ time: Date.parse(`${d}T00:00:00Z`) / 1000 + (h - 11) * 3600,     // local h:00 = (h-11):00Z
     open: 1, high: 1, low: 1, close: 1, volume: 1 })));

test("an AEDT Monday's opening 4H bar is a weekday, and a session is ONE band", () => {
  const H = tzHarness("asx"), tz = H.MOM_SESSION.asx.tz;
  const hours = asxHours(["2026-10-09", "2026-10-12", "2026-10-13"]);
  assert.equal(H.sessionClock(hours[6].time, tz).day, "2026-10-12", "fixture: hour 6 is Monday's 10:00");
  const h4 = H.bucketBars(hours, 4 * 3600);
  const byDay = (rows) => {
    const m = new Map(rows.map((r) => [r.time, r.color]));
    const out = {};
    for (const b of h4) (out[H.sessionClock(b.time, tz).day] = out[H.sessionClock(b.time, tz).day] || []).push(m.get(b.time) || "-");
    return out;
  };
  const fixed = byDay(H.shadeRows(h4, "4H", tz));
  for (const [day, cols] of Object.entries(fixed)) {
    assert.ok(!cols.some((c) => /0\.10\)/.test(c)), `${day}: a trading session tinted as weekend`);
    assert.equal(new Set(cols).size, 1, `${day}: one session, one band (got ${cols.join(", ")})`);
  }
  const utc = byDay(H.shadeRows(h4, "4H"));
  assert.ok(utc["2026-10-12"].some((c) => /0\.10\)/.test(c)), "the UTC rule tinted Monday's open as Sunday (the bug)");
  assert.deepEqual(H.shadeRows(h4, "1D", tz), H.shadeRows(h4, "1D"), "daily shading is untouched");
});

test("labels, axis and crosshair name the session's own day and time", () => {
  const H = tzHarness("asx");
  const mon10 = Date.parse("2026-10-11T23:00:00Z") / 1000;            // Mon 12 Oct 10:00 Sydney
  const opt = { day: "numeric", month: "short", timeZone: "Australia/Sydney" };
  assert.equal(H.barDateStr(mon10, "4H", { day: "numeric", month: "short" }),
    new Date(mon10 * 1000).toLocaleDateString(undefined, opt));
  assert.match(H.barTimeStr(mon10), /^10[:.]00/);
  let tf = "4H";
  const F = H.intradayFormatters(() => tf);
  assert.equal(F.timeFormatter(mon10), "12 Oct '26 10:00", "the crosshair read Sun 11 Oct (UTC)");
  assert.equal(F.tickMarkFormatter(mon10, 2), "12", "a day tick names the Sydney day");
  assert.equal(F.tickMarkFormatter(mon10, 3), "10:00");
  assert.equal(F.tickMarkFormatter(Date.parse("2026-09-14T00:00:00Z") / 1000, 1), "Sep", "LWC's month names");
  assert.equal(F.tickMarkFormatter(mon10, 0), "2026");
  tf = "1D";
  const d = Date.parse("2026-10-12T00:00:00Z") / 1000;                 // daily bars sit at 00:00Z
  assert.equal(F.tickMarkFormatter(d, 2), null, "daily keeps Lightweight Charts' own ticks");
  assert.equal(F.timeFormatter(d), "12 Oct '26", "and its crosshair the bar's exchange date");
  assert.equal(tzHarness("crypto").intradayFormatters(() => "4H"), null, "crypto is left exactly as it was");
});

test("render() installs the formatters on the price chart and the panes, and shades with the zone", () => {
  assert.match(CODE, /const tzFmt = intradayFormatters\(\(\) => curTF\);/);
  assert.match(CODE, /chart\.applyOptions\(\{ localization: \{ timeFormatter: tzFmt\.timeFormatter \},\s*timeScale: \{ tickMarkFormatter: tzFmt\.tickMarkFormatter \} \}\);/);
  assert.match(CODE, /if \(tzFmt\) subCharts\.forEach\(/);
  assert.match(CODE, /shadeRows\(\(tfs\[key\] \|\| \{\}\)\.candles, key, intradayTz\)/);
  assert.match(fnSrc("rApply"), /shadeRows\(c\.slice\(0, idx\), curTF, intradayTz\)/, "replay shades the same way");
});

/* ═══════════════ #106 a 4H marker lands on ITS 4H bar ═══════════════ */
suite("#106 intraday markers match the exact bar, not the first bar of the day");

test("a marker with ts lands on that bar; a date-only one keeps the old snap", () => {
  const A = new Function(`${fnSrc("barAtDate")} ${fnSrc("barAtTime")} ${fnSrc("adaptMarkers")} return adaptMarkers;`)();
  // Three 4H buckets of one AEDT ASX session (Mon 12 Oct): 20:00Z (Sun UTC), 00:00Z, 04:00Z.
  const t = (iso) => Date.parse(iso) / 1000;
  const bars = ["2026-10-11T20:00:00Z", "2026-10-12T00:00:00Z", "2026-10-12T04:00:00Z", "2026-10-12T20:00:00Z"]
    .map((iso) => ({ time: t(iso) }));
  const m = A([{ date: "2026-10-12", ts: t("2026-10-12T04:00:00Z"), kind: "trigger", label: "break" },
               { date: "2026-10-12", ts: t("2026-10-12T00:00:00Z"), kind: "reaction" }], bars, "long");
  assert.deepEqual(m.map((x) => [x.text, x.time]),
    [["200 SMA", t("2026-10-12T00:00:00Z")], ["break", t("2026-10-12T04:00:00Z")]],
    "each mark on its own 4H bar (both used to land on 00:00Z, the day's first UTC bar)");
  const old = A([{ date: "2026-10-12", kind: "reaction" }], bars, "long");
  assert.equal(old[0].time, t("2026-10-12T00:00:00Z"), "an old payload (date only) behaves as before");
  const between = A([{ date: "2026-10-12", ts: t("2026-10-12T02:00:00Z"), kind: "reaction" }], bars, "long");
  assert.equal(between[0].time, t("2026-10-12T00:00:00Z"), "a ts inside a bar snaps to the bar that holds it");
});

/* ═══════════════ #96 the indicator maths is its own file ═══════════════ */
suite("#96 chart-indicators.js: pure maths, loaded before chart.js");

const IND = fs.readFileSync(path.join(ROOT, "public", "js", "chart-indicators.js"), "utf8");
test("chart.html loads the indicator file first, and chart.js takes its names from it", () => {
  const html = fs.readFileSync(path.join(ROOT, "public", "chart.html"), "utf8");
  const ind = html.search(/<script src="js\/chart-indicators\.js\?v=\d+"><\/script>/);
  assert.ok(ind > 0 && ind < html.indexOf('src="js/chart.js?v='), "indicators must load before chart.js");
  assert.match(CODE, /const \{[\s\S]{0,300}\} = window\.ChartIndicators;/);
  for (const name of ["computeScalp", "emaPine", "momentumPlan", "momentumPanes", "TV_PLAN"]) {
    assert.ok(!new RegExp(`(function|const)\\s+${name}\\b`).test(CODE), `${name} is defined in chart.js again (duplicate)`);
    assert.ok(new RegExp(`(function|const)\\s+${name}\\b`).test(IND), `${name} must live in chart-indicators.js`);
  }
});

test("the indicator file is pure: it runs with no DOM and no network", () => {
  const code = IND.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/[^\n]*/g, "$1");
  assert.ok(!/\bdocument\b|\bfetch\(|localStorage|\$\(/.test(code), "no DOM, network or storage in the maths file");
  const win = {};
  new Function("window", IND)(win);
  const I = win.ChartIndicators;
  assert.ok(Object.isFrozen(I), "exported as a frozen table");
  const bars = Array.from({ length: 300 }, (_, i) => {
    const c = 10 + Math.sin(i / 9) * 2 + i * 0.01;
    return { time: 1700000000 + i * 86400, open: c, high: c * 1.01, low: c * 0.99, close: c, volume: 1000 };
  });
  assert.equal(I.momentumPanes(bars).rsi.length, bars.length, "one pane point per bar (2026-10-13 rule)");
  assert.equal(I.computeScalp(bars, 120).lineData.length, 7);
  assert.ok(Array.isArray(I.momentumCrosses(bars, null)));
});

/* ═══════════════ UI100 #79-#88 (2026-10-20): the chart page, calmer ═══════════ */
suite("UI100 #79-#88 the chart page from a phone and a PC");

const HTML = fs.readFileSync(path.join(ROOT, "public", "chart.html"), "utf8");
const CSS_CODE = CSS.replace(/\/\*[\s\S]*?\*\//g, "");

test("#79 the header is one line of identity, the rest behind ⋯ (display:contents on a PC)", () => {
  const line = HTML.slice(HTML.indexOf('<div class="ct-line">'), HTML.indexOf('<div class="ct-extra"'));
  const extra = HTML.slice(HTML.indexOf('<div class="ct-extra"'), HTML.indexOf("</header>"));
  for (const id of ["ct-nav", "ct-sym", "ct-sector", "ct-price", "ct-grade", "ct-dir", "ct-more"]) {
    assert.ok(line.includes(`id="${id}"`), `${id} belongs on the one line`);
  }
  assert.ok(line.includes('class="back-link"'), "the back link is on the line");
  for (const id of ["ct-market", "ct-delayed", "ct-hiconv", "ct-fundwarn", "ct-datawarn", "ct-divadj"]) {
    assert.ok(extra.includes(`id="${id}"`), `${id} goes behind the ⋯ tap`);
  }
  assert.match(CSS_CODE, /\.ct-line, \.ct-extra \{ display: contents; \}/, "a PC still reads one strip");
  const phone = CSS_CODE.slice(CSS_CODE.indexOf("@media (max-width: 680px) {"));
  assert.match(phone, /\.ct-extra \{ display: none;/);
  assert.match(phone, /\.chart-top\.is-open \.ct-extra \{ display: flex; \}/);
  const more = fnSrc("initHeaderMore");
  assert.match(more, /aria-expanded/);
  assert.match(more, /\.ct-fundwarn/, "a hidden warning chip lights the ⋯ dot");
  assert.match(fnSrc("boot"), /initHeaderMore\(\);/);
  assert.match(fnSrc("header"), /class="ct-dir-g" aria-hidden="true">\$\{isShort \? "▼" : "▲"\}/);
});

test("the header says the sector's word for this market and ticker, never the exchange's own group", async () => {
  // owner, 1 Jan 2027: "We need each ticker to state which SECTOR it belongs to"
  const el = { textContent: "", title: "", hidden: true };
  let words = null;                                    // the published file: not in yet
  const asked = [];
  const api = { of: (...a) => { asked.push(a); return words && a[0] !== "crypto" ? words[String(a[1]).toUpperCase()] || null : null; },
                load: async () => { words = { BHM: { word: "ZINC", title: "Zinc, also silver and lead" } }; } };
  const paint = (market, slot) => new Function("$", "market", "window", `${fnSrc("paintSector")} return paintSector;`)(
    (sel) => (sel === "#ct-sector" ? slot : null), market, { VivekSector: api });
  paint("asx", el)({ symbol: "BHM", sector: "Materials" });
  assert.deepEqual([el.hidden, el.textContent], [true, ""], "the file is not in: no word, and not \"Materials\"");
  await new Promise((r) => setImmediate(r));
  assert.deepEqual([el.hidden, el.textContent, el.title], [false, "ZINC", "Zinc, also silver and lead"], "filled when it lands");
  assert.deepEqual(asked[0], ["asx", "BHM"], "by market and ticker alone");
  paint("asx", el)({ symbol: "ZZZ", sector: "" });
  assert.deepEqual([el.hidden, el.textContent], [true, ""], "no word: the last name's does not stay");
  paint("crypto", el)({ symbol: "TRX", sector: "Crypto" });
  assert.equal(el.hidden, true, "PhaseMap files a coin under \"Crypto\": a coin shows no word");
  paint("nasdaq", el)({ symbol: "AMD", sector: "Technology" });
  assert.deepEqual(asked.slice(-2), [["crypto", "TRX"], ["nasdaq", "AMD"]], "the page's own market: 48 codes are on both exchanges");
  paint("asx", null)({ symbol: "BHM", sector: "" });   // fail() and the picker replace the page: no slot, no throw
  await new Promise((r) => setImmediate(r));
  // A return visit paints the copy kept on the device. A word corrected since is put right when the file lands, on the
  // chart as on every other page; and a phone, with no hover, reads the rest behind the three dots.
  let kept = { word: "IRON ORE", title: "" };
  const also = { hidden: true, textContent: "" }, had = { hidden: true, textContent: "", title: "" };
  const again = new Function("$", "market", "window", `${fnSrc("paintSector")} return paintSector;`)((sel) => ({ "#ct-sector": had, "#ct-also": also }[sel] || null), "asx",
    { VivekSector: { of: () => kept, load: async () => { kept = { word: "COPPER", title: "Copper, also iron ore" }; return true; } } });
  again({ symbol: "BHP" });
  assert.deepEqual([had.textContent, also.hidden], ["IRON ORE", true]);
  await new Promise((r) => setImmediate(r));
  assert.deepEqual([had.textContent, also.hidden, also.textContent], ["COPPER", false, "Copper, also iron ore"]);
  assert.match(fnSrc("header"), /paintSector\(d\);/);
  assert.ok(!/d\.sector/.test(fnSrc("header")), "the header prints the exchange's group again");
  assert.match(fnSrc("isFundReit"), /sector: d\.sector/, "the FUND / REIT chip still reads the raw group");
});

test("#80 one setup line: the MTF read and Claude's position, no boxed banners", () => {
  assert.ok(!/bot-pos-banner|bpb-|tfs-strip|tfs-chip/.test(CODE + CSS_CODE), "the boxed banners are gone");
  assert.match(fnSrc("wireBotPosBanner"), /setLinePart\("csl-pos", isLong \? "long" : "short",/);
  const parts = [];
  const btn = () => ({ cls: [], title: "", html: "",
    classList: { add(c) { this._o.cls.push(c); } }, insertAdjacentHTML(_, h) { this.html += h; } });
  const btns = {};
  ["1D", "3D", "1W"].forEach((k) => { const b = btn(); b.classList._o = b; btns[k] = b; });
  const toggle = { querySelector: (sel) => btns[(/data-tf="([^"]+)"/.exec(sel) || [])[1]] || null };
  const run = new Function("setLinePart", "onRenderTeardown",
    `${constSrc("TF_LABEL")} ${constSrc("esc")} ${constSrc("TFS_MIN_RR")} ${constSrc("TFS_NEAR_PCT")}
     ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
     ${fnSrc("renderTFSetups")} return renderTFSetups;`)((...a) => parts.push(a), () => {});
  const tf = (armed, trig, rr, close, level) => ({ levels: { armed, entry_trigger: trig, rr, level },
    candles: [{ close }] });
  run({ "1D": tf(false, null, 0, 1.745, 1.756), "3D": tf(true, "retest", 3, 1.745, 1.667),
        "1W": tf(true, "reclaim", 3, 1.745, 1.724) }, toggle);
  const mtf = parts.find((p) => p[0] === "csl-mtf");
  assert.equal(mtf[1], "s-strong");
  assert.match(mtf[2], /<span class="csl-full">⚡ Multi-timeframe setup · armed on 3D \+ W<\/span>/);
  assert.match(mtf[2], /<span class="csl-short"[^>]*>⚡ 3D \+ W armed<\/span>/, "the phone's short form");
  assert.deepEqual(btns["1W"].cls, ["s-armed"]);
  // The trigger word is its own span, which a phone hides (UI100 review below).
  assert.equal(btns["1W"].html, '<span class="tf-sub"><span class="tf-trig">rec </span>3.0R</span>',
    "the chip's state rides on its button");
  assert.equal(btns["1D"].html, '<span class="tf-sub">0.6%</span>');
  assert.match(btns["3D"].title, /3D 200-SMA plan · ARMED · retest · R:R 3\.00 · /, "the whole read is on the title");
});

test("an R:R just under the 1.5 minimum never prints as 1.5 (2026-12)", () => {
  // ASX AAC at 1.49 read "armed · R:R 1.5" in the weak colour.
  const btn = { cls: [], title: "", html: "", classList: { add: (c) => btn.cls.push(c) },
    insertAdjacentHTML: (_, h) => { btn.html += h; } };
  const parts = [];
  new Function("setLinePart", "onRenderTeardown",
    `${constSrc("TF_LABEL")} ${constSrc("esc")} ${constSrc("TFS_MIN_RR")} ${constSrc("TFS_NEAR_PCT")}
     ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
     ${fnSrc("renderTFSetups")} return renderTFSetups;`)((...a) => parts.push(a), () => {})(
    { "1D": { levels: { armed: true, entry_trigger: "retest", rr: 1.49, level: 1.9 }, candles: [{ close: 2 }] } },
    { querySelector: () => btn });
  const line = parts.find((p) => p[0] === "csl-mtf");
  assert.equal(line[1], "s-weak");
  assert.match(line[2], /Armed on D · retest · R:R 1\.49</);
  assert.match(line[2], /D armed · R:R 1\.49</, "the phone's short form");
  assert.match(btn.html, /1\.4R<\/span>$/, "one decimal on the button, rounded down");
  assert.match(btn.title, /R:R 1\.49 · /);
  assert.match(CODE, /R:R \$\{\(\+lv\.rr \|\| 0\)\.toFixed\(2\)\}/, "the copied plan carries both decimals");
});

test("the footer states the stop rule once, as the engine runs it (2026-12)", () => {
  // The stop goes to TP1 at TP2 (vivek_run manages every row that way). The
  // footer said "below new support", after the scan's own sentence had
  // already stated the rule.
  const els = {};
  const $ = (sel) => els[sel] || (els[sel] = { classList: { add() {} } });
  // + vivekWriteup: the paragraph's own function since 2026-12-22 (it is
  // built from the plan on screen; test/chart_position.test.js).
  const footer = new Function("$", "fmt", "smaTfCode",
    `${constSrc("VK_TF_NAME")} ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
     ${fnSrc("vivekWriteup")} ${fnSrc("renderVivekFooter")} return renderVivekFooter;`)($, String, () => "D");
  footer({ grade: "A+", score: 8, score_max: 8, analysis: "BHP: move SL to break-even at TP1, then to TP1 at TP2." },
    { level: 1, entry: 1, stop: 0.9, tp1: 1.1, tp2: 1.2, tp3: 1.3, rr: 2, armed: true, entry_trigger: "reclaim" }, "1D");
  const txt = els["#cf-analysis"].textContent;
  assert.equal(txt.match(/break-even/g).length, 1, txt);
  assert.ok(!/support/.test(txt), txt);
  assert.match(fnSrc("vivekFallback"), /Move SL to break-even at TP1, then to TP1 at TP2\./,
    "a row that carries no sentence still gets the rule");
});

test("#82 phones: PhaseMap zones keep their shading but lose their axis tags; held lines go bare", () => {
  assert.match(CODE, /const pmNarrow = el\.clientWidth > 0 && el\.clientWidth < NARROW_CHART_PX;/);
  assert.match(CODE, /lineStyle: LC\.LineStyle\.Dotted, axisLabelVisible: !pmNarrow,/);
  assert.match(CODE, /const bareLines = el\.clientWidth > 0 && el\.clientWidth < NARROW_CHART_PX;/);
  assert.match(CODE, /const isEntry = !bareLines && !!\(ep && L\.price === ep && L\.title === "ENTRY"\);/);
});

test("#83 the line values sit on ONE line, the shared SMA word once, no currency sign", () => {
  const host = { innerHTML: "", querySelectorAll: () => [] };
  const legend = new Function("$", "d", "hiddenSmas", "toggleSma",
    `${constSrc("esc")} ${fnSrc("fmt")} ${fnSrc("legend")} return legend;`)(
    () => host, { _vivek: false, currency_symbol: "A$" }, new Set(), () => {});
  const ln = (name, v) => ({ name, color: "#fff", data: [{ value: v }] });
  legend({ lines: [ln("SMA 10", 1.611), ln("SMA 20", 1.622), ln("SMA 200", 1.754)] });
  const lines = host.innerHTML.match(/<span class="cl-lines">/g) || [];
  assert.equal(lines.length, 1, "one row holds every line");
  assert.match(host.innerHTML, /<span class="cl-lead">SMA<\/span>/);
  assert.match(host.innerHTML, /title="Tap to hide the SMA 200 line">200<\/button>1\.754/);
  assert.ok(!host.innerHTML.includes("A$"), "the axis shows no currency, nor does the legend");
  legend({ lines: [ln("SMA 10", 1), ln("SuperTrend", 2)] });
  assert.ok(!/cl-lead/.test(host.innerHTML) && />SuperTrend<\/button>/.test(host.innerHTML), "mixed lines keep full names");
  assert.match(CSS_CODE, /\.chart-legend \.cl-lines \{ flex-wrap: wrap;/);
});

test("#84 the ✏ tools button docks in the timeframe row, never fixed over the text", () => {
  const rule = /#ct-fab \{([^}]*)\}/.exec(CSS_CODE);
  assert.ok(rule && !/position:\s*fixed/.test(rule[1]), "#ct-fab is not position:fixed");
  assert.match(fnSrc("initMobileSheet"), /window\.__ctSheet = \{ close: \(\) => setOpen\(false\), analyzeRow: anRow, fab \};/);
  assert.match(CODE, /initCompare\(\);[\s\S]{0,80}const fab = window\.__ctSheet && window\.__ctSheet\.fab;\s*if \(fab && toggle\) toggle\.appendChild\(fab\);/,
    "re-docked after every render rebuilds the row");
});

test("#85 the PhaseMap narration's disclaimer is cut at display, in both places it shows", () => {
  const nd = new Function(`${fnSrc("noDisclaimer")} return noDisclaimer;`)();
  assert.equal(nd("No displacement, no setup. Analysis only — not financial advice."), "No displacement, no setup.");
  assert.equal(nd("Text. Analysis only - not financial advice"), "Text.");
  assert.equal(nd("Analysis only — the rest stays."), "Analysis only — the rest stays.", "only the trailing sentence");
  assert.equal(nd(null), "");
  assert.match(CODE, /\$\{esc\(noDisclaimer\(pmRec\.narration\)\)\}/, "the chart's PhaseMap box");
  assert.match(fnSrc("pmOnlyFallback"), /analysis: \(rec && noDisclaimer\(rec\.narration\)\) \|\|/, "a PhaseMap-only chart's analysis");
});

test("#86-#88 rule chips in the plan block, a compact action row, a 3-column phone grid", () => {
  const foot = HTML.slice(HTML.indexOf('<footer class="chart-foot">'));
  assert.ok(foot.includes('id="ct-chips"') && !HTML.slice(0, HTML.indexOf("</header>")).includes("ct-chips"),
    "the rule chips left the header");
  assert.match(CSS_CODE, /\.cf-actions \.tv-btn \{ padding: 6px 11px; font-size: 12px; \}/);
  const phone = CSS_CODE.slice(CSS_CODE.indexOf("@media (max-width: 560px) {"));
  assert.match(phone, /\.cf-metrics\.cf-metrics-vk \{ display: grid; grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/);
});

/* ═══════ UI100 review (2026-10-20): three defects de2982e left on the chart ═══════ */
suite("UI100 review: one-line phone timeframe row, a VIVEK-only grid, borrowed plans unlit");

// The `@media (max-width: 560px)` block that holds the phone timeframe bar,
// comments stripped, cut at its own closing brace.
const phoneBlock = (() => {
  const at = CSS_CODE.indexOf("@media (max-width: 560px) {\n  /* The header scrolls away");
  const from = at >= 0 ? at : CSS_CODE.search(/@media \(max-width: 560px\) \{\s*\.chart-top \{ position: relative; \}/);
  assert.ok(from >= 0, "the phone block that lays out the timeframe bar is gone");
  let depth = 0;
  for (let i = CSS_CODE.indexOf("{", from); i < CSS_CODE.length; i++) {
    if (CSS_CODE[i] === "{") depth++;
    else if (CSS_CODE[i] === "}" && --depth === 0) return CSS_CODE.slice(from, i + 1);
  }
  throw new Error("unclosed phone block");
})();

test("#1 the phone timeframe row is ONE line: nowrap, shrinkable buttons, the ✏ never shrinks", () => {
  assert.match(phoneBlock, /\.tf-toggle \{ flex-wrap: nowrap;/, "4H + D + 3D + W + ✏ never wrap at 360px");
  const btn = /\.tf-toggle \.tf-btn\[data-tf\] \{([^}]*)\}/.exec(phoneBlock);
  assert.ok(btn, "the timeframe buttons have a phone rule");
  // A length, not `auto` (the content size): the button shrinks past its
  // sub-label to a 44px tap target, and no further.
  assert.match(btn[1], /flex: 0 1 auto; min-width: 44px;/, "a button may shrink below its content, to 44px");
  assert.match(btn[1], /display: inline-flex;/, "so the sub-label is the part that clips, not the name");
  assert.match(phoneBlock, /\.tf-toggle \.tf-sub \{ min-width: 0; overflow: hidden; white-space: nowrap;/);
  assert.match(phoneBlock, /\.tf-toggle \.tf-trig \{ display: none; \}/, "the phone's sub-label is the R alone");
  const fab = /#ct-fab \{([^}]*)\}/.exec(CSS_CODE);
  assert.ok(fab && /flex: none;/.test(fab[1]), "the pencil keeps its size, so it can never wrap alone");
  // An overlay's VS chip may take a second line, but only AFTER the pencil.
  assert.match(phoneBlock, /\.tf-toggle:has\(> \.rs-chip:not\(\[hidden\]\)\) \{ flex-wrap: wrap; \}/);
  assert.match(phoneBlock, /\.tf-toggle \.rs-chip \{ order: 1; \}/, "the chip, never the pencil, starts line 2");
});

test("#2 the 3-column phone grid is the VIVEK footer's alone", () => {
  assert.ok(!/\.cf-metrics \{[^}]*display: grid/.test(CSS_CODE), "no footer-wide grid");
  assert.ok(!/(^|[\s,}])\.cf-metric \.cfm-val \{[^}]*overflow-wrap/.test(CSS_CODE),
    "the break-anywhere rule rides with the grid, not on every footer");
  // Run the three writers against one fake #cf-metrics: VIVEK sets the class,
  // the Momentum (plan and no plan) and the generic footers clear it.
  const el = { cls: new Set(), innerHTML: "", textContent: "", hidden: true, href: null,
    classList: { add(c) { el.cls.add(c); }, remove(c) { el.cls.delete(c); } } };
  const $ = () => el;
  const fns = new Function("$", "fmt", "TV_PLAN", "smaTfCode", "market",
    `const isCryptoMarket = () => false; const esc = String;
     ${constSrc("VK_TF_NAME")} ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")} ${fnSrc("vivekWriteup")}
     ${fnSrc("tvSymbolFor")} ${fnSrc("renderVivekFooter")} ${fnSrc("renderMomentumFooter")} ${fnSrc("footer")}
     return { renderVivekFooter, renderMomentumFooter, footer };`)(
    $, String, { autoMaxAge: 60, maxStopPct: 15 }, () => "D", "asx");
  const vk = { _vivek: true, symbol: "REV", grade: "A+", score: 8, score_max: 8, timeframes: {},
    level: 1, entry: 1, stop: 0.9, tp1: 1.1, tp2: 1.2, tp3: 1.3, rr: 2, armed: true, entry_trigger: "reclaim" };
  fns.footer(vk);
  assert.ok(el.cls.has("cf-metrics-vk"), "the VIVEK strip is the grid");
  fns.renderMomentumFooter({ timeframes: { "1W": {} } }, "1W");
  assert.ok(!el.cls.has("cf-metrics-vk"), "Momentum's no-plan sentence is not squeezed into a third");
  assert.match(el.innerHTML, /No Auto box on this TF/);
  fns.renderVivekFooter(vk, vk, "1D");
  fns.renderMomentumFooter({ timeframes: { "1D": { plan: { dir: 1, entry: 1, stop: 0.9, tp1: 1, tp2: 1, tp3: 1,
    age: 3, score: 3, capped: true } } } }, "1D");
  assert.ok(!el.cls.has("cf-metrics-vk"), "nor its SIGNAL value");
  fns.renderVivekFooter(vk, vk, "1D");
  fns.footer({ symbol: "BHP", _pm: true, entry: 1, stop: 0.9, target: 1.3, rr: 2 });
  assert.ok(!el.cls.has("cf-metrics-vk"), "held-plan / PhaseMap-only / Specs footers wrap as before");
});

test("#3 a timeframe that borrows the Daily plan carries no state and no sub-label", () => {
  const mkBtn = (title) => { const b = { cls: [], title, html: "" };
    b.classList = { add: (c) => b.cls.push(c) }; b.insertAdjacentHTML = (_, h) => { b.html += h; }; return b; };
  const btns = { "4H": mkBtn("4-hour candles · trade levels are the Daily plan"), "1D": mkBtn(""), "1W": mkBtn("") };
  const toggle = { querySelector: (sel) => btns[(/data-tf="([^"]+)"/.exec(sel) || [])[1]] || null };
  const parts = [];
  const run = new Function("setLinePart", "onRenderTeardown",
    `${constSrc("TF_LABEL")} ${constSrc("esc")} ${constSrc("TFS_MIN_RR")} ${constSrc("TFS_NEAR_PCT")}
     ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
     ${fnSrc("renderTFSetups")} return renderTFSetups;`)((...a) => parts.push(a), () => {});
  const daily = { armed: true, entry_trigger: "retest", rr: 3, level: 1.9 };
  run({ "4H": { approx: true, levels: daily, candles: [{ close: 1.905 }] },
        "1D": { levels: daily, candles: [{ close: 1.905 }] },
        "1W": { levels: { armed: false, rr: 0, level: 1.5 }, candles: [{ close: 1.905 }] } }, toggle);
  assert.deepEqual(btns["4H"].cls, [], "no s-armed on a borrowed plan");
  assert.equal(btns["4H"].html, "", "no green 'ret 3.0R' on a borrowed plan");
  assert.match(btns["4H"].title, /4H — reference view \(uses the Daily plan\)$/, "the title still says why");
  assert.deepEqual(btns["1D"].cls, ["s-armed"], "the real Daily plan keeps its state");
  assert.equal(btns["1D"].html, '<span class="tf-sub"><span class="tf-trig">ret </span>3.0R</span>');
  const mtf = parts.find((p) => p[0] === "csl-mtf");
  assert.match(mtf[2], /Armed on D · retest/, "the borrowed 4H never counts toward the MTF read");
});

runQueue().then(() => {
  console.log(`\nchart_refine.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
