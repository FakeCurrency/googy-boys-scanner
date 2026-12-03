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
// TWO THEMES (2026-12-03): :root is Graphite (the dark default); the
// :root[data-theme="daylight"] block re-values the same LITERAL tokens for
// paper. Every pair below is measured on BOTH, so neither can slip.
const root = (css.match(/:root\s*\{([\s\S]*?)\n\}/) || [, ""])[1];
const dayRoot = (css.match(/:root\[data-theme="daylight"\]\s*\{([\s\S]*?)\n\}/) || [, ""])[1];
assert.ok(root && dayRoot, "styles.css must carry :root (Graphite) and :root[data-theme=\"daylight\"]");
const hexOf = (block) => {
  const out = {};
  for (const m of block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{3,8})\b/g)) out[m[1]] = m[2];
  return out;
};
// 2026-12-02 theme: the legacy names (--bg, --panel, --muted, --green, the
// -ink twins, --grade-*) are REPOINTED at the new tokens with var(); follow
// each alias to its hex so the gate measures what actually paints.
const aliases = {};
for (const m of root.matchAll(/--([\w-]+):\s*var\(--([\w-]+)\)\s*;/g)) aliases[m[1]] = m[2];
const resolve = (literals) => {
  const t = Object.assign({}, literals);
  for (let pass = 0; pass < 5; pass++) {
    for (const [k, v] of Object.entries(aliases)) if (!t[k] && t[v]) t[k] = t[v];
  }
  return t;
};
const THEMES = {
  graphite: { block: root, tokens: resolve(hexOf(root)) },
  daylight: { block: dayRoot, tokens: resolve(Object.assign({}, hexOf(root), hexOf(dayRoot))) },
};
let tokens = THEMES.graphite.tokens;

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

const realCheck = check;
for (const theme of Object.keys(THEMES)) {
  tokens = THEMES[theme].tokens;
  console.log(`\n[${theme}] Text tokens (AA normal text, >=4.5:1):`);
  for (const [n, min] of TEXT) realCheck(n, min);
  console.log(`\n[${theme}] Accent / UI-glyph tokens (AA large-text / UI, >=3:1):`);
  for (const [n, min] of UI) realCheck(n, min);
  // the deck's own inks (2026-12-03): plan labels, chips and the tinted "on"
  // states are text, on the card and on the hovered / selected row
  for (const n of ["plan-num", "plan-in", "plan-sl", "plan-tp", "chip-ink", "chip-sage-ink", "chip-amber-ink",
    "tint-brand-ink", "tint-bull-ink", "tint-bear-ink", "tint-warn-ink", "text-2", "clock-alt"]) {
    for (const surf of ["bg-app", "bg-panel", "bg-elevated", "bg-row-hover", "bg-row-selected"]) {
      const r = ratio(T(n), T(surf));
      try {
        assert.ok(r >= 4.5, `[${theme}] --${n} on --${surf} = ${r.toFixed(2)}:1 (needs >=4.5:1)`);
        passed++;
      } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
    }
  }
}
tokens = THEMES.graphite.tokens;

// ---- each theme's exact values (Graphite + Daylight, 2026-12-03) ----------
// Pinned so a stray edit cannot drift a palette silently; a deliberate
// change edits this table with it.
const PALETTE = {
  graphite: {
    "bg-app": "#17191E", "bg-panel": "#1F2229", "bg-card": "#1F2229",
    "bg-elevated": "#262A33", "bg-sidecar": "#262A33",
    "bg-row-hover": "#252932", "bg-row-selected": "#283040",
    "border-strong": "#3B82F6",
    "text-primary": "#E4E7EC", "text-secondary": "#9EA6B5", "text-muted": "#8D95A5", "text-faint": "#737C8E",
    "bull": "#10B981", "bull-ink": "#34D399", "bear": "#F43F5E", "bear-ink": "#FB7185",
    "warn-base": "#F59E0B", "warn-ink": "#FBBF24", "brand": "#3B82F6", "brand-hover": "#60A5FA",
    "chart-bg": "#1F2229", "chart-crosshair": "#737C8E", "chart-up": "#10B981", "chart-down": "#F43F5E",
    "chart-text": "#9EA6B5",
    "plan-num": "#CFD5DF", "plan-in": "#85A5E0", "plan-sl": "#D9828B", "plan-tp": "#72B896",
    "chip-ink": "#A3ACBC", "chip-sage-ink": "#78BE9C", "chip-amber-ink": "#D6A354",
    "tint-brand-ink": "#93B8F8", "tint-bull-ink": "#7EC8A5",
  },
  daylight: {
    "bg-app": "#EEF0F4", "bg-panel": "#F8F9FB", "bg-card": "#F8F9FB",
    "bg-elevated": "#FFFFFF", "bg-sidecar": "#FFFFFF",
    "text-primary": "#1E2430", "text-secondary": "#525D6F", "text-muted": "#616B7C", "text-faint": "#6E7889",
    "bull": "#157F54", "bear": "#BE3445", "brand": "#2563EB", "warn-base": "#B4690E",
    "border-strong": "#2563EB", "chart-bg": "#F8F9FB", "chart-up": "#157F54", "chart-down": "#BE3445",
    "chart-text": "#525D6F", "plan-num": "#1E2430",
  },
};
const RGBA = {
  graphite: {
    "border-subtle": "rgba(255,255,255,0.06)", "border-default": "rgba(255,255,255,0.11)",
    "focus-glow": "rgba(59,130,246,0.25)", "chart-grid": "rgba(255,255,255,0.04)",
    "chart-border": "rgba(255,255,255,0.11)",
    "bull-pill-bg": "rgba(16,185,129,0.12)", "bull-pill-border": "rgba(16,185,129,0.28)",
    "bear-pill-bg": "rgba(244,63,94,0.12)", "bear-pill-border": "rgba(244,63,94,0.28)",
    "warn-pill-bg": "rgba(245,158,11,0.12)",
    // the low-glare "on" state: 16% fill + 35% hairline
    "tint-brand-bg": "rgba(59,130,246,0.16)", "tint-brand-border": "rgba(59,130,246,0.35)",
    "tint-bull-bg": "rgba(16,185,129,0.16)", "tint-bull-border": "rgba(16,185,129,0.35)",
    "chip-bg": "rgba(255,255,255,0.05)", "chip-border": "rgba(255,255,255,0.09)",
    "chip-sage-bg": "rgba(120,190,156,0.10)", "chip-amber-bg": "rgba(214,163,84,0.10)",
  },
  daylight: {
    "border-subtle": "rgba(15,23,42,0.09)", "chart-grid": "rgba(15,23,42,0.06)",
  },
};
for (const theme of Object.keys(THEMES)) {
  tokens = THEMES[theme].tokens;
  for (const [k, v] of Object.entries(PALETTE[theme])) {
    try {
      assert.equal(String(T(k)).toUpperCase(), v.toUpperCase(), `[${theme}] --${k} drifted`);
      passed++;
    } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
  }
  for (const [k, v] of Object.entries(RGBA[theme])) {
    const m = THEMES[theme].block.match(new RegExp(`--${k}:\\s*([^;]+);`));
    try {
      assert.ok(m && m[1].replace(/\s+/g, "") === v, `[${theme}] --${k} should be ${v}, got ${m && m[1]}`);
      passed++;
    } catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }
  }
}
tokens = THEMES.graphite.tokens;

// ---- Daylight re-values tokens that exist, and ALL of the chart's ----------
try {
  const lit = (block) => {
    const out = {};
    for (const m of block.matchAll(/--([\w-]+):\s*([^;]+);/g)) out[m[1]] = m[2].trim();
    return out;
  };
  const base = lit(root), day = lit(dayRoot);
  for (const k of Object.keys(day)) {
    assert.ok(k in base, `Daylight sets --${k}, which :root never defines`);
    assert.ok(!/^var\(/.test(base[k]), `Daylight re-values --${k}, an ALIAS in :root: re-value its target`);
  }
  for (const k of Object.keys(base)) {
    if (k.startsWith("chart-")) assert.ok(k in day, `Daylight leaves --${k} at its dark value (the chart would mix themes)`);
  }
  // a light page on a dark-only literal is unreadable: no white-alpha token survives
  for (const [k, v] of Object.entries(day)) {
    assert.ok(!/rgba\(255,\s*255,\s*255/.test(v), `Daylight --${k} is a white-alpha value (invisible on paper)`);
  }
  for (const k of ["fill", "fill-2", "border-2", "seg-track", "chip-bg", "chip-border", "border-subtle", "border-default"]) {
    assert.ok(k in day, `Daylight must re-value the white-alpha token --${k}`);
  }
  assert.match(css, /html\[data-theme="daylight"\]\s*\{\s*color-scheme:\s*light;/, "Daylight flips color-scheme");
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

// ---- the deck's low-glare rules (2026-12-03) --------------------------------
try {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, "");
  // plan cells: neutral figures; only the IN / SL / TP1 label is tinted
  assert.match(code, /#results \.rp-v\s*\{\s*color:\s*var\(--plan-num\);/, "plan prices are neutral");
  assert.ok(!/#results \.rp-(in|sl|tp)\s*\{\s*color:/.test(code), "a plan PRICE is coloured again");
  for (const k of ["in", "sl", "tp"]) {
    assert.match(code, new RegExp(`#results \\.rp-k:has\\(\\+ \\.rp-${k}\\)\\s*\\{\\s*color:\\s*var\\(--plan-${k}\\);`), `the ${k} label tint`);
  }
  assert.match(code, /\.rbadge\.trig\s*\{\s*color:\s*var\(--chip-ink\);\s*background:\s*var\(--chip-bg\);/, "setup chips are neutral pills");
  assert.match(code, /\.rbadge\.fresh\s*\{\s*color:\s*var\(--chip-sage-ink\);/, "Triggered recently is soft sage");
  assert.match(code, /\.rbadge\.proxywarn\s*\{\s*color:\s*var\(--chip-amber-ink\);/, "SMA proxy is soft amber");
  // an "on" pill / nav tab / market tab is a tinted surface, never a solid fill + white text
  for (const sel of ["\\.vkf-chip\\.is-active", "\\.vkf-long\\.is-active", "\\.vkf-short\\.is-active",
    "\\.howto-link\\.is-here", "\\.market-btn\\.is-active", "\\.scan-btn\\.is-active"]) {
    const rules = [...code.matchAll(new RegExp(`${sel}\\s*\\{([^}]*)\\}`, "g"))].map((m) => m[1]);
    assert.ok(rules.length, `no rule for ${sel}`);
    const last = rules[rules.length - 1];
    assert.match(last, /background:\s*var\(--tint-(brand|bull|bear|warn)-bg\)/, `${sel} must be a tinted surface`);
    for (const r of rules) {
      assert.ok(!/color:\s*#fff\b/i.test(r), `${sel} sets white text`);
      assert.ok(!/background:\s*var\(--(blue|green|red|brand|bull|bear)\)/.test(r) || r !== last, `${sel} is a full-bleed fill`);
    }
  }
  const dim = code.match(/\.row-wrap\.row-dim\s*\{\s*opacity:\s*([\d.]+)/);
  assert.ok(dim && parseFloat(dim[1]) >= 0.62, "a dimmed deck row must stay readable (opacity >= 0.62)");
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

// ---- GRAPHITE CLEAN LIST (2026-12-03): neutral chips, hairline list ---------
// Scoped to :root[data-theme="graphite"], so Daylight (the default) matches
// none of it. No colour wash may come back inside the block.
try {
  const at = css.indexOf("GRAPHITE CLEAN LIST (2026-12-03, owner");
  assert.ok(at > 0, "the graphite clean-list block is gone from styles.css");
  const block = css.slice(css.lastIndexOf("/*", at)).replace(/\/\*[\s\S]*?\*\//g, "");
  // every rule in the block is graphite-scoped (media queries wrap scoped rules)
  const sels = [...block.matchAll(/(^|\})\s*([^{}@]+)\{/g)].map((m) => m[2].trim()).filter(Boolean);
  assert.ok(sels.length >= 25, `the block shrank to ${sels.length} rules`);
  for (const sel of sels) {
    // split on top-level commas only (an :is(...) list may wrap lines)
    const parts = []; let depth = 0, cur = "";
    for (const ch of sel) {
      if (ch === "(") depth++; else if (ch === ")") depth--;
      if (ch === "," && depth === 0) { parts.push(cur); cur = ""; } else cur += ch;
    }
    parts.push(cur);
    for (const part of parts) {
      assert.match(part.trim(), /^(:root|html)\[data-theme="graphite"\]/, `not graphite-scoped: ${part.trim().slice(0, 70)}`);
    }
  }
  // colours come from the --dk-* tokens only: no literal, no translucent wash
  assert.deepEqual(block.match(/#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|color-mix\([^)]*\)/g) || [], [], "a colour literal / wash is back in the graphite block");
  for (const m of block.matchAll(/background:\s*([^;]+);/g)) {
    assert.match(m[1].trim(), /^(var\(--dk-[\w-]+\)|transparent)$/, `graphite background must be a --dk-* surface, got ${m[1]}`);
  }
  assert.match(block, /html\[data-theme="graphite"\]\s*\{\s*-webkit-font-smoothing:\s*antialiased;\s*-moz-osx-font-smoothing:\s*grayscale;/, "graphite font smoothing");
  assert.match(block, /#results\.rows[\s\S]*?\{\s*gap:\s*0;/, "graphite deck rows have no gap");
  assert.match(block, /\.row-wrap:is\(\.row-dim, \.row-capdim\)\s*\{\s*opacity:\s*1;\s*background:\s*var\(--dk-row-dim\);/, "a dimmed graphite row is opaque and recessed");
  const g = THEMES.graphite.tokens;
  const want = { "dk-chip-bg": "#20242D", "dk-chip-ink": "#D6DCE5", "dk-on-bg": "#282E3A", "dk-on-ink": "#F3F5F8",
    "dk-dot-amber": "#FBBF24", "dk-dot-green": "#34D399", "dk-dot-blue": "#60A5FA", "dk-dot-red": "#F87171",
    "dk-row": "#161920", "dk-row-hover": "#1C2029", "dk-row-dim": "#12151B",
    "dk-grade-bg": "#202530", "dk-grade-ink": "#93C5FD", "dk-dim-ink": "#9BA3B2" };
  for (const [k, v] of Object.entries(want)) assert.equal(String(g[k]).toUpperCase(), v, `--${k} drifted`);
  for (const k of Object.keys(want)) assert.ok(!new RegExp(`--${k}:`).test(dayRoot), `Daylight must not carry --${k}`);
  const pairs = [["dk-chip-ink", "dk-chip-bg"], ["dk-on-ink", "dk-on-bg"], ["dk-grade-ink", "dk-grade-bg"],
    ["dk-dim-ink", "dk-row-dim"], ["text-primary", "dk-row"], ["text-primary", "dk-row-hover"],
    ["text-secondary", "dk-row"], ["text-muted", "dk-row-hover"], ["plan-in", "dk-row-hover"], ["plan-sl", "dk-row-hover"],
    ["plan-tp", "dk-row-hover"], ["dk-chip-ink", "dk-row-hover"]];
  for (const [fg, bg] of pairs) {
    const r = ratio(g[fg], g[bg]);
    assert.ok(r >= 4.5, `[graphite] --${fg} on --${bg} = ${r.toFixed(2)}:1 (needs >=4.5:1)`);
  }
  for (const d of ["dk-dot-amber", "dk-dot-green", "dk-dot-blue", "dk-dot-red"]) {
    for (const bg of ["dk-chip-bg", "dk-on-bg"]) assert.ok(ratio(g[d], g[bg]) >= 3, `--${d} on --${bg} under 3:1`);
  }
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

// ---- js/theme.js: before first paint, on every page -------------------------
try {
  const pub = path.join(__dirname, "..", "public");
  const themeJs = fs.readFileSync(path.join(pub, "js", "theme.js"), "utf8");
  assert.match(themeJs, /var KEY = "vivek_theme";/, "the localStorage key is vivek_theme");
  // Daylight is the default (owner, 2026-12-03): only a saved "graphite" is dark
  assert.match(themeJs, /function norm\(v\) \{ return v === "graphite" \? "graphite" : "daylight"; \}/, "nothing saved = Daylight");
  assert.match(themeJs, /catch \(_\) \{ return "daylight"; \}/, "storage refused = Daylight");
  assert.match(themeJs, /setAttribute\("data-theme", t\)/, "the theme goes on <html data-theme>");
  assert.match(themeJs, /new CustomEvent\("vivek:theme"/, "a switch fires vivek:theme (chart.js re-reads its tokens on it)");
  const tc = themeJs.match(/THEME_COLOR = \{ graphite: "(#[0-9A-Fa-f]{6})", daylight: "(#[0-9A-Fa-f]{6})" \}/);
  assert.ok(tc, "theme.js THEME_COLOR not found");
  assert.equal(tc[1].toUpperCase(), THEMES.graphite.tokens["bg-app"].toUpperCase(), "theme.js graphite chrome colour = --bg-app");
  assert.equal(tc[2].toUpperCase(), THEMES.daylight.tokens["bg-app"].toUpperCase(), "theme.js daylight chrome colour = Daylight --bg-app");
  for (const f of fs.readdirSync(pub).filter((n) => n.endsWith(".html") && n !== "offline.html")) {
    const html = fs.readFileSync(path.join(pub, f), "utf8");
    const at = html.search(/<script src="js\/theme\.js\?v=\d+"><\/script>/);
    assert.ok(at > 0, `${f} must load js/theme.js, blocking (no defer/async)`);
    assert.ok(at < html.indexOf('rel="stylesheet"'), `${f}: js/theme.js must come before the first stylesheet (no dark flash)`);
  }
  passed++;
} catch (e) { console.error("FAIL  " + e.message); process.exitCode = 1; }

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

// ---- --text-faint (the owner's muted grey) is decorative only: it fails AA as text ---------------
try {
  for (const theme of Object.keys(THEMES)) {
    const t = THEMES[theme].tokens;
    assert.ok(ratio(t["text-faint"], t["bg-panel"]) < 4.5, `[${theme}] --text-faint is documented as failing AA as text`);
  }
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
