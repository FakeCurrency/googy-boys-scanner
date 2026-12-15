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
 *     which no fixed offset survives, an evening in London when Tokyo and
 *     Melbourne are already on tomorrow's date, and five past midnight in
 *     each city, which reads 00:05, never 24:05
 *   - the tooltip names all four, weekday and date, in the same order, and
 *     its "Page re-reads the scan at" line reads Melbourne's clock
 *   - index.html carries exactly those four spans, in that order
 *   - each city keeps its OWN colour (owner, 2026-07-22): one colour rule per
 *     city, naming that city alone, Tokyo orange and London teal (their
 *     colours before UI100), and no rule colours the lines as a group
 *   - the group stays ONE column. Every .mc-major is min-width 15.5ch
 *     (130.2px), so a second column widens the header's right group by
 *     ~131px (measured, 2026-12-15 review), and the 960px clock breakpoint
 *     and the one-row header from 1700px were measured for one column. Every
 *     rule whose selector lands on the box or on a clock line is read, @media
 *     rules and :is() / :where() lists included, for the ways of making
 *     columns two reviews found: a column template of more than one track
 *     (or a var(), which could hold any), grid areas side by side, the grid /
 *     grid-template shorthands, a column auto-flow, multi-column layout, a
 *     display other than grid / inline-grid / none on the box, and grid
 *     placement, order or display:none on a line. That reading is a quick
 *     first check, not a proof: the e2e smoke test measures the rendered
 *     box at 960, 1500 and 1800px, which catches the ways it cannot see
 *   - a tap on the clocks on a touch screen shows one city per line, and
 *     only the clocks do: the real nav.js tipPop, run on a stub DOM, puts a
 *     class on #tip-pop for an element with data-tip-lines (the clock box
 *     has it in index.html) before it measures the popover, takes it off
 *     for any other title, and writes each title as it is; the stylesheet
 *     keeps line breaks for #tip-pop with that class alone. Kept everywhere
 *     (2026-12-15), they made Ignition's caveat note ~200px taller, off the
 *     bottom of a short touch screen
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
const NAV = read("public/js/nav.js");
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

test("five past midnight reads 00:05 in each city, never 24:05", () => {
  // A 24-hour clock can run 01..24 instead of 00..23 (hourCycle h24, and
  // hour12:false on some engines); only an instant after midnight shows it.
  const cases = [
    ["2026-12-15T13:05:00Z", 0, ["MELBOURNE 00:05", "TOKYO 22:05", "LONDON 13:05", "NEW YORK 08:05"]],
    ["2026-12-15T15:05:00Z", 1, ["MELBOURNE 02:05", "TOKYO 00:05", "LONDON 15:05", "NEW YORK 10:05"]],
    ["2026-12-16T00:05:00Z", 2, ["MELBOURNE 11:05", "TOKYO 09:05", "LONDON 00:05", "NEW YORK 19:05"]],
    ["2026-12-16T05:05:00Z", 3, ["MELBOURNE 16:05", "TOKYO 14:05", "LONDON 05:05", "NEW YORK 00:05"]],
  ];
  const names = ["Melbourne", "Tokyo", "London", "New York"];
  for (const [iso, i, want] of cases) {
    const { lines, title } = paintAt(iso);
    assert.deepEqual(lines, want, `at ${iso}`);
    assert.equal(title.split("\n")[i], `${names[i]} Wed 00:05 · 16 Dec 2026`, `the tooltip at ${iso}`);
  }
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

// ---- reading the stylesheet --------------------------------------------------
// Every innermost "selectors { declarations }" block (comments stripped), the
// ones inside @media blocks included.
const parseRules = (css) => [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ sel: m[1].trim(), body: m[2] }));
const RULES = parseRules(CSS);

// Split s at each character isSep accepts, outside (), [] and quotes.
function splitTop(s, isSep) {
  const out = [];
  let depth = 0, quote = "", cur = "";
  for (const ch of s) {
    if (quote) { if (ch === quote) quote = ""; }
    else if (ch === '"' || ch === "'") quote = ch;
    else if (ch === "(" || ch === "[") depth++;
    else if (ch === ")" || ch === "]") depth = Math.max(0, depth - 1);
    else if (depth === 0 && isSep(ch)) { if (cur.trim()) out.push(cur.trim()); cur = ""; continue; }
    cur += ch;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}
const COMMA = (ch) => ch === ",";
const SPACE = (ch) => /\s/.test(ch);
const SLASH = (ch) => ch === "/";
const COMB = /^[ >+~]$/;

// One complex selector as compounds and the combinators between them:
// ".a > .b:is(.c, .d) .e" -> [".a", ">", ".b:is(.c, .d)", " ", ".e"].
function tokens(sel) {
  const out = [];
  let depth = 0, quote = "", cur = "", comb = null;
  for (const ch of sel.trim()) {
    if (!quote && depth === 0 && /[\s>+~]/.test(ch)) {
      if (cur) { out.push(cur); cur = ""; comb = " "; }
      if (!/\s/.test(ch)) comb = ch;              // > + ~ beat a plain space
      continue;
    }
    if (comb !== null) { if (out.length) out.push(comb); comb = null; }
    if (quote) { if (ch === quote) quote = ""; }
    else if (ch === '"' || ch === "'") quote = ch;
    else if (ch === "(" || ch === "[") depth++;
    else if (ch === ")" || ch === "]") depth = Math.max(0, depth - 1);
    cur += ch;
  }
  if (cur) out.push(cur);
  return out;
}

// The index of the ")" that closes the "(" at s[open].
function closeOf(s, open) {
  let depth = 0, quote = "";
  for (let i = open; i < s.length; i++) {
    const ch = s[i];
    if (quote) { if (ch === quote) quote = ""; }
    else if (ch === '"' || ch === "'") quote = ch;
    else if (ch === "(") depth++;
    else if (ch === ")" && --depth === 0) return i;
  }
  return s.length - 1;
}

// The readings of one compound, each a path (compounds and combinators) that
// ends on the element styled, with no functional pseudo-class left in it. An
// :is() / :where() (and the old :matches / :-webkit-any / :-moz-any) opens
// into one reading per argument, its ancestors kept. A :has() / :not() is cut
// out: it never names the element styled (".deck-top:has(.microclock)"
// styles the header, ":not(.microclock)" anything but the box).
function compoundPaths(c) {
  const m = /:(is|where|matches|-webkit-any|-moz-any|has|not)\(/i.exec(c);
  if (!m) return [[c]];
  const open = m.index + m[0].length - 1;
  const close = closeOf(c, open);
  const rest = compoundPaths(c.slice(0, m.index) + c.slice(close + 1));
  if (/^(has|not)$/i.test(m[1])) return rest;
  const out = [];
  for (const arg of splitTop(c.slice(open + 1, close), COMMA)) {
    for (const ap of selectorPaths(arg)) {
      for (const rp of rest) {
        // the argument's last compound and the rest are one element; the
        // argument's ancestors (then the rest's) come before it
        out.push([...ap.slice(0, -1), ...rp.slice(0, -1), ap[ap.length - 1] + rp[rp.length - 1]]);
      }
    }
  }
  return out;
}

// One complex selector as every path it can be read as.
function selectorPaths(sel) {
  let out = [[]];
  for (const tok of tokens(sel)) {
    if (COMB.test(tok)) { out = out.map((p) => [...p, tok]); continue; }
    const alts = compoundPaths(tok);
    out = out.flatMap((p) => alts.map((a) => [...p, ...a]));
  }
  return out.filter((p) => p.length);
}

const PSEUDO_ELEMENT = /::|:(?:before|after|first-line|first-letter)(?![\w-])/i;
const BOX = /[.#]microclock(?![\w-])|\[[^\]]*microclock/;
const LINE = /\.mc-major(?![\w-])|#clk-[a-z]+-time(?![\w-])|\[[^\]]*(?:mc-major|clk-)/;
const CITY = (subject) => IDS.find((id) => new RegExp(`#${id}(?![\\w-])`).test(subject)) || null;

// A compound that could be any clock line: once attribute tests and
// pseudo-classes are dropped, nothing but "span", "*" or nothing is left.
const anyLine = (c) => /^(?:\*|span)?$/i.test(c.replace(/\[[^\]]*\]/g, "").replace(/:[\w-]+(?:\([^()]*\))?/g, ""));

// What a rule's selector lands on, path by path: { kind: "box" | "line",
// subject }. A line is named (#clk-<city>-time, .mc-major) or any span / *
// under the box. A pseudo-element is neither (".microclock::after" is not
// the box), nor is a sibling of the box (".microclock + *").
function landings(sel) {
  const out = [];
  for (const one of splitTop(sel, COMMA)) {
    for (const p of selectorPaths(one)) {
      const subject = p[p.length - 1];
      if (COMB.test(subject) || PSEUDO_ELEMENT.test(subject)) continue;
      if (BOX.test(subject)) out.push({ kind: "box", subject });
      const underBox = p.some((c, i) => i < p.length - 1 && !COMB.test(c) && BOX.test(c) && /^[ >]$/.test(p[i + 1] || ""));
      if (LINE.test(subject) || (anyLine(subject) && underBox)) out.push({ kind: "line", subject });
    }
  }
  return out;
}

function decls(body) {
  return body.split(";").map((d) => d.trim()).filter((d) => d.includes(":")).map((d) => {
    const i = d.indexOf(":");
    return [d.slice(0, i).trim().toLowerCase(),
      d.slice(i + 1).replace(/!\s*important/i, "").trim().toLowerCase().replace(/\s+/g, " ")];
  });
}

// One column track: "auto", "1fr", "max-content", "minmax(0, auto)",
// "repeat(1, auto)"; line names ("[clock] auto") are not tracks. A var()
// could hold any number of tracks, so it never counts as one.
function oneTrack(v) {
  if (/var\(/.test(v)) return false;
  const tracks = splitTop(v.replace(/\[[^\]]*\]/g, " "), SPACE);
  if (tracks.length !== 1 || /^(?:subgrid|masonry)$/.test(tracks[0])) return false;
  const rep = tracks[0].match(/^repeat\(\s*([^,]+),\s*(.+)\)$/);
  return !rep || (rep[1].trim() === "1" && oneTrack(rep[2]));
}

// grid areas side by side: "a b" in one string ("a" "b" stacks them)
const sideBySide = (v) => [...v.matchAll(/"([^"]*)"|'([^']*)'/g)]
  .some((m) => (m[1] === undefined ? m[2] : m[1]).trim().split(/\s+/).length > 1);

// The grid / grid-template shorthands: areas side by side, or a column side
// (after "/") that is not one track, or (grid only) a column auto-flow there.
function shorthandColumns(prop, v) {
  if (/var\(/.test(v)) return `${prop}: ${v} (a var() could hold any columns)`;
  if (sideBySide(v)) return `${prop}: ${v} (areas side by side)`;
  const halves = splitTop(v, SLASH);
  if (halves.length < 2) return null;
  if (prop === "grid" && /\bauto-flow\b/.test(halves[1])) return `grid: ${v} (column auto-flow)`;
  return oneTrack(halves[1]) ? null : `${prop}: ${v}`;
}

// Why a declaration on the clock BOX would make columns (null = it would not).
function boxColumns(prop, val) {
  if (prop === "display" && !["grid", "inline-grid", "none"].includes(val)) return `display: ${val}`;
  if (prop === "grid-template-columns" && !oneTrack(val)) return `grid-template-columns: ${val}`;
  if (prop === "grid-template-areas" && (sideBySide(val) || /var\(/.test(val))) return `grid-template-areas: ${val}`;
  if (prop === "grid" || prop === "grid-template") return shorthandColumns(prop, val);
  if (prop === "grid-auto-flow" && /\bcolumn\b/.test(val)) return `grid-auto-flow: ${val}`;
  if (["columns", "column-count", "column-width"].includes(prop) && !/^(?:auto|1)(?: (?:auto|1))?$/.test(val))
    return `multi-column ${prop}: ${val}`;
  return null;
}

// Why a declaration on a clock LINE would move it out of its row in session
// order, or drop it (null = it would not).
function lineMoves(prop, val) {
  if (/^grid-(?:column|row)(?:-start|-end)?$|^grid-area$/.test(prop) && val !== "auto") return `${prop}: ${val}`;
  if (prop === "order" && val !== "0") return `order: ${val}`;
  if (prop === "display" && val === "none") return "display: none (a city drops out)";
  return null;
}

function columnProblems(rules) {
  const out = [];
  for (const r of rules) {
    const kinds = new Set(landings(r.sel).map((l) => l.kind));
    if (!kinds.size) continue;
    for (const [p, v] of decls(r.body)) {
      const why = (kinds.has("box") && boxColumns(p, v)) || (kinds.has("line") && lineMoves(p, v));
      if (why) out.push(`${r.sel} { ${why} }`);
    }
  }
  return out;
}

test("each city keeps its own colour: one rule per city, Tokyo orange, London teal", () => {
  const byCity = Object.fromEntries(IDS.map((id) => [id, []]));
  const shared = [];
  for (const r of RULES) {
    const colour = decls(r.body).filter(([p]) => p === "color" || p === "-webkit-text-fill-color");
    if (!colour.length) continue;
    const lines = landings(r.sel).filter((l) => l.kind === "line");
    if (!lines.length) continue;
    const cities = new Set(lines.map((l) => CITY(l.subject)));
    if (cities.size !== 1 || cities.has(null)) { shared.push(r.sel); continue; }
    byCity[[...cities][0]].push(...colour.map(([, v]) => v));
  }
  assert.deepEqual(shared, [], `a rule colours several clock lines at once, over the cities' own colours: ${shared.join(" | ")}`);
  for (const id of IDS) assert.equal(byCity[id].length, 1, `#${id} needs exactly one colour rule: ${byCity[id].join(", ") || "none"}`);
  const colours = IDS.map((id) => byCity[id][0]);
  assert.equal(new Set(colours).size, 4, `two cities share a colour: ${colours.join(", ")}`);
  assert.equal(colours[1], "var(--orange)");
  assert.equal(colours[2], "var(--teal)");
});

test("the clock group stays one column (each city is a line, not a column)", () => {
  const base = RULES.find((r) => r.sel === ".microclock");
  assert.ok(base, "no .microclock rule");
  const d = Object.fromEntries(decls(base.body));
  assert.equal(d.display, "grid");
  assert.ok(d["grid-template-columns"] && oneTrack(d["grid-template-columns"]),
    `a second column widens the right group ~131px: re-measure the 960px and 1700px header breakpoints first (got ${d["grid-template-columns"]})`);
  // the box is read through :is() too (the NUMERIC PRECISION list names it)
  assert.ok(RULES.some((r) => r.sel.startsWith(":root :is(") && landings(r.sel).some((l) => l.kind === "box")),
    "the :is() reading lost the NUMERIC PRECISION rule's .microclock");
  const problems = columnProblems(RULES);
  assert.deepEqual(problems, [], `a rule turns the clocks into columns: ${problems.join(" | ")}`);
});

test("the one-column reading catches what two reviews found, and only that", () => {
  // run on rules written the ways the 2026-12-15 reviews found slipping past
  // earlier versions of this check, plus the obvious ones
  const caught = [
    ".microclock { display: grid; grid-auto-flow: column; }",
    "@media (min-width: 1700px) { .microclock { grid-template-columns: 1fr 1fr; } }",
    "@media (min-width: 1700px) { .microclock { grid-template-columns: repeat(3, auto); } }",
    ".microclock { grid-template-columns: repeat(2, auto); }",
    ".microclock { grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); }",
    ".microclock { grid-template-columns: auto auto !important; }",
    ".microclock { grid-template-columns: [a] auto [b] auto; }",
    ".microclock { grid-template-columns: var(--clock-cols); }",
    "#microclock { grid-template-columns: auto auto; }",
    ".microclock { grid-template-areas: \"mel tyo\" \"ldn ny\"; }",
    "@media (min-width: 1700px) { .microclock { grid: auto / auto auto; } }",
    ".microclock { grid: auto / auto-flow; }",
    ".microclock { grid: \"a b\"; }",
    ".microclock { grid-template: auto / auto auto; }",
    ".microclock { grid-template: \"a b\" auto; }",
    "@media (min-width: 1700px) { .microclock { display: flex; } }",
    ".deck-top-right .microclock { display: inline-flex; }",
    ".deck-top-right > #microclock[title] { display: flex; }",
    ".microclock { display: block; }",
    ".microclock { display: contents; }",
    ".microclock { columns: 2; }",
    ".microclock { column-count: 2; }",
    ".microclock { column-width: 8ch; }",
    // the box inside an :is() / :where() list
    ":root :is(td, th, .microclock, .al-time) { grid-template-columns: auto auto; }",
    ":root :is(td, .microclock) { display: block; }",
    ".deck-top-right :is(.microclock) { display: flex; }",
    ".deck-top-right :where(.x, #microclock) { grid-auto-flow: column; }",
    ".x:is(.deck-top-right .microclock) { display: flex; }",
    "[id=\"microclock\"] { display: flex; }",
    // a line placed or ordered by hand, or dropped
    ".mc-major:nth-child(even) { grid-column: 2; }",
    ".microclock .mc-major:nth-child(even) { grid-column: 2; }",
    "#clk-ny-time { grid-area: 1 / 2; }",
    "#clk-ldn-time { grid-row: 1; }",
    ".microclock > span:last-child { grid-column-start: 2; }",
    ".microclock span + span { grid-column: 2; }",
    ".microclock > * { grid-column-end: span 2; }",
    "#clk-ny-time { order: -1; }",
    "@media (max-width: 1200px) { #clk-tyo-time { display: none; } }",
  ];
  for (const css of caught) assert.ok(columnProblems(parseRules(css)).length, `missed: ${css}`);
  const fine = [
    ".microclock { display: grid; grid-template-columns: auto; gap: 1px; }",
    ".microclock { display: inline-grid; }",
    ".microclock { grid-template-columns: max-content; }",
    ".microclock { grid-template-columns: repeat(1, auto); }",
    ".microclock { grid-template-columns: minmax(0, auto); }",
    ".microclock { grid-template-columns: [clock] auto [end]; }",
    ".microclock { grid-template-areas: \"mel\" \"tyo\" \"ldn\" \"ny\"; }",
    ".microclock { grid: auto-flow / auto; }",
    ".microclock { grid-template: repeat(4, auto) / auto; }",
    ".microclock { columns: auto; }",
    "@media (max-width: 959px) { .microclock { display: none; } }",
    ".microclock .mc-major { display: inline-block; min-width: 15.5ch; }",
    ".microclock::after { display: block; content: ''; }",
    ".microclock::before { display: flex; }",
    ".deck-top:is(:has(#pm-market), :has(.microclock)) { display: flex; flex-wrap: wrap; }",
    ".deck-top:has(> .microclock) { display: flex; }",
    ".deck-top-right > :not(.microclock) { display: flex; }",
    ".microclock + .search-trigger { display: flex; }",
    ".microclock ~ * { grid-column: 2; }",
    ".microclock-label { display: flex; }",
    ".mc-major-x { grid-column: 2; }",
    ".rh-n, .microclock, .x { font-variant-numeric: tabular-nums lining-nums; }",
    ":root :is(td, th, .microclock) { font-variant-numeric: tabular-nums lining-nums; }",
  ];
  for (const css of fine) assert.deepEqual(columnProblems(parseRules(css)), [], `false alarm: ${css}`);
});

// ---- the touch popover --------------------------------------------------------
// A function's source, exactly as shipped (same walk as chart_fixes.test.js).
function fnSrc(name, src) {
  const at = src.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no function ${name}`);
  for (let i = src.indexOf("{", at); i < src.length; i++) {
    if (src[i] !== "}") continue;
    const cand = src.slice(at, i + 1);
    try { new Function("return (" + cand + ");"); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error("slice " + name);
}

// The real tipPop, sliced out of nav.js, on a stub DOM: a screen with no
// hover, listeners recorded, and elements that answer the two closest()
// calls tipPop makes ("[title]", and its list of controls, by a flag).
// Returns tap(el): the popover's text and classes after a tap on el, and its
// classes each time tipPop read its size.
function tipPopStub() {
  const on = {};
  const listen = (where) => (type, fn) => { (on[`${where} ${type}`] = on[`${where} ${type}`] || []).push(fn); };
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const node = (attrs, parent = null, control = false) => ({
    attrs, parent, control,
    getAttribute(n) { return has(this.attrs, n) ? this.attrs[n] : null; },
    hasAttribute(n) { return has(this.attrs, n); },
    contains(o) { for (let e = o; e; e = e.parent) if (e === this) return true; return false; },
    closest(sel) {
      for (let e = this; e; e = e.parent) if (sel === "[title]" ? e.hasAttribute("title") : e.control) return e;
      return null;
    },
    getBoundingClientRect: () => ({ left: 860, right: 990, top: 12, bottom: 82, width: 130, height: 70 }),
  });
  let pop = null, under = null;
  const sized = [];
  const doc = {
    addEventListener: listen("document"),
    elementFromPoint: () => under,
    body: { appendChild: (n) => n },
    createElement: () => {
      const cls = new Set();
      pop = {
        attrs: {}, hidden: false, textContent: "", style: {},
        setAttribute(n, v) { this.attrs[n] = String(v); },
        classList: {
          toggle(c, force) { const want = force === undefined ? !cls.has(c) : !!force; if (want) cls.add(c); else cls.delete(c); return want; },
          add(c) { cls.add(c); }, remove(c) { cls.delete(c); }, contains(c) { return cls.has(c); },
        },
        classes: () => [...cls],
        get offsetWidth() { sized.push([...cls]); return 230; },
        get offsetHeight() { sized.push([...cls]); return 90; },
      };
      return pop;
    },
  };
  const win = {
    matchMedia: (q) => ({ matches: /\(\s*hover\s*:\s*none\s*\)/.test(q) }),
    addEventListener: listen("window"), innerWidth: 1024, innerHeight: 768, scrollY: 0,
  };
  new Function("window", "document", "setTimeout", "clearTimeout", `${fnSrc("tipPop", NAV)}\ntipPop();`)(
    win, doc, () => 0, () => {});
  assert.equal((on["document click"] || []).length, 1, "tipPop no longer listens for taps");
  const tap = (el) => {
    under = el;
    sized.length = 0;
    (on["document pointerdown"] || []).forEach((f) => f({ clientX: 900, clientY: 40 }));
    (on["document click"] || []).forEach((f) => f({ target: el }));
    assert.ok(pop && !pop.hidden, "the tap showed no popover");
    return { text: pop.textContent, classes: pop.classes(), sized: sized.slice() };
  };
  return { node, tap };
}

// The clock box as index.html writes it (its own attributes), with the title
// updateClocks paints, a line inside it, and a caveat note of the kind
// Ignition writes: two parts and a blank line between them, no opt-in.
let TAPS = null;
function taps() {
  if (TAPS) return TAPS;
  const { node, tap } = tipPopStub();
  const tag = INDEX.match(/<div\b[^>]*\bid="microclock"[^>]*>/);
  assert.ok(tag, "no #microclock in index.html");
  const attrs = {};
  for (const m of tag[0].slice(4).matchAll(/([\w:-]+)(?:="([^"]*)")?/g)) attrs[m[1]] = m[2] === undefined ? "" : m[2];
  attrs.title = paintAt("2026-12-15T06:18:00Z", "2026-12-15T06:23:00Z").title;
  const box = node(attrs);
  const line = node({ class: "mc-major", id: "clk-tyo-time" }, box);
  const NOTE = "Coiled 12 of the last 20 bars.\n\nA design case: it was never scored.";
  const clock = tap(line), note = tap(node({ title: NOTE })), again = tap(line);
  return (TAPS = { title: attrs.title, NOTE, clock, note, again });
}

test("a tap on the clocks shows one city per line, and only the clocks (nav.js tipPop)", () => {
  const { title, NOTE, clock, note, again } = taps();
  assert.equal(clock.text, title, "the popover must carry the clock title as written, line breaks and all");
  assert.equal(clock.classes.length, 1,
    `a tap on the clocks must mark the popover to keep line breaks (index.html's data-tip-lines): ${JSON.stringify(clock.classes)}`);
  const keep = clock.classes[0];
  assert.ok(clock.sized.length && clock.sized.every((c) => c.includes(keep)),
    "the class must be on before tipPop measures the popover, or it is placed for the wrong height");
  assert.equal(note.text, NOTE, "the popover must carry a title as written");
  assert.deepEqual(note.classes, [], "a title without data-tip-lines wraps as one paragraph");
  assert.ok(note.sized.length && note.sized.every((c) => !c.includes(keep)), "...and is measured as one");
  assert.deepEqual(again.classes, [keep], "the clocks keep their line breaks after another title was shown");
});

test("the stylesheet keeps line breaks in the popover for the clocks alone", () => {
  const keep = taps().clock.classes[0];
  assert.ok(keep, "tipPop marks no popover for the clocks");
  const KEEP = new RegExp(`\\.${keep}(?![\\w-])`);
  const kept = [], wrong = [];
  for (const r of RULES) {
    const ws = decls(r.body).filter(([p]) => p === "white-space" || p === "white-space-collapse");
    if (!ws.length) continue;
    for (const p of splitTop(r.sel, COMMA).flatMap(selectorPaths)) {
      const subject = p[p.length - 1];
      if (!/#tip-pop(?![\w-])/.test(subject) || PSEUDO_ELEMENT.test(subject)) continue;
      const okay = KEEP.test(subject) && ws.every(([prop, v]) => prop === "white-space" && /^(?:pre-line|pre-wrap)$/.test(v));
      (okay ? kept : wrong).push(`${r.sel} { ${ws.map(([prop, v]) => `${prop}: ${v}`).join("; ")} }`);
    }
  }
  assert.deepEqual(wrong, [],
    `only #tip-pop.${keep} may set white-space on the popover (a kept break made Ignition's caveat note run off a short screen): ${wrong.join(" | ")}`);
  assert.equal(kept.length, 1, `want one "#tip-pop.${keep} { white-space: pre-line }" rule, found ${kept.length}`);
});

(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("PASS  " + n); }
    catch (e) { console.error("FAIL  " + n + "\n      " + e.message); process.exitCode = 1; }
  }
  console.log(process.exitCode ? "\nSOME header_clocks TESTS FAILED" : `\nALL ${passed} header_clocks tests passed`);
})();
