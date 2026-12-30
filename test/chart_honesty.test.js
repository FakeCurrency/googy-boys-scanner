#!/usr/bin/env node
/* The chart says what its lines and bars ARE (2026-12-22, findings #55, #59,
   #60, #61, #62).

   Five places where the chart page drew something true-looking and said
   nothing about what it was:

     #55  a young listing's "200 SMA" level is the average of the 54-107 bars
          it has traded (the engine uses min(200, bars) and says so on the
          plan: sma_proxy, sma_window). The chart called it the 200 SMA and
          drew no line under it;
     #60  one TradingView cross-check note on every timeframe, promising a
          match that 3-Day and 4H cannot give, with a stray "set SMA to 43";
     #61  the header price ticks every 20s while the candles stay as loaded,
          with nothing saying when that was;
     #59  browser-direct Binance history could come back a page short with no
          "partial history" note, and was never checked against the coin the
          scan priced;
     #62  a coin the scan read on a venue this chart cannot draw is drawn from
          Yahoo, silently.

   Every test runs the SHIPPED code: functions are sliced out of
   public/js/chart.js by asking the parser where a declaration ends (the
   chart_refine pattern). No network (fetch is a stub), and no clock: every
   time is an argument.

   Run with: node test/chart_honesty.test.js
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
const IND = fs.readFileSync(path.join(ROOT, "public", "js", "chart-indicators.js"), "utf8");
// Comments stripped, for pins that must not pass on prose.
const strip = (src) => src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/[^\n]*/g, "$1");
const CODE = strip(CHART);
const CSS_CODE = CSS.replace(/\/\*[\s\S]*?\*\//g, "");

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
const I = (() => { const win = {}; new Function("window", IND)(win); return win.ChartIndicators; })();
const LC = { LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 } };
const C = (k) => "tok:" + k;

// The two helpers every reader of the level's name goes through.
const LEVEL_NAME = `${constSrc("smaProxyWin")} ${constSrc("smaLevelName")}`;
const levelName = new Function(`${LEVEL_NAME} return { smaProxyWin, smaLevelName };`)();

// A plan as the scan publishes it (public/data/asx_vivek_detail.json, WMX on
// 22 Dec 2026: a Weekly plan measured on the 86 weekly bars it had).
const WMX_1W = { level: 1.56470741, entry: 1.575, stop: 1.446, tp1: 1.709, tp2: 1.963, tp3: 2.222, rr: 3,
  risk: 0.129, scale: [25, 50, 15], swing_high: 1.72, swing_low: 1.45, armed: true, entry_trigger: "reclaim",
  sma_window: 86, sma_proxy: true };
const FULL_1D = { level: 1.5827993, entry: 1.575, stop: 1.489, tp1: 1.653, tp2: 1.709, tp3: 2.005, rr: 1.56,
  armed: false, entry_trigger: null, sma_window: 200, sma_proxy: false };
// n bars of plain closes: bar i closes at 10 + i/10.
const series = (n, t0 = 1700000000, step = 604800) => Array.from({ length: n }, (_, i) => ({
  time: t0 + i * step, open: 10 + i / 10, high: 10.5 + i / 10, low: 9.5 + i / 10, close: 10 + i / 10, volume: 1000 + i }));
const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;

/* ═══════════════ #55 a short-history level is named for what it is ═════════ */
suite("#55 a level measured on fewer than 200 bars is not called the 200 SMA");

test("the plan's own verdict is read: sma_proxy + sma_window, never a second copy of the 200", () => {
  const { smaProxyWin, smaLevelName } = levelName;
  assert.equal(smaProxyWin(WMX_1W), 86);
  assert.equal(smaLevelName(WMX_1W), "SMA 86");
  assert.equal(smaLevelName(FULL_1D), "200 SMA");
  assert.equal(smaProxyWin(FULL_1D), 0);
  // an older payload carries neither field: the 200 SMA, exactly as before
  assert.equal(smaLevelName({ level: 1 }), "200 SMA");
  assert.equal(smaLevelName(null), "200 SMA");
  // a window with no verdict is not a proxy (the engine's flag decides), and a
  // verdict with no usable window cannot be named for one
  assert.equal(smaProxyWin({ sma_window: 86 }), 0);
  assert.equal(smaProxyWin({ sma_window: 86, sma_proxy: "true" }), 0, "only the engine's literal true");
  assert.equal(smaLevelName({ sma_proxy: true, sma_window: 0 }), "200 SMA");
  assert.equal(smaLevelName({ sma_proxy: true, sma_window: null }), "200 SMA");
  assert.ok(!/\b200\b/.test(constSrc("smaProxyWin")), "no threshold is re-typed in the chart");
});

test("normalizePlan carries the window through from the published plan", () => {
  const norm = new Function(`${fnSrc("normalizePlan")} return normalizePlan;`)();
  const p = norm(WMX_1W);
  assert.equal(p.sma_window, 86);
  assert.equal(p.sma_proxy, true);
  assert.equal(norm(FULL_1D).sma_proxy, false);
  const old = norm({ level: 1, entry: 1, stop: 0.9 });
  assert.equal(old.sma_window, null);
  assert.equal(old.sma_proxy, false);
  assert.equal(levelName.smaLevelName(p), "SMA 86", "and the name is read off the normalised plan");
});

test("VIVEK_MIN_TF_BARS mirrors scanner/config.py (the first bar a plan exists on)", () => {
  const cfg = fs.readFileSync(path.join(ROOT, "scanner", "config.py"), "utf8");
  const py = +(/^VIVEK_MIN_TF_BARS\s*=\s*(\d+)\b/m.exec(cfg) || [])[1];
  const js = +(/const VIVEK_MIN_TF_BARS = (\d+);/.exec(CHART) || [])[1];
  assert.ok(py > 0, "config.py no longer declares VIVEK_MIN_TF_BARS");
  assert.equal(js, py, "chart.js and scanner/config.py must agree on the minimum bars for a plan");
  // and the engine still measures the level the way the line is drawn
  const vk = fs.readFileSync(path.join(ROOT, "scanner", "vivek.py"), "utf8");
  assert.match(vk, /w = min\(config\.VIVEK_SMA, n\)/, "vivek.build_tf_plan no longer uses min(200, bars)");
  assert.match(vk, /"sma_proxy": bool\(w < config\.VIVEK_SMA\)/);
});

function vivekTF() {
  return new Function("smaArr", "C",
    `${constSrc("tc")} ${constSrc("VIVEK_MIN_TF_BARS")} ${fnSrc("barsToVivekTF")} return barsToVivekTF;`)(I.smaArr, C);
}

test("the proxy line is the scan's average, bar by bar, and ends ON the plan's level", () => {
  const build = vivekTF();
  const bars = series(86);
  const tf = build(bars, 86);
  const names = tf.lines.map((l) => l.name);
  assert.deepEqual(names, ["SMA 10", "SMA 20", "SMA 43", "SMA 86 (proxy)"], "no SMA 200 on 86 bars; the proxy takes its place");
  const px = tf.lines[3];
  assert.equal(px.proxy, true);
  assert.equal(px.color, C("sma200"), "the level's own colour");
  assert.equal(px.tok, "sma200", "and its token, so a theme change re-tints it");
  // from the first bar the engine builds a plan on (30 bars) to the last
  assert.equal(px.data.length, 86 - 29);
  assert.equal(px.data[0].time, bars[29].time);
  const closes = bars.map((b) => b.close);
  assert.ok(Math.abs(px.data[0].value - mean(closes.slice(0, 30))) < 1e-9, "bar 30: the mean of the 30 closes so far");
  assert.ok(Math.abs(px.data[px.data.length - 1].value - mean(closes)) < 1e-9,
    "last point = mean of every close = the engine's level on min(200, 86) bars");
  assert.equal(px.data[px.data.length - 1].time, bars[85].time);
});

test("a chart with more bars than the scan had rolls the scan's window; with fewer it is named for its own", () => {
  const build = vivekTF();
  const long = series(120);
  const tf = build(long, 86);
  const px = tf.lines.find((l) => l.proxy);
  assert.equal(px.name, "SMA 86 (proxy)");
  assert.ok(Math.abs(px.data[px.data.length - 1].value - mean(long.slice(-86).map((b) => b.close))) < 1e-9,
    "the last 86 closes, not all 120");
  assert.ok(Math.abs(px.data[0].value - mean(long.slice(0, 30).map((b) => b.close))) < 1e-9);
  const short = build(series(50), 86).lines.find((l) => l.proxy);
  assert.equal(short.name, "SMA 50 (proxy)", "50 bars on the chart: the line says 50, not the scan's 86");
});

test("no window, no line: a full-history timeframe is built exactly as before", () => {
  const build = vivekTF();
  const bars = series(240);
  assert.deepEqual(build(bars), build(bars, 0));
  assert.deepEqual(build(bars).lines.map((l) => l.name), ["SMA 10", "SMA 20", "SMA 43", "SMA 200"]);
  assert.ok(!build(bars).lines.some((l) => l.proxy));
  // under the engine's 30-bar minimum there is at most one point, and one point is not a line
  assert.ok(!build(series(30), 30).lines.some((l) => l.proxy));
  assert.ok(build(series(31), 31).lines.some((l) => l.proxy));
  // an unpriced bar costs the windows that hold it, not every bar after it
  const holed = series(60); holed[10].close = NaN;
  const px = build(holed, 20).lines.find((l) => l.proxy);
  assert.equal(px.data[0].time, holed[30].time, "bar 29's 20-bar window still holds bar 10; bar 30's does not");
  assert.equal(px.data.length, 30, "every bar from there to the last is drawn");
  assert.equal(px.data[px.data.length - 1].time, holed[59].time);
  assert.ok(Math.abs(px.data[0].value - mean(holed.slice(11, 31).map((b) => b.close))) < 1e-9);
});

test("only a timeframe's OWN short-history plan draws the line and names the dot", () => {
  const vf = fnSrc("vivekFallback");
  assert.match(vf, /const lv = normalizePlan\(planRaw\);/);
  assert.match(vf, /const tf = barsToVivekTF\(bars, approx \? 0 : smaProxyWin\(lv\)\);/,
    "a borrowed Daily plan's window says nothing about 4H or 3-Day bars");
  assert.match(vf, /tf\.markers = approx \? \[\] : adaptMarkers\(pyMarkers\[tfKey\], bars, direction, smaLevelName\(lv\)\);/);
  const adapt = new Function("C", `${fnSrc("barAtDate")} ${fnSrc("barAtTime")} ${fnSrc("adaptMarkers")} return adaptMarkers;`)(C);
  const bars = series(5, Date.parse("2026-12-14T00:00:00Z") / 1000, 86400);
  const mk = [{ kind: "reaction", date: "2026-12-15" }, { kind: "trigger", date: "2026-12-16", label: "reclaim" }];
  assert.equal(adapt(mk, bars, "long", "SMA 86")[0].text, "SMA 86");
  assert.equal(adapt(mk, bars, "long")[0].text, "200 SMA", "no name given: as before");
  assert.equal(adapt(mk, bars, "long", "SMA 86")[1].text, "reclaim", "the trigger arrow is untouched");
});

test("the line is drawn DASHED, at creation, when the pool grows and on every timeframe switch", () => {
  const styleOf = new Function("LC", `${constSrc("lineStyleOf")} return lineStyleOf;`)(LC);
  assert.equal(styleOf({ proxy: true }), LC.LineStyle.Dashed);
  assert.equal(styleOf({ name: "SMA 200" }), LC.LineStyle.Solid);
  assert.equal(styleOf(undefined), LC.LineStyle.Solid);
  const adds = CODE.match(/chart\.addLineSeries\(\{[^}]*\}\)/g) || [];
  const pool = adds.filter((a) => /l\.name === "SuperTrend"/.test(a));
  assert.equal(pool.length, 2, "the SMA pool is made in two places (first paint, growth)");
  pool.forEach((a) => assert.match(a, /lineStyle: lineStyleOf\(l\)/, a));
  assert.match(CODE, /s\.applyOptions\(\{ color: l\.color, lineStyle: lineStyleOf\(l\), visible: !hiddenSmas\.has\(l\.name\) \}\);/,
    "a pooled series re-used by the next timeframe takes that timeframe's style");
});

// applyVivekLevels, the shipped painter, against a recording price-line series.
function levelPainter(tfs, width = 1400) {
  const titles = [];
  const notes = [];
  const candle = { createPriceLine: (o) => { titles.push(o.title); return {}; }, removePriceLine() {} };
  const apply = new Function("env", `
    const { tfs, candle, el, LC, C, d, notes } = env;
    const liveState = { price: null };
    ${constSrc("NARROW_CHART_PX")} ${constSrc("SMA_TF_CODE")} ${constSrc("smaTfCode")} ${LEVEL_NAME}
    ${fnSrc("fmt")}
    const entryTags = []; let planView = "lens";
    ${constSrc("vsLive")}
    let vkHandles = [];
    const renderVivekFooter = () => {};
    const renderTfNotes = (dd, key, tf) => { notes.push([key, tf]); };
    const replayCtl = { active: false, abort() {} };
    ${fnSrc("applyVivekLevels")}
    return applyVivekLevels;`)({ tfs, candle, el: { clientWidth: width }, LC, C, d: { currency_symbol: "A$" }, notes });
  return { apply, titles, notes };
}
const norm = new Function(`${fnSrc("normalizePlan")} return normalizePlan;`)();

test("on the chart: \"SMA 86·W (proxy)\" on a PC, the bare name on a phone, \"200 SMA·D\" where it is one", () => {
  const tfs = { "1W": { levels: norm(WMX_1W) }, "1D": { levels: norm(FULL_1D) },
                "4H": { levels: norm(Object.assign({}, FULL_1D, { sma_window: 120, sma_proxy: true })), approx: true } };
  let p = levelPainter(tfs);
  p.apply("1W");
  assert.match(p.titles[0], /^SMA 86·W \(proxy\) -0\.65% · 0\.1R$/, p.titles[0]);
  p = levelPainter(tfs);
  p.apply("1D");
  assert.match(p.titles[0], /^200 SMA·D \+0\.50% · 0\.1R$/, p.titles[0]);
  p = levelPainter(tfs);
  p.apply("4H");
  assert.match(p.titles[0], /^SMA 120·D·ref \(proxy\) /, "a borrowed Daily plan keeps its own name and says whose it is");
  p = levelPainter(tfs, 322);
  p.apply("1W");
  assert.equal(p.titles[0], "SMA 86·W", "a phone keeps the bare name; the footer says proxy");
  p = levelPainter(tfs, 322);
  p.apply("1D");
  assert.equal(p.titles[0], "200 SMA·D");
});

function footerOf(d, lv, tfKey) {
  const els = {};
  const $ = (s) => (els[s] = els[s] || { classList: { add() {} }, innerHTML: "", textContent: "", hidden: true });
  new Function("$", `${constSrc("SMA_TF_CODE")} ${constSrc("smaTfCode")} ${constSrc("VK_TF_NAME")} ${LEVEL_NAME}
    ${fnSrc("fmt")} ${fnSrc("vivekWriteup")} ${fnSrc("renderVivekFooter")} return renderVivekFooter;`)($)(d, lv, tfKey);
  return els;
}
const ROW = { grade: "A+", score: 9, score_max: 10, currency_symbol: "A$", headline_tf: "1W", analysis: "PARA.",
  analysis_scan: true, timeframes: {} };

test("the footer metric: \"SMA 86 (W, proxy)\"; a full-history plan reads \"200 SMA (D)\" as before", () => {
  const label = (els) => (/<span class="cfm-label">([^<]*SMA[^<]*)<\/span>/.exec(els["#cf-metrics"].innerHTML) || [])[1];
  assert.equal(label(footerOf(ROW, norm(WMX_1W), "1W")), "SMA 86 (W, proxy)");
  assert.equal(label(footerOf(ROW, norm(FULL_1D), "1D")), "200 SMA (D)");
  const ref = Object.assign({}, ROW, { timeframes: { "4H": { approx: true } } });
  assert.equal(label(footerOf(ref, norm(FULL_1D), "4H")), "200 SMA (D·ref)");
  assert.equal(label(footerOf(ref, norm(Object.assign({}, FULL_1D, { sma_window: 120, sma_proxy: true })), "4H")),
    "SMA 120 (D·ref, proxy)");
});

test("the footer no longer writes the cross-check note itself (it is per timeframe: next suite)", () => {
  const els = footerOf(ROW, norm(WMX_1W), "1W");
  assert.ok(!("#cf-tvnote" in els), "renderVivekFooter does not touch #cf-tvnote");
  assert.ok(!/cf-tvnote/.test(fnSrc("renderVivekFooter").replace(/\/\/[^\n]*/g, "")));
});

test("a WATCHING short-history plan is near its proxy level, not \"the 200 SMA\"", () => {
  const w = new Function(`${constSrc("VK_TF_NAME")} ${LEVEL_NAME} ${fnSrc("fmt")} ${fnSrc("vivekWriteup")} return vivekWriteup;`)();
  const watching = norm(Object.assign({}, WMX_1W, { armed: false, entry_trigger: null }));
  assert.equal(w(ROW, watching, "1W", false),
    "PARA.  WATCHING: price is near the SMA 86 proxy level but no trigger has fired yet; entry shown is indicative. ");
  assert.equal(w(Object.assign({}, ROW, { headline_tf: "1D" }), norm(FULL_1D), "1D", false),
    "PARA.  WATCHING: price is near the 200 SMA but no trigger has fired yet; entry shown is indicative. ");
});

function setups(tfs) {
  const parts = [];
  const btns = {};
  const mk = () => { const b = { cls: [], title: "", html: "" };
    b.classList = { add: (c) => b.cls.push(c) }; b.insertAdjacentHTML = (_, h) => { b.html += h; }; return b; };
  Object.keys(tfs).forEach((k) => { btns[k] = mk(); });
  const toggle = { querySelector: (sel) => btns[(/data-tf="([^"]+)"/.exec(sel) || [])[1]] || null };
  new Function("setLinePart", "onRenderTeardown",
    `${constSrc("TF_LABEL")} ${constSrc("esc")} ${constSrc("TFS_MIN_RR")} ${constSrc("TFS_NEAR_PCT")} ${LEVEL_NAME}
     ${fnSrc("renderTFSetups")} return renderTFSetups;`)((...a) => parts.push(a), () => {})(tfs, toggle);
  return { btns, read: (parts.find((p) => p[0] === "csl-mtf") || [])[2] || "" };
}

test("the timeframe buttons and the setup line name each plan's level", () => {
  const tf = (lv, close) => ({ levels: norm(lv), candles: [{ close }] });
  const s = setups({ "1D": tf(FULL_1D, 1.575), "1W": tf(WMX_1W, 1.575) });
  assert.match(s.btns["1W"].title, /^W SMA 86 \(proxy\) plan · ARMED · reclaim · R:R 3\.00 · /);
  assert.match(s.btns["1D"].title, /^D 200-SMA plan · approaching · /);
  // nothing armed, one timeframe near: the read names the level it is near
  const near = (lv) => Object.assign({}, lv, { armed: false, entry_trigger: null });
  const one = setups({ "1D": tf(Object.assign({}, FULL_1D, { level: 3 }), 1.575), "1W": tf(near(WMX_1W), 1.575) });
  assert.match(one.read, /Approaching a W setup · [\d.]+% from the SMA 86 \(proxy\)</);
  const full = setups({ "1D": tf(FULL_1D, 1.575), "1W": tf(Object.assign({}, near(WMX_1W), { level: 3, sma_proxy: false }), 1.575) });
  assert.match(full.read, /Approaching a D setup · [\d.]+% from the 200-SMA</, "a full-history level reads as before");
  // two near, one of them a proxy: not a "200-SMA cluster"
  const both = setups({ "1D": tf(FULL_1D, 1.575), "1W": tf(near(WMX_1W), 1.575) });
  assert.match(both.read, /⚡ Level cluster forming · D \+ W within/);
  const bothFull = setups({ "1D": tf(FULL_1D, 1.575), "1W": tf(Object.assign({}, near(WMX_1W), { sma_proxy: false }), 1.575) });
  assert.match(bothFull.read, /⚡ 200-SMA cluster forming · D \+ W within/);
});

function legendHtml(tf, vivek = true) {
  const host = { innerHTML: "", querySelectorAll: () => [] };
  new Function("$", "d", "hiddenSmas", "toggleSma",
    `${constSrc("esc")} ${LEVEL_NAME} ${fnSrc("fmt")} ${fnSrc("legend")} return legend;`)(
    () => host, { _vivek: vivek, currency_symbol: "A$" }, new Set(), () => {})(tf);
  return host.innerHTML;
}

test("the legend: the dashed line says what it is, and the dot is named for the level", () => {
  const ln = (name, v, extra) => Object.assign({ name, color: "#fff", data: [{ value: v }] }, extra);
  const html = legendHtml({ levels: norm(WMX_1W),
    lines: [ln("SMA 10", 1.553), ln("SMA 20", 1.57), ln("SMA 43", 1.581), ln("SMA 86 (proxy)", 1.565, { proxy: true })] });
  assert.match(html, /data-sma="SMA 86 \(proxy\)"[^>]*title="Tap to hide the SMA 86 \(proxy\) line: the average of the bars the scan had on this timeframe, which its level here was measured on">86<span class="cl-px"> \(proxy\)<\/span><\/button>1\.565/);
  assert.match(html, /● SMA 86 reaction</);
  assert.equal((html.match(/<span class="cl-lines">/g) || []).length, 1, "still one row of line values");
  const full = legendHtml({ levels: norm(FULL_1D), lines: [ln("SMA 10", 1.548), ln("SMA 200", 1.583)] });
  assert.match(full, /title="Tap to hide the SMA 200 line">200<\/button>1\.583/);
  assert.match(full, /● 200 SMA reaction</);
  assert.ok(!/cl-px/.test(full));
  // a phone drops the word and keeps the one row; the footer and the note say it there
  assert.match(CSS_CODE, /\.chart-legend \.cl-px \{ display: inline; \}\s*@media \(max-width: 560px\) \{ \.chart-legend \.cl-px \{ display: none; \} \}/);
});

/* ═══════════════ #60 the TradingView note is per timeframe ═════════════════ */
suite("#60 the TradingView cross-check says what is true on THIS timeframe");

const notes = new Function(`${constSrc("VK_TF_NAME")} ${LEVEL_NAME} ${constSrc("TV_ADJ")} ${fnSrc("tfNoteLines")} return tfNoteLines;`)();
const blk = (lv, extra) => Object.assign({ levels: norm(lv), lines: [] }, extra);

test("Daily and Weekly should match with dividend adjustment on; the stray \"SMA to 43\" is gone", () => {
  const d = notes("1D", blk(FULL_1D), false), w = notes("1W", blk(FULL_1D), false);
  assert.deepEqual(d, ["TradingView check (Daily): these prices are dividend-adjusted. Turn on “Adjust data for dividends” there and its SMA 200 should match this chart's."]);
  assert.deepEqual(w, ["TradingView check (Weekly): these prices are dividend-adjusted. Turn on “Adjust data for dividends” there and its SMA 200 should match this chart's."]);
  assert.ok(!/SMA to 43/.test(CODE), "the old fixed note's wording is gone from the page");
  assert.ok(!/best alignment/.test(CODE));
});

test("3-Day and 4H say they will NOT match, and why", () => {
  const d3 = notes("3D", blk(FULL_1D), false), h4 = notes("4H", blk(FULL_1D), false);
  assert.equal(d3.length, 1);
  assert.match(d3[0], /^TradingView check \(3-Day\): its 3D chart will not match this one\. These bars are 3 calendar days each on a fixed grid, weekends included/);
  assert.match(d3[0], /TradingView builds 3D bars from trading sessions, so its SMA 200 there sits elsewhere\.$/);
  assert.match(h4[0], /^TradingView check \(4H\): its 4H chart will not match this one\. These are 4-hour bars cut on the UTC clock, display only \(the bot takes no 4H plan\)/);
  for (const t of [d3[0], h4[0]]) assert.ok(!/should match/.test(t), "no promise of a match: " + t);
  const all = ["4H", "1D", "3D", "1W"].map((k) => notes(k, blk(FULL_1D), false).join("\n"));
  assert.equal(new Set(all).size, 4, "four timeframes, four notes (it was one string on all of them)");
  all.forEach((t) => assert.ok(!/\b43\b/.test(t), t));
});

test("a short-history level gets its own line first, and is compared with ITS average", () => {
  const drawn = blk(WMX_1W, { lines: [{ name: "SMA 86 (proxy)", proxy: true }] });
  const w = notes("1W", drawn, false);
  assert.equal(w.length, 2);
  assert.equal(w[0], "Short history: the scan had 86 Weekly bars for this name, not the 200 a 200 SMA needs. " +
    "What it calls the Weekly 200 SMA is the average of those 86 (SMA 86), a proxy. The dashed amber line is that average.");
  assert.equal(w[1], "TradingView check (Weekly): these prices are dividend-adjusted, and it draws no SMA 200 on 86 bars. " +
    "Turn on “Adjust data for dividends” there and set the SMA length to 86 to compare.");
  assert.ok(!/its SMA 200 should match/.test(w.join(" ")), "TradingView has no SMA 200 on 86 bars to match");
  // the line is promised only where the chart drew it
  assert.ok(!/dashed amber line/.test(notes("1W", blk(WMX_1W), false)[0]));
  // 3-Day proxy: still will not match, and names the right average
  const d3 = notes("3D", blk(Object.assign({}, WMX_1W, { sma_window: 196 })), false);
  assert.match(d3[0], /^Short history: the scan had 196 3-Day bars/);
  assert.match(d3[1], /will not match this one.*so an SMA of length 196 there sits elsewhere\.$/);
});

test("raw candles (the RAW BASIS chip) are never called dividend-adjusted", () => {
  const d = notes("1D", blk(FULL_1D), false, true), w = notes("1W", blk(WMX_1W, { lines: [{ proxy: true }] }), false, true);
  assert.deepEqual(d, ["TradingView check (Daily): adjusted history was unavailable, so these candles are raw prices. " +
    "Leave “Adjust data for dividends” off there and its SMA 200 should match this chart's. " +
    "The scan's levels are dividend-adjusted and can sit off these bars."]);
  assert.ok(!/dashed amber line/.test(w[0]), "an average of raw closes is not the average the scan took");
  assert.match(w[1], /so these candles are raw prices\. Leave “Adjust data for dividends” off there and set the SMA length to 86 to compare\./);
  for (const k of ["4H", "1D", "3D", "1W"]) {
    assert.ok(!/these prices are dividend-adjusted/.test(notes(k, blk(FULL_1D), false, true).join(" ")), k);
    assert.deepEqual(notes(k, blk(FULL_1D), false, false), notes(k, blk(FULL_1D), false), "adjusted bars read as before");
    assert.deepEqual(notes(k, blk(FULL_1D), true, true), notes(k, blk(FULL_1D), true), "a coin has no dividends either way");
  }
});

test("a timeframe that borrows the Daily plan is sent to the Daily chart", () => {
  const ref = notes("4H", blk(FULL_1D, { approx: true }), false);
  assert.deepEqual(ref, ["TradingView check (4H): this timeframe has no plan of its own and borrows the Daily plan's level. " +
    "Compare that on TradingView's Daily chart, with “Adjust data for dividends” on."]);
  const px = notes("3D", blk(Object.assign({}, FULL_1D, { sma_window: 120, sma_proxy: true }), { approx: true }), false);
  assert.match(px[0], /^Short history: the scan had 120 Daily bars .* What it calls the Daily 200 SMA is the average of those 120/,
    "the borrowed plan's bar count is in Daily bars");
  assert.match(px[1], /borrows the Daily plan's level\. Compare that on TradingView's Daily chart/);
});

test("crypto: no dividend adjustment to turn on, and nothing is promised across exchanges", () => {
  for (const k of ["4H", "1D", "3D", "1W"]) {
    const t = notes(k, blk(FULL_1D), true).join("\n");
    assert.ok(!/Adjust data for dividends/.test(t), `${k}: ${t}`);
    assert.ok(!/will not match|should match/.test(t), `${k}: ${t}`);
  }
  assert.match(notes("1D", blk(FULL_1D), true)[0],
    /^TradingView check \(Daily\): no dividend adjustment applies to crypto\. Prices differ slightly from one exchange to the next, so its SMA 200 there should sit close to this chart's, not always on it\.$/);
  assert.match(notes("3D", blk(FULL_1D), true)[0], /3 UTC days each on a fixed grid\. TradingView's 3D bars can start on other days, so its SMA 200 there can differ from this chart's\.$/);
  assert.match(notes("4H", blk(FULL_1D), true)[0], /UTC 4-hour bars, display only \(the bot takes no 4H plan\)/);
  assert.match(notes("4H", blk(FULL_1D, { approx: true }), true)[0], /Compare that on TradingView's Daily chart\.$/);
});

test("crypto Weekly names the week itself: Saturday to Friday here, as resampleWeekly and the engine cut it", () => {
  assert.deepEqual(notes("1W", blk(FULL_1D), true), ["TradingView check (Weekly): these weekly bars run Saturday to Friday (UTC) " +
    "and TradingView's run Monday to Sunday, so its SMA 200 there should sit close to this chart's, not on it."]);
  assert.match(notes("1W", blk(WMX_1W), true)[1], /so an SMA of length 86 there should sit close to this chart's, not on it\.$/);
  // the claim, read off the shipped code: a week opens on Saturday and closes on Friday, in both twins
  const weekly = new Function(`${fnSrc("resampleWeekly")} return resampleWeekly;`)();
  const wk = weekly(series(21, Date.parse("2026-12-05T00:00:00Z") / 1000, 86400));    // 5 Dec 2026 is a Saturday
  assert.deepEqual(wk.map((b) => new Date(b.time * 1000).getUTCDay()), [5, 5, 5], "three weeks, each stamped on its Friday");
  assert.deepEqual(wk.map((b) => b.open), [10, 10.7, 11.4], "and each opened on the Saturday");
  assert.match(fs.readFileSync(path.join(ROOT, "scanner", "vivek.py"), "utf8"), /df\.resample\("W-FRI"\)/);
});

test("the notes hold in the position view, where the scan's level line is not drawn", () => {
  // applyPlanView("position") draws the bot's lines and no scan ladder, so a
  // note that says "this level" would point at nothing.
  for (const crypto of [false, true]) for (const k of ["4H", "1D", "3D", "1W"]) {
    for (const b of [blk(FULL_1D), blk(WMX_1W, { lines: [{ proxy: true }] }), blk(FULL_1D, { approx: true })]) {
      const t = notes(k, b, crypto).join("\n");
      assert.ok(!/this level|level drawn/.test(t), `${k}: ${t}`);
    }
  }
});

test("the note is written per timeframe paint, one line per fact", () => {
  const els = { "#cf-tvnote": { textContent: "", hidden: true } };
  const make = new Function("$", "market", "DATA_META",
    `${constSrc("isCryptoMarket")} ${constSrc("VK_TF_NAME")} ${LEVEL_NAME} ${constSrc("TV_ADJ")}
     ${fnSrc("tfNoteLines")} ${fnSrc("renderTfNotes")} return renderTfNotes;`);
  const render = (q, market, meta = { basis: "adj" }) => make(q, market, meta);
  const drawn = blk(WMX_1W, { lines: [{ proxy: true }] });
  render((s) => els[s] || null, "asx")({ asset_type: null }, "1W", drawn);
  assert.equal(els["#cf-tvnote"].hidden, false);
  assert.equal(els["#cf-tvnote"].textContent, notes("1W", drawn, false).join("\n"));
  assert.equal(els["#cf-tvnote"].textContent.split("\n").length, 2);
  render((s) => els[s] || null, "crypto")({ asset_type: "crypto" }, "1D", blk(FULL_1D));
  assert.equal(els["#cf-tvnote"].textContent, notes("1D", blk(FULL_1D), true)[0], "a coin gets the crypto wording");
  render(() => null, "asx")({}, "1D", blk(FULL_1D));        // a page without the element: no throw
  render((s) => els[s] || null, "asx", { basis: "raw" })({}, "1D", blk(FULL_1D));
  assert.equal(els["#cf-tvnote"].textContent, notes("1D", blk(FULL_1D), false, true)[0], "the pull's own basis picks the words");
  render((s) => els[s] || null, "asx", null)({}, "1D", blk(FULL_1D));
  assert.equal(els["#cf-tvnote"].textContent, notes("1D", blk(FULL_1D), false)[0], "no captured pull: the usual words");
  assert.match(CSS_CODE, /\.cf-tvnote \{ white-space: pre-line;/, "the newline between the two lines is kept on screen");
});

test("it follows the timeframe in the plan view AND the position view", () => {
  const tfs = { "1W": { levels: norm(WMX_1W) }, "1D": { levels: norm(FULL_1D) } };
  const p = levelPainter(tfs);
  p.apply("1W"); p.apply("1D");
  assert.deepEqual(p.notes.map((n) => n[0]), ["1W", "1D"]);
  assert.equal(p.notes[0][1], tfs["1W"], "handed the block it painted");
  const body = fnSrc("applyVivekLevels").replace(/\/\/[^\n]*/g, "");
  const at = body.indexOf("renderTfNotes(d, key, tfs[key]);");
  assert.ok(at > 0 && at < body.indexOf("if (held) { d._activeTf = key; return; }"),
    "before the position view's early return: the bars are the same bars in both views");
});

/* ═══════════════ #61 "bars as of HH:MM" beside the price ═══════════════════ */
suite("#61 a chart left open says when its bars were read");

const asOf = new Function(`${constSrc("MELB_TZ")} ${fnSrc("barsAsOfText")} return barsAsOfText;`)();
const ms = (iso) => Date.parse(iso);

test("Melbourne time, HH:MM, with the zone at that instant on the tooltip", () => {
  // 22 Dec 2026 03:32Z = 14:32 in Melbourne (AEDT, UTC+11)
  const s = asOf(ms("2026-12-22T03:32:10Z"), ms("2026-12-22T05:00:00Z"));
  assert.equal(s.text, "bars as of 14:32");
  assert.match(s.title, /^Candles, volume and moving averages were loaded Tue 22 Dec at 14:32 AEDT \(Melbourne\) and stay as loaded while this page is open\./);
  assert.match(s.title, /Only the header price keeps refreshing\. Reload the page for fresh bars\.$/);
  // 5 Aug 2026 04:05Z = 14:05 in Melbourne (AEST, UTC+10). (August and
  // December: en-AU short names that do not differ between ICU versions,
  // where "Jul"/"July" and "Sep"/"Sept" do.)
  const w = asOf(ms("2026-08-05T04:05:00Z"), ms("2026-08-05T04:06:00Z"));
  assert.equal(w.text, "bars as of 14:05");
  assert.match(w.title, /Wed 5 Aug at 14:05 AEST/);
  // just after midnight prints 00:05, never 24:05
  assert.equal(asOf(ms("2026-12-21T13:05:00Z"), ms("2026-12-21T13:06:00Z")).text, "bars as of 00:05");
});

test("once the stamp is no longer this Melbourne day it carries the day", () => {
  // loaded Mon 21 Dec 14:32 Melbourne, read Tue 22 Dec 11:10 Melbourne
  assert.equal(asOf(ms("2026-12-21T03:32:00Z"), ms("2026-12-22T00:10:00Z")).text, "bars as of Mon 21 Dec 14:32");
  // the day is Melbourne's, not UTC's: 23:50 Tue -> 00:10 Wed is one UTC day, two Melbourne days
  assert.equal(asOf(ms("2026-12-22T12:50:00Z"), ms("2026-12-22T13:10:00Z")).text, "bars as of Tue 22 Dec 23:50");
  // and 10:30 Tue -> 14:00 Tue straddles UTC midnight but is one Melbourne day
  assert.equal(asOf(ms("2026-12-21T23:30:00Z"), ms("2026-12-22T03:00:00Z")).text, "bars as of 10:30");
  // no "now" to compare with: the day is shown rather than assumed
  assert.equal(asOf(ms("2026-12-21T23:30:00Z")).text, "bars as of Tue 22 Dec 10:30");
});

test("no read time, no stamp", () => {
  for (const at of [undefined, null, 0, NaN, -5, "x"]) assert.equal(asOf(at, ms("2026-12-22T05:00:00Z")), null, String(at));
});

function stampDom() {
  const made = [];
  const mk = (id) => ({ id, className: "", textContent: "", title: "", hidden: false, parentNode: null, writes: 0 });
  const extra = mk("ct-extra");
  extra.children = [];
  extra.appendChild = (e) => { extra.children.push(e); e.parentNode = extra; };
  // chart.html's own order: ... the delayed note, then the chips after it
  const delayed = mk("ct-delayed"), hiconv = mk("ct-hiconv");
  [delayed, hiconv].forEach((e) => { e.parentNode = extra; extra.children.push(e); });
  delayed.after = (e) => { extra.children.splice(extra.children.indexOf(delayed) + 1, 0, e); e.parentNode = extra; };
  const byId = { "#ct-extra": extra, "#ct-delayed": delayed };
  const $ = (s) => byId[s] || null;
  const document = { createElement: () => {
    let text = "";
    const e = mk(""); made.push(e);
    Object.defineProperty(e, "textContent", { get: () => text, set: (v) => { text = v; e.writes++; } });
    Object.defineProperty(e, "id", { get: () => e._id || "", set: (v) => { e._id = v; byId["#" + v] = e; } });
    return e;
  } };
  return { $, document, extra, delayed, made, byId };
}
function stamper(dom, meta) {
  return new Function("$", "document", "DATA_META",
    `${constSrc("MELB_TZ")} ${fnSrc("barsAsOfText")} ${fnSrc("renderBarsAsOf")} return renderBarsAsOf;`)(dom.$, dom.document, meta);
}

test("the stamp is made by the page, beside \"~15m delayed\", and re-read without rewriting", () => {
  const dom = stampDom();
  const at = ms("2026-12-22T03:32:00Z");
  const render = stamper(dom, { at });
  render(true, ms("2026-12-22T04:00:00Z"));
  assert.equal(dom.made.length, 1);
  const el = dom.made[0];
  assert.equal(el.id, "ct-barsat");
  assert.equal(el.className, "ct-delayed ct-barsat", "the muted note look; tabular digits ride on .ct-barsat");
  assert.deepEqual(dom.extra.children.map((c) => c.id), ["ct-delayed", "ct-barsat", "ct-hiconv"],
    "straight after the delayed note it belongs with, not at the end of the group");
  assert.equal(el.textContent, "bars as of 14:32");
  assert.equal(el.hidden, false);
  // each quote tick re-reads it: same minute -> nothing rewritten, no second element
  render(true, ms("2026-12-22T04:00:20Z")); render(true, ms("2026-12-22T09:00:00Z"));
  assert.equal(dom.made.length, 1);
  assert.equal(el.writes, 1, "an unchanged stamp is not rewritten every 20 seconds");
  // left open past Melbourne midnight: it gains its day
  render(true, ms("2026-12-22T13:30:00Z"));
  assert.equal(el.textContent, "bars as of Tue 22 Dec 14:32");
  assert.equal(el.writes, 2);
});

test("no stamp on live candles, nor where the bars were not read by the page's own pull", () => {
  let dom = stampDom();
  stamper(dom, { at: ms("2026-12-22T03:32:00Z") })(false, ms("2026-12-22T04:00:00Z"));
  assert.equal(dom.made.length, 0, "the live 15M/30M/1H stream: nothing is made");
  dom = stampDom();
  stamper(dom, null)(true, ms("2026-12-22T04:00:00Z"));
  assert.equal(dom.made.length, 0, "saved candles (no captured pull): no claim about when");
  dom = stampDom();
  stamper(dom, { bars: 900 })(true, ms("2026-12-22T04:00:00Z"));
  assert.equal(dom.made.length, 0);
  // an existing stamp is hidden, not left stale, when a render has nothing to say
  dom = stampDom();
  const render = stamper(dom, { at: ms("2026-12-22T03:32:00Z") });
  render(true, ms("2026-12-22T04:00:00Z"));
  render(false, ms("2026-12-22T04:00:00Z"));
  assert.equal(dom.made[0].hidden, true);
});

test("every captured pull records when it was read, and render() wires the stamp to the quote tick", () => {
  assert.equal((CODE.match(/\bat: Date\.now\(\)/g) || []).length, 3, "the stock pull, the crypto proxy pull, the direct Binance pull");
  assert.match(fnSrc("yahooBars"), /at: Date\.now\(\) \};/);
  const vc = fnSrc("vivekCryptoBars");
  assert.equal((vc.match(/at: Date\.now\(\)/g) || []).length, 2);
  assert.match(CODE, /startStockLive\(d, SYM\);\s*renderBarsAsOf\(true\);\s*onLiveTick\(\(\) => renderBarsAsOf\(true\)\);/,
    "the same tick that moves the header price re-reads the stamp");
  assert.match(CODE, /if \(pair\) \{\s*renderBarsAsOf\(false\);/, "the live crypto stream carries no stamp");
  assert.ok(!/renderBarsAsOf/.test(fnSrc("startStockLive")), "the quote poll itself is untouched");
  assert.ok(!/visibilitychange[\s\S]{0,400}render\(/.test(CODE), "no refetch-and-rerender on tab focus (it would reset the view)");
});

test("tabular digits; beside the price on a PC, in the ⋯ group on a phone", () => {
  assert.match(CSS_CODE, /\.ct-barsat \{ font-variant-numeric: tabular-nums lining-nums; \}/);
  const pc = /@media \(min-width: (\d+)px\) \{\s*\.chart-top \.back-link, \.chart-top \.ct-nav, \.chart-top \.ct-sym, \.chart-top \.ct-price \{ order: -2; \}\s*\.chart-top \.ct-barsat \{ order: -1; \}\s*\}/.exec(CSS_CODE);
  assert.ok(pc, "the PC order rules");
  const phone = /@media \(max-width: (\d+)px\) \{\s*\.chart-top \{ gap: 8px; padding: 8px 12px; \}\s*\.ct-line \{ display: flex;/.exec(CSS_CODE);
  assert.ok(phone, "the phone header block");
  assert.equal(+pc[1], +phone[1] + 1, "the order rules stop exactly where the phone's one-line header starts");
  assert.ok(!/\.ct-barsat\s*\{[^}]*display:/.test(CSS_CODE), "no class-level display, so the hidden attribute still hides it");
});

/* ═══════════════ #59 browser-direct Binance history ════════════════════════ */
suite("#59 a short direct pull says so, and is checked against the coin the scan priced");

function directHarness(handler, src = "binance") {
  const body = CHART.slice(CHART.indexOf("const BINANCE_DIRECT_HOSTS"), CHART.indexOf("// ── PhaseMap-only chart"));
  const calls = [];
  const fetch = (url) => { calls.push(url); return Promise.resolve().then(() => handler(url, calls.length)); };
  const api = new Function("fetch", "src", `let VIVEK_CRYPTO_SRC = src; let DATA_META = null;
    ${body}
    return { vivekCryptoBars, binanceDirectBars, cryptoSeriesIdentityOk, cryptoIdentityOk,
             setRef: (v) => { VIVEK_CRYPTO_REF = v; }, meta: () => DATA_META, days: CRYPTO_REF_LOOKBACK_DAYS };`)(fetch, src);
  return { api, calls };
}
const ok = (json) => ({ ok: true, status: 200, json: () => Promise.resolve(json) });
const bad = (status) => ({ ok: false, status, json: () => Promise.resolve({}) });
const END = 1790000000000;
// n klines ending at endMs: [openTime, open, high, low, close, volume, closeTime, quoteVolume]
const kl = (n, endMs, step, px = 100) => Array.from({ length: n }, (_, i) =>
  [endMs - (n - 1 - i) * step, String(px), String(px * 1.02), String(px * 0.98), String(px), "10", 0, "1000"]);
const page = (u, step, px) => { const q = new URL(u).searchParams;
  return kl(+q.get("limit"), q.get("endTime") ? +q.get("endTime") : END, step, px); };

test("every page arrives: complete, and the capture says whose bars and when", async () => {
  const h = directHarness((u) => ok(page(u, 864e5)));
  const bars = await h.api.vivekCryptoBars("QNT", "5y", "1d", true);
  assert.equal(bars.length, 1900);
  assert.equal(h.calls.length, 2);
  const m = h.api.meta();
  assert.equal(m.partial, false);
  assert.equal(m.missing_windows, 0);
  assert.equal(m.source, "binance");
  assert.equal(m.bars, 1900);
  assert.ok(m.at > 0, "read time recorded for the stamp");
});

test("a later page fails: the pages already fetched are kept AND flagged partial", async () => {
  // daily: 1,900 wanted = 2 pages; the second one dies -> 1,000 bars, about 143 weeks
  let h = directHarness((u, n) => (n === 1 ? ok(page(u, 864e5)) : bad(500)));
  const bars = await h.api.vivekCryptoBars("QNT", "5y", "1d", true);
  assert.equal(bars.length, 1000);
  assert.deepEqual([h.api.meta().partial, h.api.meta().missing_windows], [true, 1]);
  assert.ok(!h.calls.some((u) => u.startsWith("/api/price")), "a partial direct pull is drawn, not swapped for the proxy");
  // hourly: 3,300 wanted = 4 pages; the third throws -> 2,000 bars, two pages owed
  h = directHarness((u, n) => { if (n === 3) throw new Error("network"); return ok(page(u, 36e5)); });
  assert.equal((await h.api.vivekCryptoBars("QNT", "2y", "1h", true)).length, 2000);
  assert.deepEqual([h.api.meta().partial, h.api.meta().missing_windows], [true, 2]);
  // a later page that answers something other than klines is a failed page too
  h = directHarness((u, n) => (n === 1 ? ok(page(u, 864e5)) : ok({ code: -1003, msg: "Too many requests" })));
  await h.api.vivekCryptoBars("QNT", "5y", "1d", true);
  assert.equal(h.api.meta().partial, true);
});

test("the listing date is not a hole: a short first page or an empty older one is complete", async () => {
  let h = directHarness(() => ok(kl(900, END, 864e5)));
  await h.api.vivekCryptoBars("QNT", "5y", "1d", true);
  assert.deepEqual([h.calls.length, h.api.meta().partial, h.api.meta().missing_windows], [1, false, 0]);
  h = directHarness((u, n) => ok(n === 1 ? page(u, 864e5) : []));
  assert.equal((await h.api.vivekCryptoBars("QNT", "5y", "1d", true)).length, 1000);
  assert.deepEqual([h.api.meta().partial, h.api.meta().missing_windows], [false, 0], "exactly 1,000 bars of history is not partial");
  const res = await directHarness((u) => ok(page(u, 864e5))).api.binanceDirectBars("QNT", "1d", 1900);
  assert.deepEqual(Object.keys(res).sort(), ["bars", "missing", "partial"]);
  const none = await directHarness(() => bad(451)).api.binanceDirectBars("QNT", "1d", 1900);
  assert.deepEqual(none, { bars: [], partial: false, missing: 0 }, "no host answered: nothing, and the caller falls to the proxy");
});

test("the partial flag reaches the header note the proxy path already uses", async () => {
  const h = directHarness((u, n) => (n === 1 ? ok(page(u, 864e5)) : bad(500)));
  await h.api.vivekCryptoBars("QNT", "5y", "1d", true);
  const el = { hidden: true, textContent: "", title: "" };
  new Function("$", "DATA_META", `${fnSrc("renderPartialHistory")} return renderPartialHistory;`)(() => el, h.api.meta())();
  assert.equal(el.hidden, false);
  assert.equal(el.textContent, "partial history");
  assert.match(el.title, /^1 older history window could not be fetched just now/);
  const full = directHarness((u) => ok(page(u, 864e5)));
  await full.api.vivekCryptoBars("QNT", "5y", "1d", true);
  const el2 = { hidden: false };
  new Function("$", "DATA_META", `${fnSrc("renderPartialHistory")} return renderPartialHistory;`)(() => el2, full.api.meta())();
  assert.equal(el2.hidden, true, "a complete pull shows no note");
});

const dayBars = (closes, lows, highs) => closes.map((c, i) => ({ time: 1790000000 + i * 86400,
  open: c, close: c, low: lows ? lows[i] : c, high: highs ? highs[i] : c }));

test("identity on the direct bars: the scan's price must have TRADED in the series' last week", () => {
  const { api } = directHarness(() => bad(451));
  const idOk = api.cryptoSeriesIdentityOk;
  assert.equal(api.days, 7);
  assert.equal(idOk(dayBars([0.33, 0.34, 0.331]), 0.331), true);
  // Yahoo's JUP-USD against Binance's JUP: a stranger never trades near the scan's price
  assert.equal(idOk(dayBars([0.00025, 0.00027, 0.00026]), 0.331), false);
  assert.equal(idOk(dayBars([3.0, 3.1, 2.9]), 1.0), false, "3x the scan's price all week");
  // the coin RAN since the scan read it: the last close is outside the plain band, the chart still draws
  const ran = dayBars([1.0, 1.02, 2.1], [0.98, 1.0, 1.0], [1.03, 1.05, 2.2]);
  assert.equal(api.cryptoIdentityOk(2.1, 1.0), false, "what a last-close check would have refused");
  assert.equal(idOk(ran, 1.0), true, "the series printed the scan's price this week: same instrument");
  const fell = dayBars([1.0, 0.9, 0.55], [0.97, 0.6, 0.5], [1.02, 1.0, 0.92]);
  assert.equal(idOk(fell, 1.0), true);
  // only the last week counts: a print at the scan's price a month ago proves nothing
  const old = dayBars(Array.from({ length: 40 }, (_, i) => (i < 5 ? 1.0 : 3.0)));
  assert.equal(idOk(old, 1.0), false);
  // edges: no reference = no check (as before); nothing priced = not this coin
  assert.equal(idOk(dayBars([5]), null), true);
  assert.equal(idOk(dayBars([5]), 0), true);
  assert.equal(idOk([], 1), false);
  assert.equal(idOk([{ time: 1, close: NaN, low: NaN, high: NaN }], 1), false);
  assert.equal(idOk([{ time: 1, close: 1.2, low: NaN, high: undefined }], 1), true, "a missing field is skipped, not fatal");
  // a feed's 0 for "no print" is a missing field too: a 0 low must not open the band to any price
  assert.equal(idOk([{ time: 1, close: 3.0, low: 0, high: 3.1 }, { time: 2, close: 3.0, low: 0, high: 3.1 }], 1.0), false);
  assert.equal(idOk([{ time: 1, close: 3.0, low: -1, high: 3.1 }], 1.0), false);
});

test("it accepts everything the last-close band accepts (the check only ever adds tolerance for a move)", () => {
  const { api } = directHarness(() => bad(451));
  let seed = 7;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  let inBand = 0;
  for (let i = 0; i < 400; i++) {
    const ref = 0.01 + rnd() * 100;
    const closes = Array.from({ length: 12 }, () => ref * (0.4 + rnd() * 1.6));
    const bars = dayBars(closes);
    if (api.cryptoIdentityOk(closes[closes.length - 1], ref)) {
      inBand++;
      assert.equal(api.cryptoSeriesIdentityOk(bars, ref), true, `ref ${ref} last ${closes[11]}`);
    }
  }
  assert.ok(inBand > 100, "the property was exercised");
});

test("a stranger on the direct path is refused before anything is drawn or recorded", async () => {
  const h = directHarness((u) => ok(page(u, 864e5, 0.00026)));
  h.api.setRef(0.331);
  await assert.rejects(h.api.vivekCryptoBars("JUP", "5y", "1d", true), (e) =>
    e.venueRefused === true && e.direct === true && e.got === 0.00026 && e.ref === 0.331 && e.venue === "binance" && e.days === 7);
  assert.equal(h.api.meta(), null, "no honesty metadata, no stamp, for a series that was not drawn");
  assert.ok(!h.calls.some((u) => u.startsWith("/api/price")), "and the proxy's Yahoo series is not drawn in its place");
  // the same coin, priced where the scan priced it: drawn
  const g = directHarness((u) => ok(page(u, 864e5, 0.35)));
  g.api.setRef(0.331);
  assert.equal((await g.api.vivekCryptoBars("JUP", "5y", "1d", true)).length, 1900);
  // no row price: unchecked, as before
  const n = directHarness((u) => ok(page(u, 864e5, 0.00026)));
  assert.equal((await n.api.vivekCryptoBars("JUP", "5y", "1d", true)).length, 1900);
});

test("venueRefused stands alone: the nightly chart check slices it by name", () => {
  // scripts/chart_parity_probe.js takes venueRefused out of chart.js without
  // the constants of the direct check. A name it needs from there would turn a
  // refused coin into "<name> is not defined" in that report.
  const refused = new Function("VIVEK_CRYPTO_REF", "VIVEK_CRYPTO_SRC",
    `${constSrc("venueRefused")} return venueRefused;`)(0.331, "yahoo");
  const e = refused(0.00026);
  assert.equal(e.message, "venue refused");
  assert.deepEqual([e.venueRefused, e.got, e.ref, e.venue, e.direct, e.days], [true, 0.00026, 0.331, "yahoo", false, 0]);
  assert.deepEqual([refused(0.00026, 7).direct, refused(0.00026, 7).days], [true, 7], "the direct check says how far back it looked");
});

test("the refusal's own words: the browser DID reach Binance", () => {
  const msg = new Function("fmt", `${fnSrc("chartFailMsg")} return chartFailMsg;`)((v) => String(v));
  const t = msg({ venueRefused: true, direct: true, got: 0.00026, ref: 0.331, venue: "binance", days: 7 }, "jup");
  assert.equal(t, "Price source unavailable for JUP. Binance's JUP pair (last 0.00026) has not traded near the price " +
    "the scan read (0.331) in the last 7 days: a different instrument, or a scan price that is out of date. " +
    "Nothing is drawn rather than, possibly, another coin's candles.");
  assert.ok(!/could not reach Binance/.test(t));
  // the proxy-path refusal keeps its own message
  assert.match(msg({ venueRefused: true, got: 0.00026, ref: 0.331, venue: "binance" }, "jup"), /this browser could not reach Binance/);
});

/* ═══════════════ #62 the scan's venue against the chart's ══════════════════ */
suite("#62 a coin drawn from another venue than the scan read says so");

const venue = new Function(`${constSrc("VENUE_LABEL")} ${constSrc("venueFamily")} ${fnSrc("venueNoteText")} return venueNoteText;`)();

test("one muted line when the two differ, nothing when they agree or either is unknown", () => {
  assert.equal(venue("coinbase", "yahoo"), "scan read: Coinbase; chart: Yahoo");
  assert.equal(venue("bybit", "yahoo-deep"), "scan read: Bybit; chart: Yahoo");
  // a Binance coin on a browser that cannot reach Binance: the proxy answered with Yahoo's series
  assert.equal(venue("binance_vision", "yahoo"), "scan read: Binance; chart: Yahoo");
  assert.equal(venue("binance", "eodhd"), "scan read: Binance; chart: EODHD");
  // the scan's own word for a coin its saved frame covered this run
  assert.equal(venue("cache", "yahoo"), "scan read: saved bars; chart: Yahoo");
  assert.equal(venue("kraken", "yahoo"), "scan read: kraken; chart: Yahoo", "an unlisted venue is still named");
  for (const [a, b] of [["binance_vision", "binance"], ["binance", "binance"], ["yahoo", "yahoo-deep"], ["yahoo", "yahoo"],
    ["Binance_Vision", "BINANCE"], ["", "yahoo"], [undefined, "yahoo"], ["coinbase", null], ["coinbase", ""], [null, null]]) {
    assert.equal(venue(a, b), "", `${a} / ${b}`);
  }
});

test("the scan's venue list is covered by a label (config.EXCHANGE_KLINE_SOURCES)", () => {
  const cfg = fs.readFileSync(path.join(ROOT, "scanner", "config.py"), "utf8");
  const m = /^EXCHANGE_KLINE_SOURCES = \(([^)]*)\)/m.exec(cfg);
  assert.ok(m, "config.py no longer declares EXCHANGE_KLINE_SOURCES");
  const venues = m[1].split(",").map((s) => s.trim().replace(/"/g, "")).filter(Boolean);
  assert.ok(venues.length >= 3);
  const api = new Function(`${constSrc("VENUE_LABEL")} ${constSrc("venueFamily")} return { VENUE_LABEL, venueFamily };`)();
  venues.concat(["yahoo", "cache"]).forEach((v) =>
    assert.ok(api.VENUE_LABEL[api.venueFamily(v)], `no label for the scan venue "${v}"`));
});

function venueDom() {
  const made = [];
  const byId = {};
  const extra = { children: [], appendChild(e) { this.children.push(e); } };
  byId["#ct-extra"] = extra;
  const document = { createElement: () => { const e = { className: "", textContent: "", title: "", hidden: false };
    Object.defineProperty(e, "id", { get: () => e._id || "", set: (v) => { e._id = v; byId["#" + v] = e; } });
    made.push(e); return e; } };
  const render = new Function("$", "document",
    `${constSrc("VENUE_LABEL")} ${constSrc("venueFamily")} ${fnSrc("venueNoteText")} ${fnSrc("renderVenueNote")} return renderVenueNote;`)(
    (s) => byId[s] || null, document);
  return { render, made, extra };
}

test("the note is made by the page in the header's note group, and withdrawn when it no longer applies", () => {
  const dom = venueDom();
  dom.render("", "yahoo");                       // a stock chart
  dom.render("binance_vision", "binance");       // the usual Binance coin
  assert.equal(dom.made.length, 0, "nothing to say: nothing is made");
  dom.render("coinbase", "yahoo");
  assert.equal(dom.made.length, 1);
  const el = dom.made[0];
  assert.equal(el.id, "ct-venue");
  assert.equal(el.className, "ct-delayed ct-venue", "muted, like the partial-history note: a fact, not a warning");
  assert.equal(el.textContent, "scan read: Coinbase; chart: Yahoo");
  assert.match(el.title, /^The scan read Coinbase for this coin; the candles and moving averages drawn here are Yahoo's series\./);
  assert.equal(el.hidden, false);
  assert.deepEqual(dom.extra.children, [el]);
  dom.render("binance", "binance");
  assert.equal(el.hidden, true);
  assert.equal(dom.made.length, 1);
});

test("both scan routes onto the chart hand over the row's venue and the series each timeframe is drawn from", () => {
  assert.match(strip(fnSrc("vivekFallback")),
    /renderPartialHistory\(\); renderDataHonesty\(\);\s*d\._venues = \{ scan: isCrypto \? m\.data_source : "", daily: DATA_META && DATA_META\.source,\s*hourly: intraday && intraday\.venue \};\s*render\(d\);/);
  const pm = strip(fnSrc("pmOnlyFallback"));
  assert.match(pm, /renderPartialHistory\(\); renderDataHonesty\(\);\s*d\._venues = \{ scan: isCryptoMarket\(assetType\) \? m\.data_source : "",\s*daily: savedDaily \? "yahoo" : \(DATA_META && DATA_META\.source\),\s*hourly: intraday && intraday\.venue \};\s*render\(d\);/);
  assert.match(pm, /\? \(\(savedDaily = true\), bars\) : otherwise\(\)\)\)/, "PhaseMap's saved crypto candles are Yahoo's");
  assert.match(pm, /\(askedTF !== "1W" \? savedOr\(liveDaily\)/, "saved first, then the live feed, unless the address asked for weeks");
  const vc = strip(fnSrc("vivekCryptoBars"));
  assert.match(vc, /source: j\.source \|\| null, at: Date\.now\(\) \};/, "the proxy says whose series it answered with");
  assert.match(vc, /source: "binance", at: Date\.now\(\) \};/, "the direct pull is Binance's");
});

test("the note is the TIMEFRAME's: 4H is bucketed from the hourly pull, which can be the other venue", async () => {
  const dom = venueDom();
  const note = new Function("renderVenueNote", `${fnSrc("renderTfVenue")} return renderTfVenue;`)(dom.render);
  const says = () => { const el = dom.made[0]; return el && !el.hidden ? el.textContent : ""; };
  // An Ignition coin with saved PhaseMap candles: Yahoo's days, Binance's hours.
  const pmCoin = { _venues: { scan: "binance_vision", daily: "yahoo", hourly: "binance" } };
  for (const tf of ["1D", "3D", "1W"]) {
    note(pmCoin, tf);
    assert.equal(says(), "scan read: Binance; chart: Yahoo", tf);
  }
  note(pmCoin, "4H");
  assert.equal(says(), "", "4H draws Binance itself: the Yahoo sentence is not said there");
  note(pmCoin, "1D");
  assert.equal(says(), "scan read: Binance; chart: Yahoo", "and it is back with the Daily");
  // The other way round: Binance answered the daily pull and not the hourly.
  const half = { _venues: { scan: "binance_vision", daily: "binance", hourly: "yahoo-deep" } };
  note(half, "1D");
  assert.equal(says(), "");
  note(half, "4H");
  assert.equal(says(), "scan read: Binance; chart: Yahoo");
  note({}, "1D");                                        // a stock, Momentum, a scalp chart
  assert.equal(says(), "");
  assert.match(fnSrc("applyTF"), /curTF = key;\s*renderTfVenue\(d, key\);/, "asked on every timeframe paint");
  // Each pull says whose bars it returned, on the list itself, captured or not.
  let h = directHarness((u) => ok(page(u, 36e5)));
  const direct = await h.api.vivekCryptoBars("QNT", "2y", "1h");
  assert.equal(direct.venue, "binance");
  assert.ok(!Object.keys(direct).includes("venue"), "a plain list of bars to everything else");
  assert.equal(h.api.meta(), null, "an uncaptured pull still leaves the page's own meta alone");
  const candles = Array.from({ length: 7 }, (_, i) => ({ time: 1790000000 + i * 3600, open: 1, high: 1, low: 1, close: 1 }));
  h = directHarness((u) => (u.startsWith("/api/price") ? ok({ ok: true, bars: 7, source: "yahoo", candles }) : bad(451)));
  assert.equal((await h.api.vivekCryptoBars("QNT", "2y", "1h")).venue, "yahoo");
});

// heldPlanFallback (a journal link: he= / hs=), the shipped route over stubbed pulls.
function journalRoute(market, row, source) {
  return new Promise((resolve, reject) => {
    const said = [];
    new Function("market", "env", `
      const { bars, said, row, DATA_META, fetchJsonOnce, done, fail } = env;
      ${constSrc("DAILY_RANGE")} ${constSrc("isCryptoMarket")}
      const yfTickerFor = (s) => s, vivekCryptoBars = () => Promise.resolve(bars), yahooBars = vivekCryptoBars;
      const bookRowFor = () => row, heldPlanChart = () => ({ timeframes: {}, price: 1 });
      const barsToVivekTF = (b) => ({ candles: b }), bucketBars = (b) => b, resampleWeekly = (b) => b;
      const renderPartialHistory = () => {}, renderDataHonesty = () => {};
      const renderVenueNote = (a, b) => said.push([a, b]);
      ${fnSrc("renderTfVenue")}
      const render = (d) => { renderTfVenue(d, "1D"); done(); };      // applyTF's first paint
      ${fnSrc("heldPlanFallback")}
      return heldPlanFallback;`)(market, { bars: series(40, 1790000000, 86400), said, row, DATA_META: { source },
      fetchJsonOnce: () => Promise.resolve({}), done: () => resolve(said), fail: (m) => reject(new Error(m)) })("BNB", {});
  });
}

test("a journal link to a coin the bot read on Binance says the bars are Yahoo's", async () => {
  // the book's own rows name their venue (BNB, PAXG and TRX: binance_vision)
  let said = await journalRoute("crypto", { data_source: "binance_vision" }, "yahoo");
  assert.deepEqual(said, [["binance_vision", "yahoo"]]);
  assert.equal(venue(...said[0]), "scan read: Binance; chart: Yahoo");
  said = await journalRoute("crypto", { data_source: "yahoo" }, "yahoo-deep");
  assert.equal(venue(...said[0]), "", "a Yahoo-read coin: the two agree");
  said = await journalRoute("crypto", {}, "yahoo");
  assert.equal(venue(...said[0]), "", "an older row with no venue: nothing is claimed");
  said = await journalRoute("crypto", null, "yahoo");
  assert.equal(venue(...said[0]), "", "no book row for the link: nothing is claimed");
  said = await journalRoute("asx", { data_source: "eodhd" }, "yahoo");
  assert.equal(venue(...said[0]), "", "never on a stock");
});

test("end to end: a Binance coin whose browser cannot reach Binance is drawn from the proxy and labelled", async () => {
  const candles = Array.from({ length: 7 }, (_, i) => ({ time: 1790000000 + i * 86400, open: 0.35, high: 0.36, low: 0.34, close: 0.35 }));
  const h = directHarness((u) => (u.startsWith("/api/price")
    ? ok({ ok: true, bars: 7, source: "yahoo", basis: "adj", candles }) : bad(451)));
  h.api.setRef(0.331);
  await h.api.vivekCryptoBars("JUP", "5y", "1d", true);
  assert.equal(h.api.meta().source, "yahoo");
  assert.equal(venue("binance_vision", h.api.meta().source), "scan read: Binance; chart: Yahoo");
  const d = directHarness((u) => ok(page(u, 864e5, 0.35)));
  await d.api.vivekCryptoBars("JUP", "5y", "1d", true);
  assert.equal(venue("binance_vision", d.api.meta().source), "", "drawn from Binance itself: no note");
});

runQueue().then(() => {
  console.log(`\nchart_honesty.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
