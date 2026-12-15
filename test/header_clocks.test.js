/* The deck header's city clocks: Melbourne, New York, London.
 *
 * UI100 #3 (2026-10-20) cut the header to Melbourne + New York. The owner asked
 * for London back on 2026-12-15 ("I want the LONDON time up in the corner
 * alongside the new york and melbourne time"), and it came back as a third
 * LINE under New York. Pinned here, off the SHIPPED files:
 *
 *   - the real updateClocks (sliced out of app.js, run on a stub DOM and a
 *     frozen clock) paints "CITY HH:MM" for the three cities, each on its own
 *     zone's clock: a southern summer, a northern summer, and the March week
 *     when New York has sprung forward and London has not (4 hours apart, not
 *     5), which no fixed offset survives
 *   - the tooltip names all three, weekday and date, in the same order
 *   - index.html carries exactly those three spans, in that order
 *   - each city keeps its OWN colour (owner, 2026-07-22), London teal as it was
 *     before UI100
 *   - the group stays ONE grid column: a second column widens the header's
 *     right group by ~117px, and the 960px clock breakpoint and the one-row
 *     header from 1700px were measured for one column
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

const IDS = ["clk-mel-time", "clk-ny-time", "clk-ldn-time"];

// The formatters, the CLOCKS table, _fmtClock and updateClocks, exactly as
// shipped: everything from `const _clockFmt` up to `function tickClocks()`.
function paintAt(iso) {
  const start = APP.indexOf("const _clockFmt");
  const end = APP.indexOf("function tickClocks()");
  assert.ok(start > 0 && end > start, "the clock block moved: re-point this test");
  const T = Date.parse(iso);
  assert.ok(Number.isFinite(T), `bad instant ${iso}`);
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
    APP.slice(start, end) + "\nreturn { updateClocks, CLOCKS };")(doc, FrozenDate, 0);
  api.updateClocks();
  return {
    CLOCKS: api.CLOCKS,
    lines: IDS.map((id) => (els[id] || {}).textContent),
    title: (els.microclock || {}).title || "",
  };
}

test("three city clocks, in order: Melbourne, New York, London", () => {
  const { CLOCKS } = paintAt("2026-12-15T06:18:00Z");
  assert.deepEqual(CLOCKS.map((c) => c.id), ["mel", "ny", "ldn"]);
  const zones = CLOCKS.map((c) => c.fmt.resolvedOptions().timeZone);
  assert.deepEqual(zones, ["Australia/Melbourne", "America/New_York", "Europe/London"]);
});

test("southern summer: AEDT / EST / GMT", () => {
  const { lines, title } = paintAt("2026-12-15T06:18:00Z");
  assert.deepEqual(lines, ["MELBOURNE 17:18", "NEW YORK 01:18", "LONDON 06:18"]);
  assert.equal(title,
    "Melbourne Tue 17:18 · 15 Dec 2026\n" +
    "New York Tue 01:18 · 15 Dec 2026\n" +
    "London Tue 06:18 · 15 Dec 2026");
});

test("northern summer: AEST / EDT / BST", () => {
  const { lines, title } = paintAt("2026-07-01T12:30:00Z");
  assert.deepEqual(lines, ["MELBOURNE 22:30", "NEW YORK 08:30", "LONDON 13:30"]);
  assert.ok(title.includes("\nLondon Wed 13:30 · 01 Jul 2026"), `tooltip lost London: ${JSON.stringify(title)}`);
});

test("the March gap: New York on EDT, London still on GMT, 4 hours apart", () => {
  // US clocks went forward Sun 8 Mar 2026, UK clocks go forward Sun 29 Mar.
  const { lines } = paintAt("2026-03-16T12:00:00Z");
  assert.deepEqual(lines, ["MELBOURNE 23:00", "NEW YORK 08:00", "LONDON 12:00"]);
});

test("index.html carries the three clock spans, in order, and nothing else", () => {
  const m = INDEX.match(/<div class="microclock" id="microclock"[^>]*>([\s\S]*?)<\/div>/);
  assert.ok(m, "the #microclock box is gone from index.html");
  const spans = [...m[1].matchAll(/<span class="([^"]+)" id="([^"]+)"/g)].map((x) => [x[1], x[2]]);
  assert.deepEqual(spans, IDS.map((id) => ["mc-major", id]));
  assert.equal((m[1].match(/<span/g) || []).length, 3, "an extra span crept into the clock box");
});

test("each city keeps its own colour, London teal", () => {
  const colour = (id) => {
    const m = CSS.match(new RegExp(`#${id}\\s*\\{\\s*color:\\s*([^;}]+);?\\s*\\}`));
    assert.ok(m, `#${id} has no colour rule`);
    return m[1].trim();
  };
  const colours = IDS.map(colour);
  assert.equal(new Set(colours).size, 3, `two cities share a colour: ${colours.join(", ")}`);
  assert.equal(colours[2], "var(--teal)");
});

test("the clock group stays one column (London is a line, not a column)", () => {
  const m = CSS.match(/\.microclock\s*\{([^}]*)\}/);
  assert.ok(m, "no .microclock rule");
  assert.match(m[1], /display:\s*grid/);
  assert.match(m[1], /grid-template-columns:\s*auto\s*;/,
    "a second column widens the right group ~117px: re-measure the 960px and 1700px header breakpoints first");
  assert.ok(!/\.microclock[^{]*\{[^}]*grid-template-columns:\s*auto\s+auto/.test(CSS),
    "a media query turned the clocks back into a grid of columns");
});

(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("PASS  " + n); }
    catch (e) { console.error("FAIL  " + n + "\n      " + e.message); process.exitCode = 1; }
  }
  console.log(process.exitCode ? "\nSOME header_clocks TESTS FAILED" : `\nALL ${passed} header_clocks tests passed`);
})();
