#!/usr/bin/env node
/* A held name's chart draws the POSITION (2026-12-22, findings #41 / #87).

   Only a journal link carries he=/hs=. Every other way onto a held name's
   chart -- the deck, the stalled strip, alerts, the palette, a bare ?s=&m=
   link -- drew the SCAN's plan for the ticker: IPH opened on its Daily retest
   plan with a stop line at 3.267 while the bot's stop sat at 2.767, and the
   paragraph under it quoted the 3-Day plan's numbers as "the Daily timeframe".

   What is pinned here:
     1. the position is read off the open book row (entry, the LIVE stop, the
        targets not yet banked) by one set of functions for every route;
     2. a deck-style link (no he/hs) + a held row = the chart's price lines
        ARE the book's levels, the scan ladder is not drawn under them, and
        the scan's plan is one tap away and never drawn at the same time;
     3. the write-up is built from the plan of the timeframe on screen, or
        names the other timeframe it belongs to;
     4. the line above the chart names the first target NOT yet banked, and
        the scan's own read is on it only while the scan's plan is.

   Every test runs the SHIPPED code: module functions and render()'s own
   painters are sliced out of public/js/chart.js by asking the parser where a
   declaration ends (the chart_refine pattern) and run against a recording
   price-line series, so the lines asserted on are the lines render() would
   create. No network, no clock.

   Run with: node test/chart_position.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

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

// The shipped colour table: C(token) as chart.js resolves it off the page.
const TOKENS = (() => {
  const a = CHART.indexOf("const CHART_TOKENS = {"), b = CHART.indexOf("\n  };", a);
  return new Function(CHART.slice(a, b + 5) + " return CHART_TOKENS;")();
})();
const C = (k) => (TOKENS[k] || [])[1];
const LC = { LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 } };   // lightweight-charts 4.1.3

/* ── fixtures: the live book's rows on 2026-12-22 (the fields the chart reads) ── */
const IPH = { id: "IPH:long:3D:2026-12-15", symbol: "IPH", market: "asx", direction: "long", grade: "A",
  entry_type: "reclaim", timeframe: "3D", entry: 3.63000011, stop: 2.76658288,
  tp1: 4.6091409, tp2: 6.26025177, tp3: 8.00708621, scale: [0.25, 0.5, 0.15], risk: 0.86341723, rr: 3.05,
  exits: [], tp1_hit: false, tp2_hit: false, tp3_hit: false, entry_date: "2026-12-15", status: "open" };
// Stop trailed to the entry after TP1.
const WHC = { id: "WHC:long:3D:2026-11-11", symbol: "WHC", market: "asx", direction: "long", grade: "A+",
  entry_type: "reclaim", timeframe: "3D", entry: 7.24499989, stop: 7.24499989,
  tp1: 7.95443957, tp2: 8.62972222, tp3: 9.06999969, scale: [0.25, 0.5, 0.15], risk: 0.65161031, rr: 2.13,
  exits: [{ reason: "tp1", price: 7.95443957, pct: 0.25, date: "2026-12-03" }],
  tp1_hit: true, tp2_hit: false, tp3_hit: false, entry_date: "2026-11-11", status: "open" };
// Stop trailed ABOVE the entry (to TP1) after TP2.
const EVT = { id: "EVT:long:3D:2026-09-22", symbol: "EVT", market: "asx", direction: "long", grade: "A+",
  entry_type: "reclaim", timeframe: "3D", entry: 13.67000008, stop: 14.54730805,
  tp1: 14.54730805, tp2: 15.88599822, tp3: 17.16973447, scale: [0.25, 0.5, 0.15], risk: 1.3630476, rr: 1.63,
  exits: [{ reason: "tp1", price: 14.54730805, pct: 0.25 }, { reason: "tp2", price: 15.88599822, pct: 0.5 }],
  tp1_hit: true, tp2_hit: true, tp3_hit: false, entry_date: "2026-09-22", status: "open" };
// Every target banked: only the trail is left.
const ORG = { id: "ORG:long:3D:2026-09-29", symbol: "ORG", market: "asx", direction: "long", grade: "A+",
  entry_type: "reclaim", timeframe: "3D", entry: 10.86999989, stop: 11.50814161,
  tp1: 11.50814161, tp2: 11.9261539, tp3: 12.34440608, scale: [0.25, 0.5, 0.15], risk: 0.41471412, rr: 2.55,
  exits: [{ reason: "tp1" }, { reason: "tp2" }, { reason: "tp3" }],
  tp1_hit: true, tp2_hit: true, tp3_hit: true, entry_date: "2026-09-29", status: "open" };
// An EARLIER, closed WHC trade: the journal links it too, with its own numbers.
const WHC_OLD = { id: "WHC:long:1D:2026-06-29", symbol: "WHC", market: "asx", direction: "long", grade: "A",
  entry: 7.90999985, stop: 7.52380012, tp1: 8.68999958, tp2: 9.06999969, tp3: 9.5, risk: 0.38619973,
  exits: [], entry_date: "2026-06-29", status: "closed", exit_reason: "stop" };
const BOOK = { open: [IPH, WHC, EVT, ORG], closed: [WHC_OLD] };

// IPH's scan row on the same day, as vivekFallback hands it to render(): the
// HEADLINE plan is the 3-Day one, the chart opens on Daily.
const IPH_ANALYSIS = "IPH is bouncing off the 3-Day 200 SMA (A$3.607), 1.2% away, with a clean structure. " +
  "A long reaction setup: enter A$3.650, stop A$2.776 (beyond the reaction); targets set at prior resistance " +
  "(1/3 from real structure). Scale 25% / 50% / 15% into TP1 A$4.609 / TP2 A$6.271 / TP3 A$8.018; " +
  "move SL to break-even at TP1, then to TP1 at TP2. 3.00R to TP2.";
const PLAN_1D = { level: 3.55131817, entry: 3.55131817, stop: 3.2670703, tp1: 3.96429559, tp2: 4.18190618,
  tp3: 4.97255748, rr: 2.22, armed: true, entry_trigger: "retest" };
const PLAN_3D = { level: 3.60698686, entry: 3.6500001, stop: 2.77642952, tp1: 4.6091414, tp2: 6.27071182,
  tp3: 8.01785297, rr: 3.0, armed: true, entry_trigger: "reclaim" };
const PLAN_1W = { level: 3.31, entry: 3.6500001, stop: 2.67705, tp1: 4.87216, tp2: 5.52302, tp3: 6.55011,
  rr: 1.93, armed: false, entry_trigger: null };
const scanRow = () => ({
  symbol: "IPH", name: "IPH Limited", _vivek: true, _fallback: true, _pm: false,
  currency_symbol: "A$", dir: "LONG", grade: "A+", score: 9, score_max: 10, price: 3.65,
  entry: PLAN_3D.entry, stop: PLAN_3D.stop, tp1: PLAN_3D.tp1, tp2: PLAN_3D.tp2, tp3: PLAN_3D.tp3, rr: 3.0,
  headline_tf: "3D", analysis: IPH_ANALYSIS, analysis_scan: true, default_tf: "1D", level_lines: [],
  timeframes: { "1D": { levels: PLAN_1D, markers: [] }, "3D": { levels: PLAN_3D, markers: [] },
                "1W": { levels: PLAN_1W, markers: [] } },
});

/* ── the page, as far as the plan lines go ─────────────────────────────────── */
// What chart.js reads off the address: market, symbol, mode, and the journal's
// he/hs passthrough. The shipped declarations, run on a query string.
const link = (qs) => new Function("params",
  `${constSrc("VALID_MARKETS")} ${constSrc("marketRaw")} ${constSrc("market")} ${constSrc("symbol")}
   ${constSrc("urlMode")} ${constSrc("srcParam")} ${constSrc("wantsMomentum")} ${constSrc("mode")}
   ${constSrc("heldPlan")}
   return { market, symbol, mode, heldPlan };`)(new URLSearchParams(qs));
// journal.js heldPlanQS, for a book row.
const journalQS = (t) => `s=${t.symbol}&m=${t.market}&src=journal&he=${t.entry}&hs=${t.stop}&hd=${t.direction}` +
  ["tp1", "tp2", "tp3"].map((k) => (typeof t[k] === "number" ? `&ht${k.slice(2)}=${t[k]}` : "")).join("");

// A price-line series that remembers what is drawn on it.
function recordingSeries() {
  const lines = [];
  return {
    createPriceLine(o) {
      const h = { o: Object.assign({}, o), applyOptions(p) { Object.assign(h.o, p); } };
      lines.push(h); return h;
    },
    removePriceLine(h) { const i = lines.indexOf(h); if (i >= 0) lines.splice(i, 1); },
    markerSets: [],
    setMarkers(m) { this.markerSets.push(m); },
    drawn: () => lines.map((h) => h.o),
    prices: () => lines.map((h) => h.o.price),
    titles: () => lines.map((h) => h.o.title),
  };
}
function fakeDom() {
  const mk = () => {
    const e = { innerHTML: "", textContent: "", hidden: false, style: {}, attrs: {}, cls: new Set(), nextSibling: null,
      setAttribute(k, v) { e.attrs[k] = v; }, after(x) { e.movedAfterMe = x; },
      // Keyboard focus: `holdsFocus` says the active element is inside this
      // part; focusing its lit button is counted.
      holdsFocus: false, refocused: 0,
      contains() { return e.holdsFocus; },
      querySelector(sel) { return sel === ".csl-pv.is-on" ? { focus() { e.refocused++; } } : null; } };
    e.classList = { add: (c) => e.cls.add(c), remove: (c) => e.cls.delete(c),
                    toggle: (c, on) => { if (on) e.cls.add(c); else e.cls.delete(c); } };
    return e;
  };
  const byId = { "#cf-metrics": mk(), "#cf-analysis": mk(), "#cf-lowrr": mk(), "#ct-chips": mk() };
  const parts = { "csl-pos": mk() };       // the position banner (wireBotPosBanner)
  const line = { querySelector: (sel) => parts[sel.slice(1)] || null };
  return { byId, parts,
    $: (s) => byId[s] || null,
    document: { getElementById: (id) => (id === "ct-setline" ? line : null),
                querySelector: (sel) => line.querySelector(sel), activeElement: null },
    setLinePart: (part, cls, html) => {
      if (!html) { delete parts[part]; return; }
      (parts[part] = parts[part] || mk()).innerHTML = html;
    },
  };
}

// render()'s own teardown for that half: the shipped statement, not a copy.
const POS_TEARDOWN = (() => {
  const at = CHART.indexOf("onRenderTeardown(() => {\n      posAlive = false;");
  assert.ok(at > 0, "render() no longer tears the position half down");
  return CHART.slice(at, CHART.indexOf("\n    });", at) + 8);
})();
// The module half (one per page load) and render()'s plan-line half (one per
// render), assembled from the shipped source in the order chart.js runs them.
function page(qs, book) {
  const L = link(qs);
  const dom = fakeDom();
  const calls = { footer: 0, vkFooter: [], notes: [], size: 0, recalc: 0, fetched: [] };
  const env = Object.assign({ C, LC, calls,
    // `book` as a function: a read that can answer differently the next time
    fetchJsonOnce: (url) => { calls.fetched.push(url);
      return Promise.resolve(typeof book === "function" ? book() : book); } }, L, dom);
  const mod = new Function("env", `
    const { market, symbol, mode, C, LC, $, document, setLinePart, fetchJsonOnce, calls } = env;
    const liveState = { price: null, listeners: [] };
    ${constSrc("NARROW_CHART_PX")} ${constSrc("bareMarks")} ${constSrc("SMA_TF_CODE")} ${constSrc("smaTfCode")} ${constSrc("esc")}
    ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
    ${constSrc("VK_TF_NAME")} ${fnSrc("fmt")} ${fnSrc("buildEntryMarker")}
    ${fnSrc("bookRowFor")} ${fnSrc("heldPlanChart")}
    ${fnSrc("openBotPosition")} ${fnSrc("botPositionHere")}
    let planViewPick = null;
    ${fnSrc("positionFor")} ${fnSrc("positionPlan")} ${fnSrc("positionLines")} ${fnSrc("positionLineTitle")}
    ${fnSrc("bookDay")} ${fnSrc("positionWriteup")} ${fnSrc("renderPositionFooter")}
    const footer = () => { calls.footer++; };
    const renderVivekFooter = (d, lv, key) => { calls.vkFooter.push(key); };
    // the notes under the footer (the TradingView cross-check, a short-history
    // level): written per timeframe paint -- test/chart_honesty.test.js
    const renderTfNotes = (d, key, tf) => { calls.notes.push(key); };
    const wireSizeCalc = (d) => { calls.size++; d._recalcMySize = () => { calls.recalc++; }; };
    function render(d, r) {
      const { candle, el } = r;
      const tfs = d.timeframes || {};
      let curTF = d.default_tf || "1D";
      const entryTags = [];
      ${constSrc("vsLive")}
      ${constSrc("bareLines")}
      let planView = "lens";
      let posPlan = null;
      let staticHandles = [];
      ${constSrc("drawStaticLines")}
      ${constSrc("clearStaticLines")}
      drawStaticLines();
      let vkHandles = [];
      let vkFlashes = [], pmFlashes = [];
      const flashSets = [];
      const setFlashes = (f) => { flashSets.push(f); };
      const replayCtl = { active: false, abort() {} };
      const entryEpoch = null, posDir = "long";
      ${fnSrc("applyVivekLevels")}
      const tfNotice = d._vivek ? { hidden: true } : null;
      if (d._vivek) applyVivekLevels(curTF);          // applyTF's first paint
      let posHandles = [];
      const posTags = [];
      ${constSrc("clearPosLines")}
      ${constSrc("drawPosLines")}
      ${constSrc("lensPlan")}
      ${constSrc("paintPlanSwitch")}
      ${fnSrc("applyPlanView")}
      let posAlive = true;
      ${fnSrc("adoptPosition")}
      const tornDown = [], onRenderTeardown = (fn) => tornDown.push(fn);
      ${POS_TEARDOWN}
      return { adoptPosition, lensPlan, replayCtl, flashSets,
        view: () => planView,
        selectTF: (k) => { curTF = k; applyVivekLevels(k); },     // what applyTF does for the levels
        tearDown: () => tornDown.forEach((fn) => fn()),
        liveTick: (px) => { liveState.price = px; posTags.forEach((t) => t.handle.applyOptions({ title: t.base + vsLive(t.price) })); } };
    }
    return { render, botPositionHere, bookRowFor, heldPlanChart, pick: () => planViewPick };
  `)(env);
  const start = (d, width = 1400) => {
    const candle = recordingSeries();
    const r = mod.render(d, { candle, el: { clientWidth: width } });
    return Object.assign(r, { candle, d });
  };
  // The switch on the setup line, as the reader sees and taps it.
  const buttons = () => {
    const html = (dom.parts["csl-plan"] || {}).innerHTML || "";
    return [...html.matchAll(/<button type="button" class="csl-pv( is-on)?" data-view="(\w+)" aria-pressed="(true|false)"[^>]*>([^<]+)<\/button>/g)]
      .map((m) => ({ on: !!m[1], view: m[2], pressed: m[3] === "true", label: m[4] }));
  };
  const tap = (view) => dom.parts["csl-plan"].onclick({ target: { closest: () => ({ dataset: { view } }) } });
  return Object.assign(mod, L, { dom, calls, start, buttons, tap });
}
// The lines a book row should put on the chart -- entry, the targets left and
// the LIVE stop -- in the order render() creates them: the stop last, so it is
// the line left showing where a trail sits exactly on the entry.
const bookLevels = (row) => {
  const banked = new Set((row.exits || []).map((x) => x.reason));
  return [row.entry].concat(["tp1", "tp2", "tp3"].filter((k) => !banked.has(k)).map((k) => row[k]), [row.stop]);
};
const titled = (ch, name) => ch.candle.titles().find((t) => t === name || t.startsWith(name + " "));
const posApi = () => new Function(
  `${fnSrc("openBotPosition")} ${fnSrc("positionPlan")} ${fnSrc("positionLines")} ${fnSrc("positionLineTitle")}
   return { openBotPosition, positionPlan, positionLines, positionLineTitle };`)();

/* ═══════════════ 1. the position, read off the book row ═══════════════════ */
suite("the position is the open book row's own numbers");

test("openBotPosition: the OPEN row for this symbol on this market, or nothing", () => {
  const P = posApi();
  assert.equal(P.openBotPosition(BOOK, "iph", "asx"), IPH, "the symbol is matched case-blind");
  assert.equal(P.openBotPosition(BOOK, "IPH", "nasdaq"), null, "a same-named ticker on another market is not held");
  assert.equal(P.openBotPosition(BOOK, "WHC", "asx"), WHC, "the open row, never the closed trade of the same name");
  assert.equal(P.openBotPosition({ open: [], closed: [WHC_OLD] }, "WHC", "asx"), null, "a closed trade is not a position");
  assert.equal(P.openBotPosition({ open: [Object.assign({}, IPH, { status: "closed" })] }, "IPH", "asx"), null);
  assert.equal(P.openBotPosition(BOOK, "BHP", "asx"), null);
  assert.equal(P.openBotPosition(null, "IPH", "asx"), null, "no book (the fetch failed): nothing is claimed");
  const noMkt = Object.assign({}, IPH); delete noMkt.market;
  assert.equal(P.openBotPosition({ open: [noMkt] }, "IPH", "asx"), noMkt, "a row with no market is the page's own");
});

test("IPH (nothing banked, stop untouched): stop, entry and all three targets, exactly the book's", () => {
  const P = posApi();
  const pp = P.positionPlan(IPH), L = P.positionLines(pp);
  assert.deepEqual(L.map((l) => l.price), [IPH.stop, IPH.entry, IPH.tp1, IPH.tp2, IPH.tp3]);
  assert.deepEqual(L.map((l) => l.title), ["BOT SL", "BOT ENTRY", "BOT TP1", "BOT TP2", "BOT TP3"]);
  assert.deepEqual(L.map((l) => l.token), ["bearInk", "entry", "bullInk", "bullInk", "bullInk"]);
  assert.equal(pp.trailed, false);
  assert.ok(Math.abs(pp.taken - IPH.stop) < 1e-7, "entry - 1R is the stop it still has");
  assert.equal(pp.rr, IPH.rr, "R to TP2 off the fill, the book's own rr");
  assert.equal(L[0].weight, 2, "the stop is the loudest line");
  assert.notEqual(IPH.stop, PLAN_1D.stop, "(the scan's Daily stop, 3.267, is a different number)");
});

test("WHC (TP1 banked, stop trailed to entry): the LIVE stop as a trail, TP1 not drawn", () => {
  const P = posApi();
  const pp = P.positionPlan(WHC), L = P.positionLines(pp);
  assert.deepEqual(L.map((l) => l.price), [WHC.stop, WHC.entry, WHC.tp2, WHC.tp3]);
  assert.deepEqual(L.map((l) => l.title), ["BOT TRAIL SL", "BOT ENTRY", "BOT TP2", "BOT TP3"]);
  assert.equal(L[0].token, "trail", "a moved stop takes the trail colour");
  assert.ok(Math.abs(pp.taken - (WHC.entry - WHC.risk)) < 1e-12, "R is still measured off the stop as taken");
  assert.equal(pp.rr, WHC.rr, "so the R:R is the fill's 2.13, not 0.00 off a breakeven stop");
  assert.deepEqual(pp.tps.map((t) => t.banked), [true, false, false]);
});

test("EVT (stop trailed above entry) and ORG (everything banked)", () => {
  const P = posApi();
  const evt = P.positionLines(P.positionPlan(EVT));
  assert.deepEqual(evt.map((l) => [l.title, l.price]),
    [["BOT TRAIL SL", EVT.stop], ["BOT ENTRY", EVT.entry], ["BOT TP3", EVT.tp3]]);
  assert.ok(EVT.stop > EVT.entry, "(a long whose live stop sits above its entry)");
  const org = P.positionLines(P.positionPlan(ORG));
  assert.deepEqual(org.map((l) => [l.title, l.price]), [["BOT TRAIL SL", ORG.stop], ["BOT ENTRY", ORG.entry]],
    "no target is left to draw");
});

test("a target is banked by its exit row OR its tpN_hit flag; a row with no usable stop draws nothing", () => {
  const P = posApi();
  const flagOnly = Object.assign({}, IPH, { exits: [], tp1_hit: true });
  assert.deepEqual(P.positionLines(P.positionPlan(flagOnly)).map((l) => l.title),
    ["BOT SL", "BOT ENTRY", "BOT TP2", "BOT TP3"]);
  for (const bad of [{ stop: null }, { stop: NaN }, { entry: undefined }, { entry: 0 }, { entry: "3.63" }]) {
    assert.equal(P.positionPlan(Object.assign({}, IPH, bad)), null, JSON.stringify(bad));
  }
  assert.equal(P.positionPlan(null), null);
  assert.deepEqual(P.positionLines(null), []);
  // No 1R on the row (an old row): the live stop is all there is, and it is not called a trail.
  const noRisk = Object.assign({}, WHC); delete noRisk.risk;
  const pp = P.positionPlan(noRisk);
  assert.equal(pp.trailed, false);
  assert.equal(P.positionLines(pp)[0].title, "BOT SL");
  // A missing target is simply not drawn.
  const oneTp = Object.assign({}, IPH, { tp2: null, tp3: undefined });
  assert.deepEqual(P.positionLines(P.positionPlan(oneTp)).map((l) => l.price), [IPH.stop, IPH.entry, IPH.tp1]);
});

test("a short is the mirror (the book is long-only; the maths must not assume it)", () => {
  const P = posApi();
  const pp = P.positionPlan({ symbol: "X", direction: "short", entry: 10, stop: 9.5, risk: 1, tp1: 9, tp2: 8, tp3: 7, exits: [] });
  assert.equal(pp.dir, "SHORT");
  assert.equal(pp.taken, 11, "entry + 1R");
  assert.equal(pp.trailed, true);
  assert.equal(pp.rr, 2);
});

test("every line is named BOT and coloured from the chart's token table", () => {
  const P = posApi();
  for (const row of [IPH, WHC, EVT, ORG]) {
    for (const l of P.positionLines(P.positionPlan(row))) {
      assert.match(l.title, /^BOT /, "named as the position, as PhaseMap's lines are named PM");
      assert.ok(TOKENS[l.token], `${l.token} is a CHART_TOKENS key`);
    }
  }
});

test("positionLineTitle: distance from the entry and R off the stop AS TAKEN; bare on a narrow chart", () => {
  const P = posApi();
  const pp = P.positionPlan(IPH), L = P.positionLines(pp);
  assert.equal(P.positionLineTitle(L[0], pp, false), "BOT SL -23.79% · 1.0R");
  assert.equal(P.positionLineTitle(L[1], pp, false), "BOT ENTRY", "the entry's live distance is added where it is drawn");
  assert.equal(P.positionLineTitle(L[2], pp, false), "BOT TP1 +26.97% · 1.1R");
  assert.deepEqual(L.map((l) => P.positionLineTitle(l, pp, true)), L.map((l) => l.title), "bare names under 560px");
  const w = P.positionPlan(WHC), WL = P.positionLines(w);
  assert.equal(P.positionLineTitle(WL[0], w, false), "BOT TRAIL SL · at entry", "a breakeven trail says where it is");
  assert.equal(P.positionLineTitle(WL[2], w, false), "BOT TP2 +19.11% · 2.1R", "2.1R off the fill's risk, not ∞ off a zero one");
});

/* ═══════════════ 2. the chart's lines, route by route ═════════════════════ */
suite("held row + a link with no he/hs = the lines are the book's levels");

test("a deck link carries no plan of its own: the position can only come from the book", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  assert.equal(p.heldPlan, null, "no he/hs on a deck link");
  assert.deepEqual([p.market, p.symbol, p.mode], ["asx", "IPH", "vivek"]);
  assert.equal(await p.botPositionHere(), IPH);
  assert.deepEqual(p.calls.fetched, ["data/vivek_bot_book.json"], "the banner's own request (fetchJsonOnce shares it)");
  // ...and the same for every other way onto the page that is not the journal.
  for (const qs of ["s=IPH&m=asx", "m=asx&s=IPH&src=alerts&dir=bullish", "m=asx&s=iph&mode=vivek"]) {
    const q = page(qs, BOOK);
    assert.equal(q.heldPlan, null, qs);
    assert.equal(await q.botPositionHere(), IPH, qs);
  }
  assert.equal(await page("m=asx&s=BHP&mode=vivek", BOOK).botPositionHere(), null, "not held: nothing to draw");
  assert.equal(await page("m=asx&s=IPH&mode=vivek", null).botPositionHere(), null, "the book did not load");
});

test("a book that did not load is SAID: a held name's scan lines must not read as 'not held'", async () => {
  const said = (p) => (p.dom.parts["csl-book"] || {}).innerHTML || "";
  // Nothing came back, or a 200 that is not a book (journal.js calls that a failed load too).
  for (const bad of [null, {}, { open: "nope" }]) {
    const p = page("m=asx&s=iph&mode=vivek", bad);
    const row = await p.botPositionHere().catch(() => "threw");
    assert.ok(row === null || row === "threw", "no row either way");
    assert.match(said(p), /Bot book didn't load: can't tell if IPH is held<\/span>$/, JSON.stringify(bad));
    assert.match(said(p), /title="The bot's book file didn't load, so the lines on this chart may not be the bot's own\./);
  }
  // A book that loaded says nothing extra, held or not.
  for (const s of ["IPH", "BHP"]) {
    const p = page(`m=asx&s=${s}&mode=vivek`, BOOK);
    await p.botPositionHere();
    assert.equal(said(p), "", s);
  }
  // The first read failed and the next one answered (a failed read is asked
  // again): the words go as the BOT lines arrive, never both.
  let reads = 0;
  const p = page("m=asx&s=IPH&mode=vivek", () => (reads++ ? BOOK : null));
  assert.equal(await p.botPositionHere(), null);
  assert.ok(said(p));
  assert.equal(await p.botPositionHere(), IPH);
  assert.equal(said(p), "", "no 'didn't load' beside lines read off that book");
  // It is a ticker off the address bar: escaped.
  const x = page("m=asx&s=%3Cb%3Ex&mode=vivek", null);
  await x.botPositionHere();
  assert.ok(/&lt;B&gt;X is held/.test(said(x)) && !/<b>x/i.test(said(x)), said(x));
  assert.match(CSS, /\.csl-book \{ color: var\(--amber\); \}/);
});

test("DECK LINK, HELD NAME: the price lines equal the book's entry, live stop and targets", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const ch = p.start(scanRow());
  // Before the book answers, the route's own plan is up: the scan's Daily ladder.
  assert.deepEqual(ch.candle.titles().map((t) => t.split(" ")[0]), ["200", "SL", "ENTRY", "TP1", "TP2", "TP3"]);
  assert.ok(ch.candle.prices().includes(PLAN_1D.stop), "the scan's stop line, 3.267");

  ch.adoptPosition(await p.botPositionHere());

  assert.deepEqual(ch.candle.prices(), [IPH.entry, IPH.tp1, IPH.tp2, IPH.tp3, IPH.stop],
    "exactly the book's levels, and nothing else on the series");
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH));
  assert.equal(titled(ch, "BOT SL"), ch.candle.titles()[4], "the stop is created last: it draws over a line at its price");
  assert.ok(ch.candle.titles().every((t) => /^BOT (SL|ENTRY|TP[123])\b/.test(t)), ch.candle.titles().join(" | "));
  assert.ok(!ch.candle.prices().includes(PLAN_1D.stop), "the scan's 3.267 stop is no longer drawn under the position");
  assert.ok(ch.candle.drawn().every((o) => o.lineStyle === LC.LineStyle.Solid && o.axisLabelVisible),
    "solid, where a plan's lines are dashed");
  assert.deepEqual(ch.candle.drawn().map((o) => o.color),
    [C("entry"), C("bullInk"), C("bullInk"), C("bullInk"), C("bearInk")]);
  assert.deepEqual(ch.candle.drawn().map((o) => o.lineWidth), [1, 1, 1, 1, 2], "and it is the heaviest");
  assert.equal(ch.view(), "position", "the position is the default");
  // The words under the chart are the position's too.
  assert.match(p.dom.byId["#cf-metrics"].innerHTML, /Bot position<\/span><span class="cfm-val green">LONG/);
  assert.match(p.dom.byId["#cf-analysis"].textContent, /^Claude's position \(bot book\): LONG taken 15 Dec at A\$3\.630/);
  assert.match(p.dom.byId["#cf-analysis"].textContent, /The stop is A\$2\.767, as taken/);
  assert.ok(!/3\.267/.test(p.dom.byId["#cf-metrics"].innerHTML + p.dom.byId["#cf-analysis"].textContent));
  // "My size" and ⧉ Plan read the trade as filled, under its own name.
  assert.deepEqual(ch.d._activeLevels, { entry: IPH.entry, stop: IPH.entry - IPH.risk, tp1: IPH.tp1, tp2: IPH.tp2,
    tp3: IPH.tp3, rr: 3.05, dir: "LONG", grade: "A", tag: "Bot position, as taken" });
  assert.ok(p.calls.recalc >= 1 || p.calls.size >= 1, "the size line is re-read against the position");
});

test("the BOT ENTRY tag carries the distance from price, and follows the live quote", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const ch = p.start(scanRow());
  ch.adoptPosition(await p.botPositionHere());
  assert.equal(titled(ch, "BOT ENTRY"), "BOT ENTRY -0.55% vs scan", "before a quote: against the scan row's price, named");
  ch.liveTick(3.7);
  assert.equal(titled(ch, "BOT ENTRY"), "BOT ENTRY -1.89% vs live");
  assert.equal(titled(ch, "BOT SL"), "BOT SL -23.79% · 1.0R", "the others are measured from the entry and do not move");
  assert.equal(titled(ch, "BOT TP1"), "BOT TP1 +26.97% · 1.1R");
});

test("a timeframe switch in position view redraws no scan ladder", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const ch = p.start(scanRow());
  ch.adoptPosition(await p.botPositionHere());
  const before = p.calls.vkFooter.length;
  for (const tf of ["3D", "1W", "1D"]) {
    ch.selectTF(tf);
    assert.deepEqual(ch.candle.prices(), bookLevels(IPH), `${tf}: still the book's levels only`);
    assert.equal(ch.d._activeTf, tf);
    assert.equal(ch.d._activeLevels.tag, "Bot position, as taken", "the size line keeps sizing the position");
  }
  assert.equal(p.calls.vkFooter.length, before, "the scan footer does not overwrite the position's");
});

test("the scan's plan is one tap away, never drawn with the position, and the tap is reversible", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const ch = p.start(scanRow());
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(p.buttons(), [
    { on: true, view: "position", pressed: true, label: "Position" },
    { on: false, view: "lens", pressed: false, label: "Scan plan" }], "two buttons, the position lit");
  assert.equal(p.dom.parts["csl-plan"].attrs.role, "group");
  assert.equal(p.dom.parts["csl-pos"].movedAfterMe, p.dom.parts["csl-plan"], "it sits straight after the position banner");

  p.tap("lens");
  assert.equal(ch.view(), "lens");
  assert.ok(ch.candle.titles().every((t) => !/^BOT /.test(t)), "no BOT line while the scan plan is up");
  assert.deepEqual(ch.candle.prices(),
    [PLAN_1D.level, PLAN_1D.stop, PLAN_1D.entry, PLAN_1D.tp1, PLAN_1D.tp2, PLAN_1D.tp3], "the Daily scan ladder");
  assert.ok(ch.candle.drawn().every((o) => o.lineStyle !== LC.LineStyle.Solid), "dashed / dotted: visibly the plan");
  assert.equal(ch.d._activeLevels, PLAN_1D, "and the size line follows the plan on screen");
  assert.equal(p.calls.vkFooter[p.calls.vkFooter.length - 1], "1D", "the scan footer is back");
  assert.deepEqual(p.buttons().map((b) => [b.view, b.pressed]), [["position", false], ["lens", true]]);

  ch.selectTF("3D");
  assert.deepEqual(ch.candle.prices(),
    [PLAN_3D.level, PLAN_3D.stop, PLAN_3D.entry, PLAN_3D.tp1, PLAN_3D.tp2, PLAN_3D.tp3]);

  p.tap("position");
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH), "back to the book's levels, alone");
  assert.equal(ch.d._activeLevels.tag, "Bot position, as taken");
  p.tap("position");
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH), "tapping the lit button draws nothing twice");
  // The buttons are rebuilt on each paint. A press made from the keyboard
  // keeps its place (focus returns to the lit button); a paint nobody
  // pressed for never takes focus.
  assert.equal(p.dom.parts["csl-plan"].refocused, 0, "no focus is taken by a mouse tap or the first paint");
  p.dom.parts["csl-plan"].holdsFocus = true;
  p.tap("lens");
  assert.equal(p.dom.parts["csl-plan"].refocused, 1);
});

test("the tap is remembered for the page, not stored: a re-render keeps it, a new page opens on the position", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const a = p.start(scanRow());
  a.adoptPosition(await p.botPositionHere());
  assert.equal(p.pick(), null);
  p.tap("lens");
  assert.equal(p.pick(), "lens");
  a.tearDown();
  assert.deepEqual(a.candle.titles().filter((t) => /^BOT /.test(t)), []);
  const b = p.start(scanRow());                       // render() again, same page
  b.adoptPosition(await p.botPositionHere());
  assert.equal(b.view(), "lens", "the reader's choice survives a re-render");
  assert.deepEqual(p.buttons().map((x) => x.pressed), [false, true], "with the switch still offered");
  const fresh = page("m=asx&s=IPH&mode=vivek", BOOK);  // a new page load
  const c = fresh.start(scanRow());
  c.adoptPosition(await fresh.botPositionHere());
  assert.equal(c.view(), "position");
  for (const fn of ["paintPlanSwitch", "applyPlanView", "adoptPosition"]) {
    const src = fn === "paintPlanSwitch" ? constSrc(fn) : fnSrc(fn);
    assert.ok(!/localStorage|sessionStorage/.test(src), `${fn} stores nothing`);
  }
  assert.match(CODE, /\n  let planViewPick = null;/, "module scope: one per page load");
});

test("a render torn down before the book answers draws nothing; a name that is not held is untouched", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const ch = p.start(scanRow());
  const ladder = ch.candle.prices();
  ch.tearDown();
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.prices(), ladder, "a late answer cannot draw on a dead chart");
  const q = page("m=asx&s=BHP&mode=vivek", BOOK);
  const other = q.start(Object.assign(scanRow(), { symbol: "BHP" }));
  other.adoptPosition(await q.botPositionHere());
  assert.deepEqual(other.candle.prices(), ladder, "the scan ladder, exactly as before");
  assert.equal(other.view(), "lens");
  assert.equal(q.dom.parts["csl-plan"], undefined, "no switch where there is no position");
  assert.equal(q.dom.byId["#cf-analysis"].textContent, "", "and the position footer is never written");
});

test("the scan's chips go with the scan's plan; PhaseMap's stay, named as PhaseMap's", async () => {
  const p = page("m=asx&s=WHC&mode=vivek", BOOK);
  const chips = p.dom.byId["#ct-chips"];
  const ch = p.start(scanRow());
  assert.equal(chips.hidden, false, "the scan's plan is up: so are its chips");
  ch.adoptPosition(await p.botPositionHere());
  assert.equal(chips.hidden, true, "\"WATCHING (no trigger)\" is not said under a held LONG with TP1 banked");
  p.tap("lens");
  assert.equal(chips.hidden, false, "one tap brings the plan and its chips back");
  p.tap("position");
  assert.equal(chips.hidden, true);
  ch.tearDown();
  assert.equal(chips.hidden, false, "static markup: the next render starts with it showing");
  // PhaseMap's zones stay drawn under the position, so its tags do too.
  const q = page("m=asx&s=WHC&mode=vivek", BOOK);
  const pmChips = q.dom.byId["#ct-chips"];
  const pm = q.start({ symbol: "WHC", _pm: true, _fallback: true, currency_symbol: "A$", entry: 7.4, stop: 7, price: 7.4,
    level_lines: [], timeframes: {}, default_tf: "1D" });
  assert.equal(pmChips.cls.has("is-pm"), false, "over its own plan they need no name");
  pm.adoptPosition(await q.botPositionHere());
  assert.deepEqual([pmChips.hidden, pmChips.cls.has("is-pm")], [false, true]);
  q.tap("lens");
  assert.deepEqual([pmChips.hidden, pmChips.cls.has("is-pm")], [false, false]);
  q.tap("position");
  pm.tearDown();
  assert.equal(pmChips.cls.has("is-pm"), false);
  const css = fs.readFileSync(path.join(ROOT, "public", "css", "chart.css"), "utf8");
  assert.match(css, /\.ct-chips\[hidden\] \{ display: none; \}/, "a class-level display needs its own [hidden] rule");
  assert.match(css, /\.ct-chips\.is-pm::before \{\s*content: "PhaseMap";/);
});

test("the scan's read on the setup line goes with the scan's plan too, and never moves the chart", async () => {
  const p = page("m=asx&s=WHC&mode=vivek", BOOK);
  // What renderTFSetups writes on render(), before the book is asked.
  const mtf = () => p.dom.setLinePart("csl-mtf", "s-armed", "D armed \u00b7 R:R 4.88");
  mtf();
  const read = p.dom.parts["csl-mtf"];
  const seen = () => read.style.visibility !== "hidden";
  const ch = p.start(scanRow());
  assert.equal(seen(), true, "the scan's plan is up: so is its read");
  ch.adoptPosition(await p.botPositionHere());
  assert.equal(seen(), false, "\"R:R 4.88\" is not said over a position whose own R:R is 2.13");
  // Out of sight, never out of the flow: on a phone the read can wrap onto a
  // row of its own, and a row that comes and goes with the tap moves the chart.
  assert.deepEqual([read.hidden, read.style.display, p.dom.parts["csl-mtf"] === read], [false, undefined, true]);
  p.tap("lens");
  assert.equal(seen(), true, "one tap brings the plan and its read back");
  ch.selectTF("3D");
  assert.equal(seen(), true);
  p.tap("position");
  assert.equal(seen(), false);
  ch.selectTF("1D");
  assert.equal(seen(), false, "a timeframe switch does not bring it back over the position");
  // A name that is not held keeps it, and so does a held one opened by its
  // reader on the scan's plan (the choice a re-render keeps).
  const q = page("m=asx&s=BHP&mode=vivek", BOOK);
  q.dom.setLinePart("csl-mtf", "s-armed", "D armed");
  q.start(scanRow()).adoptPosition(await q.botPositionHere());
  assert.notEqual(q.dom.parts["csl-mtf"].style.visibility, "hidden");
  p.tap("lens");
  ch.tearDown();
  p.start(scanRow()).adoptPosition(await p.botPositionHere());
  assert.equal(seen(), true);
});

test("the switch tapped during a replay does not bring back what the replay cut", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const d = scanRow();
  const mark = { time: 1797811200, text: "retest" };
  d.timeframes["1D"].markers = [mark];
  const ch = p.start(d);
  ch.adoptPosition(await p.botPositionHere());
  const full = ch.candle.markerSets.length, flashes = ch.flashSets.length;
  assert.deepEqual(ch.candle.markerSets[full - 1], [mark], "(outside a replay every paint sets the full list)");
  ch.replayCtl.active = true;                          // scrubbed to a bar before that mark
  p.tap("lens");
  p.tap("position");
  assert.equal(ch.candle.markerSets.length, full, "the marks stay as rApply cut them");
  assert.equal(ch.flashSets.length, flashes, "and so do the flashed bars");
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH), "the lines still follow the tap");
  ch.replayCtl.active = false;
  p.tap("lens");
  assert.equal(ch.candle.markerSets.length, full + 1);
  // Leaving a replay repaints through applyTF, after `active` is cleared.
  const src = fnSrc("initReplay");
  assert.match(src, /function exit\(\) \{[\s\S]*?replayCtl\.active = false;[\s\S]*?applyTF\(curTF\);/);
  assert.match(fnSrc("applyTF"), /if \(replayCtl\.active\) replayCtl\.abort\(\);/);
});

test("a phone-width chart prints the bare names", async () => {
  const p = page("m=asx&s=WHC&mode=vivek", BOOK);
  const ch = p.start(scanRow(), 322);
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.titles(), ["BOT ENTRY", "BOT TP2", "BOT TP3", "BOT TRAIL SL"]);
  assert.deepEqual(ch.candle.prices(), bookLevels(WHC));
  const stopLine = ch.candle.drawn()[3], entryLine = ch.candle.drawn()[0];
  assert.equal(stopLine.color, C("trail"));
  assert.ok(stopLine.price === entryLine.price && stopLine.lineWidth > entryLine.lineWidth,
    "a breakeven trail lies on the entry line: created after it and heavier, the trail is what shows");
  // The line is the LIVE stop; what "My size" and ⧉ Plan read is the trade as
  // filled -- a stop trailed to breakeven would size a position off zero risk.
  assert.equal(ch.d._activeLevels.stop, WHC.entry - WHC.risk);
  assert.ok(ch.d._activeLevels.stop < WHC.entry && stopLine.price === WHC.entry);
});

test("JOURNAL LINK, same open trade: the same BOT lines replace the link's numbers; no switch", async () => {
  const p = page(journalQS(WHC), BOOK);
  assert.deepEqual(p.heldPlan, { entry: WHC.entry, stop: WHC.stop, tp1: WHC.tp1, tp2: WHC.tp2, tp3: WHC.tp3, dir: "LONG" });
  const row = p.bookRowFor(BOOK, p.symbol, p.heldPlan);
  assert.equal(row, WHC);
  const d = p.heldPlanChart(p.symbol, p.heldPlan, row);
  d._heldRow = row;                                   // heldPlanFallback
  const ch = p.start(d);
  assert.deepEqual(ch.candle.titles().map((t) => t.split(/ [+-]| ·/)[0]),
    ["SL (as taken)", "TRAIL SL", "ENTRY", "TP1 ✓", "TP2", "TP3"], "the link's own lines, first");
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.prices(), bookLevels(WHC), "then the one position drawing every route shares");
  assert.deepEqual(ch.candle.titles().map((t) => t.split(/ [+-]| ·/)[0]),
    ["BOT ENTRY", "BOT TP2", "BOT TP3", "BOT TRAIL SL"]);
  assert.equal(ch.lensPlan, null);
  assert.equal(p.dom.parts["csl-plan"], undefined, "a journal link has no other plan to switch to");
  assert.match(p.dom.byId["#cf-analysis"].textContent, /trailed from A\$6\.593 as taken/);
  assert.ok(!/Tap "/.test(p.dom.byId["#cf-analysis"].textContent));
  assert.match(fnSrc("heldPlanFallback"), /const row = bookRowFor\(book, SYM, plan\);\s*const d = heldPlanChart\(SYM, plan, row\);[\s\S]*?d\._heldRow = row;/);
});

test("JOURNAL LINK, a closed trade of a name held again: the link keeps its own lines", async () => {
  const p = page(journalQS(WHC_OLD), BOOK);
  const row = p.bookRowFor(BOOK, p.symbol, p.heldPlan);
  assert.equal(row, WHC_OLD, "the link is the CLOSED trade");
  const d = p.heldPlanChart(p.symbol, p.heldPlan, row);
  d._heldRow = row;
  const ch = p.start(d);
  const own = ch.candle.prices();
  assert.equal(await p.botPositionHere(), WHC, "(the name is held again, by a later fill)");
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.prices(), own, "the live trade's lines are not drawn over another trade's chart");
  assert.ok(ch.candle.titles().every((t) => !/^BOT /.test(t)));
  assert.equal(p.dom.byId["#cf-analysis"].textContent, "");
  // ...and a link whose row is not in the published book at all.
  const stray = page(journalQS(Object.assign({}, WHC, { entry: 7.0 })), BOOK);
  const d2 = stray.heldPlanChart(stray.symbol, stray.heldPlan, stray.bookRowFor(BOOK, stray.symbol, stray.heldPlan));
  d2._heldRow = null;
  const ch2 = stray.start(d2);
  const own2 = ch2.candle.prices();
  ch2.adoptPosition(await stray.botPositionHere());
  assert.deepEqual(ch2.candle.prices(), own2);
});

test("JOURNAL LINK, a trade under 1.5R to TP2: the LOW R:R chip prints the number", () => {
  // MMSI's fill (0.81R to TP2), as its journal link will read once it closes.
  const MMSI = { symbol: "MMSI", market: "nasdaq", direction: "long", entry: 90.09, stop: 75.911, risk: 14.179,
    tp1: 94.75, tp2: 101.6, tp3: 108.08, exits: [], status: "closed", exit_reason: "stop" };
  const p = page(journalQS(MMSI), { open: [], closed: [MMSI] });
  const d = p.heldPlanChart(p.symbol, p.heldPlan, p.bookRowFor({ open: [], closed: [MMSI] }, p.symbol, p.heldPlan));
  assert.deepEqual([d.rr, d.low_rr, d.rr_text], [0.81, true, "0.81:1"], "the scan's own form (scan.py rr_text)");
  const dom = fakeDom();
  new Function("$", "tvSymbolFor", `${fnSrc("fmt")} ${fnSrc("footer")} return footer;`)(dom.$, (x) => x)(d);
  assert.match(dom.byId["#cf-lowrr"].innerHTML, /LOW R:R \(0\.81:1\)/);
  assert.ok(!/undefined|NaN/.test(Object.values(dom.byId).map((e) => e.innerHTML + e.textContent).join(" ")));
  const ok = p.heldPlanChart("WHC", { entry: WHC.entry, stop: WHC.stop, tp1: WHC.tp1, tp2: WHC.tp2, tp3: WHC.tp3, dir: "LONG" }, WHC);
  assert.deepEqual([ok.low_rr, ok.rr_text], [false, "2.13:1"]);
});

test("MOMENTUM: the BOT lines are added beside the Auto box; nothing of that lens is replaced", async () => {
  const p = page("s=IPH&m=asx&src=momentum", BOOK);
  assert.equal(p.mode, "momentum");
  const auto = { entry: 3.6, stop: 3.9, tp1: 3.3, tp2: 3.0, tp3: 2.7, rr: 3, dir: "SHORT" };
  const d = { symbol: "IPH", _momentum: true, currency_symbol: "A$", entry: 3.6, stop: 3.9, price: 3.65,
    level_lines: [], timeframes: {}, default_tf: "1D", _activeLevels: auto, _activeTf: "1D" };
  const ch = p.start(d);
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH), "the position is on the chart here too");
  assert.equal(ch.d._activeLevels, auto, "My size and ⧉ Plan stay on the Auto plan");
  assert.equal(p.dom.byId["#cf-analysis"].textContent, "", "the Momentum footer is not overwritten");
  assert.equal(ch.lensPlan, null);
  assert.equal(p.dom.parts["csl-plan"], undefined, "no switch: the Auto box is not taken down");
});

test("a chart with no plan of its own (PhaseMap-only, no entry) still draws and sizes the position", async () => {
  const p = page("m=asx&s=IPH&mode=vivek", BOOK);
  const d = { symbol: "IPH", _pm: true, _fallback: true, currency_symbol: "A$", entry: null, stop: null, price: 3.65,
    level_lines: [], timeframes: {}, default_tf: "1D" };
  const ch = p.start(d);
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH));
  assert.equal(ch.lensPlan, null);
  assert.equal(p.dom.parts["csl-plan"], undefined);
  assert.equal(p.calls.size, 1, "the hidden size line is wired once the book supplies a plan");
  assert.ok(!/Tap "/.test(p.dom.byId["#cf-analysis"].textContent), "no tap is offered where there is no other plan");
});

test("a route with its own static plan (Specs) swaps it for the position, and back", async () => {
  const p = page("m=asx&s=IPH&mode=spec", BOOK);
  assert.equal(p.mode, "spec");
  const d = { symbol: "IPH", _fallback: true, currency_symbol: "A$", entry: 3.4, stop: 3.1, target: 4.2, price: 3.65,
    level_lines: [{ price: 3.1, color: C("bearInk"), title: "STOP" }, { price: 3.4, color: C("entry"), title: "ENTRY" },
                  { price: 4.2, color: C("bullInk"), title: "TARGET" }], timeframes: {}, default_tf: "1D" };
  const ch = p.start(d);
  assert.deepEqual(ch.candle.prices(), [3.1, 3.4, 4.2]);
  ch.adoptPosition(await p.botPositionHere());
  assert.deepEqual(ch.candle.prices(), bookLevels(IPH));
  assert.deepEqual(p.buttons().map((b) => b.label), ["Position", "Specs plan"]);
  p.tap("lens");
  assert.deepEqual(ch.candle.prices(), [3.1, 3.4, 4.2], "the row's own three lines, alone again");
  assert.equal(ch.d._activeLevels, undefined, "back to the row's top-level plan");
  assert.equal(p.calls.footer, 1, "and its own footer");
});

/* ═══════════════ 3. the write-up is the plan on screen's ══════════════════ */
suite("the paragraph never presents one timeframe's numbers as another's");

const writeup = () => new Function(
  `${constSrc("VK_TF_NAME")} ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
   ${fnSrc("fmt")} ${fnSrc("vivekWriteup")} return vivekWriteup;`)();

test("IPH on Daily (headline plan 3-Day): the Daily plan's own numbers, then the 3-Day paragraph under its name", () => {
  const txt = writeup()(scanRow(), PLAN_1D, "1D", false);
  assert.equal(txt,
    "Daily plan, the lines on this chart: RETEST trigger fired — entry A$3.551, stop A$3.267, " +
    "targets TP1 A$3.964 / TP2 A$4.182 / TP3 A$4.973, 2.22R to TP2. " +
    "The scan's headline plan is the 3-Day one, not these lines: " + IPH_ANALYSIS);
  const label = txt.indexOf("The scan's headline plan is the 3-Day one");
  assert.ok(label > 0 && txt.indexOf("A$2.776") > label && txt.indexOf("A$3.650") > label,
    "the 3-Day plan's entry and stop appear only after they are named as the 3-Day plan's");
  assert.ok(!/on the Daily timeframe/.test(txt), "the old closing line called the 3-Day numbers the Daily plan");
});

test("on the headline plan's own timeframe the engine's paragraph stands, with its own timeframe named", () => {
  assert.equal(writeup()(scanRow(), PLAN_3D, "3D", false),
    IPH_ANALYSIS + "  Entry is the RECLAIM trigger price on the 3-Day timeframe — a fired setup. ");
});

test("a watching timeframe says so, in its own numbers", () => {
  const txt = writeup()(scanRow(), PLAN_1W, "1W", false);
  assert.match(txt, /^Weekly plan, the lines on this chart: WATCHING, no trigger has fired yet and the entry is indicative — entry A\$3\.650, stop A\$2\.677, targets TP1 A\$4\.872 \/ TP2 A\$5\.523 \/ TP3 A\$6\.550, 1\.93R to TP2\. The scan's headline plan is the 3-Day one, not these lines: IPH is bouncing/);
});

test("a row whose headline IS Daily, and an older row with no headline_tf, read exactly as before", () => {
  const w = writeup();
  const daily = Object.assign(scanRow(), { headline_tf: "1D", analysis: "PARA." });
  assert.equal(w(daily, PLAN_1D, "1D", false), "PARA.  Entry is the RETEST trigger price on the Daily timeframe — a fired setup. ");
  const old = Object.assign(scanRow(), { analysis: "PARA." }); delete old.headline_tf;
  assert.equal(w(old, PLAN_1D, "1D", false), "PARA.  Entry is the RETEST trigger price on the Daily timeframe — a fired setup. ");
  assert.equal(w(old, PLAN_1W, "1W", false),
    "PARA.  WATCHING: price is near the 200 SMA but no trigger has fired yet; entry shown is indicative. ");
  assert.equal(w(Object.assign({}, old, { analysis: "" }), { armed: true }, "1D", false),
    "Entry is the trigger price on the Daily timeframe — a fired setup. ");
});

test("a timeframe that borrows the Daily plan is read as the Daily plan", () => {
  const w = writeup();
  const ref = "4H view: its candles/SMAs are real 4H, but the trade levels shown are the Daily plan (no separate 4H plan). ";
  const daily = Object.assign(scanRow(), { headline_tf: "1D", analysis: "PARA." });
  assert.equal(w(daily, PLAN_1D, "4H", true),
    "PARA.  " + ref + "Entry is the RETEST trigger price on the Daily timeframe — a fired setup. ",
    "headline Daily: the paragraph IS the plan drawn");
  const txt = w(scanRow(), PLAN_1D, "4H", true);
  assert.ok(txt.startsWith("Daily plan, the lines on this chart: RETEST trigger fired — entry A$3.551, stop A$3.267"), txt);
  assert.ok(txt.includes(ref) && txt.indexOf(ref) < txt.indexOf("The scan's headline plan is the 3-Day one"));
});

test("only the ENGINE's paragraph is named a headline plan; the stock sentence is not", () => {
  const stock = Object.assign(scanRow(), { analysis: "VIVEK 5.0 plan off the 200 SMA.", analysis_scan: false });
  const txt = writeup()(stock, PLAN_1D, "1D", false);
  assert.ok(txt.startsWith("Daily plan, the lines on this chart:"));
  assert.ok(txt.endsWith("VIVEK 5.0 plan off the 200 SMA."));
  assert.ok(!/headline plan/.test(txt));
  assert.ok(writeup()(Object.assign(scanRow(), { analysis: "" }), PLAN_1D, "1D", false).endsWith("2.22R to TP2. "));
});

test("the footer prints that paragraph, and the chart is told the headline timeframe", () => {
  const els = {};
  const $ = (s) => (els[s] = els[s] || { classList: { add() {} }, innerHTML: "", textContent: "", hidden: true });
  const footer = new Function("$", "smaTfCode",
    `${constSrc("VK_TF_NAME")} ${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}
     ${fnSrc("fmt")} ${fnSrc("vivekWriteup")} ${fnSrc("renderVivekFooter")}
     return renderVivekFooter;`)($, () => "D");
  footer(scanRow(), PLAN_1D, "1D");
  assert.equal(els["#cf-analysis"].textContent, writeup()(scanRow(), PLAN_1D, "1D", false));
  assert.match(fnSrc("vivekFallback"), /headline_tf: m\.headline_tf \|\| null, analysis_scan: !!m\.analysis,/);
  assert.match(fnSrc("footer"), /renderVivekFooter\(d, d, d\.headline_tf \|\| d\.default_tf \|\| "1D"\);/,
    "the first paint names the top-level (headline) plan by its own timeframe");
});

/* ═══════════════ 4. the position in words ═════════════════════════════════ */
suite("the position's footer and paragraph");

const words = () => new Function("$",
  `${constSrc("esc")} ${constSrc("VK_TF_NAME")} ${fnSrc("fmt")} ${fnSrc("positionPlan")} ${fnSrc("bookDay")}
   ${fnSrc("positionWriteup")} ${fnSrc("renderPositionFooter")}
   return { positionPlan, bookDay, positionWriteup, renderPositionFooter };`);
const cells = (html) => [...html.matchAll(/<span class="cfm-label">([^<]*)<\/span><span class="cfm-val ([^"]*)">([^<]*)<\/span>/g)]
  .map((m) => [m[1], m[3], m[2].trim()]);

test("bookDay: a book date is a calendar day, printed as the banner prints it", () => {
  const W = words()(() => null);
  assert.equal(W.bookDay("2026-12-15"), "15 Dec");
  assert.equal(W.bookDay("2026-03-01"), "1 Mar");
  assert.equal(W.bookDay(""), "");
  assert.equal(W.bookDay("soon"), "soon", "anything else is passed through, never 'Invalid Date'");
});

test("IPH: nine cells, the fill's numbers, the setup it was taken on", () => {
  const els = {};
  const $ = (s) => (els[s] = els[s] || { cls: [], classList: { add(c) { els[s].cls.push(c); } }, innerHTML: "x", textContent: "" });
  const W = words()($);
  const d = { currency_symbol: "A$" };
  W.renderPositionFooter(d, W.positionPlan(IPH), { name: "Scan plan", what: "the scanner's current plan" });
  assert.deepEqual(cells(els["#cf-metrics"].innerHTML), [
    ["Bot position", "LONG", "green"], ["Taken", "15 Dec", ""], ["Entry", "A$3.630", ""], ["SL", "A$2.767", "red"],
    ["TP1 · 25%", "A$4.609", "green"], ["TP2 · 50%", "A$6.260", "green"], ["TP3 · 15%", "A$8.007", "green"],
    ["R:R → TP2", "3.05", "green"], ["Setup", "3D reclaim", ""]]);
  assert.deepEqual(els["#cf-metrics"].cls, ["cf-metrics-vk"], "the nine-cell strip keeps the phone's 3-column grid");
  assert.equal(els["#cf-lowrr"].innerHTML, "", "the scan plan's LOW R:R chip is not the position's");
  assert.equal(els["#cf-analysis"].textContent,
    "Claude's position (bot book): LONG taken 15 Dec at A$3.630 as a 3-Day reclaim, grade A at entry. " +
    "The stop is A$2.767, as taken (entry − 1R). " +
    "Targets left: TP1 A$4.609, TP2 A$6.260, TP3 A$8.007; 3.05R to TP2 from the fill. " +
    "The BOT lines are the position's own numbers from the book, not a live scan read. " +
    "Tap \"Scan plan\" above the chart for the scanner's current plan.");
});

test("a trailed stop is a Trail SL beside the stop as taken; banked targets are ticked and named", () => {
  const els = {};
  const $ = (s) => (els[s] = els[s] || { classList: { add() {} }, innerHTML: "", textContent: "" });
  const W = words()($);
  W.renderPositionFooter({ currency_symbol: "A$" }, W.positionPlan(WHC), null);
  const c = cells(els["#cf-metrics"].innerHTML);
  assert.deepEqual(c[3], ["Trail SL", "A$7.245", "amber"]);
  assert.deepEqual(c[4], ["TP1 · 25% ✓", "A$7.954", "green"]);
  assert.deepEqual(c[8], ["SL as taken", "A$6.593", "red"]);
  assert.equal(c.length, 9);
  assert.equal(els["#cf-analysis"].textContent,
    "Claude's position (bot book): LONG taken 11 Nov at A$7.245 as a 3-Day reclaim, grade A+ at entry. " +
    "The stop is now A$7.245, trailed from A$6.593 as taken. Banked: TP1. " +
    "Targets left: TP2 A$8.630, TP3 A$9.070; 2.13R to TP2 from the fill. " +
    "The BOT lines are the position's own numbers from the book, not a live scan read.");
  const org = W.positionWriteup({ currency_symbol: "A$" }, W.positionPlan(ORG), null);
  assert.match(org, /Banked: TP1, TP2, TP3\. Every target is banked; the trail manages what is left\. /);
  const evt = W.positionWriteup({ currency_symbol: "A$" }, W.positionPlan(EVT), null);
  assert.match(evt, /Banked: TP1, TP2\. Target left: TP3 A\$17\.170\. The BOT lines/, "one target left, and no R-to-TP2 once TP2 is banked");
  assert.ok(!/disclaimer|not financial advice/i.test(org + evt));
});

/* ═══════════════ 5. the line above the chart ══════════════════════════════ */
suite("the line above the chart names the target that is left");

// wireBotPosBanner itself, run on a book row: the words it puts on the line.
const banner = async (row, scanDir) => {
  const parts = {};
  await new Function("market", "symbol", "document", "fetchJsonOnce", "setLinePart",
    `${constSrc("esc")} ${fnSrc("openBotPosition")} ${fnSrc("positionPlan")} ${fnSrc("wireBotPosBanner")} return wireBotPosBanner;`)(
    row.market, row.symbol, { querySelector: () => ({}) },
    (url) => Promise.resolve(/bot_book/.test(url) ? { open: [row] }
      : { results: scanDir ? [{ symbol: row.symbol, dir: scanDir }] : [] }),
    (part, cls, html) => { parts[part] = html; })();
  assert.ok(parts["csl-pos"], "the banner was written");
  return parts["csl-pos"].replace(/<[^>]*>/g, "");
};
const after = (words) => words.slice(words.indexOf("SL "));

test("TP1 until it is banked, then the next one left; none when all three are", async () => {
  assert.equal(after(await banner(IPH)), "SL 2.77 \u00b7 TP1 4.61");
  // It said "TP1 7.95" here while the panel under it ticked TP1.
  assert.equal(after(await banner(WHC)), "SL 7.24 (6.59 as taken) \u00b7 TP2 8.63");
  assert.equal(after(await banner(EVT)), "SL 14.55 (12.31 as taken) \u00b7 TP3 17.17", "both banked: TP3, not the trail's own price again");
  assert.equal(after(await banner(ORG)), "SL 11.51 (10.46 as taken)", "every target banked: the line ends at the stop");
  // Banked by its flag alone, as the BOT lines count it; a missing rung is stepped over.
  assert.equal(after(await banner(Object.assign({}, IPH, { tp1_hit: true }))), "SL 2.77 \u00b7 TP2 6.26");
  assert.equal(after(await banner(Object.assign({}, WHC, { tp2: null }))), "SL 7.24 (6.59 as taken) \u00b7 TP3 9.07");
  assert.equal(after(await banner(Object.assign({}, IPH, { tp1: null, tp2: null, tp3: null }))), "SL 2.77", "never \"TP1 \u2014\"");
  // The flip chip still follows it.
  assert.equal(after(await banner(WHC, "SHORT")),
    "SL 7.24 (6.59 as taken) \u00b7 TP2 8.63 \u26a0 now reads SHORT \u00b7 was A+ LONG reclaim");
});

test("the target on the line is the first BOT target drawn under it", async () => {
  const P = posApi();
  for (const row of [IPH, WHC, EVT, ORG]) {
    const first = P.positionLines(P.positionPlan(row)).find((l) => /^tp/.test(l.key));
    const said = /\bTP\d [\d.]+/g;
    assert.deepEqual((await banner(row)).match(said) || [],
      first ? [`${first.title.replace("BOT ", "")} ${first.price.toFixed(2)}`] : [], row.symbol);
  }
});

test("chart.html's own words for the BOT CELL chip name no setup, so none can go stale there", () => {
  // It still said "HIGH CONVICTION" after the badge became a plain BOT CELL tag,
  // and "3D reclaim" after the bot stopped trading it. The setups are header()'s
  // to name, off the table tests/test_conviction.py pins.
  const html = fs.readFileSync(path.join(ROOT, "public", "chart.html"), "utf8");
  const chip = /<span class="ct-hiconv" id="ct-hiconv"([^>]*)>([^<]*)<\/span>/.exec(html);
  assert.ok(chip, "the chip is on the page");
  assert.match(chip[1], /\bhidden\b/, "and hidden until the name is in a cell");
  assert.equal(chip[2], "BOT CELL");
  assert.match(fnSrc("header"), /hc\.textContent = `BOT CELL\$\{/, "the word header() writes");
  assert.ok(!/conviction|\b(1W|3D|1D)\b|reclaim|break|retest/i.test(chip[1] + chip[2]), chip[0]);
});

test("a header that prints PhaseMap's grade and side says PM; the scanner's own is as it was", () => {
  // 22 Dec 2026: PME, PPC and GO are held long and off the scan, so their charts
  // opened under "WATCH" and a red arrow, where every other chart has the
  // scanner's grade, with nothing to say whose reading that was.
  const paint = (d) => {
    const els = {};
    const mk = () => ({ textContent: "", innerHTML: "", title: "", hidden: false, style: {}, dataset: {},
      classList: { toggle() {} } });
    new Function("$", "document", "hideSkeleton", "paintSector", "isFundReit", "checkRecentDividend", "fmt", "convictionCells",
      "MARKET_LABEL", "market", "chartMarket", "GRADE_VAR", `${constSrc("esc")} ${fnSrc("header")} return header;`)(
      (sel) => (els[sel] = els[sel] || mk()), {}, () => {}, () => {}, () => false, () => {}, String, () => [],
      {}, "asx", "asx", { WATCH: "grey", "A+": "green" })(Object.assign({ symbol: "PME", price: 276.51 }, d));
    const g = els["#ct-grade"], side = els["#ct-dir"];
    const words = (e) => (e.hidden ? "" : e.innerHTML.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim());
    return { grade: words(g), side: words(side), tips: [g.title, side.title], colour: g.style.color, html: g.innerHTML };
  };
  assert.match(fnSrc("pmOnlyFallback"), /_vivek: false, _pm: true,/, "the builder of a PhaseMap-only chart marks it");
  const pme = paint({ _pm: true, grade: "WATCH", dir: "SHORT" });
  assert.deepEqual([pme.grade, pme.side, pme.colour], ["PM WATCH", "\u25bc SHORT", "grey"]);
  assert.deepEqual(pme.tips, ["PhaseMap's reading of this name, not the scanner's", "SHORT on PhaseMap, not the scanner"]);
  assert.match(pme.html, /^<span style="display:block;/, "over the grade: beside it, it takes the ticker's room on a phone");
  // a record PhaseMap gives no tier (MMSI, stalled): the side alone still says whose it is
  const mmsi = paint({ _pm: true, grade: "", dir: "LONG" });
  assert.deepEqual([mmsi.grade, mmsi.side], ["PM", "\u25b2 LONG"]);
  // no setup in either lens: nothing to name, nothing printed
  const plain = paint({ _pm: true, grade: "", dir: "" });
  assert.deepEqual([plain.grade, plain.side, plain.tips[0]], ["", "", ""]);
  // the scanner's own row, and a journal link's position
  for (const own of [{ _vivek: true, _pm: false }, { _heldPlan: true, _pm: false }, {}]) {
    const row = paint(Object.assign({ grade: "A+", dir: "LONG" }, own));
    assert.deepEqual([row.grade, row.side, row.html, row.tips], ["A+", "\u25b2 LONG", "A+", ["", "LONG"]]);
  }
  assert.equal(paint({ grade: "<b>", dir: "LONG" }).html, "&lt;b&gt;", "the file's text is never read as markup");
});

/* ═══════════════ 6. the wiring ════════════════════════════════════════════ */
suite("one reader of the book, one drawing of the position");

test("the banner and the lines read the same row from the same request", () => {
  assert.match(fnSrc("wireBotPosBanner"), /const pos = openBotPosition\(book, symbol, market\);/);
  assert.match(fnSrc("botPositionHere"),
    /return fetchJsonOnce\("data\/vivek_bot_book\.json"\)\.then\(\(book\) => \{[\s\S]*return openBotPosition\(book, symbol, market\);\s*\}\);/);
  assert.match(CODE, /if \(market !== "scalp"\) botPositionHere\(\)\.then\(adoptPosition\)\.catch\(/,
    "render() asks on every route but the scalp charts, and a failed book read leaves the lens's plan up");
  assert.equal((CODE.match(/botPositionHere\(\)/g) || []).length, 2, "defined once, asked once");
});

test("the size line and ⧉ Plan name the position; the borrowed-plan notice hides while the book's lines are up", () => {
  assert.match(fnSrc("wireSizeCalc"), /const tf = plan\.tag \? ` <span class="ms-tf">\$\{esc\(plan\.tag\)\}<\/span>`/);
  assert.match(fnSrc("wireSizeCalc"),
    /if \(\(d\.entry == null \|\| d\.stop == null\) && !\(active && active\.entry != null && active\.stop != null\)\) \{\s*host\.hidden = true; return;/);
  assert.match(CODE, /const tag = \[lv\.tag \|\| `\$\{d\._activeTf \|\| curTF\} \$\{d\._momentum \? "Auto plan" : "plan"\}`,\s*lv\.tag \? lv\.grade : d\.grade, "Vivek 5\.0"\]/,
    "the copied line carries the grade the trade was TAKEN at");
  assert.match(fnSrc("applyTF"), /tfNotice\.hidden = !isRef \|\| planView === "position";/);
});

test("the switch is styled from the palette's tokens, with a thumb-sized target on a phone", () => {
  const rule = (sel) => {
    const at = CSS.indexOf(sel + " {");
    assert.ok(at >= 0, `chart.css has no ${sel} rule`);
    return CSS.slice(at, CSS.indexOf("}", at));
  };
  assert.match(rule(".csl-pv.is-on"), /color: var\(--blue-ink\); background: var\(--blue-soft\);/, "text takes the -ink token");
  assert.match(rule("\n.csl-pv"), /color: var\(--muted\);[\s\S]*background: transparent;/, "the plan's button is the quiet one");
  const block = CSS.slice(CSS.indexOf("/* 2026-12-22: which plan's lines"), CSS.indexOf(".csl-pv:focus-visible"));
  assert.ok(block.length > 0 && !/#[0-9a-fA-F]{3,8}\b|rgba?\(/.test(block), "no colour literal in the switch's rules");
  // The phone block is the one that shortens the setup line (max-width 560px).
  const short = CSS.indexOf(".ct-setline .csl-short { display: inline; }");
  const open = CSS.lastIndexOf("@media", short);
  assert.match(CSS.slice(open, CSS.indexOf("{", open)), /max-width: 560px/);
  // The finger's room is an invisible ::after, never the button's own height:
  // the row lands after the candles, so a taller row drops the chart by as much.
  const phone = CSS.slice(short, CSS.indexOf("\n}", short));
  assert.ok(!/\.csl-p/.test(phone), "nothing on a phone makes the switch's row taller again");
  const at = CSS.indexOf("@media (pointer: coarse) {\n  .csl-pv {");
  assert.ok(at > 0, "a touch screen of any width gets the finger's target");
  const touch = CSS.slice(at, CSS.indexOf("\n}", at));
  assert.match(touch, /\.csl-pv \{ position: relative; z-index: 1; padding: 1px 13px; \}/);
  assert.match(touch, /\.csl-pv::after \{ content: ""; position: absolute; inset: -8px 0; \}/);
});

runQueue().then(() => {
  console.log(`\nchart_position.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
