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
 * with every scan. The WEEKLY pair (asx_weekly.json and its bars) is the run
 * module's own output on the repo's stored ASX history as of Thu 3 Sep 2026,
 * 17:10 Sydney (a week not yet over), fourteen rows of it, every date moved
 * back 42 days so it ends on the daily pair's last bar.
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
 *   8. The page's own loaders and painters, run on a fake page (pageFn): a
 *      load never leaves the last market's line under the new button, the
 *      copy box never shows a list that has since changed, and bars from a
 *      newer run than the list fetch the list again once, never in a loop.
 *   9. Daily or weekly is one switch (owner, 29 Dec 2026): the weekly list is
 *      the other pair of files, every sentence counts in the list's own bars
 *      off the file's `timeframe`, the daily page reads word for word as it
 *      did, a name hidden on one timeframe stays on the other, a weekly row
 *      opens the full chart on Weekly, and a reply for the list that is no
 *      longer picked is dropped.
 *
 * Run with: node test/best_buys.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const { loadSector, FIXTURE: SECTOR_FIXTURE } = require("./_vivek_sector");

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
const NAMES = ["CHART_RETRY_MS", "CHART_MAX_TRIES", "obj", "MARKETS", "SETUPS", "SETUP_LABEL", "NO_SECTOR", "CCY", "HIDDEN_KEY", "STALE_WEEKDAY_H", "CH",
  "KEPT_FIGURES", "num", "melbDay", "fmtNum", "fmtMoney", "dayLabel", "cleanName", "chartHref", "listUrl", "chartsUrl",
  "hiddenKey", "isHidden", "hiddenEntry", "withHidden", "withoutHidden", "readHidden", "writeHidden", "hiddenList",
  "rowsFor", "filed", "countsFor", "groupBySector", "setupSentence", "figures", "meaningItems", "weekdayHours", "staleOf",
  "coverage", "chartsState", "seriesFor", "chartSVG", "chartHTML", "legendHTML", "rowHTML", "listHTML", "hiddenHTML",
  "TIMEFRAMES", "SIZES", "SIZE_KEY", "isSize", "stats", "chartScale", "chartY", "chartMarks", "timeframeOf",
  "overlayHTML", "jumpHTML", "TF_ORDER", "FILE_TAG", "TF_KEY", "CHART_TF", "isTf", "countsIn", "isWeekly", "span", "fileTag"];
// The company's one word, by the shipped helper, off the words the browser fixture keeps.
const VivekSector = loadSector();
const BB = new Function("PM", "VivekSector",
  "const esc = PM.esc; const { fmtPrice, fmtMelb } = PM;\n" + SRC.slice(A, B) +
  `\nreturn { ${NAMES.join(", ")} };`)(PM, VivekSector);

const ASX = fixture("asx.json"), ASX_CH = fixture("asx_charts.json");
const NAS = fixture("nasdaq.json"), NAS_CH = fixture("nasdaq_charts.json");
const ASX_W = fixture("asx_weekly.json"), ASX_W_CH = fixture("asx_weekly_charts.json");
// A storage that works, and one that refuses (private mode, a full disk).
const memStore = (seed) => {
  const m = new Map(Object.entries(seed || {}));
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => { m.set(k, String(v)); }, map: m };
};
const deadStore = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };

console.log("\n-- the company's one word (owner, 1 Jan 2027) --");
test("every card says what the company does, on every list, between the ticker and the name", () => {
  let worded = 0;
  for (const [d, c, market] of [[ASX, ASX_CH, "asx"], [NAS, NAS_CH, "nasdaq"], [ASX_W, ASX_W_CH, "asx"]]) {
    for (const r of d.results) {
      const html = BB.rowHTML(r, market, d.params, c, "ok", d.timeframe), want = VivekSector.pill(market, r.symbol);
      assert.ok(html.includes(`</a><span class="bb-id">${want}<span class="bb-name">`), `${r.symbol}: ${want || "(no word)"}`);
      assert.ok(!/<a|<button/.test(want), "a plain word: tap to filter is the main list's alone");
      if (want) worded++;
    }
  }
  assert.ok(worded > 30, `${worded} cards with a word`);
});
test("a card never says TECH under \"No sector listed\": it goes under the sector its word belongs to", () => {
  const bare = (symbol) => ({ symbol, sector_key: "", sector_name: "" });
  const file = JSON.parse(SECTOR_FIXTURE), tech = file.labels.nasdaq.TECH.split(" ")[0];
  assert.deepEqual(BB.filed(bare(tech), "nasdaq"), { symbol: tech, sector_key: "information technology", sector_name: "Information technology" });
  const none = bare("DGT"), own = { symbol: tech, sector_key: "industrials", sector_name: "Industrials" };
  assert.equal(BB.filed(none, "asx"), none, "a name with no word stays where it was");
  assert.equal(BB.filed(own, "nasdaq"), own, "the list's own sector always wins");
  const groups = BB.groupBySector(NAS.results.filter((r) => r.setup === "retest").map((r) => BB.filed(r, "nasdaq")));
  assert.equal(new Set(groups.map((g) => g.name.toLowerCase())).size, groups.length, "no second heading for a sector the list already has");
});

test("a narrow card gives the word and the name a line of their own, and holds its height while the words load", () => {
  const body = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(body, /\.bb-id \{ display: contents; \}/, "one line on a wide card");
  const at = body.indexOf("@media (max-width: 680px), (min-width: 934px) and (max-width: 1279px) {");
  const narrow = body.slice(at, body.indexOf("\n}", at));
  assert.ok(at > 0 && /\.bb-head \{ flex-wrap: wrap;/.test(narrow), "a phone, and two cards to a row under 1280px");
  assert.match(narrow, /\.bb-id \{ display: flex;[^}]*flex: 1 0 100%;[^}]*min-height: \d+px;/);
});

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

// ── the page's own functions, run on a fake page ────────────────────────────
// A function of the page script (outside the pure block), sliced by name and
// run with the names it reaches for handed in. `more` = functions sliced with
// it, so they share one scope as they do on the page.
const sliceFn = (name) => {
  const at = SRC.search(new RegExp(`^  (?:async )?function ${name}\\(`, "m"));
  assert.ok(at > 0, `best-buys.js no longer has ${name}()`);
  return SRC.slice(at, SRC.indexOf("\n  }\n", at) + 4);
};
const pageFn = (names, scope) => new Function(...Object.keys(scope),
  names.map(sliceFn).join("\n") + `\nreturn { ${names.join(", ")} };`)(...Object.values(scope));
// A function of the CHART page, sliced by name: the parser finds where it ends.
const chartFn = (name) => {
  const at = CHART.search(new RegExp(`\\bfunction ${name}\\(`));
  assert.ok(at > 0, `chart.js no longer has ${name}()`);
  for (let i = CHART.indexOf("}", at); i > 0; i = CHART.indexOf("}", i + 1)) {
    try { new Function(`return (${CHART.slice(at, i + 1)});`); return CHART.slice(at, i + 1); } catch (_) { /* keep walking */ }
  }
  return assert.fail(`could not slice ${name}()`);
};
// Elements by id: plain objects, made on first ask, that remember what was set.
const fakePage = (seed) => {
  const els = Object.assign({}, seed);
  const made = (id) => { const has = new Set();
    return { id, textContent: "", title: "", className: "", innerHTML: "", value: "", hidden: false, has,
      classList: { toggle: (c, on) => { if (on) has.add(c); else has.delete(c); } } }; };
  const $ = (id) => els[id] || (els[id] = made(id));
  return { $, els };
};

console.log("\n-- the copy box --");
test("the fallback box follows the hidden list, and goes when the list is empty", () => {
  const a = BB.withHidden({}, "asx", ASX.results[0], "2026-12-26T06:00:00.000Z");
  const b = BB.withHidden(a, "asx", ASX.results[1], "2026-12-26T06:01:00.000Z");
  const page = fakePage({ "bb-copy-box": { value: "", hidden: true } });
  const state = { hidden: a, saved: true };
  const { renderHidden } = pageFn(["renderHidden"], { state, $: page.$, hiddenHTML: BB.hiddenHTML });
  const box = page.els["bb-copy-box"];
  // shut: it stays shut and empty, whatever is hidden
  renderHidden();
  assert.deepEqual([box.hidden, box.value], [true, ""]);
  assert.equal(page.els["bb-hid-n"].textContent, "1");
  assert.equal(page.els["bb-copy"].hidden, false);
  // open (the clipboard refused): another name hidden, and the text is the new list
  box.hidden = false; box.value = JSON.stringify(a, null, 2);
  state.hidden = b; renderHidden();
  assert.equal(box.hidden, false);
  assert.deepEqual(JSON.parse(box.value), b, "the box showed a list that has since changed");
  assert.equal(box.value, JSON.stringify(b, null, 2), "the same text Copy gives");
  // one put back
  state.hidden = a; renderHidden();
  assert.deepEqual(JSON.parse(box.value), a);
  // all put back: no list, no box, no stale text left in it
  state.hidden = {}; renderHidden();
  assert.deepEqual([box.hidden, box.value], [true, ""]);
  assert.equal(page.els["bb-copy"].hidden, true);
  // and a name hidden after that does not bring the box back by itself
  state.hidden = a; renderHidden();
  assert.deepEqual([box.hidden, box.value], [true, ""]);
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
  assert.ok(!ok.includes("bb-tf"), "no timeframe handed over: no badge");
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

console.log("\n-- what a chart says it is (owner, 29 Dec 2026: bigger, and D or W) --");
test("the letter and the word come from the list file's own timeframe, never a guess", () => {
  assert.deepEqual(BB.timeframeOf("1d"), { code: "D", word: "Daily", unit: "trading days" });
  assert.deepEqual(BB.timeframeOf("1wk"), { code: "W", word: "Weekly", unit: "weeks" });
  assert.deepEqual(BB.timeframeOf("1WK"), { code: "W", word: "Weekly", unit: "weeks" });
  assert.equal(BB.timeframeOf("1mo").code, "M");
  for (const bad of [undefined, null, "", "4h", "daily", "__proto__", "constructor", 1]) assert.equal(BB.timeframeOf(bad), null, String(bad));
  assert.equal(ASX.timeframe, "1d", "the fixture list says what its bars are");
  assert.equal(NAS.timeframe, "1d");
});
test("every drawn chart carries the timeframe, its bar count and the day it ends on; an undrawn one carries nothing", () => {
  const r = ASX.results[0], s = BB.seriesFor(ASX_CH, r);
  const ok = BB.rowHTML(r, "asx", ASX.params, ASX_CH, "ok", ASX.timeframe);
  assert.ok(ok.includes(`<span class="bb-tf"><b>D</b>Daily</span>`), "the D badge");
  assert.ok(ok.includes(`<span class="bb-x-n">${s.c.length} trading days to ${BB.dayLabel(s.end)}</span>`), ok.match(/bb-x-n[^<]*<[^>]*>/));
  assert.ok(BB.rowHTML(r, "asx", ASX.params, ASX_CH, "ok", "1wk").includes(`<span class="bb-tf"><b>W</b>Weekly</span>`));
  assert.ok(BB.rowHTML(r, "asx", ASX.params, ASX_CH, "ok", "1wk").includes(`${s.c.length} weeks to `));
  // a timeframe with no name here: no badge, and the count is in bars
  const odd = BB.rowHTML(r, "asx", ASX.params, ASX_CH, "ok", "4h");
  assert.ok(!odd.includes("bb-tf") && odd.includes(`${s.c.length} bars to `));
  // every real row, both markets: one badge a chart
  for (const [doc, ch, mk] of [[ASX, ASX_CH, "asx"], [NAS, NAS_CH, "nasdaq"]]) {
    for (const row of doc.results) {
      const html = BB.rowHTML(row, mk, doc.params, ch, "ok", doc.timeframe);
      assert.equal((html.match(/class="bb-tf"/g) || []).length, 1, row.symbol);
    }
  }
  for (const [charts, state] of [[ASX_CH, "wait"], [null, "absent"], [{ rows: {} }, "ok"]]) {
    const html = BB.rowHTML(r, "asx", ASX.params, charts, state, ASX.timeframe);
    assert.ok(!/bb-tf|bb-ax|bb-hl|bb-x/.test(html), `nothing is written on a chart that is not drawn (${state})`);
  }
  // the page passes the file's timeframe on, and the legend says it once
  assert.ok(/listHTML\(rs, state\.market, params, state\.charts, cstate, tf\)/.test(SRC));
  assert.ok(/const tf = obj\(state\.data\)\.timeframe/.test(SRC));
  const key = BB.legendHTML(ASX_CH.smas, "1d", 60);
  assert.ok(key.includes(">D</i>Daily candles") && key.includes("60-day closing high") && key.includes("20-day average"), key);
  assert.ok(!BB.legendHTML(ASX_CH.smas).includes("candles"), "no timeframe, no claim");
});
test("the price tags sit where the candles put that price, never on each other, never off the chart", () => {
  const CHK = BB.CH;
  let rows = 0, lines = 0;
  for (const [doc, ch] of [[ASX, ASX_CH], [NAS, NAS_CH]]) {
    for (const r of doc.results) {
      const s = BB.seriesFor(ch, r);
      if (!s) continue;
      rows++;
      const sc = BB.chartScale(s), m = BB.chartMarks(s, r);
      // the same sum as the SVG: the last bar's wick starts at chartY(high)
      const n = s.c.length;
      const wicks = [...BB.chartSVG(s).matchAll(/<path class="ch-w[ud]" d="([^"]*)"/g)].map((w) => w[1]).join("");
      const wick = new RegExp(`M${n - 1} (-?[\\d.]+)V(-?[\\d.]+)`).exec(wicks);
      assert.ok(wick, `${r.symbol}: the last bar is drawn`);
      assert.deepEqual([+wick[1], +wick[2]], [BB.chartY(sc, s.h[n - 1]), BB.chartY(sc, s.l[n - 1])], r.symbol);
      const tags = [m.high, m.last, m.low].filter(Boolean);
      assert.ok(m.last && m.last.price === r.price && Math.abs(r.price - s.c[n - 1]) <= r.price * 1e-3,
        "the close tag is the last bar's close, written as the head of the card writes it");
      if (m.high) { lines++; assert.equal(m.high.price, r.high_close); assert.equal(m.high.y, BB.chartY(sc, r.high_close)); }
      tags.forEach((t, i) => {
        assert.ok(t.at >= CHK.TAG_MIN && t.at <= CHK.TAG_MAX && t.at >= t.y, `${r.symbol} tag ${i} at ${t.at}`);
        if (i) assert.ok(t.at - tags[i - 1].at >= CHK.TAG_GAP - 0.11, `${r.symbol}: tags ${i - 1} and ${i} overlap`);
      });
      const html = BB.overlayHTML(s, r, { tf: doc.timeframe, rangeLen: doc.params.range_len });
      assert.equal((html.match(/class="bb-ax/g) || []).length, tags.length);
      assert.equal((html.match(/class="bb-hl"/g) || []).length, m.high ? 1 : 0, "one dashed line, at the row's own closing high");
      if (m.high) assert.ok(html.includes(`<small>${doc.params.range_len}D high</small>`));
      assert.ok(!/NaN|undefined|null|Infinity/.test(html), html);
    }
  }
  assert.ok(rows >= 20 && lines >= rows * 0.9, `${lines} of ${rows} rows show their closing high`);
  // off the pane, missing, or no prices at all: no tag, no line, no throw
  const r = ASX.results[0], s = BB.seriesFor(ASX_CH, r);
  assert.equal(BB.chartMarks(s, Object.assign({}, r, { high_close: 1e9 })).high, null);
  assert.equal(BB.chartMarks(s, Object.assign({}, r, { high_close: null })).high, null);
  assert.equal(BB.chartMarks({ c: [], h: [], l: [] }, r), null);
  // the bars are kept at fewer figures than the price: one close, never two numbers on one card
  const tick = Object.assign(clone(s), { c: s.c.slice(0, -1).concat(16.285), h: s.h.slice(0, -1).concat(16.5), l: s.l.slice(0, -1).concat(16.1) });
  assert.equal(BB.chartMarks(tick, Object.assign({}, r, { price: 16.2849 })).last.price, 16.2849);
  assert.equal(BB.chartMarks(tick, Object.assign({}, r, { price: 17 })).last.price, 16.285, "a price that is not this bar's is not written on it");
  assert.equal(BB.chartMarks(tick, Object.assign({}, r, { price: null })).last.price, 16.285);
  assert.equal(BB.chartY(null, 5), null);
  assert.equal(BB.chartY(BB.chartScale(s), -1), null);
  assert.ok(!BB.overlayHTML(s, Object.assign({}, r, { high_close: "x" }), { tf: "1d" }).includes("bb-hl"));
});
test("the figures are tiles with their lengths from params, and a missing figure has no tile", () => {
  const p = ASX.params;
  const row = { setup: "coiled", below_high_pct: 4.63, bars_since_high: 19, vs_sma_slow_pct: 8.25, change_pct: -1.62, rsi: 56.1, turnover: 3860707 };
  assert.deepEqual(BB.stats(row, p, "asx"), [["Under 60d high", "4.6%"], ["Since high", "19 days"], ["vs 50d average", "+8.3%"],
    [`${p.change_len}-day change`, "\u22121.6%"], ["RSI", "56"], ["Traded a day", "A$3.9M"]]);
  const q = Object.assign({}, p, { range_len: 90, sma_slow: 55, change_len: 3 });
  assert.deepEqual(BB.stats(row, q, "nasdaq").map((t) => t[0]), ["Under 90d high", "Since high", "vs 55d average", "3-day change", "RSI", "Traded a day"]);
  assert.equal(BB.stats(Object.assign({}, row, { bars_since_high: 1 }), p, "asx")[1][1], "1 day");
  assert.deepEqual(BB.stats({ setup: "coiled", rsi: NaN, turnover: null }, p, "asx"), []);
  assert.deepEqual(BB.stats(row, {}, "asx").map((t) => t[0]), ["Under high", "Since high", "RSI", "Traded a day"]);
  // the row prints one tile a figure, with the plain sentence as the strip's tooltip
  const html = BB.rowHTML(Object.assign({ symbol: "AAA", yf: "AAA.AX" }, row), "asx", p, null, "absent");
  assert.equal((html.match(/<li><span>/g) || []).length, 6);
  assert.ok(html.includes(`<ul class="bb-stats" title="4.6% under its 60-day high, set 19 days ago`), html);
  assert.ok(!html.includes("bb-figs"));
  const fold = BB.meaningItems(ASX, "asx").map((i) => i[0]);
  assert.ok(fold.includes(`${p.change_len}-day change`), "the fold explains the new tile");
});
test("one button a sector, in the sections' own order, each to its section", () => {
  const rows = BB.rowsFor(ASX.results, "coiled", "asx", {});
  const groups = BB.groupBySector(rows);
  const chips = [...BB.jumpHTML(rows).matchAll(/<button type="button" class="bb-chip" data-jump="(\d+)">([^<]*) <b>(\d+)<\/b><\/button>/g)];
  assert.deepEqual(chips.map((m) => [+m[1], m[2], +m[3]]), groups.map((g, i) => [i, g.name, g.rows.length]));
  const html = BB.listHTML(rows, "asx", ASX.params, ASX_CH, "ok", ASX.timeframe);
  assert.deepEqual([...html.matchAll(/<section class="bb-sec" id="bb-sec-(\d+)">/g)].map((m) => +m[1]), groups.map((_, i) => i));
  assert.equal(BB.jumpHTML(rows.filter((r) => r.sector_key === rows[0].sector_key)), "", "one sector: nothing to jump to");
  assert.equal(BB.jumpHTML([]), "");
  assert.ok(!/<i>S/.test(BB.jumpHTML([{ sector_key: "a", sector_name: "<i>S</i>" }, { sector_key: "b", sector_name: "B" }])));
  assert.match(SRC, /getElementById\(`bb-sec-\$\{b\.dataset\.jump\}`\)/);
  // it lands under the site header, whose height is measured at the tap (one row or two, by width)
  assert.match(SRC, /sec\.style\.scrollMarginTop = `\$\{Math\.round\(Math\.max\(0, stuck\)\) \+ 16\}px`;/);
  assert.match(SRC, /document\.querySelector\("\.topbar"\)/);
  assert.match(HTML, /<header class="topbar deck-top"/);
});
test("the charts are big before a tap, and the size is a choice kept on this device", () => {
  const body = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  const px = (re) => +(re.exec(body) || [0, 0])[1];
  const desk = px(/:root \{[^}]*--bb-chart-h: (\d+)px/), xl = px(/\.bb-list\.is-xl \{ --bb-chart-h: (\d+)px/);
  const phone = body.slice(body.indexOf("@media (max-width: 680px)"));
  const ph = px.call(null, /:root \{ --bb-chart-h: (\d+)px/), phx = +(/\.bb-list\.is-xl \{ --bb-chart-h: (\d+)px/.exec(phone) || [0, 0])[1];
  assert.ok(desk >= 240 && xl >= desk * 1.5, `desktop ${desk}px, extra large ${xl}px (it was 118px)`);
  assert.ok(ph >= 200 && phx >= ph * 1.4, `phone ${ph}px, extra large ${phx}px (it was 104px)`);
  assert.match(body, /\.bb-list\.is-xl \.bb-grid \{ grid-template-columns: minmax\(0, 1fr\); \}/);
  assert.match(body, /\.bb-grid \{[^}]*minmax\(440px, 1fr\)/, "two to a row at the page's width, never three");
  // the candles keep clear of the strip and the gutter; nothing is written over them but the dashed line
  assert.match(body, /\.bb-ch \{[^}]*top: var\(--bb-x-h\);[^}]*width: calc\(100% - var\(--bb-ax-w\)\); height: calc\(100% - var\(--bb-x-h\)\);/);
  assert.deepEqual([BB.SIZES, BB.SIZE_KEY], [["l", "xl"], "bb-size"]);
  assert.ok(BB.isSize("xl") && !BB.isSize("huge") && !BB.isSize(null));
  const sizes = [...HTML.matchAll(/<button type="button" class="fpill( is-active)?" data-size="(\w+)" aria-pressed="(true|false)">([^<]+)<\/button>/g)];
  assert.deepEqual(sizes.map((m) => [m[2], m[4], m[3]]), [["l", "Large", "true"], ["xl", "Extra large", "false"]]);
  assert.match(SRC, /state\.size = \[getSaved\(SIZE_KEY\)\]\.find\(isSize\) \|\| "l";/);
  assert.match(SRC, /putSaved\(SIZE_KEY, state\.size\);/);
  assert.match(SRC, /classList\.toggle\("is-xl", state\.size === "xl"\)/);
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
  // funds and trusts: said only when the file says the rule ran, with its own count
  assert.ok(!/Funds and trusts/.test(text(asx)), "a file from before the rule says nothing of it");
  const fund = clone(ASX); fund.params.exclude_products = true; fund.summary.products_left_out = 10;
  assert.ok(/Funds and trusts: .*are left out.* 10 matched the rules this run and were left out\./.test(text(BB.meaningItems(fund, "asx"))));
  fund.summary.products_left_out = 1;
  assert.ok(/ 1 matched the rules this run and was left out\./.test(text(BB.meaningItems(fund, "asx"))));
  delete fund.summary.products_left_out;
  assert.ok(/Funds and trusts: [^0-9]*$/m.test(text(BB.meaningItems(fund, "asx"))), "no count, no number");
  fund.params.exclude_products = false; fund.summary.products_left_out = 3;
  assert.ok(!/Funds and trusts/.test(text(BB.meaningItems(fund, "asx"))), "switched off: not said");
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
  assert.deepEqual(BB.coverage(ASX), { line: "200 of 638 names made the first cut, bars to Thu 23 Jul", note: "", partial: false });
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
  assert.equal((SRC.match(/const superseded = \(\) => gen !== state\.gen \|\| market !== state\.market \|\| tf !== state\.tf;/g) || []).length, 2,
    "the list and its bars each check the market AND the timeframe");
  const at = SRC.indexOf("async function load(");
  const body = SRC.slice(at, SRC.indexOf("\n  }\n", at));
  assert.ok((body.match(/if \(superseded\(\)\) return;/g) || []).length >= 2, "checked on failure and on success");
  assert.ok(body.indexOf("data: null") < body.indexOf("await fetchTimeout("), "the old rows go before the fetch");
  assert.match(SRC, /const \{ fmtPrice, fmtMelb, loadFailKind, retryHTML, fetchTimeout \} = PM;/, "the one timed fetch");
});

console.log("\n-- daily or weekly (owner, 29 Dec 2026: \"toggle between a weekly and daily\") --");
const textOf = (items) => items.map((i) => i.join(": ")).join("\n");
test("the weekly fixture is a weekly list: its own timeframe, week flag, rows on both lists and bars for each", () => {
  assert.equal(ASX_W.lens, "best_buys");
  assert.equal(ASX_W.timeframe, "1wk");
  assert.equal(ASX_W_CH.timeframe, "1wk");
  assert.equal(ASX_W.week_closed, false, "cut on a Thursday: the newest candle is the week so far");
  assert.equal(ASX_W_CH.generated_at, ASX_W.generated_at, "list and bars are one run");
  assert.notEqual(ASX_W.generated_at, ASX.generated_at, "each list of a run carries its own stamp");
  assert.equal(ASX_W.last_closed_bar, ASX.last_closed_bar, "both lists of a run end on the same session");
  assert.deepEqual(ASX_W.params, Object.assign({}, ASX_W.params, { range_len: ASX.params.range_len, sma_fast: ASX.params.sma_fast,
    sma_slow: ASX.params.sma_slow, min_bars: ASX.params.min_bars, min_turnover: ASX.params.min_turnover }), "the same numbers, read in weeks");
  for (const setup of ["coiled", "retest"]) {
    const rows = ASX_W.results.filter((r) => r.setup === setup);
    assert.ok(rows.length >= 4 && new Set(rows.map((r) => r.sector_key)).size >= 3, `${setup}: ${rows.length} rows`);
  }
  ASX_W.results.forEach((r) => {
    const c = ASX_W_CH.rows[r.yf];
    assert.equal(c.end, r.last_bar, `${r.symbol} bars end on its bar`);
    // the bars are stored at fewer figures than the row's price
    assert.ok(Math.abs(c.c[c.c.length - 1] - r.price) <= r.price * 1e-3, `${r.symbol}: the newest weekly candle closes at the row's price`);
  });
});
test("the two lists a market has, the files each is read from, and the switch's two buttons are one table", () => {
  assert.deepEqual(BB.TF_ORDER, ["1d", "1wk"]);
  assert.deepEqual(Object.keys(BB.FILE_TAG), BB.TF_ORDER);
  assert.equal(BB.listUrl("asx", "1d"), "data/best_buys/asx.json");
  assert.equal(BB.chartsUrl("asx", "1d"), "data/best_buys/asx_charts.json");
  assert.equal(BB.listUrl("asx", "1wk"), "data/best_buys/asx_weekly.json");
  assert.equal(BB.chartsUrl("nasdaq", "1wk"), "data/best_buys/nasdaq_weekly_charts.json");
  // no timeframe, or one that names no list: the daily files, never a made-up name
  for (const odd of [undefined, null, "", "1w", "4h", "weekly", "__proto__", "constructor", "toString"]) {
    assert.equal(BB.listUrl("asx", odd), "data/best_buys/asx.json", String(odd));
    assert.equal(BB.chartsUrl("asx", odd), "data/best_buys/asx_charts.json", String(odd));
    assert.equal(BB.isTf(odd), false, String(odd));
  }
  assert.ok(BB.isTf("1d") && BB.isTf("1wk"));
  // the markup: one button a list, in that order, named from the same table as the badge on a chart
  const at = HTML.indexOf('id="bb-tf"');
  const box = HTML.slice(at, HTML.indexOf("</div>", at));
  const btns = [...box.matchAll(/<button type="button" class="bb-tfb( is-active)?" data-tf="(\w+)" aria-pressed="(true|false)"><i class="bb-key-tf" aria-hidden="true">(\w)<\/i>(\w+)<\/button>/g)];
  assert.deepEqual(btns.map((m) => [m[2], m[4], m[5]]), BB.TF_ORDER.map((k) => [k, BB.TIMEFRAMES[k].code, BB.TIMEFRAMES[k].word]));
  assert.deepEqual(btns.map((m) => [!!m[1], m[3]]), [[true, "true"], [false, "false"]], "Daily is pressed until the script says otherwise");
  assert.ok(at > 0 && at < HTML.indexOf('id="bb-toggle"'), "which candles comes before which list");
  assert.match(HTML, /id="bb-tf" role="group" aria-label="Daily or weekly candles"/);
  // the pressed half is the filled blue of the list in view, and no colour is tied to one timeframe
  const body = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(body, /\.bb-tfb\.is-active, \.bb-tfb\.is-active:hover \{\s*background: var\(--blue\); color: var\(--text\);/);
  assert.ok(!/\[data-tf/.test(body), "neither timeframe has a colour of its own");
});
test("nothing above the switches can change height while a list loads", () => {
  // renderHead empties these at a press and fills them when the list lands; above the switches they moved
  // them under the finger, and a second tap hit another button (review, 29 Dec 2026). The browser test measures it.
  const at = (id) => { const i = HTML.indexOf(id); assert.ok(i > 0, id); return i; };
  const order = ['id="bb-title"', 'id="bb-stamp"', 'class="bb-note"', 'id="bb-tf"', 'id="bb-toggle"', 'id="bb-size"',
    'id="bb-what"', 'id="bb-sub"', 'id="bb-cover"', 'id="bb-fold"', 'id="bb-jump"'].map(at);
  assert.deepEqual(order, order.slice().sort((a, b) => a - b), "title, standing note, switches, then what is said of the list in hand");
  // the stamp's line is held empty or not: beside the title on a wide page, on its own line on a narrow one
  assert.match(CSS, /\.bb-stamp \{[^}]*min-width: 35ch; min-height: 11px;/);
  assert.match(CSS, /@media \(max-width: 680px\) \{ \.bb-stamp \{ flex: 1 0 100%; \} \}/);
});
test("the choice is kept on the device, the address wins, and a chart's way back knows which list it came from", () => {
  assert.equal(BB.TF_KEY, "bb-tf");
  const run = ({ search = "", chart = null, left, saved = null }) => pageFn(["tfFromUrl"], {
    location: { search }, URLSearchParams, VivekUtil: { fromChart: () => (chart == null ? null : new URLSearchParams(chart)) },
    getSaved: (k) => (k === "bb-tf" ? saved : null), isTf: BB.isTf, TF_ORDER: BB.TF_ORDER, CHART_TF: BB.CHART_TF, TF_KEY: BB.TF_KEY,
    own: (o, k) => Object.prototype.hasOwnProperty.call(o, k) }).tfFromUrl(left);
  assert.equal(run({}), "1d", "nothing said anywhere: Daily");
  assert.equal(run({ saved: "1wk" }), "1wk", "the last one picked on this device");
  assert.equal(run({ saved: "1wk", left: "1d" }), "1d", "the list left for a chart beats it");
  assert.equal(run({ search: "?tf=1wk", saved: "1d", left: "1d" }), "1wk", "the address beats both");
  assert.equal(run({ search: "?tf=junk", saved: "1wk" }), "1wk", "an address that names no list is passed over");
  assert.equal(run({ search: "?tf=__proto__" }), "1d");
  // back from a chart by its arrow: a weekly row's link carries tf=1W, a daily row's carries none
  assert.equal(run({ chart: "s=BHP&m=asx&src=bestbuys&tf=1W", saved: "1d" }), "1wk");
  assert.equal(run({ chart: "s=BHP&m=asx&src=bestbuys", saved: "1wk", left: "1wk" }), "1d");
  assert.equal(run({ chart: "s=BHP&m=asx&src=deck&tf=1W", saved: "1d" }), "1d", "another page's chart says nothing here");
  assert.equal(run({ search: "?tf=1wk", chart: "s=BHP&m=asx&src=bestbuys" }), "1wk", "the address beats the chart he came from");
  assert.equal(run({ search: "?tf=1d", chart: "s=BHP&m=asx&src=bestbuys&tf=1W" }), "1d");
  // wired: read once at the start, saved, kept in the address, and handed to every load
  assert.match(SRC, /state\.tf = tfFromUrl\(back\.tf\);/);
  const start = SRC.slice(SRC.indexOf("state.tf = tfFromUrl(back.tf);"), SRC.indexOf('$("bb-tf").addEventListener("click"'));
  assert.match(start, /^    putSaved\(TF_KEY, state\.tf\);$/m, "whatever it opens on is the choice kept, a shared link's too");
  assert.match(SRC, /view: \(\) => \(\{ market: state\.market, setup: state\.setup, tf: state\.tf \}\)/);
  const at = SRC.indexOf('$("bb-tf").addEventListener("click"');
  const handler = SRC.slice(at, SRC.indexOf("});", at));
  assert.ok(at > 0, "the switch is wired");
  for (const line of ["if (!b || b.dataset.tf === state.tf || !isTf(b.dataset.tf)) return;", "state.tf = b.dataset.tf;",
    "putSaved(TF_KEY, state.tf);", 'keepInUrl("tf", state.tf);', "load(state.market, state.tf);"]) {
    assert.ok(handler.includes(line), line);
  }
  assert.equal((SRC.match(/\bload\(state\.market\)/g) || []).length, 0, "no load without its timeframe");
  assert.ok((SRC.match(/\bload\(state\.market, state\.tf\)/g) || []).length >= 4, "the start, a market press, the switch, Retry");
});
test("the pressed button follows the list picked", () => {
  const mk = (tf, on) => ({ dataset: { tf }, on, pressed: null,
    classList: { toggle(c, v) { if (c === "is-active") this.owner.on = v; } }, setAttribute(k, v) { if (k === "aria-pressed") this.pressed = v; } });
  const btns = [mk("1d", true), mk("1wk", false)];
  btns.forEach((b) => { b.classList.owner = b; });
  const state = { tf: "1wk" };
  const { renderTf } = pageFn(["renderTf"], { state, document: { querySelectorAll: (q) => (q === "#bb-tf [data-tf]" ? btns : []) } });
  renderTf();
  assert.deepEqual(btns.map((b) => [b.on, b.pressed]), [[false, "false"], [true, "true"]]);
  state.tf = "1d"; renderTf();
  assert.deepEqual(btns.map((b) => [b.on, b.pressed]), [[true, "true"], [false, "false"]]);
  assert.match(sliceFn("render"), /renderTf\(\);/, "painted with the rest of the page");
});
test("on the weekly list every sentence counts in weeks, and the daily page reads word for word as it did", () => {
  const p = ASX_W.params;
  assert.equal(BB.setupSentence("coiled", p, "1wk"),
    "Strong, quiet and not at its high: above its 20- and 50-week averages, in the upper part of its 60-week range, " +
    "last 60-week closing high more than 10 weeks ago and at least 2% above the latest close, a weekly range in the " +
    "quieter half of its own history.");
  assert.equal(BB.setupSentence("retest", p, "1wk"),
    "Made a 60-week closing high in the last 10 weeks and has come back 1% to 9% from it, still above its 50-week average.");
  const row = { setup: "coiled", below_high_pct: 4.63, bars_since_high: 19, vs_sma_slow_pct: 8.25, change_pct: -1.62, rsi: 56.1, turnover: 3860707 };
  assert.deepEqual(BB.figures(row, p, "asx", "1wk"), ["4.6% under its 60-week high, set 19 weeks ago",
    "8.3% above its 50-week average", "Weekly RSI 56", "A$3.9M traded a day"]);
  assert.equal(BB.figures(Object.assign({}, row, { setup: "retest", bars_since_high: 1 }), p, "asx", "1wk")[0],
    "New 60-week high 1 week ago, now 4.6% under it");
  assert.deepEqual(BB.stats(row, p, "asx", "1wk"), [["Under 60w high", "4.6%"], ["Since high", "19 weeks"], ["vs 50w average", "+8.3%"],
    ["5-week change", "\u22121.6%"], ["Weekly RSI", "56"], ["Traded a day", "A$3.9M"]]);
  assert.equal(BB.stats(Object.assign({}, row, { bars_since_high: 1 }), p, "asx", "1wk")[1][1], "1 week");
  // nothing on the weekly list counts in days but what a share trades, which is a day's on both
  const weekly = [BB.setupSentence("coiled", p, "1wk"), BB.setupSentence("retest", p, "1wk"),
    ...BB.figures(row, p, "asx", "1wk").slice(0, 3), ...BB.stats(row, p, "asx", "1wk").slice(0, 5).map((t) => t.join(" "))].join(" | ");
  assert.ok(!/\bdays?\b|\bdaily\b|today|\d+d\b/i.test(weekly), weekly);
  // the daily list, with its timeframe named, with none, and with one this page has no words for
  for (const tf of ["1d", undefined, null, "", "4h", "__proto__"]) {
    assert.equal(BB.setupSentence("coiled", p, tf), BB.setupSentence("coiled", p), String(tf));
    assert.equal(BB.setupSentence("retest", p, tf), BB.setupSentence("retest", p), String(tf));
    assert.deepEqual(BB.figures(row, p, "asx", tf), BB.figures(row, p, "asx"), String(tf));
    assert.deepEqual(BB.stats(row, p, "asx", tf), BB.stats(row, p, "asx"), String(tf));
  }
  assert.ok(BB.setupSentence("coiled", p).includes("60-day range") && BB.stats(row, p, "asx")[1][1] === "19 days");
  // the page hands the file's own timeframe to all three
  assert.match(SRC, /setupSentence\(state\.setup, state\.data && state\.data\.params,\s*state\.data && state\.data\.timeframe\)/);
  assert.match(SRC, /figures\(r, params, market, tf\)/);
  assert.match(SRC, /stats\(r, params, market, tf\)/);
});
test("the weekly fold says what a weekly candle is, that trading is still counted in days, and the history it needs", () => {
  const items = BB.meaningItems(ASX_W, "asx"), t = textOf(items);
  assert.equal(items[0][0], "Weeks");
  assert.match(items[0][1], /^This is the weekly list: the same rules and the same numbers as the daily one, counted in weekly candles\./);
  assert.match(items[0][1], /the newest is the week so far until its last session is in\.$/);
  for (const w of ["60-week high", "50-week average", "5-week change", "Weekly RSI", "the last 60 weeks", "the last 14 weeks' movement"]) assert.ok(t.includes(w), w);
  assert.ok(t.includes("Traded a day: Counted in days on the weekly list too. The average value of shares traded a day over the last 20 days."), t);
  assert.ok(t.includes("History: A name needs 120 weekly candles, about 2.3 years of prices, so a newer listing can be on the daily list and not on this one."), t);
  assert.ok(/A\$300k a day is left out/.test(t));
  assert.ok(t.includes("18 short history"), "what was left out first, in counts, the short histories among them");
  // the history line follows the file's own number
  const moved = clone(ASX_W); moved.params.min_bars = 156;
  assert.ok(textOf(BB.meaningItems(moved, "asx")).includes("needs 156 weekly candles, about 3 years of prices"));
  // the daily fold is the daily fold: no weekly word in it
  const d = textOf(BB.meaningItems(ASX, "asx"));
  assert.ok(!/week(ly)? (list|candle|RSI)|Weeks:|History:/.test(d), d);
  assert.ok(d.startsWith("Days: Trading days: one for each daily price, so a week is 5."));
});
test("the coverage line says weekly bars, and that the newest one is the week so far while it is", () => {
  const line = BB.coverage(ASX_W).line;
  assert.equal(line, "434 of 645 names made the first cut, weekly bars to Thu 23 Jul, the week so far");
  const done = Object.assign(clone(ASX_W), { week_closed: true });
  assert.equal(BB.coverage(done).line, "434 of 645 names made the first cut, weekly bars to Thu 23 Jul");
  for (const unknown of [null, undefined, "false", 0]) {
    assert.ok(!BB.coverage(Object.assign(clone(ASX_W), { week_closed: unknown })).line.includes("week so far"), `only the file's own false: ${unknown}`);
  }
  assert.ok(!BB.coverage(Object.assign(clone(ASX), { week_closed: false })).line.includes("week"), "the daily line never speaks of a week");
});
test("a weekly chart says W Weekly, counts its candles in weeks, and tags the 60-week high", () => {
  const rows = BB.rowsFor(ASX_W.results, "coiled", "asx", {}, ASX_W.timeframe);
  const html = BB.listHTML(rows, "asx", ASX_W.params, ASX_W_CH, "ok", ASX_W.timeframe);
  assert.equal((html.match(/<span class="bb-tf"><b>W<\/b>Weekly<\/span>/g) || []).length, rows.length, "one W badge a chart");
  assert.ok(!html.includes("<b>D</b>Daily"));
  const s = BB.seriesFor(ASX_W_CH, rows[0]);
  assert.ok(html.includes(`<span class="bb-x-n">${s.c.length} weeks to ${BB.dayLabel(s.end)}</span>`));
  assert.ok(html.includes(`<small>${ASX_W.params.range_len}W high</small>`) && !/<small>\d+D high<\/small>/.test(html));
  assert.ok(/<li><span>Under 60w high<\/span>/.test(html) && /<li><span>Weekly RSI<\/span>/.test(html));
  const key = BB.legendHTML(ASX_W_CH.smas, ASX_W.timeframe, ASX_W.params.range_len);
  assert.ok(key.includes(">W</i>Weekly candles") && key.includes("20-week average") && key.includes("50-week average") &&
    key.includes("60-week closing high") && !/-day/.test(key), key);
  // the daily chart's tag is the daily one, as it was
  const d = BB.rowsFor(ASX.results, "coiled", "asx", {});
  assert.ok(BB.listHTML(d, "asx", ASX.params, ASX_CH, "ok", ASX.timeframe).includes(`<small>${ASX.params.range_len}D high</small>`));
  // every weekly row draws: its bars are in the weekly file, ending on its own bar
  ASX_W.results.forEach((r) => assert.ok(BB.seriesFor(ASX_W_CH, r), r.symbol));
  // and the DAILY bars are never drawn under a weekly row: not by their stamp, and not when the stamps are equal
  assert.equal(BB.chartsState("ok", ASX_CH, ASX_W), "wait");
  const twin = (doc, tf) => Object.assign(clone(doc), { generated_at: ASX_W.generated_at }, tf === undefined ? {} : { timeframe: tf });
  assert.equal(BB.chartsState("ok", twin(ASX_CH, "1d"), ASX_W), "wait", "bars that say they are daily");
  assert.equal(BB.chartsState("ok", twin(ASX_W_CH, "1wk"), twin(ASX, "1d")), "wait", "and the other way round");
  assert.equal(BB.chartsState("ok", ASX_W_CH, ASX_W), "ok");
  assert.ok(!("timeframe" in ASX_CH) && BB.chartsState("ok", ASX_CH, ASX) === "ok", "a bars file from before the weekly list says nothing: it still draws");
});
test("\"Not this one\" hides a name on the timeframe it was judged on, and only there", () => {
  assert.equal(BB.hiddenKey("asx", "bhp"), "asx:BHP");
  assert.equal(BB.hiddenKey("asx", "bhp", "1d"), "asx:BHP", "the daily key is what it always was");
  assert.equal(BB.hiddenKey("asx", "bhp", "1wk"), "asx:BHP:w");
  assert.equal(BB.hiddenKey("asx", "bhp", "4h"), "asx:BHP", "a timeframe with no list of its own hides nothing new");
  const row = ASX_W.results.find((r) => r.setup === "coiled");
  const weekly = BB.withHidden({}, "asx", row, "2026-12-29T06:00:00.000Z", "1wk");
  assert.deepEqual(Object.keys(weekly), [`asx:${row.symbol}:w`]);
  assert.equal(weekly[`asx:${row.symbol}:w`].timeframe, "1wk", "its figures count in weeks, and the entry says so");
  assert.equal(weekly[`asx:${row.symbol}:w`].bars_since_high, row.bars_since_high);
  const daily = BB.withHidden({}, "asx", row, "2026-12-29T06:00:00.000Z", "1d");
  assert.deepEqual(Object.keys(daily), [`asx:${row.symbol}`]);
  assert.ok(!("timeframe" in daily[`asx:${row.symbol}`]), "a daily entry is stored as it always was");
  assert.deepEqual(BB.withHidden({}, "asx", row, "2026-12-29T06:00:00.000Z"), daily);
  // hidden on Weekly: gone from both weekly lists, still on the daily ones; and the other way round
  const both = clone(ASX_W.results);
  both.push(Object.assign({}, row, { setup: "retest" }));
  for (const setup of ["coiled", "retest"]) {
    assert.ok(!BB.rowsFor(both, setup, "asx", weekly, "1wk").some((r) => r.symbol === row.symbol), `weekly ${setup}`);
    assert.ok(BB.rowsFor(both, setup, "asx", weekly, "1d").some((r) => r.symbol === row.symbol), `daily ${setup}`);
    assert.ok(BB.rowsFor(both, setup, "asx", weekly).some((r) => r.symbol === row.symbol), `no timeframe ${setup}`);
    assert.ok(BB.rowsFor(both, setup, "asx", daily, "1wk").some((r) => r.symbol === row.symbol), `hidden on daily, weekly ${setup}`);
    assert.ok(!BB.rowsFor(both, setup, "asx", daily, "1d").some((r) => r.symbol === row.symbol));
  }
  // the counts on the pills read the payload's own timeframe
  const n = ASX_W.results.filter((r) => r.setup === "coiled").length;
  assert.equal(BB.countsFor(ASX_W, "asx", weekly).coiled, n - 1);
  assert.equal(BB.countsFor(ASX_W, "asx", daily).coiled, n, "a daily hide takes nothing off the weekly count");
  assert.equal(BB.countsFor(Object.assign(clone(ASX_W), { timeframe: "1d" }), "asx", weekly).coiled, n);
  // saved and read back like any other; the foot says which candles, and Put back takes the right key
  const s = memStore();
  const two = Object.assign({}, weekly, BB.withHidden({}, "asx", row, "2026-12-28T06:00:00.000Z", "1d"));
  assert.equal(BB.writeHidden(s, two), true);
  assert.deepEqual(BB.readHidden(s), two);
  const list = BB.hiddenList(two);
  assert.deepEqual(list.map((x) => [x.market, x.symbol, x.weekly]), [["asx", row.symbol, true], ["asx", row.symbol, false]]);
  const html = BB.hiddenHTML(two);
  assert.ok(html.includes(`<b>${row.symbol}</b>`) && !html.includes(`${row.symbol}:w</b>`), "the ticker is shown without the mark");
  assert.ok(html.includes("Weekly \u00b7 Still coiled, hidden Tue 29 Dec") && html.includes(`<span class="bb-hid-what">Still coiled, hidden Mon 28 Dec`), html);
  assert.ok(html.includes(`data-back="asx:${row.symbol}:w"`) && html.includes(`data-back="asx:${row.symbol}"`));
  const foot = fakePage();
  pageFn(["renderHidden"], { state: { hidden: two, saved: true }, $: foot.$, hiddenHTML: BB.hiddenHTML }).renderHidden();
  assert.equal(foot.els["bb-hid-n"].textContent, "2", "the foot counts the names hidden on both");
  assert.deepEqual(Object.keys(BB.withoutHidden(two, `asx:${row.symbol}:w`)), [`asx:${row.symbol}`], "put the weekly one back: the daily one stays hidden");
  // a ticker is never mistaken for the mark
  assert.deepEqual(BB.hiddenList({ "asx:W": { setup: "coiled" } }).map((x) => [x.symbol, x.weekly]), [["W", false]]);
  assert.deepEqual(BB.hiddenList({ "asx:W:w": { setup: "coiled" } }).map((x) => [x.symbol, x.weekly]), [["W", true]]);
  // the page hides with the timeframe of the list in hand, and says what the button covers
  assert.match(SRC, /setHidden\(withHidden\(state\.hidden, state\.market, row, new Date\(\)\.toISOString\(\), state\.data\.timeframe\)\)/);
  assert.match(HTML, /hides a name from both lists of the candles you are on: one hidden on Daily is still on Weekly\./);
});
test("the list on screen is painted off the file's own timeframe: its hidden names, its words, its links", () => {
  const row = ASX_W.results.find((r) => r.setup === "coiled");
  const paint = (state) => {
    const page = fakePage();
    const { renderList } = pageFn(["renderList"], { state, $: (id) => (id === "bb-retry" ? null : page.$(id)), obj: (x) => (x && typeof x === "object" ? x : {}),
      rowsFor: BB.rowsFor, filed: BB.filed, chartsState: BB.chartsState, listHTML: BB.listHTML, legendHTML: BB.legendHTML, jumpHTML: BB.jumpHTML,
      emptyHTML: () => "EMPTY", load() {} });
    renderList();
    return page.els;
  };
  const st = (hidden) => ({ market: "asx", setup: "coiled", tf: "1wk", data: ASX_W, charts: ASX_W_CH, chartsStatus: "ok", hidden });
  const n = ASX_W.results.filter((r) => r.setup === "coiled").length;
  const cards = (els) => (els["bb-list"].innerHTML.match(/data-hide="/g) || []).length;
  const holds = (els) => els["bb-list"].innerHTML.includes(`data-hide="${row.symbol}"`);
  let els = paint(st({}));
  assert.equal(cards(els), n);
  assert.ok(/Weekly candles/.test(els["bb-legend"].innerHTML) && els["bb-list"].innerHTML.includes("&amp;tf=1W"));
  els = paint(st(BB.withHidden({}, "asx", row, "2026-12-29T06:00:00.000Z", "1wk")));
  assert.deepEqual([cards(els), holds(els)], [n - 1, false], "hidden on Weekly: off the weekly list");
  els = paint(st(BB.withHidden({}, "asx", row, "2026-12-29T06:00:00.000Z", "1d")));
  assert.deepEqual([cards(els), holds(els)], [n, true], "hidden on Daily: still on the weekly list");
  // the switch is pressed while the old list is still up: what is painted stays the file's own
  const turning = st({}); turning.tf = "1d";
  assert.ok(/Weekly candles/.test(paint(turning)["bb-legend"].innerHTML));
});
test("a weekly row opens the full chart on Weekly; a daily row's link is what it was", () => {
  assert.equal(BB.chartHref("asx", "BHP", "1wk"), "chart.html?s=BHP&m=asx&src=bestbuys&tf=1W");
  for (const tf of ["1d", undefined, null, "", "4h", "1w", "__proto__"]) {
    assert.equal(BB.chartHref("asx", "BHP", tf), "chart.html?s=BHP&m=asx&src=bestbuys", String(tf));
  }
  const rows = BB.rowsFor(ASX_W.results, "retest", "asx", {}, "1wk");
  const html = BB.listHTML(rows, "asx", ASX_W.params, ASX_W_CH, "ok", ASX_W.timeframe);
  const hrefs = [...html.matchAll(/href="(chart\.html\?[^"]+)"/g)].map((m) => m[1]);
  assert.equal(hrefs.length, rows.length * 2, "the ticker and the chart of every row");
  hrefs.forEach((h) => assert.match(h, /^chart\.html\?s=[A-Z0-9.%-]+&amp;m=asx&amp;src=bestbuys&amp;tf=1W$/));
  // the list keeps its place by the link up to `src` (js/util.js stemOf): the same row on either timeframe
  const stemLine = /const stemOf = (\(href\) => .*);/.exec(fs.readFileSync(path.join(__dirname, "..", "public", "js", "util.js"), "utf8"));
  assert.ok(stemLine, "util.js no longer has stemOf on one line");
  const stem = new Function(`return ${stemLine[1]};`)();
  assert.equal(stem(BB.chartHref("asx", "BHP", "1wk")), BB.chartHref("asx", "BHP", "1d"));
  // the chart page: `tf` names one of ITS timeframes, is taken only when this chart has it, else its own default
  const names = /const TF_ORDER = (\[[^\]]*\]);/.exec(CHART);
  assert.ok(names && Object.values(BB.CHART_TF).every((k) => JSON.parse(names[1]).includes(k)), "the chart has a timeframe of that name");
  const lineOf = (head) => { const at = CHART.indexOf(head); assert.ok(at > 0, `chart.js has no "${head}"`); return CHART.slice(at, CHART.indexOf("\n", at)); };
  const pick = [lineOf("const TF_ORDER = "), lineOf("const askedTF = "), lineOf("let curTF = ")].join("\n");
  const opened = (search, available, def) => new Function("params", "available", "tfs", "d", pick + "\nreturn curTF;")(
    new URLSearchParams(search), available, Object.fromEntries(available.map((k) => [k, {}])), { default_tf: def });
  // and that pick is what is first DRAWN: the buttons are lit off curTF before the candles are, so a chart
  // could light W and draw days (review, 29 Dec 2026: nothing noticed)
  assert.equal((CHART.match(/selectTF\(b\.dataset\.tf\)\)\);\s*applyTF\(curTF\);/g) || []).length, 1, "the first paint is the timeframe picked");
  assert.equal(opened("s=BHP&m=asx&src=bestbuys&tf=1W", ["4H", "1D", "3D", "1W"], "1D"), "1W");
  assert.equal(opened("s=BHP&m=asx&src=bestbuys&tf=1w", ["1D", "1W"], "1D"), "1W", "any letter case");
  assert.equal(opened("s=BHP&m=asx&src=bestbuys", ["4H", "1D", "3D", "1W"], "1D"), "1D", "no tf: the chart's own default, as before");
  assert.equal(opened("s=BHP&m=asx&tf=1W", ["1D", "3D"], "1D"), "1D", "this chart has no weekly view: its default");
  assert.equal(opened("s=BHP&m=asx&tf=__proto__", ["1D", "1W"], "1D"), "1D");
  assert.equal(opened("s=BHP&m=asx&tf=constructor", ["1D", "1W"], "1D"), "1D");
  assert.equal(opened("s=BHP&m=asx&tf=5Y", ["1H"], "1D"), "1H", "no default either: the first it has");
  assert.match(CHART, /if \(wk\.length >= 6\) d\.timeframes\["1W"\] = barsToVivekTF\(wk\);/, "a plain chart always builds its weekly view");
  // the Share link hands a weekly chart over as a weekly one
  const share = (search, shownTF = "") => new Function("params", "market", "symbol", "mode", "location", "shownTF",
    lineOf("const TF_ORDER = ") + "\n" + lineOf("const askedTF = ") + "\n" + chartFn("canonicalURL") + "\nreturn canonicalURL();")(
    new URLSearchParams(search), "asx", "BHP", "vivek", { origin: "https://x", pathname: "/chart" }, shownTF);
  assert.equal(share("s=BHP&m=asx&src=bestbuys&tf=1W"), "https://x/chart?m=asx&s=BHP&src=bestbuys&tf=1W");
  assert.equal(share("s=BHP&m=asx&src=bestbuys&tf=1w"), "https://x/chart?m=asx&s=BHP&src=bestbuys&tf=1W", "written the way the list reads it");
  assert.equal(share("s=BHP&m=asx&src=bestbuys&tf=nope"), "https://x/chart?m=asx&s=BHP&src=bestbuys");
  assert.equal(share("s=BHP&m=asx&src=bestbuys&flt=a~b"), "https://x/chart?m=asx&s=BHP&src=bestbuys", "a daily chart's link is what it was");
  // the one on SCREEN, when he has pressed another since
  assert.equal(share("s=BHP&m=asx&src=bestbuys&tf=1W", "1W"), "https://x/chart?m=asx&s=BHP&src=bestbuys&tf=1W");
  assert.equal(share("s=BHP&m=asx&src=bestbuys&tf=1W", "1D"), "https://x/chart?m=asx&s=BHP&src=bestbuys&tf=1D");
  assert.equal(share("s=BHP&m=asx&src=bestbuys", "3D"), "https://x/chart?m=asx&s=BHP&src=bestbuys", "a chart nobody asked one of: as it was");
  assert.match(CHART, /curTF = key;\s*renderTfVenue\(d, key\);\s*shownTF = key;/, "every timeframe drawn is the one on screen");
});
test("the heading and the empty states say when the list is the weekly one", () => {
  const page = fakePage();
  const state = { loading: false, data: ASX_W, market: "asx", hidden: {}, tf: "1wk" };
  const { renderHead } = pageFn(["renderHead"], { state, $: page.$, countsFor: BB.countsFor, coverage: BB.coverage,
    isWeekly: BB.isWeekly, staleOf: () => null, fmtMelb: (x) => String(x) });
  renderHead();
  assert.equal(page.els["bb-title"].textContent, `BEST BUYS · WEEKLY · ${ASX_W.results.length} names`);
  assert.equal(page.els["bb-sub"].textContent, BB.coverage(ASX_W).line);
  state.data = ASX; renderHead();
  assert.equal(page.els["bb-title"].textContent, `BEST BUYS · ${ASX.results.length} names`, "the daily heading is what it was");
  // an old list: the words are under the switches, and the stamp beside the title says it in amber
  const head = (stale) => { const pg = fakePage(); pageFn(["renderHead"], { state, $: pg.$, countsFor: BB.countsFor, coverage: BB.coverage,
    isWeekly: BB.isWeekly, staleOf: () => stale, fmtMelb: (x) => String(x) }).renderHead(); return pg.els; };
  const old = head("last run Tue");
  assert.ok(old["bb-stamp"].has.has("is-old") && /^⚠ OLD LIST: last run Tue · /.test(old["bb-sub"].textContent));
  assert.ok(!head(null)["bb-stamp"].has.has("is-old"));
  assert.match(CSS, /\.bb-stamp\.is-old \{ color: var\(--amber\); \}/);
  assert.match(CSS, /\.bb-cov:has\(> #bb-sub:empty\) \.deck-dot \{ visibility: hidden; \}/, "and with no words beside it there is no lone dot");
  // the empty states
  const scope = (st) => ({ state: st, esc: PM.esc, isWeekly: BB.isWeekly, loadFailKind: PM.loadFailKind, retryHTML: PM.retryHTML });
  const empty = (st) => pageFn(["emptyHTML"], scope(st)).emptyHTML().replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  const gone = Object.assign(new Error("HTTP 404"), { status: 404 });
  assert.equal(empty({ market: "asx", tf: "1wk", loading: false, err: gone, setup: "coiled" }),
    "No weekly ASX list yet. The first one is written after the next close.");
  assert.equal(empty({ market: "nasdaq", tf: "1d", loading: false, err: gone, setup: "coiled" }),
    "No NASDAQ list yet. The first one is written after the next close.");
  assert.equal(empty({ market: "asx", tf: "1wk", loading: false, err: null, setup: "coiled", data: { results: [] } }), "Nothing fits on weekly candles today.");
  assert.equal(empty({ market: "asx", tf: "1d", loading: false, err: null, setup: "coiled", data: { results: [] } }), "Nothing fits today.");
  assert.match(empty({ market: "asx", tf: "1wk", loading: false, err: new Error("net"), setup: "coiled" }), /^Could not load the weekly ASX list\./);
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
test("the list in view is a filled pill, the same colour for both lists", () => {
  const body = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  const on = body.match(/#bb-toggle \.fpill\.is-active \{[^}]*\}/);
  assert.ok(on, "the pressed pill has its own rule");
  assert.match(on[0], /background: var\(--blue\)/);
  assert.match(on[0], /color: var\(--text\)/);
  assert.ok(!/\[data-setup/.test(body), "no colour per list: neither is ranked over the other");
});
test("the page is built like the other lens pages", () => {
  assert.match(HTML, /<title>BEST BUYS — Vivek 5\.0<\/title>/);
  assert.match(HTML, /<meta name="theme-color" content="#10141b" \/>/);
  assert.match(HTML, /<span class="brand-sub">BEST BUYS<\/span>/);
  const mk = HTML.slice(HTML.indexOf('id="bb-market"'), HTML.indexOf('id="site-nav"'));
  assert.deepEqual([...mk.matchAll(/data-market="(\w+)"/g)].map((m) => m[1]), ["asx", "nasdaq"]);
  assert.match(HTML, /<\/header>\s*<script src="js\/clocks\.js\?v=\d+"><\/script>/);
  const order = ["js/telemetry.js?v=", "css/styles.css?v=", "css/best-buys.css?v=7", "js/util.js?v=", "js/sector-label.js?v=", "js/nav.js?v=",
    "js/phasemap-shared.js?v=", "js/best-buys.js?v=7"].map((s) => HTML.indexOf(s));
  assert.ok(order.every((x, i) => x > 0 && (i === 0 || x > order[i - 1])), `load order ${order}`);
  assert.ok(SRC.startsWith("/* js/best-buys.js?v=7 */\n"));
  assert.ok(CSS.startsWith("/* css/best-buys.css?v=7 */\n"));
  for (const id of ["bb-title", "bb-stamp", "bb-dot", "bb-sub", "bb-cover", "bb-toggle", "bb-what", "bb-meaning",
    "bb-legend", "bb-list", "bb-hid-n", "bb-hid-body", "bb-copy", "bb-copy-box", "bb-unsaved", "bb-size", "bb-jump", "bb-tf"]) {
    assert.equal((HTML.match(new RegExp(`id="${id}"`, "g")) || []).length, 1, id);
    assert.ok(SRC.includes(`$("${id}")`), `the script fills #${id}`);
  }
  assert.ok(!/id="reload-btn"|scan-btn/.test(HTML), "no SCAN button");
  assert.equal((SRC.match(/VivekUtil\.keepPlace\(/g) || []).length, 1);
  const first = SRC.indexOf("load(state.market, state.tf);\n  }");
  assert.ok(first > 0 && SRC.indexOf("VivekUtil.keepPlace(") < first, "before the first paint");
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

// ── the tests that wait on the page's own async functions ───────────────────
const flush = async () => { for (let i = 0; i < 40; i++) await new Promise((r) => setImmediate(r)); };
async function testAsync(name, fn) {
  try { await fn(); console.log(`  ok  ${name}`); passed++; }
  catch (e) {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("best_buys.test.js"));
    console.error(`  FAIL  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  }
}

// copyHidden with a clipboard that works or refuses, beside the real renderHidden.
function copyRig(clipboardWorks) {
  const page = fakePage({ "bb-copy-box": { value: "", hidden: true, focus() { this.focused = true; }, select() { this.selected = true; } } });
  const state = { hidden: BB.withHidden({}, "asx", ASX.results[0], "2026-12-26T06:00:00.000Z"), saved: true };
  const wrote = [], timers = [];
  const navigator = { clipboard: { writeText: async (t) => { if (!clipboardWorks.now) throw new Error("denied"); wrote.push(t); } } };
  const fns = pageFn(["renderHidden", "copyHidden"], { state, $: page.$, hiddenHTML: BB.hiddenHTML, navigator,
    setTimeout: (fn) => { timers.push(fn); return timers.length; } });
  return Object.assign({ page, state, wrote, timers, box: page.els["bb-copy-box"], btn: { textContent: "Copy the list" } }, fns);
}

// load() and loadCharts() as shipped, sharing one scope (and one `rereadFor`),
// over a fetch that answers from a script: `lists` and `bars` are what the
// site serves on each successive read (the last one repeats).
function loadRig({ lists, bars, market = "asx", tf = "1d" }) {
  const state = { market, tf, setup: "coiled", data: null, err: null, loading: true, charts: null, chartsStatus: "loading",
    chartTries: 0, chartTimer: 0, hidden: {}, saved: true, gen: 0, ctrl: null };
  const log = [], timers = [], painted = [];
  const next = (queue, n) => queue[Math.min(n, queue.length - 1)];
  const seen = { list: 0, bars: 0 };
  const fetchTimeout = async (url) => {
    const kind = /_charts\.json$/.test(url) ? "bars" : "list";
    log.push(`${kind} ${url.replace("data/best_buys/", "")}`);
    if (log.length > 60) throw new Error("the page never stops fetching");
    const body = next(kind === "bars" ? bars : lists, seen[kind]++);
    return { ok: body != null, status: body == null ? 404 : 200, json: async () => clone(body) };
  };
  const at = SRC.indexOf("  async function load(");
  const end = SRC.indexOf("/* ---- chrome");
  assert.ok(at > 0 && end > at, "best-buys.js no longer has load() and loadCharts() before its chrome block");
  const scope = { state, fetchTimeout, listUrl: BB.listUrl, chartsUrl: BB.chartsUrl, fileTag: BB.fileTag, chartsState: BB.chartsState, obj: BB.obj,
    CHART_MAX_TRIES: BB.CHART_MAX_TRIES, CHART_RETRY_MS: BB.CHART_RETRY_MS,
    render: () => painted.push(state.loading ? "loading" : state.data ? `list ${state.data.generated_at}` : "no list"),
    renderList: () => painted.push(`bars ${BB.chartsState(state.chartsStatus, state.charts, state.data)}`),
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, clearTimeout: () => {},
    AbortController: undefined };
  const fns = new Function(...Object.keys(scope), SRC.slice(at, end) + "\nreturn { load, loadCharts };")(...Object.values(scope));
  const reads = (kind) => log.filter((l) => l.startsWith(kind)).length;
  // Fire every retry timer the page sets, until it sets no more.
  const runTimers = async () => {
    let fired = 0;
    while (timers.length) { timers.shift().fn(); fired++; await flush(); assert.ok(fired < 40, "the bars are retried without end"); }
    return fired;
  };
  return Object.assign({ state, log, timers, painted, reads, runTimers }, fns);
}
const stamped = (doc, generated_at) => Object.assign(clone(doc), { generated_at });
const OLD = "2026-07-23T06:50:11+00:00", NEW = "2026-07-24T06:50:09+00:00", NEWER = "2026-07-27T06:50:30+00:00";

(async () => {
  console.log("\n-- the head while a list loads --");
  await testAsync("a load clears the last market's line and note at once, and the new list writes its own", async () => {
    const page = fakePage();
    const lame = clone(ASX); lame.summary.downloaded = 600;                 // a note under the line
    const state = { loading: false, data: lame, market: "asx", hidden: {} };
    const { renderHead } = pageFn(["renderHead"], { state, $: page.$, countsFor: BB.countsFor, coverage: BB.coverage,
      isWeekly: BB.isWeekly, staleOf: () => null, fmtMelb: (x) => String(x) });
    renderHead();
    const { "bb-sub": sub, "bb-cover": cover, "bb-title": title, "bb-stamp": stamp } = page.els;
    assert.equal(sub.textContent, "200 of 638 names made the first cut, bars to Thu 23 Jul");
    assert.match(cover.textContent, /^38 of 638 names returned no daily prices/);
    assert.equal(cover.hidden, false);
    assert.ok(stamp.textContent.startsWith("scanned "));
    // NASDAQ is pressed: the ASX line must not sit under the NASDAQ button while it loads
    Object.assign(state, { loading: true, data: null, market: "nasdaq" });
    renderHead();
    assert.equal(title.textContent, "BEST BUYS · loading…");
    assert.deepEqual([sub.textContent, cover.textContent, cover.hidden, stamp.textContent, stamp.title], ["", "", true, "", ""]);
    // a slip that keeps the old list in hand while loading still shows none of it
    Object.assign(state, { loading: false, data: lame }); renderHead();
    Object.assign(state, { loading: true }); renderHead();
    assert.deepEqual([sub.textContent, cover.textContent, cover.hidden], ["", "", true]);
    // the reply: its own line; a failed read: none
    Object.assign(state, { loading: false, data: NAS }); renderHead();
    assert.equal(sub.textContent, BB.coverage(NAS).line);
    assert.ok(sub.textContent && !sub.textContent.includes("638"));
    Object.assign(state, { loading: false, data: null }); renderHead();
    assert.deepEqual([title.textContent, sub.textContent, cover.hidden], ["BEST BUYS · no list", "", true]);
  });

  console.log("\n-- copying the hidden list --");
  await testAsync("a clipboard that refuses opens the box with the list; one that works shuts and empties it", async () => {
    const works = { now: false };
    const rig = copyRig(works);
    rig.renderHidden();
    assert.equal(rig.box.hidden, true);
    await rig.copyHidden(rig.btn);
    assert.equal(rig.box.hidden, false);
    assert.equal(rig.box.value, JSON.stringify(rig.state.hidden, null, 2));
    assert.ok(rig.box.focused && rig.box.selected, "ready to copy by hand");
    assert.equal(rig.btn.textContent, "Select and copy the text below");
    // another name hidden while the box is open: the box is the list of now
    rig.state.hidden = BB.withHidden(rig.state.hidden, "nasdaq", NAS.results[0], "2026-12-26T06:05:00.000Z");
    rig.renderHidden();
    assert.equal(rig.box.value, JSON.stringify(rig.state.hidden, null, 2));
    // the clipboard works the next time: the box is not left open with the text in it
    works.now = true;
    await rig.copyHidden(rig.btn);
    assert.deepEqual(rig.wrote, [JSON.stringify(rig.state.hidden, null, 2)]);
    assert.deepEqual([rig.box.hidden, rig.box.value], [true, ""]);
    assert.equal(rig.btn.textContent, "Copied");
    rig.timers.forEach((fn) => fn());
    assert.equal(rig.btn.textContent, "Copy the list");
    // a working clipboard from the start never opens it
    const fine = copyRig({ now: true });
    await fine.copyHidden(fine.btn);
    assert.deepEqual([fine.box.hidden, fine.box.value, fine.box.focused], [true, "", undefined]);
  });

  console.log("\n-- bars from another run --");
  await testAsync("bars from a NEWER run than the list: the list is read again, and the new one is drawn", async () => {
    // a cached old list beside the new run's bars
    const rig = loadRig({ lists: [stamped(ASX, OLD), stamped(ASX, NEW)], bars: [stamped(ASX_CH, NEW)] });
    rig.load("asx", "1d"); await flush();
    assert.deepEqual(rig.log, ["list asx.json", "bars asx_charts.json", "list asx.json", "bars asx_charts.json"]);
    assert.equal(rig.state.data.generated_at, NEW, "the list in hand is the new one");
    assert.equal(BB.chartsState(rig.state.chartsStatus, rig.state.charts, rig.state.data), "ok");
    assert.equal(rig.painted[rig.painted.length - 1], "bars ok");
    assert.equal(rig.timers.length, 0, "nothing left to wait for");
    assert.equal(rig.state.loading, false);
  });
  await testAsync("it is read again ONCE for a pair of stamps: a list that stays old cannot loop", async () => {
    const rig = loadRig({ lists: [stamped(ASX, OLD)], bars: [stamped(ASX_CH, NEW)] });
    rig.load("asx", "1d"); await flush();
    assert.equal(rig.reads("list"), 2, "the first read and one re-read");
    assert.equal(rig.reads("bars"), 2);
    assert.equal(rig.timers.length, 1, "after that only the bars are tried again");
    assert.equal(rig.timers[0].ms, BB.CHART_RETRY_MS);
    assert.equal(rig.state.data.generated_at, OLD);
    assert.equal(rig.state.loading, false, "the old list is on the page, with dashed boxes");
    assert.equal(rig.painted[rig.painted.length - 1], "bars wait");
    const fired = await rig.runTimers();
    assert.equal(fired, BB.CHART_MAX_TRIES - 1, "the bars' retries end");
    assert.equal(rig.reads("list"), 2, "and no retry reads the list a third time");
    assert.equal(rig.reads("bars"), 2 + fired);
    // pressing the same market again later: the same pair is still remembered
    rig.load("asx", "1d"); await flush();
    assert.equal(rig.reads("list"), 3, "one read for the press, no re-read on top");
    assert.ok(/let rereadFor = "";/.test(SRC) && !/Object\.assign\(state, \{[^}]*rereadFor/.test(SRC) && !/state\.rereadFor/.test(SRC),
      "the memory lives outside state, which every load resets");
  });
  await testAsync("a later run still out of step is a new pair, and gets its own one re-read", async () => {
    const rig = loadRig({ lists: [stamped(ASX, OLD), stamped(ASX, OLD), stamped(ASX, NEW)],
      bars: [stamped(ASX_CH, NEW), stamped(ASX_CH, NEW), stamped(ASX_CH, NEWER)] });
    rig.load("asx", "1d"); await flush();
    assert.deepEqual([rig.reads("list"), rig.reads("bars")], [2, 2]);
    // the retry finds bars of a third run over a list that is still behind it
    rig.timers.shift().fn(); await flush();
    assert.equal(rig.reads("list"), 4, "old+newer re-read the list, then new+newer once more");
    assert.equal(rig.state.data.generated_at, NEW);
    await rig.runTimers();
    assert.equal(rig.reads("list"), 4);
    assert.ok(rig.log.length < 20, rig.log.length);
  });
  await testAsync("bars OLDER than the list, or a stamp that cannot be read, retry the bars only", async () => {
    for (const [listAt, barsAt] of [[NEW, OLD], [NEW, "soon"], ["soon", NEW], [undefined, NEW]]) {
      const rig = loadRig({ lists: [stamped(ASX, listAt)], bars: [stamped(ASX_CH, barsAt)] });
      rig.load("asx", "1d"); await flush();
      assert.deepEqual(rig.log, ["list asx.json", "bars asx_charts.json"], `${listAt} / ${barsAt}`);
      assert.equal(rig.timers.length, 1);
      await rig.runTimers();
      assert.equal(rig.reads("list"), 1, `${listAt} / ${barsAt}`);
      assert.equal(rig.reads("bars"), BB.CHART_MAX_TRIES);
    }
    // the bars turn up on a retry: drawn, and the waiting stops
    const late = loadRig({ lists: [stamped(ASX, NEW)], bars: [stamped(ASX_CH, OLD), stamped(ASX_CH, NEW)] });
    late.load("asx", "1d"); await flush();
    late.timers.shift().fn(); await flush();
    assert.deepEqual([late.reads("list"), late.reads("bars"), late.timers.length], [1, 2, 0]);
    assert.equal(late.painted[late.painted.length - 1], "bars ok");
    // no bars file at all: dashed boxes, no retry, no re-read
    const none = loadRig({ lists: [stamped(ASX, NEW)], bars: [null] });
    none.load("asx", "1d"); await flush();
    assert.deepEqual([none.log.length, none.timers.length, none.state.chartsStatus], [2, 0, "absent"]);
  });
  await testAsync("the weekly list is read from its own two files, and a reply for the list no longer picked is dropped", async () => {
    const wk = loadRig({ lists: [stamped(ASX_W, NEW)], bars: [stamped(ASX_W_CH, NEW)], tf: "1wk" });
    wk.load("asx", "1wk"); await flush();
    assert.deepEqual(wk.log, ["list asx_weekly.json", "bars asx_weekly_charts.json"]);
    assert.equal(wk.state.data.timeframe, "1wk");
    assert.equal(wk.painted[wk.painted.length - 1], "bars ok");
    // its bars are a run behind: the retry half a minute later asks for the WEEKLY bars again, and draws them
    const slow = loadRig({ lists: [stamped(ASX_W, NEW)], bars: [stamped(ASX_W_CH, OLD), stamped(ASX_W_CH, NEW)], tf: "1wk" });
    slow.load("asx", "1wk"); await flush();
    assert.equal(slow.timers[0].ms, BB.CHART_RETRY_MS);
    slow.timers.shift().fn(); await flush();
    assert.deepEqual(slow.log, ["list asx_weekly.json", "bars asx_weekly_charts.json", "bars asx_weekly_charts.json"]);
    assert.equal(slow.painted[slow.painted.length - 1], "bars ok");
    // Weekly is pressed while the daily read is out: the daily rows never land under it
    const rig = loadRig({ lists: [stamped(ASX, NEW)], bars: [stamped(ASX_CH, NEW)] });
    rig.load("asx", "1d");
    rig.state.tf = "1wk";
    await flush();
    assert.deepEqual(rig.log, ["list asx.json"], "the reply is dropped: no rows, no bars");
    assert.equal(rig.state.data, null);
    // ...and the same for the bars: the list landed, the switch was pressed before its bars did
    const late = loadRig({ lists: [stamped(ASX, NEW)], bars: [stamped(ASX_CH, NEW)] });
    late.loadCharts("asx", "1d", (late.state.gen = 1), () => ({}));
    late.state.tf = "1wk";
    await flush();
    assert.equal(late.state.charts, null, "daily bars are not kept for the weekly list");
    // one re-read a pair of stamps is counted per timeframe: the daily pair's does not use up the weekly pair's
    const both = loadRig({ lists: [stamped(ASX, OLD)], bars: [stamped(ASX_CH, NEW)] });
    both.load("asx", "1d"); await flush();
    assert.equal(both.reads("list"), 2);
    both.state.tf = "1wk";
    both.load("asx", "1wk"); await flush();
    assert.equal(both.reads("list"), 4, "the weekly files, out of step by the same two stamps, get their own one re-read");
    assert.deepEqual(both.log.slice(-2), ["list asx_weekly.json", "bars asx_weekly_charts.json"]);
  });
  await testAsync("a weekly row's full chart is drawn off the live history, with the saved candles standing in", async () => {
    // A name on the PhaseMap scan and not on the deck's is drawn from a saved file of 220 days: 46 weekly candles
    // under a small chart that shows 90 (review, 29 Dec 2026: 28 of the 80 ASX names that day).
    const days = (n) => Array.from({ length: n }, (_, i) => ({ time: i * 86400, open: 1, high: 1, low: 1, close: 1 }));
    const open = async ({ asked, saved = 220, live = 1500 }) => {
      const calls = [], got = {};
      const scope = { market: "asx", askedTF: asked, VIVEK_CRYPTO_SRC: null, VIVEK_CRYPTO_REF: null, cryptoSrcFor: () => null, isCryptoMarket: () => false,
        noDisclaimer: (x) => x, vivekCryptoBars: async () => [], yfTickerFor: (s) => s + ".AX", DAILY_RANGE: "25y",
        yahooBars: async (yf, range, interval) => { if (interval === "1h") return []; calls.push("live"); if (live == null) throw new Error("HTTP 502"); return days(live); },
        pmChartBars: async () => { calls.push("saved"); return days(saved); }, cryptoIdentityOk: () => true, barsToVivekTF: (bars) => ({ bars: bars.length }),
        bucketBars: (b, sec) => b.filter((x, i) => i % Math.round(sec / 86400) === 0), resampleWeekly: (b) => b.filter((x, i) => i % 5 === 4),
        renderPartialHistory() {}, renderDataHonesty() {}, DATA_META: { source: "yahoo" }, render: (d) => { got.drawn = d; }, fail: (m) => { got.failed = m; },
        chartFailMsg: (e) => e.message };
      new Function(...Object.keys(scope), chartFn("pmOnlyFallback") + "\nreturn pmOnlyFallback;")(...Object.values(scope))("CCP", { name: "Credit Corp" }, null);
      await flush();
      const t = (got.drawn || { timeframes: {} }).timeframes;
      return { calls, failed: got.failed, d: (t["1D"] || {}).bars, w: (t["1W"] || {}).bars };
    };
    assert.deepEqual(await open({ asked: "1W" }), { calls: ["live"], failed: undefined, d: 1500, w: 300 });
    assert.deepEqual(await open({ asked: "" }), { calls: ["saved"], failed: undefined, d: 220, w: 44 }, "a daily row's chart is drawn as it was");
    assert.deepEqual(await open({ asked: "1W", live: null }), { calls: ["live", "saved"], failed: undefined, d: 220, w: 44 }, "the feed is down: the saved candles");
    assert.deepEqual(await open({ asked: "1W", live: 3 }), { calls: ["live", "saved"], failed: undefined, d: 220, w: 44 }, "or has next to nothing");
    // neither: the page gives the feed's own answer, and has asked it once (a feed that hangs costs 25 seconds, not 50)
    assert.deepEqual(await open({ asked: "1W", live: null, saved: 0 }), { calls: ["live", "saved"], failed: "HTTP 502", d: undefined, w: undefined });
    assert.deepEqual(await open({ asked: "1W", live: 3, saved: 0 }), { calls: ["live", "saved"], failed: "thin", d: undefined, w: undefined });
    assert.deepEqual(await open({ asked: "", live: null, saved: 0 }), { calls: ["saved", "live"], failed: "HTTP 502", d: undefined, w: undefined }, "a daily row's: as it was");
  });
  await testAsync("a re-read never lands on a market that has been left", async () => {
    const rig = loadRig({ lists: [stamped(ASX, OLD)], bars: [stamped(ASX_CH, NEW)] });
    rig.load("asx", "1d");
    rig.state.market = "nasdaq";                      // pressed while the ASX read is out
    await flush();
    assert.deepEqual(rig.log, ["list asx.json"], "the reply is dropped: no bars, no re-read");
    assert.equal(rig.state.data, null);
  });

  console.log(`\nbest_buys.test.js: ${passed}/${passed + failed} passed`);
  process.exit(failed ? 1 : 0);
})();
