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

/* The by-market card's cells hold a figure and its sample size on one line
 * ("-0.009R n 71"), and styles.css never wraps a number column. On a phone the
 * card ran out of its panel (375px) and took the whole page 39px sideways
 * (320px, measured 2026-12-22). The CI sweep at 320px cannot see that: its
 * fixtures carry no backtest file, and section 8 only loads on scroll. So the
 * page's own phone rules are held here, to the markup the script writes. */
function phoneRules(html, maxWidth) {
  const at = html.indexOf(`@media (max-width: ${maxWidth}px) {`);
  assert.ok(at > 0, `system.html has no @media (max-width: ${maxWidth}px) block`);
  let depth = 0;
  for (let i = html.indexOf("{", at); i < html.length; i++) {
    if (html[i] === "{") depth++;
    else if (html[i] === "}" && --depth === 0) return html.slice(at, i).replace(/\/\*[\s\S]*?\*\//g, "");
  }
  return assert.fail("the block never closes");
}

test("on a phone the by-market card's sample size drops under its figure, so the card fits", async () => {
  const css = phoneRules(fs.readFileSync(path.join(ROOT, "public/system.html"), "utf8"), 600);
  assert.match(css, /\.sys-t\.bt-mkt td:nth-child\(n\+2\) \{ white-space: normal; \}/, "the figure cells may wrap");
  assert.match(css, /\.sys-t\.bt-mkt \.bt-note \{ display: block; \}/, "the sample size takes its own line");
  // ... and those selectors are the ones the card is really drawn with.
  const { html: card } = await renderWithRules({ evidence_by_market: EV });
  assert.match(card, /<table class="sys-t bt-t bt-mkt">/);
  assert.match(card, /<td class="bt-neg">-0\.031R <span class="bt-note">n 128<\/span><\/td>/);
});

test("the narrowest phones get thinner margins, so no table on the page runs past its panel", () => {
  const css = phoneRules(fs.readFileSync(path.join(ROOT, "public/system.html"), "utf8"), 359);
  assert.match(css, /\.syswrap \{ padding-left: 10px; padding-right: 10px; \}/);
  assert.match(css, /section\.sys \{ padding-left: 10px; padding-right: 10px; \}/);
  assert.match(css, /\.sys-t\.bt-t th, \.sys-t\.bt-t td \{ padding-left: 2px; padding-right: 2px; \}/);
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
function renderWithRules(rules, reports) {
  let html = null, fetches = 0;
  const el = { set innerHTML(v) { html = v; }, get innerHTML() { return html; } };
  const doc = { querySelector: (s) => (s === "#sys-backtest" ? el : null) };
  const lo = reports && "lo" in reports ? reports.lo : REPORT();
  const both = reports && "both" in reports ? reports.both : null;
  const fetchStub = (f) => { fetches++; return Promise.resolve({ ok: true, json: () => Promise.resolve(
    f.includes("longonly") ? lo : f.includes("edge_summary") ? EDGE : both) }); };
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

suite("no time stop in the replay, said in words (22 Dec 2026)");

/* The card put the replay's +0.107R (ASX) and +0.261R (NASDAQ) beside the
 * live -0.247R and -0.302R under one heading, "replay, avg R". That replay
 * (the long-only walk-forward backtest) has no time stop, and 116 of the live
 * book's 169 rules closes were the 28-day time stop: two exit rules, shown as
 * if they were one. The figure is now labelled at the figure and in the
 * card's caption, and each report's block says the same when the report
 * itself lists the time stop as not simulated. */
const NOT_SIM = ["one_per_company", "fill_rr (a break's R:R at the fill)", "time_stop", "daily_guard",
  "weekly_guard", "earnings_buffer (no historical calendar)", "adv_gates (no historical ADV)"];
const withExits = (list, over) => REPORT(Object.assign({ portfolio: { params: { not_simulated: list } } }, over || {}));
const cardOf = (html) => html.slice(html.indexOf("By market, three readings"), html.indexOf("</table>") + 8);
const EXITS = (live) => `<p class="bt-cov"><strong>Exits:</strong> no time stop in this replay, so it is not the ` +
  `live exit rule: ${live}; here it runs until its stop or a target.</p>`;
const LIVE_28 = "the live book closes a trade that has not reached TP1 after 28 days";
const LIVE_ANY = "the live book closes a trade that stalls short of TP1 on its time stop";

test("the card labels its replay column at the figure, and its caption says it is not the live exit rule", async () => {
  const { html } = await renderWithRules({ evidence_by_market: EV, max_hold_days: 28 });
  const card = cardOf(html);
  assert.match(card, /<th>market<\/th><th>replay, no time stop, avg R<\/th><th>the bot's closed trades, all rules and setups, avg R<\/th>/,
    "the column heading itself says no time stop, beside the live column");
  assert.ok(!/<th>replay, avg R<\/th>/.test(html), "the bare heading is gone");
  assert.ok(card.includes(`<strong>The replay has no time stop, so it is not the live exit rule:</strong> ` +
    `${LIVE_28}, while the replay holds it until its stop or a target. `), card);
  assert.ok(card.indexOf("not the live exit rule") < card.indexOf("<table"), "said before the numbers, not under them");
  assert.ok(card.indexOf("not the live exit rule") > card.indexOf('<p class="bt-lead">'), "inside the card's own caption");
  assert.match(card, /three witnesses, not one number\.<\/p>/, "the caption keeps its last line");
  // the figures themselves are untouched: a label, never a recalculation
  assert.match(card, /<td>ASX<\/td><td class="bt-neg">-0\.031R <span class="bt-note">n 128<\/span><\/td><td class="bt-neg">-0\.347R <span class="bt-note">n 40<\/span><\/td>/);
});

/* Since hc4-3 (22 Dec) the replay is cut to the bot's three current setups and
 * the live column still holds every rules close of every cycle: 63 of 169 were
 * in those setups. Same row, two different sets of trades, so both are named. */
test("the card says the replay is today's entry rule and the bot's closed trades are all rules and setups", async () => {
  for (const hold of [28, 0]) {
    const card = cardOf((await renderWithRules({ evidence_by_market: EV, max_hold_days: hold })).html);
    assert.ok(card.includes("replay of the bot's own entry rule as it stands now, what one made among all the trades the paper bot " +
      "has closed by its own rules (every set of them and every setup, dropped ones included), and how A+ longs did"), card.slice(0, 700));
    assert.equal((card.match(/<th>the bot's closed trades, all rules and setups, avg R<\/th>/g) || []).length, 1);
    assert.ok(!/<th>(?:live rules closes|the bot's closed trades), avg R<\/th>/.test(card), "the bare heading is gone");
    assert.ok(!/\bcycle\b|rules closes/.test(card), "the engine's words are back on the card");
  }
});

test("the live day count is the rules file's, never typed; without one the label stays and the count goes", async () => {
  const other = cardOf((await renderWithRules({ evidence_by_market: EV, max_hold_days: 35 })).html);
  assert.ok(other.includes("has not reached TP1 after 35 days") && !/28 days/.test(other),
    "the count follows bot_rules.json max_hold_days");
  for (const hold of [undefined, null, "28", NaN]) {
    const card = cardOf((await renderWithRules({ evidence_by_market: EV, max_hold_days: hold })).html);
    assert.match(card, /<th>replay, no time stop, avg R<\/th>/, `the label stays when the day count is ${hold}`);
    assert.ok(card.includes(`not the live exit rule:</strong> ${LIVE_ANY}, while the replay holds it`),
      `no day count is invented when it is ${hold}: ${card.slice(0, 700)}`);
    assert.ok(!/undefined|NaN|after\s+days/.test(card), "and nothing leaks into the sentence");
  }
});

test("a live book with its time stop OFF gets no label: the replay then matches it on this point", async () => {
  const { html } = await renderWithRules({ evidence_by_market: EV, max_hold_days: 0 }, { lo: withExits(NOT_SIM) });
  assert.match(html, /<th>market<\/th><th>replay, avg R<\/th>/, "the plain heading");
  assert.ok(!/no time stop|not the live exit rule|Exits:/.test(html), "nothing claims a difference that is not there");
  assert.match(html, /<td>ASX<\/td><td class="bt-neg">-0\.031R/, "the card still renders");
});

test("a report's block says no time stop only when the report itself lists it", async () => {
  // no rules read on this page load: the fact is still the report's own
  const bare = await render(withExits(NOT_SIM), null);
  assert.ok(bare.includes(EXITS(LIVE_ANY)), bare.slice(0, 900));
  const at = bare.indexOf("<strong>Exits:</strong>");
  assert.ok(at > bare.indexOf("<strong>Sample:</strong>") && at < bare.indexOf("<table"),
    "under the sample line, above the block's first table");
  assert.ok(!/actually traded/.test(bare),
    "and the long-only block no longer claims to match how the plays are actually traded");
  // with the rules read: the live day count
  const ruled = (await renderWithRules({ max_hold_days: 28 }, { lo: withExits(NOT_SIM) })).html;
  assert.ok(ruled.includes(EXITS(LIVE_28)), "the day count comes off the rules file");
  // the publisher annotates entries in brackets: still the time stop
  assert.ok((await render(withExits(["time_stop (not replayed)"]), null)).includes("<strong>Exits:</strong>"));
  // a report that models the time stop, says nothing about it, or is malformed: no claim
  for (const [why, rep] of [
    ["time stop not listed (modelled)", withExits(NOT_SIM.filter((x) => x !== "time_stop"))],
    ["an empty list", withExits([])],
    ["no portfolio block (an older report)", REPORT()],
    ["a list that is not a list", withExits("time_stop")],
    ["a near-miss name", withExits(["time_stopped_out_rows"])],
  ]) {
    assert.ok(!/Exits:|no time stop/.test(await render(rep, null)), `${why}: no line`);
  }
});

test("the exits line is per report: one block can carry it and the other not", async () => {
  const h = await render(withExits(NOT_SIM), withExits(["daily_guard"]));
  const { lo, both } = blocksOf(h);
  assert.ok(lo.includes(EXITS(LIVE_ANY)), "the long-only report lists it");
  assert.ok(!/Exits:/.test(both), "the both-directions report does not, so its block stays silent");
  const twice = await render(withExits(NOT_SIM), withExits(NOT_SIM));
  assert.equal(twice.split("<strong>Exits:</strong>").length - 1, 2, "both list it: each block says it once");
  // and the tables still add up under the new line (REFINE200 #184's reader)
  const t = tablesOf(blocksOf(twice).lo);
  assert.deepEqual(Object.keys(t), ["High conviction", "By timeframe", "By grade", "By entry trigger", "Overall"]);
});

run().then(() => {
  console.log(`\nsystem_backtest.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
