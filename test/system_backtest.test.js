#!/usr/bin/env node
/* The SYSTEM page's live backtest panel (public/js/system-backtest.js).
 *
 * Owner, 2026-09-20: "Every time we run a back test I want the results to be
 * seen on the HOW THE SYSTEM works page" — in the context that he trades high
 * conviction longs on live accounts off exactly this evidence.
 *
 * So the properties worth pinning are about HONESTY, not layout: a missing
 * number must read as missing rather than as zero, the sample size must always
 * be stated, and the page must not be able to drift back to hard-coded claims.
 *
 * Runs the REAL shipped file against the REAL published reports.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();

let passed = 0, failed = 0;
const Q = [];
const test = (n, f) => Q.push({ n, f });
const suite = (n) => Q.push({ s: n });
async function run() {
  for (const i of Q) {
    if (i.s) { console.log(`\n── ${i.s} ──`); continue; }
    try { await i.f(); console.log(`  ✓  ${i.n}`); passed++; }
    catch (e) { console.error(`  ✗  ${i.n}\n     ${e.message}`); failed++; }
  }
}

const ROOT = path.resolve(__dirname, "..");
const SRC = fs.readFileSync(path.join(ROOT, "public/js/system-backtest.js"), "utf8");
const readJSON = (f) => { try { return JSON.parse(fs.readFileSync(path.join(ROOT, f), "utf8")); }
                          catch (_) { return null; } };

/* Render the panel in a tiny DOM stub against whatever reports we hand it. */
function render(longonly, both) {
  let html = null;
  const el = { set innerHTML(v) { html = v; }, get innerHTML() { return html; } };
  const sandbox = {
    document: { querySelector: (s) => (s === "#sys-backtest" ? el : null) },
    fetch: (f) => Promise.resolve({
      ok: true,
      json: () => Promise.resolve(f.includes("longonly") ? longonly : both),
    }),
    Promise, JSON, Math, String, Number, Object, isFinite, console,
  };
  new Function("document", "fetch", "Promise", "JSON", "Math", "String", "Number",
               "Object", "isFinite", "console", SRC)(
    sandbox.document, sandbox.fetch, Promise, JSON, Math, String, Number, Object,
    isFinite, console);
  return new Promise((res) => setTimeout(() => res(html), 5));
}

const M = (o) => Object.assign({ n: 10, win_rate: 50, avg_r: 0.1, profit_factor: 1.2 }, o);
const REPORT = (over) => Object.assign({
  generated_at: "2026-09-20T01:02:03Z",
  params: { period: "5y", timeframes: ["1D", "3D", "1W"], limit: 600 },
  coverage: { asx: { symbols: 600, universe: 1710, sampled_pct: 35.1 } },
  results: {
    overall: M({ n: 1940 }),
    by_conviction_long: { high: M({ n: 120, win_rate: 58.3, avg_r: 0.42 }), rest: M({ n: 1820, avg_r: -0.02 }) },
    by_timeframe_long: { "1W": M(), "3D": M(), "1D": M({ avg_r: -0.04 }) },
    by_grade: { "A+": M(), A: M({ avg_r: 0 }) },
    by_entry_type_long: { reclaim: M(), retest: M(), break: M() },
  },
}, over || {});

suite("what it shows");

test("the high-conviction cohort leads, because that is what gets traded", async () => {
  const h = await render(REPORT(), null);
  assert.ok(/High conviction/.test(h));
  assert.ok(h.indexOf("High conviction") < h.indexOf("By timeframe"),
    "the traded cohort must come before the general breakdowns");
  assert.ok(/58\.3%/.test(h) && /\+0\.420/.test(h));
});

test("the cohort row names the RULE that produced it, old or new", async () => {
  // A report written before 2026-09-20 carries no conviction_rule: it must be
  // labelled as the OLD rule, never dressed as the widened one.
  const old = await render(REPORT(), null);
  assert.ok(/rule BEFORE 2026-09-20/.test(old), "an old report must say it predates the widened rule");
  const r = REPORT();
  r.results.conviction_rule = "1W reclaim/break, 3D reclaim or 1D break - armed, grade A/A+";
  r.results.by_conviction_cell_long = { "1W reclaim": M({ n: 691, avg_r: 0.299 }), "1W break": M({ n: 122 }),
                                        "3D reclaim": M({ n: 1309 }), "1D break": M({ n: 281 }) };
  const h = await render(r, null);
  assert.ok(/1W reclaim\/break, 3D reclaim or 1D break/.test(h), "the shipped rule text is printed");
  assert.ok(!/rule BEFORE 2026-09-20/.test(h));
  assert.ok(/By conviction cell/.test(h) && /\+0\.299/.test(h) && /691/.test(h), "the per-cell table renders");
  const noCells = await render(REPORT(), null);
  assert.ok(!/By conviction cell/.test(noCells), "no per-cell block when the report has none");
});

test("the long-only report leads the both-directions one", async () => {
  const h = await render(REPORT(), REPORT());
  assert.ok(h.indexOf("Long-only replay") < h.indexOf("Both directions"));
});

test("the sample size and coverage are ALWAYS stated", async () => {
  const h = await render(REPORT(), null);
  assert.ok(/600\/1710/.test(h), "coverage counts missing");
  assert.ok(/35\.1%/.test(h), "coverage share missing");
  assert.ok(/SLICE of each market/.test(h), "the panel must say it is a sample");
});

test("a thin download counts only the names whose prices came back", async () => {
  // 29 Nov 2026: Yahoo returned 23 of the 60 ASX names and the line said 60/1712 (3.5%).
  const asx = { symbols: 60, priced: 23, universe: 1712, sampled_pct: 3.5 };
  const h = await render(REPORT({ coverage: { asx } }), null);
  assert.ok(/ASX 23\/1712 \(1\.3%\) over/.test(h), h);
});

test("a market that kept its last good replay names that run", async () => {
  const kept = { symbols: 60, priced: 59, universe: 1711, kept: true };
  const sample = async (asx) => /Sample:<\/strong> (.*?) over/.exec(await render(REPORT({ coverage: { asx } }), null))[1];
  assert.equal(await sample({ ...kept, generated_at: "2026-11-22T10:11:12Z" }),
    "ASX 59/1711 (3.4%) from the 2026-11-22 run");
  assert.equal(await sample(kept), "ASX 59/1711 (3.4%) from an earlier run");
});

test("the run date is shown, so a stale report is visible as stale", async () => {
  const h = await render(REPORT(), null);
  assert.ok(/run 2026-09-20/.test(h));
});

suite("one report, one population (REFINE200 #184)");

/* Each block's tables, as {title: [n, n, ...]} — the trades column of every
 * row, read off the rendered HTML. */
function tablesOf(blockHtml) {
  const out = {};
  for (const t of blockHtml.split("<table").slice(1)) {
    const title = (/<th>([^<]*)<\/th>/.exec(t) || [])[1];
    out[title] = [...t.matchAll(/<tr><td>[\s\S]*?<\/td><td>(\d+)<\/td>/g)].map((m) => +m[1]);
  }
  return out;
}
const sum = (a) => a.reduce((x, y) => x + y, 0);
const blocksOf = (h) => {
  const at = h.indexOf("Both directions");
  return { lo: at < 0 ? h : h.slice(0, at), both: at < 0 ? "" : h.slice(at) };
};

test("the both-directions block reads the both-direction cohorts, never the *_long ones", async () => {
  const both = REPORT();
  both.results.overall = M({ n: 30 });
  both.results.by_conviction = { high: M({ n: 12 }), rest: M({ n: 18 }) };
  both.results.by_timeframe = { "1W": M({ n: 5 }), "3D": M({ n: 10 }), "1D": M({ n: 15 }) };
  both.results.by_entry_type = { reclaim: M({ n: 11 }), retest: M({ n: 9 }), break: M({ n: 10 }) };
  both.results.by_grade = { "A+": M({ n: 14 }), A: M({ n: 16 }) };
  // the *_long cohorts (REPORT's defaults) sum to something else entirely
  const t = tablesOf(blocksOf(await render(null, both)).both);
  assert.equal(sum(t["Overall"]), 30);
  for (const k of ["High conviction", "By timeframe", "By grade", "By entry trigger"])
    assert.equal(sum(t[k]), 30, `${k} sums to ${sum(t[k])}, not the block's own 30`);
});

test("the per-cell table in the both-directions block says it is longs", async () => {
  const r = REPORT();
  r.results.by_conviction_cell_long = { "1W reclaim": M({ n: 4 }) };
  const { lo, both } = blocksOf(await render(r, r));
  assert.ok(/By conviction cell</.test(lo) && !/\(longs\)/.test(lo));
  assert.ok(/By conviction cell \(longs\)/.test(both));
});

test("against the REAL reports every table sums to its own block's Overall", async () => {
  const lo = readJSON("public/data/vivek_backtest_longonly.json");
  const both = readJSON("public/data/vivek_backtest.json");
  if (!lo || !both) return;
  const blocks = blocksOf(await render(lo, both));
  for (const [name, html] of Object.entries(blocks)) {
    const t = tablesOf(html);
    const total = sum(t["Overall"]);
    for (const k of ["High conviction", "By timeframe", "By grade", "By entry trigger"])
      assert.equal(sum(t[k]), total, `${name}: ${k} sums to ${sum(t[k])}, Overall is ${total}`);
  }
});

suite("honesty under missing data");

test("a missing cohort reads as missing, never as zero", async () => {
  const r = REPORT();
  delete r.results.by_conviction_long;
  const h = await render(r, null);
  assert.ok(/predates the high-conviction cohort/.test(h));
  assert.ok(!/>0<\/td>/.test(h), "an absent cohort must not render as a 0-trade row");
});

test("a missing metric renders a dash", async () => {
  const r = REPORT();
  r.results.overall = { n: 5 };               // no win_rate / avg_r / pf
  const h = await render(r, null);
  assert.ok(/—/.test(h), "absent fields must show as a dash");
});

test("no reports at all says so rather than rendering an empty shell", async () => {
  const h = await render(null, null);
  assert.ok(/No backtest report is published yet/.test(h));
});

test("only expectancy is coloured — a 45% win rate is not a failure", async () => {
  const r = REPORT();
  r.results.by_conviction_long.high = M({ win_rate: 44.4, avg_r: 0.079 });
  const h = await render(r, null);
  assert.ok(/bt-pos[^>]*>\+0\.079/.test(h), "positive expectancy must be marked positive");
  assert.ok(!/bt-neg[^>]*>44\.4%/.test(h), "win rate must not be coloured red");
});

suite("the lazy load keeps the reader's place (UI100 review, 2026-10-20)");

/* A two-section page in stubs: #sys-backtest is the last child of section 8,
 * section 9 follows. Rendering grows the host by GROW px, which pushes section
 * 9 down unless the script scrolls by the same amount. `hostTop` is where the
 * "Loading…" line sits on a 844px-tall screen when the data lands (its top
 * third ends at 281px). */
const GROW = 2000;
function inPage({ hostTop, hash = "", fire = true, hashTo = null }) {
  let html = `<p class="bt-none">Loading the latest reports…</p>`;
  const page = { scrolledBy: 0, fetches: 0, anchorDuringSwap: null };
  const listeners = {};
  let ioCb = null;
  const root = { style: { overflowAnchor: "" } };
  const win = {
    innerHeight: 844, scrollY: 5000,
    IntersectionObserver: function (cb) { ioCb = cb; return { observe() {}, disconnect() {} }; },
    addEventListener: (t, f) => { (listeners[t] = listeners[t] || []).push(f); },
    scrollBy: (x, y) => { page.scrolledBy += y; win.scrollY += y; },
  };
  const grown = () => (html.length > 200 ? GROW : 0);
  const storage = { getBoundingClientRect: () => ({ top: hostTop + 70 + grown() - page.scrolledBy }) };
  const section = { nextElementSibling: storage, parentElement: null };
  const host = {
    nextElementSibling: null, parentElement: section,
    set innerHTML(v) { html = v; page.anchorDuringSwap = root.style.overflowAnchor; },
    get innerHTML() { return html; },
    getBoundingClientRect: () => ({ top: hostTop - page.scrolledBy }),
  };
  const doc = { querySelector: (s) => (s === "#sys-backtest" ? host : null),
                scrollingElement: root, documentElement: root };
  const loc = { hash };
  const fetchStub = (f) => {
    page.fetches++;
    return Promise.resolve({ ok: true, json: () => Promise.resolve(REPORT()) });
  };
  new Function("document", "fetch", "window", "location", SRC)(doc, fetchStub, win, loc);
  if (hashTo != null) { loc.hash = hashTo; (listeners.hashchange || []).forEach((f) => f()); }
  if (fire && ioCb) ioCb([{ isIntersecting: true }]);
  page.storageTop = () => storage.getBoundingClientRect().top;
  page.html = () => html;
  page.root = root;
  return new Promise((res) => setTimeout(() => res(page), 5));
}

test("coming back UP into section 8, the section below stays where it was", async () => {
  // the repro: a contents jump to section 9, then 200px up -- the Loading line
  // sits ~+198px down the screen when the tables land
  const p = await inPage({ hostTop: 198 });
  assert.ok(p.html().length > 200, "the tables rendered");
  assert.equal(p.scrolledBy, GROW, "the page must scroll by exactly what the tables added above section 9");
  assert.equal(p.storageTop(), 198 + 70, "section 9 must not move on screen");
  assert.equal(p.anchorDuringSwap, "none", "the browser's own anchoring is off for the swap (one adjustment, not two)");
  assert.equal(p.root.style.overflowAnchor, "", "and restored after it");
});

test("a reader who has scrolled PAST section 8 keeps their place", async () => {
  const p = await inPage({ hostTop: -400 });
  assert.equal(p.scrolledBy, GROW, "the line is above the screen: everything on it is below the host");
  const near = await inPage({ hostTop: 150 });
  assert.equal(near.scrolledBy, GROW, "the line in the top third: section 9 fills the screen under it");
});

test("with the Loading line low on the screen nothing is moved: the tables grow below what is being read", async () => {
  // scrolling down into section 8 on a slow line, or scrolled up past the
  // line and reading section 8's opening: the text above it is being read
  const p = await inPage({ hostTop: 600 });
  assert.ok(p.html().length > 200);
  assert.equal(p.scrolledBy, 0, "a reader above the host must not be scrolled");
  const edge = await inPage({ hostTop: 300 });
  assert.equal(edge.scrolledBy, 0, "below the top third the host is under what is being read");
  const below = await inPage({ hostTop: 2000 });
  assert.equal(below.scrolledBy, 0, "a host still below the screen is never compensated");
});

test("a #backtest link loads at once and leaves the section's heading where the jump put it", async () => {
  const p = await inPage({ hostTop: 400, hash: "#backtest", fire: false });
  assert.equal(p.fetches, 2, "#backtest must load the reports at page open");
  assert.equal(p.scrolledBy, 0);
  const q = await inPage({ hostTop: 100, hashTo: "#backtest", fire: false });
  assert.equal(q.fetches, 2, "a jump to #backtest must load them");
  assert.equal(q.scrolledBy, 0, "an upward contents jump to #backtest must not push its heading away");
});

test("still lazy: nothing is fetched until the section is approached", async () => {
  const p = await inPage({ hostTop: 9000, fire: false });
  assert.equal(p.fetches, 0, "the 1.8 MB of reports must not load at page open");
});

suite("the page cannot drift back to hand-typed claims");

test("the old fixed '~65% win, +0.85R' claim is gone", async () => {
  const html = fs.readFileSync(path.join(ROOT, "public/system.html"), "utf8");
  assert.ok(!/65% win/.test(html), "a hard-coded backtest number came back");
  assert.ok(!/\+0\.85R/.test(html));
});

test("the page hosts the panel and loads the script", () => {
  const html = fs.readFileSync(path.join(ROOT, "public/system.html"), "utf8");
  assert.ok(/id="sys-backtest"/.test(html));
  assert.ok(/js\/system-backtest\.js\?v=/.test(html));
});

test("it renders against the REAL published reports without throwing", async () => {
  const lo = readJSON("public/data/vivek_backtest_longonly.json");
  const both = readJSON("public/data/vivek_backtest.json");
  if (!lo && !both) return;                    // nothing committed yet — nothing to check
  const h = await render(lo, both);
  assert.ok(h && h.length > 200, "the real reports produced no panel");
  assert.ok(!/undefined|NaN/.test(h), "a real report leaked undefined/NaN into the page");
});

suite("by market, three readings (the owner's \"20 more\" #7, 2 Nov)");

/* The page with nav.js's shared loader: the card reads bot_rules.json
 * `evidence_by_market` through window.VivekBook.rules(), never a fetch. */
function renderWithRules(rules) {
  let html = null, fetches = 0;
  const el = { set innerHTML(v) { html = v; }, get innerHTML() { return html; } };
  const doc = { querySelector: (s) => (s === "#sys-backtest" ? el : null) };
  const fetchStub = (f) => { fetches++; return Promise.resolve({ ok: true, json: () => Promise.resolve(
    f.includes("longonly") ? REPORT() : f.includes("edge_summary") ? EDGE : null) }); };
  const win = { VivekBook: { rules: () => Promise.resolve(rules) } };
  new Function("document", "fetch", "window", "Promise", "JSON", "Math", "String", "Number",
               "Object", "isFinite", "console", SRC)(doc, fetchStub, win, Promise, JSON, Math, String, Number,
               Object, isFinite, console);
  return new Promise((res) => setTimeout(() => res({ html, fetches }), 5));
}
const EV = {
  asx: { backtest: { n: 128, avg_r: -0.031, period: "10y", generated_at: "2026-11-01T14:52:45Z" },
         live: { n: 40, avg_r: -0.347 } },
  nasdaq: { backtest: { n: 303, avg_r: 0.219 }, live: { n: 44, avg_r: -0.36 } },
  crypto: { backtest: { n: 115, avg_r: 0.627 }, live: { n: 0, avg_r: null } },
};
// The index column comes from the evidence pipeline's own file (the engine is
// fenced from reading it), shaped as edge_summary.json publishes it.
const EDGE = { by_market: {
  asx: { baseline_aplus: { "20": { excess: { long: { n: 35, mean: -0.0816 } } } } },
  nasdaq: { baseline_aplus: { "20": { excess: { long: { n: 107, mean: -0.021 } } } } },
} };

test("the card leads section 8 with every market's three readings, read off the rules file", async () => {
  const { html, fetches } = await renderWithRules({ evidence_by_market: EV });
  assert.ok(html.indexOf("By market, three readings") < html.indexOf("Long-only replay"));
  assert.match(html, /<td>ASX<\/td><td class="bt-neg">-0\.031R <span class="bt-note">n 128<\/span><\/td>/);
  assert.match(html, /<td class="bt-neg">-8\.2% <span class="bt-note">n 35<\/span><\/td>/);
  assert.match(html, /<td>NASDAQ<\/td><td class="bt-pos">\+0\.219R/);
  assert.match(html, /<td>CRYPTO<\/td><td class="bt-pos">\+0\.627R <span class="bt-note">n 115<\/span><\/td><td class="bt-none">—<\/td><td class="bt-none">—<\/td>/,
    "no live closes and no index reading are dashes, never zeros");
  assert.match(html, /replay run 2026-11-01/);
  assert.equal(fetches, 3, "the two reports + the index file; the rules come from the shared loader");
});

test("no rules (or no block in them) means no card, and the reports still render", async () => {
  for (const rules of [null, {}]) {
    const { html } = await renderWithRules(rules);
    assert.ok(!/By market, three readings/.test(html));
    assert.ok(/Long-only replay/.test(html));
  }
});

run().then(() => {
  console.log(`\nsystem_backtest.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
