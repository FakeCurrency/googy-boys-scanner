/* Chart palette sync (2026-12-02).
 *
 * chart.js draws every colour through C(token): CHART_TOKENS names a CSS
 * custom property on :root and a fallback for when the stylesheet is not
 * there. The fallbacks drifted once (15 indicator entries still held the
 * pre-token colours while styles.css said otherwise, and ~40 overlay literals
 * from two palettes ago were never tokenised), so this suite pins:
 *   1. every CHART_TOKENS fallback equals its token's value in styles.css;
 *   2. every token the table names is defined in :root;
 *   3. chart.js holds NO colour literal outside that table;
 *   4. the retired neon literals are gone from the chart files and
 *      stalled.css, and chart-indicators.js (pure, no DOM) only bakes
 *      colours that exist in the stylesheet's palette.
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const PUB = path.join(__dirname, "..", "public");
const read = (p) => fs.readFileSync(path.join(PUB, p), "utf8");
const CSS = read("css/styles.css");
const CHART = read("js/chart.js");
const IND = read("js/chart-indicators.js");

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log(`  ok  ${name}`); }
  catch (e) { failed++; console.log(`  FAIL  ${name}\n        ${e.message}`); }
}
const norm = (v) => String(v).replace(/\s+/g, "").toLowerCase();

const root = (CSS.match(/:root\s*\{([\s\S]*?)\n\}/) || [, ""])[1];
const cssTokens = {};
for (const m of root.matchAll(/(--[\w-]+):\s*([^;]+);/g)) cssTokens[m[1]] = m[2].trim();

const a = CHART.indexOf("const CHART_TOKENS = {");
const b = CHART.indexOf("\n  };", a);
assert.ok(a > 0 && b > a, "chart.js: CHART_TOKENS not found");
const TABLE_SRC = CHART.slice(a, b + 5);
const TOKENS = new Function(TABLE_SRC + " return CHART_TOKENS;")();

test("every CHART_TOKENS fallback equals its token in styles.css :root", () => {
  const keys = Object.keys(TOKENS);
  assert.ok(keys.length >= 50, `the table shrank to ${keys.length} entries`);
  for (const k of keys) {
    const [name, fb] = TOKENS[k];
    assert.ok(name in cssTokens, `${k}: ${name} is not defined in :root`);
    assert.ok(!/var\(/.test(cssTokens[name]), `${name} must be a literal, not an alias (the fallback has to equal it)`);
    assert.equal(norm(fb), norm(cssTokens[name]), `${k}: fallback ${fb} != ${name} ${cssTokens[name]}`);
  }
});

test("every --chart-* token in :root is read by the table (no orphan)", () => {
  const named = new Set(Object.values(TOKENS).map((t) => t[0]));
  for (const name of Object.keys(cssTokens)) {
    if (name.startsWith("--chart-")) assert.ok(named.has(name), `${name} is defined but chart.js never reads it`);
  }
});

const LITERAL = /#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)/g;
test("chart.js holds no colour literal outside CHART_TOKENS", () => {
  const rest = CHART.slice(0, a) + CHART.slice(b + 5);
  // comments may name a colour; code may not
  const code = rest.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`])\/\/[^\n]*/g, "$1");
  const hits = code.match(LITERAL) || [];
  assert.deepEqual(hits, [], `colour literals outside the table: ${hits.slice(0, 8).join(", ")}`);
});

test("the retired neon palette is gone from the chart files and stalled.css", () => {
  const banned = /#2fd07f|#ff5b5b|#ffb224|47,\s*208,\s*127|255,\s*91,\s*91|255,\s*178,\s*36/i;
  for (const f of ["js/chart.js", "js/chart-indicators.js", "css/stalled.css", "css/chart.css", "css/ignition.css"]) {
    const m = read(f).match(banned);
    assert.ok(!m, `${f} still carries ${m && m[0]}`);
  }
});

test("chart-indicators.js marker and MACD colours come from the stylesheet's palette", () => {
  const palette = new Set(Object.values(cssTokens).filter((v) => !/var\(/.test(v)).map(norm));
  // The squeeze on/fire markers and the MACD histogram are baked in the pure
  // file; chart.js re-tints the histogram through macdUp/macdDown.
  const fire = IND.slice(IND.indexOf("const markers = []"), IND.indexOf("return { lineData, hist, markers }"));
  const macd = IND.slice(IND.indexOf("macdHist: bars.map"), IND.indexOf("rsi: at(rsi)"));
  for (const [what, src] of [["squeeze markers", fire], ["MACD histogram", macd]]) {
    const lits = src.match(LITERAL) || [];
    assert.ok(lits.length >= 2, `${what}: slice found no colours`);
    for (const l of lits) assert.ok(palette.has(norm(l)), `${what}: ${l} is not a styles.css palette value`);
  }
});

console.log(`\nchart_tokens.test.js: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
