/* How often a plan like this wins (owner, 2026-12-25: "really highlight statistically
 * which trades pay best or have the best probability"). The scan puts three chances on the
 * published row (scanner/plan_odds.py, tests/test_plan_odds.py). Held here:
 *   - the deck prints them as plain numbers to the nearest 5, never as a colour: a high
 *     chance is a near target, and in the test it made no more money;
 *   - ODDS sorts by the number on the row, equal ones in the SCORE order, none last;
 *   - the opened row says all three and what a high one means;
 *   - a row, a market or an older file without them looks as it always did;
 *   - the system page shows the test itself: every figure from data/plan_odds_test.json,
 *     and it says that no kind of setup earned a colour.
 * Functions are sliced out of the shipped files.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..");
const APP = fs.readFileSync(path.join(ROOT, "public", "js", "app.js"), "utf8");
const CSS = fs.readFileSync(path.join(ROOT, "public", "css", "styles.css"), "utf8");
const Q = [];
const test = (n, f) => Q.push([n, f]);

function slice(name) {                               // the parser finds a declaration's end
  const fn = APP.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  const at = fn >= 0 ? fn : APP.indexOf("=", APP.search(new RegExp(`\\bconst\\s+${name}\\s*=`))) + 1;
  assert.ok(at > 0, `no ${name} in app.js`);
  const stop = fn >= 0 ? "}" : ";";
  for (let i = APP.indexOf(stop, at); i > 0 && i - at < 20000; i = APP.indexOf(stop, i + 1)) {
    const cand = APP.slice(at, fn >= 0 ? i + 1 : i);
    try { new Function(`return (${cand});`); return cand; } catch (_) { /* keep walking */ }
  }
  return assert.fail(`could not slice ${name}`);
}
// Everything a function asks for that is not given here is a stub returning "".
function run(name, env) {
  const scope = new Proxy(env, { has: (_, k) => k !== "__src", get: (t, k) => (k === Symbol.unscopables ? undefined : k in t ? t[k] : k in globalThis ? globalThis[k] : () => "") });
  return new Function("scope", `with (scope) { return (${slice(name)}); }`)(scope);
}
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const near5 = run("near5", {});
const row = (o) => ({ symbol: "AAA", name: "Alpha", grade: "A+", grade_raw: "A+", dir: "LONG", score: 9, score_max: 10, rr: 2, price: 10,
  entry: 10, stop: 9, risk: 1, tp1: 11, tp2: 12, tp3: 13, plans: {}, chips: [], ...o });
function rowHtml(r) {
  const state = { data: { results: [r] }, market: "asx", vkDir: "LONG", dimFunds: true };
  return run("rowHtml", { state, esc, near5, _rowsPainted: true, VivekUtil: { heldRow: () => null }, alertSyms: new Set(), GRADE_VAR: {}, COLOR: {},
    mcapOf: () => 0, HOTCAP: 1, SMALLCAP: 2, dayPct: () => null, isFundReit: () => false, sectorCapped: () => false, fmtPrice: String, encodeURIComponent })(r, 0);
}
function opened(r) {
  const state = { data: { generated_at: "2026-12-24T06:20:00Z" }, market: "asx", cur: "A$" };
  const html = run("detailHtmlVivek", { state, esc, near5, convictionCells: () => [], localStorage: { getItem: () => null }, num: String, numAttr: String })(r);
  return (html.match(/<p class="vk-odds">[\s\S]*?<\/p>/) || [""])[0].replace(/<[^>]+>/g, "").trim();
}

test("the chance is a plain number to the nearest 5, said in words to a screen reader, never coloured", () => {
  const html = rowHtml(row({ odds: { w: 57, t: 36, s: 22 } }));
  assert.ok(html.includes(">55% win</span>") && html.includes("about 55 in 100 make money"));
  assert.deepEqual([57, 58, 2, 0, null, undefined, "x"].map(near5), [55, 60, 0, 0, null, null, null]);
  const cls = (w) => rowHtml(row({ odds: { w, t: 1, s: 1 } })).match(/class="(rodds[^"]*)"/)[1];
  assert.deepEqual([41, 57, 58, 70].map(cls), ["rodds", "rodds", "rodds hi", "rodds hi"], "60 and over stands out");
  for (const rule of CSS.match(/^\.rodds[^{]*\{[^}]*\}/gm)) assert.ok(/color: var\(--(muted|text)\)/.test(rule), rule);
});

test("a row without a chance looks as it always did", () => {
  const html = rowHtml(row({}));
  assert.ok(!html.includes("rodds") && !html.includes("in 100"));
  assert.equal(opened(row({})), "");
});

test("the opened row says all three, and what a high one means", () => {
  assert.equal(opened(row({ odds: { w: 57, t: 36, s: 1 } })), "Of 100 plans shaped like this one, about 55 make money, about 35 reach TP1, " +
    "under 3 hit the stop first. A high number means a near target: more wins, but smaller ones, and no more money in the test. How it was tested");
});

const rows = [["C", { w: 41 }, 10], ["A", { w: 65 }, 7], ["N", null, 10], ["B", { w: 63 }, 9], ["M", { w: 52 }, 6]]
  .map(([symbol, odds, score]) => row({ symbol, score, ...(odds ? { odds } : {}) }));
const cmpNullLast = (a, b, d) => (a == null ? (b == null ? 0 : 1) : b == null ? -1 : (a < b ? -1 : a > b ? 1 : 0) * d);
const GRADE_RANK = { "A+": 0, A: 1 };
const numKey = (v) => (v == null || !isFinite(+v) ? null : +v);
const deckOrder = run("deckOrder", { GRADE_RANK, isFundReit: () => false, cmpNullLast });
const sortRows = run("sortRows", { cmpNullLast, numKey, near5, deckOrder, GRADE_RANK });

test("the ODDS sort: the chance as printed, then the score; a row with none last both ways", () => {
  assert.equal(sortRows(rows.slice(), "odds", "desc").map((r) => r.symbol).join(""), "BAMCN", "65 and 63 both print 65%: the better score goes first");
  assert.equal(sortRows(rows.slice(), "odds", "asc").map((r) => r.symbol).join(""), "CMBAN");
  assert.ok(/const SORT_CYCLE = \["score", "odds"/.test(APP) && /odds: "ODDS"/.test(APP));
});

/* The system page's card, from the page's own script with another test's figures in the file. */
const SYS = fs.readFileSync(path.join(ROOT, "public", "js", "system-backtest.js"), "utf8");
async function card(file) {
  const el = { innerHTML: "" }, main = { innerHTML: "" };
  const doc = { querySelector: (s) => ({ "#sys-odds": el, "#sys-backtest": main })[s] || null };
  const fetchStub = (f) => Promise.resolve(f.includes("plan_odds_test") ? file : { ok: false, status: 404 });
  new Function("document", "fetch", "window", "VivekUtil", SYS)(doc, fetchStub, {}, { timedInit: (o) => o });
  await new Promise((r) => setTimeout(r, 5));
  return el.innerHTML;
}
const TEST = { v: 1, run: "2031-02-03", from: "2028-01", to: "2030-12", setups: 7777, said: 48.8, made: 49.9, worst_half_year: 6, worst_before: 17,
  chance: [{ said: 45, made: 44, setups: 5000, pct: -0.3 }, { said: 60, made: 62, setups: 2777, pct: 0.0 }], high_from: 60,
  high: { made: 62, wins: 2.2, losses: -4.4 }, rest: { made: 44, wins: 7.1, losses: -6.9 },
  pay: { tried: 1234, needed: 2.5, asx: { rule: "calm", r: 0.11, errors: 1.4 }, nasdaq: { rule: "crowd", r: -0.03, errors: 0.7 } } };
const words = (html) => html.replace(/<\/(p|h3|tr)>/g, " | ").replace(/<\/t[dh]>/g, " ").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();

test("the system page shows the test: every figure is the file's, and no kind of setup is sold", async () => {
  const said = words(await card({ ok: true, json: () => Promise.resolve(TEST) }));
  for (const bit of ["tested once, 2031-02-03", "On 7,777 ASX and NASDAQ setups it had never seen, Jan 2028 to Dec 2030, it said 48.8 in 100 and 49.9 made money.",
    "45 in 100 44 5,000 −0.3%", "60 in 100 62 2,777 0.0%", "The setups it put at 60 or more won 62 in 100, but the wins averaged +2.2% and the losses −4.4%. The rest won 44 in 100, +7.1% against −6.9%.",
    "up to 6 in 100 out here, and up to 17 in the years before", "Which kind of setup pays best? None showed it. About 1,234 ideas were tried",
    "on the ASX, the calmest shares, against the wildest (+0.11R, 1.4 times its own error); on NASDAQ, shares above the price of their year's busiest days, against those below it (-0.03R, 0.7 times its own error)",
    "It takes 2.5 times to rule out luck, so no row on the deck is coloured for it."]) assert.ok(said.includes(bit), `${bit}\n--- in ---\n${said}`);
  assert.ok(!/undefined|NaN|\bedge\b|advice/i.test(said), said);
});

test("a missing or unread test file says so, or says nothing: never a figure", async () => {
  assert.equal(await card({ ok: false, status: 404 }), "");
  assert.equal(await card({ ok: true, json: () => Promise.resolve({ v: 2 }) }), "");
  assert.ok(/could not be loaded/.test(await card({ ok: false, status: 503 })));
});

(async () => {
  let bad = 0;
  for (const [n, f] of Q) { try { await f(); console.log(`  ok  ${n}`); } catch (e) { bad++; console.error(`FAIL  ${n}\n${e.stack}`); } }
  console.log(`${Q.length - bad}/${Q.length} passed`);
  process.exit(bad ? 1 : 0);
})();
