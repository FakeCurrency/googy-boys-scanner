#!/usr/bin/env node
/* Words that restate the bot's rules follow the rules file (2026-12-22).
 *
 * Cycle hc4-3 took the bot from four entry cells to three and added the
 * listed-product exclusion. The System page still said "four cells", listed
 * the 3D reclaim in three passages and had no row for the new rule; the status
 * sheet said "the A/A+ four-cell rules" and showed closes "of 30 ... readout
 * at the pre-registered count" for a cycle with no register line.
 *
 * Two things are run here, each from the SHIPPED file:
 *
 *   1. system.html's own rulebook hydrator, against the page's own data-r
 *      elements: one bot_rules.json fills the rule cell, the cells named in
 *      prose, the walk order, the day the rules started, the cycle tag and the product row, and a key the
 *      file does not carry leaves the static words (absent is not "allowed").
 *   2. status.js's sheet: the live cycle's closes are a count, with no target
 *      and no rule typed beside it.
 *
 * The static words themselves are held to scanner/config.py by
 * tests/test_rule_wording.py. Run with: node test/rule_wording.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const VivekUtil = require("./_vivek_util.js").loadUtil();   // the shipped helper: what each set of rules is called

const ROOT = path.resolve(__dirname, "..");
let passed = 0, failed = 0;
const PENDING = [];
function report(name, e) {
  if (!e) { console.log(`  ✓  ${name}`); passed++; return; }
  const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("rule_wording.test.js"));
  console.error(`  ✗  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
  failed++;
}
// An async test is queued and awaited in order before the summary prints.
function test(name, fn) {
  let r;
  try { r = fn(); } catch (e) { report(name, e); return; }
  if (r && typeof r.then === "function") PENDING.push(() => r.then(() => report(name), (e) => report(name, e)));
  else report(name);
}
function suite(name) { console.log(`\n── ${name} ──`); }

// ── 1. the System page's rulebook hydrator ──────────────────────────────────
suite("system.html: one rules file fills every place the cells are named");

const HTML = fs.readFileSync(path.join(ROOT, "public/system.html"), "utf8");

// The page's inline `(async () => { ... })();` that reads bot_rules.json,
// returned as a callable. Sliced by its own comment, so a rename is loud.
function hydrator(document, window) {
  const mark = HTML.indexOf("/* Hydrate the rulebook from bot_rules.json");
  assert.ok(mark > 0, "system.html no longer carries the rulebook hydrator where this suite looks");
  const start = HTML.indexOf("(async () => {", mark);
  const body = HTML.slice(start, HTML.indexOf("</script>", start));
  const close = body.lastIndexOf("})();");
  assert.ok(start > mark && close > 0, "could not slice the hydrator out of system.html");
  const noFetch = () => { throw new Error("the page fetched bot_rules.json itself instead of using VivekBook"); };
  return new Function("document", "window", "fetch", "VivekUtil", `return ${body.slice(0, close)}});`)(document, window, noFetch, VivekUtil);
}

// Every element the page marks for hydration, with its static (typed) text.
function pageCells() {
  const out = [];
  const re = /data-r="([a-z_]+)">([^<]*)</g;
  for (let m = re.exec(HTML); m; m = re.exec(HTML)) out.push({ key: m[1], textContent: m[2] });
  return out;
}

async function hydrate(rules, opts) {
  const cells = pageCells();
  const live = { textContent: "", title: "", style: {} };
  const drift = { hidden: true };
  const document = {
    getElementById: (id) => (id === "sys-live" ? live : id === "sys-drift" ? drift : null),
    querySelectorAll: (sel) => {
      const m = /^\[data-r="([a-z_]+)"\]$/.exec(sel);
      assert.ok(m, `unexpected selector ${sel}`);
      return cells.filter((c) => c.key === m[1]);
    },
  };
  const window = { VivekBook: { rules: () => (opts && opts.fail ? Promise.reject(new Error("offline")) : Promise.resolve(rules)) } };
  await hydrator(document, window)();
  return { live, drift, of: (k) => cells.filter((c) => c.key === k).map((c) => c.textContent) };
}

const STATIC = (() => { const c = pageCells(); return (k) => c.filter((x) => x.key === k).map((x) => x.textContent); })();

// A whole rules file in the shape scanner/run.py publishes. Values are this
// suite's own: nothing below depends on what config says today.
const rulesFile = (over) => Object.assign({
  generated_at: "2026-12-22T09:24:26Z", grades: ["A+", "A"], allow_shorts: false,
  entry_cells: { "1W": ["reclaim", "break"], "1D": ["break"] }, cycle_tag: "hc4-3",
  min_rr: 1.5, exclude_funds: true, exclude_products: true,
  max_positions: 60, max_open_total: 60, risk_pct: 0.35, account_equity: 150000,
  position_notional: 2500, max_portfolio_notional: 150000, max_daily_loss_pct: 3,
  leverage: { asx: 5, nasdaq: 5, crypto: 3 }, max_per_sector: 6, max_stop_pct: 25, min_stop_pct: 1,
  min_price: { asx: 0.05, nasdaq: 1 }, min_adv: { asx: 250000, nasdaq: 2000000 },
  max_notional_pct_adv: 2, max_hold_days: 28, reentry_cooldown_days: 7, earnings_buffer_days: 3,
  max_weekly_loss_pct: 6, closed_total: 241,
  one_per_company: true, fill_recheck_triggers: ["break"], skip_no_bar_today: true, max_data_age_days: 3,
  commission_bps: { asx: 2, nasdaq: 1, crypto: 6 }, slippage_bps: { asx: 5, nasdaq: 4, crypto: 8 },
}, over || {});

test("the page marks the cells in prose, the walk order, the cycle and the product row", () => {
  assert.equal(STATIC("entry_cells").length, 1, "one rule-table cell for the entry cells");
  assert.ok(STATIC("entry_cells_list").length >= 2, "the grading and evidence passages name the cells");
  assert.ok(STATIC("entry_cells_walk").length >= 2, "the rule row and the evidence passage give the walk order");
  // A reader's name for it is the day the rules started (25 Dec 2026); the filing
  // code stands once, beside the heading, for whoever has to match it to the files.
  assert.ok(STATIC("rules_day").length >= 2, "the rulebook and the evidence passage name the rules");
  assert.equal(STATIC("cycle_tag").length, 1, "the filing code belongs in one place on the page");
  assert.equal(STATIC("exclude_products").length, 1, "one rule-table cell for the product exclusion");
});

test("a three-cell table fills all of them, and the product row reads 'excluded'", async () => {
  const p = await hydrate(rulesFile());
  assert.deepEqual(p.of("entry_cells"), ["1W reclaim/break · 1D break"]);
  assert.deepEqual([...new Set(p.of("entry_cells_list"))], ["1W reclaim, 1W break, 1D break"]);
  assert.deepEqual([...new Set(p.of("entry_cells_walk"))], ["1W → 1D"]);
  assert.deepEqual([...new Set(p.of("cycle_tag"))], ["hc4-3"]);
  assert.deepEqual([...new Set(p.of("rules_day"))], ["22 Dec"]);
  assert.deepEqual(p.of("exclude_products"), ["excluded"]);
  assert.deepEqual(p.of("exclude_funds"), ["excluded"]);
  assert.ok(/live values/.test(p.live.textContent) || /not refreshed/.test(p.live.textContent), p.live.textContent);
  assert.equal(p.drift.hidden, true);
});

test("the next cycle's table moves EVERY span: no typed cell, order or tag is left behind", async () => {
  const p = await hydrate(rulesFile({
    entry_cells: { "1W": ["reclaim"], "3D": ["reclaim"], "1D": ["break", "retest"] },
    cycle_tag: " hc5-1 ", exclude_products: false, exclude_funds: false }));
  assert.deepEqual(p.of("entry_cells"), ["1W reclaim · 3D reclaim · 1D break/retest"]);
  assert.deepEqual([...new Set(p.of("entry_cells_list"))], ["1W reclaim, 3D reclaim, 1D break, 1D retest"]);
  assert.deepEqual([...new Set(p.of("entry_cells_walk"))], ["1W → 3D → 1D"]);
  assert.deepEqual([...new Set(p.of("cycle_tag"))], ["hc5-1"]);
  assert.deepEqual([...new Set(p.of("rules_day"))], ["hc5-1"], "rules nobody has dated yet go by their code, never by another set's day");
  assert.deepEqual(p.of("exclude_products"), ["allowed"]);
  assert.deepEqual(p.of("exclude_funds"), ["allowed"]);
});

// Four published entry rules the "every rule" table never mentioned until
// 2026-12-22: each now rides the row it belongs to, filled from the file.
const FOUR = ["one_per_company", "fill_recheck_triggers", "skip_no_bar_today", "max_data_age_days"];
test("one per company, the break's second look, the no-price-bar day and old prices are filled from the file", async () => {
  for (const k of FOUR) assert.equal(STATIC(k).length, 1, `${k} has no place in the rulebook`);
  const on = await hydrate(rulesFile());
  assert.deepEqual(FOUR.map((k) => on.of(k)[0]), ["always, and one per company", ", again at the fill on a break",
    ", or a day when no name on it has a price bar", " or prices over 3 days old"]);
  assert.deepEqual(on.of("min_rr").map(String), ["1.5"], "the minimum itself is still its own cell");
  const other = await hydrate(rulesFile({ fill_recheck_triggers: ["break", "reclaim"], max_data_age_days: 5 }));
  assert.deepEqual([other.of("fill_recheck_triggers")[0], other.of("max_data_age_days")[0]],
    [", again at the fill on a break or reclaim", " or prices over 5 days old"]);
  // switched off, the words go and the sentence around them still reads
  const off = await hydrate(rulesFile({ one_per_company: false, fill_recheck_triggers: [], skip_no_bar_today: false, max_data_age_days: 0 }));
  assert.deepEqual(FOUR.map((k) => off.of(k)[0]), ["always", "", "", ""]);
  // a file from before the keys: the typed words stay
  const old = rulesFile();
  for (const k of FOUR) delete old[k];
  const kept = await hydrate(old);
  assert.deepEqual(FOUR.map((k) => kept.of(k)[0]), FOUR.map((k) => STATIC(k)[0]));
});

// hc4-4 (2026-12-24): the next-open fill and the own-bar rules have rows of
// their own, filled from the file; a file from before the keys keeps the words.
const HC44 = ["post_bell_next_open", "own_bar", "stale_sale_sessions"];
test("hc4-4's bar rules are filled from the file, and an older file keeps the typed words", async () => {
  for (const k of HC44) assert.equal(STATIC(k).length, 1, `${k} has no place in the rulebook`);
  const on = await hydrate(rulesFile({ post_bell_next_open: true, fill_needs_own_bar: true, sale_needs_own_bar: true, stale_sale_sessions: 3 }));
  assert.deepEqual(HC44.map((k) => String(on.of(k)[0])), ["bought at the next session\u2019s open", "needed to buy and to sell", "3"]);
  const part = await hydrate(rulesFile({ post_bell_next_open: false, fill_needs_own_bar: true, sale_needs_own_bar: false, stale_sale_sessions: 2 }));
  assert.deepEqual(HC44.map((k) => String(part.of(k)[0])), ["bought at the close", "needed to buy", "2"]);
  const off = await hydrate(rulesFile({ fill_needs_own_bar: false, sale_needs_own_bar: false }));
  assert.equal(off.of("own_bar")[0], "not needed");
  assert.deepEqual([off.of("post_bell_next_open")[0], String(off.of("stale_sale_sessions")[0])],
    [STATIC("post_bell_next_open")[0], STATIC("stale_sale_sessions")[0]], "an absent key rewrote a typed cell");
  const old = await hydrate(rulesFile());
  assert.deepEqual(HC44.map((k) => String(old.of(k)[0])), HC44.map((k) => STATIC(k)[0]));
});

test("a rules file from before hc4-3 keeps the typed product row and cycle: absent is not 'allowed'", async () => {
  const old = rulesFile();
  delete old.exclude_products;
  delete old.cycle_tag;
  const p = await hydrate(old);
  assert.deepEqual(p.of("exclude_products"), STATIC("exclude_products"), "an absent key rewrote the product row");
  assert.notDeepEqual(p.of("exclude_products"), ["allowed"]);
  assert.deepEqual(p.of("cycle_tag"), STATIC("cycle_tag"));
  assert.deepEqual(p.of("rules_day"), STATIC("rules_day"));
  for (const bad of [null, "yes", 1]) {
    const q = await hydrate(rulesFile({ exclude_products: bad, cycle_tag: "  " }));
    assert.deepEqual(q.of("exclude_products"), STATIC("exclude_products"), `exclude_products ${JSON.stringify(bad)}`);
    assert.deepEqual(q.of("cycle_tag"), STATIC("cycle_tag"), "a blank tag blanked the page");
    assert.deepEqual(q.of("rules_day"), STATIC("rules_day"), "a blank tag blanked the rules' day");
  }
});

test("an empty or malformed cell table leaves the typed words, never a blank", async () => {
  for (const bad of [{}, { "1W": [] }, { "1W": "reclaim" }, [], null, "1W reclaim"]) {
    const p = await hydrate(rulesFile({ entry_cells: bad }));
    for (const k of ["entry_cells", "entry_cells_list", "entry_cells_walk"]) {
      assert.deepEqual(p.of(k), STATIC(k), `${k} with entry_cells ${JSON.stringify(bad)}`);
    }
    assert.equal(p.drift.hidden, true, `a malformed table (${JSON.stringify(bad)}) took the whole page to 'unavailable'`);
    assert.deepEqual(p.of("exclude_products"), ["excluded"], "the rows after the cells still hydrate");
  }
  // a timeframe with no trigger is not a cell; the rest of the table still reads
  const p = await hydrate(rulesFile({ entry_cells: { "1W": [], "1D": ["break"] } }));
  assert.deepEqual(p.of("entry_cells"), ["1D break"]);
  assert.deepEqual([...new Set(p.of("entry_cells_walk"))], ["1D"]);
});

test("a failed rules read leaves the typed page and says so", async () => {
  const p = await hydrate(null, { fail: true });
  for (const k of ["entry_cells", "entry_cells_list", "entry_cells_walk", "cycle_tag", "rules_day", "exclude_products"]) {
    assert.deepEqual(p.of(k), STATIC(k), k);
  }
  assert.equal(p.drift.hidden, false, "the drift note must show");
  assert.ok(/unavailable/.test(p.live.textContent), p.live.textContent);
});

// The scan-coverage table: the page's own inline script over fake scan headers.
async function coverage(files) {
  const mark = HTML.indexOf("/* Fix-10 #7: scan-coverage panel");
  assert.ok(mark > 0, "system.html no longer carries the coverage script where this suite looks");
  const start = HTML.indexOf("(async () => {", mark);
  const body = HTML.slice(start, HTML.indexOf("/* Hydrate the rulebook", start));
  const tbody = { innerHTML: "" };
  const document = { getElementById: (id) => (id === "sys-cov-body" ? tbody : null) };
  const fetch = async (url) => ({ ok: true, text: async () => files[/data\/(\w+)_vivek\.json/.exec(url)[1]] });
  await new Function("document", "fetch", `return ${body.slice(0, body.lastIndexOf("})();"))}});`)(document, fetch)();
  return tbody.innerHTML.split("</tr>").filter(Boolean).map((tr) => tr.replace(/<\/td>/g, " | ").replace(/<[^>]*>/g, "").trim());
}
const scanHead = (over) => JSON.stringify(Object.assign({ generated_at: "2026-12-22T16:44:43+11:00", scanned: 1848, downloaded: 1848,
  universe_size: 2064, coverage_pct: 90 }, over || {}));

test("the coverage table: names listed, how many were scanned, and FULL judged on the list", async () => {
  const [asx, nasdaq, crypto] = await coverage({ asx: scanHead(), nasdaq: scanHead({ scanned: 1406, universe_size: 1406 }),
    crypto: scanHead({ scanned: 140, universe_size: 201 }) });
  assert.match(asx, /^ASX \| 2,064 · 1,848 scanned \| ~2,000 \|/);
  assert.match(nasdaq, /^NASDAQ \| 1,406 · 1,406 scanned \|/);
  assert.match(crypto, /^CRYPTO \| 201 · 140 scanned \|.*● FULL/, "140 with prices is under the 150 floor, but the LIST is whole");
  // a file from before `scanned`, and a list that fell back to the bundled one
  const old = JSON.parse(scanHead({ universe_size: 94 })); delete old.scanned;
  const [short] = await coverage({ asx: JSON.stringify(old), nasdaq: scanHead(), crypto: scanHead() });
  assert.match(short, /^ASX \| 94 \| ~2,000 \|.*PARTIAL/);
  assert.ok(!/undefined|NaN|null/.test(short), short);
  assert.ok(/<th>Market<\/th><th>Names listed<\/th>/.test(HTML) && !/Universe scanned/.test(HTML), "the heading calls the list what it is");
});

// ── 2. the status sheet's cycle section ─────────────────────────────────────
suite("status.js: the newest rules' closes are a count, with no target and no typed rule");

const SRC = fs.readFileSync(path.join(ROOT, "public/js/status.js"), "utf8");

// The parser decides where a definition ends (the status.test.js pattern).
function sliceConst(name) {
  const at = SRC.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `status.js no longer defines "${name}" — was it renamed?`);
  const start = SRC.indexOf("=", at) + 1;
  for (let i = SRC.indexOf(";", start); i > 0 && i - start < 12000; i = SRC.indexOf(";", i + 1)) {
    const candidate = SRC.slice(start, i).trim();
    try { new Function(`return (${candidate});`); return `const ${name} = ${candidate};`; }
    catch (_) { /* unbalanced — keep walking */ }
  }
  assert.fail(`could not slice "${name}" out of status.js`);
}
function sliceFn(name) {
  const at = SRC.search(new RegExp(`\\n  function\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `status.js no longer declares function "${name}" — was it renamed?`);
  const start = at + 1;
  for (let i = SRC.indexOf("}", start); i > 0 && i - start < 20000; i = SRC.indexOf("}", i + 1)) {
    const candidate = SRC.slice(start, i + 1);
    try { new Function(`return (${candidate});`); return candidate; }
    catch (_) { /* unbalanced — keep walking */ }
  }
  assert.fail(`could not slice function "${name}" out of status.js`);
}

// Everything sheetHTML reads, as test/status.test.js slices it.
const NAMES = ["HEALTH_MAX_H", "HEAL_STALE_MIN", "FALLBACK_CAP", "CYCLE_TAG", "MECHANICAL_EXITS",
               "esc", "agoText", "bookState", "cycleTagOf", "rulesDayOf", "rulesExitsOf", "cohort", "mergeStamps", "marketAges",
               "uptime", "overall", "triggerMix", "integrity", "healthBreaches",
               "healthStale", "staleText", "tokenWarning", "tokenText", "kvDownOf", "KV_DOWN_TEXT", "kvRowOf",
               "REPO", "pct1", "WORD"];
const mkSheet = (win) => new Function("window", NAMES.map(sliceConst).join("\n") + "\nlet STATE = null;\n" +
  sliceFn("row") + "\n" + sliceFn("sheetHTML") + "\n" +
  "return { render: (st) => { STATE = st; return sheetHTML(); }, bookState };")(win);
let sheet = mkSheet({ VivekUtil });

function cycleSection(book, rules) {
  const h = sheet.render({
    sig: { healthReachable: true, healthOk: true, bookAgeH: 0.3, bookReadable: !!book, breached: [], stalled: [] },
    book, rules, health: { ok: true, status: 200, json: { ok: true, age_h: 0.3, breached: [] } }, funnel: null,
    book_state: book ? sheet.bookState(book, 60) : null,
  });
  const from = h.search(/<h3 class="sys-h">The bot's [^<]* rules<\/h3>/);
  const to = h.indexOf('<h3 class="sys-h">Not visible from here');
  assert.ok(from > 0 && to > from, "the sheet no longer has the rules' section where this suite looks");
  return h.slice(from, to);
}
const rowOf = (sec, label) => {
  const m = new RegExp(`<div class="sys-row"><span class="sys-k">${label}</span><span class="sys-v">(.*?)</span>` +
    `(?:<span class="sys-n">(.*?)</span>)?</div>`).exec(sec);
  assert.ok(m, `no "${label}" row in: ${sec}`);
  return { value: m[1], note: m[2] || "" };
};
// An updated_at only so the sheet reads the book as loaded: nothing asserted below is an age.
const BOOK = (closed) => ({ updated_at: "2026-12-22T09:00:00Z",
  open: [{ symbol: "AAA", cycle: "hc4-3" }, { symbol: "BBB", cycle: "hc4-2" }], closed });

test("no closes yet: the count alone, 'none yet', and no target", () => {
  const sec = cycleSection(BOOK([{ cycle: "hc4-2", exit_reason: "stop", realized_r: -1 }]), { cycle_tag: "hc4-3" });
  assert.ok(/^<h3 class="sys-h">The bot's 22 Dec rules<\/h3>/.test(sec), sec);
  assert.deepEqual(rowOf(sec, "Closed"), { value: "<b>0</b>", note: "none yet under these rules" });
  assert.equal(rowOf(sec, "Open").value, "<b>1</b>");
});

test("closes are counted and split rules / hand, still with no target", () => {
  const sec = cycleSection(BOOK([
    { cycle: "hc4-3", exit_reason: "stop", realized_r: -1 },
    { cycle: "hc4-3", exit_reason: "time", realized_r: 0.2 },
    { cycle: "hc4-3", exit_reason: "manual", realized_r: 1 },
    { cycle: "hc4-2", exit_reason: "stop", realized_r: -1 }]), { cycle_tag: "hc4-3" });
  assert.deepEqual(rowOf(sec, "Closed"), { value: "<b>3</b>", note: "2 by the bot · 1 by hand" });
});

test("whatever the count, the section states no 'of N' and no pre-registered read", () => {
  for (const n of [0, 1, 29, 30, 31, 80]) {
    const closed = Array.from({ length: n }, () => ({ cycle: "hc4-3", exit_reason: "stop", realized_r: -1 }));
    const sec = cycleSection(BOOK(closed), { cycle_tag: "hc4-3" });
    assert.equal(rowOf(sec, "Closed").value, `<b>${n}</b>`, `n=${n}`);
    assert.ok(!/\bof \d/.test(sec) && !/pre-registered|readout/i.test(sec), `n=${n}: ${sec}`);
  }
});

test("the section types no rule: no cell, no cell count, no grade", () => {
  const sec = cycleSection(BOOK([]), { cycle_tag: "hc4-3" });
  assert.ok(!/\b(1W|3D|1D|4H)\b|reclaim|break|retest/.test(sec), sec);
  assert.ok(!/\b(two|three|four|five)[- ]cell/i.test(sec) && !/A\/A\+|A\+/.test(sec), sec);
  assert.ok(/System page/.test(rowOf(sec, "Open").note), "the note points at the page that lists the rules");
});

test("the heading and the cohort follow bot_rules.json's cycle_tag", () => {
  const sec = cycleSection(BOOK([{ cycle: "hc4-2", exit_reason: "stop", realized_r: -1 }]), { cycle_tag: "hc4-2" });
  assert.ok(/^<h3 class="sys-h">The bot's 2 Nov rules<\/h3>/.test(sec), sec);
  assert.deepEqual(rowOf(sec, "Closed"), { value: "<b>1</b>", note: "1 by the bot · 0 by hand" });
});

test("the section names the rules by their day, never by a filing code, and without js/util.js the code stands", () => {
  const book = BOOK([{ cycle: "hc4-3", exit_reason: "manual", realized_r: 1 }]);
  const sec = cycleSection(book, { cycle_tag: "hc4-3" });
  assert.ok(!/hc\d-\d|\bcycle\b|\bgated\b|\bby you\b/i.test(sec), sec);
  assert.ok(/Every trade closed under these rules so far was closed by hand\./.test(sec), sec);
  const was = sheet;
  try {
    for (const win of [undefined, {}, { VivekUtil: {} }]) {
      sheet = mkSheet(win);
      assert.ok(/^<h3 class="sys-h">The bot's hc4-3 rules<\/h3>/.test(cycleSection(book, { cycle_tag: "hc4-3" })));
    }
  } finally { sheet = was; }
});

test("a book that did not load is unknown, not zero", () => {
  const sec = cycleSection(null, { cycle_tag: "hc4-3" });
  assert.deepEqual(rowOf(sec, "Closed"), { value: "<b>unknown</b>", note: "the book didn&#39;t load" });
  assert.equal(rowOf(sec, "Open").value, "<b>unknown</b>");
});

(async () => {
  for (const run of PENDING) await run();
  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
