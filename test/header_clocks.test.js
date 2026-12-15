/* The deck header's city clocks: Melbourne, Tokyo, London, New York.
 *
 * UI100 #3 (2026-10-20) cut the header to Melbourne + New York. On 2026-12-15
 * the owner asked for London back ("I want the LONDON time up in the corner
 * alongside the new york and melbourne time"), then for an Asia-session clock
 * ("i feel like we need an Asian time"), and picked Tokyo. The four lines run
 * in the order the trading sessions do through the day. Pinned here, off the
 * SHIPPED files:
 *
 *   - the real updateClocks (sliced out of app.js, run on a stub DOM and a
 *     frozen clock) paints "CITY HH:MM" for the four cities, each on its own
 *     zone's clock: a southern summer, a northern summer, the March week when
 *     New York has sprung forward and London has not (4 hours apart, not 5),
 *     which no fixed offset survives, and an evening in London when Tokyo and
 *     Melbourne are already on tomorrow's date
 *   - the tooltip names all four, weekday and date, in the same order, and
 *     its "Page re-reads the scan at" line reads Melbourne's clock
 *   - index.html carries exactly those four spans, in that order
 *   - each city keeps its OWN colour (owner, 2026-07-22): Tokyo orange and
 *     London teal, their colours before UI100
 *   - the group stays ONE column. Every .mc-major is min-width 15.5ch
 *     (130.2px), so a second column widens the header's right group by
 *     ~131px (measured, 2026-12-15 review), and the 960px clock breakpoint
 *     and the one-row header from 1700px were measured for one column. Every
 *     rule that styles the clock BOX is checked, @media rules included, for
 *     every way of making columns: a multi-track grid-template-columns
 *     (repeat() too), the grid / grid-template shorthands, a column auto-flow,
 *     multi-column layout, or a display other than grid / none
 *   - a tap on the clocks on a touch screen (nav.js tipPop, #tip-pop) keeps
 *     the tooltip's line breaks, one city per line
 *
 * The once-a-minute tick and the hidden-tab guard are pinned in leaks.test.js.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const APP = read("public/js/app.js");
const INDEX = read("public/index.html");
const CSS = read("public/css/styles.css").replace(/\/\*[\s\S]*?\*\//g, "");

let passed = 0;
const Q = [];
const test = (n, f) => Q.push([n, f]);

const IDS = ["clk-mel-time", "clk-tyo-time", "clk-ldn-time", "clk-ny-time"];

// The formatters, the CLOCKS table, _fmtClock and updateClocks, exactly as
// shipped: everything from `const _clockFmt` up to `function tickClocks()`.
function paintAt(iso, refreshIso) {
  const start = APP.indexOf("const _clockFmt");
  const end = APP.indexOf("function tickClocks()");
  assert.ok(start > 0 && end > start, "the clock block moved: re-point this test");
  const T = Date.parse(iso);
  assert.ok(Number.isFinite(T), `bad instant ${iso}`);
  const refreshAt = refreshIso ? Date.parse(refreshIso) : 0;
  class FrozenDate extends Date {
    constructor(...a) { if (a.length) super(...a); else super(T); }
    static now() { return T; }
  }
  const els = {};
  const doc = {
    hidden: false,
    getElementById: (id) => (els[id] = els[id] || { id, textContent: "", title: "" }),
  };
  const api = new Function("document", "Date", "_refreshAt",
    APP.slice(start, end) + "\nreturn { updateClocks, CLOCKS };")(doc, FrozenDate, refreshAt);
  api.updateClocks();
  return {
    CLOCKS: api.CLOCKS,
    lines: IDS.map((id) => (els[id] || {}).textContent),
    title: (els.microclock || {}).title || "",
  };
}

test("four city clocks, in session order: Melbourne, Tokyo, London, New York", () => {
  const { CLOCKS } = paintAt("2026-12-15T06:18:00Z");
  assert.deepEqual(CLOCKS.map((c) => c.id), ["mel", "tyo", "ldn", "ny"]);
  const zones = CLOCKS.map((c) => c.fmt.resolvedOptions().timeZone);
  assert.deepEqual(zones, ["Australia/Melbourne", "Asia/Tokyo", "Europe/London", "America/New_York"]);
  // the date line of each tooltip entry is formatted on the same zone
  assert.deepEqual(CLOCKS.map((c) => c.date.resolvedOptions().timeZone), zones);
});

test("southern summer: AEDT / JST / GMT / EST", () => {
  const { lines, title } = paintAt("2026-12-15T06:18:00Z");
  assert.deepEqual(lines, ["MELBOURNE 17:18", "TOKYO 15:18", "LONDON 06:18", "NEW YORK 01:18"]);
  assert.equal(title,
    "Melbourne Tue 17:18 · 15 Dec 2026\n" +
    "Tokyo Tue 15:18 · 15 Dec 2026\n" +
    "London Tue 06:18 · 15 Dec 2026\n" +
    "New York Tue 01:18 · 15 Dec 2026");
});

test("northern summer: AEST / JST (no daylight saving) / BST / EDT", () => {
  const { lines, title } = paintAt("2026-07-01T12:30:00Z");
  assert.deepEqual(lines, ["MELBOURNE 22:30", "TOKYO 21:30", "LONDON 13:30", "NEW YORK 08:30"]);
  assert.equal(title,
    "Melbourne Wed 22:30 · 01 Jul 2026\n" +
    "Tokyo Wed 21:30 · 01 Jul 2026\n" +
    "London Wed 13:30 · 01 Jul 2026\n" +
    "New York Wed 08:30 · 01 Jul 2026");
});

test("the March gap: New York on EDT, London still on GMT, 4 hours apart", () => {
  // US clocks went forward Sun 8 Mar 2026, UK clocks go forward Sun 29 Mar.
  const { lines } = paintAt("2026-03-16T12:00:00Z");
  assert.deepEqual(lines, ["MELBOURNE 23:00", "TOKYO 21:00", "LONDON 12:00", "NEW YORK 08:00"]);
});

test("a London evening: Melbourne and Tokyo are already on tomorrow", () => {
  const { lines, title } = paintAt("2026-12-15T16:30:00Z");
  assert.deepEqual(lines, ["MELBOURNE 03:30", "TOKYO 01:30", "LONDON 16:30", "NEW YORK 11:30"]);
  assert.equal(title,
    "Melbourne Wed 03:30 · 16 Dec 2026\n" +
    "Tokyo Wed 01:30 · 16 Dec 2026\n" +
    "London Tue 16:30 · 15 Dec 2026\n" +
    "New York Tue 11:30 · 15 Dec 2026");
});

test("the tooltip's refresh line reads Melbourne's clock", () => {
  const { title } = paintAt("2026-12-15T06:18:00Z", "2026-12-15T06:23:00Z");
  assert.equal(title.split("\n").length, 5, `want 4 cities + the refresh line: ${JSON.stringify(title)}`);
  assert.ok(title.endsWith("\nPage re-reads the scan at 17:23 (Melbourne)"),
    `the refresh line must read Melbourne (CLOCKS[0]): ${JSON.stringify(title)}`);
  // a refresh time already past prints no refresh line
  assert.ok(!paintAt("2026-12-15T06:18:00Z", "2026-12-15T06:10:00Z").title.includes("re-reads"));
});

test("index.html carries the four clock spans, in order, and nothing else", () => {
  const m = INDEX.match(/<div class="microclock" id="microclock"[^>]*>([\s\S]*?)<\/div>/);
  assert.ok(m, "the #microclock box is gone from index.html");
  const spans = [...m[1].matchAll(/<span class="([^"]+)" id="([^"]+)"/g)].map((x) => [x[1], x[2]]);
  assert.deepEqual(spans, IDS.map((id) => ["mc-major", id]));
  assert.equal((m[1].match(/<span/g) || []).length, 4, "an extra span crept into the clock box");
});

test("each city keeps its own colour: Tokyo orange, London teal", () => {
  const colour = (id) => {
    const m = CSS.match(new RegExp(`#${id}\\s*\\{\\s*color:\\s*([^;}]+);?\\s*\\}`));
    assert.ok(m, `#${id} has no colour rule`);
    return m[1].trim();
  };
  const colours = IDS.map(colour);
  assert.equal(new Set(colours).size, 4, `two cities share a colour: ${colours.join(", ")}`);
  assert.equal(colours[1], "var(--orange)");
  assert.equal(colours[2], "var(--teal)");
});

// ---- one column ------------------------------------------------------------
// Every innermost "selectors { declarations }" block in the stylesheet
// (comments stripped), the ones inside @media blocks included.
const RULES = [...CSS.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ sel: m[1].trim(), body: m[2] }));

// Split on commas outside parentheses (":is(a, b)" is one selector).
function splitTop(s, sep) {
  const out = [];
  let depth = 0, cur = "";
  for (const ch of s) {
    if (ch === "(") depth++;
    else if (ch === ")") depth = Math.max(0, depth - 1);
    if (depth === 0 && (sep === " " ? /\s/.test(ch) : ch === sep)) {
      if (cur.trim()) out.push(cur.trim());
      cur = "";
    } else cur += ch;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

// A rule styles the clock BOX when one of its selectors ENDS on it:
// ".deck-top-right .microclock" and "#microclock" do; ".microclock .mc-major"
// styles the spans, and ".deck-top:is(:has(.microclock))" the header.
function stylesBox(sel) {
  return splitTop(sel, ",").some((one) => {
    let s = one;
    while (/\([^()]*\)/.test(s)) s = s.replace(/\([^()]*\)/g, "");
    const last = s.split(/[\s>+~]+/).filter(Boolean).pop() || "";
    return /(?:\.|#)microclock(?![\w-])/.test(last);
  });
}

function decls(body) {
  return body.split(";").map((d) => d.trim()).filter(Boolean).map((d) => {
    const i = d.indexOf(":");
    return [d.slice(0, i).trim().toLowerCase(),
      d.slice(i + 1).replace(/!important/i, "").trim().toLowerCase().replace(/\s+/g, " ")];
  });
}

// One track: "auto", "1fr", "minmax(0, auto)", "repeat(1, auto)"; never two.
function oneTrack(v) {
  const tracks = splitTop(v, " ");
  if (tracks.length !== 1) return false;
  const rep = tracks[0].match(/^repeat\(\s*([^,]+),\s*(.+)\)$/);
  return !rep || (rep[1].trim() === "1" && splitTop(rep[2], " ").length === 1);
}

// Why a box rule's declaration would make columns (null = fine).
function columnMaker(prop, val) {
  if (prop === "display" && !["grid", "none"].includes(val)) return `display: ${val}`;
  if (prop === "grid-template-columns" && !oneTrack(val)) return `grid-template-columns: ${val}`;
  if (prop === "grid" || prop === "grid-template") return `the ${prop} shorthand`;
  if (prop === "grid-auto-flow" && /\bcolumn\b/.test(val)) return `grid-auto-flow: ${val}`;
  if (["columns", "column-count", "column-width"].includes(prop)) return `multi-column ${prop}`;
  return null;
}

function columnProblems(rules) {
  const out = [];
  for (const r of rules) {
    if (!stylesBox(r.sel)) continue;
    for (const [p, v] of decls(r.body)) {
      const why = columnMaker(p, v);
      if (why) out.push(`${r.sel} { ${why} }`);
    }
  }
  return out;
}

test("the clock group stays one column (each city is a line, not a column)", () => {
  const base = RULES.find((r) => r.sel === ".microclock");
  assert.ok(base, "no .microclock rule");
  const d = Object.fromEntries(decls(base.body));
  assert.equal(d.display, "grid");
  assert.ok(d["grid-template-columns"] && oneTrack(d["grid-template-columns"]),
    `a second column widens the right group ~131px: re-measure the 960px and 1700px header breakpoints first (got ${d["grid-template-columns"]})`);
  const problems = columnProblems(RULES);
  assert.deepEqual(problems, [], `a rule turns the clocks into columns: ${problems.join(" | ")}`);
});

test("the one-column check itself catches every way of making columns", () => {
  // the checker run on rules written the ways the 2026-12-15 review found
  // slipping past the old "auto auto" text match, plus the obvious ones
  const parse = (css) => [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ sel: m[1].trim(), body: m[2] }));
  const caught = [
    ".microclock { display: grid; grid-auto-flow: column; }",
    "@media (min-width: 1700px) { .microclock { grid-template-columns: 1fr 1fr; } }",
    "@media (min-width: 1700px) { .microclock { grid-template-columns: repeat(3, auto); } }",
    ".microclock { grid-template-columns: repeat(2, auto); }",
    ".microclock { grid-template-columns: auto auto !important; }",
    "#microclock { grid-template-columns: auto auto; }",
    "@media (min-width: 1700px) { .microclock { grid: auto / auto auto; } }",
    ".microclock { grid-template: auto / auto auto; }",
    "@media (min-width: 1700px) { .microclock { display: flex; } }",
    ".deck-top-right .microclock { display: inline-flex; }",
    ".deck-top-right > #microclock[title] { display: flex; }",
    ".microclock { columns: 2; }",
    ".microclock { column-count: 2; }",
  ];
  for (const css of caught) assert.ok(columnProblems(parse(css)).length, `missed: ${css}`);
  const fine = [
    ".microclock { display: grid; grid-template-columns: auto; gap: 1px; }",
    ".microclock { grid-template-columns: max-content; }",
    ".microclock { grid-template-columns: repeat(1, auto); }",
    ".microclock { grid-template-columns: minmax(0, auto); }",
    "@media (max-width: 959px) { .microclock { display: none; } }",
    ".microclock .mc-major { display: inline-block; min-width: 15.5ch; }",
    ".deck-top:is(:has(#pm-market), :has(.microclock)) { display: flex; flex-wrap: wrap; }",
    ".rh-n, .microclock, .x { font-variant-numeric: tabular-nums lining-nums; }",
  ];
  for (const css of fine) assert.deepEqual(columnProblems(parse(css)), [], `false alarm: ${css}`);
});

test("a tap on the clocks (touch screens) shows one city per line", () => {
  // nav.js tipPop() writes the title as text into #tip-pop; white-space:
  // normal folded the four lines into one run-on paragraph on a tablet.
  const rule = RULES.find((r) => r.sel === "#tip-pop");
  assert.ok(rule, "no #tip-pop rule");
  const ws = Object.fromEntries(decls(rule.body))["white-space"];
  assert.ok(ws === "pre-line" || ws === "pre-wrap", `#tip-pop must keep line breaks (white-space: ${ws})`);
  assert.match(read("public/js/nav.js"), /pop\.textContent = text;/, "tipPop no longer writes the title as text");
});

(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("PASS  " + n); }
    catch (e) { console.error("FAIL  " + n + "\n      " + e.message); process.exitCode = 1; }
  }
  console.log(process.exitCode ? "\nSOME header_clocks TESTS FAILED" : `\nALL ${passed} header_clocks tests passed`);
})();
