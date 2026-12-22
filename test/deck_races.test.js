/* The deck's races, timeouts, sorts and update prompts (audit 2026-12-02,
 * Phase 1: zero trade impact). Every function is sliced out of the SHIPPED
 * file and run — a re-typed copy drifts in step with the bug it should catch.
 *
 *   R1  the reload poller's target + baseline are captured BEFORE an await
 *   R2  a stale detail-sidecar reply never writes, a stale failure never
 *       nulls the new in-flight promise
 *   R7  a cold market switch never repaints the previous market's rows;
 *       load() generations: an older reply never paints
 *   R8  the search lens index is tagged with the market it FETCHED
 *   R9  VivekBook's memo only moves forward
 *   B10 a blocked localStorage cannot kill the deck at boot
 *   B16 junk prefs / ?dirf= fall back, "all" = both sides
 *   B17 canonical null-last sort, both directions, "~" sector last
 *   B19 the status lamp does not say OK before data, and re-polls GET-only
 *   B20 one update prompt per deploy;  D2 the return-to-tab update check
 *   B21 the SW marks an offline /data/ copy and the deck reads it as failed
 *   L1  auto-refresh skips a hidden tab and survives blocked storage
 *   L2  the system popover's outside-click listener never leaks
 *   L3  the SW keys pages by path
 *   H1  min_rr / tp_scale come from bot_rules.json
 *   F1  no "-0.0%"
 *   S   what the deck asks for before it is wanted (22 Dec 2026): the plans
 *       behind the rows while idle, the lens files when the search box gets
 *       the focus; neither, nor the other markets, on Data Saver
 *   fetch timeouts in app.js / nav.js / status.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const APP = read("public/js/app.js");
const NAV = read("public/js/nav.js");
const STATUS = read("public/js/status.js");
const SW = read("public/sw.js");
const SWREG = read("public/js/sw-register.js");
const TELE = read("public/js/telemetry.js");
// Code lines only: the reasoning beside a fix names the very thing it bans.
const codeOnly = (src) => src.split("\n").filter((l) => { const t = l.trim(); return t && !t.startsWith("//") && !t.startsWith("*") && !t.startsWith("/*"); }).join("\n");

let passed = 0, failed = 0;
const Q = [];
const test = (n, f) => Q.push([n, f]);

function fnSrc(src, name) {
  let at = src.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no declaration of function ${name}()`);
  if (src.slice(Math.max(0, at - 6), at) === "async ") at -= 6;
  for (let i = src.indexOf("}", at); i > 0 && i - at < 30000; i = src.indexOf("}", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(`return (${cand});`); return cand + "\n"; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice ${name}()`);
}
function constSrc(src, name) {
  const at = src.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `no const ${name}`);
  const start = src.indexOf("=", at) + 1;
  for (let i = src.indexOf(";", start); i > 0 && i - start < 12000; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(start, i).trim();
    try { new Function(`return (${cand});`); return `const ${name} = ${cand};\n`; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice const ${name}`);
}
const tick = () => new Promise((r) => setImmediate(r));
const deferred = () => { let res, rej; const p = new Promise((a, b) => { res = a; rej = b; }); return { p, res, rej }; };

// ---------------------------------------------------------------------------
// fetch timeouts
// ---------------------------------------------------------------------------
function fetchTHarness(fakeFetch, AbortSignalImpl) {
  // app.js's fetchT is fetch + VivekUtil.timedInit; the shipped util.js runs
  // against the harness's AbortSignal (the "older Safari" case hands it {}).
  const util = require("./_vivek_util.js").loadUtil({ AbortSignal: AbortSignalImpl });
  return new Function("fetch", "window", "VivekUtil",
    constSrc(APP, "FETCH_TIMEOUT_MS") + constSrc(APP, "fetchT") + "return { fetchT, FETCH_TIMEOUT_MS };")(
    fakeFetch, { fetch: fakeFetch }, util);
}

test("fetchT: every request carries an abort signal, 12-15s by default", () => {
  const seen = [];
  const { fetchT, FETCH_TIMEOUT_MS } = fetchTHarness((u, o) => { seen.push(o); return new Promise(() => {}); }, AbortSignal);
  assert.ok(FETCH_TIMEOUT_MS >= 12000 && FETCH_TIMEOUT_MS <= 15000, String(FETCH_TIMEOUT_MS));
  fetchT("data/x.json", { cache: "no-cache" });
  assert.ok(seen[0].signal instanceof AbortSignal, "no signal handed to fetch");
  assert.equal(seen[0].cache, "no-cache", "caller opts must survive");
});

test("fetchT: a caller's own signal still aborts the request (the market-switch abort)", () => {
  const seen = [];
  const { fetchT } = fetchTHarness((u, o) => { seen.push(o); return new Promise(() => {}); }, AbortSignal);
  const c = new AbortController();
  fetchT("data/x.json", { signal: c.signal });
  assert.ok(seen[0].signal && !seen[0].signal.aborted);
  c.abort();
  assert.ok(seen[0].signal.aborted, "aborting the caller's controller did not abort the fetch");
});

test("fetchT: no AbortSignal.timeout (older Safari) still times out via a controller", async () => {
  const seen = [];
  const { fetchT } = fetchTHarness((u, o) => { seen.push(o); return new Promise(() => {}); }, { });
  fetchT("data/x.json", {}, 20);
  assert.ok(seen[0].signal, "the fallback handed fetch no signal");
  await new Promise((r) => setTimeout(r, 60));
  assert.ok(seen[0].signal.aborted, "the fallback timer never aborted");
});

test("nav.js and status.js time every read; status.js stays GET-only", () => {
  assert.ok(/const timedFetch = \(url, opts, ms\) => fetch\(url, VivekUtil\.timedInit\(opts, ms\)\);/.test(NAV),
    "nav.js reads lost the shared deadline");
  assert.ok(/timedFetch\(url, \{ cache \}, READ_TIMEOUT_MS\)/.test(NAV), "VivekBook reads are untimed again");
  assert.ok(/timedFetch\(u, \{ cache: "no-cache" \}, CP_FETCH_TIMEOUT_MS\)/.test(NAV), "the palette index is untimed again");
  assert.ok(/fetch\(url, timedInit\(opts\)\)/.test(STATUS), "status.js reads are untimed again");
  const timed = new Function("AbortSignal", "AbortController", "setTimeout",
    constSrc(STATUS, "FETCH_TIMEOUT_MS") + constSrc(STATUS, "timedInit") + "return timedInit;")(AbortSignal, AbortController, setTimeout);
  const o = timed(undefined);
  assert.equal(o.cache, "no-cache");
  assert.ok(o.signal instanceof AbortSignal);
  assert.ok(!("method" in o), "a status read set a method");
});

// ---------------------------------------------------------------------------
// B17 — canonical null-last sort
// ---------------------------------------------------------------------------
function sortHarness(caps) {
  return new Function("caps", `
    const GRADE_RANK = { "A+": 0, "A": 1, "B+": 2, "B": 2, "WATCH": 3, "C": 3 };
    const isFundReit = (r) => !!r.fund;
    const mcapOf = (r) => caps[r.symbol] || 0;
    const { cmpNullLast } = VivekUtil;
    ${constSrc(APP, "numKey")}${constSrc(APP, "sectorSortKey")}${constSrc(APP, "deckOrder")}
    ${fnSrc(APP, "sortRows")}
    return { sortRows, cmpNullLast };`)(caps || {});
}
const syms = (l) => l.map((r) => r.symbol);

test("cmpNullLast is the canonical helper, verbatim", () => {
  // ONE copy, in js/util.js; app.js takes it from there and keeps none.
  const UTIL = require("./_vivek_util.js").UTIL_SRC;
  const f = fnSrc(UTIL, "cmpNullLast");
  assert.ok(/if \(ma \|\| mb\) return ma === mb \? 0 : ma \? 1 : -1;/.test(f));
  assert.ok(/numeric: true, sensitivity: "base"/.test(f));
  assert.ok(/v == null \|\| v === "" \|\| \(typeof v === "number" && !Number\.isFinite\(v\)\)/.test(constSrc(UTIL, "isMissingSortVal")));
  assert.ok(/const \{ cmpNullLast \} = VivekUtil;/.test(APP) && !/function cmpNullLast\(/.test(APP));
});

test("PRICE / R:R: null, NaN and blank sort LAST in BOTH directions", () => {
  const { sortRows } = sortHarness();
  const rows = () => [{ symbol: "N", price: null, rr: NaN }, { symbol: "B", price: 2, rr: 2 },
    { symbol: "E", price: "", rr: "" }, { symbol: "A", price: 1, rr: 1 }, { symbol: "C", price: 3, rr: 3 }];
  for (const col of ["price", "rr"]) {
    assert.deepEqual(syms(sortRows(rows(), col, "desc")), ["C", "B", "A", "N", "E"], col + " desc");
    assert.deepEqual(syms(sortRows(rows(), col, "asc")), ["A", "B", "C", "N", "E"], col + " asc");
  }
});

test("M.C: an unknown cap is missing, never the smallest cap (the audit's ascending case)", () => {
  const { sortRows } = sortHarness({ BIG: 5e9, MICRO: 2e7 });
  const rows = () => [{ symbol: "UNK" }, { symbol: "MICRO" }, { symbol: "BIG" }];
  assert.deepEqual(syms(sortRows(rows(), "mcap", "asc")), ["MICRO", "BIG", "UNK"]);
  assert.deepEqual(syms(sortRows(rows(), "mcap", "desc")), ["BIG", "MICRO", "UNK"]);
});

test("SECTOR: blank, unmapped and the \"~\" placeholder sort LAST both ways (it collated FIRST)", () => {
  const { sortRows } = sortHarness();
  const rows = () => [{ symbol: "T", sector: "~", grade: "A+", score: 9 }, { symbol: "E", sector: "Energy", grade: "A+", score: 5 },
    { symbol: "X", sector: "", grade: "A+", score: 9 }, { symbol: "M", sector: "Materials", grade: "A+", score: 7 },
    { symbol: "D", sector: "—", grade: "A", score: 1 }, { symbol: "U", grade: "A+", score: 3 }];
  const asc = syms(sortRows(rows(), "sector", "asc"));
  assert.deepEqual(asc.slice(0, 2), ["E", "M"]);
  const desc = syms(sortRows(rows(), "sector", "desc"));
  assert.deepEqual(desc.slice(0, 2), ["M", "E"]);
  for (const out of [asc, desc]) {
    assert.deepEqual(out.slice(2).sort(), ["D", "T", "U", "X"], "sector-less rows must trail: " + out);
  }
});

test("A-Z: numeric-aware and direction by argument", () => {
  const { sortRows } = sortHarness();
  const rows = () => [{ symbol: "A10" }, { symbol: "A2" }, { symbol: null }, { symbol: "B1" }];
  assert.deepEqual(syms(sortRows(rows(), "az", "asc")), ["A2", "A10", "B1", null]);
  assert.deepEqual(syms(sortRows(rows(), "az", "desc")), ["B1", "A10", "A2", null]);
});

test("SCORE: grade bucket and product tier stay first whatever the direction", () => {
  const { sortRows } = sortHarness();
  const rows = () => [{ symbol: "W", grade: "WATCH", score: 9 }, { symbol: "P", grade: "A+", score: 9, fund: true },
    { symbol: "LO", grade: "A+", score: 3 }, { symbol: "HI", grade: "A+", score: 8 }, { symbol: "NS", grade: "A+", score: null }];
  assert.deepEqual(syms(sortRows(rows(), "score", "desc")), ["HI", "LO", "NS", "P", "W"]);
  assert.deepEqual(syms(sortRows(rows(), "score", "asc")), ["LO", "HI", "NS", "P", "W"]);
});

test("buildList sorts by argument — the whole-list reverse() is gone", () => {
  const b = fnSrc(APP, "buildList");
  assert.ok(/sortRows\(list\.slice\(\), state\.sort, sortDirOf\(\)\)/.test(b));
  assert.ok(!/\.reverse\(\)/.test(b) && !/\.reverse\(\)/.test(fnSrc(APP, "sortRows")));
  assert.ok(!/\|\| "~"/.test(APP), 'the "~" sector sentinel is back');
});

// ---------------------------------------------------------------------------
// F1 — signed zero
// ---------------------------------------------------------------------------
test("F1: a change that rounds to zero is an unsigned 0.0% in the neutral tone", () => {
  const { signedPct, pctTone } = new Function(constSrc(APP, "signedPct") + constSrc(APP, "pctTone") + "return { signedPct, pctTone };")();
  assert.equal(signedPct(-0.04, 1), "0.0%");
  assert.equal(signedPct(0.04, 1), "0.0%");
  assert.equal(signedPct(-0, 2), "0.00%");
  assert.equal(pctTone(-0.04, 1), "flat");
  assert.equal(signedPct(-0.06, 1), "-0.1%");
  assert.equal(signedPct(-0.06, 1, "−"), "−0.1%");
  assert.equal(pctTone(-0.06, 1), "down");
  assert.equal(signedPct(1.234, 2), "+1.23%");
  assert.equal(pctTone(1.234, 2), "up");
  assert.equal(signedPct(NaN, 1), "");
  assert.ok(/\$\{signedPct\(dp\.v, 1\)\}/.test(APP) && /rday \$\{pctTone\(dp\.v, 1\)\}/.test(APP), "the row's day change bypasses signedPct");
  assert.ok(/const sgn = \(v\) => signedPct\(v, 1, "−"\)/.test(APP), "the ladder's % bypasses signedPct");
});

// ---------------------------------------------------------------------------
// B16 / B10 — prefs validation, blocked storage
// ---------------------------------------------------------------------------
function prefsHarness(stored, search) {
  const state = { market: "asx", mode: "vivek", tab: "aplus", sort: "score", sortDir: null, vkDir: "LONG", vkEntry: new Set() };
  const ls = { getItem: (k) => (k === "gbs:prefs" ? stored : null), setItem() {}, removeItem() {} };
  const body = constSrc(APP, "PREFS_KEY") + constSrc(APP, "SORT_CYCLE") + constSrc(APP, "VALID_MARKETS") +
    constSrc(APP, "VALID_TABS") + constSrc(APP, "VALID_ENTRY") + constSrc(APP, "isMarket") + constSrc(APP, "isTab") +
    constSrc(APP, "isSort") + constSrc(APP, "isSortDir") + constSrc(APP, "normDir") +
    fnSrc(APP, "loadPrefs") + fnSrc(APP, "consumeViewApply") + "loadPrefs(); consumeViewApply(); return state;";
  return new Function("state", "localStorage", "location", body)(state, ls, { search: search || "" });
}

test("B16: a corrupt saved market / tab / sort / direction falls back to the defaults", () => {
  const s = prefsHarness(JSON.stringify({ market: "us", tab: "zzz", sort: "bogus", sortDir: "sideways", dir: "UP" }));
  assert.equal(s.market, "asx");
  assert.equal(s.tab, "aplus");
  assert.equal(s.sort, "score");
  assert.equal(s.sortDir, null);
  assert.equal(s.vkDir, "LONG");
});

test("B16: good saved values still restore", () => {
  const s = prefsHarness(JSON.stringify({ market: "crypto", tab: "watch", sort: "rr", sortDir: "asc", dir: "SHORT" }));
  assert.deepEqual([s.market, s.tab, s.sort, s.sortDir, s.vkDir], ["crypto", "watch", "rr", "asc", "SHORT"]);
  assert.equal(prefsHarness(JSON.stringify({ dir: "all" })).vkDir, null, '"all" = both sides');
});

test("B16: ?dirf=all is BOTH sides, not an empty 'Shorts only' list; junk entry types drop", () => {
  assert.equal(prefsHarness("{}", "?tab=a&dirf=all").vkDir, null);
  assert.equal(prefsHarness("{}", "?tab=a&dirf=long").vkDir, "LONG");
  assert.equal(prefsHarness("{}", "?tab=a&dirf=sideways").vkDir, null);
  assert.equal(prefsHarness("{}", "?tab=nope&sort=bad").tab, "aplus");
});

test("B10: isDebug survives a localStorage that throws on read", () => {
  const isDebug = new Function("localStorage", "location", constSrc(APP, "DEBUG_KEY") + constSrc(APP, "isDebug") + "return isDebug;")(
    { getItem() { throw new Error("SecurityError"); } }, { search: "" });
  assert.equal(isDebug(), false);
  const sizeBody = fnSrc(APP, "detailHtmlVivek");
  assert.ok(/try \{\s*acct = \+\(localStorage\.getItem\("gbs:mysize-acct"\)/.test(sizeBody), "the size line reads storage unguarded");
  assert.ok(!/^\s*if \(isDebug\(\)\) document\.body/m.test(APP) || /const isDebug = \(\) => \{/.test(APP));
});

// ---------------------------------------------------------------------------
// L1 — auto-refresh
// ---------------------------------------------------------------------------
function refreshHarness(hidden, lsThrows) {
  const loads = [];
  let intervalFn = null;
  const clock = { t: 0 };
  const state = { market: "asx", mode: "vivek", cache: { "asx:vivek": 1 }, cacheAt: { "asx:vivek": 1 } };
  const doc = { hidden, addEventListener() {} };
  const ls = { removeItem() { if (lsThrows) throw new Error("blocked"); } };
  const h = new Function("state", "document", "localStorage", "load", "setInterval", "clearInterval", "Date",
    constSrc(APP, "CACHE_PREFIX") + constSrc(APP, "AUTO_REFRESH_S") +
    "let _refreshTimer = null; let _refreshAt = 0;" + fnSrc(APP, "refreshTick") + fnSrc(APP, "startAutoRefresh") +
    fnSrc(APP, "catchUpRefresh") + "return { startAutoRefresh, catchUpRefresh, AUTO_REFRESH_S };")(
    state, doc, ls, (s) => loads.push(s), (fn) => { intervalFn = fn; return 1; }, () => {}, { now: () => clock.t });
  h.startAutoRefresh();
  const period = h.AUTO_REFRESH_S * 1000;
  return { fire: () => intervalFn(), loads, state, clock, doc, period, catchUp: h.catchUpRefresh };
}

test("L1: a hidden tab skips the tick; a shown tab re-reads", () => {
  const hid = refreshHarness(true, false);
  hid.fire();
  assert.equal(hid.loads.length, 0, "a hidden tab re-read the scan");
  const shown = refreshHarness(false, false);
  shown.clock.t = shown.period;
  shown.fire();
  assert.deepEqual(shown.loads, [true]);
  assert.ok(!shown.state.cache["asx:vivek"] && !shown.state.cacheAt["asx:vivek"]);
});

test("L1: blocked storage no longer stops the auto-refresh", () => {
  const h = refreshHarness(false, true);
  h.clock.t = h.period;
  h.fire();
  assert.deepEqual(h.loads, [true], "removeItem threw before load(true)");
  assert.ok(/addEventListener\("visibilitychange", catchUpRefresh\)/.test(APP),
    "the missed tick is not caught up on return to the tab");
});

test("L1: the return-to-tab catch-up re-reads ONCE and restarts the timer (no second read seconds later)", () => {
  const h = refreshHarness(true, false);
  h.clock.t = h.period;          // the tick lands while hidden: skipped
  h.fire();
  assert.equal(h.loads.length, 0);
  h.clock.t = h.period + 10000;   // shown 10 s later: one catch-up read
  h.doc.hidden = false;
  h.catchUp();
  assert.deepEqual(h.loads, [true], "the shown tab did not catch up");
  h.clock.t = h.period * 2;       // the OLD phase's next tick: 10 s early for the new cycle
  h.fire();
  assert.equal(h.loads.length, 1, "a second full read fired seconds after the catch-up");
  h.clock.t = h.period * 2 + 10000;
  h.fire();
  assert.equal(h.loads.length, 2, "the restarted cycle never re-read");
  h.catchUp();                    // not overdue: nothing
  assert.equal(h.loads.length, 2);
});

// ---------------------------------------------------------------------------
// R7 — renderRows never paints another market's payload
// ---------------------------------------------------------------------------
test("R7: renderRows leaves #results alone when the payload is not the market on the buttons", () => {
  const state = { market: "nasdaq", mode: "vivek", data: { results: [{ symbol: "BHP" }] }, dataKey: "asx:vivek" };
  const touched = [];
  const run = new Function("state", "$", "refreshAlertSyms", "buildList",
    "const viewKey = () => `${state.market}:${state.mode}`; let _rowsToken = 0;" + fnSrc(APP, "renderRows") + "return renderRows;")(
    state, (s) => { touched.push(s); return { innerHTML: "" }; }, () => touched.push("alerts"), () => { touched.push("build"); return []; });
  run();
  assert.deepEqual(touched, [], "renderRows painted the previous market's rows");
  state.data = null; state.dataKey = null;
  run();
  assert.deepEqual(touched, []);
});

test("R7: a cold switch clears the old payload; the 30s title tick checks the key", () => {
  const body = fnSrc(APP, "load");
  assert.ok(/if \(state\.data && state\.dataKey !== key\) clearViewForSwitch\(\);/.test(body));
  const clr = fnSrc(APP, "clearViewForSwitch");
  assert.ok(/state\.data = null;/.test(clr) && /state\.dataKey = null;/.test(clr));
  assert.ok(/!state\.data \|\| state\.dataKey !== viewKey\(\)\) return;   \/\/ R7/.test(APP), "the 30s tick repaints over Loading…");
});

// ---------------------------------------------------------------------------
// load() generations (R1/R7) and B21
// ---------------------------------------------------------------------------
function loadHarness(win) {
  const applied = [];
  const calls = [];
  const sets = [];
  const els = { "#scan-title": { textContent: "" }, "#results": { innerHTML: "" } };
  const state = { market: "asx", mode: "vivek", data: null, dataKey: null, cache: {}, cacheAt: {}, staleView: false };
  const fetchT = (url, opts) => {
    const d = deferred();
    calls.push({ url, opts, d });
    if (opts && opts.signal) opts.signal.addEventListener("abort", () => d.rej(Object.assign(new Error("aborted"), { name: "AbortError" })));
    return d.p;
  };
  const body = `
    const CACHE_TTL_MS = 300000;
    const cacheIsFresh = () => false;
    const cacheGet = () => null, cacheAgeMs = () => Infinity, cacheGetStale = () => null, cacheGetHead = () => null;
    const cacheSet = (k, d) => sets.push(d.generated_at), cacheSetHead = () => {};
    const dataFile = (m) => "data/" + m + "_vivek.json";
    const skeleton = () => {};
    const updateScanTitle = () => {};
    const applyPayload = (d, stale = false) => { applied.push([d.m, stale]); state.data = d; state.dataKey = state.market + ":" + state.mode; state.staleView = stale; };
    const $ = (s) => els[s] || { textContent: "", innerHTML: "" };
    const viewKey = () => state.market + ":" + state.mode;
    ${fnSrc(APP, "clearViewForSwitch")}
    let _loadGen = 0;
    let _loadCtrl = null;
    ${constSrc(APP, "isSwFallback")}
    ${fnSrc(APP, "load")}
    return load;`;
  const load = new Function("state", "fetchT", "applied", "els", "window", "document", "sets", body)(
    state, fetchT, applied, els, win || {}, { getElementById: () => null }, sets);
  const reply = (i, json, headers) => calls[i].d.res({ ok: true, status: 200, json: async () => json,
    headers: { get: (k) => (headers || {})[k] || null } });
  return { load, state, calls, applied, els, reply, sets };
}

test("R7/R1: an older market's reply landing LAST never paints, and its request is aborted", async () => {
  const h = loadHarness();
  const p1 = h.load();
  h.state.market = "nasdaq";
  const p2 = h.load();
  assert.ok(h.calls[0].opts.signal.aborted, "switching market did not abort the ASX request");
  h.reply(1, { m: "nasdaq", generated_at: "n", results: [] });
  await p2;
  h.reply(0, { m: "asx", generated_at: "a", results: [] });   // lands LAST (a no-op once aborted)
  await p1;
  assert.deepEqual(h.applied, [["nasdaq", false]]);
  assert.equal(h.state.dataKey, "nasdaq:vivek");
});

test("R7: the head-start preload (which cannot be aborted) landing after a switch never paints", async () => {
  const pre = deferred();
  const win = { __scanPreload: { market: "asx", promise: pre.p } };
  const h = loadHarness(win);
  const p1 = h.load();
  h.state.market = "nasdaq";
  const p2 = h.load();
  h.reply(0, { m: "nasdaq", generated_at: "n", results: [] });
  await p2;
  pre.res({ m: "asx", generated_at: "a", results: [] });
  await p1;
  assert.deepEqual(h.applied, [["nasdaq", false]], "the ASX preload painted under NASDAQ");
});

test("R7: an OLDER same-market reply (the unabortable preload) never overwrites a newer cached payload", async () => {
  const pre = deferred();
  const win = { __scanPreload: { market: "asx", promise: pre.p } };
  const h = loadHarness(win);
  const p1 = h.load();               // consumes the head-start preload
  const p2 = h.load(true);           // a reload / refresh tick on the SAME market
  h.reply(0, { m: "asx", generated_at: "new", results: [] });
  await p2;
  pre.res({ m: "asx", generated_at: "old", results: [] });
  await p1;
  assert.equal(h.state.cache["asx:vivek"].generated_at, "new", "the older preload overwrote the memory cache");
  assert.deepEqual(h.sets, ["new"], "the older preload was written to localStorage");
  assert.equal(h.state.data.generated_at, "new");
});

test("a 200 that is not a scan (no results list) is a failed load: never applied, never cached", async () => {
  const h = loadHarness();
  const p1 = h.load();
  h.reply(0, {});
  await p1;
  assert.deepEqual(h.applied, [], "a payload with no results list was applied");
  assert.equal(h.state.cache["asx:vivek"], undefined, "and it was kept in the memory cache");
  assert.deepEqual(h.sets, [], "and written to localStorage");
  assert.equal(h.els["#scan-title"].textContent, "Couldn't load the scan");
});

test("R7: a stale generation's FAILURE never writes the error panel over the new market", async () => {
  const h = loadHarness();
  const p1 = h.load();
  h.state.market = "crypto";
  h.load();
  await p1;
  assert.ok(!/Couldn't reach the ASX/.test(h.els["#results"].innerHTML), h.els["#results"].innerHTML);
});

test("B21: the service worker's offline copy paints as FAILED and is never cached fresh", async () => {
  const h = loadHarness();
  const p = h.load();
  h.reply(0, { m: "asx", generated_at: "old", results: [] }, { "X-SW-Fallback": "1" });
  await p;
  assert.deepEqual(h.applied, [["asx", "failed"]]);
  assert.deepEqual(h.state.cache, {}, "the offline copy was stamped into the memory cache");
});

test("R1: the reload handler pins market, mode and baseline BEFORE its first await", () => {
  const at = APP.indexOf('$("#reload-btn").addEventListener("click"');
  const handler = codeOnly(APP.slice(at, APP.indexOf("function flashScan", at)));
  const pin = handler.indexOf("const market = state.market, mode = state.mode;");
  const firstAwait = handler.indexOf("await ");
  assert.ok(pin > 0 && pin < firstAwait, "the target is read after an await");
  assert.ok(/state\.dataKey === scanKey/.test(handler), "the baseline may be another market's generated_at");
  assert.ok(/pollForFreshScan\(oldGenAt, market, mode\)/.test(handler));
  assert.ok(/delete state\.cache\[scanKey\]/.test(handler), "the eviction re-reads the live market");
  assert.ok(/setMarketButtonsBusy\(true\)/.test(handler) && /setMarketButtonsBusy\(false\)/.test(handler));
});

test("A11: a refused SCAN/close prints the endpoint's own message (the 503 kv_ok:false reason reaches the owner)", () => {
  // /api/health only probes KV READS; a spent daily WRITE quota surfaces
  // where it bites -- the 503 kv_ok:false message from /api/scan or
  // /api/close. These are the places that must print it, not a generic line.
  const at = APP.indexOf('$("#reload-btn").addEventListener("click"');
  const handler = codeOnly(APP.slice(at, APP.indexOf("function flashScan", at)));
  assert.ok(/flashScan\(data\.message \|\|/.test(handler), "the SCAN toast no longer prints the endpoint's message");
  const JR = codeOnly(read("public/js/journal.js"));
  assert.ok(/The close was NOT queued\.\\n\\n\$\{\(b && b\.message\) \|\|/.test(JR), "the close-all alert dropped the message");
  const ST = codeOnly(read("public/js/stalled.js"));
  assert.ok(/esc\(\(b && b\.message\) \|\|/.test(ST), "the stalled-strip close dropped the message");
});

function pollHarness(probeGen, fullGen) {
  const out = { applied: [], flashes: [], full: 0, probes: 0 };
  const state = { market: "asx", mode: "vivek", cache: {}, cacheAt: {} };
  const resp = (json) => Promise.resolve({ ok: true, headers: { get: () => null }, json: async () => json });
  const fetchT = (url) => {
    if (/_prices\.json$/.test(url)) { out.probes++; return resp({ generated_at: probeGen }); }
    out.full++; return resp({ generated_at: fullGen });
  };
  const body = constSrc(APP, "pollMayApply") + constSrc(APP, "isSwFallback") +
    "let _pollToken = 0;" + constSrc(APP, "SCAN_POLL") + constSrc(APP, "scanPollDelays") +
    fnSrc(APP, "pollForFreshScan") + "return pollForFreshScan;";
  const poll = new Function("state", "fetchT", "setTimeout", "dataFile", "cacheSet", "cacheSetHead", "applyPayload",
    "startAutoRefresh", "flashScan", "window", "fmtTime", body)(
    state, fetchT, (f) => setImmediate(f), (m) => `data/${m}_vivek.json`, () => {}, () => {},
    (d) => out.applied.push(d.generated_at), () => {}, (msg) => out.flashes.push(msg), {}, String);
  return { poll, out, state };
}

test("R1: an UNKNOWN baseline takes the first probe as the baseline — an unchanged stamp is never 'Scan complete'", async () => {
  const h = pollHarness("g1", "g1");
  await h.poll(null, "asx", "vivek");
  assert.ok(h.out.probes > 2, "the poller gave up early");
  assert.deepEqual(h.out.applied, [], "an unchanged scan was applied as new");
  assert.ok(!h.out.flashes.some((m) => /Scan complete/.test(m)), h.out.flashes.join(" | "));
  assert.equal(h.out.full, 0, "the full payload was fetched though the stamp never moved");
});

test("R1: control — a stamp that moves past a KNOWN baseline is applied once", async () => {
  const h = pollHarness("g1", "g2");
  await h.poll("g0", "asx", "vivek");
  assert.deepEqual(h.out.applied, ["g2"]);
  assert.ok(h.out.flashes.some((m) => /Scan complete/.test(m)));
});

test("R1: setMarketButtonsBusy really disables, then re-enables, the market buttons", () => {
  const btns = [0, 1, 2].map(() => ({ disabled: false, attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; } }));
  const seen = [];
  const doc = { querySelectorAll: (sel) => { seen.push(sel); return btns; } };
  const busy = new Function("document", fnSrc(APP, "setMarketButtonsBusy") + "return setMarketButtonsBusy;")(doc);
  busy(true);
  assert.ok(btns.every((b) => b.disabled === true && b.attrs["aria-busy"] === "true"), "the buttons stayed live");
  busy(false);
  assert.ok(btns.every((b) => b.disabled === false && !("aria-busy" in b.attrs)), "the buttons stayed disabled");
  assert.ok(/market-switch/.test(seen[0]));
});

// ---------------------------------------------------------------------------
// R2 — the detail sidecar
// ---------------------------------------------------------------------------
function detailHarness() {
  const calls = [];
  const state = { market: "asx", data: { schema_version: 5, generated_at: "g1" }, detail: { gen: "", rows: null, promise: null } };
  const fetchT = (url) => { const d = deferred(); calls.push({ url, d }); return d.p; };
  const ensureDetail = new Function("state", "fetchT",
    constSrc(APP, "needsDetail") + constSrc(APP, "detailKey") + fnSrc(APP, "ensureDetail") + "return ensureDetail;")(state, fetchT);
  const ok = (i, rows) => calls[i].d.res({ ok: true, json: async () => ({ rows }) });
  return { state, calls, ensureDetail, ok };
}

test("R2: a late reply from the OLD market never writes the new market's rows", async () => {
  const h = detailHarness();
  const pA = h.ensureDetail();
  h.state.market = "nasdaq"; h.state.data = { schema_version: 5, generated_at: "g2" };
  const pN = h.ensureDetail();
  assert.equal(h.calls[1].url, "data/nasdaq_vivek_detail.json");
  h.ok(1, { NVDA: { plans: 1 } });
  await pN;
  h.ok(0, { BHP: { plans: 1 } });
  await pA;
  assert.deepEqual(Object.keys(h.state.detail.rows), ["NVDA"], "the ASX reply overwrote NASDAQ's rows");
  assert.equal(h.state.detail.gen, "nasdaq|g2");
});

test("a detail sidecar with no rows map is a FAILED read (the Retry chip), and the retry fetches again", async () => {
  for (const body of [{}, { rows: null }, { rows: [] }, null]) {
    const h = detailHarness();
    const p1 = h.ensureDetail();
    h.calls[0].d.res({ ok: true, json: async () => body });
    await assert.rejects(p1, /bad detail/);
    assert.equal(h.state.detail.rows, null, "junk was kept as the detail rows");
    h.ensureDetail().catch(() => {});
    assert.equal(h.calls.length, 2, "the failed promise was replayed instead of refetched");
  }
  const h = detailHarness();
  const p = h.ensureDetail();
  h.ok(0, {});                       // a real, empty rows map is still a success
  assert.deepEqual(await p, {});
});

test("R2: a stale FAILURE never nulls the new in-flight promise", async () => {
  const h = detailHarness();
  const pA = h.ensureDetail();
  h.state.market = "nasdaq"; h.state.data = { schema_version: 5, generated_at: "g2" };
  const pN = h.ensureDetail();
  h.calls[0].d.rej(new Error("network"));
  await pA.catch(() => {});
  assert.equal(h.state.detail.promise, pN, "the old failure cleared the new promise");
  assert.equal(h.ensureDetail(), pN, "a second ask started a duplicate fetch");
  assert.equal(h.calls.length, 2);
});

function fillHarness(fail) {
  const d = deferred();
  const inner = { dataset: {}, innerHTML: "", querySelector: () => null };
  const wrap = { isConnected: true, dataset: { sym: "BHP" }, querySelector: () => inner };
  const state = { data: { results: [{ symbol: "BHP" }] }, detail: { gen: "", rows: null } };
  let merges = 0;
  const fill = new Function("state", "needsDetail", "mergeDetail", "detailKey", "ensureDetail", "detailHtml",
    "isDebug", "debugDetailHtml", "esc", fnSrc(APP, "fillDetail") + "return fillDetail;")(
    state, () => true, () => (++merges > 1 ? { symbol: "BHP" } : null), () => "k", () => d.p, () => "", () => false, () => "", String);
  return { fill, wrap, inner, d, merges: () => merges, settle: () => (fail ? d.rej(new Error("x")) : d.res()) };
}

test("R2: fillDetail never refills a panel the list has since replaced (detached before the sidecar lands)", async () => {
  const live = fillHarness(false);
  live.fill(live.wrap);
  live.settle(); await tick(); await tick();
  assert.equal(live.merges(), 2, "control: a connected panel is refilled");
  const gone = fillHarness(false);
  gone.fill(gone.wrap);
  gone.wrap.isConnected = false;
  gone.settle(); await tick(); await tick();
  assert.equal(gone.merges(), 1, "a detached panel was refilled from the payload on screen now");
  const fail = fillHarness(true);
  fail.fill(fail.wrap);
  fail.wrap.isConnected = false;
  fail.settle(); await tick(); await tick();
  assert.ok(!/dp-retry/.test(fail.inner.innerHTML), "a detached panel got the retry chip");
});

// ---------------------------------------------------------------------------
// R8 — the search lens index
// ---------------------------------------------------------------------------
test("R8: the lens index is filed under the market it FETCHED, not the one current at resolve", async () => {
  const state = { market: "asx" };
  const calls = [];
  const fetchT = (url) => { const d = deferred(); calls.push({ url, d }); return d.p; };
  const loadLensIndex = new Function("state", "fetchT",
    constSrc(APP, "isSwFallback") + constSrc(APP, "LENS_IDX_TTL_MS") + "const lensIdx = {}; const lensIdxP = {};" +
    fnSrc(APP, "loadLensIndex") + "return { loadLensIndex, lensIdx };")(state, fetchT);
  const p = loadLensIndex.loadLensIndex("asx");
  state.market = "nasdaq";
  const ok = (i, results) => calls[i].d.res({ ok: true, headers: { get: () => null }, json: async () => ({ results }) });
  ok(0, [{ ticker: "BHP" }]); ok(1, [{ symbol: "CBA" }]);
  const idx = await p;
  assert.equal(idx.market, "asx");
  assert.ok(!loadLensIndex.lensIdx.nasdaq, "ASX rows were filed as NASDAQ");
  assert.ok(/if \(market !== state\.market \|\| idx\.market !== market\) return;/.test(APP), "runSearch paints an index of another market");
});

test("search says 'in any lens' only when every lens file was read", async () => {
  const src = (/const runSearch = (async \(\) => \{[\s\S]*?\n    \});\n/.exec(APP) || [])[1];
  const say = async (ok) => {
    const out = { innerHTML: "" };
    const run = new Function("state", "searchInput", "searchResults", "loadLensIndex", "renderRecent", "esc", `return (${src});`)(
      { market: "asx", data: { results: [] } }, { value: "zzz" }, out, async () => ({ market: "asx", phasemap: [], specs: [], ok }), () => {}, String);
    await run();
    return out.innerHTML;
  };
  assert.match(await say(true), /No results for "zzz" in any lens</);
  assert.match(await say(false), /No results for "zzz" on this scan\. Not every other lens file loaded/);
});

test("R8: a failed lens read is retried on the next search (it was cached for the tab's life)", async () => {
  const state = { market: "asx" };
  const calls = [];
  const fetchT = (url) => { calls.push(url); return Promise.reject(new Error("offline")); };
  const h = new Function("state", "fetchT",
    constSrc(APP, "isSwFallback") + constSrc(APP, "LENS_IDX_TTL_MS") + "const lensIdx = {}; const lensIdxP = {};" +
    fnSrc(APP, "loadLensIndex") + "return { loadLensIndex };")(state, fetchT);
  const a = await h.loadLensIndex("asx");
  assert.equal(a.ok, false);
  await h.loadLensIndex("asx");
  assert.equal(calls.length, 4, "a failed index was served from memory instead of re-read");
});

test("R8: a failed re-read after the TTL never replaces the good index (its rows stay searchable)", async () => {
  const state = { market: "asx" };
  const clock = { t: 1000 };
  let fail = false;
  const fetchT = (url) => (fail ? Promise.reject(new Error("offline"))
    : Promise.resolve({ ok: true, headers: { get: () => null }, json: async () => ({ results: [{ ticker: url.includes("spec") ? "SPC" : "BHP" }] }) }));
  const h = new Function("state", "fetchT", "Date",
    constSrc(APP, "isSwFallback") + constSrc(APP, "LENS_IDX_TTL_MS") + "const lensIdx = {}; const lensIdxP = {};" +
    fnSrc(APP, "loadLensIndex") + "return { loadLensIndex, lensIdx, LENS_IDX_TTL_MS };")(state, fetchT, { now: () => clock.t });
  const good = await h.loadLensIndex("asx");
  assert.equal(good.ok, true);
  clock.t += h.LENS_IDX_TTL_MS + 1;
  fail = true;
  const after = await h.loadLensIndex("asx");
  assert.equal(after, good, "the failed read was returned instead of the good index");
  assert.deepEqual(h.lensIdx.asx.phasemap.map((r) => r.ticker), ["BHP"], "the good rows were dropped");
});

// ---------------------------------------------------------------------------
// S — asked for before it is wanted (22 Dec 2026)
// ---------------------------------------------------------------------------
// One whole statement of the shipped file, from its first words to its own ";".
function stmtSrc(src, start) {
  const at = src.indexOf(start);
  assert.ok(at >= 0 && src.indexOf(start, at + 1) < 0, `want exactly one "${start}"`);
  for (let i = src.indexOf(";", at); i > 0 && i - at < 12000; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(cand); return cand; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice "${start}"`);
}
const NAVI = (saving) => (saving === undefined ? {} : { connection: { saveData: saving } });
const warmer = (h, saving) => new Function("ensureDetail", "navigator",
  constSrc(APP, "saveData") + fnSrc(APP, "warmDetail") + "return warmDetail;")(h.ensureDetail, NAVI(saving));

test("S: the plans are fetched once while idle, and the first row opened uses that read", async () => {
  const h = detailHarness();
  warmer(h)();
  assert.deepEqual(h.calls.map((c) => c.url), ["data/asx_vivek_detail.json"]);
  const row = h.ensureDetail();                  // a row opened while it is still coming
  h.ok(0, { BHP: { plans: 1 } });
  assert.deepEqual(await row, { BHP: { plans: 1 } });
  await h.ensureDetail();                        // and one opened later
  assert.equal(h.calls.length, 1, "the file was downloaded twice");
});

test("S: a warm-up that fails says nothing, and the row that needs the plans asks again", async () => {
  const h = detailHarness();
  let loud = null;
  const on = (e) => { loud = e; };
  process.on("unhandledRejection", on);
  warmer(h)();
  h.calls[0].d.rej(new Error("offline"));
  await tick(); await tick();
  process.off("unhandledRejection", on);
  assert.equal(loud, null, "an uncaught error on a page nobody touched");
  h.ensureDetail().catch(() => {});
  assert.equal(h.calls.length, 2, "the row was handed the failed read");
});

test("S: Data Saver stops the warm-up and the other markets' prefetch; a browser with no such setting gets both", () => {
  const asked = (saving) => {
    const h = detailHarness(), other = [];
    warmer(h, saving)();
    new Function("state", "fetchT", "dataFile", "navigator", constSrc(APP, "saveData") + fnSrc(APP, "prefetchMarkets") + "return prefetchMarkets;")(
      { market: "asx", mode: "vivek", cache: {}, cacheAt: {} }, (u) => { other.push(u); return new Promise(() => {}); }, (m) => m, NAVI(saving))();
    return [h.calls.length, other];
  };
  assert.deepEqual(asked(undefined), [1, ["nasdaq", "crypto"]]);
  assert.deepEqual(asked(false), [1, ["nasdaq", "crypto"]]);
  assert.deepEqual(asked(true), [0, []]);
});

test("S: the warm-up is idle work at boot and after a market switch, never under ?lite", async () => {
  const boot = stmtSrc(APP, "load().then(() => {\n    // ?lite=1");
  const click = stmtSrc(APP, 'document.querySelectorAll(".market-btn").forEach((b) => b.addEventListener("click", () => {');
  for (const lite of [false, true]) {
    const idle = [], N = (name) => Object.defineProperty(() => {}, "name", { value: name });
    const landed = deferred();
    const env = { MEASURE: lite, whenIdle: (fn) => idle.push(fn.name), load: () => landed.p,
      warmDetail: N("warmDetail"), prefetchMarkets: N("prefetchMarkets"), renderSystemStatus: N("renderSystemStatus"),
      maybeOnboard: N("maybeOnboard"), loadEntryQuality: N("loadEntryQuality"), startAutoRefresh() {},
      window: { addEventListener() {} }, document: { referrer: "" }, sessionStorage: {}, performance: {} };
    new Function(...Object.keys(env), boot)(...Object.values(env));
    await tick();
    assert.deepEqual(idle, [], "nothing is asked for before the first list is in");
    landed.res(); await tick();
    assert.deepEqual(idle, lite ? [] : ["warmDetail", "prefetchMarkets", "renderSystemStatus", "maybeOnboard", "loadEntryQuality"]);

    idle.length = 0;
    const second = deferred(), on = {};
    const btn = { dataset: { market: "nasdaq" }, disabled: false, setAttribute() {},
      classList: { contains: () => false, toggle() {} }, addEventListener: (ev, fn) => { on[ev] = fn; } };
    const state = { market: "asx" };
    const env2 = Object.assign({}, env, { load: () => second.p, state, isMarket: () => true, paintTabs() {}, savePrefs() {},
      document: { querySelectorAll: () => [btn] } });
    new Function(...Object.keys(env2), click)(...Object.values(env2));
    on.click(); await tick();
    assert.equal(state.market, "nasdaq");
    assert.deepEqual(idle, [], "the new list comes first");
    second.res(); await tick();
    assert.deepEqual(idle, lite ? [] : ["warmDetail"]);
  }
});

test("S: the search box asks for the lens files on focus, once, for the market on screen", async () => {
  const line = stmtSrc(APP, 'if (searchInput) searchInput.addEventListener("focus"');
  const focus = (saving) => {
    const state = { market: "asx" }, calls = [], on = {};
    const h = new Function("state", "fetchT", "navigator", "searchInput",
      constSrc(APP, "saveData") + constSrc(APP, "isSwFallback") + constSrc(APP, "LENS_IDX_TTL_MS") +
      "const lensIdx = {}; const lensIdxP = {};" + fnSrc(APP, "loadLensIndex") + line + "return { loadLensIndex };")(
      state, (url) => { calls.push(url); return Promise.resolve({ ok: true, headers: { get: () => null }, json: async () => ({ results: [] }) }); },
      NAVI(saving), { addEventListener: (ev, fn) => { on[ev] = fn; } });
    return { state, calls, on, h };
  };
  const p = focus();
  p.on.focus();
  assert.deepEqual(p.calls, ["data/phasemap/asx/latest.json", "data/asx_spec.json"], "before a letter is typed");
  await p.h.loadLensIndex("asx"); p.on.focus(); await p.h.loadLensIndex("asx");
  assert.equal(p.calls.length, 2, "typing, or a second visit to the box, downloads nothing more");
  const s = focus(true);
  s.on.focus();
  assert.deepEqual(s.calls, [], "Data Saver: wait for a search");
});

// ---------------------------------------------------------------------------
// R9 — VivekBook memo moves forward only
// ---------------------------------------------------------------------------
test("R9: overlapping fresh reads leave the memo on the NEWER book, whatever order they land", async () => {
  const calls = [];
  const fetchStub = (url) => { const d = deferred(); calls.push(d); return d.p; };
  const seen = [];
  const VB = new Function("timedFetch", "bookSeen", constSrc(NAV, "VivekBook") + "return VivekBook;")(
    (u) => fetchStub(u), (j) => seen.push(j.v));
  const first = VB.get();
  calls[0].res({ ok: true, json: async () => ({ v: 1 }) });
  await first; await tick();
  const older = VB.get({ fresh: true });
  const newer = VB.get({ fresh: true });
  calls[2].res({ ok: true, json: async () => ({ v: 3 }) });
  await newer; await tick();
  calls[1].res({ ok: true, json: async () => ({ v: 2 }) });
  await older; await tick();
  assert.equal((await VB.get()).v, 3, "the memo went back to the older book");
  assert.deepEqual(seen, [1, 3]);
});

// ---------------------------------------------------------------------------
// S6 — palette index refresh
// ---------------------------------------------------------------------------
test("S6: the palette index rebuilds after a failed build and when old; keystrokes queue ONE render", () => {
  const f = fnSrc(NAV, "cpLoadIndex");
  assert.ok(/cpIndexOk && Date\.now\(\) - cpIndexAt < CP_INDEX_TTL_MS/.test(f));
  assert.ok(/cpIndexOk = !!\(pa && pn && pc\)/.test(f));
  assert.ok(/if \(cpIndexP === p\) cpIndexP = null/.test(f), "a settled build is kept as the promise for ever");
  assert.ok(/if \(cpRenderQueued\) return;/.test(fnSrc(NAV, "cpQueueRender")));
  assert.ok(/cpQueueRender\(\);/.test(fnSrc(NAV, "cpRender")));
});

// ---------------------------------------------------------------------------
// B18 / H1 / S5 / B7
// ---------------------------------------------------------------------------
test("B18: HELD repaints when the held SET changes, not only its size", () => {
  const body = APP.slice(APP.indexOf("async function loadBotActivity"), APP.indexOf("async function sessFetch"));
  const m = /const heldSig = (\(h\) => [^;]+);/.exec(body);
  assert.ok(m, "heldSig is gone");
  const heldSig = eval(m[1]); // eslint-disable-line no-eval
  const a = { asx: new Set(["BHP", "CBA"]) }, b = { asx: new Set(["BHP", "WES"]) };
  assert.notEqual(heldSig(a), heldSig(b), "a one-in one-out swap reads unchanged");
  assert.equal(heldSig({ asx: new Set(["CBA", "BHP"]) }), heldSig(a), "order must not matter");
});

test("B18: loadBotActivity repaints on a one-in, one-out book (same count), and not on an unchanged one", async () => {
  const renders = [];
  const state = { data: { results: [] }, heldSyms: { asx: new Set(["BHP", "CBA"]) } };
  let book = { open: [{ market: "asx", symbol: "BHP" }, { market: "asx", symbol: "WES" }] };
  // The rules read never settles: the run stops right after the HELD block.
  const readShared = (k) => (k === "book" ? Promise.resolve(book) : new Promise(() => {}));
  const run = new Function("state", "$", "readShared", "renderRows",
    fnSrc(APP, "loadBotActivity") + "return loadBotActivity;")(
    state, () => ({ innerHTML: "" }), readShared, () => renders.push(1));
  run(true); await tick(); await tick();
  assert.equal(renders.length, 1, "a one-in one-out swap left the stale HELD chips");
  run(true); await tick(); await tick();
  assert.equal(renders.length, 1, "an unchanged book repainted the list");
});

test("H1: min_rr and tp_scale come from bot_rules.json; the literals are only the fallback", () => {
  const h = new Function(constSrc(APP, "MIN_RR_FALLBACK") + "const state = {};" + fnSrc(APP, "applyPublishedRules") +
    constSrc(APP, "pubMinRR") + constSrc(APP, "pubScale") + "return { applyPublishedRules, pubMinRR, pubScale, state };")();
  assert.equal(h.pubMinRR(), 1.5);
  assert.equal(h.pubScale(true), null);
  h.applyPublishedRules({ min_rr: 2, tp_scale: { long: [0.3, 0.4, 0.2], short: "junk" } });
  assert.equal(h.pubMinRR(), 2);
  assert.deepEqual(h.pubScale(true), [0.3, 0.4, 0.2]);
  assert.equal(h.pubScale(false), null);
  h.applyPublishedRules({ min_rr: "x" });
  assert.equal(h.pubMinRR(), 2, "a junk value replaced a good one");
  const d = fnSrc(APP, "detailHtmlVivek");
  assert.ok(/const rrOk = \(r\.rr \|\| 0\) >= minRR;/.test(d) && /`R:R ≥ \$\{minRR\}`/.test(d), "the checklist retypes 1.5");
  assert.ok(!/fetchT\("\/api\/health\?max_h=4"/.test(APP), "the health threshold is retyped in the request");
});

test("S5 / B7: the size line names its currency assumption; the close is not called 'Current'", () => {
  // S5 owner ruling (2026-12-02): the account is A$, a US$ row converts it at
  // the published AUD/USD and captions the rate and its date; an A$ row does not.
  const FXSRC = read("public/js/fx.js");
  const mkFx = (pub, nowMs) => {
    const ls = {};
    const win = {};
    new Function("window", "localStorage", "fetch", FXSRC)(win,
      { getItem: (k) => ls[k] ?? null, setItem: (k, v) => { ls[k] = v; } }, async () => ({ ok: false }));
    const api = win.VivekFx;
    return { ...api, current: () => api.fxPick(pub, null, nowMs) };
  };
  const now = Date.parse("2026-12-02T20:00:00Z");
  const FX = mkFx({ audusd: 0.66, generated_at: "2026-12-02T16:25:30Z" }, now);
  const t = new Function("esc", "window", fnSrc(APP, "sizeCalcText") + "return sizeCalcText;")((s) => String(s), {});
  const us = t(10000, 1, 0.5, 10, "$", FX);
  // A$10,000 -> US$6,600; 1R = US$66; 132 units; notional US$1,320.
  assert.ok(/1R = US\$66 /.test(us), us);
  assert.ok(/<b>132<\/b> units ≈ US\$1,320 notional/.test(us), us);
  assert.ok(/of A\$10,000 acct = US\$6,600 at AUDUSD 0\.6600 \(3 Dec\)/.test(us), us);
  assert.ok(!/no FX/.test(us), "the old no-FX wording survived");
  const au = t(10000, 1, 0.5, 10, "A$", FX);
  assert.ok(/1R = A\$100 /.test(au) && /\(1% of A\$10,000 acct\)/.test(au), au);
  assert.ok(!/AUDUSD/.test(au), "an A$ row was converted");
  // A stale published rate is still used, and says so; no rate at all is the
  // config fallback, captioned as one. Neither blocks the line.
  const stale = t(10000, 1, 0.5, 10, "$", mkFx({ audusd: 0.7, generated_at: "2026-11-20T00:00:00Z" }, now));
  assert.ok(/US\$7,000 at AUDUSD 0\.7000 \(20 Nov, stale\)/.test(stale), stale);
  const none = t(10000, 1, 0.5, 10, "$", mkFx(null, now));
  assert.ok(/AUDUSD 0\.6600 \(fallback, no published rate\)/.test(none), none);
  assert.ok(/acct A\$<input class="vk-size-in" data-k="acct"/.test(APP), "the deck's account input lost its A$ label");
  assert.ok(!/dp-lbl">Current</.test(APP), "a completed-bar close is labelled Current");
  assert.ok(!/title="Now \$\{cur\}/.test(APP), "the plan axis calls the scan close 'Now'");
});

test("S5: a size line drawn at the FALLBACK rate is re-sized at the published rate once fx.json lands", async () => {
  // The line first paints synchronously (FX never blocks) at whatever
  // VivekFx.current() knows -- here nothing, so the config fallback. The
  // deck's load().then(repaintSizeLines) is what replaces it; this pins it.
  const FXSRC = read("public/js/fx.js");
  const ls = { "gbs:mysize-acct": "10000", "gbs:mysize-risk": "1" };
  const localStorage = { getItem: (k) => (k in ls ? ls[k] : null), setItem: (k, v) => { ls[k] = String(v); } };
  const answer = deferred();
  const win = {};
  new Function("window", "localStorage", "fetch", FXSRC)(win, localStorage, () => answer.p);
  const out = { innerHTML: "" };
  const wrap = { dataset: { entry: "10", stop: "9.5" }, querySelector: (s) => (s === ".vk-size-out" ? out : null) };
  const document = { querySelectorAll: (s) => (s === ".vk-size" ? [wrap] : []) };
  const state = { cur: "$" };
  const line = "if (window.VivekFx) window.VivekFx.load().then(repaintSizeLines, () => {});";
  assert.ok(APP.includes(line), "the deck no longer re-sizes its lines when the rate lands");
  const h = new Function("window", "document", "localStorage", "state", "esc", "numAttrOf",
    fnSrc(APP, "sizeCalcText") + fnSrc(APP, "repaintSizeLines") +
    "return { sizeCalcText, start: () => { " + line + " } };")(
    win, document, localStorage, state, (s) => String(s), (s) => (s == null || s === "" ? NaN : +s));
  out.innerHTML = h.sizeCalcText(10000, 1, 0.5, 10, state.cur);
  assert.ok(/AUDUSD 0\.6600 \(fallback, no published rate\)/.test(out.innerHTML), out.innerHTML);
  h.start();
  answer.res({ ok: true, json: async () => ({ audusd: 0.7, generated_at: new Date().toISOString() }) });
  for (let i = 0; i < 6; i++) await tick();
  // A$10,000 at 0.70 -> US$7,000; 1R = US$70; 140 units; notional US$1,400.
  assert.ok(/= US\$7,000 at AUDUSD 0\.7000 \(/.test(out.innerHTML), "not re-sized at the published rate: " + out.innerHTML);
  assert.ok(/1R = US\$70 /.test(out.innerHTML) && /<b>140<\/b> units/.test(out.innerHTML), out.innerHTML);
  assert.ok(!/fallback/.test(out.innerHTML), out.innerHTML);
});

// ---------------------------------------------------------------------------
// L2 — the system popover listener
// ---------------------------------------------------------------------------
test("L2: open/close via the pill N times leaves no document click listener behind", () => {
  const listeners = new Set();
  const body = { appendChild() {} };
  const document = {
    body,
    addEventListener: (t, f) => listeners.add(f),
    removeEventListener: (t, f) => listeners.delete(f),
    createElement: () => ({ setAttribute() {}, style: {}, remove() {}, contains: () => false, set innerHTML(v) {} }),
  };
  const timers = [];
  const pill = { _health: { ok: true }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; },
    getBoundingClientRect: () => ({ bottom: 0, left: 0 }) };
  const h = new Function("document", "window", "setTimeout", "esc",
    "let _sysPopover = null;" + "let _sysPopClose = null;" + fnSrc(APP, "closeSysPopover") + fnSrc(APP, "toggleSysPopover") +
    "return { toggleSysPopover };")(document, { scrollY: 0, innerWidth: 1000 }, (f) => timers.push(f), String);
  for (let i = 0; i < 5; i++) {
    h.toggleSysPopover(pill);            // open
    timers.splice(0).forEach((f) => f());
    h.toggleSysPopover(pill);            // close via the pill
  }
  assert.equal(listeners.size, 0, `${listeners.size} click listener(s) leaked`);
  assert.equal(pill.attrs["aria-expanded"], "false");
});

// ---------------------------------------------------------------------------
// B19 — the status lamp
// ---------------------------------------------------------------------------
test("B19: the lamp's first paint is neutral, not OK, and it re-polls GET-only", () => {
  const m = fnSrc(STATUS, "mount");
  assert.ok(/lampHTML\("unknown", "reading…"\)/.test(m), "the lamp says OK before any data");
  const lamp = new Function(constSrc(STATUS, "esc") + constSrc(STATUS, "LAMP") + constSrc(STATUS, "WORD") +
    fnSrc(STATUS, "lampHTML") + "return lampHTML;")();
  const html = lamp("unknown", "reading…");
  assert.ok(!/OK/.test(html), html);
  const re = fnSrc(STATUS, "relight") + fnSrc(STATUS, "startRepoll");
  assert.ok(/setInterval\(relight, REPOLL_MS\)/.test(re));
  assert.ok(/visibilitychange/.test(re) && /document\.hidden/.test(re), "the re-poll runs in hidden tabs");
  assert.ok(/loadLight\(\)\.then\(paintLamp\)/.test(re), "the re-poll reads something other than the lamp's own GETs");
  assert.ok(!/heartbeat|localStorage|sessionStorage|method/.test(re));
});

// The deck's "Systems go" pill, sliced whole. `lamp` is status.js's window.VivekHealth.
function sysPillHarness(lamp, answer) {
  const at = APP.indexOf("let _sysPopover = null;"), end = APP.indexOf("let _sysPopClose = null;");
  assert.ok(at > 0 && end > at, "the pill's block moved");
  let pill = null, made = 0;
  const asked = [];
  const document = { querySelector: () => ({ appendChild: (el) => { pill = el; made++; } }), getElementById: () => pill,
    createElement: () => ({ style: {}, setAttribute() {}, addEventListener() {} }) };
  const ready = deferred();
  const window = {};
  const run = new Function("MEASURE", "document", "window", "vbReady", "fetchT", "toggleSysPopover",
    APP.slice(at, end) + "return renderSystemStatus;")(false, document, window, ready.p,
    (url) => { asked.push(url); return Promise.resolve(answer); }, () => {});
  // the deferred scripts have run: nav.js, and status.js where the page has it
  const loaded = () => { if (lamp) window.VivekHealth = lamp; ready.res(null); };
  return { run, asked, loaded, made: () => made, text: () => (pill && !pill.hidden && (pill.style || {}).visibility !== "hidden" ? pill.textContent : null) };
}

test("the 'Systems go' pill shows the lamp's own health answer: no second request, and it moves with the lamp", async () => {
  let read = deferred(), follow = null;
  const h = sysPillHarness((f) => { follow = f; return read.p; }, null);
  h.run();                                             // the deck runs first: status.js is deferred
  await tick();
  assert.deepEqual([h.asked, h.text()], [[], null]);
  h.loaded(); await tick();
  read.res({ ok: true, status: 200, json: { ok: true, age_h: 0.4 } }); await tick();
  assert.equal(h.text(), "● Systems go");
  read = deferred();
  follow(); await tick();                              // the lamp re-reads: the pill waits for THAT answer
  assert.equal(h.text(), "● Systems go", "the pill blinked while the lamp was reading");
  read.res({ ok: false, status: 503, json: { ok: false, age_h: 5.1, max_h: 4 } }); await tick();
  assert.equal(h.text(), "● Running late");
  read = deferred(); read.res(null);                   // no answer at all
  follow(); await tick();
  assert.equal(h.text(), null, "an unreachable health check hides the pill, as before");
  read = deferred(); read.res({ ok: false, status: 500, json: { ok: false } });
  follow(); await tick();
  assert.equal(h.text(), null, "a server error is not 'Running late'");
  assert.deepEqual(h.asked, [], "the deck asked /api/health beside the lamp");
});

test("the 'Systems go' pill is one pill, even when the lamp reads again before the first answer is in", async () => {
  const first = deferred(), second = deferred();
  let read = first, follow = null;
  const h = sysPillHarness((f) => { follow = f; return read.p; }, null);
  h.loaded(); h.run(); await tick();                   // waiting for the first answer
  read = second; follow(); await tick();               // the status sheet is opened: a second read
  const good = { ok: true, status: 200, json: { ok: true, age_h: 0.4 } };
  second.res(good); await tick();
  first.res(good); await tick();
  assert.deepEqual([h.made(), h.text()], [1, "● Systems go"], "the deck shows two of them");
});

test("the 'Systems go' pill asks for itself on a page whose lamp is missing or has read nothing", async () => {
  const late = { ok: false, status: 503, json: async () => ({ ok: false, age_h: 5, max_h: 4 }) };
  for (const lamp of [null, () => null]) {
    const h = sysPillHarness(lamp, late);
    h.loaded();
    await h.run();
    assert.deepEqual([h.asked, h.text()], [["/api/health"], "● Running late"]);
  }
});

test("B19: the re-poll does nothing while the tab is hidden, one GET round once shown", async () => {
  let reads = 0;
  const doc = { hidden: true };
  const relight = new Function("document", "loadLight", "paintLamp",
    "let _repolling = false;" + fnSrc(STATUS, "relight") + "return relight;")(
    doc, () => { reads++; return Promise.resolve({}); }, () => {});
  relight();
  assert.equal(reads, 0, "a hidden tab polled /api/health");
  doc.hidden = false;
  relight(); relight();              // overlapping: one round in flight
  assert.equal(reads, 1);
  await tick(); await tick();
  relight();
  assert.equal(reads, 2, "the in-flight latch never released");
});

// ---------------------------------------------------------------------------
// B20 / D2 — update prompts
// ---------------------------------------------------------------------------
test("B20: sw-register's toast defers to telemetry's single nudge", () => {
  let nudged = 0;
  const made = [];
  const doc = { getElementById: () => null, createElement: () => { const e = { style: {}, addEventListener() {} }; made.push(e); return e; },
    body: { appendChild() {} } };
  const show = new Function("window", "document", "setTimeout", "applyUpdate", fnSrc(SWREG, "showUpdateToast") + "return showUpdateToast;")(
    { __gbsUpdateNudge: () => nudged++ }, doc, () => {}, () => {});
  show();
  assert.equal(nudged, 1);
  assert.equal(made.length, 0, "a second toast was built beside telemetry's nudge");
  assert.ok(/window\.__gbsUpdateNudge = nudge;/.test(TELE));
  assert.ok(/getElementById\("sw-toast"\)/.test(fnSrc(TELE, "nudge")), "telemetry's nudge ignores an existing sw toast");
});

test("D2: the dead reg.waiting branch is gone; returning to the tab checks for a deploy", () => {
  assert.ok(!/reg\.waiting/.test(codeOnly(SWREG)));
  assert.ok(/if \(document\.hidden\) return;[\s\S]{0,200}reg\.update\(\)/.test(SWREG));
});

// ---------------------------------------------------------------------------
// L3 / B21 — the service worker
// ---------------------------------------------------------------------------
function swHarness(online) {
  const store = new Map();
  const norm = (k) => (typeof k === "string" ? new URL(k, "https://x.test/").href : k.url);
  const cache = {
    put: async (k, res) => { store.set(norm(k), res); },
    keys: async () => [...store.keys()].map((url) => ({ url })),
    delete: async (k) => store.delete(norm(k)),
    match: async (k) => store.get(norm(k)),
  };
  const caches = { open: async () => cache, match: (k) => cache.match(k) };
  const fetch = async (req) => {
    online.n = (online.n || 0) + 1;
    if (!online.v) throw new TypeError("Failed to fetch");
    return new Response("body:" + req.url, { status: 200, headers: { "content-type": "application/json" } });
  };
  const self = { location: { origin: "https://x.test" }, addEventListener() {}, skipWaiting() {}, clients: { claim() {} } };
  const api = new Function("self", "caches", "fetch", "URL", "Response", "Headers",
    SW + "\nreturn { networkFirst, cacheFirst, keyOf };")(self, caches, fetch, URL, Response, Headers);
  return { ...api, store };
}
const rq = (u, mode) => ({ url: "https://x.test" + u, method: "GET", mode });

test("L3: page navigations key by PATH — one copy per page, whatever the query", async () => {
  const online = { v: true };
  const h = swHarness(online);
  await h.networkFirst(rq("/chart.html?m=asx&s=BHP", "navigate"));
  await h.networkFirst(rq("/chart.html?m=nasdaq&s=NVDA", "navigate"));
  assert.deepEqual([...h.store.keys()], ["https://x.test/chart.html"]);
  assert.equal(h.keyOf(rq("/js/app.js?v=9")).url, "https://x.test/js/app.js?v=9", "a ?v= asset lost its version key");
  assert.ok(/const CACHE = "vivek5-v15"/.test(SW), "the scheme changed: the CACHE name must move");
});

test("B21: an offline /data/ answer is marked X-SW-Fallback; a navigation is served unmarked", async () => {
  const online = { v: true };
  const h = swHarness(online);
  await h.networkFirst(rq("/data/asx_vivek.json?t=1"), true);
  await h.networkFirst(rq("/index.html", "navigate"));
  online.v = false;
  const data = await h.networkFirst(rq("/data/asx_vivek.json?t=2"), true);
  assert.equal(data.headers.get("X-SW-Fallback"), "1");
  assert.equal(await data.text(), "body:https://x.test/data/asx_vivek.json?t=1");
  const page = await h.networkFirst(rq("/index.html", "navigate"));
  assert.equal(page.headers.get("X-SW-Fallback"), null);
  assert.ok(/e\.respondWith\(networkFirst\(req, true\)\);/.test(SW), "the /data/ route does not ask for the mark");
});

test("L3: cacheFirst finds an unversioned asset under its PATH key, whatever its query", async () => {
  const online = { v: true };
  const h = swHarness(online);
  await h.cacheFirst(rq("/icons/x.png?a=1"));
  assert.equal(online.n, 1);
  const hit = await h.cacheFirst(rq("/icons/x.png?a=2"));
  assert.ok(hit, "no answer");
  assert.equal(online.n, 1, "the cached icon missed and went to the network");
  assert.equal(await hit.text(), "body:https://x.test/icons/x.png?a=1");
});

test("B21: index.html's head-start preload refuses the SW's offline copy (X-SW-Fallback)", () => {
  const html = read("public/index.html");
  const at = html.indexOf("window.__scanPreload = {");
  assert.ok(at > 0, "the preload is gone");
  const pre = html.slice(at, html.indexOf("};", at));
  assert.ok(/r\.ok && r\.headers\.get\("X-SW-Fallback"\) !== "1" \? r\.json\(\) : null/.test(pre),
    "the preload consumes an offline copy as a fresh scan");
});

// ---------------------------------------------------------------------------
// A test awaiting a promise that never settles would let node exit 0 with the
// queue half run — exactly what a broken abort produces. Unfinished = red.
let finished = false;
process.on("exit", () => {
  if (!finished) { console.error("FAIL  the deck race tests did not finish (a promise never settled)"); process.exitCode = 1; }
});
(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("PASS  " + n); }
    catch (e) { failed++; console.error("FAIL  " + n + "\n      " + (e && e.stack || e)); }
  }
  finished = true;
  if (failed) { console.error(`\n${failed} of ${passed + failed} deck race tests FAILED`); process.exit(1); }
  console.log(`\nALL ${passed} deck race tests passed`);
})();
