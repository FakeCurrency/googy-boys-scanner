/* The lens pages' audit fixes (2026-12-02) — Momentum, Specs, PhaseMap's
 * shared helpers, Ignition, Sectors, Alerts and the System page's backtest.
 *
 * Every check runs the SHIPPED file: whole pages are booted under a stub DOM
 * (new Function, one realm, per the repo's JS-suite rule) and single helpers
 * are sliced out of the source by the parser. Display only — nothing here
 * touches a scan output, a grade, a gate or a bot trade.
 *
 *   R4   Momentum: a market switch drops the old market's rows at once.
 *   R6   Specs: a grade / sort / search tap during a switch draws no old row.
 *   R14  read-aloud: a cancelled utterance's late onend keeps the new state.
 *   B25  Sectors: a render fault is not reported as a connection problem.
 *   B26  Sectors: an unmapped sector is not double-escaped or repeated.
 *   B27  Momentum: a hidden RULE A/B filter falls back to ALL.
 *   B28  Alerts: an alert with no reference price crosses EITHER way.
 *   D4   Specs: the status dot says loading / current / stale / failed.
 *   L5   Sectors: only an event still to come is "next".
 *   S8   every fetch on these pages carries a timeout.
 *   S9   a FAILED backtest read is retried, not cached as absent.
 *   F4   fmtTurnover never prints "$0k".
 *   cmpNullLast: the owner's canonical null-last sort, verbatim, in every
 *        file that sorts a list.
 */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();

const JS = (f) => fs.readFileSync(path.join(__dirname, "..", "public", "js", f), "utf8");
const SHARED = JS("phasemap-shared.js");
const PM_REAL = (() => { const w = {}; new Function("window", SHARED)(w); return w.PM; })();

let checks = 0;
const ok = (c, m) => { assert.ok(c, m); checks++; };
const eq = (a, b, m) => { assert.strictEqual(a, b, m); checks++; };
const settle = () => new Promise((r) => setImmediate(r));

// The parser decides where a declaration ends.
function fnSrc(src, name) {
  let at = src.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no function ${name}()`);
  if (src.slice(Math.max(0, at - 6), at) === "async ") at -= 6;
  for (let i = src.indexOf("}", at); i > 0; i = src.indexOf("}", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(`return (${cand});`); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error(`could not slice ${name}()`);
}
function constSrc(src, name) {
  const at = src.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `no const ${name}`);
  const start = src.indexOf("=", at) + 1;
  for (let i = src.indexOf(";", start); i > 0; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(start, i).trim();
    try { new Function(`return (${cand});`); return `const ${name} = ${cand};\n`; } catch (_) { /* keep walking */ }
  }
  throw new Error(`could not slice const ${name}`);
}

const QUEUE = [];
const test = (name, fn) => QUEUE.push([name, fn]);

/* ── the canonical null-last sort, in every file that sorts a list ──────── */
const CANON_FN = `function cmpNullLast(a, b, dir) {
    const ma = isMissingSortVal(a), mb = isMissingSortVal(b);
    if (ma || mb) return ma === mb ? 0 : ma ? 1 : -1;
    if (typeof a === "number" && typeof b === "number") return dir * (a - b);
    return dir * String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
  }`;
const CANON_MISSING = 'const isMissingSortVal = (v) => v == null || v === "" || (typeof v === "number" && !Number.isFinite(v));';
const SORTING = ["phasemap.js", "specs.js", "ignition.js", "sectors.js", "alerts.js"];
const UTIL_SRC = require("./_vivek_util.js").UTIL_SRC;

test("cmpNullLast is the owner's helper, verbatim, and missing values sort last both ways", () => {
  // ONE copy, in js/util.js; every sorting file takes it from there.
  ok(UTIL_SRC.includes(CANON_FN), "util.js: cmpNullLast is not the canonical helper");
  ok(UTIL_SRC.includes(CANON_MISSING), "util.js: isMissingSortVal is not the canonical helper");
  eq((UTIL_SRC.match(/function cmpNullLast\(/g) || []).length, 1, "one definition");
  for (const f of SORTING) {
    const src = JS(f);
    ok(/const \{ cmpNullLast \} = VivekUtil;/.test(src), `${f}: cmpNullLast is not taken from VivekUtil`);
    ok(!/function cmpNullLast\(/.test(src) && !/const isMissingSortVal/.test(src), `${f}: a private copy is back`);
    const cmp = VivekUtil.cmpNullLast;
    const vals = [3, null, 10, NaN, "", undefined, 1];
    const asc = vals.slice().sort((a, b) => cmp(a, b, 1));
    const desc = vals.slice().sort((a, b) => cmp(a, b, -1));
    eq(JSON.stringify(asc.slice(0, 3)), "[1,3,10]", `${f}: ascending numbers first`);
    eq(JSON.stringify(desc.slice(0, 3)), "[10,3,1]", `${f}: descending numbers first`);
    ok(asc.slice(3).every((v) => v == null || v === "" || Number.isNaN(v)), `${f}: missing values last (asc)`);
    ok(desc.slice(3).every((v) => v == null || v === "" || Number.isNaN(v)), `${f}: missing values last (desc)`);
  }
  // no column sort is done by sort-then-reverse any more in these files
  for (const f of ["phasemap.js", "specs.js", "ignition.js", "sectors.js"]) {
    ok(!/\.sort\([^)]*\)\s*\.reverse\(\)/.test(JS(f)), `${f}: a sort-then-reverse remains`);
  }
});

/* ── F4 / R14 / fetchTimeout (phasemap-shared.js) ────────────────────────── */
test("F4: fmtTurnover prints whole dollars under $1k, never $0k, and a dash for junk", () => {
  eq(PM_REAL.fmtTurnover(320), "$320");
  eq(PM_REAL.fmtTurnover(0), "$0");
  eq(PM_REAL.fmtTurnover(999.4), "$999");
  eq(PM_REAL.fmtTurnover(999.6), "$1k");
  eq(PM_REAL.fmtTurnover(250000), "$250k");
  eq(PM_REAL.fmtTurnover(3.2e6), "$3.2M");
  eq(PM_REAL.fmtTurnover(NaN), "—");
  eq(PM_REAL.fmtTurnover(null), "—");
});

test("R14: a cancelled utterance's late onend does not wipe the new button's state", () => {
  const spoken = [];
  const synth = { speaking: false, pending: false,
    cancel() { this.speaking = false; }, speak(u) { spoken.push(u); this.speaking = true; } };
  const win = { speechSynthesis: synth };
  function SpeechSynthesisUtterance(t) { this.text = t; }
  const PM = new Function("window", "SpeechSynthesisUtterance", SHARED + "\nreturn window.PM;")(
    win, SpeechSynthesisUtterance);
  const btn = () => { const c = new Set(); return { c, classList: { add: (x) => c.add(x), remove: (x) => c.delete(x) } }; };
  const b1 = btn(), b2 = btn();
  PM.toggleSpeak(b1, "one");
  PM.toggleSpeak(b2, "two");              // cancels "one", starts "two"
  spoken[0].onend();                       // the cancelled utterance's ASYNC onend lands now
  ok(b2.c.has("is-speaking"), "the new button keeps its speaking mark");
  ok(!b1.c.has("is-speaking"), "the old button is cleared");
  PM.toggleSpeak(b2, "two");              // a second tap must STOP, not restart
  eq(spoken.length, 2, "the second tap on the speaking button stopped it (no third utterance)");
  ok(!b2.c.has("is-speaking"), "and cleared its mark");
  PM.toggleSpeak(b1, "one again");
  PM.stopSpeak();
  ok(!b1.c.has("is-speaking") && synth.speaking === false, "stopSpeak ends any reading");
});

test("fetchTimeout keeps a caller's abort signal (a market switch) beside its timeout", async () => {
  const seen = [];
  const fetch = (url, o) => { seen.push(o); return new Promise(() => {}); };
  const PM = new Function("window", "fetch", SHARED + "\nreturn window.PM;")({}, fetch);
  const c = new AbortController();
  PM.fetchTimeout("data/x.json", { cache: "no-cache", signal: c.signal }, 5000);
  const sig = seen[0].signal;
  ok(sig, "a signal is passed");
  eq(seen[0].cache, "no-cache", "caller opts survive");
  ok(!sig.aborted, "not aborted yet");
  c.abort();
  await settle();
  ok(sig.aborted, "aborting the caller's signal aborts the fetch (it used to be overwritten)");
  // a short timeout still fires with an outer signal present
  PM.fetchTimeout("data/y.json", { signal: new AbortController().signal }, 20);
  await new Promise((r) => setTimeout(r, 60));
  ok(seen[1].signal.aborted, "the timeout still aborts when the caller passed a signal");
});

/* ── Momentum (R4, B27, S9) ──────────────────────────────────────────────── */
function bootMomentum(respond) {
  const els = {};
  const el = (id) => (els[id] = els[id] || { id, textContent: "", innerHTML: "", className: "", title: "",
    hidden: false, listeners: {}, addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); } });
  const buttons = ["asx", "nasdaq", "crypto"].map((m) => ({ dataset: { market: m }, classList: { toggle() {} },
    setAttribute() {}, closest() { return this; } }));
  const document = { readyState: "complete", getElementById: el,
    querySelectorAll: (s) => (s === "#mo-market .market-btn" ? buttons : []),
    addEventListener() {} };
  const calls = [];
  const fetchTimeout = (url, o) => { calls.push({ url, o }); return respond(url, o); };
  const PM = { esc: PM_REAL.esc, fmtPrice: PM_REAL.fmtPrice, fmtTurnover: PM_REAL.fmtTurnover,
    fmtMelb: (x) => String(x), loadFailKind: PM_REAL.loadFailKind, retryHTML: PM_REAL.retryHTML, fetchTimeout };
  const timers = [];
  const loc = { search: "?m=asx", href: "https://x/momentum.html?m=asx" };
  new Function("document", "PM", "location", "history", "URL", "setTimeout", JS("momentum.js"))(
    document, PM, loc, { replaceState() {} }, URL, (fn, ms) => timers.push({ fn, ms }));
  const clickMarket = (m) => el("mo-market").listeners.click[0]({ target: buttons.find((b) => b.dataset.market === m) });
  const clickPill = (k) => el("mo-pills").listeners.click[0]({ target: { closest: () => ({ dataset: { pill: k } }) } });
  return { els: el, calls, timers, clickMarket, clickPill };
}
const res200 = (body) => Promise.resolve({ ok: true, status: 200, json: async () => body });
const res = (status) => Promise.resolve({ ok: false, status, json: async () => null });

test("R4: a Momentum market switch drops the old rows at once and aborts the old fetch", async () => {
  const pend = {};
  const app = bootMomentum((url, o) => {
    if (url.includes("_backtest")) return res(404);
    return new Promise((r) => { pend[url] = r; });
  });
  pend["data/momentum/asx.json"]({ ok: true, json: async () => ({ mode: "A", results: [{ symbol: "BHP.AX", rule_a: true }] }) });
  await settle(); await settle();
  ok(app.els("mo-list").innerHTML.includes("BHP.AX"), "ASX rows drawn");
  app.clickMarket("crypto");
  const list = app.els("mo-list").innerHTML;
  ok(!list.includes("BHP.AX"), "the switch drops the ASX rows before crypto lands (no chart.html?s=BHP.AX&m=crypto)");
  ok(/Loading/.test(list), "and says it is loading");
  const asxCall = app.calls.find((c) => c.url === "data/momentum/asx.json");
  ok(asxCall.o.signal, "the load carries an abort signal");
  app.clickMarket("nasdaq");
  const cryptoCall = app.calls.find((c) => c.url === "data/momentum/crypto.json");
  ok(cryptoCall.o.signal.aborted, "the superseded crypto load is aborted");
  pend["data/momentum/crypto.json"]({ ok: true, json: async () => ({ mode: "A", results: [{ symbol: "BTC", rule_a: true }] }) });
  await settle(); await settle();
  ok(!app.els("mo-list").innerHTML.includes("BTC"), "its late reply never paints under NASDAQ");
});

test("R4: an older reply of the SAME market (asx -> nasdaq -> asx) never paints over the newer", async () => {
  const pend = [];
  const app = bootMomentum((url) => (url.includes("_backtest") ? res(404)
    : new Promise((r) => pend.push({ url, r }))));
  app.clickMarket("nasdaq");
  app.clickMarket("asx");
  const asx = pend.filter((p) => p.url === "data/momentum/asx.json");
  eq(asx.length, 2, "two ASX loads");
  asx[1].r({ ok: true, json: async () => ({ mode: "A", results: [{ symbol: "NEWER", rule_a: true }] }) });
  await settle(); await settle();
  asx[0].r({ ok: true, json: async () => ({ mode: "A", results: [{ symbol: "OLDER", rule_a: true }] }) });
  await settle(); await settle();
  const list = app.els("mo-list").innerHTML;
  ok(list.includes("NEWER") && !list.includes("OLDER"), "the superseded ASX reply is dropped");
});

test("B27: a RULE B filter picked on a mode-B market falls back to ALL on a mode-A one", async () => {
  const files = {
    "data/momentum/asx.json": { mode: "B", results: [{ symbol: "AAA", rule_b: true }, { symbol: "BBB", rule_a: true }] },
    "data/momentum/nasdaq.json": { mode: "A", results: [{ symbol: "NQ1", rule_a: true }] },
  };
  const app = bootMomentum((url) => (files[url] ? res200(files[url]) : res(404)));
  await settle(); await settle();
  app.clickPill("b");
  ok(app.els("mo-list").innerHTML.includes("AAA") && !app.els("mo-list").innerHTML.includes("BBB"), "RULE B filters");
  app.clickMarket("nasdaq");
  await settle(); await settle();
  ok(app.els("mo-list").innerHTML.includes("NQ1"), "mode A lists its rows, not 'No name matches this filter.'");
  ok(/data-pill="all"[^>]*aria-pressed="true"/.test(app.els("mo-pills").innerHTML), "and ALL is the lit pill");
});

test("S9: a FAILED Momentum backtest read is retried; a 404 is absent for good", async () => {
  let n = 0;
  const app = bootMomentum((url) => {
    if (url.includes("_backtest")) { n++; return n === 1 ? Promise.reject(new TypeError("Failed to fetch")) : res(404); }
    return res200({ mode: "A", results: [] });
  });
  await settle(); await settle();
  eq(app.timers.length, 1, "a dropped backtest read queues one retry");
  app.timers[0].fn();
  await settle(); await settle();
  eq(n, 2, "the retry re-reads the backtest");
  eq(app.timers.length, 1, "a 404 is not retried");
});

test("S9: a 5xx Momentum backtest read is retried, not cached as absent", async () => {
  let n = 0;
  const app = bootMomentum((url) => {
    if (url.includes("_backtest")) { n++; return n === 1 ? res(503) : res(404); }
    return res200({ mode: "A", results: [] });
  });
  await settle(); await settle();
  eq(app.timers.length, 1, "a 503 backtest read queues one retry");
  app.timers[0].fn();
  await settle(); await settle();
  eq(n, 2, "the retry re-reads the backtest");
});

/* ── Specs (R6, D4, null-last sort) ──────────────────────────────────────── */
function bootSpecs(respond, opts = {}) {
  const els = {};
  const mk = (name) => ({ name, textContent: "", innerHTML: "", className: "", title: "", hidden: false,
    dataset: {}, listeners: {}, disabled: false,
    classList: { toggle() {}, add() {}, remove() {} }, setAttribute() {},
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    querySelector: () => null, querySelectorAll: () => [] });
  const el = (sel) => (els[sel] = els[sel] || mk(sel));
  const group = (sel, key, vals) => vals.map((v) => { const b = mk(`${sel}-${v}`); b.dataset[key] = v; return b; });
  const markets = group("mkt", "market", ["asx", "nasdaq"]);
  const grades = group("grade", "grade", ["all", "A+", "A", "B"]);
  const sorts = group("sort", "sort", ["default", "spike", "rr", "price"]);
  const document = {
    querySelector: (s) => el(s),
    querySelectorAll: (s) => (s === "#sp-market .market-btn" ? markets : s === "#sp-grade-filter .seg-btn" ? grades
      : s === "#sp-sort-filter .seg-btn" ? sorts : []),
    getElementById: (id) => el("#" + id),
  };
  const store = new Map(Object.entries(opts.store || {}));
  const localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
  const PM = { ...PM_REAL, fmtMelb: (x) => String(x), fetchTimeout: respond,
    loadConfluence: opts.loadConfluence || (() => Promise.resolve({ of: () => null, all: () => [] })),
    staleBadgeHTML: opts.staleBadgeHTML || (() => "") };
  new Function("document", "localStorage", "PM", JS("specs.js"))(document, localStorage, PM);
  const tap = (list, v, key) => list.find((b) => b.dataset[key] === v).listeners.click[0]();
  return { el, tapMarket: (m) => tap(markets, m, "market"), tapGrade: (g) => tap(grades, g, "grade"),
    tapSort: (s) => tap(sorts, s, "sort"), search: (q) => el("#sp-search").listeners.input[0]({ target: { value: q } }) };
}
const specRow = (symbol, grade, extra) => Object.assign({ symbol, name: symbol, grade, score: 5, score_max: 9,
  rr: 2, spike_ratio: 3, price: 0.2, entry: 0.2, stop: 0.18, target: 0.3 }, extra || {});

test("Specs: Multi-lens says its files are loading, or which it could not load, never a 0 for 'not known'", async () => {
  const rows = { ok: true, json: async () => ({ generated_at: "2026-12-01T07:00:00Z", results: [specRow("AAA", "A"), specRow("BBB", "B")] }) };
  const boot = async (confl) => {
    const app = bootSpecs((url) => Promise.resolve(url.includes("_spec.json") ? rows : { ok: false, status: 404 }),
      { loadConfluence: () => confl });
    await new Promise((r) => setTimeout(r, 0));
    const pill = () => (/Multi-lens(?: <b>([^<]*)<\/b>)?/.exec(app.el("#sp-pills").innerHTML) || [])[1];
    return { pill, list: () => app.el("#sp-list").innerHTML, app };
  };
  const lens = (missing, on) => Promise.resolve({ missing, of: (t) => (t === on ? { side: "long", lenses: ["VIVEK", "SPECS"], count: 2 } : null), all: () => [] });
  eq((await boot(new Promise(() => {}))).pill(), "…", "still coming");
  eq((await boot(lens([]))).pill(), "0", "every file read");
  eq((await boot(lens(["PhaseMap"]))).pill(), "–", "one not read and nothing found");
  eq((await boot(lens(["PhaseMap"], "AAA"))).pill(), "1+", "one not read: what was found is a floor");
  const src = JS("specs.js");
  ok(/Couldn't load \$\{lost\}/.test(src) && /Loading the lens files…/.test(src), "the empty list names the file, or says loading");
});

test("R6 + D4: a Specs grade/sort/search tap during a switch draws no old row; the dot follows the load", async () => {
  const pend = {};
  const app = bootSpecs((url) => (url.includes("_spec.json")
    ? new Promise((r, j) => { pend[url] = { r, j }; }) : res(404)));
  eq(app.el("#sp-dot").className, "deck-dot sync", "loading: the dot syncs");
  pend["data/asx_spec.json"].r({ ok: true, json: async () => ({ generated_at: "2026-12-01T07:00:00Z",
    results: [specRow("ASXA", "A+")] }) });
  await settle(); await settle();
  ok(app.el("#sp-list").innerHTML.includes("m=asx&s=ASXA"), "ASX rows drawn");
  eq(app.el("#sp-dot").className, "deck-dot is-fresh", "a current file: fresh dot");
  app.tapMarket("nasdaq");
  app.tapGrade("A+");
  app.tapSort("rr");
  app.search("AS");
  ok(!app.el("#sp-list").innerHTML.includes("ASXA"), "no ASX row redrawn during the NASDAQ load (no m=nasdaq&s=ASXA)");
  ok(/Loading the NASDAQ/.test(app.el("#sp-list").innerHTML), "the list says NASDAQ is loading");
  ok(!/<b>1<\/b>/.test(app.el("#sp-pills").innerHTML), "the pill counts are not ASX's");
  ok(/<b>…<\/b>/.test(app.el("#sp-pills").innerHTML), "while loading the counts read \u2026");
  pend["data/nasdaq_spec.json"].j(new Error("HTTP 503"));
  await settle(); await settle();
  eq(app.el("#sp-dot").className, "deck-dot warn", "a failed load: warn dot");
  ok(!/…/.test(app.el("#sp-pills").innerHTML),
    "a FAILED load drops the counts (no loading \u2026 under the retry line)");
});

test("R6: an older Specs reply of the SAME market (asx -> nasdaq -> asx) is dropped", async () => {
  const pend = [];
  const app = bootSpecs((url) => (url.includes("_spec.json") ? new Promise((r) => pend.push({ url, r })) : res(404)));
  app.tapMarket("nasdaq");
  app.tapMarket("asx");
  const asx = pend.filter((p) => p.url === "data/asx_spec.json");
  eq(asx.length, 2, "two ASX loads");
  asx[1].r({ ok: true, json: async () => ({ generated_at: "x", results: [specRow("NEWER", "A")] }) });
  await settle(); await settle();
  asx[0].r({ ok: true, json: async () => ({ generated_at: "x", results: [specRow("OLDER", "A")] }) });
  await settle(); await settle();
  const list = app.el("#sp-list").innerHTML;
  ok(list.includes("NEWER") && !list.includes("OLDER"), "the superseded ASX reply is dropped");
});

test("D4: a stale Specs file shows the stale dot", async () => {
  const app = bootSpecs((url) => (url.includes("_spec.json")
    ? res200({ generated_at: "2026-01-01T00:00:00Z", results: [] }) : res(404)),
  { staleBadgeHTML: () => " <span>OLD</span>" });
  await settle(); await settle();
  eq(app.el("#sp-dot").className, "deck-dot is-stale warn");
});

/* COVERAGE (22 Dec 2026). The ASX file read "1,184 of 2,064 downloaded" beside
 * a green dot: the dot followed staleness alone, while Momentum's went amber
 * at 1,848 of 2,064. The publisher's two numbers (scanner/spec_run.py) are the
 * names Yahoo answered for and the WHOLE ASX list, not the sub-$0.50 names,
 * so a short night is partial coverage and is said the way Momentum says it.
 * The words claim only what the file says: the names left over "returned no
 * bars" that night (on a throttled night they are names that do trade, so
 * never "have no bars"), and bars an earlier run saved are "saved", never
 * "older" (on a weekend run they can end on the same last bar). */
test("Specs coverage(): counts, one sentence when the download was short, never a percentage", () => {
  const coverage = new Function(`return (${fnSrc(JS("specs.js"), "coverage")});`)();
  const thin = coverage({ universe_size: 2064, downloaded: 1184 });
  eq(thin.line, "1,184 of 2,064 downloaded", "the 22 Dec file: downloaded of the whole list, in counts");
  ok(thin.partial, "1,184 of 2,064 is partial");
  eq(thin.note, "This screen covers 1,184 of 2,064 names; the other 880 returned no bars.",
    "the gap is counted and said in words");
  eq((thin.note.match(/\. /g) || []).length, 0, "one sentence");

  // names screened off the bars an earlier run saved are covered, and said to be on saved bars
  const kept = coverage({ universe_size: 2064, downloaded: 1184, cached: 666 });
  eq(kept.note, "This screen covers 1,850 of 2,064 names, 666 on saved bars; the other 214 returned no bars.",
    "only the names with no bars at all are missing");
  ok(kept.partial, "214 names short is still partial");
  eq(kept.line, thin.line, "the header line is the night's download, the same length as it always was");

  const none = coverage({ universe_size: 2064, downloaded: 1850, cached: 0 });
  eq(none.note, "This screen covers 1,850 of 2,064 names; the other 214 returned no bars.",
    "nothing screened off saved bars: nothing said about them");
  for (const bad of [-5, NaN, "12", null])
    eq(coverage({ universe_size: 2064, downloaded: 1850, cached: bad }).note, none.note,
      `a kept count that is not a positive number (${bad}) adds nothing`);
  eq(coverage({ universe_size: 3, downloaded: 2 }).note, "This screen covers 2 of 3 names; the other 1 returned no bars.",
    "one name short reads as one");

  const full = coverage({ universe_size: 1406, downloaded: 1406, cached: 0 });
  ok(!full.partial && full.note === "" && full.line === "1,406 of 1,406 downloaded",
    "a full download: its denominator, no sentence, no amber dot");
  // the dot's title says the DOWNLOAD fell short, so a whole-list download is
  // green whatever else the file counts
  for (const whole of [{ universe_size: 10, downloaded: 10, cached: 2 }, { universe_size: 10, downloaded: 11 }]) {
    const c = coverage(whole);
    ok(!c.partial && c.note === "", `the whole list downloaded is never amber: ${JSON.stringify(whole)}`);
  }
  // Saved bars filled every gap: every name is covered, but the header still
  // reads "7 of 10 downloaded", and a green dot beside a short count with no
  // words was the finding itself. Amber, and the sentence says where the
  // other three came from.
  const filled = coverage({ universe_size: 10, downloaded: 7, cached: 3 });
  eq(filled.line, "7 of 10 downloaded", "the header line is still the night's own download");
  eq(filled.note, "This screen covers all 10 names, 3 on saved bars.", "covered, and said to be on saved bars");
  ok(filled.partial, "a short download is amber even when saved bars filled the gap");
  const over = coverage({ universe_size: 10, downloaded: 9, cached: 3 });
  eq(over.note, "This screen covers all 10 names, 3 on saved bars.",
    "counts that overlap never print more names than the list holds, or a negative gap");
  for (const c of [thin, kept, none, filled, over])
    ok(c.partial === (c.note !== ""), "the dot is amber exactly when there is a sentence to read");
  for (const c of [thin, kept, none, filled])
    ok(!/\bolder\b|\bhave no\b|\bhas no\b/.test(c.note), `no claim the file cannot back: ${c.note}`);

  const older = coverage({ universe_size: 1924 });
  ok(older.line === "universe 1,924" && !older.partial && older.note === "",
    "an older file: the universe size named as what it is, no claim about how many were screened");
  eq(coverage({ downloaded: 60 }).line, "60 downloaded", "no universe: no invented ratio");
  ok(coverage({}).line === "" && !coverage({}).partial, "no counts: nothing claimed");
  ok(coverage(undefined).line === "" && coverage(null).note === "", "no file at all is survivable");
  ok(!coverage({ universe_size: 2064, downloaded: NaN }).partial, "a count that is not a number is no count");
  for (const c of [thin, kept, none, full, filled, older])
    ok(!/%/.test(c.line + c.note), "never a percentage");
  // The row is reserved two lines tall on a phone while the file loads
  // (phasemap.css .sp-cover.is-wait), and the narrowest phone sets the
  // limit. Measured on the page at 320px (22 Dec 2026): sentences of this
  // shape took two lines at 92 to 95 characters and three at 96, which
  // would move the list when it landed. Where a line breaks depends on the
  // words, so the count is a guide with a little room, not the exact edge.
  // The longest real case is 92 characters: the publisher writes no file
  // under half the list (SPEC_MIN_COVERAGE), so on a list of about 2,000
  // the saved count and the gap are never both in the thousands.
  for (const big of [{ universe_size: 2064, downloaded: 1050, cached: 1000 }, { universe_size: 2064, downloaded: 1040, cached: 10 }]) {
    const longest = coverage(big).note;
    ok(longest.length <= 94, `the sentence stays within two phone lines (${longest.length} characters): ${longest}`);
  }
});

test("Specs: a current file that screened part of the market is amber and says so in words; a full one is green", async () => {
  const file = (extra) => ({ generated_at: "2026-12-22T05:11:28+11:00", results: [specRow("PEB", "A+")], ...extra });
  const pend = {};
  const app = bootSpecs((url) => (url.includes("_spec.json")
    ? new Promise((r, j) => { pend[url] = { r, j }; }) : res(404)));
  const dot = app.el("#sp-dot"), cover = app.el("#sp-cover");
  ok(cover.hidden === false && cover.className === "sp-cover is-wait" && cover.textContent === "",
    "loading: the row is kept, empty, at its reserved height");
  pend["data/asx_spec.json"].r({ ok: true, json: async () => file({ universe_size: 2064, downloaded: 1184 }) });
  await settle(); await settle();
  eq(dot.className, "deck-dot is-partial warn", "1,184 of 2,064: the dot is amber, not the green it was");
  ok(/download did not cover the whole market/.test(dot.title), `the dot's title says why: ${dot.title}`);
  ok(app.el("#sp-sub").innerHTML.includes("1,184 of 2,064 downloaded"), "the header keeps its counts");
  eq(cover.textContent, "This screen covers 1,184 of 2,064 names; the other 880 returned no bars.",
    "the sentence is under the pills");
  ok(cover.hidden === false && cover.className === "sp-cover", "shown, and only as tall as its words (no reserve left on)");
  // the next load fails: the last file's count must not stay on screen
  app.tapMarket("nasdaq");
  ok(cover.textContent === "" && cover.className === "sp-cover is-wait" && cover.hidden === false,
    "a new load clears the words at once and holds the row");
  pend["data/nasdaq_spec.json"].j(new Error("HTTP 503"));
  await settle(); await settle();
  eq(dot.className, "deck-dot warn", "a failed load: warn dot");
  ok(cover.hidden === true && cover.textContent === "" && cover.className === "sp-cover",
    "and no coverage row under the retry line");

  const whole = bootSpecs((url) => (url.includes("_spec.json")
    ? res200(file({ universe_size: 1406, downloaded: 1406, cached: 0 })) : res(404)));
  await settle(); await settle();
  eq(whole.el("#sp-dot").className, "deck-dot is-fresh", "the whole list downloaded: green");
  ok(whole.el("#sp-cover").hidden === true && whole.el("#sp-cover").textContent === "", "and no row");

  // saved bars filled every gap: the header still reads a short count, so the
  // dot is not green beside it and the words say where the rest came from
  const filled = bootSpecs((url) => (url.includes("_spec.json")
    ? res200(file({ universe_size: 2064, downloaded: 1184, cached: 880 })) : res(404)));
  await settle(); await settle();
  ok(filled.el("#sp-sub").innerHTML.includes("1,184 of 2,064 downloaded"), "the header reads the night's own download");
  eq(filled.el("#sp-dot").className, "deck-dot is-partial warn", "a short download is never green, even fully back-filled");
  ok(filled.el("#sp-cover").hidden === false &&
    filled.el("#sp-cover").textContent === "This screen covers all 2,064 names, 880 on saved bars.",
    `and the row says so: ${filled.el("#sp-cover").textContent}`);

  const olderShape = bootSpecs((url) => (url.includes("_spec.json") ? res200(file({ universe_size: 1924 })) : res(404)));
  await settle(); await settle();
  eq(olderShape.el("#sp-dot").className, "deck-dot is-fresh", "a file with no download count claims no gap");
  ok(olderShape.el("#sp-cover").hidden === true, "and shows no row");

  const old = bootSpecs((url) => (url.includes("_spec.json")
    ? res200(file({ universe_size: 2064, downloaded: 1184 })) : res(404)),
  { staleBadgeHTML: () => " <span>OLD</span>" });
  await settle(); await settle();
  eq(old.el("#sp-dot").className, "deck-dot is-stale warn", "stale wins the dot, as on Momentum");
  ok(old.el("#sp-cover").hidden === false && /covers 1,184 of 2,064 names/.test(old.el("#sp-cover").textContent),
    "and the stale file's short count is still said");
});

test("Specs: the coverage row sits after the pills, a full row, reserved while loading and never left empty", () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "specs.html"), "utf8");
  const deck = html.slice(html.indexOf('id="deck"'), html.indexOf("</section>", html.indexOf('id="deck"')));
  ok(/<p class="sp-cover is-wait" id="sp-cover"><\/p>/.test(deck),
    "specs.html carries the row in the deck, holding its height from the first paint");
  ok(deck.indexOf('id="sp-cover"') > deck.indexOf('id="sp-pills"'),
    "after the pills, so landing with the data it cannot push them down");
  ok(/href="css\/phasemap\.css\?v=\d+"/.test(html), "specs.html loads the stylesheet the rules are in");
  const css = fs.readFileSync(path.join(__dirname, "..", "public", "css", "phasemap.css"), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "");
  // every rule whose selector is exactly `sel`, with the @media it sits in ("" = none)
  const rulesOf = (sel) => {
    const out = [];
    const walk = (text, media) => {
      for (let i = 0; i < text.length;) {
        const open = text.indexOf("{", i);
        if (open < 0) break;
        let depth = 0, end = open;
        for (; end < text.length; end++) {
          if (text[end] === "{") depth++;
          else if (text[end] === "}" && --depth === 0) break;
        }
        const head = text.slice(i, open).trim(), body = text.slice(open + 1, end);
        if (head.startsWith("@media")) walk(body, head);
        else if (head.split(",").map((x) => x.trim()).includes(sel)) out.push({ media, body });
        i = end + 1;
      }
    };
    walk(css, "");
    return out;
  };
  const base = rulesOf(".sp-cover");
  ok(base.length >= 1 && base.some((r) => !r.media), "the .sp-cover rule is found");
  const top = base.find((r) => !r.media).body;
  ok(/flex:\s*0 0 100%|flex-basis:\s*100%/.test(top) && !/max-width/.test(top),
    "a full row: an item beside the pills would squeeze them on a PC");
  ok(/color:\s*var\(--muted\)/.test(top), "the muted text token (contrast-gated in styles.css)");
  ok(base.every((r) => !/display\s*:/.test(r.body)), "no class-level display, so the hidden attribute still hides it");
  ok(base.every((r) => !/min-height/.test(r.body)),
    "a loaded row is only as tall as its words: the reserve is on is-wait alone, never a permanent gap");
  const wait = rulesOf(".sp-cover.is-wait");
  const h = (r) => parseFloat((/min-height:\s*([\d.]+)em/.exec(r.body) || [])[1]);
  const pc = wait.find((r) => !r.media), phone = wait.find((r) => /max-width:\s*\d+px/.test(r.media));
  ok(pc && h(pc) > 0, "while loading the row holds a line's height on a PC");
  ok(phone && h(phone) === 2 * h(pc), "and two lines on a phone, where the sentence wraps once");
  const upTo = phone ? +/max-width:\s*(\d+)px/.exec(phone.media)[1] : 0;
  ok(upTo >= 430 && upTo < 667,
    `two lines for every upright phone (to 430px) and one for a phone on its side (from 667px): ${upTo}px`);
});

test("Specs sorts: R:R high first and price low first, a row with no figure LAST either way", async () => {
  const rows = [specRow("NONE", "A", { rr: null, price: null }), specRow("LO", "A", { rr: 1.2, price: 0.4 }),
    specRow("HI", "A", { rr: 4, price: 0.05 })];
  const app = bootSpecs((url) => (url.includes("_spec.json") ? res200({ generated_at: "x", results: rows }) : res(404)));
  await settle(); await settle();
  const order = () => ["NONE", "LO", "HI"].map((s) => app.el("#sp-list").innerHTML.indexOf(`>${s}<`));
  app.tapSort("rr");
  let [none, lo, hi] = order();
  ok(hi < lo && lo < none, "R:R: HI, LO, then the row with none");
  app.tapSort("price");
  [none, lo, hi] = order();
  ok(hi < lo && lo < none, "price ascending: HI (0.05), LO (0.40), then the row with none");
});

test("Specs: the volume chip's title names the day of the spike, which is seldom the last bar", async () => {
  const boot = async (row) => {
    const app = bootSpecs((url) => (url.includes("_spec.json") ? res200({ generated_at: "x", results: [row] }) : res(404)));
    await settle(); await settle();
    return /title="(Volume[^"]*)"/.exec(app.el("#sp-list").innerHTML)[1];
  };
  const day = `${new Date().getFullYear()}-12-16`;
  eq(await boot(specRow("PEB", "A+", { spike_date: day })), `Volume vs its 20-day average, on ${PM_REAL.fmtDay(day)}`);
  eq(await boot(specRow("PEB", "A+")), "Volume vs its 20-day average", "a file without the date claims none");
});

test("Specs: a row priced off an older close than the list says so without being opened", async () => {
  const day = (d) => `${new Date().getFullYear()}-12-${d}`;
  const boot = async (file) => {
    const app = bootSpecs((url) => (url.includes("_spec.json") ? res200({ generated_at: "x", ...file }) : res(404)));
    await settle(); await settle();
    return app.el("#sp-list").innerHTML.split('<div class="row-chips">').slice(1).map((h) => h.split("</div>")[0]);
  };
  const [old, now] = await boot({ last_closed_bar: day(21),
    results: [specRow("GML", "A+", { last_bar: day(18) }), specRow("PVT", "A+", { last_bar: day(21) })] });
  ok(old.includes(">AS OF 18 DEC</span>") && old.includes("its price and levels are from 18 Dec"), old);
  ok(!now.includes("AS OF"), now);
  const [undated] = await boot({ results: [specRow("PEB", "A+")] });
  ok(!undated.includes("AS OF"), "a file without the dates claims nothing");
});

/* ── Ignition (S9, aborted reads) ────────────────────────────────────────── */
function bootIgnition(respond) {
  const calls = [];
  const fetchStub = (url, o) => { calls.push({ url, o }); return respond(url, calls.length, o); };
  const host = { hidden: true, innerHTML: "", querySelector: () => null };
  const doc = { getElementById: (id) => (id === "ignition-panel" ? host : null), addEventListener() {},
    querySelectorAll: () => [] };
  const clock = { t: Date.parse("2026-09-28T07:00:00Z") };
  const RealDate = Date;
  class FakeDate extends RealDate { constructor(...a) { super(...(a.length ? a : [clock.t])); } static now() { return clock.t; } }
  const win = { PM: { fetchTimeout: fetchStub, fmtMelb: (x) => String(x) } };
  new Function("window", "document", "fetch", "console", "setTimeout", "Date", JS("ignition.js"))(
    win, doc, fetchStub, console, () => 0, FakeDate);
  return { Ig: win.Ignition, calls, clock };
}
test("S9: a FAILED Ignition read is due again after a minute; a 404 keeps its TTL", async () => {
  let fail = true;
  const app = bootIgnition((url) => (fail ? Promise.reject(new TypeError("Failed to fetch")) : res(404)));
  app.Ig.pill("crypto", () => {});
  await settle(); await settle();
  eq(app.calls.length, 1);
  app.Ig.pill("crypto", () => {});
  eq(app.calls.length, 1, "inside the retry window: no refetch");
  app.clock.t += 61 * 1000;
  fail = false;
  app.Ig.pill("crypto", () => {});
  eq(app.calls.length, 2, "a failed read is re-read after FAIL_RETRY_MS (it was cached as absent)");
  await settle(); await settle();
  app.clock.t += 61 * 1000;
  app.Ig.pill("crypto", () => {});
  eq(app.calls.length, 2, "a 404 keeps the live TTL (5 min)");
});

test("a market switch aborts the other market's Ignition read; its late reply changes nothing", async () => {
  const pend = [];
  const app = bootIgnition((url, n, o) => new Promise((r) => pend.push({ url, r, o })));
  let ready = 0;
  app.Ig.pill("asx", () => { ready++; });
  app.Ig.sync("crypto");
  ok(pend[0].o && pend[0].o.signal && pend[0].o.signal.aborted, "the ASX read is aborted on the switch");
  pend[0].r({ ok: true, status: 200, json: async () => ({ results: [], generated_at: "x" }) });
  await settle(); await settle();
  eq(ready, 0, "the aborted read never calls the deck back");
  const info = app.Ig.pill("asx", () => {});
  eq(app.calls.length, 2, "coming back to ASX reads it afresh (nothing 'absent' was cached)");
  ok(info && info.loading, "and holds the placeholder meanwhile");
});

/* ── Sectors (B25, B26, L5, S8) ──────────────────────────────────────────── */
const SECTORS = JS("sectors.js");
function bootSectors(payload, opts = {}) {
  const els = {};
  const el = (id) => els[id] || (els[id] = { id, textContent: "", innerHTML: "", firstChild: { appendChild() {} },
    addEventListener() {} });
  const document = { getElementById: el, createElement: () => ({}), querySelectorAll: () => [] };
  const seen = [];
  const fetch = (url, o) => { seen.push(o); return opts.fail ? Promise.reject(new TypeError("Failed to fetch"))
    : Promise.resolve({ ok: true, json: async () => payload }); };
  const thrown = [];
  const st = (fn) => { try { fn(); } catch (e) { thrown.push(e); } return 0; };
  new Function("document", "fetch", "window", "setTimeout", "clearTimeout", SECTORS)(document, fetch, {}, st, () => {});
  return { el, seen, thrown };
}
test("S8 + B25: the sectors fetch has a timeout; a render fault is not called a connection problem", async () => {
  const ok1 = bootSectors({ generated_at: "2026-12-01T00:00:00Z", markets: {} });
  await settle(); await settle();
  ok(ok1.seen[0] && ok1.seen[0].signal, "the fetch carries an abort signal");
  // a payload whose rendering throws (a sector list that is not a list)
  const bad = bootSectors({ generated_at: "2026-12-01T00:00:00Z", markets: { asx: { sectors: 7 } } });
  await settle(); await settle();
  const sub = bad.el("sec-sub").textContent;
  ok(!/connection problem/.test(sub) && /page fault/.test(sub), `a render fault says what it is: ${sub}`);
  eq(bad.thrown.length, 1, "and is re-raised to window.onerror");
  const down = bootSectors(null, { fail: true });
  await settle(); await settle();
  ok(/connection problem/.test(down.el("sec-sub").innerHTML) && /Tap to retry/.test(down.el("sec-sub").innerHTML),
    "a real fetch failure keeps the connection wording, with a retry");
});

test("B26 + null-last: an unmapped sector is escaped once and not repeated; no-figure rows last", () => {
  const f = new Function(constSrc(SECTORS, "SECTOR_INFO") + constSrc(SECTORS, "esc") + constSrc(SECTORS, "fmtPct") +
    constSrc(SECTORS, "cls") + "const { cmpNullLast } = VivekUtil;" +
    fnSrc(SECTORS, "sectorsHTML") + "return sectorsHTML;")();
  const html = f([{ symbol: "OIG", name: "Oil & Gas", chg_pct: 1 }, { symbol: "NOP", name: "No print", chg_pct: null },
    { symbol: "XLK", name: "Tech", chg_pct: 2 }]);
  ok(!html.includes("&amp;amp;"), "no double escape");
  eq((html.match(/Oil &amp; Gas/g) || []).length, 1, "the unmapped name prints once");
  ok(html.indexOf(">XLK<") < html.indexOf(">OIG<") && html.indexOf(">OIG<") < html.indexOf(">NOP<"),
    "best day first, a sector with no change figure last");
  ok(!/NaN/.test(html), "no NaN bar width");
});

test("L5: only an event still to come (or just begun) is the card's next event", () => {
  const f = new Function(constSrc(SECTORS, "HAPPENING_GRACE_MS") + fnSrc(SECTORS, "stillToCome") +
    fnSrc(SECTORS, "nextEvent") + "return (m, now) => nextEvent(stillToCome(m, now));")();
  const now = Date.parse("2026-12-02T00:00:00Z");
  const m = { upcoming: [
    { when: "2026-12-01T00:00:00Z", title: "PAST", impact: "High" },
    { when: "2026-12-01T23:50:00Z", title: "JUST BEGUN", impact: "High" },
    { when: "2026-12-03T00:00:00Z", title: "NEXT", impact: "High" },
  ] };
  eq(f(m, now).title, "JUST BEGUN", "an event inside the happening-now window still shows");
  eq(f(m, now + 3600000).title, "NEXT", "past that window the card moves on");
  eq(f({ upcoming: [{ when: "2026-11-01T00:00:00Z", impact: "High" }] }, now), null, "all past: no card");
  ok(!/setInterval\(tickCountdowns, 1000\)/.test(SECTORS), "no 1 Hz interval for the page's life");
});

test("L5: a long-open page redraws the macro card once its event leaves the happening-now window", () => {
  let now = Date.parse("2026-12-02T00:00:00Z");
  const clock = { now: () => now, parse: Date.parse };
  // a stub DOM whose countdown nodes are whatever the macro hosts now hold
  const hosts = { "macro-asx": { innerHTML: "" }, "macro-us": { innerHTML: "" } };
  const nodes = () => Object.values(hosts).flatMap((h) =>
    [...h.innerHTML.matchAll(/data-countdown="([^"]+)"/g)].map((m) => ({
      getAttribute: () => m[1], textContent: "", classList: { add() {}, remove() {} } })));
  const document = { getElementById: (id) => hosts[id] || null,
    querySelectorAll: (s) => (s === "[data-countdown]" ? nodes() : []) };
  const timers = [];
  const window = {};
  const tick = new Function("document", "window", "Date", "setTimeout", "clearTimeout", "macroCardHTML", "data",
    constSrc(SECTORS, "HAPPENING_GRACE_MS") + fnSrc(SECTORS, "stillToCome") + fnSrc(SECTORS, "nextEvent") +
    "let lastData = data;\n" + fnSrc(SECTORS, "countdownText") + fnSrc(SECTORS, "tickCountdowns") +
    "return { tickCountdowns, nextEvent };");
  const data = { markets: { asx: { upcoming: [
    { when: "2026-12-01T23:31:00Z", title: "FIRST", impact: "High" },
    { when: "2026-12-03T00:00:00Z", title: "SECOND", impact: "High" },
  ] }, us: {} } };
  let api = null;
  // a stub macro card: the real nextEvent (from the sliced scope) and its countdown node
  const card = (m) => { const ev = api.nextEvent(m); return ev ? `<i data-countdown="${ev.when}">${ev.title}</i>` : ""; };
  api = tick(document, window, clock, (fn, ms) => { timers.push(ms); return 1; }, () => {}, card, data);
  hosts["macro-asx"].innerHTML = card(data.markets.asx);           // the page drew FIRST (29 min ago)
  ok(/FIRST/.test(hosts["macro-asx"].innerHTML), "FIRST shows while it is inside the window");
  api.tickCountdowns();
  ok(/FIRST/.test(hosts["macro-asx"].innerHTML), "no redraw while FIRST is still happening");
  now += 2 * 60000;                                                // 31 min past FIRST
  api.tickCountdowns();
  ok(/SECOND/.test(hosts["macro-asx"].innerHTML) && !/FIRST/.test(hosts["macro-asx"].innerHTML),
    "past the window the ticker redraws the card on the next event");
});

test("an empty calendar says when next week's events appear; a failed read shows a dash", async () => {
  const page = bootSectors({ generated_at: "2026-12-19T00:00:00Z", markets: { asx: { upcoming: [] }, us: { upcoming: null } } });
  await settle(); await settle();
  const [asx, us] = ["col-asx", "col-us"].map((id) => page.el(id).innerHTML);
  ok(/No more major events this week\. Next week\u2019s appear here from Sunday afternoon/.test(asx), asx.slice(-600));
  ok(us.includes('<li class="upc-empty">\u2014</li>') && !/No more major events/.test(us),
    "nothing was read, so the page must not call the week quiet");
});

/* ── Alerts (B28, S8) ────────────────────────────────────────────────────── */
const ALERTS = JS("alerts.js");
test("B28: an alert saved with no reference price crosses EITHER way", () => {
  const lab = new Function(fnSrc(ALERTS, "paWaitLabel") + "return paWaitLabel;")();
  eq(lab({ p: 10, ref: null }), "↕ crosses either way");
  eq(lab({ p: 10 }), "↕ crosses either way");
  eq(lab({ p: 10, ref: 8 }), "▲ crosses above");
  eq(lab({ p: 10, ref: 12 }), "▼ crosses below");
  eq(lab({ p: 10, ref: 10 }), "↕ crosses either way", "a reference AT the level crosses either way");
  ok(/setInterval\(refreshTimes, 60000\)/.test(ALERTS), "the relative times refresh once a minute");
});

test("S8: every fetch on the non-PM pages carries a timeout", () => {
  for (const f of ["alerts.js", "sectors.js", "system-backtest.js", "phasemap-insights.js"]) {
    const src = JS(f);
    ok(/const FETCH_TIMEOUT_MS = 1[2-5]000;/.test(src), `${f}: a 12-15 s timeout constant`);
    ok(/const fetchT = \(url, opts\) => fetch\(url, VivekUtil\.timedInit\(opts, FETCH_TIMEOUT_MS\)\);/.test(src),
      `${f}: fetchT is not the shared deadline (js/util.js)`);
    const bare = (src.match(/[^.\w]fetch\(/g) || []).length;
    eq(bare, 1, `${f}: the only bare fetch( is the one inside fetchT`);
  }
  for (const f of ["phasemap.js", "specs.js", "momentum.js"]) {
    ok(!/[^.\w]fetch\(/.test(JS(f)), `${f}: no bare fetch(`);
  }
  // The deadline itself, and its fallback where AbortSignal.timeout is missing.
  ok(/AbortSignal\.timeout\(t\)/.test(UTIL_SRC) && /new AbortController\(\)/.test(UTIL_SRC),
    "util.js: AbortSignal.timeout with an AbortController fallback");
});

test("S8: a failed system-backtest read ends on a retry, never on 'not published yet'", async () => {
  let html = "";
  const host = { set innerHTML(v) { html = v; }, get innerHTML() { return html; } };
  let retry = null;
  const doc = { querySelector: (s) => (s === "#sys-backtest" ? host : null),
    getElementById: (id) => (id === "bt-retry" && /bt-retry/.test(html)
      ? (retry = { addEventListener: (e, fn) => { retry.fn = fn; } }) : null) };
  let n = 0;
  const fetch = () => (++n <= 2 ? Promise.reject(new TypeError("Failed to fetch"))
    : Promise.resolve({ ok: false, status: 404, json: async () => null }));
  new Function("document", "fetch", "window", "location", JS("system-backtest.js"))(doc, fetch, {}, { hash: "" });
  await new Promise((r) => setTimeout(r, 10));
  ok(/could not be loaded/.test(html) && /Tap to retry/.test(html), `a failure says so: ${html}`);
  ok(!/published yet/.test(html), "a failed read is not 'not published yet'");
  ok(retry && retry.fn, "the retry is wired");
  retry.fn();
  await new Promise((r) => setTimeout(r, 10));
  ok(/published yet/.test(html), "the retry re-reads (now a real 404: not published yet)");
});

/* ── U1: the zone ladder's price column wraps a long band, never spills ─── */
test("U1: a sub-0.001 band breaks onto a second line instead of spilling left past the column", () => {
  const css = fs.readFileSync(path.join(__dirname, "..", "public", "css", "phasemap.css"), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter((m) => /\.pm-rung-prices\s*$/.test(m[1].trim()));
  ok(rules.length >= 1, "the .pm-rung-prices rule is found");
  ok(rules.every((m) => !/nowrap/.test(m[2])), "no .pm-rung-prices rule pins the band to one line");
  ok(rules.some((m) => /white-space:\s*normal/.test(m[2]) && /overflow-wrap:\s*anywhere/.test(m[2]) &&
    /min-width:\s*0/.test(m[2])), "the band may wrap, and the cell may shrink");
});

(async () => {
  for (const [name, fn] of QUEUE) {
    try { await fn(); console.log(`  ok  ${name}`); }
    catch (e) { console.error(`  FAIL  ${name}\n        ${e.stack || e.message}`); process.exitCode = 1; }
  }
  console.log(`pages_fixes.test.js: ${checks} checks${process.exitCode ? " — FAILED" : " passed"}`);
})();
