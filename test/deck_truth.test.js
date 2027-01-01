/* The deck says what is true (2026-12-22): four places it did not.
 *
 *   #86  the bot strip's recent-event chips never showed a close. The
 *        published book's `closed` list is the per-market books joined end to
 *        end (ASX, NASDAQ, crypto) and the strip read its last twelve rows as
 *        "the newest closes" -- they were crypto's, months old.
 *   #92  the deck opened on a grade tab with no row for the side on screen
 *        ("No setups match these filters") while the next tab held the
 *        setups. An unpicked empty tab now gives way to the first tab with a
 *        row, for the payload on screen only; the saved tab is never rewritten.
 *   #58  the "Triggered" chip aged a trigger from its bar's LABEL, and a
 *        weekly bar is labelled by the Friday it ends on: all week a forming
 *        week had a negative age. A trigger on a bar that had not closed at
 *        the scan is now CURRENT by rule (the engine's own forming rule, one
 *        shared case table), and the chip's tooltip names the forming bar.
 *   #55  the "SMA proxy" chip spoke for the headline plan only, so a row whose
 *        weekly or 3-day plan stands on 102 bars showed three dots and no
 *        warning. The chip now covers ANY plan the row shows, on the
 *        collapsed row (as far as the summary row says) and, by timeframe
 *        with the bars, in the expanded row, which has the full plans.
 *   The filter buttons counted longs AND shorts over a list that opens on
 *        Longs ("Retest 133" left 52 rows), and the Multi-lens pill counted
 *        every aligned name in the market. A number is now the rows pressing
 *        that button leaves, over the three grade tabs.
 *   "2,064 scanned" was the length of the name list; 1,848 of them had prices.
 *   With Multi-lens on, the list said nothing matched while the PhaseMap and
 *        Specs files were still coming, and a file that could not be read was
 *        counted as an empty one: a 0 for "not known". The loader now names
 *        the lens it could not read, a number that lens could change is "5+"
 *        or "–", and the empty list says which it is: loading, or not loaded.
 *
 * Every function is sliced out of the shipped public/js/app.js (the standing
 * rule: a re-typed copy drifts in step with the bug it should catch), and no
 * test reads the real clock or the network.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const APP = fs.readFileSync(path.join(ROOT, "public", "js", "app.js"), "utf8");

let passed = 0;
const Q = [];
const test = (n, f) => Q.push([n, f]);

// The parser decides where a declaration ends (a brace counter desyncs on the
// first regex literal). `async` is kept when the declaration carries it.
function fnSrc(src, name) {
  let at = src.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no declaration of function ${name}()`);
  if (src.slice(Math.max(0, at - 6), at) === "async ") at -= 6;
  for (let i = src.indexOf("}", at); i > 0 && i - at < 20000; i = src.indexOf("}", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(`return (${cand});`); return cand + "\n"; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice ${name}()`);
}
function constExpr(src, name) {
  const at = src.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `no const ${name}`);
  const start = src.indexOf("=", at) + 1;
  for (let i = src.indexOf(";", start); i > 0 && i - start < 12000; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(start, i).trim();
    try { new Function(`return (${cand});`); return cand; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice const ${name}`);
}
const constSrc = (src, name) => `const ${name} = ${constExpr(src, name)};\n`;
// VivekUtil (public/js/util.js), which every page loads before app.js.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();
// A pure expression, evaluated with nothing else in scope: it must stay
// dependency-free or this throws.
const pull = (name) => new Function(`return (${constExpr(APP, name)});`)();

const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const utc = (s) => Date.parse(s);

// ---------------------------------------------------------------------------
// #86 — the recent-event chips: closes, in the order they happened
// ---------------------------------------------------------------------------
const bookEvents = pull("bookEvents");

// The combined book as vivek_run builds it: each market's closes in the order
// they closed, the markets joined ASX, NASDAQ, crypto. Fourteen crypto closes
// sit at the tail, all older than the stock closes above them.
function marketOrderedBook() {
  const row = (market, symbol, exit_date, realized_r, exit_reason) =>
    ({ market, symbol, exit_date, realized_r, exit_reason, status: "closed" });
  const asx = [
    row("asx", "OLD1", "2026-11-02", -1.0, "stop"),
    row("asx", "SHL", "2026-12-22", 0.2642, "time"),
    row("asx", "AMC", "2026-12-22", -0.2243, "time"),
    row("asx", "AUE", "2026-12-22", 0.3813, "time"),
  ];
  const nasdaq = [
    row("nasdaq", "OLD2", "2026-11-05", 1.5, "trail"),
    row("nasdaq", "JJSF", "2026-12-21", -0.2433, "time"),
  ];
  const crypto = [];
  for (let i = 0; i < 14; i++) {
    crypto.push(row("crypto", `C${i}`, `2026-09-${String(10 + i).padStart(2, "0")}`, -1.0, "stop"));
  }
  return {
    open: [
      { market: "asx", symbol: "ACF", opened_at: "2026-12-22T00:17:42+00:00", timeframe: "3D", entry_type: "reclaim" },
      { market: "asx", symbol: "360", opened_at: "2026-12-22T00:17:42+00:00", timeframe: "1W", entry_type: "reclaim" },
      { market: "nasdaq", symbol: "CMCSA", opened_at: "2026-12-21T15:43:40+00:00", timeframe: "3D", entry_type: "reclaim" },
      { market: "nasdaq", symbol: "EWBC", opened_at: "2026-12-17T21:14:03+00:00", timeframe: "1W", entry_type: "break" },
    ],
    closed: asx.concat(nasdaq, crypto),
  };
}

test("#86 a market-ordered closed list still yields the NEWEST closes, not its tail", () => {
  const b = marketOrderedBook();
  // The premise: the old read took these twelve, every one a September crypto row.
  assert.ok(b.closed.slice(-12).every((r) => r.market === "crypto"), "fixture: the tail is crypto");
  const all = bookEvents(b, 50);
  const closes = all.filter((e) => e.kind === "close").map((e) => e.sym);
  assert.equal(closes.length, 20, "every close is considered, not the last twelve");
  assert.deepEqual(closes.slice(0, 5), ["AUE", "AMC", "SHL", "JJSF", "OLD2"],
    "newest exit date first; one day's closes newest-appended first");
  assert.deepEqual(bookEvents(b, 4).map((e) => e.txt),
    ["Opened ACF", "Opened 360", "Closed AUE +0.38R", "Closed AMC -0.22R"],
    "the four chips: the morning's fills, then the closes of that market date");
  assert.equal(bookEvents(b).length, 4, "no limit given = the strip's four");
});

test("#86 a date-only close is ordered at its date and SAYS its date, never an age", () => {
  const [e] = bookEvents({ open: [], closed: [
    { symbol: "SHL", exit_date: "2026-12-22", realized_r: 0.2642, exit_reason: "time" }] }, 4);
  assert.equal(e.t, utc("2026-12-22T00:00:00Z"));
  assert.equal(e.timed, false);
  assert.equal(e.day, "22 Dec");
  assert.equal(e.txt, "Closed SHL +0.26R");
  assert.ok(e.sub.startsWith("time limit · closed 22 Dec"), e.sub);
  const [f] = bookEvents({ closed: [{ symbol: "X", exit_date: "2027-01-05", realized_r: -1 }] }, 4);
  assert.equal(f.day, "5 Jan", "no leading zero, the month by name");
  assert.ok(f.sub.startsWith("closed 5 Jan"), "an owner close has no reason to print: " + f.sub);
});

test("#86 closed_at (the close writer's stamp) orders the row and makes it timed", () => {
  const b = { open: [{ symbol: "NEW", opened_at: "2026-12-22T02:00:00+00:00" }], closed: [
    // Two closes dated the 22nd: the stamped one is placed at its instant
    // (after the 02:00 fill), the date-only one at the date's 00:00 UTC.
    { symbol: "LATE", exit_date: "2026-12-22", closed_at: "2026-12-22T04:30:10+00:00", realized_r: 1.25, exit_reason: "trail" },
    { symbol: "DATED", exit_date: "2026-12-22", realized_r: -1.0, exit_reason: "stop" },
    { symbol: "NAS", exit_date: "2026-12-21", closed_at: "2026-12-21T20:50:00+00:00", realized_r: 0.5, exit_reason: "target" },
  ] };
  const got = bookEvents(b, 10);
  assert.deepEqual(got.map((e) => e.sym), ["LATE", "NEW", "DATED", "NAS"]);
  const late = got[0];
  assert.equal(late.t, utc("2026-12-22T04:30:10Z"));
  assert.equal(late.timed, true);
  assert.equal(late.day, "", "a stamped close prints an age, so it carries no date label");
  assert.equal(late.sub, "raised stop hit", "the journal's words for it, not the book's own code");
  // The stamp wins over exit_date even when they disagree about the day.
  const [g] = bookEvents({ closed: [
    { symbol: "Z", exit_date: "2026-12-01", closed_at: "2026-12-22T09:00:00+00:00", realized_r: 0 }] }, 4);
  assert.equal(g.t, utc("2026-12-22T09:00:00Z"));
  // An unreadable stamp is not a stamp: the row falls back to its date.
  const [h] = bookEvents({ closed: [
    { symbol: "Y", exit_date: "2026-12-03", closed_at: "soon", realized_r: 0 }] }, 4);
  assert.equal(h.timed, false);
  assert.equal(h.day, "3 Dec");
});

test("#86 rows the strip cannot date are left out; a close without an R prints none", () => {
  const got = bookEvents({
    open: [null, { symbol: "NOSTAMP" }, { symbol: "OK", opened_at: "2026-12-20T01:00:00+00:00" }],
    closed: [null, { symbol: "UNDATED", realized_r: 1 }, { symbol: "BADDATE", exit_date: "22/12/2026", realized_r: 1 },
      { symbol: "NOR", exit_date: "2026-12-21" }, { symbol: "NANR", exit_date: "2026-12-19", realized_r: NaN }],
  }, 10);
  assert.deepEqual(got.map((e) => e.sym), ["NOR", "OK", "NANR"]);
  assert.equal(got[0].txt, "Closed NOR");
  assert.equal(got[0].r, null);
  assert.equal(got[2].txt, "Closed NANR", "a NaN R is not printed as NaNR");
  assert.deepEqual(bookEvents(null, 4), []);
  assert.deepEqual(bookEvents({ open: "x", closed: 7 }, 4), []);
});

// The strip itself, run from the shipped loadBotActivity with a frozen clock.
function stripHarness(book, nowIso) {
  const FROZEN = Date.parse(nowIso);
  class FrozenDate extends Date { static now() { return FROZEN; } }
  const mkEl = () => {
    const el = { hidden: true, innerHTML: "", className: "", id: "", _after: null,
      classList: { toggle() {} }, querySelector: () => ({ addEventListener() {}, setAttribute() {} }),
      after(n) { el._after = n; } };
    return el;
  };
  const box = mkEl(), fold = mkEl();
  const document = { getElementById: (id) => (id === "ba-fold" ? fold : null), createElement: mkEl };
  const state = { data: null };
  const body = constSrc(APP, "bookFacts") + constSrc(APP, "bookEvents") + fnSrc(APP, "nextSlots") +
    fnSrc(APP, "agoText") + fnSrc(APP, "loadBotActivity") + "return loadBotActivity;";
  const load = new Function("Date", "state", "$", "document", "readShared", "renderRows", "applyPublishedRules",
    "sectorKeyOf", "cellRecord", "esc", body)(
    FrozenDate, state, (sel) => (sel === "#bot-activity" ? box : null), document,
    (what) => Promise.resolve(what === "book" ? book : { max_open_total: 60 }),
    () => {}, () => {}, () => "", () => ({}), esc);
  return load().then(() => ({ box, fold }));
}

test("#86 the fold shows the close with its date, and a stamped close with its age", async () => {
  const b = marketOrderedBook();
  const { box, fold } = await stripHarness(b, "2026-12-22T08:17:42Z");
  assert.equal(box.hidden, false);
  const chips = fold.innerHTML.split('<a class="ba-item"').slice(1);
  assert.equal(chips.length, 4);
  assert.ok(chips[0].includes(">Opened ACF</span>") && chips[0].includes('<span class="ba-ago">8h ago</span>'), chips[0]);
  assert.ok(chips[2].includes('class="ba-kind-close pos">Closed AUE +0.38R</span>'), chips[2]);
  assert.ok(chips[2].includes('<span class="ba-ago">22 Dec</span>'),
    "a date-only close prints its date, not an age from an invented time: " + chips[2]);
  assert.ok(chips[3].includes('class="ba-kind-close neg">Closed AMC -0.22R</span>'), chips[3]);
  assert.ok(!/ago<\/span><\/a>$/.test(chips[2]), "no 'ago' on a date-only close");

  // The same close once the writer stamps it: an instant, so "3h ago".
  b.closed[3].closed_at = "2026-12-22T05:17:42+00:00";
  const again = await stripHarness(b, "2026-12-22T08:17:42Z");
  const first = again.fold.innerHTML.split('<a class="ba-item"')[1];
  assert.ok(first.includes(">Closed AUE +0.38R</span>") && first.includes('<span class="ba-ago">3h ago</span>'), first);
});

test("#86 a close with no R wears neither the green nor the red", async () => {
  const { fold } = await stripHarness({ open: [], closed: [{ symbol: "NOR", exit_date: "2026-12-21" }] },
    "2026-12-22T08:00:00Z");
  assert.ok(fold.innerHTML.includes('<span class="ba-kind-close">Closed NOR</span>'), fold.innerHTML);
});

test("#86 the strip reads the helper, after the rules read (a slow rules file never blocks HELD marking)", () => {
  const body = fnSrc(APP, "loadBotActivity");
  assert.ok(!/\.slice\(-\d+\)/.test(body), "no tail-slice of the book's closed list");
  const at = body.indexOf("bookEvents(b, 4)");
  assert.ok(at > 0, "loadBotActivity must take its events from bookEvents");
  assert.ok(at > body.indexOf('readShared("rules"'), "after the rules read");
  assert.ok(!/exit_time/.test(APP), "no row carries exit_time; the read went with the tail-slice");
});

// ---------------------------------------------------------------------------
// #92 — an empty grade tab gives way; the saved tab is never rewritten
// ---------------------------------------------------------------------------
const TABS = constSrc(APP, "TAB_GRADES") + constSrc(APP, "TAB_NAME") + constSrc(APP, "tabView") + constSrc(APP, "tabNote");
const { tabView, tabNote, TAB_GRADES } = new Function(TABS + "return { tabView, tabNote, TAB_GRADES };")();

// The committed crypto scan of 22 Dec 2026, by grade and side.
const cryptoRows = () => [
  { symbol: "XMR", grade: "A+", dir: "SHORT" },
  { symbol: "QNT", grade: "A", dir: "LONG" },
  { symbol: "ALGO", grade: "B+", dir: "LONG" },
  { symbol: "GOMINING", grade: "B+", dir: "SHORT" },
  { symbol: "SPYX", grade: "B+", dir: "SHORT" },
];

test("#92 the saved A+ tab has no long: the deck shows A, and says which tab it passed over", () => {
  const tv = tabView("aplus", false, cryptoRows(), "LONG");
  assert.deepEqual(tv, { shown: "a", auto: true, skipped: ["aplus"],
    counts: { aplus: 0, a: 1, watch: 1 }, side: 2, total: 5 });
  assert.equal(tabNote(tv, "LONG"), "No A+ longs on this scan, so this is the A tab.");
});

test("#92 a tab with a row for the side is left alone", () => {
  for (const dir of ["SHORT", null]) {
    const tv = tabView("aplus", false, cryptoRows(), dir);
    assert.equal(tv.shown, "aplus", String(dir));
    assert.equal(tv.auto, false);
    assert.deepEqual(tv.skipped, []);
    assert.equal(tabNote(tv, dir), "", "no note when the chosen tab is the one showing");
  }
  assert.equal(tabView("watch", false, cryptoRows(), "LONG").shown, "watch");
});

test("#92 a tab picked in this visit is shown even when it is empty", () => {
  const tv = tabView("aplus", true, cryptoRows(), "LONG");
  assert.equal(tv.shown, "aplus");
  assert.equal(tv.auto, false);
  assert.equal(tv.counts.aplus, 0);
});

test("#92 the fallback walks the tabs best grade first, whichever tab was saved", () => {
  const rows = (spec) => spec.map(([grade, dir], i) => ({ symbol: "S" + i, grade, dir }));
  // A+ and A both empty for longs -> WATCH
  let tv = tabView("aplus", false, rows([["A+", "SHORT"], ["A", "SHORT"], ["WATCH", "LONG"]]), "LONG");
  assert.deepEqual([tv.shown, tv.skipped], ["watch", ["aplus", "a"]]);
  assert.equal(tabNote(tv, "LONG"), "No A+ or A longs on this scan, so this is the WATCH tab.");
  // saved A is empty; A+ has a row -> A+ (the better grade first)
  tv = tabView("a", false, rows([["A+", "LONG"], ["B+", "LONG"]]), "LONG");
  assert.deepEqual([tv.shown, tv.skipped], ["aplus", ["a"]]);
  assert.equal(tabNote(tv, "LONG"), "No A longs on this scan, so this is the A+ tab.");
  // saved A is empty, so is A+ -> WATCH, and both are named
  tv = tabView("a", false, rows([["B+", "SHORT"]]), "SHORT");
  assert.deepEqual([tv.shown, tv.skipped], ["watch", ["a", "aplus"]]);
  assert.equal(tabNote(tv, "SHORT"), "No A or A+ shorts on this scan, so this is the WATCH tab.");
  // saved WATCH is empty -> A (A+ is empty too)
  tv = tabView("watch", false, rows([["A", "LONG"]]), null);
  assert.deepEqual([tv.shown, tv.skipped], ["a", ["watch", "aplus"]]);
  assert.equal(tabNote(tv, null), "No WATCH or A+ setups on this scan, so this is the A tab.");
});

test("a sector picked in the menu opens a tab that holds one and says so, and counts its funds", () => {
  const rows = [["A+", "GOLD1"], ["A+", "GOLD2"], ["A", "TIN1"], ["A", "TIN2"], ["WATCH", "TIN3"]].map(([grade, symbol]) =>
    ({ symbol, grade, dir: "LONG", entry_types: [], is_product: symbol === "TIN2" }));
  const words = (s) => s.replace(/\d/, ""), of = (w) => (r) => words(r.symbol) === w;
  const tv = tabView("aplus", false, rows, "LONG", of("TIN"));
  assert.deepEqual([tv.shown, tv.counts, tv.side, tv.total], ["a", { aplus: 0, a: 2, watch: 1 }, 5, 5], "how many the scan holds is still the scan's");
  assert.equal(tabView("aplus", false, rows, "LONG", of("GOLD")).shown, "aplus", "a tab that holds one is left alone");
  assert.equal(tabView("aplus", true, rows, "LONG", of("TIN")).shown, "aplus", "a tab tapped after the pick is shown, empty or not");
  const h = deckHarness({ market: "asx", dataKey: "asx:vivek", vkSector: "TIN", data: { results: rows } }, { words });
  h.render();
  assert.equal(h.active(), "a:true");
  assert.deepEqual(symsIn(h.wrap.innerHTML), ["TIN1", "TIN2"]);
  assert.match(h.wrap.innerHTML, /No A\+ longs in TIN on this scan, so this is the A tab\./);
  assert.match(h.wrap.innerHTML, /title="2 in this group, funds included">2</, "TIN2 is a fund: PROPERTY and ETF are nearly all funds, and read 0 over a full list");
  assert.equal(h.state.tab, "aplus", "the saved tab is not rewritten");
});

test("a word picked in the menu may open another tab, one tapped on a row has its row on this one; and it leaves the address", () => {
  const pick = (row, href, w = "TIN", over = {}) => {
    const state = { tabExplicit: true, data: null, tab: "aplus", ...over }, location = { href };
    new Function("state", "paintSectorBtn", "renderEntryFilters", "renderDeckPills", "renderRows", "document", "requestAnimationFrame", "window", "ensureActiveVisible", "location", "history", "tabNow",
      "let _stillToken = 0, _justPressed = null;" + ["forgetLinkedSector", "keepRowStill", "pickSector"].map((n) => fnSrc(APP, n)).join("\n") + constSrc(APP, "repaintForSector") + "return pickSector;")(
      state, () => {}, () => {}, () => {}, () => {}, { querySelectorAll: () => [] }, () => {}, {}, () => {}, location, { state: null, replaceState: (_s, _t, u) => { location.href = String(u); } }, () => ({ auto: !state.tabExplicit, shown: "a" }))(w, row);
    return [state.vkSector, state.tabExplicit, location.href, state.tab, state._stay];
  };
  const row = { dataset: { sym: "TIN1" }, getBoundingClientRect: () => ({ top: 0 }) };
  assert.deepEqual(pick(null, "https://x.dev/index.html?m=asx&sec=GOLD&tab=a"), ["TIN", false, "https://x.dev/index.html?m=asx&tab=a", "aplus", null], "a reload would bring GOLD back");
  assert.deepEqual(pick(row, "https://x.dev/?m=asx"), ["TIN", true, "https://x.dev/?m=asx", "aplus", undefined]);
  // pressed off on a tab the menu had opened: that tab stays with its row, and the saved one is not rewritten
  assert.deepEqual(pick(row, "https://x.dev/", null, { tabExplicit: false, vkSector: "TIN" }), [null, false, "https://x.dev/", "aplus", "a"]);
  assert.deepEqual(pick(null, "https://x.dev/", null, { tabExplicit: false, _stay: "a" }), [null, false, "https://x.dev/", "aplus", null], "All sectors: his own tab again");
});

test("#92 nothing to fall back to: the chosen tab stands and the counts say why", () => {
  const allShort = cryptoRows().map((r) => Object.assign(r, { dir: "SHORT" }));
  let tv = tabView("aplus", false, allShort, "LONG");
  assert.deepEqual([tv.shown, tv.auto, tv.side, tv.total], ["aplus", false, 0, 5]);
  assert.equal(tabNote(tv, "LONG"), "");
  for (const rows of [[], null, undefined, "junk"]) {
    tv = tabView("a", false, rows, "LONG");
    assert.deepEqual([tv.shown, tv.auto, tv.side, tv.total], ["a", false, 0, 0]);
  }
  // null rows in a payload are not rows
  assert.equal(tabView("aplus", false, [null, { grade: "A", dir: "LONG" }], "LONG").total, 1);
});

test("#92 the counts are the rows the LIST holds: a dimmed fund keeps its tab", () => {
  // The tab button says 0 (funds are not opportunity) but the list shows the
  // row, so the tab is not empty and nothing stands in for it.
  const tv = tabView("aplus", false, [{ symbol: "AAA", grade: "A+", dir: "LONG", is_product: true },
    { symbol: "BHP", grade: "A", dir: "LONG" }], "LONG");
  assert.equal(tv.shown, "aplus");
  assert.equal(tv.counts.aplus, 1);
});

test("#92 ONE table says which grades a tab lists, and buildList reads it", () => {
  assert.deepEqual(TAB_GRADES, { aplus: ["A+"], a: ["A"], watch: ["B", "C", "B+", "WATCH"] });
  assert.deepEqual(Object.keys(TAB_GRADES), new Function(constSrc(APP, "VALID_TABS") + "return VALID_TABS;")(),
    "the fallback order is the tab order");
  const state = { tab: "aplus", data: { results: cryptoRows() }, vkEntry: new Set(), vkDir: "LONG" };
  const buildList = new Function("state", "sortRows", "sortDirOf", "triggeredRecently", "isHighConviction",
    constSrc(APP, "TAB_GRADES") + fnSrc(APP, "filterRows") + fnSrc(APP, "buildList") + "return buildList;")(
    state, (l) => l, () => "desc", () => true, () => true);
  assert.deepEqual(buildList("a").map((r) => r.symbol), ["QNT"]);
  assert.deepEqual(buildList("watch").map((r) => r.symbol), ["ALGO"]);
  assert.deepEqual(buildList("aplus"), []);
  assert.deepEqual(buildList(), [], "no tab named = the chosen one");
  state.vkDir = null;
  assert.deepEqual(buildList("watch").map((r) => r.symbol), ["ALGO", "GOMINING", "SPYX"]);
});

// What a tap on a grade tab does, as shipped.
const TAB_TAP = (() => {
  const at = APP.indexOf('document.querySelectorAll("#tabs .seg-btn").forEach((b) => b.addEventListener("click"');
  assert.ok(at > 0, "app.js no longer wires the grade tabs in one place");
  return APP.slice(at, APP.indexOf("}));", at) + 4);
})();
// The shipped renderRows, tabNow, paintTabs and buildList over fake DOM.
// `place`: { held, y } the row the reader is being put back on, his scroll; `words`: a ticker's sector word.
function deckHarness(stateOver, place) {
  const tappable = (b) => { const on = []; return Object.assign(b, { addEventListener: (_t, f) => on.push(f), click: () => on.forEach((f) => f()) }); };
  const mkBtn = (tab) => {
    const b = { dataset: { tab }, on: false, pressed: "false",
      classList: { toggle: (c, v) => { if (c === "is-active") b.on = !!v; } },
      setAttribute: (k, v) => { if (k === "aria-pressed") b.pressed = v; } };
    return tappable(b);
  };
  const btns = ["aplus", "a", "watch"].map(mkBtn);
  // #results as the page has it: writing the list makes new rows, all shut
  let html = "", rows = [], goes = [];
  const frames = [], saved = [];
  const drawn = (part) => symsIn(part).map((sym) => ({ dataset: { sym }, open: false }));
  const wrap = { isConnected: true, querySelector: () => null,
    get innerHTML() { return html; }, set innerHTML(v) { html = v; rows = drawn(v);
      goes = [...v.matchAll(/data-go-tab="(\w+)">([^<]*)</g)].map(([, goTab, label]) => tappable({ dataset: { goTab }, label })); },
    insertAdjacentHTML(where, part) { html += part; rows.push(...drawn(part)); },
    querySelectorAll: (s) => (s === "[data-go-tab]" ? goes : rows.filter((r) => r.open === (s === ".row-wrap.open"))) };
  const document = { querySelectorAll: (s) => (s === "#tabs .seg-btn" ? btns : []),
    querySelector: (s) => btns.find((b) => s === `#tabs .seg-btn[data-tab="${b.dataset.tab}"]`) || null };
  const localStorage = { setItem: (k, v) => saved.push(k + " " + v) };
  const state = Object.assign({ market: "crypto", mode: "vivek", tab: "aplus", tabExplicit: false, sort: "score",
    vkEntry: new Set(), vkDir: "LONG", vkRecent: false, vkHighConv: false, vkConfl: false, vkAtLevel: false,
    data: { results: cryptoRows() }, dataKey: "crypto:vivek" }, stateOver || {});
  const body = "const viewKey = () => `${state.market}:${state.mode}`; let _rowsToken = 0; let _rowsPainted = false;\n" +
    constSrc(APP, "deckHref") + constSrc(APP, "ROW_MIN_PX") + constSrc(APP, "firstBatch") +
    'let _rowsKey = "";' + fnSrc(APP, "openedRows") + fnSrc(APP, "reopenRows") +
    TABS + fnSrc(APP, "tabNow") + fnSrc(APP, "paintTabs") + fnSrc(APP, "filterRows") + fnSrc(APP, "buildList") +
    fnSrc(APP, "lensLost") + fnSrc(APP, "wireCapAll") + fnSrc(APP, "renderRows") + constSrc(APP, "sectorWord") + constSrc(APP, "sectorOn") +
    constSrc(APP, "PREFS_KEY") + fnSrc(APP, "savePrefs") + TAB_TAP + "return { renderRows, tabNow };";
  const api = new Function("state", "$", "document", "refreshAlertSyms", "sortRows", "sortDirOf", "triggeredRecently",
    "isHighConviction", "esc", "sectorSortKey", "GRADE_VAR", "isFundReit", "rowHtml", "requestAnimationFrame",
    "VivekUtil", "window", "toggleRowOpen", "localStorage", body)(
    state, () => wrap, document, () => {}, (l) => l, () => "desc", () => false, () => false, esc,
    () => null, {}, (r) => !!r.is_product, (r) => `<div class="row-wrap" data-sym="${r.symbol}"></div>`, (fn) => { frames.push(fn); },
    { heldRow: () => (place && place.held) || "" }, { scrollY: (place && place.y) || 0, innerHeight: 844,
      VivekSector: place && place.words ? { word: (_m, s) => place.words(s), known: () => true } : null },
    (w) => { w.open = !w.open; }, localStorage);
  const active = () => btns.filter((b) => b.on).map((b) => b.dataset.tab + ":" + b.pressed).join(",");
  const opened = () => rows.filter((r) => r.open).map((r) => r.dataset.sym);
  const tap = (sym) => { const r = rows.find((x) => x.dataset.sym === sym); r.open = !r.open; };
  const settle = () => { while (frames.length) frames.shift()(); };
  return { state, wrap, active, render: api.renderRows, tabNow: api.tabNow, opened, tap, settle, saved,
    goes: () => goes, tab: (t) => btns.find((b) => b.dataset.tab === t) };
}
const symsIn = (html) => (html.match(/data-sym="[^"]+"/g) || []).map((m) => m.slice(10, -1));

test("a row he has open stays open when the list is drawn again, and only in that market", () => {
  // the 5-minute re-read, a filter and a sort each shut it, and the rows below
  // jumped up under whoever was reading (22 Dec 2026)
  const many = (n) => Array.from({ length: n }, (_, i) => ({ symbol: "S" + i, grade: "A+", dir: "LONG" }));
  const h = deckHarness({ data: { results: many(130) }, tab: "aplus" });
  h.render(); h.settle();
  assert.equal(symsIn(h.wrap.innerHTML).length, 130);
  assert.deepEqual(h.opened(), [], "nothing opens by itself");
  h.tap("S3"); h.tap("S121");               // one in the first rows drawn, one drawn frames later
  h.state.data = { results: many(130).reverse() };
  h.render();
  assert.deepEqual(h.opened(), ["S121"], "open again in the same paint, not a moment later");
  h.settle();
  assert.deepEqual(h.opened().sort(), ["S121", "S3"], "the refresh shut a row he had open");
  h.tap("S3");
  h.render(); h.settle();
  assert.deepEqual(h.opened(), ["S121"], "a row he shut stays shut");
  h.state.data = { results: many(100) };    // S121 left the list
  h.render(); h.settle();
  assert.deepEqual(h.opened(), []);
  h.tap("S7");
  h.state.market = "asx"; h.state.dataKey = "asx:vivek";
  h.render(); h.settle();
  assert.deepEqual(h.opened(), [], "the same ticker on another exchange is another share");
});

test("#92 the deck lists the fuller tab, lights it, says so in one line, and keeps the saved tab", () => {
  const h = deckHarness();
  h.render();
  assert.ok(h.wrap.innerHTML.startsWith('<div class="tab-note"'), h.wrap.innerHTML.slice(0, 80));
  assert.equal((h.wrap.innerHTML.match(/class="tab-note"/g) || []).length, 1, "one line");
  assert.ok(h.wrap.innerHTML.includes(">No A+ longs on this scan, so this is the A tab.</div>"));
  assert.ok(h.wrap.innerHTML.includes("Your saved tab is still A+"), "the tip names the saved tab");
  assert.deepEqual(symsIn(h.wrap.innerHTML), ["QNT"]);
  assert.equal(h.active(), "a:true", "the highlighted tab is the one listed");
  assert.equal(h.state.tab, "aplus", "the saved tab is not rewritten");
  assert.ok(!/placeholder/.test(h.wrap.innerHTML));

  // The side changes: A+ has a short, so the saved tab is back, with no note.
  h.state.vkDir = "SHORT";
  h.render();
  assert.deepEqual(symsIn(h.wrap.innerHTML), ["XMR"]);
  assert.equal(h.active(), "aplus:true");
  assert.ok(!/tab-note/.test(h.wrap.innerHTML));
});

test("coming back far down the list draws that far at once; a repaint never shortens the page under him", () => {
  const results = Array.from({ length: 200 }, (_, i) => ({ symbol: "S" + i, grade: "A+", dir: "LONG" }));
  const drawn = (place, paints = 1) => {
    const h = deckHarness({ data: { results } }, place);
    for (let i = 0; i < paints; i++) h.render();
    return symsIn(h.wrap.innerHTML).length;
  };
  assert.equal(drawn(), 40, "a fresh visit: 40 rows at once, the rest frame by frame");
  assert.equal(drawn({ held: "chart.html?m=crypto&s=S120&mode=vivek&src=deck" }), 140, "the row he left, and a screen past it");
  assert.equal(drawn({ held: "chart.html?m=crypto&s=GONE&mode=vivek&src=deck" }), 40, "a row that has left the list changes nothing");
  assert.ok(drawn({ y: 5000 }, 2) >= Math.ceil((5000 + 844) / 84), "a repaint draws every row down to the screen he is on (84px each on a phone)");
  // the first paint's entrance slide is for a list he has not seen yet
  assert.match(fnSrc(APP, "rowHtml"), /const enter = _rowsPainted \|\| VivekUtil\.heldRow\(\) \? "" : " row-in";/);
});

test("#92 a picked tab that is empty shows its own empty state, not another tab", () => {
  const h = deckHarness({ tabExplicit: true });
  h.render();
  assert.equal(h.active(), "aplus:true");
  assert.ok(!/tab-note/.test(h.wrap.innerHTML));
  assert.ok(h.wrap.innerHTML.includes("<h3>No setups match these filters</h3>"), h.wrap.innerHTML);
  assert.ok(h.wrap.innerHTML.includes("Longs only has no matches in CRYPTO on this tab"));
});

test("an empty list names the tabs that do hold the rows, better grade first, and a tap opens one with the filters kept", () => {
  // ASX, 22 Dec 2026: Break said 19 over an empty A+ list. All 19 are on
  // WATCH, and the message said "switch market/tab" without saying which.
  const some = (n, grade, type, dir = "LONG") => Array.from({ length: n }, (_, i) =>
    ({ symbol: `${grade}-${type}-${dir}-${i}`, grade, dir, entry_types: [type] }));
  const deck = (results, over) => {
    const h = deckHarness(Object.assign({ market: "asx", dataKey: "asx:vivek", vkEntry: new Set(["break"]), data: { results } }, over));
    h.render();
    return h;
  };
  const said = (h) => (/<h3>(.*?)<\/h3><p>(.*?)<\/p>/.exec(h.wrap.innerHTML) || []).slice(1).map((x) => x.replace(/<[^>]+>/g, ""));
  const asx = [...some(24, "A+", "retest"), ...some(20, "A", "reclaim"), ...some(19, "B+", "break"), ...some(9, "B+", "break", "SHORT")];
  const h = deck(asx);
  assert.deepEqual(said(h), ["No setups match these filters",
    "Longs only + break has no matches in ASX on this tab. They are on the WATCH tab"]);
  assert.deepEqual(h.goes().map((b) => b.label), ["WATCH tab"]);
  assert.deepEqual(h.saved, [], "drawing the message saves nothing");
  // the tap is a tap on that tab: same rows, same filters, same thing saved
  h.goes()[0].click();
  assert.equal(h.active(), "watch:true");
  assert.equal(symsIn(h.wrap.innerHTML).length, 19);
  assert.deepEqual([[...h.state.vkEntry], h.state.vkDir, h.state.tabExplicit], [["break"], "LONG", true]);
  const direct = deck(asx);
  direct.tab("watch").click();
  assert.equal(direct.saved.length, 1);
  assert.deepEqual(h.saved, direct.saved, "it must save what the tab itself saves, no more");
  assert.equal(h.wrap.innerHTML, direct.wrap.innerHTML);

  // two tabs have some: the better grade first, whichever tab he is on
  const two = deck([...some(57, "A+", "retest"), ...some(10, "B+", "break"), ...some(1, "A", "break")]);
  assert.equal(said(two)[1], "Longs only + break has no matches in ASX on this tab. They are on the A tab and the WATCH tab");
  two.goes()[0].click();
  assert.deepEqual(symsIn(two.wrap.innerHTML), ["A-break-LONG-0"]);
  // the second name is a press of its own tab, not of the first
  two.tab("aplus").click();
  two.goes()[1].click();
  assert.deepEqual([two.active(), symsIn(two.wrap.innerHTML).length], ["watch:true", 10]);
  const low = deck([...some(3, "WATCH", "retest"), ...some(2, "A", "break"), ...some(2, "A+", "break")], { tab: "watch", tabExplicit: true });
  assert.deepEqual(low.goes().map((b) => b.label), ["A+ tab", "A tab"]);

  // no tab has any, or only the first rows of the scan are here: the words as they were
  const old = ["No setups match these filters",
    "Longs only + break has no matches in ASX on this tab \u2014 tap a pill or filter to widen, or switch market/tab."];
  const none = deck([...some(24, "A+", "retest"), ...some(9, "B+", "break", "SHORT")]);
  assert.deepEqual([said(none), none.goes()], [old, []]);
  const head = deck([], { data: { results: asx, _head: true, _full_count: 200 } });
  assert.deepEqual([said(head), head.goes()], [old, []], "the first rows of a cached scan cannot say where the rest are");
});

test("#92 every tab empty for the side: the count and the side, not 'these filters'", () => {
  const rows = cryptoRows().map((r) => Object.assign(r, { dir: "SHORT" }));
  const h = deckHarness({ data: { results: rows } });
  h.render();
  assert.ok(h.wrap.innerHTML.includes("<h3>5 setups, none long</h3>"), h.wrap.innerHTML);
  assert.ok(h.wrap.innerHTML.includes("Tap ▼ Shorts to see them, or tap ▲ Longs again to list both sides."));
  assert.equal(h.active(), "aplus:true");
  assert.ok(!/tab-note/.test(h.wrap.innerHTML));

  const one = deckHarness({ vkDir: "SHORT", data: { results: [{ symbol: "QNT", grade: "A", dir: "LONG" }] } });
  one.render();
  assert.ok(one.wrap.innerHTML.includes("<h3>1 setup, none short</h3>"), one.wrap.innerHTML);
  assert.ok(one.wrap.innerHTML.includes("Tap ▲ Longs to see it, or tap ▼ Shorts again to list both sides."));
});

test("#92 a scan with no setups says so, whichever side is on", () => {
  for (const vkDir of ["LONG", "SHORT", null]) {
    const h = deckHarness({ vkDir, data: { results: [] } });
    h.render();
    assert.ok(h.wrap.innerHTML.includes("<h3>No setups on this scan</h3>"), String(vkDir) + h.wrap.innerHTML);
    assert.ok(!/these filters|none long|none short/.test(h.wrap.innerHTML));
  }
});

test("#92 a head-cache paint (the first rows only) never calls a tab empty", () => {
  // The first rows of the last payload, cached: an A+ short and an A long of
  // 40 setups. The A+ longs may be further down the full payload, so there is
  // no fallback and no "none long": the chosen tab, as before.
  const head = () => ({ results: cryptoRows().slice(0, 2), _head: true, _full_count: 40 });
  const h = deckHarness({ data: head() });
  assert.deepEqual([h.tabNow().auto, h.tabNow().partial], [false, true]);
  h.render();
  assert.equal(h.active(), "aplus:true");
  assert.ok(h.wrap.innerHTML.includes("<h3>No setups match these filters</h3>"), h.wrap.innerHTML);
  assert.ok(!/tab-note/.test(h.wrap.innerHTML));

  // All shorts in the head: still not "none long" (the longs may be below).
  const shorts = deckHarness({ data: { results: [cryptoRows()[0]], _head: true, _full_count: 40 } });
  shorts.render();
  assert.ok(!/none long/.test(shorts.wrap.innerHTML), shorts.wrap.innerHTML);
  // ...and a head with no count at all (an old cache entry) is read as partial.
  const old = deckHarness({ data: { results: cryptoRows().slice(0, 2), _head: true } });
  assert.equal(old.tabNow().partial, true);

  // A head that holds EVERY row (a small scan) is the whole payload.
  const whole = deckHarness({ data: { results: cryptoRows(), _head: true, _full_count: 5 } });
  assert.deepEqual([whole.tabNow().auto, whole.tabNow().partial], [true, false]);
  whole.render();
  assert.equal(whole.active(), "a:true");

  // The full payload lands on the first deck: now the fuller tab stands in.
  h.state.data = { results: cryptoRows() };
  h.render();
  assert.equal(h.active(), "a:true");
});

function prefsBoot(stored, search) {
  const mem = { "gbs:prefs": stored };
  const localStorage = { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = v; }, removeItem: (k) => { delete mem[k]; } };
  const state = { market: "asx", mode: "vivek", tab: "aplus", tabExplicit: false, sort: "score", sortDir: null,
    vkEntry: new Set(), vkDir: "LONG" };
  const body = ["PREFS_KEY", "SORT_CYCLE", "VALID_MARKETS", "VALID_TABS", "VALID_ENTRY", "isMarket", "isTab", "isSort",
    "isSortDir", "normDir"].map((n) => constSrc(APP, n)).join("") +
    fnSrc(APP, "loadPrefs") + fnSrc(APP, "savePrefs") + fnSrc(APP, "consumeViewApply") +
    "loadPrefs(); consumeViewApply(); return { state, savePrefs };";
  const out = new Function("state", "localStorage", "location", body)(state, localStorage, { search: search || "" });
  return { state: out.state, savePrefs: out.savePrefs, mem };
}

test("#92 a tab from storage is a preference; a tab from a link or a saved view was asked for", () => {
  assert.equal(prefsBoot('{"tab":"a"}', "").state.tabExplicit, false, "a stored tab may give way");
  assert.equal(prefsBoot("{}", "?m=crypto").state.tabExplicit, false, "a market link names no tab");
  const linked = prefsBoot('{"tab":"watch"}', "?tab=aplus&dirf=LONG").state;
  assert.deepEqual([linked.tab, linked.tabExplicit, linked.vkDir], ["aplus", true, "LONG"]);
  assert.equal(prefsBoot("{}", "?tab=nope").state.tabExplicit, false, "a junk tab names nothing");
  assert.equal(prefsBoot("{}", "?hc=1").state.tabExplicit, false, "a filter link names no tab");
});

test("#92 savePrefs stores the CHOSEN tab; the handlers mark a pick and a market switch clears it", () => {
  const b = prefsBoot('{"tab":"aplus"}', "");
  b.state.tabExplicit = false;        // the deck is showing another tab for this payload
  b.savePrefs();
  assert.equal(JSON.parse(b.mem["gbs:prefs"]).tab, "aplus");
  assert.ok(!/tabNow\(\)|tabExplicit/.test(fnSrc(APP, "savePrefs")), "savePrefs must not store the tab on screen");
  assert.ok(/state\.tab = b\.dataset\.tab; state\.tabExplicit = true; state\._showAll = false;\s+savePrefs\(\);/.test(APP),
    "a tapped tab is a pick, and is saved");
  assert.ok(/state\.market = b\.dataset\.market; state\._showAll = false;[\s\S]{0,260}state\.tabExplicit = false;/.test(APP),
    "a market switch turns the pick back into a preference");
  assert.ok(/order\.indexOf\(tabNow\(\)\.shown\)/.test(APP), "the arrow keys step from the tab on screen");
  assert.ok(/tab: tabNow\(\)\.shown,/.test(fnSrc(APP, "captureView")), "a saved view is the view on screen");
});

// What the sector's word does on the deck beside filtering it (2027-01-01).
test("a link, a saved view and the way back from a chart carry the sector; a coin and a word nobody uses are held to none", () => {
  assert.equal(prefsBoot("{}", "?sec=GOLD").state.vkSector, "GOLD");
  assert.equal(prefsBoot("{}", "?m=asx").state.vkSector, undefined, "a link that names none asks for nothing");
  assert.equal(prefsBoot('{"vkSector":"GOLD","sector":"GOLD"}', "").state.vkSector, undefined, "it is not a setting");
  const store = {}, location = {}, win = { VivekSector: { word: () => "GOLD", known: (w) => w === "GOLD" } };
  const state = { market: "asx", vkSector: "GOLD", vkEntry: new Set(["break"]), vkDir: "LONG", sort: "score" };
  const f = new Function("state", "window", "localStorage", "location", "tabNow",
    constSrc(APP, "PREFS_KEY") + constSrc(APP, "sectorOn") + fnSrc(APP, "captureView") + fnSrc(APP, "applyViewPreset") + "return { captureView, applyViewPreset, sectorOn };")(
    state, win, { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; } }, location, () => ({ shown: "a" }));
  const view = f.captureView();
  assert.equal(view.sector, "GOLD", "keepPlace stores this view too: the arrow on a chart comes back to it");
  f.applyViewPreset(view);
  assert.match(location.href, /^index\.html\?m=asx&tab=a&.*&sec=GOLD$/);
  assert.equal(JSON.parse(store["gbs:view-apply"]).sector, "GOLD");
  state.market = "crypto";
  assert.equal(f.sectorOn(), null, "a coin has no word: held to one, the list would be empty");
  Object.assign(state, { market: "asx", vkSector: "<img src=x>" });
  assert.deepEqual([f.sectorOn(), f.captureView().sector], [null, null], "an old link, or junk");
});

test("the SECTOR sort groups by the word, and by the exchange's own group only for a name without one", () => {
  const key = new Function("state", "window", constSrc(APP, "sectorWord") + constSrc(APP, "sectorSortKey") + "return sectorSortKey;")(
    { market: "asx" }, { VivekSector: { word: (_m, s) => (s === "BGL" ? "GOLD" : "") } });
  assert.deepEqual([key({ symbol: "BGL", sector: "Materials" }), key({ symbol: "NEW", sector: "Materials" }), key({ symbol: "NEW", sector: "~" })], ["GOLD", "Materials", null]);
});

test("an empty list names the sector as text, and a tapped row far down is drawn with the first batch", () => {
  const rows = Array.from({ length: 130 }, (_, i) => ({ symbol: "S" + i, grade: "A+", dir: "LONG", entry_types: [] }));
  const word = '<img src=x onerror="1">';
  const none = deckHarness({ market: "asx", dataKey: "asx:vivek", vkSector: word, tabExplicit: true, data: { results: rows } }, { words: () => "GOLD" });
  none.render();
  assert.ok(none.wrap.innerHTML.includes("img src=x") && !none.wrap.innerHTML.includes("<img"), none.wrap.innerHTML);
  const h = deckHarness({ market: "asx", dataKey: "asx:vivek", data: { results: rows }, _keep: "S100" });
  h.render();
  assert.ok(symsIn(h.wrap.innerHTML).length > 100, "drawn in a later frame, it could not be put back under the finger");
});

test("the button and an open menu follow the rows: on a market switch, a re-read and when the lens files land", () => {
  const b = { hidden: true, classList: { toggle(_c, on) { b.on = on; } }, firstElementChild: {} };
  let filled = 0;
  const state = { data: { results: [{ symbol: "BGL" }] } };
  const paint = (word, on) => new Function("state", "document", "sectorWord", "sectorOn", "refillSectorMenu", fnSrc(APP, "paintSectorBtn") + "return paintSectorBtn;")(
    state, { getElementById: () => b }, () => word, () => on, () => { filled++; })();
  paint("GOLD", "GOLD");
  assert.deepEqual([b.hidden, b.on, b.firstElementChild.textContent, filled], [false, true, "GOLD", 1]);
  paint("", null);
  assert.deepEqual([b.hidden, b.on, b.firstElementChild.textContent], [true, false, "Sector"], "coins: no words, no button");
  state.data = null; b.hidden = false; paint("", null);
  assert.equal(b.hidden, false, "left as it is while a market loads");
  assert.match(fnSrc(APP, "clearViewForSwitch"), /paintSectorBtn\(\);/, "the word of the market being left goes at once");
  assert.match(fnSrc(APP, "applyPayload"), /state\.confl = c;[\s\S]{0,160}paintSectorBtn\(\);/, "with Multi-lens on every line said … until the files landed, and went on saying it");
});

test("#92 the note has its muted rule", () => {
  const CSS = fs.readFileSync(path.join(ROOT, "public", "css", "styles.css"), "utf8");
  const m = /\.tab-note\s*\{([^}]*)\}/.exec(CSS);
  assert.ok(m, "styles.css must style .tab-note");
  assert.ok(/color:\s*var\(--muted-2\)/.test(m[1]), "muted text token: " + m[1]);
});

// ---------------------------------------------------------------------------
// #58 — a trigger on a bar that is still forming is current
// ---------------------------------------------------------------------------
// One case table, run here through the shipped JS and in
// tests/test_trigger_bar_forming_mirror.py through the engine.
const FORMING_CASES = JSON.parse(fs.readFileSync(
  path.join(ROOT, "tests", "fixtures", "trigger_bar_forming_cases.json"), "utf8")).cases;

// A Date that cannot read the clock: every instant must come from the scan.
class NoClock extends Date {
  constructor(...a) { if (!a.length) throw new Error("the test read the clock"); super(...a); }
  static now() { throw new Error("the test read the clock"); }
}
// The shipped rule over its shipped dependencies; only `state` is the test's.
function triggerKit(state, zones) {
  const body = [
    zones ? `const WEEKEND_TZ = ${JSON.stringify(zones)};` : constSrc(APP, "WEEKEND_TZ"),
    constSrc(APP, "SESSION_STALE"), constSrc(APP, "zonedInstant"),
    constSrc(APP, "BAR_END_OFFSET_DAYS"), constSrc(APP, "_barFinal"), constSrc(APP, "barFinalMs"),
    constSrc(APP, "triggerBarForming"), constSrc(APP, "RECENT_DAYS"),
    fnSrc(APP, "scanDateMs"), fnSrc(APP, "triggerState"), fnSrc(APP, "triggeredRecently"),
    fnSrc(APP, "barDay"), fnSrc(APP, "triggerTip"),
    "return { barFinalMs, triggerBarForming, triggerState, triggeredRecently, barDay, triggerTip, RECENT_DAYS, _barFinal };",
  ].join("\n");
  return new Function("state", "Date", body)(state || {}, NoClock);
}
const scanAt = (market, generated_at) => triggerKit({ market, data: { market, generated_at } });
// What the old line computed: scan minus the label, the label read at the
// runner's own midnight (so the comparison holds in any time zone).
const labelAge = (generated_at, bar) => (Date.parse(generated_at) - Date.parse(`${bar}T00:00:00`)) / 86400000;

const ASX_SCAN = "2026-12-22T16:44:43+11:00";      // the committed Tuesday closing scan
const NASDAQ_SCAN = "2026-12-21T16:14:04-05:00";   // the committed Monday closing scan
const CRYPTO_SCAN = "2026-12-22T09:24:16+00:00";

test("#58 the deck and the engine agree on every shared forming-bar case", () => {
  assert.ok(FORMING_CASES.length >= 30, "the shared case table went missing");
  const k = triggerKit();
  for (const c of FORMING_CASES) {
    assert.strictEqual(k.triggerBarForming(c.tf, c.bar, Date.parse(c.at), c.market), c.want,
      `${c.name} (${c.why})`);
  }
  // asked twice, answered the same (the answers are kept per market + bar)
  for (const c of FORMING_CASES) {
    assert.strictEqual(k.triggerBarForming(c.tf, c.bar, Date.parse(c.at), c.market), c.want, `again: ${c.name}`);
  }
  assert.strictEqual(k.triggerBarForming("1W", "2026-12-25", NaN, "asx"), null, "no scan instant = cannot tell");
  assert.strictEqual(k.triggerBarForming("1W", "2026-12-25", Date.parse(ASX_SCAN), "lse"), null, "a market with no clock here");
  assert.strictEqual(k.triggerBarForming("1W", "2026-12-25", Date.parse(ASX_SCAN), "toString"), null, "not a market");
});

test("#58 a bar is final at the session close on its last day, on the market's own clock", () => {
  const k = triggerKit();
  assert.equal(k.barFinalMs("1W", "2026-12-25", "asx"), Date.parse("2026-12-25T16:00:00+11:00"));
  assert.equal(k.barFinalMs("1W", "2026-12-25", "nasdaq"), Date.parse("2026-12-25T16:00:00-05:00"));
  assert.equal(k.barFinalMs("3D", "2026-12-21", "asx"), Date.parse("2026-12-23T16:00:00+11:00"), "a 3-day bar ends two days after its label");
  assert.equal(k.barFinalMs("3D", "2026-12-30", "nasdaq"), Date.parse("2027-01-01T16:00:00-05:00"), "across the year end");
  assert.equal(k.barFinalMs("1D", "2026-07-01", "asx"), Date.parse("2026-07-01T16:00:00+10:00"), "winter clock");
  assert.equal(k.barFinalMs("1D", "2026-07-01", "nasdaq"), Date.parse("2026-07-01T16:00:00-04:00"), "summer clock");
  assert.equal(k.barFinalMs("3D", "2026-12-21", "crypto"), Date.parse("2026-12-24T00:00:00Z"), "crypto: the end of the UTC day");
  assert.equal(k.barFinalMs("4H", "2026-12-21", "asx"), null);
  // a session whose zone went missing is "cannot tell", never the runner's own zone
  const noZone = triggerKit({}, { asx: "Australia/Sydney" });
  assert.equal(noZone.barFinalMs("1D", "2026-07-01", "nasdaq"), null);
  assert.equal(noZone.barFinalMs("1D", "2026-07-01", "asx"), Date.parse("2026-07-01T16:00:00+10:00"));
  // ... and a zone with no session table is "cannot tell" too, not a crash
  const noSession = triggerKit({}, { asx: "Australia/Sydney", lse: "Europe/London" });
  assert.equal(noSession.barFinalMs("1D", "2026-07-01", "lse"), null);
  // the kept answers never grow without bound, and stay right after a clear
  for (let i = 0; i < 1200; i++) k.barFinalMs("1D", `2026-01-01#${i}`, "asx");
  assert.ok(k._barFinal.size <= 502, "the kept answers must be bounded: " + k._barFinal.size);
  assert.equal(k.barFinalMs("1W", "2026-12-25", "asx"), Date.parse("2026-12-25T16:00:00+11:00"));
});

test("#58 a trigger on the forming weekly bar is current: age 0, not the label's negative age", () => {
  const row = { trigger_bar: "2026-12-25", headline_tf: "1W" };
  for (const [market, at] of [["asx", ASX_SCAN], ["nasdaq", NASDAQ_SCAN]]) {
    assert.ok(labelAge(at, row.trigger_bar) < -2, `${market}: the label is days AHEAD of the scan`);
    const k = scanAt(market, at);
    assert.deepEqual(k.triggerState(row), { recent: true, forming: true, age: 0 }, market);
    assert.strictEqual(k.triggeredRecently(row), true);
  }
});

test("#58 a forming 3-day bar is current too; its label is the day it started", () => {
  assert.deepEqual(scanAt("asx", ASX_SCAN).triggerState({ trigger_bar: "2026-12-21", headline_tf: "3D" }),
    { recent: true, forming: true, age: 0 });
  assert.deepEqual(scanAt("crypto", CRYPTO_SCAN).triggerState({ trigger_bar: "2026-12-21", headline_tf: "3D" }),
    { recent: true, forming: true, age: 0 });
  // the row's OWN timeframe places the label: the same label on a daily plan closed on Monday
  const daily = scanAt("asx", ASX_SCAN).triggerState({ trigger_bar: "2026-12-21", headline_tf: "1D" });
  assert.deepEqual([daily.recent, daily.forming], [true, false]);
});

test("#58 a completed bar is aged from its label exactly as before", () => {
  const cases = [
    ["asx", ASX_SCAN, "1D", "2026-12-22", true],                         // closed 44 minutes before the scan
    ["nasdaq", NASDAQ_SCAN, "1D", "2026-12-21", true],
    ["crypto", CRYPTO_SCAN, "1D", "2026-12-21", true],                   // yesterday's UTC bar
    ["asx", "2026-12-18T16:44:43+11:00", "1W", "2026-12-18", true],      // Friday's closing scan: the week is done
    ["asx", "2026-12-23T16:44:43+11:00", "3D", "2026-12-21", true],      // the bin's last day has closed
    ["asx", ASX_SCAN, "1W", "2026-12-11", false],                        // a halted name: last week's bar but one
    ["asx", ASX_SCAN, "1D", "2026-12-15", false],                        // a week-old daily bar
    ["nasdaq", NASDAQ_SCAN, "3D", "2026-12-12", false],
  ];
  for (const [market, at, tf, bar, recent] of cases) {
    const st = scanAt(market, at).triggerState({ trigger_bar: bar, headline_tf: tf });
    assert.strictEqual(st.forming, false, `${market} ${tf} ${bar} had closed`);
    assert.strictEqual(st.age, Math.max(0, labelAge(at, bar)), `${market} ${tf} ${bar}: the label's age`);
    assert.strictEqual(st.recent, recent, `${market} ${tf} ${bar}`);
    assert.strictEqual(st.recent, labelAge(at, bar) <= 3.5, "the old line's answer");
  }
});

test("#58 the limit is still RECENT_DAYS and a half, measured from the label", () => {
  const k0 = triggerKit();
  assert.equal(k0.RECENT_DAYS, 3);
  const bar = "2026-12-14";                                   // a Monday, long closed by the scans below
  const label = Date.parse(`${bar}T00:00:00`);
  const at = (days) => new Date(label + days * 86400000).toISOString();
  const row = { trigger_bar: bar, headline_tf: "1D" };
  assert.strictEqual(scanAt("asx", at(3.5)).triggeredRecently(row), true, "3.5 days is inside");
  assert.strictEqual(scanAt("asx", at(3.5 + 1 / 1440)).triggeredRecently(row), false, "a minute later is not");
  assert.strictEqual(scanAt("asx", at(3.5 + 1 / 1440)).triggerState(row).forming, false);
});

test("#58 a row the deck cannot place keeps the old arithmetic, and still never a negative age", () => {
  const k = scanAt("asx", ASX_SCAN);
  for (const row of [{ trigger_bar: "2026-12-25" }, { trigger_bar: "2026-12-25", headline_tf: "4H" }]) {
    assert.deepEqual(k.triggerState(row), { recent: true, forming: false, age: 0 }, JSON.stringify(row));
  }
  const old = k.triggerState({ trigger_bar: "2026-12-10", headline_tf: "4H" });
  assert.deepEqual([old.recent, old.forming], [false, false]);
  for (const row of [null, {}, { trigger_bar: "" }, { trigger_bar: "junk", headline_tf: "1W" }]) {
    assert.deepEqual(k.triggerState(row), { recent: false, forming: false, age: null }, JSON.stringify(row));
    assert.strictEqual(k.triggeredRecently(row), false);
  }
  // a payload that does not name its market falls back to the market on screen
  const bare = triggerKit({ market: "nasdaq", data: { generated_at: NASDAQ_SCAN } });
  assert.strictEqual(bare.triggerState({ trigger_bar: "2026-12-25", headline_tf: "1W" }).forming, true);
  // ... and the payload's own market wins over the button (a stale paint of the last market)
  const other = triggerKit({ market: "crypto", data: { market: "asx", generated_at: "2026-12-25T16:30:00+11:00" } });
  assert.strictEqual(other.triggerState({ trigger_bar: "2026-12-25", headline_tf: "1W" }).forming, false,
    "16:30 Sydney on the Friday: the ASX week closed half an hour ago (crypto's would still be running)");
});

test("#58 the chip's tooltip names a forming bar and keeps its old words for a completed one", () => {
  const k = scanAt("asx", ASX_SCAN);
  assert.equal(k.triggerTip({ trigger_bar: "2026-12-25", headline_tf: "1W" }),
    "Triggered on the weekly bar still forming (week ending Fri 25 Dec). It can change until that bar closes.");
  assert.equal(k.triggerTip({ trigger_bar: "2026-12-21", headline_tf: "3D" }),
    "Triggered on the 3-day bar still forming (Mon 21 Dec to Wed 23 Dec). It can change until that bar closes.");
  assert.equal(scanAt("crypto", CRYPTO_SCAN).triggerTip({ trigger_bar: "2026-12-22", headline_tf: "1D" }),
    "Triggered on the daily bar still forming (Tue 22 Dec). It can change until that bar closes.");
  assert.equal(k.triggerTip({ trigger_bar: "2026-12-22", headline_tf: "1D" }),
    "Triggered recently: the trigger fired on/near the latest bar");
  assert.equal(k.barDay("2026-12-30", 2), "Fri 1 Jan");
  assert.equal(k.barDay("2026-12-25T00:00:00"), "Fri 25 Dec");
  assert.equal(k.barDay("junk", 2), "");
  assert.equal(k.barDay(null), "");
});

test("#58 the chip, the filter and the count all read the one rule", () => {
  const badges = fnSrc(APP, "vkBadges");
  assert.ok(/if \(triggeredRecently\(r\)\)\s+out\.push\(`<span class="rbadge fresh" title="\$\{esc\(triggerTip\(r\)\)\}">/.test(badges),
    "the chip must carry the escaped tooltip");
  assert.equal(fnSrc(APP, "triggeredRecently").replace(/\s+/g, " ").trim(),
    "function triggeredRecently(r) { return triggerState(r).recent; }");
  // the list and the number on the button go through one filter (filterRows)
  assert.ok(/list = list\.filter\(triggeredRecently\);/.test(fnSrc(APP, "filterRows")), "the filter");
  assert.ok(/filterRows\(/.test(fnSrc(APP, "buildList")), "the list");
  assert.ok(/⚡ Triggered <b>\$\{left\(\{ recent: true \}\)\}<\/b>/.test(fnSrc(APP, "renderEntryFilters")), "the count");
  // the label is turned into an instant in ONE place: a second "scan minus
  // label" elsewhere would bring the negative age back
  assert.equal((APP.match(/trigger_bar\}T00:00:00/g) || []).length, 1);
  assert.ok(/trigger_bar\}T00:00:00/.test(fnSrc(APP, "triggerState")));
});

// ---------------------------------------------------------------------------
// The filter buttons — a number is the rows pressing the button leaves
// ---------------------------------------------------------------------------
// #vk-filters and #deck-pills as markup whose <button>s can be read and pressed:
// all the DOM the shipped renderEntryFilters and renderDeckPills ask for.
function strip() {
  const box = { html: "", btns: [], hidden: false };
  Object.defineProperty(box, "innerHTML", {
    get: () => box.html,
    set(v) {
      box.html = String(v);
      box.btns = [...box.html.matchAll(/<button ([^>]*)>([\s\S]*?)<\/button>/g)].map(([, attrs, body]) => {
        const dataset = {}, on = [];
        for (const [, k, val] of attrs.matchAll(/\sdata-([\w-]+)(?:="([^"]*)")?/g)) dataset[k] = val === undefined ? "" : val;
        const num = { textContent: (/<b>([^<]*)<\/b>/.exec(body) || [])[1] };
        return { attrs, dataset, num, lit: /is-active/.test(attrs), off: /\sdisabled/.test(attrs),
          title: unesc((/\stitle="([^"]*)"/.exec(attrs) || [])[1] || ""),
          addEventListener: (_t, f) => on.push(f), setAttribute() {}, press: () => on.forEach((f) => f()) };
      });
    },
  });
  const has = (b, sel) => (sel === ".vkf-chip" ? /class="vkf-chip/.test(b.attrs) : sel.slice(1, -1).replace(/^data-/, "") in b.dataset);
  box.querySelectorAll = (sel) => box.btns.filter((b) => has(b, sel));
  box.querySelector = (sel) => box.querySelectorAll(sel)[0] || null;
  return box;
}
// Between two markets there is no scan stamp and the trigger age falls back to
// the clock: here that is always the ASX scan's own instant.
class ScanClock extends NoClock { static now() { return Date.parse(ASX_SCAN); } }
// The shipped list, buttons, pills and every predicate they read. `aligned`
// {SYMBOL: "long"|"short"} stands for the other lenses' files (null = not landed).
function buttonsKit(stateOver, aligned) {
  const lens = (map) => map && { of: (sym) => (map[sym] ? { side: map[sym] } : null), all: () => Object.keys(map) };
  const state = Object.assign({ market: "asx", mode: "vivek", tab: "aplus", vkEntry: new Set(), vkDir: "LONG", vkRecent: false,
    vkHighConv: false, vkConfl: false, vkAtLevel: false, dimFunds: true, confl: lens(aligned) }, stateOver || {});
  const strips = { "#vk-filters": strip(), "#deck-pills": strip() };
  const other = {};
  const $ = (sel) => strips[sel] || (other[sel] = other[sel] || { textContent: "", title: "" });
  const nums = () => [...strips["#vk-filters"].btns, ...strips["#deck-pills"].btns.filter((b) => "pill" in b.dataset)]
    .map((b) => b.num).concat(["#count-aplus", "#count-a", "#count-watch"].map($));
  const document = { querySelectorAll: (sel) => {
    assert.equal(sel, "#tabs .seg-count, #vk-filters .vkf-chip b, #deck-pills [data-pill] b", "the numbers to blank");
    return nums();
  } };
  const calls = [];
  const body = [
    constSrc(APP, "viewKey"), constSrc(APP, "TAB_GRADES"), constSrc(APP, "VK_ENTRY"),
    ...["WEEKEND_TZ", "SESSION_STALE", "zonedInstant", "BAR_END_OFFSET_DAYS", "_barFinal", "barFinalMs", "triggerBarForming",
      "RECENT_DAYS", "FUND_NAME_KEYWORDS", "FUND_SECTOR_HINTS", "NON_OPERATING_SECTORS", "FUND_KW_RE", "deckCounts", "sectorWord", "sectorOn"].map((n) => constSrc(APP, n)),
    ...["scanDateMs", "triggerState", "triggeredRecently", "convictionCells", "isHighConviction", "isFundReit",
      "filterRows", "buildList", "lensLost", "rowsLeft", "renderEntryFilters", "renderDeckPills", "blankCounts", "clearViewForSwitch"].map((n) => fnSrc(APP, n)),
    "return { buildList, renderEntryFilters, renderDeckPills, clearViewForSwitch };"].join("\n");
  const PM = { CONFLUENCE_UNPROVEN: "note" };
  const api = new Function("state", "$", "document", "window", "PM", "esc", "Date", "sortRows", "sortDirOf",
    "renderRows", "savePrefs", "syncFundDim", "ensureActiveVisible", "paintSectorBtn", body)(
    state, $, document, { PM, VivekSector: { word: (_m, sym) => WORD(sym), known: () => true } }, PM, esc, ScanClock, (l) => l, () => "desc",
    () => calls.push("rows"), () => calls.push("prefs"), () => {}, () => {}, () => {});
  const paint = () => { api.renderEntryFilters(state.data); api.renderDeckPills(state.data); };
  // the rows on the three grade tabs, as the list builds them
  const listed = () => ["aplus", "a", "watch"].reduce((n, t) => n + api.buildList(t).length, 0);
  const key = (b) => b.dataset.pill || b.dataset.type || (b.dataset.high && "high") || (b.dataset.recent && "recent") || b.dataset.dir;
  const btn = (name) => [...strips["#vk-filters"].btns, ...strips["#deck-pills"].btns].find((b) => key(b) === name);
  const read = () => Object.fromEntries(["all", "reclaim", "retest", "break", "high", "recent", "LONG", "SHORT", "confl", "atlevel"]
    .map((k) => [k, btn(k).num.textContent]));
  return { state, api, paint, listed, btn, read, $, lens, calls };
}
// A third of the fixture's names are gold, the rest are two other words.
const WORD = (sym) => ["GOLD", "TECH", "RETAIL"][+String(sym).replace(/\D/g, "") % 3];
// Every mix of side, grade, entry types, trigger age, bot cell, level and fund.
function mixedRows() {
  const rows = [];
  const types = [["reclaim"], ["retest"], ["break"], ["reclaim", "retest"], []];
  let i = 0;
  for (const dir of ["LONG", "SHORT"]) for (const grade of ["A+", "A", "B+", "WATCH"]) for (const entry_types of types) {
    for (const fresh of [true, false]) {
      i++;
      const cell = i % 3 === 0;
      rows.push({ symbol: `S${i}`, name: `Company ${i}`, dir, grade, entry_types, at_level: i % 2 === 0, is_product: i % 5 === 0,
        headline_tf: "1D", trigger_bar: fresh ? "2026-12-22" : "2026-11-02",
        plans: cell ? { "1W": { armed: true, entry_trigger: i % 2 ? "break" : "reclaim" } } : { "3D": { armed: true, entry_trigger: "reclaim" } } });
    }
  }
  return rows;
}
const ASX_PAYLOAD = (results) => ({ setup_type: "vivek", market: "asx", generated_at: ASX_SCAN, results });
// Aligned names: some agree with the row's side, some point the other way, one is not on the deck.
const ALIGNED = () => {
  const m = { ELSEWHERE: "long" };
  mixedRows().forEach((r, i) => { if (i % 3 === 0) m[r.symbol] = i % 9 !== 3 ? r.dir.toLowerCase() : (r.dir === "LONG" ? "short" : "long"); });
  return m;
};
const PRESS = { all: { vkEntry: new Set() }, reclaim: { vkEntry: new Set(["reclaim"]) }, retest: { vkEntry: new Set(["retest"]) },
  break: { vkEntry: new Set(["break"]) }, high: { vkHighConv: true }, recent: { vkRecent: true }, LONG: { vkDir: "LONG" },
  SHORT: { vkDir: "SHORT" }, confl: { vkConfl: true }, atlevel: { vkAtLevel: true } };

// Does this fixture row belong on the list? Read off the row itself, with none
// of the deck's own tests: the list and the numbers share one filter, so a
// button that stopped filtering would leave them equal, and both wrong.
const belongs = (r, v, aligned) => (!v.vkEntry.size || r.entry_types.some((t) => v.vkEntry.has(t))) && (!v.vkDir || r.dir === v.vkDir) &&
  (!v.vkRecent || r.trigger_bar === "2026-12-22") && (!v.vkHighConv || (/^A/.test(r.grade) && !!r.plans["1W"])) &&
  (!v.vkConfl || aligned[r.symbol] === r.dir.toLowerCase()) && (!v.vkAtLevel || r.at_level) && (!v.vkSector || WORD(r.symbol) === v.vkSector);

test("buttons: every number is the rows that button leaves on the three tabs, whatever else is pressed", () => {
  const rows = mixedRows(), aligned = ALIGNED();
  const k = buttonsKit({ data: ASX_PAYLOAD(rows) }, aligned);
  let checked = 0, distinct = new Set();
  for (const vkDir of ["LONG", "SHORT", null]) for (const types of [[], ["reclaim"], ["retest", "break"]])
    for (const vkRecent of [false, true]) for (const vkHighConv of [false, true]) for (const vkConfl of [false, true]) for (const vkAtLevel of [false, true]) for (const vkSector of [null, "GOLD"]) {
      const now = { vkDir, vkEntry: new Set(types), vkRecent, vkHighConv, vkConfl, vkAtLevel, vkSector };
      Object.assign(k.state, now);
      k.paint();
      const shown = k.read();
      // the grade tabs follow the side and the sector, funds out, as the section bar does; a sector picked by name has its funds in
      const inTab = (g) => rows.filter((r) => g.includes(r.grade) && (vkSector || !r.is_product) && (!vkDir || r.dir === vkDir) && (!vkSector || WORD(r.symbol) === vkSector)).length;
      assert.deepEqual(["#count-aplus", "#count-a", "#count-watch"].map((id) => k.$(id).textContent), [inTab(["A+"]), inTab(["A"]), inTab(["B+", "WATCH"])], "the tabs");
      for (const name of Object.keys(PRESS)) {
        const then = { ...now, ...PRESS[name] }, mix = `${name} with ${JSON.stringify({ ...now, vkEntry: types })}`;
        Object.assign(k.state, then);
        const kept = rows.filter((r) => belongs(r, then, aligned));
        assert.equal(k.listed(), kept.length, `the list: ${mix}`);
        // the one number with its own basis: At level leaves the funds out (owner, 13 Aug), as the tabs do
        const want = name === "atlevel" && !vkSector ? kept.filter((r) => !r.is_product).length : kept.length;
        assert.equal(shown[name], String(want), mix);
        checked++; distinct.add(want);
      }
    }
  assert.equal(checked, 3 * 3 * 32 * 10);
  assert.ok(distinct.size > 15, "the fixture must tell the filters apart");
});

test("buttons: Longs by default counts longs, Shorts shorts, and neither pressed both", () => {
  // two longs and three shorts; XMR is the one aligned name, and it is a short
  const rows = cryptoRows().map((r) => Object.assign(r, { entry_types: ["reclaim"] }));
  const k = buttonsKit({ market: "crypto", data: ASX_PAYLOAD(rows) }, { XMR: "short" });
  k.paint();
  let n = k.read();
  assert.deepEqual([n.all, n.reclaim, n.retest, n.LONG, n.SHORT, n.confl], ["2", "2", "0", "2", "3", "0"]);
  k.btn("SHORT").press();
  n = k.read();
  assert.deepEqual([n.all, n.reclaim, n.LONG, n.SHORT, n.confl], ["3", "3", "2", "3", "1"]);
  k.btn("SHORT").press();                      // again = both sides
  n = k.read();
  assert.equal(k.state.vkDir, null);
  assert.deepEqual([n.all, n.reclaim, n.LONG, n.SHORT, n.confl], ["5", "5", "2", "3", "1"]);
});

test("buttons: Multi-lens counts and lists a row only when the lenses agree on ITS side", () => {
  const rows = ["L1", "L2", "L3", "S1"].map((symbol) =>
    ({ symbol, dir: symbol === "S1" ? "SHORT" : "LONG", grade: "A", entry_types: ["reclaim"], plans: {} }));
  // L2 is a long whose lenses agree on short; L3 is not aligned at all
  const k = buttonsKit({ data: ASX_PAYLOAD(rows) }, { L1: "long", L2: "short", S1: "short" });
  k.paint();
  assert.equal(k.read().confl, "1");
  k.btn("confl").press();
  assert.deepEqual(k.api.buildList("a").map((r) => r.symbol), ["L1"]);
  k.btn("LONG").press();                       // both sides
  assert.equal(k.read().confl, "2");
  assert.deepEqual(k.api.buildList("a").map((r) => r.symbol), ["L1", "S1"]);
});

test("buttons: a press on either strip repaints the numbers on both", () => {
  const k = buttonsKit({ data: ASX_PAYLOAD(mixedRows()) }, ALIGNED());
  k.paint();
  const before = k.read();
  k.btn("reclaim").press();
  const one = k.read();
  assert.equal(String(k.listed()), before.reclaim, "Reclaim left the number it showed");
  assert.notEqual(one.confl, before.confl, "the Multi-lens pill did not follow the Reclaim button");
  const promised = one.confl;
  k.btn("confl").press();
  assert.equal(String(k.listed()), promised, "Multi-lens left the number it showed");
  const two = k.read();
  assert.notEqual(two.all, one.all, "the filter buttons did not follow the Multi-lens pill");
  k.btn("all").press();
  assert.equal(String(k.listed()), two.all);
  assert.ok(k.calls.filter((c) => c === "rows").length === 3, "the list is rebuilt on every press");
});

test("buttons: Bot cells follows the side, and its title says who the bot leaves out", () => {
  const k = buttonsKit({ data: ASX_PAYLOAD(mixedRows()) }, {});
  k.paint();
  const longs = k.state.data.results.filter((r) => r.dir === "LONG" && /^A/.test(r.grade) && r.plans["1W"]).length;
  assert.ok(longs > 0);
  assert.equal(k.read().high, String(longs), "the default view counts longs only: the side the bot trades");
  assert.match(k.btn("high").title, /on the side shown\. Funds and listed products are counted too; the bot takes none of them, and no shorts\./);
});

test("buttons: with the lens files still on their way Multi-lens says so and hides nothing else", () => {
  const k = buttonsKit({ data: ASX_PAYLOAD(mixedRows()) }, null);
  k.paint();
  assert.equal(k.read().confl, "…");
  assert.equal(k.read().LONG, "40");
  // pressed before they land (or on when the market is switched): what any
  // button would leave is not known yet. It said 0, and Shorts went dead.
  k.btn("confl").press();
  for (const [name, n] of Object.entries(k.read())) assert.equal(n, "…", name);
  assert.equal(k.btn("SHORT").off, false, "Shorts was switched off until the files landed");
  k.state.confl = k.lens(ALIGNED());
  k.paint();
  assert.equal(k.read().confl, String(k.listed()));
  assert.ok(+k.read().SHORT > 0 && +k.read().atlevel > 0, "real numbers once they land");
});

test("buttons: a cold market switch leaves no number of the old market on screen", () => {
  const k = buttonsKit({ data: ASX_PAYLOAD(mixedRows()) }, ALIGNED());
  k.paint();
  k.$("#scan-sub").textContent = "80 setups · 1,848 scanned";
  k.$("#scan-funnel .sf-body").textContent = "2064 listed → 1848 scanned → 80 setups";
  k.state.market = "nasdaq";
  k.api.clearViewForSwitch();
  // the open Pipeline fold and the amber notes went on describing the old scan
  assert.equal(k.$("#scan-funnel .sf-body").textContent, "–", "the Pipeline fold");
  for (const id of ["#scan-fresh", "#scan-degraded"]) assert.equal(k.$(id).hidden, true, id);
  const blank = () => { for (const [name, n] of Object.entries(k.read())) assert.equal(n, "–", `${name} still shows ${n}`); };
  blank();
  for (const id of ["#count-aplus", "#count-a", "#count-watch", "#scan-sub"]) assert.equal(k.$(id).textContent, "–", id);
  // the Ignition file lands on its own clock and repaints the strip meanwhile (it used to print 0/0/0)
  k.api.renderDeckPills(k.state.data);
  blank();
  for (const id of ["#count-aplus", "#count-a", "#count-watch"]) assert.equal(k.$(id).textContent, "–", id);
  // a press while the new market loads changes the filter, never brings a number back
  k.btn("retest").press();
  assert.ok(k.state.vkEntry.has("retest"));
  blank();
  k.btn("atlevel").press();
  assert.ok(k.state.vkAtLevel);
  blank();
  // the new market's payload: real numbers again
  k.state.data = ASX_PAYLOAD(mixedRows());
  k.paint();
  assert.notEqual(k.read().LONG, "–");
});

// ---------------------------------------------------------------------------
// The other lenses' files — coming, or not read: never "nothing matches", never 0
// ---------------------------------------------------------------------------
const PMS = fs.readFileSync(path.join(ROOT, "public", "js", "phasemap-shared.js"), "utf8");
// The shipped loader over a made-up network: `files` maps a url to its body, or
// to a status, "junk" (a 200 that is not JSON) or "dead" (cut off or timed out).
function loader(files) {
  const asked = [];
  const fetchTimeout = (url) => {
    asked.push(url);
    assert.ok(url in files, `asked for ${url}`);
    const a = files[url];
    return a === "dead" ? Promise.reject(new Error("timed out"))
      : Promise.resolve({ ok: typeof a !== "number", status: typeof a === "number" ? a : 200,
        json: async () => { if (a === "junk" || typeof a === "number") throw new SyntaxError("not JSON"); return a; } });
  };
  const loadConfluence = new Function("fetchTimeout", constSrc(PMS, "PM_ACTIVE_STATES") + fnSrc(PMS, "loadPhaseMapRows") +
    fnSrc(PMS, "loadConfluence") + "return loadConfluence;")(fetchTimeout);
  return { asked, loadConfluence };
}
// AAA lines up on all three lenses, BBB on VIVEK + Specs, CCC (a short) on VIVEK + PhaseMap.
const PM_ROWS = () => [{ ticker: "AAA", state: "SWEPT", direction: "bullish" }, { ticker: "CCC", state: "RUNNING", direction: "bearish" },
  { ticker: "BBB", state: "INVALIDATED", direction: "bullish" }];
const lensFiles = (over, market = "asx") => Object.assign({
  [`data/${market}_vivek.json`]: { results: [{ symbol: "AAA", dir: "LONG" }, { symbol: "BBB", dir: "LONG" }, { symbol: "CCC", dir: "SHORT" }] },
  [`data/phasemap/${market}/confluence.json`]: { rows: PM_ROWS() },
  [`data/phasemap/${market}/latest.json`]: { results: PM_ROWS() },
  [`data/${market}_spec.json`]: { results: [{ symbol: "AAA" }, { symbol: "BBB" }] } }, over);
const joined = (c) => c.all().map((x) => `${x.ticker} ${x.side} ${x.lenses.join("+")}`);
const UNREAD = { "a 404": 404, "a 500": 500, "not JSON": "junk", "cut off": "dead", "null": null, "a bare list": [], "no list": {},
  "a word for a list": { rows: "x", results: "x" }, "an object for a list": { rows: {}, results: {} } };

test("lens files: the loader names the lens it could not read, and still joins the others", async () => {
  const all = await loader(lensFiles()).loadConfluence("asx");
  assert.deepEqual([joined(all), all.missing],
    [["AAA long VIVEK+PHASEMAP+SPECS", "BBB long VIVEK+SPECS", "CCC short VIVEK+PHASEMAP"], []]);
  const PM = "data/phasemap/asx/";
  for (const [how, bad] of Object.entries(UNREAD)) {
    const read = async (over) => { const c = await loader(lensFiles(over)).loadConfluence("asx"); return [joined(c), c.missing]; };
    assert.deepEqual(await read({ "data/asx_spec.json": bad }), [["AAA long VIVEK+PHASEMAP", "CCC short VIVEK+PHASEMAP"], ["Specs"]], how);
    assert.deepEqual(await read({ [PM + "confluence.json"]: bad, [PM + "latest.json"]: bad }),
      [["AAA long VIVEK+SPECS", "BBB long VIVEK+SPECS"], ["PhaseMap"]], how);
    assert.deepEqual(await read({ [PM + "confluence.json"]: bad }), [joined(all), []], `${how}: the full PhaseMap file stands in for the slim one`);
    assert.deepEqual(await read({ [PM + "confluence.json"]: bad, [PM + "latest.json"]: bad, "data/asx_spec.json": bad }),
      [[], ["PhaseMap", "Specs"]], how);
    assert.deepEqual((await read({ "data/asx_vivek.json": bad }))[1], ["VIVEK"], how);
  }
});

test("lens files: an empty list is an answer, a hole in a list is skipped, and crypto has no Specs file to miss", async () => {
  const none = await loader(lensFiles({ "data/phasemap/asx/confluence.json": { rows: [] }, "data/asx_spec.json": { results: [] } })).loadConfluence("asx");
  assert.deepEqual([joined(none), none.missing], [[], []]);
  const holes = await loader(lensFiles({ "data/phasemap/asx/confluence.json": { rows: [null, ...PM_ROWS()] },
    "data/asx_spec.json": { results: [null, { symbol: "AAA" }] } })).loadConfluence("asx", { results: [null, { symbol: "AAA", dir: "LONG" }] });
  assert.deepEqual([joined(holes), holes.missing], [["AAA long VIVEK+PHASEMAP+SPECS"], []]);
  const files = lensFiles({}, "crypto");
  delete files["data/crypto_spec.json"];            // the made-up network refuses a url it does not have
  const ok = loader(files), c = await ok.loadConfluence("crypto", files["data/crypto_vivek.json"]);
  assert.deepEqual([c.missing, ok.asked], [[], ["data/phasemap/crypto/confluence.json"]]);
  const down = await loader(Object.assign(files, { "data/phasemap/crypto/confluence.json": 503, "data/phasemap/crypto/latest.json": "dead" }))
    .loadConfluence("crypto", files["data/crypto_vivek.json"]);
  assert.deepEqual(down.missing, ["PhaseMap"], "Specs is never named on crypto");
});

test("buttons: with a lens not read, a number it could change is a floor (5+) or a dash, never a 0", () => {
  const rows = mixedRows(), aligned = ALIGNED();
  const seen = new Set();
  // some names found without the missing lens, then none at all
  for (const [found, missing, words] of [[aligned, ["PhaseMap"], "PhaseMap"], [{}, ["PhaseMap", "Specs"], "PhaseMap and Specs"]]) {
    const k = buttonsKit({ data: ASX_PAYLOAD(rows) }, found);
    k.state.confl.missing = missing;
    for (const vkConfl of [false, true]) for (const vkDir of ["LONG", "SHORT", null]) for (const types of [[], ["reclaim"]])
      for (const vkRecent of [false, true]) for (const vkHighConv of [false, true]) for (const vkAtLevel of [false, true]) {
        const now = { vkDir, vkEntry: new Set(types), vkRecent, vkHighConv, vkConfl, vkAtLevel };
        Object.assign(k.state, now);
        k.paint();
        for (const [name, shown] of Object.entries(k.read())) {
          const then = { ...now, ...PRESS[name] };
          const n = (v) => rows.filter((r) => belongs(r, v, found) && !(name === "atlevel" && r.is_product)).length;
          const got = n(then), most = n({ ...then, vkConfl: false });   // most = the rows there are to ask that lens about
          const want = !then.vkConfl || got === most ? String(got) : got ? `${got}+` : "–";
          assert.equal(String(shown), want, `${name} with ${JSON.stringify({ ...now, vkEntry: types })}, ${words} not read`);
          seen.add(want.replace(/\d+/, (d) => (d === "0" ? "0" : "n")));
        }
        assert.equal(k.btn("SHORT").off, k.read().SHORT === "0" && vkDir !== "SHORT", "only a real 0 switches Shorts off");
        assert.ok(k.btn("confl").title.startsWith(`Couldn't load ${words}, so names may be missing. `), k.btn("confl").title);
      }
  }
  assert.deepEqual([...seen].sort(), ["0", "n", "n+", "–"], "the fixture must reach every kind of answer");
  // every lens read (or a stand-in that does not say): plain numbers, plain title
  for (const missing of [[], undefined]) {
    const k = buttonsKit({ data: ASX_PAYLOAD(rows), vkConfl: true }, {});
    k.state.confl.missing = missing;
    k.paint();
    assert.equal(k.read().confl, "0");
    assert.ok(!/Couldn't/.test(k.btn("confl").title));
  }
});

test("empty list: Multi-lens says its files are loading, or which it could not load, and only then 'no match'", () => {
  const lens = (missing, side) => ({ of: () => (side ? { side } : null), all: () => [], missing });
  const h = deckHarness({ vkConfl: true, confl: null });
  const said = (confl) => { h.state.confl = confl; h.render(); return (/<h3>(.*?)<\/h3><p>(.*?)<\/p>/.exec(h.wrap.innerHTML) || []).slice(1); };
  const loading = ["Loading the lens files…", "Multi-lens can't tell which setups line up until they are in."];
  assert.deepEqual(said(null), loading);
  assert.equal((h.wrap.innerHTML.match(/placeholder/g) || []).length, 1, "in the empty list's own place, nothing added");
  assert.equal(said(lens([]))[0], "No setups match these filters", "every file read: as before");
  assert.equal(said({ of: () => null, all: () => [] })[0], "No setups match these filters", "a stand-in that does not say is not a failure");
  for (const [missing, words] of [[["PhaseMap"], "PhaseMap"], [["PhaseMap", "Specs"], "PhaseMap and Specs"], [["VIVEK", "PhaseMap", "Specs"], "VIVEK, PhaseMap and Specs"]]) {
    assert.deepEqual(said(lens(missing)), [`Couldn't load ${words}`,
      "So Multi-lens can't tell if any setup here lines up. It tries again at the next refresh, or tap ⨂ Multi-lens to see the setups without it."]);
  }
  // names found with one lens missing: just the names (the pill's "+" says there may be more)
  assert.deepEqual(said(lens(["Specs"], "long")), []);
  assert.deepEqual(symsIn(h.wrap.innerHTML), ["QNT"]);
  assert.ok(!/Couldn't|Loading/.test(h.wrap.innerHTML));
  // nothing here to ask the lenses about: "no match" is true whatever the files say
  h.state.vkAtLevel = true;
  for (const confl of [null, lens(["PhaseMap"])]) assert.equal(said(confl)[0], "No setups match these filters");
  // a scan with no setups, or none on this side, says that first
  h.state.vkAtLevel = false; h.state.data = { results: [] };
  assert.equal(said(null)[0], "No setups on this scan");
  // Multi-lens off: the list does not wait for the files
  const off = deckHarness({ confl: null });
  off.render();
  assert.deepEqual(symsIn(off.wrap.innerHTML), ["QNT"]);
});

// ---------------------------------------------------------------------------
// applyPayload — the scanned count, and another market's alignments
// ---------------------------------------------------------------------------
// The shipped applyPayload; every paint it calls is recorded with the
// alignments (state.confl) it was given at that moment.
function payloadKit(stateOver, noLoader) {
  const state = Object.assign({ market: "asx", mode: "vivek", data: null, dataKey: null, staleView: false,
    confl: null, vkConfl: false }, stateOver || {});
  const els = {}, paints = [], lens = [];
  const $ = (sel) => (els[sel] = els[sel] || { textContent: "", title: "" });
  const seen = (what) => () => paints.push([what, state.confl]);
  const PM = { loadConfluence: () => { let res; const p = new Promise((r) => { res = r; }); lens.push(res); return p; } };
  const noop = () => {};
  const apply = new Function("state", "$", "window", "PM", "document", "updateVisitDiff", "ensureSidecars", "applySectorMap",
    "updateScanTitle", "scanStaleness", "renderFreshness", "renderFunnel", "renderEntryFilters", "renderDeckPills",
    "renderRows", "notifyTriples", "checkPriceAlerts", "paintSectorBtn",
    constSrc(APP, "viewKey") + COVERAGE_SRC + fnSrc(APP, "applyPayload") + "return applyPayload;")(
    state, $, noLoader ? {} : { PM }, PM, { querySelector: () => null, getElementById: () => null }, noop, noop, noop, noop,
    () => ({ weekendNote: "" }), noop, noop, seen("filters"), seen("pills"), seen("rows"), noop, noop, noop);
  return { state, apply, $, paints, lens };
}
// The deck's coverage reader and its three config mirrors, taken from the shipped file.
const COVERAGE_SRC = constSrc(APP, "COVERAGE_PRICEABLE_AMBER_PCT") + constSrc(APP, "COVERAGE_LOW_PCT") +
  constSrc(APP, "COVERAGE_MIN_UNIVERSE") + fnSrc(APP, "scanCoverage");
const HEADER = (over) => Object.assign({ scanned: 1848, universe_size: 2064, coverage_pct: 90, from_cache: 0, fresh: 1848,
  schema_version: 5, code_sha: "efe06d1", results: Array.from({ length: 207 }, () => ({})) }, over || {});

test("scanned: the line under the title counts the names with prices, and its tooltip names the list", () => {
  const k = payloadKit();
  k.apply(HEADER());
  assert.equal(k.$("#scan-sub").textContent, "207 setups · 1,848 scanned");
  assert.equal(k.$("#scan-sub").title, "90% coverage of the 2,064 listed · schema v5 · built from efe06d1");
  k.apply(HEADER({ from_cache: 7, fresh: 169, scanned: 176, universe_size: 201, coverage_pct: 88 }));
  assert.equal(k.$("#scan-sub").title.split(" · schema")[0], "88% coverage of the 201 listed (169 fresh · 7 cached)");
  // a file from before `scanned` still says something, and 0 scanned is 0, not the list's length
  const old = HEADER(); delete old.scanned;
  k.apply(old);
  assert.equal(k.$("#scan-sub").textContent, "207 setups · 2,064 scanned");
  k.apply(HEADER({ scanned: 0, results: [] }));
  assert.equal(k.$("#scan-sub").textContent, "0 setups · 0 scanned");
});

// ---------------------------------------------------------------------------
// Coverage over the lines a feed can price (owner, 24 Dec 2026, his number 10)
// ---------------------------------------------------------------------------
const scanCoverage = new Function(COVERAGE_SRC + "return scanCoverage;")();
const ASX_FLOOR = pull("COVERAGE_PRICEABLE_AMBER_PCT").asx, LOW = pull("COVERAGE_LOW_PCT");
// the live ASX header of 24 Dec 2026
const PRICEABLE = (over) => HEADER(Object.assign({ priceable: 1856, not_priceable: 208, coverage_priceable_pct: 99.6 }, over || {}));

test("coverage: the ASX reads the lines that can be priced, and says how many were left out", () => {
  const c = scanCoverage(PRICEABLE(), "asx");
  assert.deepEqual([c.priceable, c.pct, c.low, c.floor], [true, 99.6, false, ASX_FLOOR]);
  assert.equal(c.long, "99.6% coverage of the 1,856 lines that can be priced");
  assert.equal(c.note, "208 lines have no price feed and are left out");
  assert.equal(c.short, "99.6% coverage of what can be priced");
  // the wording never leans on a dash
  assert.ok(!/[-\u2013\u2014]/.test(c.long + c.note + c.short));
  assert.equal(scanCoverage(PRICEABLE({ not_priceable: 1, priceable: 2063 }), "asx").note, "1 line has no price feed and is left out");
  assert.equal(scanCoverage(PRICEABLE({ not_priceable: 0, priceable: 2064 }), "asx").note, "");
  assert.equal(scanCoverage(PRICEABLE({ from_cache: 7, fresh: 1841 }), "asx").long,
    "99.6% coverage of the 1,856 lines that can be priced (1841 fresh · 7 cached)");
});

test("coverage: the ASX goes amber under its floor on the priceable figure, not on the every-line one", () => {
  assert.equal(ASX_FLOOR, 95);
  // 90% of every line was the healthy reading: no amber. 94.9% of what can be priced: amber.
  assert.equal(scanCoverage(PRICEABLE({ coverage_pct: 90, coverage_priceable_pct: ASX_FLOOR }), "asx").low, false);
  assert.equal(scanCoverage(PRICEABLE({ coverage_pct: 85, coverage_priceable_pct: ASX_FLOOR - 0.1 }), "asx").low, true,
    "a scan missing some 90 real names read 85 and lit nothing under the old rule");
  // a tiny list (a --limit run) never lights it, as before
  assert.equal(scanCoverage(PRICEABLE({ universe_size: 40, coverage_priceable_pct: 50 }), "asx").low, false);
});

test("coverage: a file without the new keys, and a market with no floor, read as they did", () => {
  const old = scanCoverage(HEADER(), "asx");
  assert.deepEqual([old.priceable, old.pct, old.low, old.floor, old.note], [false, 90, false, LOW, ""]);
  assert.equal(old.long, "90% coverage of the 2,064 listed");
  assert.equal(old.short, "90% coverage");
  assert.equal(scanCoverage(HEADER({ coverage_pct: LOW - 1 }), "asx").low, true);
  assert.equal(scanCoverage(HEADER({ coverage_pct: LOW }), "asx").low, false);
  // one key missing or not a number is "without the new keys", never NaN on screen
  for (const bad of [{ priceable: undefined }, { not_priceable: null }, { coverage_priceable_pct: "99.6" }, { priceable: 0 }]) {
    const c = scanCoverage(PRICEABLE(bad), "asx");
    assert.equal(c.priceable, false, JSON.stringify(bad));
    assert.ok(!/NaN|undefined|null/.test(c.long + c.short + c.note));
  }
  // crypto carries the keys too (88.6 most days) and keeps the old rule: no amber at 89
  const crypto = scanCoverage(HEADER({ scanned: 178, universe_size: 201, coverage_pct: 89, priceable: 201, not_priceable: 0,
    coverage_priceable_pct: 88.6 }), "crypto");
  assert.deepEqual([crypto.priceable, crypto.pct, crypto.low], [false, 89, false]);
  assert.equal(crypto.long, "89% coverage of the 201 listed");
  assert.deepEqual(Object.keys(pull("COVERAGE_PRICEABLE_AMBER_PCT")), ["asx"], "a market added here changes what its pill says: the owner's call");
  assert.equal(scanCoverage({ results: [] }, "asx"), null);
  assert.equal(scanCoverage(null, "asx"), null);
});

function freshKit(market) {
  const box = { hidden: false, className: "", textContent: "", title: "", innerHTML: "" };
  const render = new Function("state", "$", "window", "timeAgo", "EXPECTED_SCHEMA", "scanStaleness", "sessionStaleness", "fmtTime",
    COVERAGE_SRC + fnSrc(APP, "renderFreshness") + "return renderFreshness;")(
    { market }, () => box, {}, () => "5m ago", 5, () => ({ weekdays: 0, weekendNote: "" }), () => ({ stale: false }),
    () => "24 Dec, 6:24 pm");
  return { box, render };
}

test("coverage: the pill stays away on a healthy ASX scan and turns amber under 95% of what can be priced", () => {
  const k = freshKit("asx");
  k.render(Object.assign(PRICEABLE(), { setup_type: "vivek", generated_at: "2026-12-24T18:24:00+11:00" }));
  assert.equal(k.box.hidden, true, "99.6% is healthy: the old 90% reading was never amber either");
  assert.equal(k.box.title, "Generated 24 Dec, 6:24 pm · 99.6% coverage of the 1,856 lines that can be priced · " +
    "208 lines have no price feed and are left out · built from efe06d1");
  k.render(Object.assign(PRICEABLE({ coverage_pct: 85, coverage_priceable_pct: 94.2 }), { setup_type: "vivek" }));
  assert.equal(k.box.hidden, false);
  assert.equal(k.box.className, "scan-fresh warn");
  assert.equal(k.box.textContent, "⟳ 5m ago  ·  94.2% coverage of what can be priced  ·  schema v5");
  // a file from before the keys: 85% of every line is not amber, 79% is, and the title says nothing new
  k.render(Object.assign(HEADER({ coverage_pct: 85 }), { setup_type: "vivek" }));
  assert.equal(k.box.hidden, true);
  assert.equal(k.box.title, "Generated 24 Dec, 6:24 pm · built from efe06d1");
  k.render(Object.assign(HEADER({ coverage_pct: 79 }), { setup_type: "vivek" }));
  assert.equal(k.box.textContent, "⟳ 5m ago  ·  79% coverage  ·  schema v5");
  // crypto at its everyday 88.6 stays quiet
  const c = freshKit("crypto");
  c.render(Object.assign(HEADER({ universe_size: 201, coverage_pct: 89, priceable: 201, not_priceable: 0, coverage_priceable_pct: 88.6 }),
    { setup_type: "vivek" }));
  assert.equal(c.box.hidden, true);
});

test("coverage: the line under the title carries the same words in its tooltip", () => {
  const k = payloadKit();
  k.apply(PRICEABLE());
  assert.equal(k.$("#scan-sub").textContent, "207 setups · 1,848 scanned");
  assert.equal(k.$("#scan-sub").title, "99.6% coverage of the 1,856 lines that can be priced · " +
    "208 lines have no price feed and are left out · schema v5 · built from efe06d1");
});

test("scanned: the shrunken-list warning still reads the list, not the names with prices", () => {
  const body = fnSrc(APP, "applyPayload");
  assert.ok(/const uni = \+\(d\.universe_size \?\? d\.scanned \?\? 0\);\s+const bad = floor && uni > 0 && uni < floor;/.test(body));
});

test("a market switch: the first paint never uses the last market's alignments; a refresh keeps its own", async () => {
  const asxLens = { all: () => [] }, usLens = { all: () => [] };
  const k = payloadKit({ vkConfl: true });
  const asx = HEADER(), us = HEADER({ scanned: 1406, universe_size: 1406 });
  k.apply(asx);
  k.lens[0](asxLens);
  await null; await null;
  assert.strictEqual(k.state.confl, asxLens);
  assert.deepEqual(k.paints.slice(-3).map((p) => p[0]).sort(), ["filters", "pills", "rows"],
    "with Multi-lens on, the filter buttons are counted again when the lens files land");
  k.paints.length = 0;
  k.apply(HEADER());                       // the same market, a newer scan
  assert.ok(k.paints.length === 3 && k.paints.every((p) => p[1] === asxLens), "a refresh blinked the alignments away");
  k.lens[1](asxLens);
  await null; await null;
  k.paints.length = 0;
  k.state.market = "nasdaq";
  k.apply(us);                             // a warm switch: the payload is already here
  assert.ok(k.paints.length === 3 && k.paints.every((p) => p[1] === null), "NASDAQ was painted with the ASX alignments");
  k.lens[2](usLens);
  await null; await null;
  assert.strictEqual(k.state.confl, usLens);
  // Multi-lens off: the filter buttons do not count with it, so they are not repainted
  k.state.vkConfl = false; k.paints.length = 0;
  k.apply(HEADER());
  k.lens[3](usLens);
  await null; await null;
  assert.deepEqual(k.paints.slice(3).map((p) => p[0]).sort(), ["pills", "rows"]);
});

test("lens files: away and back shows the same payload, and the old read's late failure never replaces the new answer", async () => {
  const k = payloadKit({ vkConfl: true });
  const asx = HEADER(), us = HEADER();
  const lens = (missing) => ({ all: () => [], missing });
  const land = async (i, c) => { k.lens[i](c); await null; await null; return k.state.confl; };
  k.apply(asx);                                                 // read 0 hangs
  k.state.market = "nasdaq"; k.apply(us);
  k.state.market = "asx"; k.apply(asx);                         // the cached payload again: read 2
  assert.equal(await land(0, lens(["PhaseMap", "Specs"])), null, "read 2 is still out: loading, not failed");
  const good = lens([]);
  assert.strictEqual(await land(2, good), good);
  assert.strictEqual(await land(0, lens(["PhaseMap"])), good);
  // the refresh after a failed read asks again, and its answer stands
  k.apply(HEADER());
  assert.deepEqual((await land(3, lens(["Specs"]))).missing, ["Specs"]);
  k.apply(HEADER());
  assert.strictEqual(await land(4, good), good);
  // a cold switch: the old market's files land while the new scan is still coming
  k.apply(HEADER());
  Object.assign(k.state, { market: "crypto", data: null, dataKey: null, confl: null });
  k.paints.length = 0;
  assert.equal(await land(5, good), null);
  assert.deepEqual(k.paints, [], "the old market's numbers were painted under the new button");
});

test("lens files: with the loader's own script missing the deck says not loaded, never 'loading' for good", () => {
  const k = payloadKit({ vkConfl: true }, true);
  k.apply(HEADER());
  assert.equal(k.lens.length, 0);
  assert.equal(k.paints.length, 3);
  for (const [what, confl] of k.paints) assert.deepEqual([confl.missing, confl.of("AAA"), confl.all()], [["the lens files"], null, []], what);
});

test("the Pipeline fold: the list is 'listed', the names with prices are 'scanned', and no count has two names", async () => {
  const hist = { dataset: { market: "asx" }, innerHTML: "" };
  const box = { hidden: true, innerHTML: "", open: true, querySelector: (s) => (s === ".sf-hist" ? hist : null), addEventListener() {} };
  const history = { markets: { asx: { t: ["2026-12-21T05:44:00Z", "2026-12-22T05:44:43Z"], scanned: [1850, 1848], with_data: [1850, 1848],
    published: [210, 207], floor_killed: [205, 210], arriving: [3, 0] } } };
  const run = new Function("$", "state", "esc", "fetchT", constSrc(APP, "funnelSeries") + constSrc(APP, "sparkline") +
    fnSrc(APP, "renderFunnel") + "return renderFunnel;")(
    () => box, { market: "asx" }, esc, async () => ({ ok: true, json: async () => history }));
  run({ setup_type: "vivek", funnel: { universe: 2064, with_data: 1848, no_setup: 1431, illiquid_setup: 210, below_score: 0,
    no_plan: 0, errors: 0, setups: 207, arriving: 0, illiquid_sample: [] } });
  assert.ok(box.innerHTML.includes('<div class="sf-line">2064 listed → 1848 scanned → 207 setups (1431 no setup · 210 illiquid)</div>'), box.innerHTML);
  assert.ok(!/with data|2064 scanned/.test(box.innerHTML));
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual((hist.innerHTML.match(/sf-hist-label">[^<]*/g) || []).map((x) => x.split(">")[1]),
    ["scanned", "published", "floor-killed", "arriving"]);
  assert.ok(/sf-hist-label">scanned<\/span>[\s\S]*?1850 → 1848/.test(hist.innerHTML), hist.innerHTML);
});

// ---------------------------------------------------------------------------
// #55 — the SMA-proxy chip for ANY plan the row shows
// ---------------------------------------------------------------------------
const unesc = (h) => String(h).replace(/&#(\d+);/g, (_, n) => String.fromCharCode(+n));
const titleOf = (h) => unesc((/title="([^"]*)"/.exec(h) || [])[1] || "");
const labelOf = (h) => unesc(String(h).replace(/<[^>]*>/g, ""));
const proxyKit = () => new Function("esc", [
  constSrc(APP, "TF_DOTS"), constSrc(APP, "proxyPlans"), constSrc(APP, "mergeDetail"),
  fnSrc(APP, "smaProxyChip"), fnSrc(APP, "proxyDetailChip"),
  "return { proxyPlans, mergeDetail, smaProxyChip, proxyDetailChip };"].join("\n"))(esc);

// Shaped like the 22 Dec ASX scan's SX2: a 3D headline on a true 200, a weekly
// plan on 102 bars. The summary row's plans are the five drift-pin fields.
const SX2 = { symbol: "SX2", headline_tf: "3D", sma_proxy: false, sma_window: 200,
  plans: { "1W": { armed: false, entry_trigger: null, structural_tps: 1, direction: "short" },
           "3D": { armed: true, entry_trigger: "break", structural_tps: 2, direction: "short" },
           "1D": { armed: false, entry_trigger: null, structural_tps: 0, direction: "short" } } };
const SX2_FULL = { plans: {
  "1W": { armed: false, sma_proxy: true, sma_window: 102, level: 1.21 },
  "3D": { armed: true, sma_proxy: false, sma_window: 200, level: 1.3 },
  "1D": { armed: false, sma_proxy: false, sma_window: 200, level: 1.28 },
  "4H": { armed: false, sma_proxy: true, sma_window: 150, level: 1.29 } } };

test("#55 a full plan says it is a proxy itself; the 4H plan is not one the row shows", () => {
  const k = proxyKit();
  const merged = k.mergeDetail(SX2, { SX2: SX2_FULL }, true);
  assert.deepEqual(k.proxyPlans(merged), [{ tf: "1W", l: "W", bars: 102 }]);
  // both the weekly and the 3-day plan short (crypto SPYX on the 22 Dec scan): the dots' order
  const spyx = { headline_tf: "1D", sma_proxy: false, plans: {
    "3D": { sma_proxy: true, sma_window: 181 }, "1D": { sma_proxy: false, sma_window: 200 },
    "1W": { sma_proxy: true, sma_window: 78 } } };
  assert.deepEqual(k.proxyPlans(spyx), [{ tf: "1W", l: "W", bars: 78 }, { tf: "3D", l: "3D", bars: 181 }]);
  // only the boolean true is the flag, and a window that is not a number is not printed
  assert.deepEqual(k.proxyPlans({ plans: { "1W": { sma_proxy: 1, sma_window: 50 }, "3D": { sma_proxy: "true" } } }), []);
  assert.deepEqual(k.proxyPlans({ plans: { "1W": { sma_proxy: true, sma_window: "86" }, "1D": { sma_proxy: true, sma_window: NaN } } }),
    [{ tf: "1W", l: "W", bars: null }, { tf: "1D", l: "D", bars: null }]);
  for (const junk of [null, undefined, {}, { plans: null }, { plans: "x" }, { plans: { "1W": null } }]) {
    assert.deepEqual(k.proxyPlans(junk), [], JSON.stringify(junk));
  }
});

test("#55 a summary row says it in the sparse row-level map: sma_proxy_plans {tf: bars}", () => {
  const k = proxyKit();
  const row = Object.assign({}, SX2, { sma_proxy_plans: { "3D": 151, "1W": 102, "4H": 150 } });
  assert.deepEqual(k.proxyPlans(row), [{ tf: "1W", l: "W", bars: 102 }, { tf: "3D", l: "3D", bars: 151 }]);
  // no map on the row (the payload on 22 Dec): the collapsed row does not guess
  assert.deepEqual(k.proxyPlans(SX2), []);
  // a listed timeframe is short whatever its value; the value is only the bar count
  assert.deepEqual(k.proxyPlans({ sma_proxy_plans: { "1W": null, "1D": "x" } }),
    [{ tf: "1W", l: "W", bars: null }, { tf: "1D", l: "D", bars: null }]);
  assert.deepEqual(k.proxyPlans({ sma_proxy_plans: { "1W": 101.6 } }), [{ tf: "1W", l: "W", bars: 102 }]);
  for (const junk of ["1W", 7, true, null, ["1W"], "1W,3D,1D"]) assert.deepEqual(k.proxyPlans({ sma_proxy_plans: junk }), [], String(junk));
  // only the map's OWN keys count
  assert.deepEqual(k.proxyPlans({ sma_proxy_plans: Object.create({ "1W": 50 }) }), []);
});

test("#55 the row's own pair is the headline plan's, folded in once at its timeframe", () => {
  const k = proxyKit();
  assert.deepEqual(k.proxyPlans({ sma_proxy: true, sma_window: 69, headline_tf: "3D" }), [{ tf: "3D", l: "3D", bars: 69 }]);
  assert.deepEqual(k.proxyPlans({ sma_proxy: true, sma_window: 69 }), [{ tf: "1D", l: "D", bars: 69 }], "no headline_tf = the daily plan");
  assert.deepEqual(k.proxyPlans({ sma_proxy: false, sma_window: 69, headline_tf: "3D" }), []);
  assert.deepEqual(k.proxyPlans({ sma_window: 69, headline_tf: "3D" }), [], "absent flag = no claim");
  for (const notTrue of [1, "true", "yes", {}]) {
    assert.deepEqual(k.proxyPlans({ sma_proxy: notTrue, sma_window: 69, headline_tf: "3D" }), [], "only the boolean true is the flag");
  }
  // one entry per timeframe; the plan's own window wins, then the map's, then the row's
  const all = { sma_proxy: true, sma_window: 70, headline_tf: "1W", sma_proxy_plans: { "1W": 71 },
    plans: { "1W": { sma_proxy: true, sma_window: 72 } } };
  assert.deepEqual(k.proxyPlans(all), [{ tf: "1W", l: "W", bars: 72 }]);
  delete all.plans;
  assert.deepEqual(k.proxyPlans(all), [{ tf: "1W", l: "W", bars: 71 }]);
  delete all.sma_proxy_plans;
  assert.deepEqual(k.proxyPlans(all), [{ tf: "1W", l: "W", bars: 70 }]);
});

test("#55 a headline proxy keeps the chip it always had; other short plans ride its tooltip", () => {
  const k = proxyKit();
  const head = { symbol: "GGP", sma_proxy: true, sma_window: 69, headline_tf: "3D" };
  const before = k.smaProxyChip(head);                       // the pre-#55 call: the headline pair alone
  assert.equal(labelOf(before), "SMA proxy · 69 bars");
  assert.equal(titleOf(before), "Not enough history for a true 200-bar SMA: the level was measured on 69 bars");
  assert.equal(k.smaProxyChip(head, k.proxyPlans(head)), before, "its own timeframe adds nothing");
  const more = Object.assign({}, head, { sma_proxy_plans: { "1W": 40, "3D": 69 } });
  const chip = k.smaProxyChip(more, k.proxyPlans(more));
  assert.equal(labelOf(chip), "SMA proxy · 69 bars", "the label stays the level on the row");
  assert.equal(titleOf(chip), "Not enough history for a true 200-bar SMA: the level was measured on 69 bars. Also short on history: W 40 bars");
  assert.ok(/class="rbadge proxywarn"/.test(chip));
  // no window on the headline: still no number invented
  assert.equal(labelOf(k.smaProxyChip({ sma_proxy: true }, k.proxyPlans({ sma_proxy: true }))), "SMA proxy");
});

test("#55 a true-200 headline with a short weekly or 3-day plan wears the chip, naming the plan", () => {
  const k = proxyKit();
  const row = Object.assign({}, SX2, { sma_proxy_plans: { "1W": 102 } });
  const chip = k.smaProxyChip(row, k.proxyPlans(row));
  assert.equal(labelOf(chip), "SMA proxy · W");
  assert.ok(/^<span class="rbadge proxywarn" title="[^"<>]*">[^<>]*<\/span>$/.test(chip), chip);
  assert.equal(titleOf(chip), "Not enough history for a true 200-bar SMA on another plan this row shows: W 102 bars. " +
    "The entry, stop and targets on the row are the 3D plan's, which stands on a full 200.");
  const two = { headline_tf: "1D", sma_proxy: false, sma_proxy_plans: { "1W": 78, "3D": 181 } };
  assert.equal(labelOf(k.smaProxyChip(two, k.proxyPlans(two))), "SMA proxy · W+3D");
  assert.ok(/W 78 bars, 3D 181 bars\. /.test(titleOf(k.smaProxyChip(two, k.proxyPlans(two)))));
  // a row that never said whether its headline is a proxy gets no "full 200" claim
  const silent = { headline_tf: "1D", sma_proxy_plans: { "1W": 78 } };
  assert.equal(titleOf(k.smaProxyChip(silent, k.proxyPlans(silent))),
    "Not enough history for a true 200-bar SMA on another plan this row shows: W 78 bars. The entry, stop and targets on the row are the 1D plan's.");
  // a window that did not come through: the plan is still named
  assert.equal(titleOf(k.smaProxyChip({ sma_proxy: false, sma_proxy_plans: { "1W": null } }, [{ tf: "1W", l: "W", bars: null }]))
    .includes("this row shows: W. "), true);
  // nothing short, nothing shown
  assert.equal(k.smaProxyChip(SX2, k.proxyPlans(SX2)), "");
  assert.equal(k.smaProxyChip({ sma_proxy: false, sma_window: 200 }, []), "");
  assert.equal(k.smaProxyChip(null, []), "");
  // the timeframe name comes from the payload: it is escaped
  const odd = k.smaProxyChip({ headline_tf: '"><img src=x>', sma_proxy: false }, [{ tf: "1W", l: "W", bars: 9 }]);
  assert.ok(!/<img|"><|=x>/.test(odd), odd);
  // ... and so is whatever a caller hands in as the plan's letter
  for (const r of [{ sma_proxy: false }, { sma_proxy: true, sma_window: 50, headline_tf: "1D" }]) {
    const crafted = k.smaProxyChip(r, [{ tf: "1W", l: "<b>W</b>", bars: 9 }]);
    assert.ok(!/<b>|<\/b>/.test(crafted), crafted);
  }
});

test("#55 the expanded row has the full plans: its chip names every short plan with its bars", () => {
  const k = proxyKit();
  // today's payload: nothing on the collapsed row, the detail sidecar knows
  assert.equal(k.smaProxyChip(SX2, k.proxyPlans(SX2)), "");
  const merged = k.mergeDetail(SX2, { SX2: SX2_FULL }, true);
  const chip = k.proxyDetailChip(merged);
  assert.equal(labelOf(chip), "SMA proxy · W 102 bars");
  assert.ok(/class="rbadge proxywarn"/.test(chip));
  assert.equal(titleOf(chip), "Not enough history for a true 200-bar SMA on this plan: the level is the average of the bars there are.");
  const both = k.proxyDetailChip({ headline_tf: "1W", sma_proxy: true, sma_window: 78, plans: {
    "1W": { sma_proxy: true, sma_window: 78 }, "3D": { sma_proxy: true, sma_window: 181 }, "1D": { sma_proxy: false, sma_window: 200 } } });
  assert.equal(labelOf(both), "SMA proxy · W 78 bars · 3D 181 bars");
  assert.ok(/on these plans: /.test(titleOf(both)));
  assert.equal(k.proxyDetailChip(k.mergeDetail(SX2, { SX2: { plans: { "1W": { sma_proxy: false, sma_window: 200 } } } }, true)), "");
  assert.equal(k.proxyDetailChip(null), "");
  const detail = fnSrc(APP, "detailHtmlVivek");
  assert.ok(/\$\{proxyDetailChip\(r\)\}/.test(detail), "the expanded panel must carry it");
  assert.ok(/const proxy = smaProxyChip\(r, proxyPlans\(r\)\);\s+if \(proxy\) out\.push\(proxy\);/.test(fnSrc(APP, "vkBadges")),
    "the collapsed row's chip must read every shown plan");
});

// The phone rule (UI100 #32): at most two chips, each WHOLE, warnings first.
// The shipped rowChips + vkBadges, with only the other badges' sources stubbed.
function chipKit() {
  const body = [
    constSrc(APP, "RB_LONG"), constSrc(APP, "TRIG_LABEL"), constSrc(APP, "TF_DOTS"), constSrc(APP, "proxyPlans"),
    fnSrc(APP, "smaProxyChip"), fnSrc(APP, "vkBadges"),
    constSrc(APP, "CHIP_CAP"), constSrc(APP, "chipLabel"), constSrc(APP, "chipLen"), fnSrc(APP, "rowChips"),
    "return { rowChips, chipLen, chipLabel, PHONE_CHIP_CHARS, CHIP_CAP_PHONE, smaProxyChip, proxyPlans };",
  ].join("\n");
  return new Function("esc", "state", "window", "isFundReit", "hiconvBadge", "triggeredRecently", "triggerTip", "sectorWord", body)(
    esc, { confl: null }, {}, (r) => !!r._fund,
    (r) => (r._cell ? `<span class="rbadge hiconv" title="Bot cell: 1W reclaim">Bot cell</span>` : ""),
    (r) => !!r._trig, () => "Triggered recently", (r) => r._word || "");
}
// the chips a phone shows: the ones rowChips left without the PC-only class
const phoneChips = (html) => (html.match(/<span class="[^"]*"[^>]*>(?:[^<]|<span class="rb-long">[^<]*<\/span>)*<\/span>/g) || [])
  .filter((h) => !/class="rc-pc |chip-more/.test(h)).map((h) => labelOf(h.replace(/<span class="rb-long">[^<]*<\/span>/g, "")));

test("#55 a phone row keeps two WHOLE chips: every proxy label fits beside the fund warning", () => {
  const k = chipKit();
  assert.deepEqual([k.CHIP_CAP_PHONE, k.PHONE_CHIP_CHARS], [2, 34]);
  const fund = { _fund: true, _cell: true, _trig: true, entry_trigger: "reclaim", level_tf: "weekly", headline_tf: "1D", sma_proxy: false };
  const maps = [{ "1W": 102 }, { "3D": 151 }, { "1D": 60 }, { "1W": 102, "3D": 151 }, { "1W": 102, "1D": 60 },
    { "3D": 151, "1D": 60 }, { "1W": 102, "3D": 151, "1D": 60 }];
  for (const m of maps) {
    const html = k.rowChips(Object.assign({}, fund, { sma_proxy_plans: m }), []);
    const shown = phoneChips(html);
    const want = "SMA proxy · " + ["1W", "3D", "1D"].filter((tf) => tf in m).map((tf) => ({ "1W": "W", "3D": "3D", "1D": "D" }[tf])).join("+");
    assert.deepEqual(shown, ["⚠ FUND / REIT", want], JSON.stringify(m));
    assert.ok(/class="rbadge chip-more cm-phone"[^>]*>\+4</.test(html), "the rest are counted, not cut: " + html);
  }
  // the headline form at its longest (three digits of bars)
  for (const w of [9, 69, 199]) {
    const html = k.rowChips({ _fund: true, _cell: true, sma_proxy: true, sma_window: w, headline_tf: "1W", sma_proxy_plans: { "3D": 150 } }, []);
    assert.deepEqual(phoneChips(html), ["⚠ FUND / REIT", `SMA proxy · ${w} bars`]);
  }
});

test("the sector's word leads a phone's chip line and is never the one dropped: a long one leaves room for one chip, not two", () => {
  const k = chipKit(), lowrr = `<span class="chip warn" title="R:R under the minimum">LOW R:R</span>`;
  const row = { _cell: true, _trig: true, entry_trigger: "break", level_tf: "weekly", headline_tf: "1D", sma_proxy: false, sma_proxy_plans: { "1W": 102 } };
  const two = phoneChips(k.rowChips(row, [lowrr]));
  assert.equal(two.length, 2);
  const at = (w) => phoneChips(k.rowChips(Object.assign({ _word: w }, row), [lowrr]));
  assert.deepEqual([at("GOLD"), at("MINING SERVICES")], [two, [two[0]]]);
});

test("#55 the proxy chip ranks with the warnings, ahead of the decorative badges and the cap", () => {
  const k = chipKit();
  const row = { _cell: true, _trig: true, entry_trigger: "break", level_tf: "weekly", headline_tf: "1D", sma_proxy: false,
    sma_proxy_plans: { "1W": 102 } };
  const lowrr = `<span class="chip warn" title="R:R under the minimum">LOW R:R</span>`;
  const html = k.rowChips(row, [lowrr]);
  assert.deepEqual(phoneChips(html), ["SMA proxy · W", "LOW R:R"], "two warnings lead on a phone");
  // on a PC row (three chips) it is never the one folded into "+N"
  const pc = (html.match(/<span class="[^"]*"[^>]*>(?:[^<]|<span class="rb-long">[^<]*<\/span>)*<\/span>/g) || [])
    .filter((h) => !/chip-more/.test(h)).map((h) => labelOf(h));
  assert.deepEqual(pc.slice(0, 2), ["SMA proxy · W", "LOW R:R"]);
  assert.equal(pc.length, 3);
  // without the map there is no proxy chip at all, and the row is as it was
  const plain = k.rowChips(Object.assign({}, row, { sma_proxy_plans: undefined }), []);
  assert.ok(!/proxywarn/.test(plain), plain);
});

// ---------------------------------------------------------------------------
(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("ok    " + n); }
    catch (e) { console.error("FAIL  " + n + "\n      " + (e && e.message)); process.exitCode = 1; }
  }
  console.log(process.exitCode ? "\nSOME DECK-TRUTH TESTS FAILED" : `\nALL ${passed} deck-truth tests passed`);
})();
