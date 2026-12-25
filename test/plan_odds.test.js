/* How often a trade like this wins (owner, 2026-12-25: "really highlight statistically
 * which trades pay best or have the best probability"). The scan puts three chances on the
 * published row (scanner/plan_odds.py, tests/test_plan_odds.py). Held here:
 *   - the deck prints them as plain numbers to the nearest 5, all in one muted style: a
 *     high chance is a near target, and in the test it made no more money;
 *   - ODDS sorts by the number on the row, equal ones in the SCORE order, none last;
 *   - the opened row says all three and what a high one means;
 *   - a row, a market or an older file without them looks as it always did;
 *   - the key over the list says what "45% win" means ("There needs to be a key somewhere"),
 *     in figures that are the test file's own; a coin's words say its number has run high;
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
const page = (f) => fs.readFileSync(path.join(ROOT, "public", f), "utf8");
const FILE = JSON.parse(page("data/plan_odds_test.json"));      // what the tests said
const high = (c) => Math.round(c.said - c.made);               // how far too high it ran
const row = (o) => ({ symbol: "AAA", name: "Alpha", grade: "A+", grade_raw: "A+", dir: "LONG", score: 9, score_max: 10, rr: 2, price: 10,
  entry: 10, stop: 9, risk: 1, tp1: 11, tp2: 12, tp3: 13, plans: {}, chips: [], ...o });
function rowHtml(r, market = "asx") {
  const state = { data: { results: [r] }, market, vkDir: "LONG", dimFunds: true };
  return run("rowHtml", { state, esc, near5, _rowsPainted: true, VivekUtil: { heldRow: () => null }, alertSyms: new Set(), GRADE_VAR: {}, COLOR: {},
    mcapOf: () => 0, HOTCAP: 1, SMALLCAP: 2, dayPct: () => null, isFundReit: () => false, sectorCapped: () => false, fmtPrice: String, encodeURIComponent })(r, 0);
}
function opened(r, market = "asx") {
  const state = { data: { generated_at: "2026-12-24T06:20:00Z" }, market, cur: "A$" };
  const html = run("detailHtmlVivek", { state, esc, near5, convictionCells: () => [], localStorage: { getItem: () => null }, num: String, numAttr: String })(r);
  return (html.match(/<p class="vk-odds">[\s\S]*?<\/p>/) || [""])[0].replace(/<[^>]+>/g, "").trim();
}

test("the chance is a plain number to the nearest 5, and says what it is for", () => {
  const html = rowHtml(row({ odds: { w: 57, t: 36, s: 22 } }));
  const m = html.match(/<span class="([^"]*)" title="([^"]*)">([^<]*win)<\/span>/);
  assert.deepEqual(m.slice(1), ["rodds", "Bought at the last close, about 55 in 100 trades shaped like this one make money inside 28 days, after about 0.1% in fees. " +
    "A broker's minimum fee lowers it. A high chance is not a better trade: open the row.", "55% win"]);
  assert.ok(html.includes("long, about 55 in 100 make money — Enter for details"), "the row's own label says it to a screen reader");
  assert.ok(rowHtml(row({ odds: { w: 57, s: 22 } }), "crypto").includes('title="Bought at the last close, about 55 in 100 trades shaped like this one make money inside ' +
    `28 days, after about ${FILE.coins.fee}% in fees. On coins it has run about ${high(FILE.coins)} too high. A high chance is not a better trade: open the row.">55% win<`));
  assert.deepEqual([57, 58, 2, 0, null, undefined, "x"].map(near5), [55, 60, 0, 0, null, null, null]);
});

test("every chance looks the same: no colour, and a high one does not stand out", () => {
  const span = (w) => rowHtml(row({ odds: { w, t: 1, s: 1 } })).match(/<span class="rodds[\s\S]*?>/)[0].replace(/\d+ in 100/, "n in 100");
  assert.equal(new Set([41, 57, 58, 70].map(span)).size, 1);
  const rules = CSS.replace(/\/\*[\s\S]*?\*\//g, "").match(/[^{}]*\brodds\b[^{}]*\{[^}]*\}/g).filter((r) => !/font-variant-numeric/.test(r));
  assert.deepEqual(rules.map((r) => r.trim()), [".rodds { font: 600 11px/1 var(--mono); color: var(--muted); white-space: nowrap; }"]);
});

test("a row without a chance looks as it always did", () => {
  const html = rowHtml(row({}));
  assert.ok(!html.includes("rodds") && !html.includes("in 100"));
  assert.equal(opened(row({})), "");
});

const TAIL = "A high win chance means TP1 is already close: more wins, but smaller ones, and no more money in the test. ";
test("the opened row says all three, and what a high one means", () => {
  const said = "Of 100 trades like this, bought at the last close, about 55 make money, 35 reach TP1 and under 3 hit the stop first inside 28 days. " + TAIL;
  const r = row({ odds: { w: 57, t: 36, s: 1 } });
  assert.equal(opened(r, "asx"), said + "A broker's minimum fee can eat them. How it was tested");
  assert.equal(opened(r, "nasdaq"), said + "How it was tested");
});

test("the opened row leaves out a chance that failed its test, and says where the numbers ran off", () => {
  const near = FILE.later.find((c) => c.who === "coins" && c.stop === "near").stopped, far = FILE.later.find((c) => c.who === "asx");
  assert.equal(opened(row({ odds: { w: 46, s: 42 } }), "crypto"), "Of 100 trades like this, bought at the last close, about 45 make money and 40 hit the stop first inside 28 days. " + TAIL +
    `On coins with a stop this close the win number has run about ${high(FILE.coins)} too high and the stop number about ${Math.round(near.was - near.said)} too low. How it was tested`);
  assert.equal(opened(row({ odds: { w: 46, t: 12, s: 8 } }), "crypto"), "Of 100 trades like this, bought at the last close, about 45 make money, 10 reach TP1 and 10 hit the stop first inside 28 days. " + TAIL +
    `On coins the win number has run about ${high(FILE.coins)} too high. How it was tested`);
  assert.equal(opened(row({ odds: { w: 48 } }), "asx"), "Of 100 trades like this, bought at the last close, about 50 make money inside 28 days. " + TAIL +
    `With a stop this far away on the ASX it has run about ${high(far)} too high. How it was tested`);
  const tip = (odds, m) => rowHtml(row({ odds }), m).match(/<span class="rodds" title="([^"]*)"/)[1];
  assert.ok(tip({ w: 48 }, "asx").includes(`after about 0.1% in fees. With a stop this far away on the ASX it has run about ${high(far)} too high. A high chance`));
  assert.equal(tip({ w: 57, t: 36, s: 22 }, "nasdaq"), tip({ w: 57, t: 36, s: 22 }, "asx"), "a share's words, not a coin's");
});

test("the key over the list says what 45% win means, in the tests' own figures", () => {
  const html = page("index.html"), at = html.indexOf('<details class="odds-key" id="odds-key">');
  assert.ok(at > html.indexOf('id="toolbar"') && at < html.indexOf('id="results"'), "between the buttons and the list");
  const key = html.slice(at, html.indexOf("</details>", at)), n0 = (v) => v.toLocaleString("en-AU"), pc = (v) => `${v > 0 ? "+" : "−"}${Math.abs(Math.round(v))}%`;
  const sum = (rows) => rows.reduce((n, k) => n + k.setups, 0), [farAll, coins] = FILE.key.slice(3), asx = FILE.later.find((c) => c.who === "asx"), fee = FILE.broker_minimum, whole = (v) => Math.round(v);
  assert.deepEqual(words(key.replace(/<\/(summary|caption)>/g, "</p>")).replace(/ \|$/, "").split(" | "), [
    "45% win = 45 of 100 trades like it make money in 28 days",
    "Buy 100 trades like that one and sell the way the plan says: after fees, about 45 make money and 55 lose. It is worked out from how far away the stop and the first " +
      "target (TP1) are, and how much the price moves in a day.",
    `What ${n0(sum(FILE.key))} past trades did (top three lines: shares with a stop within 25%)`, "The number Won Average win Average loss",
    ...FILE.key.map((k) => `${k.on} ${k.made} of 100 ${pc(k.wins)} ${pc(k.losses)}`),
    "Higher is not better. It means TP1 is close: more wins, but smaller ones. Every line came out within 1% of even. A broker's minimum fee eats small wins too: at " +
      `A$${fee.asx} a deal on A$${n0(fee.on)}, the ASX's ${FILE.high_from}% and over won ${fee.asx_high_made} of 100, not ${fee.asx_high_before}.`,
    `It runs a little high on coins (it said ${whole(FILE.coins.said)}, and ${whole(FILE.coins.made)} won) and on ASX trades with a stop over 25% away (${whole(asx.said)}, and ${whole(asx.made)}).`,
    "No number? Only armed longs this scan graded A+ or A get one (a small ° is an older grade). Not funds, and not names too new, too thin, too still or too close to TP1. " +
      "How it was tested",
  ]);
  assert.equal(sum(FILE.key.slice(0, 3)), FILE.setups, "the first three lines are the whole first test");
  assert.equal(farAll.setups, sum(FILE.later.filter((c) => c.who !== "coins")));
  assert.ok(coins.setups === FILE.coins.setups && coins.setups === sum(FILE.later.filter((c) => c.who === "coins")));
  assert.ok(FILE.key.every((k) => Math.abs(k.pct) < 1), "within 1% of even");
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
  assert.ok(/const SORT_CYCLE = \["score", "odds"/.test(APP) && /odds: "ODDS"/.test(APP) && /SORT_DEFAULT_DIR = \{ score: "desc", odds: "desc"/.test(APP));
  assert.ok(page("index.html").includes("SCORE → ODDS → PRICE") && page("index.html").includes("(odds = most likely to win first, not best paid)"));
});

/* The system page's card, from the page's own script with another test's figures in the file. */
const SYS = fs.readFileSync(path.join(ROOT, "public", "js", "system-backtest.js"), "utf8");
async function card(file, { retry } = {}) {
  const el = { innerHTML: "" }, main = { innerHTML: "" }, button = { addEventListener: (_, f) => { button.tap = f; } };
  const doc = { querySelector: (s) => ({ "#sys-odds": el, "#sys-backtest": main })[s] || null, getElementById: () => button };
  let answer = file;
  const fetchStub = (f) => Promise.resolve(f.includes("plan_odds_test") ? answer : { ok: false, status: retry ? 503 : 404 });
  new Function("document", "fetch", "window", "VivekUtil", SYS)(doc, fetchStub, {}, { timedInit: (o) => o });
  await new Promise((r) => setTimeout(r, 5));
  if (retry) { answer = retry; button.tap(); await new Promise((r) => setTimeout(r, 5)); }
  return el.innerHTML;
}
const json = (x) => ({ ok: true, json: () => Promise.resolve(x) });
const TEST = { v: 1, run: "2031-02-03", from: "2028-01", to: "2030-12", setups: 7777, said: 48.8, made: 49.9, t1: { said: 30.1, was: 29.2 }, stop: { said: 21, was: 22.6 },
  worst_half_year: 6, worst_before: 17, least_setups: 150, chance: [{ said: 45, made: 44, setups: 5000, pct: -0.3 }, { said: 60, made: 62, setups: 2777, pct: 0.0 }], high_from: 60,
  high: { made: 62, wins: 2.2, losses: -4.4 }, rest: { made: 44, wins: 7.1, losses: -6.9 }, broker_minimum: { asx: 9, on: 3000, asx_high_before: 66, asx_high_made: 41 },
  later: [{ who: "coins", stop: "near", setups: 321, said: 51.2, made: 44 }, { who: "asx", stop: "far", setups: 1234, said: 48.04, made: 43.0 }],
  coins: { names: 9, setups: 321, said: 51.2, made: 44, worst_half_year: 21, fee: 0.4 },
  pay: { tried: 1234, needed: 2.5, asx: { rule: "calm", r: 0.11, errors: 1.4 }, nasdaq: { rule: "crowd", r: -0.03, errors: 0.7 } } };
const words = (html) => html.replace(/<\/(p|h3|tr)>/g, " | ").replace(/<\/t[dh]>/g, " ").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();

test("the system page shows the test, word for word, with the file's figures", async () => {
  assert.deepEqual(words(await card(json(TEST))).replace(/ \|$/, "").split(" | "), [
    "How often a trade like this wins tested once, 2031-02-03",
    "The “% win” on the deck: how many in 100 trades of that shape make money inside 28 days when bought at the last close, after about 0.1% in fees. " +
      "It comes from how far the stop and target 1 are and how much the share moves in a day. Nothing in it was fitted to results. On 7,777 ASX and NASDAQ " +
      "setups it had never seen, Jan 2028 to Dec 2030, it said 48.8 in 100 and 49.9 made money. Target 1: said 30.1, was 29.2. The stop first: said 21.0, was 22.6. " +
      "No number on a row means its kind was not tested, not that the chance is low.",
    "It said made money setups average a trade", "45 in 100 44 5,000 −0.3%", "60 in 100 62 2,777 0.0%",
    "Steps with fewer than 150 setups are left out.",
    "A high chance did not pay more. The setups it put at 60 or more won 62 in 100, but the wins averaged +2.2% and the losses −4.4%. The rest won 44 in 100, " +
      "+7.1% against −6.9%. And a broker's minimum eats a small win: at A$9 a deal on A$3,000, the ASX setups it put at 60 or more made money 41 times in 100, not 66. " +
      "The whole market moves it too: single half-years were up to 6 in 100 out here, and up to 17 in the years before.",
    "Coins, and trades with a stop more than 25% away, sat their own test the same day, on the same years. The formula is the same; a coin gets 28 trading days, not 21, " +
      "and about 0.4% in fees.",
    "Tested it said made money setups", "Coins, stop within 25% 51.2 in 100 44.0 321", "ASX, stop over 25% away 48.0 in 100 43.0 1,234",
    "All four are inside the limits set beforehand, but the number ran high on coins (about 7 in 100) and on the ASX's far stops (about 5). A coin's is the roughest: coins " +
      "rise and fall together, so single half-years were up to 21 in 100 out, and the 321 setups are in 9 coins still traded today; the ones that died are not in the test, " +
      "which flatters it. A chance that failed its test (TP1 on coins with a near stop, TP1 and the stop on the ASX with a far one) is left out of the opened row.",
    "Which kind of setup pays best? None showed it. About 1,234 ideas were tried on the years before. The best one for each market was then tested once on these years: " +
      "on the ASX, the calmest fifth of the list against the wildest (+0.11R, 1.4 times its own error); on NASDAQ, the fifth furthest above the price of their year's " +
      "busiest days against the fifth furthest below it (−0.03R, 0.7 times its own error). The mark set beforehand was 2.5 times, so no row on the deck is coloured for it.",
  ]);
  const sys = page("system.html");
  assert.ok(sys.indexOf('<div id="sys-odds"></div>') > sys.indexOf('id="backtest"') && sys.indexOf('id="sys-odds"') < sys.indexOf('id="sys-backtest"'), "the card has its place on the page");
});

test("a missing or unread test file says so, or says nothing: never a figure; a retry brings it back", async () => {
  assert.equal(await card({ ok: false, status: 404 }), "");
  assert.equal(await card(json({ v: 2 })), "");
  assert.ok(/could not be loaded/.test(await card({ ok: false, status: 503 })));
  assert.ok(/How often a trade like this wins/.test(await card({ ok: false, status: 503 }, { retry: json(TEST) })));
});

test("the shipped file draws whole, with and without the coin and far-stop tests", async () => {
  const now = await card(json(FILE)), { later, coins, ...before } = FILE;
  assert.ok(!/undefined|NaN/.test(now) && later.every((c) => now.includes(c.setups.toLocaleString("en-AU"))));
  assert.ok((await card(json(before))).includes("Which kind of setup pays best?"), "a file from before the coins still draws");
});

test("the browser gates draw the same file the site serves", () => {
  const at = (...p) => fs.readFileSync(path.join(ROOT, ...p), "utf8");
  assert.equal(at("test", "e2e", "fixtures", "data", "plan_odds_test.json"), at("public", "data", "plan_odds_test.json"));
});

(async () => {
  let bad = 0;
  for (const [n, f] of Q) { try { await f(); console.log(`  ok  ${n}`); } catch (e) { bad++; console.error(`FAIL  ${n}\n${e.stack}`); } }
  console.log(`${Q.length - bad}/${Q.length} passed`);
  process.exit(bad ? 1 : 0);
})();
