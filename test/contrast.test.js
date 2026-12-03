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
// --blue (= --brand, TradingView #2962FF) is a FILL under white text and the
// A badge, not a glyph on the page: it is held to white-on-fill >= 4.5 below,
// and --blue-ink (#6699FF / #1E53E5) carries blue TEXT on every surface.
const UI = [
  ["green", 3.0], ["red", 3.0], ["orange", 3.0],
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

// ---- each theme's exact values (TradingView Dark + Light, 2026-12-03) ----
// Pinned so a stray edit cannot drift a palette silently; a deliberate
// change edits this table with it.
const PALETTE = {
  graphite: {
    "bg-app": "#131722", "bg-panel": "#1E222D", "bg-card": "#1E222D",
    "bg-elevated": "#2A2E39", "bg-sidecar": "#2A2E39",
    "bg-row-hover": "#242936", "bg-row-selected": "#252B3B",
    "border-default": "#363A45", "border-strong": "#6699FF", "card-border": "#2A2E39",
    "text-primary": "#D1D4DC", "text-secondary": "#9598A1", "text-muted": "#9598A1", "text-faint": "#787B86",
    "bull": "#089981", "bull-ink": "#2CC99A", "bear": "#F23645", "bear-ink": "#FF6B78",
    "warn-base": "#FF9800", "warn-ink": "#FFB74D", "brand": "#2962FF", "brand-hover": "#6699FF",
    "chart-bg": "#131722", "chart-grid": "#1E222D", "chart-crosshair": "#787B86",
    "chart-up": "#089981", "chart-down": "#F23645", "chart-text": "#B2B5BE",
    "plan-num": "#D1D4DC", "plan-in": "#6699FF", "plan-sl": "#FF6B78", "plan-tp": "#2CC99A",
    "chip-bg": "#2A2E39", "chip-ink": "#9598A1", "chip-sage-ink": "#2CC99A",
    "tint-brand-ink": "#6699FF", "tint-bull-ink": "#2CC99A",
    "grade-on": "#FFFFFF", "grade-aplus-bg": "#06806C", "grade-a-bg": "#2962FF", "grade-aminus-bg": "#0E7490",
    "grade-quiet-bg": "#2A2E39", "grade-quiet-ink": "#D1D4DC", "aplus-edge": "#089981",
    "spark-up": "#26A69A", "spark-down": "#FF6B78", "spark-flat": "#787B86", "rr-hi": "#2CC99A",
  },
  daylight: {
    "bg-app": "#F0F3FA", "bg-panel": "#FFFFFF", "bg-card": "#FFFFFF",
    "bg-elevated": "#F8FAFD", "bg-sidecar": "#F8FAFD", "border-default": "#E0E3EB", "card-border": "#E0E3EB",
    "text-primary": "#131722", "text-secondary": "#5D606B", "text-muted": "#5D606B", "text-faint": "#787B86",
    "bull": "#089981", "bull-ink": "#067865", "bear": "#F23645", "bear-ink": "#CC2234",
    "brand": "#2962FF", "brand-hover": "#1E53E5", "warn-base": "#E65100",
    "border-strong": "#2962FF", "chart-bg": "#FFFFFF", "chart-grid": "#F0F3FA", "chart-up": "#089981", "chart-down": "#F23645",
    "chart-text": "#131722", "plan-num": "#131722", "chip-bg": "#F0F3FA", "chip-ink": "#5D606B",
    "grade-aplus-bg": "#06806C", "grade-a-bg": "#2962FF", "grade-quiet-bg": "#E0E3EB", "grade-quiet-ink": "#363A45",
    "spark-up": "#089981", "spark-down": "#F23645", "spark-flat": "#787B86", "rr-hi": "#067865",
  },
};
const RGBA = {
  graphite: {
    "focus-glow": "rgba(102,153,255,0.28)",
    "bull-pill-bg": "rgba(8,153,129,0.14)", "bull-pill-border": "rgba(8,153,129,0.35)",
    "bear-pill-bg": "rgba(242,54,69,0.14)", "bear-pill-border": "rgba(242,54,69,0.35)",
    "warn-pill-bg": "rgba(255,152,0,0.14)",
    // the low-glare "on" state: 16% fill + a 45% hairline
    "tint-brand-bg": "rgba(41,98,255,0.16)", "tint-brand-border": "rgba(41,98,255,0.45)",
    "tint-bull-bg": "rgba(8,153,129,0.16)", "tint-bull-border": "rgba(8,153,129,0.45)",
    "chip-sage-bg": "rgba(8,153,129,0.14)", "chart-vol-up": "rgba(8,153,129,0.50)",
  },
  daylight: {
    "border-subtle": "rgba(19,23,34,0.08)", "chart-vol-down": "rgba(242,54,69,0.50)",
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

// ---- TRADINGVIEW HIERARCHY (2026-12-03): one job per colour, both themes ----
// Solid grade badges (A+ green, A blue, A- teal-slate, the rest neutral),
// spaced cards, neutral chips, directional sparklines. Rules never branch on
// the theme: the old Graphite-only clean-list block must not come back.
try {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.ok(!/\[data-theme="graphite"\]\s[^{]*\{/.test(code.replace(/html\[data-theme="graphite"\]\s*\{[^}]*\}/g, "")),
    "a Graphite-only rule is back: both themes share one set of rules and differ by token only");
  assert.ok(!/--dk-[\w-]+:/.test(root), "the --dk-* clean-list tokens are gone");
  for (const theme of Object.keys(THEMES)) {
    const t = THEMES[theme].tokens;
    // white text on every solid grade fill + on the brand fill clears AA
    for (const bg of ["grade-aplus-bg", "grade-a-bg", "grade-aminus-bg", "brand"]) {
      const r = ratio(t["grade-on"], t[bg]);
      assert.ok(r >= 4.5, `[${theme}] --grade-on on --${bg} = ${r.toFixed(2)}:1`);
    }
    const q = ratio(t["grade-quiet-ink"], t["grade-quiet-bg"]);
    assert.ok(q >= 4.5, `[${theme}] quiet grade pill = ${q.toFixed(2)}:1`);
    // the two top grades are told apart by hue, not only by letter
    assert.notEqual(t["grade-aplus-bg"], t["grade-a-bg"], `[${theme}] A+ and A share a fill`);
    for (const surf of ["bg-app", "bg-panel", "bg-elevated", "bg-row-hover", "bg-row-selected"]) {
      assert.ok(ratio(t["rr-hi"], t[surf]) >= 4.5, `[${theme}] --rr-hi on --${surf} under 4.5:1`);
      for (const sp of ["spark-up", "spark-down", "spark-flat", "aplus-edge"]) {
        if (surf === "bg-row-selected") continue;
        assert.ok(ratio(t[sp], t[surf]) >= 3, `[${theme}] --${sp} on --${surf} under 3:1 (a line / edge)`);
      }
    }
  }
  // 1. the badge: 44x32, 8px radius, 14px / 800, solid fill per grade
  assert.match(code, /#results \.row-wrap\[data-grade="A\+"\]\s*\{\s*--grade-bg:\s*var\(--grade-aplus-bg\);\s*--grade-fg:\s*var\(--grade-on\);/, "A+ badge = solid green");
  assert.match(code, /#results \.row-wrap\[data-grade="A"\]\s*\{\s*--grade-bg:\s*var\(--grade-a-bg\);\s*--grade-fg:\s*var\(--grade-on\);/, "A badge = solid blue");
  assert.match(code, /#results \.row-wrap\[data-grade="A-"\]\s*\{\s*--grade-bg:\s*var\(--grade-aminus-bg\);/, "A- badge = teal-slate");
  assert.match(code, /#results \.row-wrap\[data-grade\]\s*\{\s*--grade-bg:\s*var\(--grade-quiet-bg\);\s*--grade-fg:\s*var\(--grade-quiet-ink\);/, "lower grades are a quiet pill");
  const badge = code.match(/#results \.row-wrap\[data-grade\]:hover \.row-grade\s*\{([^}]*)\}/);
  assert.ok(badge, "the grade badge rule is gone");
  for (const d of [/min-width:\s*44px/, /height:\s*32px/, /border-radius:\s*8px/, /background:\s*var\(--grade-bg\)/,
    /color:\s*var\(--grade-fg\)/, /font:\s*800 14px/]) assert.match(badge[1], d, `grade badge lost ${d}`);
  assert.match(code, /#results \.row-wrap\[data-grade="A\+"\]::before\s*\{[^}]*width:\s*3px;[^}]*background:\s*var\(--aplus-edge\);/, "the A+ card's 3px green edge");
  assert.match(code, /\.seg-btn\[data-tab="a"\]::before\s*\{\s*background:\s*var\(--grade-a-bg\);/, "the A tab's blue dot");
  // 2. spaced cards
  assert.match(code, /#results\.rows, body\.density-compact #results\.rows\s*\{\s*gap:\s*6px;/, "cards 6px apart");
  assert.match(code, /#results \.row-wrap\s*\{\s*background:\s*var\(--bg-card\);\s*border:\s*1px solid var\(--card-border\);\s*border-radius:\s*10px;/, "10px bordered cards");
  // 3. neutral chips: only Triggered recently (green) and the risk warnings carry colour
  const neutral = code.match(/:is\(([^{]*)\)\s*\{\s*color:\s*var\(--chip-ink\);\s*background:\s*var\(--chip-bg\);\s*border:\s*1px solid var\(--chip-border\);/);
  assert.ok(neutral, "the neutral-chip rule is gone");
  for (const sel of [".rbadge.trig", ".rbadge.wk", ".rbadge.struct", ".rbadge.hiconv", ".rbadge.proxywarn",
    ".badge.sector", ".row-held", ".row-secfull"]) assert.ok(neutral[1].includes(sel), `${sel} must be a neutral chip`);
  // 5. directional sparklines
  assert.match(code, /\.row-spark\.spark-up\s*\{\s*color:\s*var\(--spark-up\);/, "a rising sparkline is green");
  assert.match(code, /\.row-spark\.spark-down\s*\{\s*color:\s*var\(--spark-down\);/, "a falling sparkline is red");
  assert.ok(!/\.row-spark polyline\s*\{\s*stroke:/.test(code), "a theme rule repaints every sparkline one colour");
  assert.match(code, /\.rk-rr\.hi\s*\{\s*color:\s*var\(--rr-hi\);\s*font-weight:\s*700;/, "2.5R+ reads green + bold");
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
