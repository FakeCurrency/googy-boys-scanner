/* WCAG contrast gate for the design tokens (#96).
 *
 * Parses the :root colour tokens out of public/css/styles.css and checks the
 * meaningful foreground/surface pairs the UI actually renders. Text tokens are
 * held to WCAG AA for normal text (>=4.5:1); accent colours that only ever
 * appear as large/bold chips, grade letters, direction arrows and other UI
 * glyphs are held to the AA large-text / non-text-UI bar (>=3:1). A regression
 * that dims a token below its bar fails CI — the same tripwire idea as the
 * Lighthouse budget, so a contrast slip can't ship silently.
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const css = fs.readFileSync(path.join(__dirname, "..", "public", "css", "styles.css"), "utf8");

// ---- pull `--name: #hex;` tokens from the :root block ------------------------
const root = (css.match(/:root\s*\{([\s\S]*?)\n\}/) || [, ""])[1];
const tokens = {};
for (const m of root.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{3,8})\b/g)) tokens[m[1]] = m[2];

function rgb(hex) {
  let h = hex.replace("#", "");
  if (h.length === 3) h = h.split("").map((c) => c + c).join("");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}
// WCAG relative luminance + contrast ratio.
function lum([r, g, b]) {
  const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function ratio(fg, bg) {
  const a = lum(rgb(fg)), b = lum(rgb(bg));
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

const T = (name) => {
  const v = tokens[name];
  assert.ok(v, `token --${name} not found in :root`);
  return v;
};

// Surfaces text sits on (darkest first — the worst case for these tokens).
const SURFACES = ["bg", "panel", "panel-2"];

// (token, minimum, note). Text tokens -> 4.5; accent/UI glyph colours -> 3.0.
const TEXT = [
  ["text", 4.5], ["text-2", 4.5], ["muted", 4.5], ["muted-2", 4.5],
];
const UI = [
  ["green", 3.0], ["blue", 3.0], ["red", 3.0], ["orange", 3.0],
  ["teal", 3.0], ["purple", 3.0], ["grade-c", 3.0],
];

let passed = 0, worst = { r: Infinity };
const check = (name, min) => {
  for (const surf of SURFACES) {
    const r = ratio(T(name), T(surf));
    if (r < worst.r) worst = { r, pair: `${name} on ${surf}` };
    try {
      assert.ok(r >= min, `--${name} on --${surf} = ${r.toFixed(2)}:1 (needs >=${min}:1)`);
      passed++;
      console.log(`PASS  --${name} on --${surf}  ${r.toFixed(2)}:1  (>=${min})`);
    } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
  }
};

console.log("Text tokens (AA normal text, >=4.5:1):");
for (const [n, min] of TEXT) check(n, min);
console.log("\nAccent / UI-glyph tokens (AA large-text / UI, >=3:1):");
for (const [n, min] of UI) check(n, min);

// ---- numeric precision: figures set in tabular, lining digits --------------
try {
  assert.match(css, /body\s*\{[^}]*font-variant-numeric:\s*tabular-nums lining-nums;/, "body: tabular lining digits");
  const blk = css.match(/:root :is\(([^)]*(?:\([^)]*\)[^)]*)*)\)\s*\{\s*font-variant-numeric:\s*tabular-nums lining-nums;/);
  assert.ok(blk, "the NUMERIC PRECISION block is gone from styles.css");
  for (const sel of ["td", "th", "time", ".num", '[class*="-val"]', '[class*="-pct"]', '[class*="-price"]',
    ".ct-price", ".cl-ohlc", ".row-price", ".vk-rr", ".jr-table", ".jr-pnl", ".pm-band", ".mv-cap",
    ".ig-tbl", ".st-r", ".sys-n", ".sec-spct", ".al-time", ".microclock"]) {
    assert.ok(blk[1].includes(sel), `numeric selector ${sel} lost its tabular-nums`);
  }
  // a figure rule must never ask for proportional digits
  for (const f of fs.readdirSync(path.join(__dirname, "..", "public", "css"))) {
    const src = fs.readFileSync(path.join(__dirname, "..", "public", "css", f), "utf8");
    assert.ok(!/proportional-nums|oldstyle-nums/.test(src), `${f} asks for proportional/oldstyle digits`);
  }
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

// ---- the browser chrome colour matches --bg-app ----------------------------
try {
  const pub = path.join(__dirname, "..", "public");
  for (const f of fs.readdirSync(pub).filter((n) => n.endsWith(".html"))) {
    const html = fs.readFileSync(path.join(pub, f), "utf8");
    const m = html.match(/<meta name="theme-color" content="([^"]+)"/);
    // system.html keeps its own deeper chrome (#080b11), as it did before 2 Dec
    if (m && f !== "system.html") assert.equal(m[1].toUpperCase(), T("bg").toUpperCase(), `${f} theme-color`);
  }
  const man = JSON.parse(fs.readFileSync(path.join(pub, "manifest.json"), "utf8"));
  assert.equal(man.theme_color.toUpperCase(), T("bg").toUpperCase(), "manifest theme_color");
  assert.equal(man.background_color.toUpperCase(), T("bg").toUpperCase(), "manifest background_color");
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

// ---- the share card's glow is tinted from its own result colour ------------
try {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "js", "journal.js"), "utf8");
  const body = js.slice(js.indexOf("function downloadTradeCard("));
  const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join(",");
  const col = body.match(/const col = win \? "(#[0-9A-Fa-f]{6})" : r < 0 \? "(#[0-9A-Fa-f]{6})"/);
  const glow = body.match(/glow\.addColorStop\(0, win \? "rgba\((\d+,\d+,\d+),[^"]*\)" : r < 0 \? "rgba\((\d+,\d+,\d+),/);
  assert.ok(col && glow, "share card colour / glow lines not found");
  assert.equal(glow[1], rgb(col[1]), "share-card win glow must tint from the win colour");
  assert.equal(glow[2], rgb(col[2]), "share-card loss glow must tint from the loss colour");
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }


// ---- one theme (2026-12-06, owner: "the color scheme back to where it was
// as of 3-4 weeks ago"): the Graphite / Daylight switch, its theme.js and
// every theme-scoped rule are gone; the iOS dark palette is the only look.
try {
  const pub = path.join(__dirname, "..", "public");
  assert.ok(!fs.existsSync(path.join(pub, "js", "theme.js")), "js/theme.js is back");
  for (const f of fs.readdirSync(pub).filter((n) => n.endsWith(".html"))) {
    assert.ok(!/js\/theme\.js/.test(fs.readFileSync(path.join(pub, f), "utf8")), `${f} loads js/theme.js`);
  }
  for (const f of fs.readdirSync(path.join(pub, "css"))) {
    assert.ok(!/data-theme/.test(fs.readFileSync(path.join(pub, "css", f), "utf8")), `${f} carries a theme-scoped rule`);
  }
  assert.equal(T("bg").toLowerCase(), "#10141b", "the iOS dark page colour");
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

console.log(`\nTightest pair: ${worst.pair} at ${worst.r.toFixed(2)}:1`);
console.log(process.exitCode ? "SOME CONTRAST CHECKS FAILED" : `ALL ${passed} contrast checks passed`);
