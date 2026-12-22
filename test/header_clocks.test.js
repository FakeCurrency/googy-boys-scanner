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
 *   - index.html's clock box holds exactly those four spans, in that order,
 *     and no other element
 *   - each city keeps its OWN colour (owner, 2026-07-22): one colour rule per
 *     city, naming that city alone, Tokyo orange and London teal (their
 *     colours before UI100), and no rule colours the lines as a group
 *   - the group stays ONE column. Every .mc-major is min-width 15.5ch
 *     (130.2px), so a second column widens the header's right group by
 *     ~131px (measured, 2026-12-15 review), and the 960px clock breakpoint
 *     and the one-row header from 1700px were measured for one column. The
 *     stylesheets index.html links are read, @media rules and :is() /
 *     :where() lists included, for every rule that names the box
 *     (.microclock, #microclock) or a line (.mc-major, #clk-<city>-time, a
 *     span or * under the box), and for the ways of making columns two
 *     reviews found: a column template of more than one track, grid areas
 *     side by side, the grid / grid-template shorthands, a column auto-flow,
 *     multi-column layout, a display other than grid / inline-grid / none on
 *     the box, a var() in any of those (it could hold anything), and grid
 *     placement, order or display:none on a line. A placement of any kind is
 *     refused, even one that keeps the order (grid-row 1 to 4, named areas):
 *     the order is the markup's, and moving it should come with a change
 *     here. That reading is a quick first check, not a proof: a rule that
 *     reaches the box another way (".deck-top-right > div") gets past it. The
 *     e2e smoke test draws the page at the start of every width band the
 *     stylesheets' breakpoints make from 960px up and measures the box, which
 *     catches those
 *   - a tap on the clocks on a touch screen shows one city per line: the
 *     real nav.js tipPop, run on a stub DOM, puts a class on #tip-pop for an
 *     element with data-tip-lines before it measures the popover, takes it
 *     off for any other title, writes each title as it is, and measures from
 *     the screen's corner (left and top 0), so where the last popover sat
 *     cannot narrow it. data-tip-lines is on two elements and nowhere else
 *     in any page or script: index.html's clock box, once, and every <tr>
 *     ignition.js coiledRowHTML writes for a coil row, beside its coilTip
 *     title (one field per line; owner, 2026-12-15: "Coil rows too";
 *     ignition.test.js checks the rows as drawn, with and without the chart
 *     column, and keeps that tooltip short). No stylesheet keeps line breaks
 *     in the popover but for that class. Kept everywhere (2026-12-15), they
 *     made Ignition's caveat note ~200px taller, off a short touch screen
 *
 *   - a screen too narrow for the box builds no formatter at all (a phone paid
 *     ~19 ms a page for clocks it never shows, 22 Dec 2026), at the width the
 *     stylesheet hides the box, and the box is painted the moment it appears
 *
 * The once-a-minute tick and the hidden-tab guard are pinned in leaks.test.js.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
// The clock code: one file for every page since 2026-12-16 (it was a block
// of app.js while only the deck had clocks).
const APP = read("public/js/clocks.js");
const NAV = read("public/js/nav.js");
const INDEX = read("public/index.html");
const IGN = read("public/js/ignition.js");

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
  const api = new Function("document", "Date", "window",
    APP.slice(start, end) + "\nreturn { updateClocks, CLOCKS };")(doc, FrozenDate, { VivekRefreshAt: refreshAt });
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

// The whole file on a stub page of a given width. `built` counts the formatters
// made; widen() / narrow() turn the screen the way a tablet does.
function pageAt(narrow) {
  const els = {}, timers = [], on = [];
  let built = 0, asked = "";
  const mq = { matches: narrow, addEventListener: (ev, fn) => { assert.equal(ev, "change"); on.push(fn); } };
  const doc = { hidden: false, addEventListener() {},
    getElementById: (id) => (els[id] = els[id] || { id, textContent: "", title: "" }) };
  const CountedIntl = { DateTimeFormat: function (...a) { built++; return new Intl.DateTimeFormat(...a); } };
  new Function("document", "window", "matchMedia", "Intl", "setTimeout", APP)(
    doc, {}, (q) => { asked = q; return mq; }, CountedIntl, (fn) => { timers.push(fn); });
  const turn = (to) => { mq.matches = to; on.forEach((fn) => fn({ matches: to })); };
  return { els, timers, asked: () => asked, built: () => built, listeners: on.length,
           widen: () => turn(false), narrow: () => turn(true) };
}

test("a phone builds no clock formatter, tick after tick; the box is painted the moment the window widens", () => {
  const p = pageAt(true);
  assert.equal(p.built(), 0, "the formatters were built for clocks the page hides");
  assert.deepEqual(Object.keys(p.els), [], "the hidden box was painted");
  p.timers.pop()();                                   // the next minute, still narrow
  assert.equal(p.built(), 0);
  p.widen();
  assert.equal(p.built(), 8, "a time and a date formatter for each of the four cities");
  for (const id of IDS) assert.match(p.els[id].textContent, /^[A-Z ]+ \d\d:\d\d$/, `${id} stayed blank after the turn`);
  assert.match(p.els.microclock.title, /^Melbourne /);
  p.timers.pop()(); p.narrow(); p.widen();
  assert.equal(p.built(), 8, "built once, kept for every later paint");
});

test("a wide page paints at once, and an old Safari with no change event still gets its minute tick", () => {
  const p = pageAt(false);
  assert.equal(p.built(), 8);
  assert.match(p.els["clk-mel-time"].textContent, /^MELBOURNE \d\d:\d\d$/, "painted before the first frame");
  const timers = [];
  let narrow = true, painted = 0;
  new Function("document", "window", "matchMedia", "setTimeout", APP)(
    { hidden: false, addEventListener() {}, getElementById: () => { painted++; return {}; } }, {},
    () => ({ get matches() { return narrow; } }), (fn) => { timers.push(fn); });
  assert.equal(painted, 0);
  narrow = false; timers.pop()();
  assert.ok(painted > 0, "the next tick paints it");
});

test("the script stands down at exactly the width styles.css hides the clock box", () => {
  const asked = pageAt(true).asked();
  const css = read("public/css/styles.css").replace(/\/\*[\s\S]*?\*\//g, "");
  const hides = [...css.matchAll(/@media (\([^{]+\)) \{\s*\.microclock \{ display: none; \}/g)].map((m) => m[1].trim());
  assert.deepEqual(hides, [asked], "one of the two moved: a hidden box would be painted, or a visible one left blank");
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

test("index.html's clock box holds the four clock spans, in order, and nothing else", () => {
  const m = INDEX.replace(/<!--[\s\S]*?-->/g, "").match(/<div class="microclock" id="microclock"[^>]*>([\s\S]*?)<\/div>/);
  assert.ok(m, "the #microclock box is gone from index.html");
  const spans = [...m[1].matchAll(/<span class="([^"]+)" id="([^"]+)"/g)].map((x) => [x[1], x[2]]);
  assert.deepEqual(spans, IDS.map((id) => ["mc-major", id]));
  const tags = [...m[1].matchAll(/<([a-z][\w-]*)/gi)].map((x) => x[1].toLowerCase());
  assert.deepEqual(tags, ["span", "span", "span", "span"], `another element crept into the clock box: <${tags.join("> <")}>`);
});

// ---- reading the stylesheets ------------------------------------------------
// Every innermost "selectors { declarations }" block (comments stripped), the
// ones inside @media blocks included.
const stripCss = (css) => css.replace(/\/\*[\s\S]*?\*\//g, "");
const parseRules = (css) => [...stripCss(css).matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ sel: m[1].trim(), body: m[2] }));
// The stylesheets index.html links, in its order: they draw the clocks.
const DECK_CSS = [...INDEX.replace(/<!--[\s\S]*?-->/g, "").matchAll(/<link\b[^>]*>/g)]
  .filter((m) => /\brel="stylesheet"/.test(m[0]))
  .map((m) => (m[0].match(/\bhref="([^"?#]+)/) || [])[1])
  .filter(Boolean);
const RULES = DECK_CSS.flatMap((f) => parseRules(read(`public/${f}`)));
// Every stylesheet in public/css: tipPop runs on every page that loads
// nav.js, whichever stylesheets that page links.
const ALL_CSS = fs.readdirSync(path.join(ROOT, "public/css")).filter((f) => f.endsWith(".css")).sort()
  .map((f) => ({ file: `public/css/${f}`, rules: parseRules(read(`public/css/${f}`)) }));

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
  if (prop === "grid-auto-flow" && /\bcolumn\b|var\(/.test(val)) return `grid-auto-flow: ${val}`;
  if (["columns", "column-count", "column-width"].includes(prop) && !/^(?:auto|1)(?: (?:auto|1))?$/.test(val))
    return `multi-column ${prop}: ${val}`;
  return null;
}

// Why a declaration on a clock LINE would move it out of its row in session
// order, or drop it (null = it would not).
function lineMoves(prop, val) {
  if (/^grid-(?:column|row)(?:-start|-end)?$|^grid-area$/.test(prop) && val !== "auto")
    return `${prop}: ${val} (a line placed by hand: the order is the markup's)`;
  if (prop === "order" && val !== "0") return `order: ${val} (a line moved out of the markup's order)`;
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

// The colour each rule paints the clock lines in, by city, and the rules
// that colour several lines at once. A rule counts once, whatever it sets:
// -webkit-text-fill-color is painted over color, and the last of each wins.
function colourRules(rules) {
  const byCity = Object.fromEntries(IDS.map((id) => [id, []]));
  const shared = [];
  for (const r of rules) {
    const colour = decls(r.body).filter(([p]) => p === "color" || p === "-webkit-text-fill-color");
    if (!colour.length) continue;
    const lines = landings(r.sel).filter((l) => l.kind === "line");
    if (!lines.length) continue;
    const cities = new Set(lines.map((l) => CITY(l.subject)));
    if (cities.size !== 1 || cities.has(null)) { shared.push(r.sel); continue; }
    const fill = colour.filter(([p]) => p === "-webkit-text-fill-color").pop();
    byCity[[...cities][0]].push((fill || colour[colour.length - 1])[1]);
  }
  return { byCity, shared };
}

test("each city keeps its own colour: one rule per city, Tokyo orange, London teal", () => {
  const { byCity, shared } = colourRules(RULES);
  assert.deepEqual(shared, [], `a rule colours several clock lines at once, over the cities' own colours: ${shared.join(" | ")}`);
  for (const id of IDS) assert.equal(byCity[id].length, 1, `#${id} needs exactly one colour rule: ${byCity[id].join(", ") || "none"}`);
  const colours = IDS.map((id) => byCity[id][0]);
  assert.equal(new Set(colours).size, 4, `two cities share a colour: ${colours.join(", ")}`);
  assert.equal(colours[1], "var(--orange)");
  assert.equal(colours[2], "var(--teal)");
});

test("the colour reading counts rules, not declarations, and catches a shared rule", () => {
  const one = colourRules(parseRules(
    "#clk-mel-time { color: #fff; -webkit-text-fill-color: var(--gold); } #clk-tyo-time { color: #111; color: var(--orange); }"));
  assert.deepEqual(one.byCity["clk-mel-time"], ["var(--gold)"], "one rule setting color and its fill is one colour, the fill's");
  assert.deepEqual(one.byCity["clk-tyo-time"], ["var(--orange)"], "the last color in a rule is the one painted");
  for (const css of [".mc-major { color: var(--text); }", ".microclock span { color: red; }",
    ".microclock > * { -webkit-text-fill-color: red; }", ":is(#clk-mel-time, #clk-ny-time) { color: red; }"]) {
    assert.equal(colourRules(parseRules(css)).shared.length, 1, `missed a shared colour: ${css}`);
  }
  const two = colourRules(parseRules("#clk-ny-time { color: red; } @media (min-width: 1700px) { #clk-ny-time { color: blue; } }"));
  assert.equal(two.byCity["clk-ny-time"].length, 2, "a second rule for one city is two colours");
});

test("the clock group stays one column (each city is a line, not a column)", () => {
  assert.ok(DECK_CSS.includes("css/styles.css"), `index.html's stylesheets were not found: ${JSON.stringify(DECK_CSS)}`);
  const base = RULES.find((r) => r.sel === ".microclock");
  assert.ok(base, "no .microclock rule");
  const d = Object.fromEntries(decls(base.body));
  assert.ok(["grid", "inline-grid"].includes(d.display), `the box must be a grid (got display: ${d.display})`);
  assert.ok(d["grid-template-columns"] && oneTrack(d["grid-template-columns"]),
    `a second column widens the right group ~131px: re-measure the 960px and 1700px header breakpoints first (got ${d["grid-template-columns"]})`);
  // the box is read through :is() too (the NUMERIC PRECISION list names it)
  assert.ok(RULES.some((r) => r.sel.startsWith(":root :is(") && landings(r.sel).some((l) => l.kind === "box")),
    "the :is() reading lost the NUMERIC PRECISION rule's .microclock");
  const problems = columnProblems(RULES);
  assert.deepEqual(problems, [], `a rule could turn the clocks into columns or move a line: ${problems.join(" | ")}`);
});

test("the one-column reading catches what two reviews found, and only that", () => {
  // run on rules written the ways the 2026-12-15 reviews found slipping past
  // earlier versions of this check, plus the obvious ones
  const caught = [
    ".microclock { display: grid; grid-auto-flow: column; }",
    ".microclock { grid-auto-flow: var(--clock-flow); }",
    ".microclock { display: var(--clock-display); }",
    ".microclock { columns: var(--clock-cols); }",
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
    // refused on purpose: a placement that keeps the order is still a move
    "#clk-mel-time { grid-area: mel; }",
    "#clk-tyo-time { grid-row: 2; }",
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
// classes and place each time tipPop read its size.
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
        size() { sized.push({ classes: [...cls], left: this.style.left }); },
        get offsetWidth() { this.size(); return 230; },
        get offsetHeight() { this.size(); return 90; },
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
    return { text: pop.textContent, classes: pop.classes(), sized: sized.slice(), placed: { ...pop.style } };
  };
  return { node, tap };
}

// The opening tag that starts at src[at] ("<tr ...>"), with the ${...} of a
// template literal skipped whole, so a ">" inside one does not end it.
function tagAt(src, at) {
  for (let i = at, depth = 0; i < src.length; i++) {
    if (src.startsWith("${", i)) { depth++; i++; } else if (depth && src[i] === "{") depth++;
    else if (depth && src[i] === "}") depth--;
    else if (!depth && src[i] === ">") return src.slice(at, i + 1);
  }
  return src.slice(at);
}
// The same text with each ${...} blanked to spaces (same length, so an index
// still lines up): what is left is the tag's own text, written on every row.
function blankInterps(src) {
  let out = "", depth = 0;
  for (let i = 0; i < src.length; i++) {
    if (src.startsWith("${", i)) { depth++; out += "  "; i++; continue; }
    if (depth && src[i] === "{") depth++;
    else if (depth && src[i] === "}") { depth--; out += " "; continue; }
    out += depth ? " " : src[i];
  }
  return out;
}
// Every "<tr" a function's source writes, as [index, opening tag].
function trTags(src) {
  return [...src.matchAll(/<tr\b/g)].map((m) => [m.index, tagAt(src, m.index)]);
}
// An opening tag's attributes: { name: value }, "" for a bare one.
function attrsOf(tag) {
  const attrs = {};
  for (const m of tag.replace(/^<\w+/, "").matchAll(/([\w:-]+)(?:="([^"]*)")?/g)) attrs[m[1]] = m[2] === undefined ? "" : m[2];
  return attrs;
}

// The clock box as index.html writes it (its own attributes), with the title
// updateClocks paints, a line inside it, a caveat note of the kind Ignition
// writes (two parts and a blank line between them, no opt-in), and the coil
// row as each <tr> in ignition.js coiledRowHTML writes it (its own text, each
// ${...} blanked) with a title of the kind coilTip writes, one field per line.
let TAPS = null;
function taps() {
  if (TAPS) return TAPS;
  const { node, tap } = tipPopStub();
  const tag = INDEX.match(/<div\b[^>]*\bid="microclock"[^>]*>/);
  assert.ok(tag, "no #microclock in index.html");
  const attrs = attrsOf(tag[0]);
  attrs.title = paintAt("2026-12-15T06:18:00Z", "2026-12-15T06:23:00Z").title;
  const box = node(attrs);
  const line = node({ class: "mc-major", id: "clk-tyo-time" }, box);
  const NOTE = "Coiled 12 of the last 20 bars.\n\nA design case: it was never scored.";
  const ROW_TRS = trTags(fnSrc("coiledRowHTML", IGN));
  assert.ok(ROW_TRS.length, "ignition.js coiledRowHTML writes no <tr>");
  const ROW_TIP = "KPG · Kelly Partners Group Holdings Limited\nSMA spread 6.75% (the 9/26/43/200 SMAs, highest over lowest)\nBars from Yahoo";
  const clock = tap(line), note = tap(node({ title: NOTE })), again = tap(line);
  const rows = ROW_TRS.map(([, tag]) => {
    const rowAttrs = Object.assign(attrsOf(blankInterps(tag)), { title: ROW_TIP });
    return { tag, row: tap(node(rowAttrs)), cell: tap(node({ class: "c-px" }, node(Object.assign({}, rowAttrs)))) };
  });
  // the class tipPop sets for the clocks and not for the note
  const keep = clock.classes.filter((c) => !note.classes.includes(c));
  return (TAPS = { title: attrs.title, NOTE, ROW_TIP, clock, note, again, rows, keep });
}

test("a tap on the clocks shows one city per line, and on a title with no opt-in one paragraph (nav.js tipPop)", () => {
  const { title, NOTE, ROW_TIP, clock, note, again, rows, keep: opt } = taps();
  assert.equal(clock.text, title, "the popover must carry the clock title as written, line breaks and all");
  assert.equal(opt.length, 1,
    `a tap on the clocks must mark the popover to keep line breaks (index.html's data-tip-lines), and a tap on another title must not: ${JSON.stringify(clock.classes)} then ${JSON.stringify(note.classes)}`);
  const keep = opt[0];
  assert.ok(clock.sized.length && clock.sized.every((s) => s.classes.includes(keep)),
    "the class must be on before tipPop measures the popover, or it is placed for the wrong height");
  assert.equal(note.text, NOTE, "the popover must carry a title as written");
  assert.ok(!note.classes.includes(keep), "a title without data-tip-lines wraps as one paragraph");
  assert.ok(note.sized.length && note.sized.every((s) => !s.classes.includes(keep)), "...and is measured as one");
  assert.ok(again.classes.includes(keep), "the clocks keep their line breaks after another title was shown");
  // Ignition's coil row, by the attributes each of its <tr> carries (with
  // or without the chart column): one field per line
  for (const { tag, row, cell } of rows) {
    for (const [name, t] of [["a tap on a coil row", row], ["a tap on a cell of a coil row", cell]]) {
      assert.equal(t.text, ROW_TIP, `${name} must show the row's title as written`);
      assert.ok(t.classes.includes(keep) && t.sized.length && t.sized.every((s) => s.classes.includes(keep)),
        `${name} must keep its line breaks, measured that way (data-tip-lines on ignition.js coiledRowHTML's ${tag}): ${JSON.stringify(t.classes)}`);
    }
  }
});

test("tipPop measures the popover from the screen's corner, wherever the last one sat", () => {
  // A fixed box with no width shrinks to the room right of its left edge:
  // measured at the last tap's place, it read narrow and tall, and was
  // placed for that size, off its margin or on the wrong side (2026-12-15).
  const { clock, note, again } = taps();
  for (const [name, t] of [["the first tap", clock], ["a tap after the clocks", note], ["a tap after the note", again]]) {
    assert.ok(t.sized.length && t.sized.every((s) => /^0(?:px)?$/.test(String(s.left))),
      `${name}: tipPop must measure the popover at left 0 (it read it at left ${t.sized.map((s) => s.left).join(", ")})`);
    assert.ok(/^\d+px$/.test(t.placed.left) && /^\d+px$/.test(t.placed.top), `${name}: then it places it (${t.placed.left}, ${t.placed.top})`);
  }
});

// The site's own pages and scripts. public/vendor is third-party code,
// public/data the scan output.
function files(dir, ext) {
  return fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true }).flatMap((e) => {
    const rel = `${dir}/${e.name}`;
    if (e.isDirectory()) return dir === "public" ? [] : files(rel, ext);
    return e.name.endsWith(ext) ? [rel] : [];
  });
}
// The opt-in by any of its names: the attribute, the class, its dataset key.
const OPT_IN = /(?:data-)?tip-?lines/gi;

test("every page with the site header carries the same four clocks and loads clocks.js after it", () => {
  // Owner, 2026-12-16: "i want the 4 different clocks to be there regardless
  // of which page I'm clicking". The box is in each page's own markup (so
  // nothing moves when the script runs) and js/clocks.js follows the header,
  // not deferred, so the times are painted before the first frame.
  const strip = (s) => s.replace(/<!--[\s\S]*?-->/g, "");
  const boxOf = (s) => (s.match(/<div class="microclock" id="microclock"[^>]*>[\s\S]*?<\/div>/) || [""])[0].replace(/\s+/g, " ");
  const want = boxOf(strip(INDEX));
  assert.ok(want, "index.html has no clock box");
  let n = 0;
  for (const f of files("public", ".html")) {
    const src = strip(read(f));
    if (!/<header class="topbar deck-top">/.test(src)) continue;
    n++;
    const hdr = src.slice(src.indexOf('<header class="topbar deck-top">'), src.indexOf("</header>"));
    assert.equal(boxOf(hdr), want, `${f}: the header's clock box is missing or differs from index.html's`);
    assert.ok(/<div class="deck-top-right">[\s\S]*id="microclock"/.test(hdr), `${f}: the clocks belong in .deck-top-right`);
    const after = src.slice(src.indexOf("</header>"));
    const tag = /<script src="js\/clocks\.js\?v=\d+"><\/script>/.exec(after);
    assert.ok(tag && tag.index < 40, `${f}: js/clocks.js must load straight after the header, not deferred`);
    assert.equal(src.split("js/clocks.js").length - 1, 1, `${f}: js/clocks.js is loaded more than once`);
  }
  assert.ok(n >= 12, `only ${n} pages with the site header were found`);
  assert.ok(!/updateClocks|const CLOCKS\b/.test(read("public/js/app.js")), "app.js has a clock painter of its own again");
});

test("data-tip-lines is on the clock box and the coil row alone, in every page and script", () => {
  // Line breaks are kept only where an element opts in. Two do: the clocks,
  // one city per line, and Ignition's coil row, one field per line (owner,
  // 2026-12-15: "Coil rows too"). Kept on every title, they ran Ignition's
  // caveat note off a short screen.
  const pages = files("public", ".html"), scripts = [...files("public/js", ".js"), ...files("public", ".js")];
  assert.ok(pages.includes("public/index.html") && scripts.includes("public/js/nav.js") &&
    scripts.includes("public/js/ignition.js") && scripts.includes("public/sw.js"), "the site's files were not found");
  const stray = [];
  const near = (f, src, i) => `${f}: ...${src.slice(Math.max(0, i - 40), i + 20).replace(/\s+/g, " ")}...`;
  let box = 0, row = 0;
  const boxed = [];
  for (const f of pages) {
    const src = read(f).replace(/<!--[\s\S]*?-->/g, "");
    const tag = /<div\b[^>]*\bid="microclock"[^>]*>/.exec(src);
    if (tag) boxed.push(f);
    for (const m of src.matchAll(OPT_IN)) {
      const onBox = tag && m.index > tag.index && m.index < tag.index + tag[0].length && m[0] === "data-tip-lines";
      if (onBox) box++; else stray.push(near(f, src, m.index));
    }
  }
  assert.ok(boxed.includes("public/index.html"), "index.html lost its #microclock");
  assert.equal(box, boxed.length, "every page's #microclock must carry data-tip-lines once (one city per line on a tap)");
  // scripts, comment lines dropped: tipPop may name it, to read it, and
  // coiledRowHTML as an attribute of each <tr> it writes (the element whose
  // title is coilTip's), in the tag's own text, never inside a ${...}
  const code = (src) => src.replace(/^\s*\/\*[\s\S]*?\*\//gm, "").replace(/^\s*\/\/.*$/gm, "");
  const TIP = fnSrc("tipPop", NAV), ROW = fnSrc("coiledRowHTML", IGN);
  for (const f of scripts) {
    const src = code(f === "public/js/nav.js" ? NAV.replace(TIP, "") : f === "public/js/ignition.js" ? IGN.replace(ROW, "") : read(f));
    for (const m of src.matchAll(OPT_IN)) stray.push(near(f, src, m.index));
  }
  const rowSrc = code(ROW), trs = trTags(rowSrc);
  const optedIn = new Set();
  for (const m of rowSrc.matchAll(OPT_IN)) {
    const hit = trs.find(([at, tag]) => m.index > at && m.index < at + tag.length);
    const own = hit ? blankInterps(hit[1]) : "", i = hit ? m.index - hit[0] : -1;
    const onRow = !!hit && m[0] === "data-tip-lines" && own.startsWith("data-tip-lines", i) &&
      /\s/.test(own[i - 1]) && /[\s>=/]/.test(own[i + m[0].length]) && /\btitle="\$\{[^"]*\bcoilTip\(/.test(hit[1]) &&
      !optedIn.has(hit[0]);
    if (onRow) optedIn.add(hit[0]); else stray.push(near("public/js/ignition.js coiledRowHTML", rowSrc, m.index));
  }
  row = optedIn.size;
  assert.ok(trs.length >= 1 && row === trs.length,
    `ignition.js coiledRowHTML must write data-tip-lines on every <tr> it writes, beside its coilTip title (one field per line on a tap, with or without the chart column): ${trs.filter(([at]) => !optedIn.has(at)).map(([, t]) => t).join(" | ") || "no <tr>"}`);
  assert.deepEqual(stray, [],
    `only the clock box and the coil row may opt in to kept line breaks (only whole comment lines are skipped: a comment naming the opt-in goes on a line of its own): ${stray.join(" | ")}`);
  const uses = [...code(TIP).matchAll(/[\w.]+\(\s*"(?:data-)?tip-?lines"/gi)].map((m) => m[0].replace(/^\w+\./, ""));
  assert.deepEqual(uses, ['classList.toggle("tip-lines"', 'hasAttribute("data-tip-lines"'],
    `tipPop must only read data-tip-lines and toggle its class: ${JSON.stringify(uses)}`);
  assert.equal([...code(TIP).matchAll(OPT_IN)].length, 2, "tipPop names the opt-in somewhere else too");
});

// The rules that set white-space on the popover: "kept" keeps its line breaks
// for the opted-in class alone, as it should; "wrong" is any other (a bare
// #tip-pop may say normal, nothing else).
const POP = /#tip-pop(?![\w-])|\[\s*id\s*[~|^$*]?=\s*["']?tip-pop/i;
function popoverWhiteSpace(rules, keep) {
  const KEEP = new RegExp(`\\.${keep}(?![\\w-])`);
  const kept = [], wrong = [];
  for (const r of rules) {
    const ws = decls(r.body).filter(([p]) => p === "white-space" || p === "white-space-collapse");
    if (!ws.length) continue;
    for (const p of splitTop(r.sel, COMMA).flatMap(selectorPaths)) {
      const subject = p[p.length - 1];
      if (PSEUDO_ELEMENT.test(subject) || !(POP.test(subject) || KEEP.test(subject))) continue;
      const text = `${r.sel} { ${ws.map(([prop, v]) => `${prop}: ${v}`).join("; ")} }`;
      if (/^#tip-pop(?![\w-])/.test(subject) && KEEP.test(subject) &&
        ws.every(([prop, v]) => prop === "white-space" && /^(?:pre-line|pre-wrap)$/.test(v))) kept.push(text);
      else if (!KEEP.test(subject) && ws.every(([prop, v]) => (prop === "white-space" && v === "normal") ||
        (prop === "white-space-collapse" && v === "collapse"))) continue;
      else wrong.push(text);
    }
  }
  return { kept, wrong };
}

test("no stylesheet keeps line breaks in the popover but for the opted-in class", () => {
  const [keep] = taps().keep;
  assert.ok(keep, "tipPop marks no popover for the clocks");
  const kept = [], wrong = [];
  for (const { file, rules } of ALL_CSS) {
    const r = popoverWhiteSpace(rules, keep);
    kept.push(...r.kept.map((t) => `${file}: ${t}`));
    wrong.push(...r.wrong.map((t) => `${file}: ${t}`));
  }
  assert.deepEqual(wrong, [],
    `only #tip-pop.${keep} may keep line breaks in the popover (a kept break made Ignition's caveat note run off a short screen): ${wrong.join(" | ")}`);
  assert.equal(kept.length, 1, `want one "#tip-pop.${keep} { white-space: pre-line }" rule in public/css, found: ${kept.join(" | ") || "none"}`);
  assert.ok(kept[0].startsWith("public/css/styles.css: "), `the rule lives in styles.css, which every page links: ${kept[0]}`);
});

test("the popover reading catches a kept break anywhere else, and only that", () => {
  const caught = [
    "#tip-pop { white-space: pre-line; }",
    "#tip-pop { white-space: pre-wrap; }",
    "body #tip-pop { white-space: break-spaces; }",
    "#tip-pop { white-space-collapse: preserve-breaks; }",
    "#tip-pop { white-space: nowrap; }",
    "[id=\"tip-pop\"] { white-space: pre-line; }",
    ".tip-lines { white-space: pre-line; }",
    "div.tip-lines { white-space: pre-line; }",
    ":is(#tip-pop, .x) { white-space: pre-line; }",
    "@media (max-width: 680px) { #tip-pop { white-space: pre-line; } }",
    "#tip-pop.tip-lines { white-space: pre; }",
  ];
  for (const css of caught) assert.ok(popoverWhiteSpace(parseRules(css), "tip-lines").wrong.length, `missed: ${css}`);
  const fine = [
    "#tip-pop { white-space: normal; }",
    "#tip-pop { white-space-collapse: collapse; }",
    "#tip-pop[hidden] { display: none; }",
    "#tip-pop::before { white-space: pre; }",
    ".tip-pop-x { white-space: pre-line; }",
    ".al-tip { white-space: pre-line; }",
  ];
  for (const css of fine) assert.deepEqual(popoverWhiteSpace(parseRules(css), "tip-lines").wrong, [], `false alarm: ${css}`);
  assert.equal(popoverWhiteSpace(parseRules("#tip-pop.tip-lines { white-space: pre-line; }"), "tip-lines").kept.length, 1);
});

(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("PASS  " + n); }
    catch (e) { console.error("FAIL  " + n + "\n      " + e.message); process.exitCode = 1; }
  }
  console.log(process.exitCode ? "\nSOME header_clocks TESTS FAILED" : `\nALL ${passed} header_clocks tests passed`);
})();
