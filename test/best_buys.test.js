#!/usr/bin/env node
/* BEST BUYS: the watchlist page (public/best-buys.html, js/best-buys.js),
 * report-only.
 *
 * Runs the SHIPPED functions: the block between the "pure: constants" and
 * "pure: end" marks of best-buys.js is sliced out and run with the real
 * phasemap-shared.js helpers, never re-typed here. The data is the fixture
 * pair under test/e2e/fixtures/data/best_buys/ (cut from a real run of 26 Dec
 * 2026, a dozen rows a market, every date moved back 154 days so the set sits
 * before the screenshot gate's frozen clock), never public/data, which moves
 * with every scan.
 *
 * What is pinned, and why:
 *   1. Sectors are ordered by how many rows each holds (ties by name, "No
 *      sector listed" last), rows by ticker: the page ranks nothing.
 *   2. The toggle's counts follow what is hidden; with no list they are a
 *      dash, never 0.
 *   3. "Not this one" keeps the name, with its figures, on this device only,
 *      hides it from both lists, and survives a browser that refuses to save.
 *   4. A chart is drawn only off the same run as its row; the SVG is a fixed
 *      handful of elements whatever the bar count, every coordinate in range.
 *   5. Every rule number in a sentence comes from the file's `params`.
 *   6. The nav: a desktop pill after MOMENTUM, in the phone's MORE sheet, the
 *      bottom bar still five.
 *   7. The page never words itself as an edge, calls no API, and carries the
 *      standing evidence line.
 *
 * Run with: node test/best_buys.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const PUB = path.join(ROOT, "public");
const FIX = path.join(__dirname, "e2e", "fixtures", "data", "best_buys");
const SRC = fs.readFileSync(path.join(PUB, "js", "best-buys.js"), "utf8");
const CSS = fs.readFileSync(path.join(PUB, "css", "best-buys.css"), "utf8");
const HTML = fs.readFileSync(path.join(PUB, "best-buys.html"), "utf8");
const NAV = fs.readFileSync(path.join(PUB, "js", "nav.js"), "utf8");
const CHART = fs.readFileSync(path.join(PUB, "js", "chart.js"), "utf8");
const fixture = (name) => JSON.parse(fs.readFileSync(path.join(FIX, name), "utf8"));
const clone = (x) => JSON.parse(JSON.stringify(x));

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); console.log(`  ok  ${name}`); passed++; }
  catch (e) {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("best_buys.test.js"));
    console.error(`  FAIL  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  }
}

// ── the shipped helpers ─────────────────────────────────────────────────────
// PM from the shipped phasemap-shared.js (it only needs `window` to hang on).
const PM = (() => {
  const win = {};
  new Function("window", "VivekUtil", "document", "location", "fetch",
    fs.readFileSync(path.join(PUB, "js", "phasemap-shared.js"), "utf8"))(win, {}, {}, {}, () => {});
  return win.PM;
})();
const A = SRC.indexOf("// ── pure: constants"), B = SRC.indexOf("// ── pure: end");
assert.ok(A > 0 && B > A, "best-buys.js no longer has its pure block marks");
const NAMES = ["MARKETS", "SETUPS", "SETUP_LABEL", "NO_SECTOR", "CCY", "HIDDEN_KEY", "STALE_WEEKDAY_H", "CH",
  "KEPT_FIGURES", "num", "melbDay", "fmtNum", "fmtMoney", "dayLabel", "cleanName", "chartHref", "listUrl", "chartsUrl",
  "hiddenKey", "isHidden", "hiddenEntry", "withHidden", "withoutHidden", "readHidden", "writeHidden", "hiddenList",
  "rowsFor", "countsFor", "groupBySector", "setupSentence", "figures", "meaningItems", "weekdayHours", "staleOf",
  "coverage", "chartsState", "seriesFor", "chartSVG", "chartHTML", "legendHTML", "rowHTML", "listHTML", "hiddenHTML"];
const BB = new Function("PM",
  "const esc = PM.esc; const { fmtPrice, fmtMelb } = PM;\n" + SRC.slice(A, B) +
  `\nreturn { ${NAMES.join(", ")} };`)(PM);

const ASX = fixture("asx.json"), ASX_CH = fixture("asx_charts.json");
const NAS = fixture("nasdaq.json"), NAS_CH = fixture("nasdaq_charts.json");
// A storage that works, and one that refuses (private mode, a full disk).
const memStore = (seed) => {
  const m = new Map(Object.entries(seed || {}));
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); }, map: m };
};
const deadStore = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };

console.log("\n-- the fixtures --");
test("each market has both lists, several sectors, a row with no sector, and bars for every row", () => {
  for (const [d, c] of [[ASX, ASX_CH], [NAS, NAS_CH]]) {
    assert.equal(d.lens, "best_buys");
    assert.equal(c.generated_at, d.generated_at, "list and bars are one run");
    for (const setup of ["coiled", "retest"]) {
      const rows = d.results.filter((r) => r.setup === setup);
      assert.ok(rows.length >= 4, `${d.market} ${setup}: ${rows.length} rows`);
      assert.ok(new Set(rows.map((r) => r.sector_key)).size >= 3, `${d.market} ${setup}: several sectors`);
      assert.ok(rows.some((r) => r.sector_key === ""), `${d.market} ${setup}: one row with no sector`);
    }
    d.results.forEach((r) => assert.equal(c.rows[r.yf].end, r.last_bar, `${r.symbol} bars end on its bar`));
  }
});

console.log("\n-- grouping --");
test("sectors go by how many rows they hold, ties by name, no sector last", () => {
  const row = (symbol, sector_key, sector_name) => ({ setup: "coiled", symbol, sector_key, sector_name });
  const rows = [row("A", "", "No sector listed"), row("B", "", "No sector listed"), row("C", "", "No sector listed"),
    row("D", "materials", "Materials"), row("E", "energy", "Energy"), row("F", "materials", "Materials"),
    row("G", "financials", "Financials")];
  const g = BB.groupBySector(rows);
  assert.deepEqual(g.map((x) => [x.name, x.rows.length]),
    [["Materials", 2], ["Energy", 1], ["Financials", 1], ["No sector listed", 3]]);
  assert.equal(g[g.length - 1].name, BB.NO_SECTOR, "three rows with no sector still come last");
  assert.deepEqual(g[0].rows.map((r) => r.symbol), ["D", "F"], "rows keep the order they came in");
});
test("a list's rows are in ticker order, whatever order the file has them in", () => {
  const shuffled = clone(ASX.results).reverse();
  for (const setup of ["coiled", "retest"]) {
    const syms = BB.rowsFor(shuffled, setup, "asx", {}).map((r) => r.symbol);
    assert.ok(syms.length > 1);
    assert.deepEqual(syms, [...syms].sort((a, b) => a.localeCompare(b)), setup);
  }
  // and inside every sector on the page
  BB.groupBySector(BB.rowsFor(shuffled, "coiled", "asx", {})).forEach((g) => {
    const s = g.rows.map((r) => r.symbol);
    assert.deepEqual(s, [...s].sort((a, b) => a.localeCompare(b)), g.name);
  });
});
test("a hidden row leaves its sector's count, and the order follows at once", () => {
  const rows = BB.rowsFor(ASX.results, "coiled", "asx", {});
  const before = BB.groupBySector(rows);
  const top = before[0];
  assert.ok(top.rows.length >= 3 && before[1].rows.length === top.rows.length - 1,
    "the fixture's biggest coiled sector leads the next by one");
  // hide two of the leader: it falls behind the sector that was second
  let hidden = {};
  top.rows.slice(0, 2).forEach((r) => { hidden = BB.withHidden(hidden, "asx", r, "2026-12-26T06:00:00.000Z"); });
  const after = BB.groupBySector(BB.rowsFor(ASX.results, "coiled", "asx", hidden));
  assert.equal(after[0].name, before[1].name);
  assert.equal(after.find((g) => g.key === top.key).rows.length, top.rows.length - 2);
  assert.equal(after[after.length - 1].name, BB.NO_SECTOR);
});
test("the section headings print the sector and its count, escaped", () => {
  const html = BB.listHTML(BB.rowsFor(ASX.results, "coiled", "asx", {}), "asx", ASX.params, ASX_CH, "ok");
  const heads = [...html.matchAll(/<h2 class="bb-sec-h">([^<]*) <span class="bb-sec-n">(\d+)<\/span>/g)].map((m) => [m[1], +m[2]]);
  assert.deepEqual(heads, BB.groupBySector(BB.rowsFor(ASX.results, "coiled", "asx", {})).map((g) => [g.name, g.rows.length]));
  const evil = [{ setup: "coiled", symbol: `X"><img>`, name: "<b>n</b>", sector_key: "s", sector_name: "<i>S</i>", yf: "X", last_bar: "2026-12-24" }];
  const out = BB.listHTML(evil, "asx", ASX.params, null, "absent");
  assert.ok(!/<img>|<b>n|<i>S/.test(out), "nothing from the file opens a tag");
});

console.log("\n-- the toggle --");
test("the two counts are the rows of each list for the market, hidden ones out", () => {
  const want = (d, s) => d.results.filter((r) => r.setup === s).length;
  assert.deepEqual(BB.countsFor(ASX, "asx", {}), { coiled: want(ASX, "coiled"), retest: want(ASX, "retest") });
  const one = ASX.results.find((r) => r.setup === "retest");
  const hidden = BB.withHidden({}, "asx", one, "2026-12-26T06:00:00.000Z");
  assert.deepEqual(BB.countsFor(ASX, "asx", hidden), { coiled: want(ASX, "coiled"), retest: want(ASX, "retest") - 1 });
  // hidden on the ASX says nothing about a NASDAQ name of the same ticker
  const same = clone(NAS); same.results[0].symbol = one.symbol;
  assert.equal(BB.countsFor(same, "nasdaq", hidden).coiled + BB.countsFor(same, "nasdaq", hidden).retest, same.results.length);
});
test("with no list in hand the counts are a dash, never 0", () => {
  assert.deepEqual(BB.countsFor(null, "asx", {}), { coiled: null, retest: null });
  assert.deepEqual(BB.countsFor({}, "asx", {}), { coiled: null, retest: null });
  assert.match(SRC, /c\[key\] == null \? "–" : c\[key\]/, "renderToggle prints the dash");
  assert.deepEqual(BB.SETUPS, [["coiled", "Still coiled"], ["retest", "Broke and retesting"]]);
});
test("the choice is remembered and the address wins", () => {
  assert.match(SRC, /\[new URLSearchParams\(location\.search\)\.get\("set"\), left, getSaved\("bb-setup"\)\]/);
  assert.match(SRC, /putSaved\("bb-setup", state\.setup\)/);
  assert.match(SRC, /getSaved\("bb-market"\)/);
});

console.log("\n-- not this one --");
test("a hidden name is stored under market:TICKER with its list, time, bar, price and figures", () => {
  const row = ASX.results.find((r) => r.setup === "coiled");
  const hidden = BB.withHidden({}, "asx", row, "2026-12-26T06:00:00.000Z");
  const key = `asx:${row.symbol}`;
  assert.deepEqual(Object.keys(hidden), [key]);
  const e = hidden[key];
  assert.equal(e.setup, "coiled");
  assert.equal(e.hidden_at, "2026-12-26T06:00:00.000Z");
  assert.equal(e.last_bar, row.last_bar);
  assert.equal(e.price, row.price);
  for (const k of ["vs_sma_fast_pct", "vs_sma_slow_pct", "range_pos", "rsi", "change_pct", "high_close",
    "bars_since_high", "below_high_pct", "atr_pct", "atr_rank", "ema_spread_pct", "turnover"]) {
    assert.equal(e[k], row[k], k);
  }
  assert.equal(BB.HIDDEN_KEY, "bb-hidden");
});
test("it goes from BOTH lists of that market, and comes back when put back", () => {
  const d = clone(ASX);
  const sym = d.results.find((r) => r.setup === "coiled").symbol;
  d.results.push(Object.assign({}, d.results.find((r) => r.symbol === sym), { setup: "retest" }));
  const hidden = BB.withHidden({}, "asx", d.results.find((r) => r.symbol === sym), "2026-12-26T06:00:00.000Z");
  for (const setup of ["coiled", "retest"]) {
    assert.ok(BB.rowsFor(d.results, setup, "asx", {}).some((r) => r.symbol === sym));
    assert.ok(!BB.rowsFor(d.results, setup, "asx", hidden).some((r) => r.symbol === sym), setup);
  }
  const back = BB.withoutHidden(hidden, `asx:${sym}`);
  assert.deepEqual(back, {});
  assert.ok(BB.rowsFor(d.results, "coiled", "asx", back).some((r) => r.symbol === sym));
  assert.deepEqual(Object.keys(hidden), [`asx:${sym}`], "the old object is not changed");
});
test("it is saved to localStorage only, and read back as it was written", () => {
  const s = memStore();
  const hidden = BB.withHidden({}, "nasdaq", NAS.results[0], "2026-12-26T06:00:00.000Z");
  assert.equal(BB.writeHidden(s, hidden), true);
  assert.deepEqual([...s.map.keys()], ["bb-hidden"]);
  assert.deepEqual(BB.readHidden(s), hidden);
  assert.deepEqual(BB.readHidden(memStore({ "bb-hidden": "not json" })), {});
  assert.deepEqual(BB.readHidden(memStore({ "bb-hidden": "[1,2]" })), {});
  assert.deepEqual(BB.readHidden(memStore({ "bb-hidden": `{"junk":1,"asx:ABC":{"setup":"coiled"}}` })),
    { "asx:ABC": { setup: "coiled" } });
  assert.ok(!/sessionStorage|indexedDB|JOURNAL_KV|\/api\//.test(SRC.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "")),
    "nowhere else, and never to the site");
});
test("a browser that refuses to save still hides for the page view, and the page says so", () => {
  assert.equal(BB.writeHidden(deadStore, { "asx:ABC": {} }), false);
  assert.deepEqual(BB.readHidden(deadStore), {});
  // the page's own setHidden, run: the view follows the tap whether or not it was kept
  const at = SRC.indexOf("function setHidden(");
  const src = SRC.slice(at, SRC.indexOf("\n  }\n", at) + 4);
  const run = (storage) => {
    const state = { hidden: {}, saved: true }, drawn = [];
    const draw = (n) => () => drawn.push(n);
    new Function("state", "store", "writeHidden", "renderHead", "renderToggle", "renderList", "renderHidden",
      src + "; return setHidden;")(state, () => storage, BB.writeHidden, draw("head"), draw("toggle"), draw("list"), draw("hidden"))(
      { "asx:ABC": { setup: "coiled" } });
    return { state, drawn };
  };
  for (const [storage, saved] of [[memStore(), true], [deadStore, false], [null, false]]) {
    const got = run(storage);
    assert.deepEqual(Object.keys(got.state.hidden), ["asx:ABC"], "hidden for the page view");
    assert.equal(got.state.saved, saved);
    assert.deepEqual(got.drawn, ["head", "toggle", "list", "hidden"], "counts, list and foot follow at once");
  }
  assert.match(SRC, /\$\("bb-unsaved"\)\.hidden = state\.saved/);
  assert.match(HTML, /id="bb-unsaved" hidden>[^<]*would not save[^<]*</);
});
test("the foot lists every hidden name with its list and day, newest first, each with Put back", () => {
  let hidden = BB.withHidden({}, "asx", ASX.results.find((r) => r.setup === "coiled"), "2026-12-24T01:00:00.000Z");
  hidden = BB.withHidden(hidden, "nasdaq", NAS.results.find((r) => r.setup === "retest"), "2026-12-25T01:00:00.000Z");
  const list = BB.hiddenList(hidden);
  assert.deepEqual(list.map((x) => x.market), ["nasdaq", "asx"]);
  const html = BB.hiddenHTML(hidden);
  assert.equal((html.match(/data-back="/g) || []).length, 2);
  assert.ok(html.includes("Broke and retesting, hidden Fri 25 Dec") && html.includes("Still coiled, hidden Thu 24 Dec"), html);
  assert.ok(html.includes(`data-back="asx:${list[1].symbol}"`));
  // the day is Melbourne's, whatever clock the device keeps
  assert.ok(BB.hiddenHTML({ "asx:ABC": { setup: "coiled", hidden_at: "2026-12-25T20:00:00.000Z" } }).includes("hidden Sat 26 Dec"));
  assert.ok(!BB.hiddenHTML({ "asx:ABC": { setup: "coiled", hidden_at: "junk" } }).includes("hidden"));
  assert.match(BB.hiddenHTML({}), /Nothing is hidden/);
  assert.match(HTML, /Hidden on this device \(<span id="bb-hid-n">0<\/span>\)/);
  assert.match(HTML, /kept on this device only/);
  assert.match(HTML, /id="bb-copy" hidden>Copy the list</);
  assert.match(SRC, /navigator\.clipboard\.writeText\(text\)/);
  assert.match(SRC, /JSON\.stringify\(state\.hidden, null, 2\)/, "what is copied is the stored object");
});

console.log("\n-- mini charts --");
test("a chart is drawn only off the same run: generated_at must be the same string", () => {
  assert.equal(BB.chartsState("ok", ASX_CH, ASX), "ok");
  assert.equal(BB.chartsState("loading", ASX_CH, ASX), "wait");
  assert.equal(BB.chartsState("absent", null, ASX), "absent");
  assert.equal(BB.chartsState(undefined, ASX_CH, ASX), "absent");
  const other = Object.assign({}, ASX_CH, { generated_at: "2026-07-24T05:07:21+00:00" });
  assert.equal(BB.chartsState("ok", other, ASX), "wait");
  assert.equal(BB.chartsState("ok", {}, {}), "wait", "two missing stamps never match");
  assert.equal(BB.chartsState("ok", { generated_at: 5 }, { generated_at: 5 }), "wait", "a string, never a number");
});
test("and only when the row's bars end on the bar it was screened on", () => {
  const r = ASX.results[0];
  assert.ok(BB.seriesFor(ASX_CH, r));
  assert.equal(BB.seriesFor(ASX_CH, Object.assign({}, r, { last_bar: "2026-07-22" })), null);
  assert.equal(BB.seriesFor(ASX_CH, Object.assign({}, r, { yf: "NOPE.AX" })), null);
  assert.equal(BB.seriesFor(ASX_CH, Object.assign({}, r, { yf: "__proto__" })), null);
  assert.equal(BB.seriesFor(null, r), null);
  const short = { rows: { [r.yf]: { end: r.last_bar, c: [1] } } };
  assert.equal(BB.seriesFor(short, r), null);
  // the row markup: a drawn chart is a link, anything else the dashed box
  const ok = BB.rowHTML(r, "asx", ASX.params, ASX_CH, "ok");
  assert.match(ok, /<a class="bb-chart" href="chart\.html\?[^"]*" tabindex="-1" aria-hidden="true"><svg class="bb-ch"/);
  for (const [charts, state] of [[ASX_CH, "wait"], [null, "absent"], [{ rows: {} }, "ok"]]) {
    const html = BB.rowHTML(r, "asx", ASX.params, charts, state);
    assert.ok(html.includes(`<span class="bb-chart is-none" aria-hidden="true"></span>`) && !html.includes("<svg"), state);
  }
});
test("the SVG is a fixed handful of elements whatever the bar count, every coordinate in range", () => {
  const count = (svg) => (svg.match(/<(path|svg|rect|g)\b/g) || []).length;
  const all = [...Object.values(ASX_CH.rows), ...Object.values(NAS_CH.rows)];
  assert.ok(all.length >= 20);
  for (const s of all) {
    const svg = BB.chartSVG(s);
    const n = s.c.length;
    assert.ok(svg.startsWith(`<svg class="bb-ch" viewBox="-0.5 0 ${n} 100" preserveAspectRatio="none"`), svg.slice(0, 80));
    assert.ok(count(svg) <= 10, `elements: ${count(svg)}`);
    assert.ok(!/NaN|Infinity|undefined|null/.test(svg));
    assert.ok(!/<text|<title/.test(svg), "nothing to read as text");
    assert.equal((svg.match(/class="ch-s\d"/g) || []).length, 2, "the two averages");
    for (const m of svg.matchAll(/ d="([^"]*)"/g)) {
      for (const cmd of m[1].matchAll(/([ML])(-?[\d.]+) (-?[\d.]+)(?:V(-?[\d.]+))?/g)) {
        const x = +cmd[2], y = +cmd[3], y2 = cmd[4] == null ? y : +cmd[4];
        assert.ok(x >= 0 && x <= n - 1, `x ${x}`);
        // the averages may run off the price pane (it clips them): finite is enough there
        assert.ok(isFinite(y) && isFinite(y2));
        if (cmd[1] === "M" && cmd[4] != null) assert.ok(y >= 0 && y <= 100 && y2 >= 0 && y2 <= 100, `y ${y} ${y2}`);
      }
    }
  }
  const one = all[0], cut = (k) => ({ end: one.end, o: one.o.slice(-k), h: one.h.slice(-k), l: one.l.slice(-k), c: one.c.slice(-k),
    v: one.v.slice(-k), ma: one.ma.map((a) => a.slice(-k)) });
  assert.equal(count(BB.chartSVG(cut(10))), count(BB.chartSVG(cut(90))), "ten bars or ninety: the same elements");
  assert.equal(BB.chartSVG({ c: [1], o: [1], h: [1], l: [1] }), "");
  assert.equal(BB.chartSVG({ c: [1, 2], o: [1], h: [1, 2], l: [1, 2] }), "", "ragged arrays draw nothing");
  assert.equal(BB.chartSVG(null), "");
});
test("the chart's colours are tokens, and the legend names both lines from the file", () => {
  const body = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.ok(!/#[0-9a-fA-F]{3,8}\b|rgba?\(/.test(body), "no colour literal in best-buys.css");
  assert.match(body, /\.bb-ch \.ch-s0 \{ stroke: var\(--bb-line-fast\)/);
  assert.match(body, /\.bb-ch \.ch-s1 \{ stroke: var\(--bb-line-slow\)/);
  const key = BB.legendHTML(ASX_CH.smas);
  assert.ok(key.includes("20-day average") && key.includes("50-day average"));
  assert.ok(BB.legendHTML([10, 30]).includes("10-day average") && BB.legendHTML([10, 30]).includes("30-day average"));
  assert.equal(BB.legendHTML(null), "");
  assert.equal((HTML.match(/id="bb-legend"/g) || []).length, 1, "once a page");
});

console.log("\n-- links --");
test("a row links to the chart by bare ticker and market, with src=bestbuys", () => {
  assert.equal(BB.chartHref("asx", "IEL"), "chart.html?s=IEL&m=asx&src=bestbuys");
  assert.equal(BB.chartHref("nasdaq", "A&B"), "chart.html?s=A%26B&m=nasdaq&src=bestbuys");
  const rows = BB.rowsFor(NAS.results, "retest", "nasdaq", {});
  const html = BB.listHTML(rows, "nasdaq", NAS.params, NAS_CH, "ok");
  const hrefs = [...html.matchAll(/class="bb-sym" href="([^"]+)"/g)].map((m) => m[1]);
  assert.equal(hrefs.length, rows.length);
  hrefs.forEach((h) => assert.match(h, /^chart\.html\?s=[A-Z0-9.%-]+&amp;m=nasdaq&amp;src=bestbuys$/));
  // the chart page knows the way back, and src stays letters only (js/util.js stemOf)
  assert.match(CHART, /bestbuys: \["best-buys\.html", "← Best buys"\]/);
  assert.ok(!/src=best-buys/.test(SRC));
});
test("the company is shown without its listing class", () => {
  assert.equal(BB.cleanName("Bilibili Inc. - American Depositary Shares", "BILI"), "Bilibili Inc.");
  assert.equal(BB.cleanName("Apple Inc. - Common Stock", "AAPL"), "Apple Inc.");
  assert.equal(BB.cleanName("IDP Education Limited", "IEL"), "IDP Education Limited");
  assert.equal(BB.cleanName("IEL", "IEL"), "");
  assert.equal(BB.cleanName(null, "IEL"), "");
});

console.log("\n-- the words --");
test("each list's sentence takes every number from params", () => {
  const p = ASX.params;
  assert.equal(BB.setupSentence("coiled", p),
    "Strong, quiet and not at its high: above its 20- and 50-day averages, in the upper part of its 60-day range, " +
    "last 60-day closing high more than 10 days ago and at least 2% above today's close, a daily range in the " +
    "quieter half of its own history.");
  assert.equal(BB.setupSentence("retest", p),
    "Made a 60-day closing high in the last 10 days and has come back 1% to 9% from it, still above its 50-day average.");
  const moved = { sma_fast: 21, sma_slow: 55, range_len: 90, coil_min_bars_since_high: 15, coil_min_below_high_pct: 3.5,
    coil_max_atr_rank: 0.4, retest_max_bars_since_high: 7, retest_min_below_high_pct: 2, retest_max_below_high_pct: 12 };
  const c = BB.setupSentence("coiled", Object.assign({}, p, moved));
  for (const w of ["21- and 55-day", "its 90-day range", "last 90-day closing high more than 15 days ago", "at least 3.5% above", "the quietest 40%"]) {
    assert.ok(c.includes(w), `${w}: ${c}`);
  }
  const r = BB.setupSentence("retest", Object.assign({}, p, moved));
  for (const w of ["a 90-day closing high in the last 7 days", "2% to 12%", "its 55-day average"]) assert.ok(r.includes(w), `${w}: ${r}`);
  assert.equal(BB.setupSentence("coiled", {}), "", "no params, no sentence");
  assert.equal(BB.setupSentence("retest", null), "");
});
test("a row's figures are plain, for its own list, with lengths from params", () => {
  const p = ASX.params;
  const coiled = { setup: "coiled", below_high_pct: 4.63, bars_since_high: 19, vs_sma_slow_pct: 8.25, rsi: 56.1, turnover: 3860707 };
  assert.deepEqual(BB.figures(coiled, p, "asx"), ["4.6% under its 60-day high, set 19 days ago",
    "8.3% above its 50-day average", "RSI 56", "A$3.9M traded a day"]);
  const retest = { setup: "retest", below_high_pct: 2.4, bars_since_high: 3, vs_sma_slow_pct: 12.6, rsi: 61.5, turnover: 310000 };
  assert.deepEqual(BB.figures(retest, p, "nasdaq"), ["New 60-day high 3 days ago, now 2.4% under it",
    "13% above its 50-day average", "RSI 62", "US$310k traded a day"]);
  assert.equal(BB.figures(Object.assign({}, retest, { bars_since_high: 1 }), p, "asx")[0], "New 60-day high 1 day ago, now 2.4% under it");
  const q = Object.assign({}, p, { range_len: 90, sma_slow: 55 });
  assert.equal(BB.figures(coiled, q, "asx")[0], "4.6% under its 90-day high, set 19 days ago");
  assert.equal(BB.figures(coiled, q, "asx")[1], "8.3% above its 55-day average");
  // a missing figure is left out, never printed as 0
  assert.deepEqual(BB.figures({ setup: "coiled", rsi: NaN, turnover: null }, p, "asx"), []);
  // every real row gives three or four
  [...ASX.results, ...NAS.results].forEach((r) => {
    const n = BB.figures(r, p, "asx").length;
    assert.ok(n >= 3 && n <= 4, `${r.symbol}: ${n}`);
  });
});
test("the fold explains each figure and the liquidity floor, from params and the market", () => {
  const asx = BB.meaningItems(ASX, "asx"), nas = BB.meaningItems(NAS, "nasdaq");
  const text = (items) => items.map((i) => i.join(": ")).join("\n");
  assert.ok(/A\$300k a day is left out/.test(text(asx)), text(asx));
  assert.ok(/US\$3\.0M a day is left out/.test(text(nas)), text(nas));
  for (const w of ["60-day high", "50-day average", "RSI", "Traded a day", "48 to 72", "Trading days"]) assert.ok(text(asx).includes(w), w);
  const moved = clone(ASX); moved.params.min_turnover.asx = 750000; moved.params.rsi_max = 80; moved.params.range_len = 40;
  const t = text(BB.meaningItems(moved, "asx"));
  assert.ok(t.includes("A$750k") && t.includes("48 to 80") && t.includes("40-day high"), t);
  assert.ok(text(asx).includes("436 turnover under the floor"), "what was left out first, in counts");
  assert.deepEqual(BB.meaningItems(null, "asx"), []);
  assert.match(HTML, /<details class="bb-fold" id="bb-fold">\s*<summary>What the numbers mean<\/summary>/);
  assert.ok(!/<details[^>]*\bopen\b/.test(HTML), "both folds are shut");
});
test("no rule number is typed in the page script outside the file's own", () => {
  // the sentences and figures are built from `p.` / `r.` fields only
  const words = SRC.slice(SRC.indexOf("function setupSentence("), SRC.indexOf("// ── pure: freshness"));
  const typed = words.replace(/\$\{[^}]*\}/g, "").match(/\b\d+-day\b|\b\d+(?:\.\d+)?%/g);
  assert.equal(typed, null, `typed: ${typed}`);
});

console.log("\n-- freshness and coverage --");
test("coverage is in counts with the bar date, and says when names were lost", () => {
  assert.deepEqual(BB.coverage(ASX), { line: "200 of 638 names trade enough to be looked at, bars to Thu 23 Jul", note: "", partial: false });
  const d = clone(ASX); d.summary.downloaded = 600; d.summary.stale_frames = 3;
  const c = BB.coverage(d);
  assert.equal(c.partial, true);
  assert.equal(c.note, "38 of 638 names returned no daily prices; 3 were skipped because the newest price was too old.");
  d.summary.downloaded = 638; d.summary.stale_frames = 1;
  assert.deepEqual([BB.coverage(d).note, BB.coverage(d).partial], ["1 was skipped because the newest price was too old.", false]);
  assert.ok(!/%/.test(c.line + c.note));
  assert.deepEqual(BB.coverage({}), { line: "", note: "", partial: false });
});
test("a list is old past 30 weekday hours; a weekend never counts", () => {
  const fri = Date.parse("2026-12-18T06:00:00Z");
  const d = { generated_at: "2026-12-18T06:00:00+00:00" };
  assert.equal(BB.staleOf(d, fri + 3600e3), null);
  assert.equal(BB.staleOf(d, Date.parse("2026-12-20T23:00:00Z")), null, "all Sunday: 18 weekday hours");
  assert.equal(BB.staleOf(d, Date.parse("2026-12-21T11:00:00Z")), null, "Monday 11:00: 29 weekday hours");
  assert.match(BB.staleOf(d, Date.parse("2026-12-21T13:00:00Z")), /^last run .* Melb, over 30 weekday hours ago$/);
  assert.match(BB.staleOf({ generated_at: "soon" }, fri), /no readable run time/);
  assert.equal(BB.staleOf(null, fri), null);
});
test("the four states of an empty list have their own words", () => {
  assert.match(SRC, /No \$\{mk\} list yet\. The first one is written after the next close\./);
  assert.match(SRC, /Could not load the \$\{mk\} list\./);
  assert.match(SRC, /retryHTML\("bb-retry"\)/);
  assert.match(SRC, /Nothing fits today\./);
  assert.match(SRC, /if \(!payload \|\| !Array\.isArray\(payload\.results\)\) throw new Error\("bad payload"\)/);
});
test("a reply for a market that is no longer on screen is dropped", () => {
  assert.match(SRC, /const superseded = \(\) => gen !== state\.gen \|\| market !== state\.market;/);
  const at = SRC.indexOf("async function load(");
  const body = SRC.slice(at, SRC.indexOf("\n  }\n", at));
  assert.ok((body.match(/if \(superseded\(\)\) return;/g) || []).length >= 2, "checked on failure and on success");
  assert.ok(body.indexOf("data: null") < body.indexOf("await fetchTimeout("), "the old rows go before the fetch");
  assert.match(SRC, /const \{ fmtPrice, fmtMelb, loadFailKind, retryHTML, fetchTimeout \} = PM;/, "the one timed fetch");
});

console.log("\n-- nav --");
test("BEST BUYS is a desktop pill after MOMENTUM and in the phone's MORE sheet; the bar still holds five", () => {
  const from = NAV.indexOf("const PRIMARY"), to = NAV.indexOf("// (debug.html retired");
  assert.ok(from > 0 && to > from);
  const L = new Function(NAV.slice(from, to) + "; return { PRIMARY, TABS, MORE, SHEET, OFF_TAB };")();
  const keys = L.PRIMARY.map((x) => x.key);
  assert.equal(keys.indexOf("best-buys"), keys.indexOf("momentum") + 1);
  const it = L.PRIMARY.find((x) => x.key === "best-buys");
  assert.equal(it.href, "best-buys.html");
  assert.equal(it.label, "BEST BUYS");
  assert.ok(it.tab, "a glyph for the sheet");
  assert.ok(L.OFF_TAB.has("best-buys"));
  assert.equal(L.TABS.length, 5);
  assert.ok(!L.TABS.some((x) => x.key === "best-buys"));
  assert.ok(L.SHEET.some((x) => x.key === "best-buys"));
  assert.ok(!/best[-_]buys[^"']*\.json/.test(NAV), "nav.js never loads the list on every page");
});

console.log("\n-- the page --");
test("the standing line is always on the page, in the markup", () => {
  assert.ok(HTML.includes(`<p class="bb-note">A watchlist, not a signal. These are the chart shapes picked by eye; ` +
    `the two blind chart tests of 26 Dec 2026 showed no edge in them.</p>`));
});
test("it is never worded as an edge, a tip or a ranking, and calls no API", () => {
  const code = SRC.replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, "");
  const page = HTML.replace(/<!--[\s\S]*?-->/g, "");
  const shown = code + "\n" + page;
  for (const bad of [/best probability/i, /most likely/i, /high(?:er|est)? probability/i, /\bproven\b/i, /\boutperform/i,
    /\bwin rate\b/i, /\btop pick/i, /\bbest setup/i, /\brank(?:ed|ing)\b/i, /\bscore\b/i, /not (?:financial )?advice/i,
    /\bdisclaimer/i, /\/api\//, /\bonclick=/i, /beforeunload/, /AbortSignal\.(?:timeout|any)\(/]) {
    assert.ok(!bad.test(shown), `${bad} is on the page`);
  }
  // "edge" appears once, and it is the sentence saying none was shown
  assert.deepEqual(shown.match(/[^.>]*\bedge\b[^.<]*/gi).map((s) => s.trim()),
    ["These are the chart shapes picked by eye; the two blind chart tests of 26 Dec 2026 showed no edge in them"]);
  assert.ok(!/data-tip-lines/.test(HTML.replace(/<div class="microclock"[^>]*>/, "")), "only the clock box keeps its lines");
  assert.ok(!/tip-lines|tipLines/.test(code), "and the script never asks for them");
  assert.ok(!/sort/i.test(page), "no sort control");
});
test("no row is coloured apart from another", () => {
  const body = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  const row = body.match(/\.bb-row\b[^{]*\{[^}]*\}/g).join("\n");
  assert.ok(!/--green|--red|--orange|--blue|--purple|--grade/.test(row));
  assert.ok(!/\.bb-row\.is-|\.bb-row\[data-/.test(body), "no per-row state class");
  // green and red live inside the chart only
  body.split("}").filter((r) => /--chart-up|--chart-down|--green|--red/.test(r)).forEach((r) =>
    assert.match(r, /\.bb-ch /, r.trim()));
  assert.ok(!/backdrop-filter|data-theme|proportional-nums|oldstyle-nums/.test(body));
  assert.match(body, /\.bb-row \{[^}]*content-visibility: auto/);
  for (const cls of ["bb-legend", "bb-copy", "bb-copy-box"]) {
    assert.match(body, new RegExp(`\\.${cls}\\[hidden\\] \\{ display: none; \\}`), `${cls} can be hidden`);
  }
});
test("the page is built like the other lens pages", () => {
  assert.match(HTML, /<title>BEST BUYS — Vivek 5\.0<\/title>/);
  assert.match(HTML, /<meta name="theme-color" content="#10141b" \/>/);
  assert.match(HTML, /<span class="brand-sub">BEST BUYS<\/span>/);
  const mk = HTML.slice(HTML.indexOf('id="bb-market"'), HTML.indexOf('id="site-nav"'));
  assert.deepEqual([...mk.matchAll(/data-market="(\w+)"/g)].map((m) => m[1]), ["asx", "nasdaq"]);
  assert.match(HTML, /<\/header>\s*<script src="js\/clocks\.js\?v=\d+"><\/script>/);
  const order = ["js/telemetry.js?v=", "css/styles.css?v=", "css/best-buys.css?v=1", "js/util.js?v=", "js/nav.js?v=",
    "js/phasemap-shared.js?v=", "js/best-buys.js?v=1"].map((s) => HTML.indexOf(s));
  assert.ok(order.every((x, i) => x > 0 && (i === 0 || x > order[i - 1])), `load order ${order}`);
  assert.ok(SRC.startsWith("/* js/best-buys.js?v=1 */\n"));
  assert.ok(CSS.startsWith("/* css/best-buys.css?v=1 */\n"));
  for (const id of ["bb-title", "bb-stamp", "bb-dot", "bb-sub", "bb-cover", "bb-toggle", "bb-what", "bb-meaning",
    "bb-legend", "bb-list", "bb-hid-n", "bb-hid-body", "bb-copy", "bb-copy-box", "bb-unsaved"]) {
    assert.equal((HTML.match(new RegExp(`id="${id}"`, "g")) || []).length, 1, id);
    assert.ok(SRC.includes(`$("${id}")`), `the script fills #${id}`);
  }
  assert.ok(!/id="reload-btn"|scan-btn/.test(HTML), "no SCAN button");
  assert.equal((SRC.match(/VivekUtil\.keepPlace\(/g) || []).length, 1);
  assert.ok(SRC.indexOf("VivekUtil.keepPlace(") < SRC.indexOf("load(state.market);\n  }"), "before the first paint");
  assert.equal(BB.listUrl("asx"), "data/best_buys/asx.json");
  assert.equal(BB.chartsUrl("nasdaq"), "data/best_buys/nasdaq_charts.json");
});
test("every value from the file is escaped, and buttons are wired by listeners", () => {
  const evil = { setup: "coiled", symbol: `A"onx="1`, name: `<script>x</script> - Common Stock`, price: 1.5, yf: "A",
    last_bar: "2026-12-24", sector_key: "s", sector_name: "S", below_high_pct: 3, bars_since_high: 12,
    vs_sma_slow_pct: 4, rsi: 55, turnover: 1e6 };
  const html = BB.rowHTML(evil, "asx", ASX.params, null, "absent");
  assert.ok(!/<script>|"onx="/.test(html), html);
  assert.ok(html.includes("&lt;script&gt;x&lt;/script&gt;"));
  assert.match(html, /<button type="button" class="bb-hide" data-hide="[^"]*"/);
  assert.match(html, />Not this one<\/button>/);
  const hid = BB.hiddenHTML({ [`asx:<b>"`]: { setup: `<i>`, hidden_at: `"><u>` } });
  assert.ok(!/<i>|<u>|<b>"/.test(hid) && hid.includes("<b>&lt;b&gt;&quot;</b>"), hid);
  assert.ok((SRC.match(/addEventListener\("click"/g) || []).length >= 5);
});

console.log(`\nbest_buys.test.js: ${passed}/${passed + failed} passed`);
process.exit(failed ? 1 : 0);
