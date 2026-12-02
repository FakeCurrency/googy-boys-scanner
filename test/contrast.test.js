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
// 2026-12-02 theme: the legacy names (--bg, --panel, --muted, --green, the
// -ink twins, --grade-*) are REPOINTED at the new tokens with var(); follow
// each alias to its hex so the gate measures what actually paints.
const aliases = {};
for (const m of root.matchAll(/--([\w-]+):\s*var\(--([\w-]+)\)\s*;/g)) aliases[m[1]] = m[2];
for (let pass = 0; pass < 5; pass++) {
  for (const [k, v] of Object.entries(aliases)) if (!tokens[k] && tokens[v]) tokens[k] = tokens[v];
}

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

// Surfaces text sits on: the app background, panels/cards and the elevated
// surface (drawers, modals, dropdowns, sticky headers) -- the owner asked for
// WCAG AA on all three (2026-12-02). --bg/--panel/--panel-2 alias them.
const SURFACES = ["bg-app", "bg-panel", "bg-elevated"];

// (token, minimum, note). Text tokens -> 4.5; accent/UI glyph colours -> 3.0.
// The -ink twins and the grade letters are TEXT (CLAUDE.md: text uses -ink).
const TEXT = [
  ["text", 4.5], ["text-2", 4.5], ["muted", 4.5], ["muted-2", 4.5],
  ["text-primary", 4.5], ["text-secondary", 4.5], ["text-muted", 4.5],
  ["blue-ink", 4.5], ["red-ink", 4.5], ["purple-ink", 4.5], ["green-ink", 4.5], ["orange-ink", 4.5],
  ["grade-aplus", 4.5], ["grade-a", 4.5], ["grade-b", 4.5], ["grade-c", 4.5],
];
const UI = [
  ["green", 3.0], ["blue", 3.0], ["red", 3.0], ["orange", 3.0],
  ["teal", 3.0], ["purple", 3.0], ["grade-c", 3.0], ["text-faint", 3.0],
  ["chart-crosshair", 3.0], ["border-strong", 3.0],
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

// ---- the institutional palette's exact values (2026-12-02 theme pass) ----
// Pinned so a stray edit cannot drift the palette silently; a deliberate
// change edits this table with it.
const PALETTE = {
  "bg-app": "#090B10", "bg-panel": "#0F131A", "bg-card": "#0F131A",
  "bg-elevated": "#151B24", "bg-sidecar": "#151B24",
  "bg-row-hover": "#18202C", "bg-row-selected": "#1B2838",
  "border-strong": "#3B82F6",
  "text-primary": "#F1F5F9", "text-secondary": "#94A3B8", "text-muted": "#78889E", "text-faint": "#64748B",
  "bull": "#10B981", "bull-ink": "#34D399", "bear": "#F43F5E", "bear-ink": "#FB7185",
  "warn-base": "#F59E0B", "warn-ink": "#FBBF24", "brand": "#3B82F6", "brand-hover": "#60A5FA",
  "chart-bg": "#0F131A", "chart-crosshair": "#64748B", "chart-up": "#10B981", "chart-down": "#F43F5E",
  "chart-text": "#94A3B8",
};
for (const [k, v] of Object.entries(PALETTE)) {
  try {
    assert.equal(String(T(k)).toUpperCase(), v.toUpperCase(), `--${k} drifted`);
    passed++;
  } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
}
const RGBA = {
  "border-subtle": "rgba(255,255,255,0.06)", "border-default": "rgba(255,255,255,0.11)",
  "focus-glow": "rgba(59,130,246,0.25)", "chart-grid": "rgba(255,255,255,0.04)",
  "chart-border": "rgba(255,255,255,0.11)",
  "bull-pill-bg": "rgba(16,185,129,0.12)", "bull-pill-border": "rgba(16,185,129,0.28)",
  "bear-pill-bg": "rgba(244,63,94,0.12)", "bear-pill-border": "rgba(244,63,94,0.28)",
  "warn-pill-bg": "rgba(245,158,11,0.12)",
};
for (const [k, v] of Object.entries(RGBA)) {
  const m = root.match(new RegExp(`--${k}:\\s*([^;]+);`));
  try {
    assert.ok(m && m[1].replace(/\s+/g, "") === v, `--${k} should be ${v}, got ${m && m[1]}`);
    passed++;
  } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
}

// ---- legacy names inherit the new palette (no blind rewrite of the rules) --
const REPOINT = { bg: "bg-app", panel: "bg-panel", "panel-2": "bg-elevated", text: "text-primary",
  muted: "text-secondary", "muted-2": "text-muted", border: "border-default", green: "bull",
  red: "bear", orange: "warn-base", blue: "brand", "blue-ink": "brand-hover", "red-ink": "bear-ink",
  accent: "brand", "grade-aplus": "bull-ink" };
for (const [legacy, target] of Object.entries(REPOINT)) {
  try {
    assert.ok(new RegExp(`--${legacy}:\\s*var\\(--${target}\\)`).test(root), `--${legacy} must point at --${target}`);
    passed++;
  } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
}

// ---- #64748B is decorative only: it fails AA as normal text ---------------
try {
  assert.ok(ratio(T("text-faint"), T("bg-panel")) < 4.5, "the spec's #64748B is documented as failing AA as text");
  for (const f of fs.readdirSync(path.join(__dirname, "..", "public", "css"))) {
    const src = fs.readFileSync(path.join(__dirname, "..", "public", "css", f), "utf8");
    assert.ok(!/(^|[;{\s])color:\s*var\(--text-faint\)/.test(src), `${f} sets TEXT in --text-faint (fails AA); use --text-muted`);
  }
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

// ---- one focus ring: --border-strong + its glow ----------------------------
try {
  const fv = css.match(/\n:focus-visible\s*\{([^}]*)\}/);
  assert.ok(fv && /outline:\s*2px solid var\(--border-strong\)/.test(fv[1]) && /var\(--focus-glow\)/.test(fv[1]),
    "the universal :focus-visible ring is --border-strong + --focus-glow");
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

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
    if (m) assert.equal(m[1].toUpperCase(), T("bg-app").toUpperCase(), `${f} theme-color`);
  }
  const man = JSON.parse(fs.readFileSync(path.join(pub, "manifest.json"), "utf8"));
  assert.equal(man.theme_color.toUpperCase(), T("bg-app").toUpperCase(), "manifest theme_color");
  assert.equal(man.background_color.toUpperCase(), T("bg-app").toUpperCase(), "manifest background_color");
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

console.log(`\nTightest pair: ${worst.pair} at ${worst.r.toFixed(2)}:1`);
console.log(process.exitCode ? "SOME CONTRAST CHECKS FAILED" : `ALL ${passed} contrast checks passed`);
