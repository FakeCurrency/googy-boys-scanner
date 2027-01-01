#!/usr/bin/env node
/* The journal's money arithmetic — TOP100 Tier 2 (#30, #33; #25 and #26 went
   with the manual journal, 2026-09-21 — their history is kept below).

   Four fixes, one theme: every one of them was a number the page reported with
   full confidence that was quietly measuring something other than what its
   label said. None of them threw, none of them rendered a dash, and none of
   them disagreed with any other number on the page — which is exactly why they
   survived. A wrong total that contradicts the chart beside it gets noticed in
   an afternoon; a wrong total that the chart agrees with gets trusted for
   months.

     #25  Closed-trade R dropped the un-booked remainder of the position. The
          FULL ladder sums to 0.90, so even a perfect winner left a 10% runner
          unpriced — every completed VIVEK winner on the page was under-reported.
          And `computeCloseOutcome` clones the trade through the SAME resolver,
          so the close preview was wrong by precisely the same amount as the
          outcome it predicted. The two never disagreed.
     #26  `_init` was an enumerable boolean, so it round-tripped through
          localStorage and KV and froze `risk_usd` at whatever constants the
          first device to open the row happened to be holding. Forever, on every
          device, because the early return fired before any sizing ran.
     #30  Max drawdown walked `closed` in store order. For the bot book that is
          market-by-market, so every NASDAQ trade of the year lands before the
          first ASX one and the "worst drawdown" described a sequence of trades
          that never happened in that order.
     #33  The TP ladder was a hand-typed JS copy of VIVEK_TP_SCALE_LONG/SHORT
          with nothing comparing them — the one sizing constant on the page that
          structurally could not raise the drift warning the others could.

   Like test/journal_review.test.js and test/journal_stale.test.js, this runs the
   REAL functions sliced out of the shipped file. Re-typing them here
   would produce a suite that passes forever against a copy of the bug.

   Run with: node test/journal_money.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();

const SRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); console.log(`  ✓  ${name}`); passed++; }
  catch (e) {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("journal_money.test.js"));
    console.error(`  ✗  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  }
}
function suite(name) { console.log(`\n── ${name} ──`); }

function slice(startMarker, endMarker) {
  const a = SRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — was it renamed?`);
  const b = SRC.indexOf(endMarker, a);
  assert.ok(b > a, `could not find the end of "${startMarker}"`);
  return SRC.slice(a, b + endMarker.length);
}
// The shipped formatter memo (DTF / NF): the sliced formatters below call it,
// in whichever harness they run, so it is made a global once, from the
// shipped source.
Object.assign(globalThis, new Function(
  slice("const _fmtMemo = new Map();", "const NF = (loc, o) => _memoFmt(Intl.NumberFormat, \"n\", loc, o);")
  + "\nreturn { DTF, NF };")());

// ── the real money path, lifted whole ────────────────────────────────────────
// Everything below the constants is SHIPPED CODE. The constants are declared
// here because in the file they are `let`s mutated by an async fetch, and this
// suite is about the arithmetic, not about the fetch. They are set to the
// file's own fallbacks so a test that reasons about dollars reasons about the
// same numbers the offline page would show.
// Everything a date, a set of rules or a reason is written with (25 Dec 2026), for
// every context below that prints one.
const WORDS = slice("const rulesName = ", ";\n") + "\n" + slice("const cap1 = ", ";\n") + "\n" + slice("const { MONTHS, dayMonth: prDate", ";\n") + "\n"
  + slice("const TF_NAME =", ";\n") + "\n"
  + slice("const { exitKey: reasonKey", ";\n") + "\n";
const ctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, VivekUtil: globalThis.VivekUtil });
vm.runInContext(
  "let EQUITY = 150000, POSITION_NOTIONAL = 2500, RISK_PCT = 0.35;\n"
  + "let SCALE = { long: [0.25, 0.50, 0.15], short: [0.50, 0.25, 0.15] };\n"
  + "const isCryptoTrade = (t) => (t.market || t.asset_type) === 'crypto';\n"
  + "let FX_AUDUSD = 0.66;\n"
  + slice("const round = (v, n)", ";\n") + "\n"
  + slice("function marketOf(t) {", "\n  }") + "\n"
  + slice("const rOf = (price, entry, risk, isLong)", ";\n") + "\n"
  + "let RULES_GEN = 1;\n"
  + slice("const isAudRow = (t) =>", ";\n") + "\n"
  + slice("const fxOf = (t) =>", ";\n") + "\n"
  + slice("const dollarsOf = (t) =>", ";\n") + "\n"
  + slice("function exitMs(t) {", "\n  }") + "\n"
  + slice("const byExit = (closed) =>", ";\n") + "\n"
  + slice("function stats(closed, openN) {", "\n  }") + "\n"
  // ── the open-positions sort (2026-08-07) ──
  // paintOpen is the DOM half and is stubbed; everything that
  // DECIDES an order is real code lifted out of the shipped file.
  + slice("const scanPrice = new Map()", ";\n") + "\n"
  + slice("const MARKET_TZ =", ";\n") + "\n"
  + slice("function openedMs(t) {", "\n  }") + "\n"
  + slice("const { cmpNullLast } = VivekUtil;", "\n") + "\n"
  + slice("const rfmt = (r) =>", ";\n") + "\n"
  + slice("const OPEN_SORT_KEYS =", ";\n") + "\n"
  + slice("const OPEN_SORT_FIRST =", ";\n") + "\n"
  + slice("let openSort = {", ";") + "\n"
  + "let detail = true;\n" + slice("const PLAIN_SORTS =", ";\n") + "\n" + slice("const sortNow = ", ";\n") + "\n"
  + slice("function openMetric(t, side) {", "\n  }") + "\n"
  + slice("const openSortValue = (t, side, key) =>", ";\n") + "\n"
  + slice("function sortedOpen(list, side) {", "\n  }") + "\n"
  + "let painted = [];\n"
  + "function paintOpen(side) { painted.push(side); }\n"
  + slice("function setOpenSort(key) {", "\n  }") + "\n"
  + "this.stats = stats; this.byExit = byExit; this.openedMs = openedMs;"
  + "this.cmpNullLast = cmpNullLast; this.rfmt = rfmt;"
  + "this.bumpGen = () => { RULES_GEN++; }; this.gen = () => RULES_GEN;"
  + "this.openMetric = openMetric; this.sortedOpen = sortedOpen;"
  + "this.setOpenSort = setOpenSort; this.scanPrice = scanPrice;"
  + "this.sortState = () => ({ ...openSort }); this.setDetail = (on) => { detail = on; };"
  + "this.resetSort = () => { openSort = { key: 'opened', dir: -1 }; painted = []; };"
  + "this.painted = () => painted.slice();",
  ctx);
const { stats, byExit, openedMs, cmpNullLast, rfmt } = ctx;
const { openMetric, sortedOpen, setOpenSort, scanPrice, sortState, resetSort, painted, setDetail } = ctx;

// CODE-only view of the source. A substring ban that reads its own explanatory
// comment as the offence passes forever against the bug it describes — this
// file's comments name `localStorage` and `.sort(` deliberately.
const CODE = SRC.split("\n")
  .filter((l) => !/^\s*(\/\/|\/\*|\*)/.test(l))
  .join("\n");

// A closed VIVEK long with round numbers: entry 100, stop 90, so 1R = 10 points.
// Exit at 130 is +3R gross on whatever fraction of the position is still on.
function closedLong(over) {
  return Object.assign({
    id: "t1", market: "nasdaq", direction: "long", status: "closed",
    entry: 100, stop: 90, risk: 10, risk_stop: 90,
    tp1: 110, tp2: 120, tp3: 125,
    exit: 130, exit_date: "2026-07-20",
    gross_r: 0, booked_pct: 0, exits: [],
  }, over);
}

// ── #25 — the un-booked remainder ────────────────────────────────────────────
// (#25 — the manual close that booked only the last ladder rung — and #26 —
//  the per-row sizing cache `_init` — tested derivations that existed only for
//  hand-logged trades. The manual journal was removed 2026-09-21; the bot book
//  arrives with realized_r and risk_usd already on the row, so there is
//  nothing left to derive or to cache.)

suite("#30 — max drawdown walks exit order, like the chart beside it");

// Same three trades, two store orders. risk_usd is forced so the $ figures are
// exact and the test is about sequencing rather than about the sizer.
function tr(id, r, exitDate) {
  return { id, market: "nasdaq", realized_r: r, risk_usd: 100,
           status: "closed", exit_date: exitDate, exit_time: "16:00" };
}
const WIN_FIRST = [tr("a", +5, "2026-07-01"), tr("b", -3, "2026-07-02"), tr("c", -1, "2026-07-03")];

test("the same set in a different store order gives the same drawdown", () => {
  const shuffled = [WIN_FIRST[2], WIN_FIRST[0], WIN_FIRST[1]];
  // maxDDR (B22): the $ maxDD is gone, and comparing two undefineds pinned nothing.
  assert.equal(stats(WIN_FIRST, 0).maxDDR, stats(shuffled, 0).maxDDR);
  // A store-order walk of the shuffled array reads -3R; exit order reads -4R.
  assert.equal(stats(shuffled, 0).maxDDR, -4);
});

test("and that drawdown is the real one: peak +5R, trough +1R, so -4R", () => {
  // Walked in store order, the shuffled array reads -1, +5, -3 → peak 4,
  // trough -1 at the start, and reports a drawdown of -3R. Neither number
  // is absurd, which is why nobody caught it. (In R since audit B22.)
  assert.equal(stats(WIN_FIRST, 0).maxDDR, -4);
});

test("B22: the drawdown is in R, so a sizing era change cannot move it", () => {
  // Same R path, one leg at 9x the dollars at risk (the ~$5,000 era beside
  // the ~$2,500 one, or an ASX row at today's FX): the $ curve's drawdown
  // moves, the R curve's does not. "Compare R, not dollars".
  const big = [tr("a", +5, "2026-07-01"), Object.assign(tr("b", -3, "2026-07-02"), { risk_usd: 900 }),
               tr("c", -1, "2026-07-03")];
  assert.equal(stats(big, 0).maxDDR, -4);
  assert.ok(!("maxDD" in stats(big, 0)), "a $ drawdown is back on stats()");
  // The card prints it as R and says so.
  assert.ok(/In R, because the size of a trade has changed over time and dollars would not compare\.">Biggest slide<\/span>/.test(SRC),
    "the tile no longer says why its fall is in R");
  assert.ok(/rfmt\(s\.maxDDR\)/.test(SRC), "the card no longer prints the R drawdown");
  assert.ok(!/dfmt\(s\.maxDD\)/.test(SRC), "the card prints a $ drawdown again");
});

test("byExit does not mutate the caller's array", () => {
  // stats() and series() both call it on the same live `closed` list. If it
  // sorted in place, the first render would silently reorder the store.
  const orig = [WIN_FIRST[2], WIN_FIRST[0], WIN_FIRST[1]];
  const snapshot = orig.slice();
  byExit(orig);
  assert.deepEqual(orig.map((t) => t.id), snapshot.map((t) => t.id));
});

test("rows with an unparseable exit date sort as 0 rather than throwing", () => {
  const messy = [tr("x", -2, "not-a-date"), tr("y", +1, "2026-07-02")];
  const s = stats(messy, 0);
  assert.ok(Number.isFinite(s.maxDDR));
  assert.ok(Number.isFinite(s.totalD));
});

test("totals and win rate are order-independent too (the sanity check)", () => {
  const a = stats(WIN_FIRST, 0), b = stats([...WIN_FIRST].reverse(), 0);
  assert.equal(a.totalR, b.totalR);
  assert.equal(a.totalD, b.totalD);
  assert.equal(a.win, b.win);
});

test("ASX dollars are converted before they enter the curve", () => {
  // Not a #30 fix, but it shares the code path and the drawdown is a DOLLAR
  // curve: mixing A$ and US$ at face value would overstate an ASX leg ~50%.
  const asx = [{ id: "a", market: "asx", realized_r: 1, risk_usd: 100,
                 status: "closed", exit_date: "2026-07-01", exit_time: "16:00" }];
  assert.equal(stats(asx, 0).totalD, 66);
});

// ── #33 — the ladder is adopted, not re-typed ────────────────────────────────
suite("#33 — the TP ladder comes from the engine");

test("SCALE is mutable, because loadBotRules replaces it from bot_rules.json", () => {
  // A `const` array of three literals is what the bug looked like. The shipped
  // shape is a const OBJECT whose per-side arrays loadBotRules overwrites in
  // place; if someone freezes it or stops the in-place write, adoption silently
  // becomes a no-op and the drift warning never fires again. (This used to
  // reassign the harness's own `let SCALE`, which proved nothing about
  // journal.js -- it now reads the shipped code.)
  assert.ok(/const SCALE = \{ long: \[[^\]]+\], short: \[[^\]]+\] \};/.test(CODE),
    "journal.js SCALE is no longer a per-side object of arrays");
  assert.ok(!/Object\.freeze\(\s*SCALE/.test(CODE), "journal.js freezes SCALE, so adoption is a no-op");
  assert.ok(/SCALE\[side\] = v\.slice\(\);/.test(CODE),
    "loadBotRules no longer writes the published ladder into SCALE");
  // and the write really lands on the shipped shape
  const shipped = new Function(CODE.match(/const SCALE = \{[^;]+\};/)[0] + " return SCALE;")();
  shipped.long = [0.3, 0.4, 0.2];
  assert.deepEqual(shipped.long, [0.3, 0.4, 0.2], "the shipped SCALE rejected an in-place write");
});

test("journal.js adopts bot_rules.tp_scale and shouts when it differs", () => {
  // Source-pin: the adoption lives inside an async fetch handler that this
  // harness does not run. Deleting the block would leave every test above
  // passing against a ladder nothing publishes to.
  assert.ok(/j\.tp_scale/.test(SRC),
    "journal.js no longer reads bot_rules.tp_scale — the ladder is a hand-typed copy again");
  assert.ok(/drift\["tp_scale\." \+ side\]/.test(SRC),
    "the ladder no longer reports drift, so a divergence from scanner/config.py is silent");
  assert.ok(/RULES_GEN\+\+/.test(SRC),
    "adopting live constants no longer bumps the generation, so anything derived " +
    "from the old ones is silently kept (TOP100 #26)");
});

// ── #74 — the cost model's exit test ───────────────────────────────────────
// (costR — the JS mirror of vivek_journal._cost_r — had no caller on the page
// after the manual journal went, 2026-09-21, and was deleted with its pins,
// REFINE200 #94. The Python deny-list it mirrored is still pinned in
// tests/test_vivek_journal.py; hygiene.test.js keeps the JS copy from coming
// back without a caller.)

// ── the open-positions sort ──────────────────────────────────────────────────
// Owner-requested 2026-08-07: "toggle by which one is currently in the BEST $
// or R". The ordering itself is cosmetic; what is NOT cosmetic is what a row
// claims while being ordered, which is why these pins are here in the money
// suite rather than a view suite of their own.
suite("open sort — the two books do not carry the same numbers");

// A non-bot row: no unreal_r, no unreal_usd, so openMetric's non-bot branch
// re-derives them from the scan price. (That branch served the manual "Me"
// book, removed 2026-09-21; journal.js now only ever passes side "bot", so
// these pins exercise code the page no longer reaches -- listed in
// reviews/2026-09-23-validate.md rather than deleted here.)
const mePos = (over) => Object.assign({
  id: "x", market: "asx", direction: "long", status: "open",
  entry: 10, stop: 9, risk: 1, risk_stop: 9, risk_usd: 500,
  opened_at: "2026-07-20T01:00:00Z",
}, over);
// A bot position: marked server-side, arrives with both numbers on it.
const botPos = (over) => Object.assign({
  id: "b", market: "nasdaq", direction: "long", status: "open",
  entry: 100, stop: 90, risk: 10, unreal_r: 0.5, unreal_usd: 250,
  opened_at: "2026-07-20T01:00:00Z",
}, over);

test("the bot side reads the numbers the scan already computed", () => {
  const m = openMetric(botPos({ unreal_r: 1.25, unreal_usd: 600 }), "bot");
  assert.equal(m.r, 1.25);
  assert.equal(m.usd, 600);          // nasdaq → fx 1
});

test("the me side derives from the scan price, because nothing on the row has it", () => {
  resetSort(); scanPrice.clear();
  const t = mePos({ symbol: "AAA" });
  // Sorting off the RENDERED cell would sort the literal "—": a non-bot row
  // carries no R at all, so openMetric has to derive it from the scan price.
  assert.equal(t.unreal_r, undefined);
  scanPrice.set("asx:AAA", 12);      // +2R on a 1-point risk
  const m = openMetric(t, "me");
  assert.equal(m.r, 2);
  assert.equal(m.usd, 2 * 500 * 0.66, "ASX dollars must be FX-converted, not taken at face value");
});

test("a short is measured in its own direction", () => {
  resetSort(); scanPrice.clear();
  scanPrice.set("asx:BBB", 8);
  const m = openMetric(mePos({ symbol: "BBB", direction: "short" }), "me");
  assert.equal(m.r, 2, "price 8 against a short entered at 10 is +2R, not -2R");
});

test("an unpriced row is UNKNOWN, never a flat zero", () => {
  resetSort(); scanPrice.clear();
  // Zero would be a lie that sorts into the middle of the table, where it reads
  // as a real number someone might act on.
  assert.equal(openMetric(mePos({ symbol: "GONE" }), "me").r, null);
  assert.equal(openMetric(botPos({ unreal_r: undefined }), "bot").r, null);
  assert.equal(openMetric(botPos({ unreal_usd: undefined }), "bot").usd, null);
});

test("a zero-risk row cannot divide its way to Infinity", () => {
  resetSort(); scanPrice.clear();
  scanPrice.set("asx:FLAT", 11);
  const m = openMetric(mePos({ symbol: "FLAT", risk: 0, stop: 10 }), "me");
  assert.equal(m.r, null);
});

test("a row with no risk_usd still sorts by R, it just has no dollars", () => {
  resetSort(); scanPrice.clear();
  scanPrice.set("asx:CCC", 11);
  const m = openMetric(mePos({ symbol: "CCC", risk_usd: null }), "me");
  assert.equal(m.r, 1);
  assert.equal(m.usd, null);
});

suite("open sort — ordering");

const book = () => {
  scanPrice.clear();
  scanPrice.set("asx:WIN", 12);      // +2.0R · risk_usd 100 → $132
  scanPrice.set("asx:BIG", 10.5);    // +0.5R · risk_usd 900 → $297
  scanPrice.set("asx:LOSE", 9.5);    // -0.5R · risk_usd 200 → -$66
  return [
    mePos({ id: "win", symbol: "WIN", risk_usd: 100, opened_at: "2026-07-01T00:00:00Z" }),
    mePos({ id: "big", symbol: "BIG", risk_usd: 900, opened_at: "2026-07-02T00:00:00Z" }),
    mePos({ id: "lose", symbol: "LOSE", risk_usd: 200, opened_at: "2026-07-03T00:00:00Z" }),
    mePos({ id: "dark", symbol: "DARK", risk_usd: 300, opened_at: "2026-07-04T00:00:00Z" }),
  ];
};
const ids = (list) => list.map((t) => t.id).join(",");

test("default is newest opened first — unchanged from before the sort existed", () => {
  resetSort();
  assert.equal(ids(sortedOpen(book(), "me")), "dark,lose,big,win");
});

test("R descending puts the best R at the top", () => {
  resetSort(); const b = book(); setOpenSort("r");
  assert.equal(ids(sortedOpen(b, "me")), "win,big,lose,dark");
});

test("$ descending is a DIFFERENT order to R — that is the point of two keys", () => {
  resetSort(); const b = book(); setOpenSort("usd");
  // BIG is only +0.5R but carries 9x the size, so it is the bigger dollar win.
  // If this ever equals the R order, one of the two keys has stopped working.
  assert.equal(ids(sortedOpen(b, "me")), "big,win,lose,dark");
});

test("UNKNOWN sinks to the bottom in BOTH directions", () => {
  // The one that actually matters. Reversing the sort must not promote "we
  // don't know what this is worth" to the top of the table, where it sits in
  // the position reserved for the worst loser and reads as one.
  resetSort(); const b = book();
  setOpenSort("r");
  assert.equal(ids(sortedOpen(b, "me")).split(",").pop(), "dark", "descending");
  setOpenSort("r");                                     // reverse
  assert.equal(sortState().dir, 1);
  assert.equal(ids(sortedOpen(b, "me")), "lose,big,win,dark", "ascending — dark STILL last");
});

test("ties break by newest, so the order cannot jitter between renders", () => {
  resetSort(); scanPrice.clear();
  const same = [
    mePos({ id: "old", symbol: "T1", opened_at: "2026-07-01T00:00:00Z" }),
    mePos({ id: "new", symbol: "T2", opened_at: "2026-07-05T00:00:00Z" }),
  ];
  scanPrice.set("asx:T1", 11); scanPrice.set("asx:T2", 11);   // identical +1R
  setOpenSort("r");
  assert.equal(ids(sortedOpen(same, "me")), "new,old");
});

test("a sort on a column the plain list does not show waits for the detail; the two it shows hold in both", () => {
  resetSort(); const b = book();
  try {
    setOpenSort("r"); setDetail(false);
    assert.equal(ids(sortedOpen(b, "me")), "dark,lose,big,win", "the plain list was put in the order of a column it does not have");
    setDetail(true);
    assert.equal(ids(sortedOpen(b, "me")), "win,big,lose,dark", "the sort he had picked is gone");
    // "Newest" is what is on screen then: the first press on it turns it round
    // (it did nothing: the held sort was still the live one)
    setDetail(false); setOpenSort("opened");
    assert.equal(ids(sortedOpen(b, "me")), "win,big,lose,dark");
    setDetail(true); setOpenSort("usd"); setDetail(false);
    assert.equal(ids(sortedOpen(b, "me")), "big,win,lose,dark");
  } finally { setDetail(true); }
});

test("sortedOpen does not mutate the caller's array", () => {
  // Same house rule byExit is held to above: state.bot.open is the LIVE book,
  // and reordering it reorders every other surface that reads it — silently,
  // and only for whoever clicked.
  resetSort(); const b = book(); const before = ids(b);
  setOpenSort("usd");
  sortedOpen(b, "me");
  assert.equal(ids(b), before);
});

test("B17: NaN and blank values sink too, in BOTH directions (cmpNullLast)", () => {
  const vals = [3, NaN, null, -1, "", undefined, 7, Infinity];
  const asc = vals.slice().sort((a, b) => cmpNullLast(a, b, 1));
  const desc = vals.slice().sort((a, b) => cmpNullLast(a, b, -1));
  assert.deepEqual(asc.slice(0, 3), [-1, 3, 7]);
  assert.deepEqual(desc.slice(0, 3), [7, 3, -1]);
  for (const v of [asc, desc]) assert.ok(v.slice(3).every((x) => x == null || x === "" || !Number.isFinite(x)));
  // Strings compare naturally, case-insensitively.
  assert.equal(["b10", "B9", "a"].sort((a, b) => cmpNullLast(a, b, 1)).join(","), "a,B9,b10");
  // sortedOpen goes through it (no hand-rolled null checks left).
  const body = SRC.slice(SRC.indexOf("function sortedOpen(list, side) {"));
  assert.ok(/return cmpNullLast\(va, vb, dir\) \|\| newestFirst\(a, b\);/.test(body.slice(0, 800)));
});

suite("audit 2026-12-02 — openedMs fallback (B29) and rfmt (F3)");

test("B29: a row without opened_at is placed on its MARKET's clock, not the viewer's", () => {
  // 10:00 New York on 20 Nov 2026 (EST) is 15:00 UTC, in any viewer's zone.
  assert.equal(new Date(openedMs({ market: "nasdaq", entry_date: "2026-11-20" })).toISOString(),
    "2026-11-20T15:00:00.000Z");
  assert.equal(new Date(openedMs({ market: "asx", entry_date: "2026-07-20", entry_time: "15:30" })).toISOString(),
    "2026-07-20T05:30:00.000Z");
  assert.equal(new Date(openedMs({ market: "crypto", entry_date: "2026-07-20" })).toISOString(),
    "2026-07-20T10:00:00.000Z");
  assert.equal(openedMs({ opened_at: "2026-07-01T00:00:00Z" }), Date.parse("2026-07-01T00:00:00Z"));
  assert.equal(openedMs({}), null);
  assert.equal(openedMs({ opened_at: "garbage" }), null);
});

test("F3: rfmt never prints -0.00R", () => {
  assert.equal(rfmt(-0.001), "+0.00R");
  assert.equal(rfmt(-0.004999), "+0.00R");
  assert.equal(rfmt(-0.006), "-0.01R");
  assert.equal(rfmt(0.004), "+0.00R");
  assert.equal(rfmt(-1.234), "-1.23R");
  assert.equal(rfmt(null), "—");
  assert.equal(rfmt(NaN), "—");
});

test("every fetch on the page is timeout-capped (audit 2026-12-02)", () => {
  const code = CODE.replace(/const fetchT = \(url, opts, ms\) => fetch\(url, VivekUtil\.timedInit\(opts, ms \|\| FETCH_TIMEOUT_MS\)\);/, "");
  const bare = code.match(/\bfetch\(/g) || [];
  assert.equal(bare.length, 1, "a bare fetch( outside the helpers: " + bare.length);
  assert.ok(/fetch\("\/api\/close", \{[\s\S]{0,300}?signal: timeoutSignal\(\)/.test(SRC),
    "the /api/close POST carries no timeout signal");
  assert.ok(/withTimeout\(kind === "book" \? VB\.get/.test(SRC), "the shared book read is uncapped");
  assert.ok(/const FETCH_TIMEOUT_MS = 1[2-5]000;/.test(SRC));
  // The deadline and its AbortController fallback live in js/util.js now.
  assert.ok(/const timeoutSignal = \(ms\) => VivekUtil\.timeoutSignal\(ms \|\| FETCH_TIMEOUT_MS\);/.test(SRC), "no shared deadline");
  const UTIL = require("./_vivek_util.js").UTIL_SRC;
  assert.ok(/AbortSignal\.timeout/.test(UTIL) && /new AbortController\(\)/.test(UTIL), "no fallback timer");
  assert.ok(/isTimeoutErr\(e\) \? "timed out" : "unreachable"/.test(SRC), "a timed-out book load is not named");
});

suite("open sort — the toggle");

// sortState()/painted() cross the vm boundary and carry the CONTEXT's
// prototype, so strict deepEqual fails on structurally identical values.
// Compare what the values ARE, not which realm made them.
const sortStr = () => { const s = sortState(); return s.key + ":" + s.dir; };

test("a new column always opens best-first, and re-clicking reverses it", () => {
  resetSort();
  assert.equal(sortStr(), "opened:-1");
  setOpenSort("r");
  assert.equal(sortStr(), "r:-1", "a new column opens BEST-first");
  setOpenSort("r");
  assert.equal(sortStr(), "r:1", "re-clicking the live column reverses");
  setOpenSort("usd");
  assert.equal(sortStr(), "usd:-1", "switching columns resets to best-first");
});

test("the room and time-stop columns open NEAREST-first (owner items 8/9, 2026-11-02)", () => {
  // "which positions are near the stop / the target / their time stop" is
  // the question those columns answer, so the first click is ascending -
  // the opposite of R and $, where the first click is the best.
  for (const k of ["stop", "target", "time"]) {
    resetSort();
    setOpenSort(k);
    assert.equal(sortStr(), k + ":1", `${k} must open nearest-first`);
    setOpenSort(k);
    assert.equal(sortStr(), k + ":-1", `re-clicking ${k} reverses it`);
  }
  resetSort(); setOpenSort("stop"); setOpenSort("r");
  assert.equal(sortStr(), "r:-1", "switching back to R still opens best-first");
});

test("an unknown key is ignored rather than sorting by undefined", () => {
  resetSort(); setOpenSort("r");
  setOpenSort("../../etc/passwd");
  assert.equal(sortStr(), "r:-1");
});

test("one click repaints the book", () => {
  // Was "BOTH books ... and re-runs the live fill": the Me side's R/$ cells
  // were painted by refreshLive rather than by openRows. Both went with the
  // manual journal on 2026-09-21; the bot book arrives already marked.
  resetSort(); setOpenSort("usd");
  assert.equal(painted().join(","), "bot");
});

suite("open sort — pins on the shipped file");

test("openRows sorts through sortedOpen, not an inline comparator", () => {
  assert.ok(/const rows = sortedOpen\(list, side\)/.test(CODE),
    "openRows has gone back to sorting inline, so the toggle no longer reaches it");
});

test("both affordances are the same attribute, so they cannot drift apart", () => {
  // The section-title buttons and the clickable column headers are one control
  // wearing two hats. Two attributes would be two code paths and one of them
  // would rot.
  assert.ok(/data-osort="\$\{k\}"/.test(CODE), "the section-title control lost data-osort");
  assert.ok(/data-osort="\$\{key\}"/.test(CODE), "the column headers lost data-osort");
  assert.ok(/closest\("\[data-osort\]"\)/.test(CODE), "nothing listens for data-osort any more");
});

test("the header cell is reachable by a screen reader as a sort control", () => {
  assert.ok(/aria-sort=/.test(CODE), "the sortable headers no longer announce their state");
});

// A page load of the shipped sort block over this tab's storage: the order it
// opens with, and the control that changes it.
function loadSort(sessionStorage) {
  return new Function("sessionStorage", "paintOpen",
    slice("const OPEN_SORT_KEYS =", ";\n") + slice("const OPEN_SORT_FIRST =", ";\n")
    + slice("let openSort = {", "the default order */ }") + "\nlet detail = true;\n" + slice("const PLAIN_SORTS =", ";\n") + slice("const sortNow = ", ";\n") + "\n"
    + slice("function setOpenSort(key) {", "\n  }")
    + "\nreturn { tap: setOpenSort, now: () => openSort.key + ':' + openSort.dir };")(sessionStorage, () => {});
}

test("the sort lasts the tab's session: a chart and back keeps it, a new visit does not", () => {
  // Opening a chart and coming back is the same question, so the order holds
  // (2026-12-22: the journal came back on Newest). It is still not a setting:
  // sticky "$ descending" would bury the newest position — the one most likely
  // to still need a decision — under a choice made weeks ago and forgotten.
  const store = new Map();
  const tab = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) };
  loadSort(tab).tap("r");
  assert.equal(loadSort(tab).now(), "r:-1", "back from a chart, the journal lost its sort");
  loadSort(tab).tap("r");
  assert.equal(loadSort(tab).now(), "r:1", "and its direction");
  loadSort(tab).tap("stop");
  assert.equal(loadSort(tab).now(), "stop:1");
  store.set("gbs:jr-sort", "pnl:-1");
  assert.equal(loadSort(tab).now(), "opened:-1", "an order this page does not know is the default one");
  store.clear();
  assert.equal(loadSort(tab).now(), "opened:-1", "a new tab opens newest first");
  const denied = { getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); } };
  const s = loadSort(denied);
  s.tap("usd");
  assert.equal(s.now(), "usd:-1", "with storage refused the control still sorts this page");
  const uses = CODE.split("\n").filter((l) => l.includes("gbs:jr-sort"));
  assert.ok(uses.length === 2 && uses.every((l) => l.includes("sessionStorage.")) && !/localStorage[^\n]*sort/i.test(CODE),
    "the open sort is kept past the session — see the note on openSort for why it is not");
});

test("the sort control survives a re-render", () => {
  // openSort is module-scoped for exactly this reason: renderAll() re-enters
  // openRows from scratch every 3 minutes and a local would be thrown away.
  // Module scope inside the page's IIFE is exactly two spaces of indent;
  // anything nested inside a function is four or more.
  assert.ok(/\n  let openSort = /.test(CODE),
    "openSort is no longer at module scope — a re-render will throw the choice away");
  assert.ok(!/\n {4,}let openSort = /.test(CODE),
    "openSort has been moved inside a function and will not survive a re-render");
});

// ── the version gate ─────────────────────────────────────────────────────────
suite("cache-busting");

test("journal.html requests a journal.js at or past the version these fixes shipped in", () => {
  // Project rule 2. Every one of the fixes above is invisible to a browser
  // holding the old file, and journal.js is cache-first on `?v=` — so a missed
  // bump means the money arithmetic silently stays wrong for existing users
  // while every test here passes.
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const m = html.match(/js\/journal\.js\?v=(\d+)/);
  assert.ok(m, "journal.html no longer version-stamps journal.js");
  assert.ok(Number(m[1]) >= 89,
    `journal.js?v=${m[1]} predates the rules refresh in the 3-minute poll (need >= 89)`);
});

test("the 3-minute refresh re-reads bot_rules.json, not just the book", () => {
  // Review RR-2 (2026-09-28): a tab that read the rules once at init and then
  // picked up a restated book marked every restated row "held at $2,500 - the
  // book now sizes each position at $5,000" until it was reloaded.
  const body = slice("const readAgain = async () => {", "\n    };");
  assert.ok(/setInterval\(readAgain, 180000\);/.test(SRC), "the refresh interval is gone");
  // `true` = a FRESH read through the shared loader (REFINE200 #68): without
  // it the refresh would be handed the page's first, memoised copy for ever.
  assert.ok(/loadBotRules\(true\)/.test(body), "the refresh no longer re-reads the rules fresh");
  assert.ok(/loadBot\(true\)/.test(body), "the refresh no longer re-reads the book fresh");
  // ... and hands the page on to the quiet trades' strip, painted once a page load
  // until 25 Dec 2026: its numbers were those of the moment the page was opened.
  assert.ok(/renderAll\(\);\s*refreshStrip\(\);/.test(body), "the quiet trades' strip is left with the old book");
  const strip = slice("const refreshStrip = () => {", ";\n");
  const calls = [], run = (win) => new Function("window", strip + ";\nrefreshStrip();")(win);
  run({ VivekStalled: { refresh: () => calls.push("refresh") } });
  run({});                                   // a page without the strip
  assert.deepEqual(calls, ["refresh"]);
});

test("the page re-reads the moment it comes back in front, and never twice within a minute", () => {
  // Left hidden for hours (a locked phone, another tab), it showed hours-old
  // figures for up to three minutes more once it was back (25 Dec 2026).
  assert.ok(/document\.addEventListener\("visibilitychange", readAgain\);/.test(SRC));
  const src = slice("let readAt = Date.now();", "\n    };") + "\nreturn readAgain;";
  let now = 0, reads = 0;
  const doc = { hidden: false }, read = async () => { reads++; };
  const again = new Function("document", "Date", "loadBot", "loadScanMeta", "loadBotRules", "renderAll", "refreshStrip", src)(
    doc, { now: () => now }, read, async () => {}, async () => {}, () => {}, () => {});
  const at = (ms, hidden) => { now = ms; doc.hidden = !!hidden; again(); return reads; };
  assert.deepEqual([at(30e3), at(180e3), at(200e3), at(360e3, true), at(5 * 36e5), at(5 * 36e5 + 40e3), at(5 * 36e5 + 180e3)], [0, 1, 1, 1, 2, 2, 3]);
});

test("the book and the rules come from the page's ONE shared read (REFINE200 #68)", () => {
  // nav.js window.VivekBook: stalled.js and the status sheet read the same
  // promise, so the ~370 KB book crosses the network once per page.
  assert.ok(/VB\.get\(\{ fresh \}\)/.test(CODE) && /VB\.rules\(\{ fresh \}\)/.test(CODE),
    "journal.js no longer reads through the shared loader");
  assert.ok(/await sharedRead\("book", fresh\)/.test(CODE), "loadBot bypasses the shared read");
  assert.ok(/await sharedRead\("rules", fresh\)/.test(CODE), "loadBotRules bypasses the shared read");
  assert.ok(!/fetch\("data\/vivek_bot_book\.json", \{ cache: "no-cache" \}\)\)/.test(CODE.replace(/sharedRead[\s\S]*?\n  \};/, "")),
    "a second direct book fetch is back outside the fallback");
});

test("the full-scan price fallback is gone — the slim <m>_prices.json is the source (REFINE200 #72)", () => {
  assert.ok(!/_vivek\.json/.test(CODE), "journal.js reads a full <m>_vivek.json again");
  assert.ok(/data\/\$\{mkt\}_prices\.json/.test(CODE), "the slim prices read is gone");
});

test("journal.html requests a journal.css new enough to style the sort control", () => {
  // Without it the control renders as three unstyled words in the section
  // title — still clickable, but it does not read as a control.
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const m = html.match(/css\/journal\.css\?v=(\d+)/);
  assert.ok(m, "journal.html no longer version-stamps journal.css");
  assert.ok(Number(m[1]) >= 33, `journal.css?v=${m[1]} predates the sort control (need >= 33)`);
});

test("the sort hosts exist in the markup the control paints into", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(html.includes('id="bot-open-sort"'),
    "#bot-open-sort is gone — paintOpen silently no-ops and the control never appears");
  assert.ok(!html.includes('id="me-open-sort"'),
    "the manual side is back in the markup");
});

test("the control is reachable on a phone, where the column headers are not", () => {
  // .jr-cardable thead is clipped to 1px below 680px, so the headers are
  // physically untappable there and this control is the ONLY way to sort.
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  const code = css.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.ok(/\.jr-osort-b/.test(code), "the sort control has no styling at all");
  const mobile = code.slice(code.indexOf("@media (max-width: 680px)"));
  assert.ok(/\.jr-osort-b\s*\{[^}]*min-height/.test(mobile),
    "the mobile tap target is back to its unpadded 23x21px, which is a miss waiting to happen");
});

// ── FIRST LOAD (UI100 review, 2026-10-20) ────────────────────────────────────
// UI100 #53 lifted the open table to sit straight under the hero. init's first
// paint runs on the rules alone, so paintOpen wrote "No open positions." there
// — a false empty state — and when the book landed 24+ rows shoved the stalled
// fold, the performance fold and the record card off the first screen: CLS on
// the e2e fixtures 0.38 -> 0.78 (390px), 0.22 -> 0.56 (1280px). journal.html
// now ships <body class="jr-loading">, which init lifts once the first load
// has settled; paintOpen leaves the "Loading…" placeholder alone until then.
suite("first load — no false empty state, nothing on screen moves");

function paintCtx({ tried, open }) {
  const host = { innerHTML: '<div class="jr-empty">Loading…</div>' };
  const els = { "#bot-open": host, "#bot-open-sort": { innerHTML: "" },
                "#bot-close-all": { innerHTML: "" }, "#bot-emergency": { hidden: true } };
  const pctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF,});
  vm.runInContext(
    `let botTried = ${tried}, closeAllBusy = false;\n`
    + `const state = { bot: { open: ${JSON.stringify(open)}, closed: [] } };\n`
    + "const $ = (s) => ELS[s] || null;\n"
    + "const openRows = (list) => list.length ? '<table>ROWS</table>' : '<div class=\"jr-empty\">No open positions.</div>';\n"
    + "const openSortControl = () => 'SORT';\n"
    + "const closeAllControl = () => 'CLOSE';\n"
    + slice("function paintOpen(side) {", "\n  }") + "\n"
    + "this.paintOpen = paintOpen;",
    Object.assign(pctx, { ELS: els }));
  return { paintOpen: pctx.paintOpen, host };
}

test("before a load was tried, paintOpen keeps the Loading placeholder — never a false 'No open positions.'", () => {
  const { paintOpen, host } = paintCtx({ tried: false, open: [] });
  paintOpen("bot");
  assert.ok(/Loading/.test(host.innerHTML), `the placeholder was replaced: ${host.innerHTML}`);
  assert.ok(!/No open positions/.test(host.innerHTML), "a false empty state printed before the book was read");
});

test("once a load was tried, an empty book says so", () => {
  const { paintOpen, host } = paintCtx({ tried: true, open: [] });
  paintOpen("bot");
  assert.ok(/No open positions/.test(host.innerHTML), host.innerHTML);
});

test("rows in hand always paint, tried or not", () => {
  const { paintOpen, host } = paintCtx({ tried: false, open: [{ symbol: "ZS" }] });
  paintOpen("bot");
  assert.ok(/ROWS/.test(host.innerHTML), host.innerHTML);
});

// THE SLOTS LINE AND THE SECTOR FOLD WAIT FOR THE BOOK TOO (review, 22 Dec).
// paintOpen calls paintCapacity on every paint, and init's first paint ran on
// the rules alone with an empty list: on every load, for as long as the book
// took to arrive, the line under the title read "60 of 60 slots free." over a
// book that was full, and the sector fold painted under "Loading…" was shoved
// off the screen when the rows landed (first-load shift on the live 60-row
// book, book served 1.5s late: 0.53 at 390px, 0.66 at 1280px; 0.03 / 0.08
// with the two waiting). A first load that FAILED printed the same sentence
// above "any zero figures are not real".
function capacityCtx({ tried, err = null, open = [], closed = [], shipped = true }) {
  // A DOM just deep enough for paintCapacity: the section, its title, the
  // line journal.html ships (or none, an older page), the emergency fold the
  // sector fold goes in front of, and elements made on the fly.
  const made = [];
  const el = (tag) => {
    const kids = {};
    const node = { tag, id: "", className: "", hidden: false, textContent: "", _html: "",
      set innerHTML(v) { this._html = v; }, get innerHTML() { return this._html; },
      querySelector: (s) => (kids[s] = kids[s] || el(s)) };
    made.push(node);
    return node;
  };
  const els = { "#bot-capacity": shipped ? Object.assign(el("div"), { id: "bot-capacity", textContent: "\u00a0" }) : null };
  const title = { after: (n) => { els["#" + n.id] = n; } };
  els["#sec-open"] = { querySelector: () => title, prepend: (n) => { els["#" + n.id] = n; }, append: (n) => { els["#" + n.id] = n; } };
  els["#bot-emergency"] = { before: (n) => { els["#" + n.id] = n; } };
  const cctx = vm.createContext({ console, ELS: els, MK: el, NF: globalThis.NF, VivekUtil: globalThis.VivekUtil });
  vm.runInContext(
    `let botTried = ${tried}, botLoadErr = ${JSON.stringify(err)};\n`
    + `const state = { bot: { open: ${JSON.stringify(open)}, closed: ${JSON.stringify(closed)} } };\n`
    + "const $ = (s) => ELS[s] || null;\n"
    + "const document = { createElement: (t) => MK(t) };\n"
    + "let MAX_OPEN = 60, SECTOR_CAP = 6, LIVE_CYCLE = 'hc4-3', POSITION_NOTIONAL = 2500;\n" + slice("const money0 = (v) =>", ";\n") + "\n"
    + "let CAPACITY = { time_stops_due: [['2026-12-23', 1], ['2026-12-24', 6]],"
    + " sector_load: { nasdaq: { 'health care': 6, financials: 4 }, asx: { financials: 5 } } };\n"
    + slice("const esc = (s) =>", ";\n") + "\n"
    + slice("const STOCK_TYPES = ", ";\n") + "\n" + slice("const NONCRYPTO = ", ";\n") + "\n"
    + slice("function isCryptoTrade(t) {", "\n  }") + "\n" + slice("function marketOf(t) {", "\n  }") + "\n"
    + WORDS + slice("const fmtDue = (iso) => {", "\n  };") + "\n"
    + slice("function capacityText(nOpen, begun) {", "\n  }") + "\n"
    + slice("function sectorLoadHTML() {", "\n  }") + "\n"
    + slice("function earningsSeen(rows) {", "\n  }") + "\n"
    + slice("function earningsLineHTML(open, closed) {", "\n  }") + "\n"
    + slice("function paintCapacity(open) {", "\n  }") + "\n"
    + "this.paint = () => paintCapacity(state.bot.open || []);",
    cctx);
  cctx.paint();
  const all = () => made.map((n) => n.textContent + " " + n._html).join(" | ");
  return { line: els["#bot-capacity"], fold: els["#bot-sectors"] || null, all };
}
const sixty = Array.from({ length: 60 }, (_, i) => ({ symbol: "S" + i, market: "nasdaq" }));

test("before the book has been read the slots line is a blank and there is no sector fold — never '60 of 60 slots free.'", () => {
  const { line, fold, all } = capacityCtx({ tried: false });
  assert.equal(line.textContent, "\u00a0", `the line spoke before the book was read: "${line.textContent}"`);
  assert.equal(line.hidden, false, "the blank must keep its line, or the sentence that lands pushes the table down");
  assert.equal(fold, null, "the sector fold was painted under 'Loading…': the rows then shove it off the screen");
  assert.ok(!/Room for|Full|full|industry/.test(all()), all());
  // an older journal.html without the line: paintCapacity makes it, blank too
  const old = capacityCtx({ tried: false, shipped: false });
  assert.equal(old.line.textContent, "\u00a0");
  assert.equal(old.line.id, "bot-capacity");
});

test("once the book is read the line and the fold say what the book holds", () => {
  const full = capacityCtx({ tried: true, open: sixty });
  assert.ok(full.line.textContent.startsWith("Full: 60 trades open, and 60 is the most it holds at once. Trades that run out of time make room on Wed 23 Dec (1) · Thu 24 Dec (6)."), full.line.textContent);
  assert.equal(full.line.hidden, false);
  // hc4-3's first trade was bought on 23 Dec 2026 (OPRA) and the line went on promising it, one row above
  const promise = /The 22 Dec rules buy their first trade when there is room\.$/;
  assert.ok(promise.test(full.line.textContent), "no trade of the live cycle yet: the next free slot is its first");
  for (const has of [{ open: [...sixty.slice(1), { symbol: "OPRA", market: "nasdaq", cycle: "hc4-3" }] },
    { open: sixty, closed: [{ symbol: "OPRA", market: "nasdaq", cycle: "hc4-3" }] }]) {
    const { line } = capacityCtx({ tried: true, ...has });
    assert.ok(/^Full: 60 trades open.* A stop can make room sooner\.$/.test(line.textContent), line.textContent);
  }
  assert.ok(full.fold && full.fold.hidden === false, "no sector fold over a book that loaded");
  assert.equal(full.fold.querySelector("summary").textContent, "Open trades by industry (6 at most in each, per market) · 1 full");
  assert.ok(/health care 6\/6/.test(full.fold.querySelector(".jr-sec-body").innerHTML));
  // a book that loaded and is EMPTY really has every slot free
  const empty = capacityCtx({ tried: true });
  assert.equal(empty.line.textContent, "Each new trade is $2,500 (A$2,500 on the ASX). Room for 60 more: 60 is the most it holds at once.");
  assert.ok(empty.fold && empty.fold.hidden === false);
});

test("a first load that failed states no slot count and no sector load beside the error", () => {
  const { line, fold, all } = capacityCtx({ tried: true, err: "HTTP 500" });
  assert.equal(line.textContent, "", `a count was printed over a book that never loaded: "${line.textContent}"`);
  assert.equal(line.hidden, true, "the blank placeholder outlived the load");
  assert.equal(fold, null);
  assert.ok(!/Room for|Full|industry/.test(all()), all());
  // the same test paintLoadFailure applies: the error AND nothing in hand
  assert.ok(slice("function paintLoadFailure() {", "\n  }").includes("const failed = !!botLoadErr && !state.bot.open.length && !state.bot.closed.length;"));
  assert.ok(slice("function paintCapacity(open) {", "\n  }").includes("const failed = !!botLoadErr && !open.length && !((state.bot || {}).closed || []).length;"),
    "paintCapacity no longer reads a failed first load the way paintLoadFailure does");
});

test("a failed REFRESH keeps the last good book, and with it the line and the fold (TOP100 #29)", () => {
  const { line, fold } = capacityCtx({ tried: true, err: "timed out", open: sixty });
  assert.ok(line.textContent.startsWith("Full: 60 trades open"), line.textContent);
  assert.ok(fold && fold.hidden === false);
  // ... and a book with only closed trades in hand is still a book that loaded
  const closedOnly = capacityCtx({ tried: true, err: "timed out", closed: [{ symbol: "A" }] });
  assert.equal(closedOnly.line.textContent, "Each new trade is $2,500 (A$2,500 on the ASX). Room for 60 more: 60 is the most it holds at once.");
});

test("a row names the company behind the ticker, short, and only when that says more than the ticker", () => {
  // "SKYW" says nothing to somebody who has never traded it (25 Dec 2026).
  const ctx = vm.createContext({ up: (s) => String(s).toUpperCase(), dirChip: () => "", marketChip: () => "[M]", sectorTag: () => "", setupChip: () => "[S]", partChip: () => "",
    reviewChip: () => "", flipChip: () => "", marketOf: (t) => t.market, heldPlanQS: () => "" });
  vm.runInContext(slice("const esc = (s) =>", ";\n") + "\n" + slice("const nameOf = (t) =>", "; };\n") + "\n" + slice("const LEGAL_END = ", ";\n") + "\n"
    + slice("const shortName = (t) => {", "\n  };") + "\n" + slice("const symCell = (t, plain) =>", "</td>`;") + "\nthis.S = { nameOf, shortName, symCell };", ctx);
  const { shortName, symCell } = ctx.S;
  const co = (symbol, name) => shortName({ symbol, name });
  assert.deepEqual([["SKYW", "SkyWest, Inc. - Common Stock"], ["AMC", "Amcor PLC"], ["AEP", "American Electric Power Company, Inc. - Common Stock"],
    ["FTRE", "Fortrea Holdings Inc. - Common Stock"], ["YORW", "The York Water Company - Common Stock"], ["CHDN", "Churchill Downs, Incorporated - Common Stock"],
    ["PPT", "Perpetual Limited"], ["GIII", "G-III Apparel Group, LTD. - Common Stock"], ["LFG", "Liberty Financial Group"], ["GOMINING", "GoMining Token"],
    ["CMCSA", "Comcast Corporation - Class A Common Stock"]].map(([s, n]) => co(s, n)),
    ["SkyWest", "Amcor", "American Electric Power", "Fortrea", "York Water", "Churchill Downs", "Perpetual", "G-III Apparel Group", "Liberty Financial Group", "GoMining Token", "Comcast"]);
  // nothing where it would only repeat the ticker, and never an empty tag
  for (const [s, n] of [["EVT", "Evt Limited"], ["ASX", "Asx Limited"], ["BTC", "BTC"], ["X", ""], ["X", null], ["X", undefined]]) assert.equal(co(s, n), "", `${s} ${n}`);
  assert.equal(co("CO", "Company"), "Company", "a name that is nothing but a legal word is kept whole");
  const cell = symCell({ symbol: "skyw", market: "nasdaq", name: "SkyWest, Inc. - Common Stock" });
  assert.ok(cell.includes('title="SkyWest, Inc.: open its chart">SKYW</a><span class="jr-co">SkyWest</span>[M][S]'), cell);
  // the plain lists: the company and its market, no buying signal and no flags
  const plain = symCell({ symbol: "skyw", market: "nasdaq", name: "SkyWest, Inc. - Common Stock" }, true);
  assert.ok(plain.includes("[M]") && !plain.includes("[S]"), plain);
  assert.ok(symCell({ symbol: "EVT", market: "asx", name: "Evt Limited" }).includes("EVT</a>[M]"));
  assert.ok(!/<img/.test(symCell({ symbol: "X", market: "asx", name: '"><img src=x onerror=1>' })), "a hostile name reached the page as markup");
});

test("a part-sold trade says what its line is for, a zero has no colour, and each reason for buying has its own words", () => {
  const cx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, Intl, VivekUtil: globalThis.VivekUtil, marketOf: (t) => t.market, staleNote: () => "", legacyCell: () => ({ cls: "", tip: "" }) });
  vm.runInContext(["const esc = (s) =>", "const rfmt = (r) =>", "const rcls = (r) =>", "const pcls = (v) =>", "const zeroCls = ", "const finiteOr = ", "const d2   = (v) =>", "const isAudRow = (t) =>"].map((m) => slice(m, ";\n")).join("\n")
    + "\nlet FX_AUDUSD = 0.5; const px = String;\n" + slice("const fxOf = (t) =>", ";\n") + "\n" + slice("function partSold(t) {", "\n  }") + "\n" + slice("function partChip(t) {", "\n  }") + "\n"
    + slice("function setupTip(et, tfn) {", "\n  }") + "\n" + slice("function markOf(t) {", "\n  }") + "\n" + slice("function liveCellParts(t, side) {", "\n  }")
    + "\nthis.S = { partChip, setupTip, liveCellParts };", cx);
  const { partChip, setupTip, liveCellParts } = cx.S;
  // ADP, 25 Dec 2026: the money beside it is the 25% it still holds
  assert.equal(partChip({ booked_pct: 0.75, realized_r: 1.52 }), '<span class="jr-part" title="The bot has already sold 75% of this trade at its targets, for +1.52R. '
    + 'The R and $ on this line are for the 25% it still holds.">75% sold</span>');
  for (const t of [{ booked_pct: 0 }, { booked_pct: 1 }, {}, { booked_pct: "0.75" }, { booked_pct: 0.75, status: "closed" }]) assert.equal(partChip(t), "", JSON.stringify(t));
  // a flat trade is neither green nor red, in R or in dollars (AMC, +0.00R in green)
  const cls = (r, usd) => ["ur", "ud"].map((k) => /class="num jr-u[rd] ([^"]*)"/.exec(liveCellParts({ market: "nasdaq", direction: "long", unreal_r: r, unreal_usd: usd, last_mark: 5, stop: 4 }, "bot")[k])[1].trim());
  assert.deepEqual([cls(0, 0), cls(0.004, 0.004), cls(-0.01, -0.01), cls(0.01, 0.01)], [["", ""], ["", ""], ["r-neg", "r-neg"], ["r-pos", "r-pos"]]);
  // most are bought before the week or the 3 days are over, so none says "closed"
  assert.deepEqual(["reclaim", "break", "retest", "other"].map((e) => setupTip(e, "Weekly")), [
    "Why it was bought: on the weekly chart the price fell to its long-term average, then came back above it.",
    "Why it was bought: on the weekly chart, near its long-term average, the price went above its last high on heavy trading.",
    "Why it was bought: on the weekly chart the price came back to its long-term average and held.",
    "Why it was bought: a signal on the weekly chart."]);
});

test("what R is stands straight above the first column of it, and what a phone's figures are", () => {
  // All four test readers (AI, playing strangers) met "+0.05R" before any word on what an R is, and on a
  // phone, where the table has no headings, none could read "63.26 → 63.26"
  // (25 Dec 2026).
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const lines = [...html.matchAll(/<p class="jr-read-line" data-r-line="(\w+)"( hidden)?>([\s\S]*?)<\/p>/g)]
    .map((m) => [m[1], !!m[2], m[3].replace(/<[^>]*>/g, "").replace(/\s+/g, " "), m.index]);
  const SAYS = "efore it buys, the bot sets the price where it would give up, so it knows what the trade could lose. Losing that much is −1R, making that much is +1R.";
  // with the detail on, over the open list; on the plain page, which has no R but
  // on its chart, there, and under its tiles what "at risk" is
  assert.deepEqual(lines.map((l) => l.slice(0, 3)), [
    ["detail", true, "R: b" + SAYS + " Under each name: price paid → price now, its stop, how far to its next target, days left."],
    ["plain", false, "“At risk” is what a trade would lose if it fell to its stop, not all the money put into it: usually a few hundred dollars of the $2,500."],
    ["plain", false, "The chart counts in R. B" + SAYS]]);
  assert.ok(lines[2][3] > html.indexOf("Closed by the bot, closed by hand") && lines[2][3] < html.indexOf('id="bot-rchart"'));
  assert.ok(lines[0][3] < html.indexOf('id="bot-open"') && lines[1][3] > html.indexOf('id="bot-stats"') && lines[1][3] < html.indexOf('id="bot-rec"'));
  assert.ok(/<span class="jr-read-phone"> Under each\s+name/.test(html));
  assert.ok(SRC.includes('el.hidden = (el.dataset.rLine === "detail") !== detail;'), "the two lines no longer follow the switch");
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  assert.ok(/@media \(min-width: 681px\) \{ \.jr-read-phone \{ display: none; \} \}/.test(css), "a computer has headings: the second sentence is the phone's");
});

test("journal.html ships the slots line as a blank, between the title and the table", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(/<div class="jr-cap-line" id="bot-capacity">&nbsp;<\/div>\s*<p class="jr-read-line" data-r-line="detail" hidden>[\s\S]*?<\/p>\s*<div class="jr-table-wrap" id="bot-open">/.test(html),
    "the line is no longer in the page from the first byte: made at the first paint, it pushes 'Loading…' down a line");
  assert.equal(html.split('id="bot-capacity"').length - 1, 1);
  // where paintCapacity would have put it: straight after the section's title
  assert.ok(/<div class="jr-section-title">Open trades[^\n]*<\/div>\s*(?:<!--[\s\S]*?-->\s*)?<div class="jr-cap-line" id="bot-capacity">/.test(html));
  assert.ok(slice("function paintOpen(side) {", "\n  }").includes('paintCapacity(state.bot.open || [])'), "paintOpen no longer paints the slots line");
});

test("journal.html ships the loading state, so it holds from the first paint", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(/<body class="jr-loading">/.test(html), "the body no longer starts in .jr-loading");
  assert.ok(/id="bot-open"><div class="jr-empty">Loading…<\/div>/.test(html),
    "#bot-open lost the Loading placeholder paintOpen now keeps until the first load");
});

test("the loading state reserves the open section and keeps every block below it out of the layout", () => {
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "");
  assert.ok(/\.jr-loading #sec-open\s*\{[^}]*min-height:\s*100vh/.test(css),
    "the open section no longer holds a screen's height while the book loads");
  const hid = /((?:\.jr-loading [^{,]+,\s*)+\.jr-loading [^{,]+)\{\s*display:\s*none;?\s*\}/.exec(css);
  assert.ok(hid, "no .jr-loading rule hides the blocks below the table");
  for (const sel of ["#stalled-strip", ".jr-fold-perf", ".sides", ".jr-howto"]) {
    assert.ok(hid[1].includes(".jr-loading " + sel), `${sel} paints (then moves) while the book loads`);
  }
  // The failed-first-load message lives in #bot-open; the loading state must
  // never be able to hide it (init lifts the class on failure too — below).
  assert.ok(!/\.jr-loading[^{]*(#bot-open\b|#sec-open\b|\.jr-load-err)[^{]*\{\s*display:\s*none/.test(css),
    "the loading state hides the open section itself — a failed load could never say so");
  assert.ok(/\.jr-loading #bot-open-sort::before\s*\{[^}]*content:[^}]*height:/.test(css),
    "the title line no longer keeps the sort control's height while loading");
});

// ── PHONE TOUCH TARGETS, NOTES AND ROW HEIGHT (UI100 review, 2026-10-20) ────
suite("journal rows — chart link hit area, the high-water note, the flip chip");

const JCSS = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8")
  .replace(/\/\*[\s\S]*?\*\//g, "");
// The body of every `@media <query> { … }` block whose query matches `q`.
function mediaBodies(q) {
  const out = [];
  for (let i = JCSS.indexOf("@media"); i >= 0; i = JCSS.indexOf("@media", i + 1)) {
    const open = JCSS.indexOf("{", i);
    if (!q.test(JCSS.slice(i, open))) continue;
    let depth = 1, j = open + 1;
    for (; j < JCSS.length && depth; j++) depth += JCSS[j] === "{" ? 1 : JCSS[j] === "}" ? -1 : 0;
    out.push(JCSS.slice(open + 1, j - 1));
  }
  return out.join("\n");
}

test("on a phone the chart link's hit area is at least 44px tall without moving the row", () => {
  // Without the LONG pill (UI100 #59) the link is the bare ticker: 16x18px for
  // "ZS". A transparent, absolutely-positioned ::before adds the height.
  const phone = mediaBodies(/^@media \(max-width: 680px\)\s*$/);
  assert.ok(/\.jr-symlink\s*\{[^}]*position:\s*relative/.test(phone), "the link is not the pseudo's containing block");
  const m = /\.jr-symlink::before\s*\{([^}]*)\}/.exec(phone);
  assert.ok(m, "no stretched hit area on the phone chart link");
  assert.ok(/position:\s*absolute/.test(m[1]) && /content:\s*""/.test(m[1]), m[1]);
  const px = (k) => { const v = new RegExp(`(?:^|;|\\s)${k}:\\s*(-?\\d+)px`).exec(m[1]); return v ? -Number(v[1]) : 0; };
  // 18px is the ticker's own line box on a phone (14px type).
  assert.ok(18 + px("top") + px("bottom") >= 44,
    `hit area ${18 + px("top") + px("bottom")}px tall — under the 44px floor`);
});

test("the closed-trade card's chart link reaches 44px too (finding #96)", () => {
  // The closed list is a card per trade at this width and its link sits on a
  // 15px line (12px type): the phone rule above left it at 43px.
  const phone = mediaBodies(/^@media \(max-width: 680px\)\s*$/);
  const m = /\.jr-closed-wrap \.jr-cardable \.jr-symlink::before\s*\{([^}]*)\}/.exec(phone);
  assert.ok(m, "no hit area of its own on the closed card's chart link");
  const px = (k) => { const v = new RegExp(`(?:^|;|\\s)${k}:\\s*(-?\\d+)px`).exec(m[1]); return v ? -Number(v[1]) : 0; };
  assert.ok(15 + px("top") + px("bottom") >= 44,
    `hit area ${15 + px("top") + px("bottom")}px tall on a 15px line — under the 44px floor`);
  // It only moves the edges: the base rule above still supplies the box.
  assert.ok(!/position|content|left|right/.test(m[1]), m[1]);
});

test("the taller edges are the CLOSED list's alone: an open card keeps the base rule's (review, 22 Dec)", () => {
  // Both lists are .jr-cardable. As first written the closed card's rule was
  // `.jr-cardable .jr-symlink::before`, so it also grew every OPEN card's area
  // to 13px above a ticker that has 10px of card over it: the bottom 3.5px of
  // each open card opened the NEXT card's chart (1.5px under the base rule).
  const phone = mediaBodies(/^@media \(max-width: 680px\)\s*$/);
  const rules = [...phone.matchAll(/([^{}]*)\.jr-symlink::before\s*\{([^}]*)\}/g)].map((x) => [x[1].trim(), x[2]]);
  assert.equal(rules.length, 2, `the phone block should carry the base rule and the closed list's: ${rules.map((r) => r[0]).join(" | ")}`);
  assert.equal(rules[0][0], "", "the base rule is no longer a bare .jr-symlink::before");
  assert.equal(rules[1][0], ".jr-closed-wrap .jr-cardable", "the second rule must name the closed CARDS: never .jr-cardable alone (the open table is one too), nor the plain list's rows (10px over their ticker, as an open card has)");
  const top = (body) => -Number((/(?:^|;|\s)top:\s*(-?\d+)px/.exec(body) || [0, 0])[1]);
  assert.ok(top(rules[0][1]) <= 11, `the open card has 10px over its ticker: ${top(rules[0][1])}px above reaches into the card above`);
  // ... and the classes mean what the rule assumes: the closed table sits in
  // .jr-closed-wrap, the open table does not.
  assert.ok(SRC.includes('`<div class="jr-closed-wrap">` +\n      `<table class="jr-table jr-cardable">'), "closedRows no longer wraps its table in .jr-closed-wrap");
  assert.ok(SRC.includes('`<table class="jr-table jr-cardable jr-open-tbl">'), "the open table lost its own class");
  // (the closed trades twice: the detailed table, a card each on a phone, and the plain one)
  assert.equal(SRC.split('class="jr-closed-wrap"').length - 1, 2, "another list now sits in .jr-closed-wrap: re-measure its chart link");
});

test("the top card reserves its filled height at every width where filling it would grow it", () => {
  // It is on screen before the book lands, so any height it gains when filled
  // shoves the page down (42px on a 430px phone on 22 Dec 2026, when a line in it
  // grew and its reserves did not). Each band below was measured filled in a
  // browser (the figures are in journal.css); this pins that the bands are still
  // there, still meet, and that nothing in them is laid out later than the first
  // paint.
  const reserves = [...JCSS.matchAll(/@media ([^{]*)\{\s*\.jr-pnl\s*\{[^}]*min-height:\s*(\d+)px/g)].map((x) => [x[1].trim(), Number(x[2])]);
  assert.deepEqual(reserves, [["(max-width: 329px)", 205], ["(min-width: 330px) and (max-width: 359px)", 189], ["(min-width: 360px) and (max-width: 379px)", 174],
    ["(min-width: 380px) and (max-width: 499px)", 160], ["(min-width: 500px) and (max-width: 769px)", 147]],
    "a reserve band is gone, or its edges moved: re-measure the card at every width");
  // the empty notes and the empty last line hold their line, or the placeholder is short
  assert.ok(/\.jr-pnl-note:empty::before, \.jr-pnl-sub:empty::before \{ content: "\\00a0"; \}/.test(JCSS), "an empty line lost its no-break space");
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  for (const id of ["jr-pnl-open", "jr-pnl-from"]) assert.ok(html.includes(`<span class="jr-pnl-note" id="${id}"></span>`), `${id} is not in the page from the first byte`);
  assert.equal((html.match(/<span class="jr-pnl-total" id="jr-pnl-(?:total|acct)">—<\/span>/g) || []).length, 2, "a figure has no placeholder");
  // it stood `hidden` until 25 Dec 2026, which only a display:flex on .jr-pnl had
  // kept from working: without that rule the card had no height until the book
  // landed, and pushed the whole page down on every visit
  assert.ok(html.includes('<section class="jr-pnl" id="jr-pnl">'), "the card is not on screen from the first byte");
});

test("a touch screen in table mode gets the row's height, and a mouse gets nothing new (finding #96)", () => {
  // Past 680px the open and closed lists are tables with ~40px rows and the
  // link was a bare 20x21px ticker. 44px would reach into the rows above and
  // below, so the area is the row's own height; a fine pointer needs none.
  const touch = mediaBodies(/^@media \(min-width: 681px\) and \(pointer: coarse\)\s*$/);
  assert.ok(touch, "the coarse-pointer block is gone");
  assert.ok(/\.jr-symlink\s*\{[^}]*position:\s*relative/.test(touch), "the link is not the pseudo's containing block");
  const m = /\.jr-symlink::before\s*\{([^}]*)\}/.exec(touch);
  assert.ok(m && /position:\s*absolute/.test(m[1]) && /content:\s*""/.test(m[1]), "no stretched hit area on a touch table");
  const px = (k) => { const v = new RegExp(`(?:^|;|\\s)${k}:\\s*(-?\\d+)px`).exec(m[1]); return v ? -Number(v[1]) : 0; };
  // 20px is the ticker's line box in the table (13px type); a row is ~40px.
  const tall = 20 + px("top") + px("bottom");
  assert.ok(tall >= 36 && tall <= 40, `hit area ${tall}px — it must fill a ~40px row without reaching the next one`);
  // No rule outside a phone or coarse-pointer block: a mouse keeps the bare link.
  const outside = JCSS.replace(/@media[^{]*\{(?:[^{}]|\{[^{}]*\})*\}/g, "");
  assert.ok(!/\.jr-symlink::before/.test(outside), "a hit-area rule leaked outside the phone and touch blocks");
});

test("the record's new lines have styles: muted tokens, tabular figures, no colour literal", () => {
  // journal.js emits these classes (finding #38, #102). A `font:` shorthand
  // resets font-variant-numeric, so each rule that sets one says tabular again.
  for (const sel of [".stat-note", ".jr-rec-line", ".stats > .jr-rec-empty", ".jr-earn-line"]) {
    const m = new RegExp(`(?:^|\\})\\s*${sel.replace(/[.>]/g, "\\$&")}\\s*\\{([^}]*)\\}`).exec(JCSS);
    assert.ok(m, `${sel} has no rule in journal.css`);
    assert.ok(/font-variant-numeric:\s*tabular-nums lining-nums/.test(m[1]), `${sel} prints figures without tabular digits`);
    assert.ok(!/#[0-9a-fA-F]{3,8}\b|rgba?\(/.test(m[1]), `${sel} carries a colour literal: ${m[1]}`);
  }
  for (const [sel, cls] of [[".stat-note", "stat-note"], [".jr-rec-line", "jr-rec-line"], [".jr-rec-empty", "jr-rec-empty"], [".jr-earn-line", "jr-earn-line"]])
    assert.ok(SRC.includes(`class="${cls}"`) || SRC.includes(` ${cls}"`), `journal.js no longer emits ${sel}`);
  // plain text, never an accent: these are notes, not alarms (finding #89). The
  // sentences under the tiles carry the reasons, so they are not muted.
  const tone = (sel) => (new RegExp(`${sel.replace(/[.>]/g, "\\$&")}\\s*\\{[^}]*?(?:^|;|\\s)color:\\s*var\\((--[a-z0-9-]+)\\)`).exec(JCSS) || [])[1];
  assert.equal(tone(".stat-note"), "--muted");
  assert.equal(tone(".jr-rec-line"), "--text-2");
  assert.equal(tone(".stats > .jr-rec-empty"), "--muted-2");
});

test("a touch phone prints the open row's high-water under its R", () => {
  // A touch screen has no tooltip; the high-water is a fact about the position
  // (an open +0.1R that has been +1.2R is a different trade).
  const touch = mediaBodies(/max-width: 680px\) and \(hover: none\)/);
  assert.ok(/\.jr-open-tbl td\.jr-ur\[data-note\]::after\s*\{[^}]*content:\s*attr\(data-note\)/.test(touch),
    "the high-water note is hidden on touch phones again");
  // the best point is measured on the price, for the whole trade: once a part is
  // sold it is not the best of the figure beside it (Origin: +0.38R now, +4.81R),
  // so only a whole trade prints it (test/journal_stale.test.js has the other)
  assert.ok(/data-label="R"\$\{hw\}/.test(SRC) && SRC.includes(': ` title="The best it has been: ${rfmt(t.mfe_r)}" data-note="best ${rfmt(t.mfe_r)}"`;'),
    "the R cell no longer carries the high-water data-note");
});

test("the flip chip sits inside the line the muted tags make (no taller flagged rows)", () => {
  const m = /\.jr-flip\s*\{([^}]*)\}/.exec(JCSS);
  assert.ok(m, ".jr-flip is unstyled");
  assert.ok(/font:[^;]*\/1\s/.test(m[1]), `the flip chip's line-height grew back: ${m[1]}`);
  assert.ok(/padding:\s*0\s+\d+px/.test(m[1]), `the flip chip has vertical padding again: ${m[1]}`);
});


// ── WHO DECIDED THE EXIT (2026-08-13) ────────────────────────────────────────
// The bot book is meant to be evidence about the FROZEN RULES. On the live book
// 21 of 40 closes are `manual` — the owner clicking Close — and every aggregate
// on the page pools them with the 19 the rules made. The two halves do not
// resemble each other: rules -6.97R over 19, owner +0.16R over 21. Read as one
// number they cancel into a shrug, and the strategy-review checkpoint has
// already been declared satisfied on the blend.
//
// These pins are about a CAVEAT, not a calculation: nothing here changes what
// stats() returns. What must not silently regress is the classification.
suite("who decided the exit");

const dctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, VivekUtil: globalThis.VivekUtil });
vm.runInContext(
  "const esc = (s) => String(s); let detail = true;\n" + WORDS
  + slice("const rcls = (r) =>", ";\n") + "\n" + slice("const rfmt = (r) =>", ";\n") + "\n"
  + slice("const MECHANICAL_EXITS =", "];\n") + "\n"
  + slice("function deciderSplit(list) {", "\n  }") + "\n"
  + slice("function deciderHTML(list) {", "\n  }") + "\n"
  + slice("let MAX_HOLD_DAYS =", ";\n") + "\n" + slice("const PLAIN_END = {", "\n  };") + "\n" + slice("function plainWhy(list, nOwn) {", "\n  }") + "\n"
  + slice("function exitMechSplit(list) {", "\n  }") + "\n"
  + slice("function exitMechHTML(list) {", "\n  }") + "\n"
  + slice("function tfSplit(list) {", "\n  }") + "\n"
  + slice("function tfLineHTML(list) {", "\n  }") + "\n"
  + slice("const excursionTip = (t)", "\n  };") + "\n"
  + slice("const wrongFromEntry = (t)", ";\n") + "\n"
  + slice("const wfeMark = (t)", ";\n") + "\n"
  + slice("const REASON_TIP = {", "  };\n") + "\n"
  + slice("const reasonTip = (r)", ";\n") + "\n"
  + slice("let TIDE = null", ";\n") + "\n" + slice("const finiteOr = ", ";\n") + "\n"
  + slice("function stamp(ms) {", "\n  }") + "\n"
  + slice("function tideHTML(t) {", "\n  }") + "\n"
  + "this.deciderSplit = deciderSplit; this.deciderHTML = deciderHTML;\n"
  + "this.exitMechSplit = exitMechSplit; this.exitMechHTML = exitMechHTML;\n"
  + "this.tfSplit = tfSplit; this.tfLineHTML = tfLineHTML;\n"
  + "this.wrongFromEntry = wrongFromEntry; this.excursionTip = excursionTip;\n"
  + "this.reasonTip = reasonTip; this.reasonWord = reasonWord; this.tideHTML = tideHTML;\n"
  + "this.MECHANICAL_EXITS = MECHANICAL_EXITS; this.setDetail = (on) => { detail = on; };\n", dctx);
const { deciderSplit, deciderHTML, exitMechSplit, exitMechHTML, MECHANICAL_EXITS } = dctx;
const { tfSplit, tfLineHTML, wrongFromEntry, excursionTip, reasonTip, reasonWord, tideHTML } = dctx;

const cl = (reason, r) => ({ status: "closed", exit_reason: reason, realized_r: r });

test("the mechanical reasons are exactly config's rules exits, and never 'manual'", () => {
  // stop / time / trail / target are the frozen rules acting. Adding "manual"
  // to this list would erase the entire distinction in one edit, which is why
  // it is asserted by value rather than by length. NEXT100 #9: the value is
  // config.VIVEK_BOT_RULES_EXITS (read from config.py, never re-typed here),
  // which tests/test_rules_exits.py keeps append-only and manual-free.
  const cfg = fs.readFileSync(path.resolve(__dirname, "../scanner/config.py"), "utf8");
  const m = /^VIVEK_BOT_RULES_EXITS\s*=\s*\(([^)]*)\)/m.exec(cfg);
  assert.ok(m, "config.VIVEK_BOT_RULES_EXITS moved — re-point this pin");
  assert.deepEqual([...MECHANICAL_EXITS], [...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1]));
  assert.ok(!MECHANICAL_EXITS.includes("manual"), "a hand close can never be a rules exit");
});

test("a stop-out is the rules, a manual close is not", () => {
  const s = deciderSplit([cl("stop", -1), cl("manual", 0.1)]);
  assert.equal(s.bot, 1); assert.equal(s.own, 1);
  assert.equal(s.botR, -1); assert.ok(Math.abs(s.ownR - 0.1) < 1e-9);
});

test("the 28-day time-stop counts as the BOT — it is the rule firing, not a human", () => {
  const s = deciderSplit([cl("time", 0.2)]);
  assert.equal(s.bot, 1, "a time-stop is a mechanical exit");
  assert.equal(s.own, 0);
});

test("an ABSENT exit_reason counts as manual, matching how the row renders", () => {
  // closedRows falls back to "manual" for a missing value; the split must agree
  // or the caveat would describe a different set than the table beneath it.
  const s = deciderSplit([{ status: "closed", realized_r: 0.5 }]);
  assert.equal(s.own, 1); assert.equal(s.bot, 0);
});

test("case and whitespace do not smuggle a manual close into the bot's evidence", () => {
  assert.equal(deciderSplit([cl("STOP", -1)]).bot, 1);
  assert.equal(deciderSplit([cl(" Time ", 1)]).bot, 0, "a padded value is not silently trusted");
});

test("open rows are never counted — this is a caveat on the CLOSED table", () => {
  const s = deciderSplit([{ status: "open", exit_reason: "stop", realized_r: 9 }, cl("stop", -1)]);
  assert.equal(s.n, 1); assert.equal(s.botR, -1);
});

test("a missing realized_r contributes 0 rather than NaN-ing the whole sum", () => {
  // A NaN here would make every later comparison false and the caveat would
  // read "+NaNR" — the same disarm-by-NaN failure the guards fixed in Tier 1.
  const s = deciderSplit([cl("stop", undefined), cl("stop", -2)]);
  assert.equal(s.botR, -2);
});

test("the CAVEAT is silent when the book is one-sided (the mech shape may still show)", () => {
  // A caveat that always shows stops being read. Nothing to disambiguate when
  // every close came from the same decider — but an all-mechanical book is
  // exactly where the by-exit shape matters (the Sep-4+ world), so the
  // jr-decider line disappearing must not take jr-mech with it.
  const allMech = deciderHTML([cl("stop", -1), cl("time", 1)]);
  assert.ok(!allMech.includes("jr-decider"), "all-mechanical needs no who-closed caveat");
  assert.ok(allMech.includes("jr-mech"), "the by-exit shape still renders for an all-rules book");
  assert.equal(deciderHTML([cl("manual", 1)]), "", "all-manual needs neither line");
  assert.equal(deciderHTML([]), "");
});

test("and it SPEAKS, with both counts and both R totals, when they are mixed", () => {
  const h = deciderHTML([cl("stop", -3), cl("stop", -1), cl("manual", 0.5)]);
  assert.ok(h.includes("<b>2</b>") && h.includes("-4.00R"), `bot side missing: ${h}`);
  assert.ok(h.includes("<b>1</b>") && h.includes("+0.50R"), `owner side missing: ${h}`);
  // 25 Dec 2026: "by hand", never "you": the page is read by people who closed nothing
  assert.ok(h.includes("🤖 closed by the bot <b>2</b>") && h.includes("✋ closed by hand <b>1</b>") && !/\byou\b/.test(h), h);
  // the list shows every closed trade, the results above it the bot's alone
  // (finding #38, NEXT100 #55): the line's tooltip says so
  assert.ok(/title="This list shows every closed trade\. The results above and More numbers count only the ones the bot closed\."/.test(h), h);
});

test("on the plain page: what became of them, a sentence each, with no R and nobody left out", () => {
  dctx.setDetail(false);
  try {
    const say = (rows) => (deciderHTML(rows).match(/<li>.*?<\/li>/g) || []).map((l) => l.replace(/<[^>]+>/g, ""));
    const rows = [cl("stop", -3), cl("stop", -1), cl("time", 1), cl("time", -1), cl("time", 0), cl("trail", 0.4), cl("target", 2), cl("target", 1), cl("d14", -0.1), cl("manual", 0.5), cl(undefined, 1)];
    assert.deepEqual(say(rows), [
      "2 fell to their stop, the price where the bot gives up: all lost.",
      "3 ran out of time (28 days): 1 made money, 1 lost, 1 came out level.",
      "1 reached a target, then fell back to the raised stop: it made money.",
      "2 reached all three targets: all made money.",
      "3 were closed by hand, by the owner."], "a reason that is not yet one of the rules' own is a hand close, as everywhere on the page");
    MECHANICAL_EXITS.push("d14");
    try { assert.ok(say(rows).includes("1 closed as “d14”: it lost."), "a reason with no words of its own is still counted"); } finally { MECHANICAL_EXITS.pop(); }
    assert.deepEqual(say([cl("time", -1), cl("time", 0)]), ["2 ran out of time (28 days): 1 lost, 1 came out level."], "a trade that came out level did not lose");
    assert.deepEqual(say([cl("stop", -1)]), ["1 fell to its stop, the price where the bot gives up: it lost."]);
    assert.deepEqual(say([cl("manual", 1)]), ["1 was closed by hand, by the owner."]);
    assert.equal(deciderHTML([]), "");
  } finally { dctx.setDetail(true); }
});

test("renderSide actually prints it above the closed table", () => {
  // A caveat computed and never rendered is not a caveat.
  assert.ok(/deciderHTML\(d\.closed\) \+ closedRows\(d\.closed, side\)/.test(SRC),
    "renderSide no longer prefixes the closed table with the decider split");
});

// ── the record tiles (finding #38, 22 Dec 2026) ─────────────────────────────
// The six tiles used to pool the rules' closes with the owner's hand closes
// (-41.87R over 241 on the day this was written, when the rules' own record
// was -47.99R over 169 and the hand closes +6.12R over 72). They now print the
// RULES' closes of the view the cycle switch shows, the hand closes on their
// own line underneath, and beside the rules figure the same closes plus every
// open row at its mark. The arithmetic (viewRecord) is held to
// scripts/decision_pack.py by tests/fixtures/record_cases.json in
// test/journal_checkpoints.test.js; these pins are about what is PRINTED.
suite("finding #38 — the record tiles print the rules' closes, never the pool");

const recx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, Intl, BigInt, VivekUtil: globalThis.VivekUtil });
vm.runInContext(
  "let EQUITY = 150000, FX_AUDUSD = 0.66;\n" + WORDS
  + slice("const esc = (s) =>", ";\n") + "\n"
  + slice("const rcls = (r) =>", ";\n") + "\n"
  + slice("const rfmt = (r) =>", ";\n") + "\n"
  + slice("const pcls = (v) =>", ";\n") + "\n"
  + slice("const dfmt = (v) =>", ";\n") + "\n"
  + slice("const round = (v, n)", ";\n") + "\n"
  + slice("const money0 = (v) =>", ";\n") + "\n"
  + slice("const startCapital = () =>", ";\n") + "\n"
  + slice("const isAudRow = (t) =>", ";\n") + "\n"
  + slice("const fxOf = (t) =>", ";\n") + "\n"
  + slice("const dollarsOf = (t) =>", ";\n") + "\n"
  + slice("function exitMs(t) {", "\n  }") + "\n"
  + slice("const ymd = (d) =>", ";\n") + "\n"
  + slice("function exitDay(t) {", "\n  }") + "\n"
  + slice("const byExit = (closed) =>", ";\n") + "\n"
  + slice("function stats(closed, openN) {", "\n  }") + "\n"
  + slice("function series(closed) {", "\n  }") + "\n"
  + slice("const MECHANICAL_EXITS =", "];\n") + "\n"
  + slice("function pyRound(x, nd) {", "\n  }") + "\n"
  + slice("const prR = ", ";\n") + "\n"
  + slice("const prIsRules = ", ";\n") + "\n"
  + slice("const openRowR = ", ";\n") + "\n"
  + slice("function viewRecord(d) {", "\n  }") + "\n"
  + "let detail = true;\n" + slice("const centsOf = (avg) =>", "; };\n") + "\n" + slice("const signOf = ", ";\n") + "\n" + slice("const perDollar = ", ";\n") + "\n" + slice("const zeroCls = ", ";\n") + "\n"
  + slice("function statCards(host, s, rec, acct) {", "\n  }") + "\n"
  + slice("function recordNote(rec, acct) {", "\n  }") + "\n"
  + slice("function recordEmpty(view) {", "\n  }") + "\n"
  + slice("const finiteOr = ", ";\n") + "\n" + slice("function partSold(t) {", "\n  }") + "\n" + slice("function accountNow(book) {", "\n  }") + "\n"
  + slice("function accountLines(book) {", "\n  }") + "\n"
  // the painter of the sum at the foot of the page, over a stand-in for its element
  + slice("const d2   = (v) =>", ";\n") + "\n"
  + "const paintSum = (bot) => { const state = { bot }, box = { innerHTML: '' }, $ = (s) => (s === '#jr-sum' ? box : null);\n"
  + slice("function renderAccountSum() {", "\n  }") + "\nrenderAccountSum(); return box.innerHTML; };\n"
  + "this.REC = { stats, series, viewRecord, statCards, recordNote, recordEmpty, perDollar, accountNow, accountLines, paintSum, money0, MECHANICAL_EXITS, setDetail: (on) => { detail = on; } };\n", recx);
const REC = recx.REC;

// What renderSide does with a view, minus the DOM: the tiles' HTML and text.
function recTiles(view, acct) {
  const rec = REC.viewRecord(view);
  const host = { innerHTML: "" };
  REC.statCards(host, REC.stats(rec.rules, view.open.length), rec, acct);
  const cards = host.innerHTML.split('<div class="stat-card">').slice(1).map((c) => {
    const label = /<div class="stat-label">([\s\S]*?)<\/div><div class="stat-value/.exec(c)[1];
    const val = /<div class="stat-value ([^"]*)">([\s\S]*)<\/div><\/div>$/.exec(c);
    return { label: label.replace(/<[^>]+>/g, ""), title: (/title="([^"]*)"/.exec(label) || [])[1] || "",
             cls: val[1].trim(), text: val[2].replace(/<[^>]+>/g, "|").replace(/\|+/g, "|").replace(/\|$/, "") };
  });
  return { rec, html: host.innerHTML, cards, by: Object.fromEntries(cards.map((c) => [c.label, c])) };
}
const recClose = (id, reason, r, day, extra) => Object.assign({ id, market: "nasdaq", status: "closed", realized_r: r,
  risk_usd: 100, exit_date: day, exit_time: "16:00", entry_date: "2026-11-03" }, reason == null ? {} : { exit_reason: reason }, extra);
const recOpen = (id, booked, unreal, extra) => Object.assign({ id, market: "nasdaq", status: "open", realized_r: booked, unreal_r: unreal }, extra);
// Three rules closes (+2, -1, -1.5 = -0.5R, one win), two hand closes
// (+3, +0.5 = +3.5R) and two open rows (a runner at 1.2 + 0.4, a new row at
// -0.02 - 0.28): with them, (-0.5 + 1.6 - 0.3) over 5 = +0.16R a trade.
const REC_MIXED = {
  closed: [recClose("a", "target", 2, "2026-11-10"), recClose("b", "stop", -1, "2026-11-12"), recClose("c", "time", -1.5, "2026-11-20"),
           recClose("d", "manual", 3, "2026-11-15"), recClose("e", null, 0.5, "2026-11-16")],
  open: [recOpen("f", 1.2, 0.4), recOpen("g", -0.02, -0.28)],
};

test("six tiles, in the order the page reads: the rules record first", () => {
  const t = recTiles(REC_MIXED);
  assert.deepEqual(t.cards.map((c) => c.label),
    ["Closed by the bot", "Their total", "Made money", "Their average", "Average, open trades included", "Biggest slide"],
    "what anybody can read comes first: how many, what they came to in dollars, how many made money");
  assert.equal(t.by["Closed by the bot"].text, "3| · 2 open");
  assert.equal(t.by["Their total"].text, "-$50|-0.50R in all");
  assert.equal(t.by["Made money"].text, "33%|1 of 3 trades");
  assert.equal(t.by["Their average"].text, "-0.17R|17c lost for each $1 at risk");
  assert.equal(t.by["Biggest slide"].text, "-2.50R|in the running total");
});

test("the plain page has four of them, in dollars and cents, and the way to the figure at the top", () => {
  // Two test readers of the finished page, 25 Dec 2026: "I followed the top and the
  // lists; I started closing the page at the six boxes."
  const acct = REC.accountNow(REC_MIXED);
  REC.setDetail(false);
  try {
    const t = recTiles(REC_MIXED, acct);
    assert.deepEqual(t.cards.map((c) => [c.label, c.text, c.cls]), [
      ["Closed by the bot", "3| · 2 open", ""], ["Made money", "33%|1 of 3 trades", ""],
      ["Total of the 3", "-$50|the whole account: +$300", "r-neg"], ["On average", "-17c|for each $1 at risk", "r-neg"]]);
    assert.ok(!/\dR\b/.test(t.cards.map((c) => c.text).join(" ")), "an R is on the plain page's tiles");
    // one set of rules picked: its own total, and nothing about the account
    assert.equal(recTiles(REC_MIXED).by["Total of the 3"].text, "-$50");
    const one = recTiles({ closed: [recClose("a", "stop", -1, "2026-11-10")], open: [] });
    assert.deepEqual(one.cards.map((c) => c.text), ["1| · 0 open", "0%|0 of 1 trade", "-$100", "-$1.00|for each $1 at risk"]);
    assert.deepEqual(recTiles({ closed: [], open: [] }).cards.map((c) => c.text), ["0| · 0 open", "—", "—", "—"]);
    const words = REC.recordNote(t.rec, acct).replace(/<[^>]+>/g, "");
    assert.ok(words.startsWith("The one that made money made $2.00 for each $1 at risk, and the other 2 lost $1.25. So far the wins do not cover the losses.The owner closed 2 trades by hand: +$350. The last was on 16 Nov."), words);
    assert.ok(!/\dR\b/.test(words), words);
  } finally { REC.setDetail(true); }
});

test("the hand closes are in none of them", () => {
  // Pooled, this book reads +3.00R over 5, +0.60R a trade, 60% wins.
  const t = recTiles(REC_MIXED), all = t.cards.map((c) => c.text).join(" ");
  assert.ok(!/\+3\.00R|\+0\.60R|60%|\+\$300/.test(all), `a pooled figure is on a tile: ${all}`);
  const handOnly = recTiles({ closed: [recClose("d", "manual", 3, "2026-11-15")], open: [] });
  assert.deepEqual(handOnly.cards.map((c) => c.text), ["0| · 0 open", "—", "—", "—", "—", "—"],
    "a view with hand closes alone has no rules record to print");
});

test("beside the rules figure: the same closes plus the open rows at their marks, labelled plainly", () => {
  const t = recTiles(REC_MIXED), w = t.by["Average, open trades included"];
  assert.equal(w.text, "+0.16R|5 trades, at the latest prices");
  assert.equal(w.cls, "r-pos");
  assert.equal(t.by["Their average"].cls, "r-neg", "the two figures can sit on opposite sides of zero, and say so");
  // the title carries the pack's own three decimals, for checking against its printout
  assert.match(w.title, /\+0\.80R over 5 \(3 closed \+ 2 open\) = \+0\.160R each\.$/);
  assert.match(w.title, /An open trade's result can still change\./);
  assert.match(t.by["Their average"].title, /-0\.50R over 3 = -0\.167R each\.$/);
  assert.match(t.by["Their average"].title, /Trades closed by hand are not in it\./);
});

test("an average R is also said in money: the same two digits, a win, a loss, level, and past a dollar", () => {
  assert.equal(REC.perDollar(-0.2849), "28c lost for each $1 at risk", "-0.28R beside it: one figure, rounded one way");
  assert.equal(REC.perDollar(0.05), "5c made for each $1 at risk");
  assert.equal(REC.perDollar(-1.2), "$1.20 lost for each $1 at risk");
  for (const v of [0, 0.004, -0.004]) assert.equal(REC.perDollar(v), "level: nothing made or lost");
});

test("the tiles follow the rules-exit list in force, the way loadBotRules adopts it (in place)", () => {
  // config VIVEK_BOT_RULES_EXITS is APPEND-ONLY and arrives through
  // bot_rules.json; a new reason must move the tiles and their title with no
  // edit here (NEXT100 #9).
  const book = { closed: [recClose("a", "stop", -1, "2026-11-10"), recClose("b", "d14", 0.5, "2026-11-12")], open: [] };
  assert.match(recTiles(book).by["Their average"].title, /by its own rules \(stop hit, time limit, raised stop hit, all targets hit\)\./);
  assert.equal(recTiles(book).by["Closed by the bot"].text, "1| · 0 open");
  REC.MECHANICAL_EXITS.push("d14");
  try {
    assert.match(recTiles(book).by["Their average"].title, /\(stop hit, time limit, raised stop hit, all targets hit, d14\)\./);
    assert.equal(recTiles(book).by["Closed by the bot"].text, "2| · 0 open");
    assert.equal(recTiles(book).by["Their average"].text, "-0.25R|25c lost for each $1 at risk");
  } finally { REC.MECHANICAL_EXITS.pop(); }
});

test("an ended cycle with no open row says so instead of repeating itself silently", () => {
  const t = recTiles({ closed: REC_MIXED.closed, open: [] });
  assert.equal(t.by["Average, open trades included"].text, "-0.17R|none are open");
  assert.equal(t.by["Closed by the bot"].text, "3| · 0 open");
});

test("open rows and no rules close yet: dashes, never a fake +0.00R, and the open figure still reads", () => {
  const t = recTiles({ closed: [], open: REC_MIXED.open });
  assert.equal(t.by["Closed by the bot"].text, "0| · 2 open");
  assert.deepEqual(["Their average", "Their total", "Made money", "Biggest slide"].map((k) => t.by[k].text), ["—", "—", "—", "—"]);
  assert.deepEqual(["Their average", "Their total", "Made money", "Biggest slide"].map((k) => t.by[k].cls), ["", "", "", ""],
    "a dash carries no green or red");
  assert.equal(t.by["Average, open trades included"].text, "+0.65R|2 trades, at the latest prices");
  assert.ok(!/\+0\.00R/.test(t.html));
});

test("the win rate rounds as the decision pack's does (half to even), and the tiles are text only", () => {
  // 1 of 8 = 12.5%: Python's round() gives 12, toFixed(0) would print 13.
  const eight = Array.from({ length: 8 }, (_, i) => recClose("w" + i, "stop", i ? -1 : 1, "2026-11-1" + i));
  assert.equal(recTiles({ closed: eight, open: [] }).by["Made money"].text, "12%|1 of 8 trades");
  const html = recTiles(REC_MIXED).html;
  assert.ok(!/<button|<a |<input|onclick|data-cyc|href=/.test(html), "a control or a link is on the evidence tiles");
});

test("the curve and the drawdown tile describe the same rows (TOP100 #30)", () => {
  const rec = REC.viewRecord(REC_MIXED);
  const pts = REC.series(rec.rules);
  assert.equal(pts.length, rec.nRules + 1);
  assert.equal(pts[pts.length - 1].r, -0.5, "the curve ends on the rules total, not the pooled +3.00R");
  // walked in exit order: +2, +1, -0.5 -> peak 2, trough -0.5
  assert.equal(REC.stats(rec.rules, 0).maxDDR, -2.5);
});

test("under the tiles, in sentences: why, whose trades are left out, and how it fits the figure at the top", () => {
  // Three test readers of 25 Dec 2026 followed "See the results" from -$7,253 to
  // -$15,259 and took one of them for a mistake; the plainest sentence on the page
  // (the wins do not cover the losses) was in a fold, and no word said whose hand.
  const words = (rec, acct) => (REC.recordNote(rec, acct).match(/<div class="jr-rec-line">.*?<\/div>/g) || []).map((l) => l.replace(/<[^>]+>/g, ""));
  const rec = REC.viewRecord(REC_MIXED);
  const WHY = "The one that made money made +2.00R, and the other 2 averaged -1.25R. So far the wins do not cover the losses.";
  const HAND = "The owner closed 2 trades by hand: +$350 (+3.50R). The last was on 16 Nov. They are not in the numbers above.";
  assert.deepEqual(words(rec), [WHY, HAND]);
  // with every trade in view (`acct`): the way from the tiles to the top of the page
  const acct = REC.accountNow({ closed: REC_MIXED.closed, open: [recOpen("f", 1.2, 0.4, { booked_pct: 0.75, risk_usd: 100, unreal_usd: 40 })] });
  assert.equal(words(rec, acct)[2], "That is not the whole account. With the owner’s trades, the open ones as they stand (+$40) and the parts of them already sold, less costs (+$120), it is at +$460, the figure at the top.");
  assert.equal(REC.stats(rec.rules, 0).totalD + REC.stats(rec.hand, 0).totalD + 40 + 120, acct.now - acct.start, "the sentence does not add up");
  const bot = REC.viewRecord({ closed: rec.rules, open: rec.nOpen ? REC_MIXED.open : [] });
  assert.ok(words(bot, acct)[1].startsWith("That is not the whole account. With the open ones as they stand (+$40) and the parts"), words(bot, acct)[1]);
  assert.ok(words(REC.viewRecord({ closed: REC_MIXED.closed, open: [] }), acct)[2].startsWith("That is not the whole account. With the owner’s trades, it is at "));
  // plurals, the other way round, and nothing said where there is nothing to say
  const many = REC.viewRecord({ closed: [recClose("a", "stop", 1, "2026-11-10"), recClose("b", "stop", 2, "2026-11-11"), recClose("c", "time", -1, "2026-11-12")], open: [] });
  assert.deepEqual(words(many), ["The 2 that made money made +1.50R each on average, and the other one came to -1.00R. So far the wins cover the losses."]);
  assert.deepEqual(words(many, REC.accountNow({ closed: many.rules, open: [] })), words(many), "nothing open and nothing by hand: the tiles are the whole account");
  assert.deepEqual(words(REC.viewRecord({ closed: [recClose("d", "manual", 3, "2026-11-15")], open: [] })),
    ["The owner closed 1 trade by hand: +$300 (+3.00R). It was on 15 Nov. It is not in the numbers above."]);
  assert.deepEqual(words(REC.viewRecord({ closed: [recClose("a", "stop", -1, "2026-11-10")], open: [] })), []);
  assert.deepEqual(words(REC.viewRecord({ closed: [], open: [] })), []);
  assert.ok(/const acct = cycleView === "all" && [^\n]* \? accountNow\(d0\) : null;/.test(SRC), "one set of rules is no part of the whole account's sum");
});

// ── THE WHOLE ACCOUNT (owner, 25 Dec 2026) ──────────────────────────────────
// Four AI readers playing strangers read the page cold: every one took the green
// total of the open trades for the result. The account was down $7,253 that day,
// and the page said so nowhere: its "account value" was the closed trades alone.
test("with no part of any open trade sold, the banked line is what buying them cost, and says so", () => {
  // it holds every open trade's buying costs: "the parts of them already sold (-$1)" of trades that have sold nothing
  const book = { closed: [recClose("a", "stop", -1, "2026-11-10")], open: [recOpen("g", -0.01, 0.2, { risk_usd: 100, unreal_usd: 20 })] };
  assert.equal(REC.accountNow(book).what, "costs");
  assert.ok(REC.recordNote(REC.viewRecord(book), REC.accountNow(book)).includes("the open ones as they stand (+$20) and what it cost to buy them (-$1), it is at <b>-$81</b>"), REC.recordNote(REC.viewRecord(book), REC.accountNow(book)));
  assert.deepEqual(Array.from(REC.accountLines(book), (l) => l[0])[2], "What it cost to buy the open trades");
});
test("the whole account: the start, every closed trade, what open trades have banked, and what they stand at", () => {
  const open = [recOpen("f", 1.2, 0.4, { booked_pct: 0.75, risk_usd: 100, unreal_usd: 40, entry_date: "2026-09-01" }),   // a part-sold trade: $120 banked, $40 still open
    recOpen("g", 0, -0.28, { risk_usd: 100, unreal_usd: -28 }), recOpen("h", 0, null, { risk_usd: 100 })];   // one with no price yet adds nothing
  const a = REC.accountNow({ closed: REC_MIXED.closed.concat([null]), open: open.concat([null]) });
  assert.deepEqual([a.start, a.done, a.banked, a.held, a.now], [150000, 300, 120, 12, 150432]);
  // ASX trades are in A$ and are converted, on every one of the three parts
  const asx = (t) => Object.assign({}, t, { market: "asx" });
  const b = REC.accountNow({ closed: [asx(recClose("a", "stop", -1, "2026-11-10"))], open: [asx(open[0])] });
  assert.deepEqual([b.done, b.banked, b.held], [-66, 79.2, 40 * 0.66]);
  assert.equal(REC.accountNow({}).now, 150000);
});

test("the sum at the foot of the page adds up, line by line, to the cent, out of figures the page prints elsewhere", () => {
  const open = [recOpen("f", 1.2, 0.4, { booked_pct: 0.75, risk_usd: 100.33, unreal_usd: 40.126 }), recOpen("g", 0, -0.28, { risk_usd: 100, unreal_usd: -28.005 })];
  const book = { closed: REC_MIXED.closed, open }, rec = REC.viewRecord(book);
  const linesOf = (b) => Array.from(REC.accountLines(b), (l) => Array.from(l));   // out of the vm's own realm
  const lines = linesOf(book), of = Object.fromEntries(lines);
  assert.deepEqual(lines.map((l) => l[0]), ["It is counted from", "Trades the bot closed", "Trades closed by hand",
    "Parts already sold of open trades, less costs", "What is still held of open trades", "The whole account now"]);
  assert.equal(of["Trades the bot closed"], REC.stats(rec.rules, 0).totalD, "not the Their total tile's dollars");
  assert.equal(of["Trades closed by hand"], REC.stats(rec.hand, 0).totalD, "not the by-hand line's dollars");
  const cents = (v) => Math.round(v * 100);
  assert.equal(lines.slice(0, -1).reduce((s, l) => s + cents(l[1]), 0), cents(of["The whole account now"]), "the column does not add up");
  assert.ok(Math.abs(of["The whole account now"] - REC.accountNow(book).now) < 0.03, "the foot and the headline disagree");
  // no line for what there is none of, and no $150,000 for a book that did not load
  assert.deepEqual(linesOf({ closed: [recClose("a", "stop", -1, "2026-11-10")], open: [] }).map((l) => l[0]),
    ["It is counted from", "Trades the bot closed", "The whole account now"]);
  for (const none of [{ closed: [], open: [] }, {}, undefined, null]) assert.deepEqual(linesOf(none), [], JSON.stringify(none));
  // as painted: the ends are amounts, the parts are signed and coloured, a zero is neither
  const html = REC.paintSum({ closed: REC_MIXED.closed, open: [recOpen("z", 0, 0, { risk_usd: 100, unreal_usd: 0 })] });
  assert.ok(html.startsWith("<div><dt>It is counted from</dt><dd>$150,000.00</dd></div>"), html);
  assert.ok(html.includes('<dt>Trades the bot closed</dt><dd class="r-neg">-$50.00</dd>') && html.includes('<dt>Trades closed by hand</dt><dd class="r-pos">+$350.00</dd>'), html);
  assert.ok(html.includes('<dt>What is still held of open trades</dt><dd class="">$0.00</dd>'), html);
  assert.ok(html.endsWith("<div><dt>The whole account now</dt><dd>$150,300.00</dd></div>"), html);
  assert.equal(REC.paintSum({ closed: [], open: [] }), "");
});

test("an open trade is worth to the account what the engine's own guard says it is worth", () => {
  // vivek_guard: (_unreal_r(p, price) + realized_r) * risk_usd, summed over the open rows
  const guard = fs.readFileSync(path.resolve(__dirname, "../scanner/broker/vivek_guard.py"), "utf8");
  assert.ok(/total \+= \(_unreal_r\(p, price\) \+ _num\(p\.get\("realized_r"\)\)\) \* risk_usd/.test(guard), "the guard values an open trade another way now: re-read accountNow");
  const book = JSON.parse(fs.readFileSync(path.resolve(__dirname, "e2e/fixtures/data/vivek_bot_book.json"), "utf8"));
  const a = REC.accountNow(book), num = (v) => (typeof v === "number" ? v : 0), fx = (t) => (t.market === "asx" ? 0.66 : 1);
  const want = book.open.reduce((s, t) => s + (num(t.unreal_r) + num(t.realized_r)) * num(t.risk_usd) * fx(t), 0);
  assert.ok(Math.abs(a.banked + a.held - want) < 0.05 * book.open.length, `${a.banked + a.held} vs ${want}`);
});

// The shipped painter over a stand-in for the card.
function topCard(book, over) {
  const els = {}, el = (id) => (els[id] = els[id] || { hidden: true, style: {}, textContent: "", innerHTML: "", className: "", title: "" });
  const cx = vm.createContext(Object.assign({ DTF: globalThis.DTF, NF: globalThis.NF, Intl, VivekUtil: globalThis.VivekUtil, $: el, state: { bot: book }, botTried: true, botLoadErr: null,
    marksAge: () => ({ text: "", span: "" }), staleNote: () => "", shutScanNote: () => "" }, over || {}));
  vm.runInContext("let EQUITY = 150000, FX_AUDUSD = 0.5;\n" + WORDS + ["const pcls = (v) =>", "const zeroCls = ", "const dfmt = (v) =>", "const d2   = (v) =>", "const money0 = (v) =>",
    "const startCapital = () =>", "const isAudRow = (t) =>", "const fxOf = (t) =>", "const dollarsOf = (t) =>"].map((m) => slice(m, ";\n")).join("\n") + "\n"
    + slice("function pyRound(x, nd) {", "\n  }") + "\n" + ["const nameOf = (t) =>", "const LEGAL_END = "].map((m) => slice(m, "\n")).join("\n") + "\n" + slice("const shortName = (t) => {", "\n  };") + "\n"
    + slice("const finiteOr = ", ";\n") + "\n" + slice("function partSold(t) {", "\n  }") + "\n" + slice("function accountNow(book) {", "\n  }") + "\n" + slice("function renderPnlHeadline() {", "\n  }") + "\nrenderPnlHeadline();", cx);
  const words = (id) => (els[id] ? (els[id].innerHTML || els[id].textContent).replace(/<[^>]*>/g, "") : null);
  return { open: words("#jr-pnl-total"), openCls: els["#jr-pnl-total"] && els["#jr-pnl-total"].className, note: words("#jr-pnl-open"),
    acct: words("#jr-pnl-acct"), acctCls: els["#jr-pnl-acct"] && els["#jr-pnl-acct"].className, from: words("#jr-pnl-from"), box: els["#jr-pnl"], els };
}
test("the top card: what the open trades are up, and beside it the whole account, a loss as plainly as a gain", () => {
  const row = (usd, more) => Object.assign({ market: "nasdaq", unreal_usd: usd, risk_usd: 100, realized_r: 0, entry_date: "2026-07-01" }, more);
  const c = topCard({ open: [row(300), row(-100), row(0.001), row(null), row(50, { market: "asx" })],
    closed: [Object.assign(recClose("a", "stop", -5, "2026-11-10"), { risk_usd: 1000, entry_date: "2026-06-28" })] });
  // A$50 at 0.50 is US$25: the total and the count are both in US dollars
  assert.deepEqual([c.open, c.openCls.trim()], ["+$225.00", "jr-pnl-total r-pos"]);
  assert.equal(c.note, "5 trades: 2 up, 1 down, 1 level, 1 with no price yet");
  assert.deepEqual([c.acct, c.acctCls.trim()], ["-$4,775", "jr-pnl-total r-neg"]);
  assert.equal(c.from, "$145,225 now, counted from $150,000 (-3.2%). See the results");
  assert.ok(/<a href="#sec-bot">See the results<\/a>/.test(c.els["#jr-pnl-from"].innerHTML));
  assert.equal(c.els["#jr-pnl-acct"].title, "$150,000 to start, -$5,000 from closed trades, $0 of buying costs on open trades, +$225 on what is still held.");
  assert.equal(topCard({ open: [row(10)], closed: [] }).note, "1 trade: 1 up, 0 down");
  // a book with nothing open still shows the account; one with no trade at all shows no card
  const none = topCard({ open: [], closed: [recClose("a", "stop", -1, "2026-11-10")] });
  assert.deepEqual([none.open, none.openCls.trim(), none.note, none.acct], ["$0.00", "jr-pnl-total", "Nothing is open right now", "-$100"]);
  const empty = topCard({ open: [], closed: [] });
  assert.deepEqual([empty.box.hidden, empty.box.style.display, empty.open], [true, "none", null]);
  assert.equal(topCard({ open: [], closed: [] }, { botTried: false }).box.style.display, undefined, "the card must stand until a load has been tried");
});

test("the open trades' total stays the first number on the page, and what the money is comes before any of it", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  // owner, 2026-07-22
  const at = ["jr-pnl-total", "jr-pnl-acct", "jr-pnl-sub", "bot-open"].map((id) => html.indexOf(`id="${id}"`));
  assert.ok(at.every((x, i) => x > 0 && (!i || x > at[i - 1])), String(at));
  const intro = html.indexOf('<p class="jr-intro">');
  assert.ok(intro > 0 && intro < html.indexOf('id="jr-pnl"') && /pretend money/.test(html.slice(intro, html.indexOf("</p>", intro))));
  // the two figures are one size: the loss reads as loudly as the gain
  assert.equal((JCSS.match(/\.jr-pnl-total\s*\{[^}]*font/g) || []).length, 2, "one rule for a computer and one for a phone, both figures under each");
});

test("rules with no trade yet say so in words, by the day they began", () => {
  // three trades were bought earlier on 24 Dec: under the older rules
  assert.equal(REC.recordEmpty("hc4-4"),
    `<div class="jr-rec-empty">The bot has not bought anything yet under <b>the 24 Dec rules</b>. Anything it bought earlier that day counts under the older ones. The results appear here once there are some.</div>`);
  assert.equal(REC.recordEmpty("hc9-1"),
    `<div class="jr-rec-empty">The bot has not bought anything yet under <b>the hc9-1 rules</b>. The results appear here once there are some.</div>`, "rules this page does not know have no date to give");
  assert.ok(!/<img/.test(REC.recordEmpty("<img src=x>")), "the code is escaped");
  assert.ok(!/<button|<a |onclick|data-cyc/.test(REC.recordEmpty("hc4-4")), "words only: the switch is the control");
});

test("the page has the note's host under the tiles, and the curve's title says what it draws", () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  const iTiles = html.indexOf('<section class="stats" id="bot-stats"></section>');
  const iNote = html.indexOf('<div class="jr-rec-note" id="bot-rec"></div>');
  const iCurve = html.indexOf('id="bot-equity"');
  assert.ok(iTiles >= 0 && iNote > iTiles && iCurve > iNote, "the record note must sit between the tiles and the curve");
  // the title of one set's running total names the rules and whose trades it draws
  assert.ok(/<div class="jr-section-title jr-one-set">Running total <span class="muted" id="bot-equity-of"><\/span><\/div>\s*<div id="bot-equity" class="jr-equity-chart jr-one-set"><\/div>/.test(html));
  assert.ok(SRC.includes("`${rulesName(cycleView)}, closed by the bot, in dollars${detail ? \" and in R\" : \"\"}`"), "the title no longer says it draws the bot's own trades");
  // an empty line names the set it would draw, and an empty closed list its rules
  assert.ok(SRC.includes("`<div class=\"jr-empty\">The bot has not closed a trade${label ? ` under ${esc(label)}` : \"\"} yet. The line starts with the first one.</div>`"));
  assert.ok(SRC.includes("`<div class=\"jr-empty\">No closed trades yet${cycleView === \"all\" ? \"\" : ` under ${esc(rulesName(cycleView))}`}.</div>`"));
});

// ── the rules-by-exit shape (2026-08-20) ─────────────────────────────────────
// deciderSplit says WHO closed; exitMechSplit says HOW the rules side closed.
// Display-only: same rows, broken down by exit_reason so the rules' one
// aggregate R stops hiding whether the loss lives in stops or time-stops.
suite("rules by exit mechanism");

test("mechanisms come back in MECHANICAL_EXITS order with W-L and R each", () => {
  const s = exitMechSplit([cl("time", -0.5), cl("stop", -1), cl("stop", 2), cl("trail", 1.2)]);
  assert.equal(s.map((b) => b.reason).join(","), "stop,time,trail", "canonical order, zeros omitted");
  const stop = s[0];
  assert.equal(stop.n, 2); assert.equal(stop.wins, 1); assert.equal(stop.losses, 1);
  assert.ok(Math.abs(stop.r - 1) < 1e-9);
});

test("manual and ABSENT-reason closes never enter the shape — it is the RULES' shape", () => {
  const s = exitMechSplit([cl("manual", 5), { status: "closed", realized_r: 3 }, cl("stop", -1)]);
  assert.equal(s.map((b) => b.reason).join(","), "stop");
  assert.equal(s[0].r, -1, "the manual +5R and undated +3R must not leak in");
});

test("open rows and missing realized_r follow the decider's own rules", () => {
  const s = exitMechSplit([{ status: "open", exit_reason: "stop", realized_r: 9 },
                           cl("stop", undefined), cl("stop", -2)]);
  assert.equal(s[0].n, 2, "the open row is not counted");
  assert.equal(s[0].r, -2, "a missing realized_r contributes 0, never NaN");
  assert.equal(s[0].losses, 1, "an unpriced close is neither a win nor a loss");
});

test("one mechanism is not a shape — the line stays silent below two", () => {
  assert.equal(exitMechHTML([cl("stop", -1), cl("stop", -2)]), "",
    "a single mechanism repeats the aggregate; say nothing");
  assert.equal(exitMechHTML([cl("manual", 1)]), "");
  assert.equal(exitMechHTML([]), "");
});

test("with two or more mechanisms every bucket is printed with its count, W-L and R", () => {
  const h = exitMechHTML([cl("stop", -1), cl("stop", -3), cl("time", 0.5), cl("target", 2)]);
  assert.ok(h.includes("jr-mech"), h);
  assert.ok(h.includes("stop hit <b>2</b> (0 won, 2 lost)") && h.includes("-4.00R"), `stop bucket: ${h}`);
  assert.ok(h.includes("time limit <b>1</b> (1 won, 0 lost)") && h.includes("+0.50R"), `time bucket: ${h}`);
  assert.ok(h.includes("all targets hit <b>1</b>") && h.includes("+2.00R"), `target bucket: ${h}`);
  assert.ok(h.includes(">why the bot closed:</span>"), h);
});

// ── batch-100 WS-C/WS-D: excursions, timeframe line, tide line ──────────────
suite("excursion honesty + timeframe split + tide line");

test("wrong-from-entry fires ONLY on a stop whose MFE never cleared the noise floor", () => {
  assert.equal(wrongFromEntry({ exit_reason: "stop", mfe_r: 0.0 }), true);
  assert.equal(wrongFromEntry({ exit_reason: "stop", mfe_r: 0.009 }), true);
  assert.equal(wrongFromEntry({ exit_reason: "stop", mfe_r: 0.3 }), false, "gave-back is a different lesson");
  assert.equal(wrongFromEntry({ exit_reason: "time", mfe_r: 0.0 }), false, "only full stops carry the dagger");
  assert.equal(wrongFromEntry({ exit_reason: "stop" }), false, "no MFE recorded -> no claim made");
});

test("the excursion tooltip carries the best and the worst, and vanishes without data", () => {
  const tip = excursionTip({ mfe_r: 0.683, mae_r: -0.21 });
  assert.equal(tip, ' title="best +0.68R · worst -0.21R" data-note="best +0.68R · worst -0.21R"');
  assert.equal(excursionTip({}), "");
});

test("every mechanism chip has a static definition and none names a live number", () => {
  for (const r of [...MECHANICAL_EXITS, "manual"]) {
    const tip = reasonTip(r);
    assert.ok(tip.length > 10, `${r} needs a definition`);
    assert.ok(!/\d+\.\d+R|[+-]\d+R/.test(tip), `${r} tip must not embed a live figure that can stale: ${tip}`);
    // ... and a word of its own on the row: none of the book's own codes is printed
    assert.ok(reasonWord(r) !== r && !/\btp|trail|manual/i.test(reasonWord(r) + tip), `${r}: "${reasonWord(r)}"`);
  }
  assert.equal(reasonWord(undefined), "by hand", "no reason on file is a human act, as deciderSplit counts it");
  assert.equal(reasonWord(" Stop "), "stop hit");
  assert.equal(reasonWord("d14"), "d14", "a reason the table does not know is printed as it stands, never dropped");
});

test("the time limit a closed trade's tooltip names is the bot's own", () => {
  const cfg = fs.readFileSync(path.resolve(__dirname, "../scanner/config.py"), "utf8");
  const days = /^VIVEK_BOT_MAX_HOLD_DAYS\s*=\s*(\d+)/m.exec(cfg)[1];
  assert.ok(reasonTip("time").includes(`in ${days} days`), reasonTip("time"));
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(html.replace(/\s+/g, " ").includes(`A trade that has not reached its first target after ${days} days is sold on the next trading day.`), "the word list names another limit");
});

test("tfSplit conserves R — the timeframe buckets sum to the book's own total", () => {
  // Numeric parity (batch-100 item 77) against the REAL e2e fixture book.
  const book = JSON.parse(fs.readFileSync(
    path.resolve(__dirname, "e2e/fixtures/data/vivek_bot_book.json"), "utf8"));
  const by = tfSplit(book.closed);
  const sumTf = Object.values(by).reduce((n, b) => n + b.r, 0);
  const direct = book.closed.reduce((n, t) => n + (typeof t.realized_r === "number" ? t.realized_r : 0), 0);
  assert.ok(Math.abs(sumTf - direct) < 1e-9, `tf buckets ${sumTf} != book total ${direct}`);
  const nTf = Object.values(by).reduce((n, b) => n + b.n, 0);
  assert.equal(nTf, book.closed.length, "every closed row lands in exactly one bucket");
});

test("the timeframe line is silent below two timeframes and speaks above", () => {
  assert.equal(tfLineHTML([cl("stop", -1)]), "", "one unknown-tf bucket is not a split");
  const rows = [
    { status: "closed", timeframe: "1D", realized_r: -1, exit_reason: "stop" },
    { status: "closed", timeframe: "1W", realized_r: 0.5, exit_reason: "time" },
  ];
  const h = tfLineHTML(rows);
  assert.ok(h.includes(">by chart:</span>"), h);
  assert.ok(h.includes("Weekly") && h.includes("Daily") && !/1W|1D/.test(h));
  assert.ok(h.indexOf("Weekly") < h.indexOf("Daily"), "canonical weekly / 3-day / daily order");
  assert.ok(h.includes("-1.00R") && h.includes("+0.50R"));
});

test("the timeframe line counts the rules' closes only, and says so", () => {
  // Under All on 22 Dec 2026 it read 1D +2.18R over 28: the owner's 12 hand
  // closes made +9.19R of that, and the rules' own 16 had lost 7.00R.
  const t = (timeframe, exit_reason, realized_r) => ({ status: "closed", timeframe, exit_reason, realized_r });
  const h = tfLineHTML([t("1D", "stop", -1), t("1D", "time", -0.5), t("1D", "manual", 3), t("1D", undefined, 2),
    t("1W", "trail", 0.4), t("1W", "Manual", 5), null]);
  assert.ok(/Weekly <b>1<\/b> \(1 won, 0 lost\) · <b>\+0\.40R<\/b>/.test(h), h);
  assert.ok(/Daily <b>2<\/b> \(0 won, 2 lost\) · <b>-1\.50R<\/b>/.test(h), h);
  assert.ok(/title="The trades the bot closed, by the chart that gave the signal to buy\. Trades closed by hand are not in it\."/.test(h), h);
  // one timeframe left once the hand closes are out: not a split
  assert.equal(tfLineHTML([t("1D", "stop", -1), t("1W", "manual", 1)]), "");
  // tfSplit itself still counts every close (the parity test above)
  assert.equal(tfSplit([t("1D", "stop", -1), t("1D", "manual", 1)])["1D"].n, 2);
});

test("the mech line now carries the median hold in days", () => {
  const rows = [
    { status: "closed", exit_reason: "stop", realized_r: -1, hold_days: 9 },
    { status: "closed", exit_reason: "stop", realized_r: -1.2, hold_days: 22 },
    { status: "closed", exit_reason: "time", realized_r: 0.2, hold_days: 29 },
  ];
  const h = dctx.exitMechHTML(rows);
  assert.ok(h.includes("about 22 days") || h.includes("about 9 days"), `stop bucket median hold missing: ${h}`);
  assert.ok(h.includes("about 29 days"), `time bucket hold missing: ${h}`);
});

const TIDE_FIXTURE = {
  n_long: 30, n_short_untouched: 0, n_skipped_unpriced: 2, base_unreal_r: 8.65,
  method: "uniform beta-1 shock",
  shocks: [
    { shock_pct: 3.0, stopped: 0, unreal_r: 3.7, given_back_r: 5.0 },
    { shock_pct: 5.0, stopped: 2, unreal_r: -0.9, given_back_r: 9.5 },
    { shock_pct: 8.0, stopped: 3, unreal_r: -7.2, given_back_r: 15.8 },
  ],
};

test("if every price fell: every fall in the file, what the open trades would stand at, how many would be sold, and the ones with no price", () => {
  const h = tideHTML(TIDE_FIXTURE);
  const rows = (h.match(/<tr><td>.*?<\/tr>/g) || []).map((r) => (r.match(/<td.*?<\/td>/g) || []).map((c) => c.replace(/<[^>]+>/g, "")));
  assert.deepEqual(rows, [["3%", "+3.7R", "0"], ["5%", "-0.9R", "2"], ["8%", "-7.2R", "3"]]);
  assert.ok(/<td class="num r-neg">-0\.9R<\/td>/.test(h) && /<td class="num r-pos">\+3\.7R<\/td>/.test(h));
  assert.ok(h.includes("They stood at +8.7R over 30 trades"), h);
  assert.ok(h.includes("2 trades have no price and are left out."), "left-out trades are named, never hidden: " + h);
  assert.ok(tideHTML({ ...TIDE_FIXTURE, n_skipped_unpriced: 1 }).includes("1 trade has no price and is left out."));
  assert.ok(!/tide|unrealized|longs|shock|beta/i.test(h), h);
});

test("the falling-price table says when it was worked out: the counts around it are live", () => {
  // The daily file of 22 Dec 2026 was written at 03:24Z (2:24 pm Melbourne)
  // and read, undated, beside marks nine hours newer.
  const h = tideHTML(Object.assign({ generated_at: "2026-12-22T03:24:29+00:00", book_updated_at: "2026-12-22T03:15:42+00:00" },
    TIDE_FIXTURE));
  assert.ok(h.includes(" when this was worked out (22 Dec, 2:24 pm)."), h);
  // no stamp, or one that does not parse: nothing, never "Invalid Date" or a dash
  for (const bad of [undefined, null, "", "soon"]) {
    const g = tideHTML(Object.assign({ generated_at: bad }, TIDE_FIXTURE));
    assert.ok(!/worked out|Invalid|NaN|undefined|—/.test(g), `${bad}: ${g}`);
  }
});

test("the falling-price table is INERT and hides without the file", () => {
  assert.ok(!/<button|<a |href=/.test(tideHTML(TIDE_FIXTURE)), "no control, no link - reporting, not advice");
  assert.equal(tideHTML(null), "");
  assert.equal(tideHTML({ shocks: [], n_long: 0 }), "");
  // its box is in the page's markup, hidden, inside the fold of extra numbers
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const at = html.indexOf('<div class="jr-fall" id="bot-fall" hidden></div>');
  assert.ok(at > html.indexOf('id="jr-perf-fold"') && at < html.indexOf("</details>", html.indexOf('id="jr-edge-card"')), "the box left the fold");
  assert.ok(/host\.innerHTML = tideHTML\(TIDE\); host\.hidden = !host\.innerHTML;/.test(SRC));
});

test("the mixed-book decider line carries the shape BESIDE the split, not instead of it", () => {
  const h = deciderHTML([cl("stop", -1), cl("time", 1), cl("manual", 0.5)]);
  assert.ok(h.includes("jr-decider"), "the who-closed split stays intact");
  assert.ok(h.includes("jr-mech"), "the by-exit shape renders alongside it");
  assert.ok(h.indexOf("jr-decider") < h.indexOf("jr-mech"), "who first, how second");
});

// ── legacy-sizing marker (2026-08-20) ────────────────────────────────────────
// The 2026-07-28 resize left CLOSED rows at their real historical size (~$256
// avg notional) while everything current is fixed-notional at the published
// size — the marker is the only on-page admission that those dollars are a
// different scale. R is comparable; dollars are not. The 2026-09-27 resize
// ($5,000 -> $2,500, owner) did the same to the fixed-notional $5,000 closes,
// which the sizing_mode test cannot see — hence the off-scale half below.
suite("legacy sizing marker");

const lctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console });
vm.runInContext(
  "const esc = (s) => String(s);\n"
  // The PUBLISHED size (as loadBotRules leaves it once bot_rules.json lands).
  + "let POSITION_NOTIONAL = 2500, NOTIONAL_LIVE = true, FX_AUDUSD = 0.66;\n"
  + slice("const money0 = (v) =>", ";\n") + "\n"
  + slice("const isAudRow = (t) =>", ";\n") + "\n"
  + slice("const fxOf = (t) =>", ";\n") + "\n"
  + slice("const offNotional = (t) =>", ";\n") + "\n"
  + slice("const legacySized = (t, side)", ";\n") + "\n"
  + slice("const LEGACY_TIP =", ";\n") + "\n"
  + slice("const faceMoney0 = (t, v) =>", ";\n") + "\n"
  + slice("const offScaleTip = (t) =>", ";\n") + "\n"
  + slice("const legacyCell = (t, side)", ";\n") + "\n"
  + "this.setLive = (v) => { NOTIONAL_LIVE = v; };\n"
  + "this.fxOf = fxOf;\n"
  + "this.legacySized = legacySized; this.legacyCell = legacyCell; this.LEGACY_TIP = LEGACY_TIP;\n",
  lctx);

test("risk_pct and ABSENT sizing_mode both mark a BOT row; fixed_notional AT the published size never does", () => {
  assert.equal(lctx.legacySized({ sizing_mode: "risk_pct" }, "bot"), true);
  assert.equal(lctx.legacySized({}, "bot"), true,
    "absent = written before the field existed = the same pre-resize cohort");
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 2500 }, "bot"), false);
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional" }, "bot"), false,
    "no notional on the row = no evidence it is off-scale");
});

test("a fixed_notional row held at a DIFFERENT notional is marked (owner, 2026-09-27)", () => {
  // The 92 closed $5,000 rows beside a restated $2,500 open book: same mode
  // stamp, half the scale. Unmarked, their dollars read as like-for-like.
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 5000 }, "bot"), true);
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 1250 }, "bot"), true,
    "smaller-than-published is off-scale too");
  // 1% band = $25 at $2,500 — a rounding cent must never light the marker.
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 2525 }, "bot"), false, "at the band edge");
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 2526 }, "bot"), true, "just past it");
  assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 5000 }, "me"), false,
    "still bot rows only");
});

test("the off-scale tip names BOTH figures and is not the older, smaller trades' wording", () => {
  const m = lctx.legacyCell({ sizing_mode: "fixed_notional", notional: 5000 }, "bot");
  assert.ok(m.cls.includes("jr-oldsize"), "same quiet class as the pre-resize cohort");
  assert.ok(m.tip.includes("$5,000") && m.tip.includes("$2,500"), m.tip);
  assert.ok(/compare its R with theirs, not its dollars/.test(m.tip), "the tip must say what IS comparable: " + m.tip);
  assert.ok(!m.tip.includes("28 Jul 2026"), "a $5,000 row was not sized under the risk-% rules");
  // ...while a risk-% row keeps the old explanation, which must not claim the
  // current rows are $5,000 any more.
  const old = lctx.legacyCell({ sizing_mode: "risk_pct" }, "bot");
  assert.ok(old.tip.includes("from before every trade was the same size (28 Jul 2026)"), old.tip);
  assert.ok(!/\$5,000/.test(lctx.LEGACY_TIP), "LEGACY_TIP still states $5,000 as the current size");
});

test("an ASX row's off-scale tip labels BOTH figures A$ - they are face value, not the US$ cell beside it", () => {
  // Review FE-2 (2026-09-28). The $ cell next to the tip is US$-converted
  // (dollarsOf / unreal_usd x fxOf) and the page header says "$ figures in
  // US$", but the bot books an ASX row's notional at FACE VALUE in A$ (#61).
  // A bare "$5,000" there read as US$5,000 - an A$ holding overstated by the
  // FX rate, beside a cell that had already been converted.
  for (const row of [{ market: "asx" }, { asset_type: "asx" }]) {
    const m = lctx.legacyCell({ ...row, sizing_mode: "fixed_notional", notional: 5000 }, "bot");
    assert.ok(m.cls.includes("jr-oldsize"), JSON.stringify(row));
    assert.ok(m.tip.includes("This trade was A$5,000."), m.tip);
    assert.ok(m.tip.includes("Trades are now A$2,500 each,"), `the PUBLISHED size is A$ on an ASX row too: ${m.tip}`);
    assert.ok(!/[^A]\$\d/.test(m.tip), `a bare $ figure survived on an ASX row: ${m.tip}`);
  }
});

test("a NASDAQ (or crypto) row's off-scale tip keeps a bare $ - its figures ARE US$", () => {
  for (const market of ["nasdaq", "crypto"]) {
    const m = lctx.legacyCell({ market, sizing_mode: "fixed_notional", notional: 5000 }, "bot");
    assert.ok(m.tip.includes("This trade was $5,000."), m.tip);
    assert.ok(m.tip.includes("Trades are now $2,500 each,"), m.tip);
    assert.ok(!m.tip.includes("A$"), `a ${market} row is not A$: ${m.tip}`);
  }
});

test("the tip says A$ exactly when the $ cell is FX-converted - one predicate, two readers", () => {
  // The label is only honest if it agrees with fxOf, row for row, including
  // the manual-row asset_type field and a bot market that wins over it.
  const rows = [
    { market: "asx" }, { asset_type: "asx" }, { market: "nasdaq" }, { market: "crypto" },
    { market: "nasdaq", asset_type: "asx" }, { market: "", asset_type: "asx" }, {},
  ];
  for (const row of rows) {
    const tip = lctx.legacyCell({ ...row, sizing_mode: "fixed_notional", notional: 5000 }, "bot").tip;
    assert.equal(tip.includes("A$"), lctx.fxOf(row) !== 1,
      `tip and fxOf disagree about ${JSON.stringify(row)}: ${tip}`);
  }
  assert.ok(/const fxOf = \(t\) => \(isAudRow\(t\)/.test(SRC)
    && /const faceMoney0 = \(t, v\) => \(isAudRow\(t\)/.test(SRC),
    "fxOf and faceMoney0 must both read isAudRow, or the two can drift apart");
});

test("the off-scale half is OFF until the notional is PUBLISHED (the e2e fixture publishes none)", () => {
  // The fixture book's fixed_notional rows carry $36-$872; driven by the
  // hand-typed fallback, every one of them would be underlined and the
  // journal screenshots would move.
  lctx.setLive(false);
  try {
    assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 36.66 }, "bot"), false);
    assert.equal(lctx.legacySized({ sizing_mode: "fixed_notional", notional: 5000 }, "bot"), false);
    assert.equal(lctx.legacySized({ sizing_mode: "risk_pct" }, "bot"), true,
      "the pre-2026-07-28 cohort is marked unconditionally");
  } finally { lctx.setLive(true); }
});

test("manual ('me') rows are hand-sized and NEVER marked", () => {
  assert.equal(lctx.legacySized({ sizing_mode: "risk_pct" }, "me"), false);
  assert.equal(lctx.legacySized({}, "me"), false);
});

test("the marked cell carries the class and the why, an unmarked cell carries neither", () => {
  const m = lctx.legacyCell({ sizing_mode: "risk_pct" }, "bot");
  assert.ok(m.cls.includes("jr-oldsize"));
  assert.ok(m.tip.includes("Compare its R with other trades, not its dollars."), "the tip must say what IS comparable: " + m.tip);
  const clean = lctx.legacyCell({ sizing_mode: "fixed_notional" }, "bot");
  assert.equal(clean.cls, ""); assert.equal(clean.tip, "");
});

test("both dollar cells consult it and the CSS class exists", () => {
  // closed table + live open cells — a marker rendered in one table and not
  // the other would read as two different claims about the same row.
  const cells = (SRC.match(/legacyCell\(t, side\)/g) || []).length;
  assert.ok(cells >= 3, `expected the closed $ cell and both open $ branches to consult it, saw ${cells}`);
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  assert.ok(/\.jr-oldsize\s*\{/.test(css), ".jr-oldsize has no CSS rule");
});

test("the marker is quiet by construction - no pulse, no colour override in its rule", () => {
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  const rule = css.match(/\.jr-oldsize\s*\{[^}]*\}/)[0];
  assert.ok(!/animation|color\s*:/.test(rule),
    "a legibility fix, not a warning - match the .jr-stale restraint");
});

test("journal.css gives BOTH previously-unstyled reasons a rule", () => {
  // Before this, .jr-reason-manual and .jr-reason-time did not exist, so the
  // bot's time-stop and the owner's click rendered as the same grey chip.
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  assert.ok(/\.jr-reason-time\s*\{/.test(css), ".jr-reason-time has no rule");
  assert.ok(/\.jr-reason-manual\s*\{/.test(css), ".jr-reason-manual has no rule");
  for (const c of ["target", "trail", "stop"]) {
    assert.ok(new RegExp(`\\.jr-reason-${c}\\s*\\{`).test(css), `.jr-reason-${c} was dropped`);
  }
});


// ── w3-1 progress line (2026-08-15) ─────────────────────────────────────────
// The one number that decides everything — the pre-registered cycle's progress
// to its 30-close readout — lived only in raw book JSON. One quiet line now
// renders above the bot stats. These pins hold its honesty properties.
suite("w3-1 progress line");

// Session B (2026-08-19): the line became a strip that names WHO took each
// gated exit, so it now pulls in the shared exit-classifier, the tag/target
// constants and the row builder. All four are sliced from the shipped file —
// re-typing the classifier here is exactly the drift this suite exists to
// catch, since a mirrored copy would agree with a broken original.
const w3ctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, VivekUtil: globalThis.VivekUtil });
vm.runInContext(
  WORDS + slice("const MECHANICAL_EXITS =", "];")
  + "\n" + slice("const rfmt = (r) =>", ";\n") + "\n" + slice("const W3_TAG =", ";")
  + "\n" + slice("const W3_TARGET =", ";")
  + "\n" + slice("const W3_BAND =", ";")
  + "\n" + slice("const esc =", "[c]));")
  + "\n" + slice("function w3Readout(d) {", "\n  }")
  + "\n" + slice("const w3Verdict = (x) => {", "\n  };")
  + "\n" + slice("function w3Rows(d) {", "\n  }")
  + "\n" + slice("function w3Line(d) {", "\n  }")
  + "\nthis.w3Line = w3Line; this.w3Rows = w3Rows; this.w3Readout = w3Readout;", w3ctx);
const { w3Line, w3Rows, w3Readout } = w3ctx;
const w3row = (cycle) => (cycle ? { cycle } : {});
const w3close = (o) => Object.assign(
  { cycle: "w3-1", symbol: "SGP", market: "asx", exit_reason: "manual",
    realized_r: -0.077, hold_days: 15, exit_date: "2026-08-18" }, o || {});

// What the block says: its heading, its verdict and what was read.
const w3say = (h) => ({ head: /<h4 class="jr-check-h">(.*?)<\/h4>/.exec(h)[1].replace(/<[^>]+>/g, ""),
  word: /<b class="pr-v [^"]*">(.*?)<\/b>/.exec(h)[1], read: /<span class="pr-read">(.*?)<\/span>/.exec(h)[1] });

test("counts its open and closed trades, and says how many it is judged on", () => {
  const t = w3say(w3Line({ open: [w3row("w3-1"), w3row("w3-1"), w3row()], closed: [w3row("w3-1"), w3row()] }));
  assert.equal(t.head, "The 2 Aug rules 2 open, 0 closed by the bot and 1 by hand");
  assert.deepEqual([t.word, t.read], ["Too early", "1 of the 30 closed trades it is judged on."]);
});

test("SILENT when nothing carries the stamp — fixtures, pre-cycle books, the manual side", () => {
  assert.equal(w3Line({ open: [w3row()], closed: [w3row()] }), "");
  assert.equal(w3Line({ open: [], closed: [] }), "");
});

test("a different cycle tag is not counted as w3-1", () => {
  // The audit-tag design (config: VIVEK_BOT_CYCLE_TAG) allows future cycles;
  // a w4 row leaking into the w3 line would blur exactly the cohorts the
  // stamp exists to keep apart.
  assert.equal(w3Line({ open: [w3row("w4-1")], closed: [] }), "");
});

test("renderSide draws it at the end of the card, over the whole book, and a re-render does not duplicate it", () => {
  // d0 = the whole book (the switch narrows the tiles, never these). One
  // assignment of the fold's whole body: a refresh cannot stack another copy.
  assert.ok(/body\.innerHTML = cycleLine\(d0\) \+ checkpointLine\(d0\) \+ w3Line\(d0\);/.test(SRC),
    "renderSide no longer draws the rules in force by kind of trade, the pass marks and the 2 Aug rules' own test");
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(html.indexOf('id="bot-checks-body"') > html.indexOf('id="bot-closed"'), "the tests lead the card again: they were the first thing every test reader gave up on");
});

// ---------------------------------------------------------------------------
test("the dead n/30 review line is gone; the decision pack's checkpoints replaced it", () => {
  // Lane A (2026-08-16) taught that line to name the rules/you split. Its
  // host, #review-checkpoint, then left journal.html, so for weeks it wrote
  // into nothing. Owner item 6 (2026-11-02) replaced it with the decision
  // pack's own register (checkpointLine; test/journal_checkpoints.test.js
  // pins its arithmetic to scripts/decision_pack.py). The split it carried
  // still prints above the closed table (deciderHTML) and as two lines in the
  // cumulative-R chart.
  const src = fs.readFileSync(path.join(__dirname, "..", "public", "js", "journal.js"), "utf8");
  const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  assert.ok(!/review-checkpoint/.test(code), "the hostless #review-checkpoint writer is back");
  assert.ok(/checkpointLine\(d0\)/.test(code), "renderSide no longer draws the checkpoints");
  assert.ok(/deciderHTML\(d\.closed\)/.test(code), "the rules/you split left the closed table");
});


// ── UI PASS 2026-08-18: condense the journal without losing a number ───────
suite("UI pass — condensation");

test("prices are formatted by MAGNITUDE, not at six decimals", () => {
  // Measured on the live open table before this: ENTRY 34.279999 / 182.589996,
  // STOP 21.934136 / 108.716691. Six decimals on a stop reads as machine
  // output. Display only — nothing stored, no R, no sizing.
  const px = new Function("return " + slice("const px   = (v) =>", "};").replace(/^const px\s*=\s*/, "") + ";")();
  assert.strictEqual(px(34.279999), "34.28", "a $34 stock quotes in cents");
  assert.strictEqual(px(182.589996), "182.59");
  assert.strictEqual(px(21.934136), "21.93", "a stop is a price, not a float dump");
  assert.strictEqual(px(1.455), "1.455", "a $1.45 ASX name keeps tenths of a cent");
  assert.strictEqual(px(0.029), "0.029", "sub-dollar names keep their resolution");
  // Audit F2 (2026-12-02): under $1, four significant figures. The old fixed
  // six decimals cut 0.00001234 to 0.000012 and anything under 5e-7 to "0".
  assert.strictEqual(px(0.00001234), "0.00001234", "a micro-cap keeps four significant figures");
  assert.strictEqual(px(0.0000091), "0.0000091");
  assert.strictEqual(px(4e-7), "0.0000004", "never rounds a live crypto mark to 0");
  assert.strictEqual(px(0.1234567), "0.1235");
  assert.strictEqual(px(0), "0");
  assert.ok(!/e/i.test(px(1.5e-11)), "no exponent: " + px(1.5e-11));
  assert.strictEqual(px(null), "—");
  assert.strictEqual(px(NaN), "—");
});

test("the closed table previews 10 and keeps every row in the DOM", () => {
  // 1,884px for 45 rows was 36% of the page and grows with every close. Rows
  // past the preview are HIDDEN, never sliced: data-card="side:idx" indexes
  // into cardReg[side], so dropping rows would silently point every share-card
  // button at the wrong trade.
  const src = SRC;
  assert.ok(/const CLOSED_PREVIEW = 10;/.test(src), "the preview size is gone");
  assert.ok(/i >= CLOSED_PREVIEW \? ' class="jr-row-more"' : ""/.test(src),
    "rows past the preview must be marked, not removed");
  assert.ok(/sorted\.map\(\(t, i\)/.test(src), "indices must still come from the FULL sorted list");
  assert.ok(!/sorted\.slice\(0, CLOSED_PREVIEW\)/.test(src),
    "slicing the array would desync every share-card button");
  assert.ok(/jr-closed-wrap/.test(src) && /data-more/.test(src), "the reveal control is gone");
  assert.ok(src.includes('moreButton(sorted.length, CLOSED_PREVIEW, "closed")') && src.includes("Show all ${n} ${what} trades "),
    "the button must say how many are behind it");
});

test("the reveal toggles in place and never re-renders the table", () => {
  // The tap moves a class and draws nothing. (The 3-minute repaint does draw the
  // list again: that it comes back open is tested on the shipped renderSide in
  // test/journal_checkpoints.test.js.)
  const code = SRC.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  assert.ok(/const wrap = btn\.closest\("\.jr-closed-wrap, \.jr-open-wrap"\);\s*wrap\.classList\.toggle\("is-open", open\);/.test(code), "must toggle, not re-render");
  assert.ok(/btn\.setAttribute\("aria-expanded"/.test(code), "state must reach assistive tech");
});

// ── the plain lists, and the switch that adds the rest (owner, 25 Dec 2026) ──
// "I need this to be ... easier for a random to look at an comprehend". Eleven
// columns and five tags a row said nothing to a newcomer, so both lists open on
// five columns anybody can read; one press adds the others, and is remembered.
const PLAIN = (over) => {
  const els = [], stored = Object.assign({}, (over || {}).stored), calls = [];
  const btn = (top, adds) => ({ textContent: "", dataset: { detail: adds }, top, getBoundingClientRect() { return { top: this.top }; } });
  const body = {}, buttons = [btn(400, "Show stop, target, days left"), btn(900, "Show R, grade, times")], lines = [{ dataset: { rLine: "detail" }, hidden: true }, { dataset: { rLine: "plain" }, hidden: false }];
  const page = new Function("env", "with (env) {\n" + slice("const DETAIL_KEY =", "let openAll = false;") + "\n"
    + slice("const OPEN_SORT_KEYS =", ";\n") + "\n" + slice("const OPEN_SORT_FIRST =", ";\n") + "\n" + slice("const OPEN_SORT_LABELS =", ";\n") + "\n"
    + slice("let openSort = {", "the default order */ }") + "\n" + slice("const esc = (s) =>", ";\n") + "\n"
    + slice("function openSortControl() {", "\n  }") + "\n" + slice("function sortTh(key, label) {", "\n  }") + "\n"
    + slice("const moreButton = ", "</button>`);") + "\n" + slice("const dayOnly = ", ";\n") + "\n"
    + slice("function plainOpen(list, side) {", "\n  }") + "\n" + slice("function plainClosed(sorted, side) {", "\n  }") + "\n"
    + slice("function foldList(btn, open) {", "\n  }") + "\n" + slice("function paintDetail() {", "\n  }") + "\n" + slice("function toggleDetail(btn) {", "\n  }") + "\n"
    + slice("function stayPut(btn, change) {", "\n  }") + "\n"
    + "return { plainOpen, plainClosed, openSortControl, foldList, paintDetail, toggleDetail, detail: () => detail, all: () => openAll, sort: (k, d) => { openSort = { key: k, dir: d }; } };\n}")(Object.assign({
    localStorage: { getItem: (k) => (k in stored ? stored[k] : null), setItem: (k, v) => { stored[k] = v; }, removeItem: (k) => { delete stored[k]; } },
    sessionStorage: { getItem: () => null }, OPEN_SORT_TIPS: { opened: "t", usd: "t", r: "t", stop: "t", target: "t", time: "t" }, CLOSED_PREVIEW: 10,
    sortedOpen: (l) => l, liveCellParts: () => ({ now: "<td>NOW</td>", ur: "<td>R!</td>", ud: "<td>UD</td>" }), symCell: (t, plain) => `<td>${plain ? "plain" : "FULL"} ${t.symbol}</td>`,
    stamp: () => "24 Dec, 4:14 pm", openedMs: () => 0, px: String, dollarsOf: (t) => t.usd, legacyCell: () => ({ cls: "", tip: "" }), closeStamp: () => "25 Dec, 2:43 am",
    holdText: (t) => t.held, reasonTip: () => "tip", reasonWord: () => "time limit", zeroCls: () => "", pcls: () => "", d2: (v) => "$" + v,
    document: { body: { classList: { toggle: (c, on) => { body[c] = on; } } }, querySelectorAll: (s) => (s === "[data-detail]" ? buttons : lines) }, window: { scrollBy: (x, y) => calls.push(`scroll ${y}`) },
    renderAll: () => { calls.push("paint the page"); buttons[1].top = 2400; } }, over));
  return { page, stored, calls, buttons, lines, body };
};
const NAMED = (n, more) => Array.from({ length: n }, (_, i) => Object.assign({ id: "t" + i, symbol: "S" + i, entry: 1.5, usd: 5, held: "29d" }, more));

test("the plain lists: five columns anybody can read, ten rows on show and every other one behind the button", () => {
  const { page } = PLAIN();
  const heads = (h) => [...h.matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map((m) => m[1]);
  const open = page.plainOpen(NAMED(55), "bot"), closed = page.plainClosed(NAMED(250), "bot");
  assert.deepEqual(heads(open), ["Company", "Bought", "Paid", "Price now", "Up or down"]);
  assert.deepEqual(heads(closed), ["Company", "Closed", "Held", "Why it closed", "Result"]);
  for (const [h, n, what] of [[open, 55, "open"], [closed, 250, "closed"]]) {
    const rows = h.match(/<tr[ >].*?<\/tr>/g).filter((r) => /<td/.test(r));
    assert.equal(rows.length, n, `${what}: a row is out of the page (the counts and the chart's arrows read them)`);
    assert.ok(rows.every((r) => (r.match(/<td/g) || []).length === 5 && !/R!|FULL/.test(r)), `${what}: a row carries more than the plain columns`);
    assert.equal(rows.filter((r) => r.includes('class="jr-row-more"')).length, n - 10);
    assert.ok(h.includes(`aria-expanded="false">Show all ${n} ${what} trades <span class="jr-more-n">+${n - 10}</span></button>`), h.slice(-300));
  }
  // the day alone, and days in words
  assert.ok(open.includes('data-label="bought">24 Dec</td>') && closed.includes('data-label="closed">25 Dec</td>'));
  assert.ok(closed.includes('data-label="held">29 days</td>') && page.plainClosed(NAMED(1, { held: "1d" }), "bot").includes(">1 day</td>")
    && page.plainClosed(NAMED(1, { held: "—" }), "bot").includes(">—</td>"));
  // ten or fewer: no button; and the sorts offered are the two columns' own
  assert.ok(!/<button/.test(page.plainOpen(NAMED(10), "bot")) && !/<button/.test(page.plainClosed(NAMED(10), "bot")));
  assert.deepEqual([...page.openSortControl().matchAll(/data-osort="(\w+)"[^>]*>([^<]*)</g)].map((m) => [m[1], m[2]]), [["opened", "Newest ↓"], ["usd", "Up or down"]]);
});

test("a plain row says what the detailed row of the same trade says: what was paid, the price, the money, the part sold", () => {
  // Every one of these could be swapped for its neighbour with the suites green
  // (25 Dec 2026): what was paid for the stop, dollars for R.
  const cx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, Intl, console, VivekUtil: globalThis.VivekUtil });
  const one = (m) => slice(m, ";\n"), fn = (m) => slice(m, "\n  }");
  vm.runInContext("let detail = false, openAll = false, FX_AUDUSD = 0.5, MAX_HOLD_DAYS = 28; const OPEN_PREVIEW = 10, CLOSED_PREVIEW = 10, cardReg = {}, NOTIONAL_LIVE = false, POSITION_NOTIONAL = 2500;\n"
    + ["const esc = (s) =>", "const up  = (s) =>", "const rfmt = (r) =>", "const rcls = (r) =>", "const pcls = (v) =>", "const zeroCls = ", "const finiteOr = ", "const d2   = (v) =>", "const isAudRow = (t) =>", "const fxOf = (t) =>", "const dollarsOf = (t) =>", "const dayOnly = "].map(one).join("\n") + "\n"
    + WORDS + slice("const px   = (v) => {", "\n  };") + "\n" + slice("const MKT_LABEL = {", ";\n") + "\n" + slice("const LEGAL_END = ", "\n") + "\n" + slice("const nameOf = (t) =>", "\n") + "\n" + slice("const shortName = (t) => {", "\n  };") + "\n"
    + slice("const STOCK_TYPES = ", ";\n") + "\n" + slice("const NONCRYPTO = ", ";\n") + "\n" + ["function isCryptoTrade(t) {", "function marketOf(t) {", "function markOf(t) {", "function partSold(t) {", "function partChip(t) {", "function marketChip(t) {", "function liveCellParts(t, side) {", "function stamp(ms) {",
      "function openedMs(t) {", "function exitMs(t) {", "function closeStamp(t) {", "function holdText(t) {", "function plainOpen(list, side) {", "function plainClosed(sorted, side) {", "function closedRows(list, side) {"].map(fn).join("\n") + "\n"
    + slice("const ymd = (d) =>", ";\n") + "\n" + slice("const MARKET_TZ =", ";\n") + "\n" + slice("const REASON_TIP = {", "  };\n") + "\n" + slice("const reasonTip = (r)", ";\n") + "\n" + slice("const symCell = (t, plain) =>", "</td>`;") + "\n"
    + "const sortedOpen = (l) => l, sortTh = (k, l) => `<th>${l}</th>`, moreButton = () => '', staleNote = () => '', legacyCell = () => ({ cls: '', tip: '' }), dirChip = () => '', sectorTag = () => '', setupChip = () => '', reviewChip = () => '', flipChip = () => '', heldPlanQS = () => '',\n"
    + "  cycleView = 'all', gradeChip = String, gradeOf = () => 'A', excursionTip = () => '', rChip = (r) => rfmt(r), wfeMark = () => '';\n"
    + "this.L = { plainOpen, liveCellParts, plainClosed, closedRows, symCell, setDetail: (on) => { detail = on; } };", cx);
  const L = cx.L, cells = (h) => [...h.matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map((m) => m[1].replace(/<[^>]*>/g, "").trim());
  const open = { id: "o", symbol: "ADP", market: "nasdaq", name: "ADP Inc", direction: "long", entry: 100.5, stop: 88.25, risk: 10, last_mark: 134.7, unreal_r: 0.35, unreal_usd: 129.4, booked_pct: 0.25, opened_at: "2026-11-26T15:44:10+00:00" };
  const live = L.liveCellParts(open, "bot"), row = L.plainOpen([open], "bot");
  assert.deepEqual(cells(row).slice(1), ["27 Nov", "100.50", ...cells(live.now), ...cells(live.ud)]);
  assert.deepEqual(cells(row).slice(1), ["27 Nov", "100.50", "134.70", "+$129.40"], "bought, paid, price now, up or down");
  assert.ok(row.includes('>25% sold</span>') && L.symCell(open).includes('>25% sold</span>'), "a part-sold row does not say so in both views");
  // an ASX close: A$ at 0.50, so the money is not the R and not the A$
  const shut = { id: "c", symbol: "PPC", market: "asx", status: "closed", exit_reason: "time", realized_r: -0.41, risk_usd: 400, hold_days: 29, closed_at: "2026-12-24T15:43:00+00:00", opened_at: "2026-11-26T15:44:10+00:00" };
  const plain = cells(L.closedRows([shut], "bot")); L.setDetail(true);
  const full = cells(L.closedRows([shut], "bot"));
  assert.deepEqual(plain.slice(1), ["25 Dec", "29 days", "time limit", "-$82.00"]);
  assert.ok(full.includes("-$82.00") && full.includes("-0.41R") && full.some((x) => x.startsWith("25 Dec, 2:43 am")), full.join(" | "));
});

test("the whole open list, once asked for, is still there after the 3-minute repaint", () => {
  const { page } = PLAIN(), kinds = new Set(["jr-open-wrap"]);
  const wrap = { classList: { toggle: (c, on) => (on ? kinds.add(c) : kinds.delete(c)), contains: (c) => kinds.has(c) } };
  const b = { closest: () => wrap, dataset: { all: "Show all 55 open trades " }, firstChild: {}, setAttribute() {} };
  page.foldList(b, true);
  assert.ok(page.all() && page.plainOpen(NAMED(55), "bot").startsWith('<div class="jr-open-wrap is-open">'));
  assert.ok(page.plainOpen(NAMED(55), "bot").includes('aria-expanded="true">Show fewer <span'));
  page.foldList(b, false);
  assert.ok(page.plainOpen(NAMED(55), "bot").startsWith('<div class="jr-open-wrap">'));
  // and after a chart and back (keepPlace's own view)
  assert.ok(SRC.includes('open: openAll }) });') && SRC.includes("openAll = !!(back && back.open);"));
});

test("one switch for both lists and the results: off on a first visit, remembered, and the button pressed stays put", () => {
  const p = PLAIN();
  assert.equal(p.page.detail(), false, "a stranger's first visit is the plain page");
  p.page.toggleDetail(p.buttons[1]);
  assert.ok(p.page.detail());
  assert.deepEqual(p.stored, { "gbs:jr-detail": "1" });
  // the whole page is drawn again (both lists, the results, and what a book that
  // did not load has to go on saying), and it follows the button the open list
  // pushed down
  assert.deepEqual(p.calls, ["paint the page", "scroll 1500"]);
  assert.ok(slice("function renderAll() {", "\n  }").includes("paintLoadFailure();"), "after a failed load the switch would paint a false 'No open trades.'");
  assert.deepEqual([p.buttons.map((b) => b.textContent), p.body], [["Show less", "Show less"], { "jr-full": true }]);
  assert.deepEqual(p.lines.map((l) => l.hidden), [false, true], "what an R is moves to the first R on the page");
  assert.equal((p.page.openSortControl().match(/data-osort=/g) || []).length, 6, "every sort is back");
  // the next visit opens on it; a second press forgets it
  assert.ok(PLAIN({ stored: { "gbs:jr-detail": "1" } }).page.detail());
  p.page.toggleDetail(p.buttons[0]);
  assert.deepEqual([p.page.detail(), p.stored, p.lines.map((l) => l.hidden)], [false, {}, [true, false]]);
  // each button says what it adds to its own list: he looks for the stop every day,
  // and "More detail" did not say it was behind there
  assert.deepEqual([p.buttons.map((b) => b.textContent), p.body], [["Show stop, target, days left", "Show R, grade, times"], { "jr-full": false }]);
  // storage refused (a private window): it still works for this page
  const deny = () => { throw new Error("denied"); };
  const q = PLAIN({ localStorage: { getItem: deny, setItem: deny, removeItem: deny } });
  q.page.toggleDetail(q.buttons[0]);
  assert.ok(q.page.detail());
  // both headings carry it, from the first byte, and it keeps its room while the page loads
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.equal((html.match(/<div class="jr-section-title">(?:Open|Closed) trades .*<button type="button" class="jr-detail-btn" data-detail="([^"]+)" title="[^"]+">\1<\/button><\/div>/g) || []).length, 2);
  assert.ok(/\.jr-loading \.jr-detail-btn \{ visibility: hidden; \}/.test(JCSS));
  assert.ok(SRC.includes('if (det) { toggleDetail(det); return; }') && /openAll = !!\(back && back\.open\);\s*paintDetail\(\);/.test(SRC), "the page no longer says which view it is in before the book lands");
});

test("the realised figure is said ONCE — the header sparkline is retired", () => {
  // -$1,358 / -6.88R appeared three times: this header row, the TOTAL $ and
  // TOTAL R tiles, and the end labels of the full equity curve below.
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  assert.ok(!/id="jr-pnl-track"/.test(html), "the duplicate realised row is back");
  assert.ok(!/jr-pnl-spark/.test(SRC), "journal.js still renders the retired sparkline");
  // drawEquity is what draws the per-book curves. This line used to assert
  // /drawMiniEquity/, the retired header sparkline -- a function with no
  // caller -- so it passed while testing nothing (hygiene map section 8).
  // 22 Dec (finding #38): the curve reads the rules closes of the view, the
  // same rows the tiles count (test/journal_checkpoints.test.js pins that).
  assert.ok(/\bdrawEquity\(pre \+ "-equity", series\(rec\.rules\)/.test(SRC),
    "the per-book equity curves must still be drawn (drawEquity, called per book)");
  assert.ok(/id="jr-pnl-total"/.test(html), "the UNREALISED headline must stay — it is this block's job");
});

test("the four analytics panels fold, and every one still exists", () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  const fold = html.indexOf('id="jr-perf-fold"');
  assert.ok(fold > 0, "the performance fold is gone");
  const close = html.indexOf("</details>", fold);
  const inside = html.slice(fold, close);
  for (const id of ["jr-digest", "jr-rdist", "jr-xq", "jr-edge-card"]) {
    assert.ok(inside.includes(`id="${id}"`), `${id} must still exist, inside the fold`);
  }
});

test("what must stay visible WITHOUT a click stays visible", () => {
  // The guardrails from the audit: condensing may fold or deduplicate, never
  // hide the two numbers that answer "is the system working".
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  const fold = html.indexOf('id="jr-perf-fold"');
  const close = html.indexOf("</details>", fold);
  const inside = html.slice(fold, close);
  assert.ok(!inside.includes('id="stalled-strip"'), "the stalled strip must not be folded away");
  assert.ok(!inside.includes('id="jr-pnl"'), "the P&L headline must not be folded away");
  assert.ok(/id="stalled-strip"/.test(html) && /id="jr-pnl"/.test(html));
  // the w3-1 line and the decider split are rendered by journal.js, unfolded
  assert.ok(/bot-w3/.test(SRC), "the w3-1 experiment line must still render");
  assert.ok(/deciderSplit/.test(SRC), "the rules-vs-owner split must still render");
});

test("the stalled explainer moved to a tooltip — words kept, weight gone", () => {
  const st = fs.readFileSync(path.join(__dirname, "..", "public", "js", "stalled.js"), "utf8");
  assert.ok(!/class="st-foot"/.test(st), "the permanent paragraph is back");
  const tip = (/class="st-tag" title="([^"]*)"/.exec(st) || [])[1] || "";
  assert.ok(/^Open for two weeks or more/.test(tip) && /the bot closes these trades by its own rules/.test(tip), `the explainer is not in the tooltip: "${tip}"`);
});


// ── w3-1 EXIT EVIDENCE (Session B, 2026-08-19) ──────────────────────────────
// The cycle counts to 30 closes and the count implies the 30 will measure the
// RULESET. At head every gated close is the owner's, so the number is measuring
// hand-timing instead. These pins hold the three properties that make the strip
// worth having: it states the split, it says the zero case in words, and it
// stays inert — a surface that nudged more manual closes would manufacture the
// very confound it exists to report.
suite("w3-1 exit evidence");

test("the heading states WHO closed, not just how many", () => {
  const h = w3Line({
    open: [w3row("w3-1"), w3row("w3-1")],
    closed: [w3close({ symbol: "SGP" }), w3close({ symbol: "XYZ", exit_reason: "stop" })],
  });
  assert.equal(w3say(h).head, "The 2 Aug rules 2 open, 1 closed by the bot and 1 by hand");
  assert.ok(w3say(h).read.startsWith("2 of the 30"), h);
});

test("no closed trade yet -> the split is OMITTED, not printed as two zeros", () => {
  // "0 by the bot and 0 by hand" before anything has closed is noise that
  // teaches the eye to skip the line it will later need to read.
  const t = w3say(w3Line({ open: [w3row("w3-1")], closed: [] }));
  assert.equal(t.head, "The 2 Aug rules 1 open");
  assert.equal(t.read, "0 of the 30 closed trades it is judged on.");
});

test("NOT ONE CLOSED BY THE BOT IS SAID IN WORDS — the whole reason this exists", () => {
  const h = w3Line({ open: [], closed: [w3close(), w3close({ symbol: "AIA" })] });
  assert.ok(/jr-w3-flag/.test(h), "the callout is missing");
  assert.ok(/Every trade closed under the 2 Aug rules so far was closed by hand\. Until the bot closes one, this says nothing about them\./.test(h),
    "the callout must name what the sample can and cannot support");
});

test("one rules-side close and the callout goes away", () => {
  const h = w3Line({ open: [], closed: [w3close(), w3close({ exit_reason: "trail" })] });
  assert.ok(!/jr-w3-flag/.test(h), "the callout must not survive a real rules exit");
});

test("an ABSENT exit_reason counts as a hand close, exactly as deciderSplit reads it", () => {
  // Two readers of the same field must not disagree about a row: a close with
  // no recorded mechanism was not closed by one.
  const rows = w3Rows({ closed: [w3close({ exit_reason: undefined }), w3close({ exit_reason: "" })] });
  assert.deepEqual(rows.map((r) => r.who), ["hand", "hand"]);
  assert.ok(w3Line({ open: [], closed: [w3close({ exit_reason: undefined })] }).includes("✋ by hand</span>"));
});

test("only stamped CLOSED rows are listed — opens and other cycles are not exits", () => {
  const rows = w3Rows({ closed: [
    w3close({ symbol: "IN" }),
    w3close({ symbol: "OUT", cycle: "w4-1" }),
    w3close({ symbol: "NONE", cycle: undefined }),
  ] });
  assert.deepEqual(rows.map((r) => r.symbol), ["IN"]);
});

test("exits are listed newest first — the last thing that happened reads first", () => {
  const rows = w3Rows({ closed: [
    w3close({ symbol: "OLD", exit_date: "2026-08-01" }),
    w3close({ symbol: "NEW", exit_date: "2026-08-18" }),
    w3close({ symbol: "MID", exit_date: "2026-08-09" }),
  ] });
  assert.deepEqual(rows.map((r) => r.symbol), ["NEW", "MID", "OLD"]);
});

test("THE STRIP IS INERT — no control that could invite another manual close", () => {
  const h = w3Line({ open: [w3row("w3-1")], closed: [w3close()] });
  assert.ok(!/<button|<a\s|<form|onclick=/i.test(h),
    "the evidence strip grew a control; it must never read as a call to act");
  assert.ok(!/\bclose\s+(?:these|them|it|now)\b/i.test(h), "wording invites closing");
  assert.ok(/<details class="jr-w3-fold">/.test(h) && !/<details[^>]*\bopen\b/.test(h),
    "the exit list must be folded shut by default");
});

test("R renders signed, two-dp, and coloured by sign", () => {
  const h = w3Line({ open: [], closed: [
    w3close({ symbol: "WIN", realized_r: 0.367 }),
    w3close({ symbol: "LOSS", realized_r: -0.077 }),
  ] });
  assert.ok(/<span class="w3-r pos">\+0\.37R<\/span>/.test(h), "winner not rendered as a positive");
  assert.ok(/<span class="w3-r neg">-0\.08R<\/span>/.test(h), "loser not rendered as a negative");
});

test("a missing R is a dash, never a zero", () => {
  const h = w3Line({ open: [], closed: [w3close({ realized_r: null })] });
  assert.ok(/>—</.test(h), "an unpriced exit must not be drawn as breakeven");
});

test("symbol and exit path are escaped before they reach innerHTML", () => {
  const h = w3Line({ open: [], closed: [w3close({ symbol: '<img src=x>', exit_reason: '"evil"' })] });
  assert.ok(!/<img src=x>/.test(h), "symbol reached the DOM unescaped");
  assert.ok(!/"evil"/.test(h) || /&quot;evil&quot;/.test(h), "exit path reached the DOM unescaped");
});

// ── w3-1 ENDED, AND ITS READOUT (REFINE200 #194) ────────────────────────────
suite("w3-1 — the cycle ended, and its 30-close readout is printed");

// 30+ closes: the first 30 in EXIT order are the pre-registered readout.
const w3book = (n, rOf, extra) => ({ open: [w3row("w3-1")], closed: Array.from({ length: n }, (_, i) =>
  w3close(Object.assign({ symbol: "S" + i, exit_date: `2026-09-${String(1 + Math.floor(i / 3)).padStart(2, "0")}`,
    realized_r: rOf(i), exit_reason: i % 4 === 0 ? "stop" : "manual" }, (extra || {})[i] || {}))) });

test("below 30 closed trades there is no verdict, only the count", () => {
  const h = w3Line(w3book(29, () => -0.2));
  assert.equal(w3Readout(w3book(29, () => -0.2)), null);
  assert.deepEqual([w3say(h).word, w3say(h).read], ["Too early", "29 of the 30 closed trades it is judged on."]);
});

test("past 30 the count becomes the verdict, measured on the FIRST 30 in closing order", () => {
  // First 30 average -0.20R; the 10 later closes are +1R each, so the all-close
  // average (+0.10R) differs and a readout computed on everything would show.
  const book = w3book(40, (i) => (i < 30 ? -0.2 : 1));
  const shuffled = { open: book.open, closed: book.closed.slice().reverse() };
  const ro = w3Readout(shuffled);
  assert.ok(Math.abs(ro.readout - -0.2) < 1e-9, `readout ${ro.readout} is not the first 30's average`);
  assert.ok(Math.abs(ro.all - ((30 * -0.2 + 10) / 40)) < 1e-9, String(ro.all));
  assert.equal(ro.at, "2026-09-10", "the readout date is the 30th close's exit date");
  const t = w3say(w3Line(shuffled));
  assert.equal(t.word, "Failed");
  assert.equal(t.head, "The 2 Aug rules 1 open, 10 closed by the bot and 30 by hand");
  assert.equal(t.read, "Checked 10 Sep: -0.20R a trade over its first 30. The fail line was -0.05R. All 40 closed trades: +0.10R each. "
    + "The 10 the bot closed itself: +0.04R each.");   // eight at -0.20R, two at +1R
});

test("the verdict is placed against the marks fixed at sign-off, at every level", () => {
  const at = (r) => { const t = w3say(w3Line(w3book(30, () => r))); return [t.word, /over its first 30\. (.*?)\. All/.exec(t.read)[1]]; };
  assert.deepEqual(at(-0.05), ["Failed", "The fail line was -0.05R"], "at the line is past it");
  assert.deepEqual(at(0.0), ["Undecided", "Above the fail line of -0.05R, short of the +0.06R hoped for"]);
  for (const r of [0.06, 0.08, 0.2]) assert.deepEqual(at(r), ["Passed", "The hope was +0.06R to +0.10R"]);
});

test("the readout is still inert — a result, not an instruction", () => {
  const h = w3Line(w3book(35, () => -0.5));
  assert.ok(!/<button|<a\s|<form|onclick=/i.test(h));
  assert.ok(!/\b(kill it|stop the|you should|switch off)\b/i.test(h), "the readout tells the owner what to do");
});

// ── the current cycle's per-cell scoreboard (REFINE200 #37) ─────────────────
suite("current-cycle scoreboard — per entry cell");

const hcctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, VivekUtil: globalThis.VivekUtil });
vm.runInContext(
  WORDS + slice("const MECHANICAL_EXITS =", "];")
  + "\n" + slice("const esc =", "[c]));")
  + "\n" + slice("const rcls = (r) =>", ";\n")
  + "\n" + slice("const CYCLE_TAG =", ";")
  + "\n" + slice("let LIVE_CYCLE =", ";")
  + "\n" + slice("let ENTRY_CELLS =", ";\n")
  + "\n" + slice("const cellsOf = (ec) =>", "\n  };")
  + "\n" + slice("function cycleCells(d, tag, cells) {", "\n  }")
  + "\n" + slice("function cycleLine(d) {", "\n  }")
  + "\nthis.cycleCells = cycleCells; this.cycleLine = cycleLine; this.cellsOf = cellsOf;"
  + "\nthis.setLive = (t, c) => { LIVE_CYCLE = t; if (c) ENTRY_CELLS = c; };"
  + "\nthis.cells = () => ENTRY_CELLS;", hcctx);
const hcRow = (o) => Object.assign({ cycle: "hc4-1", timeframe: "3D", entry_type: "reclaim" }, o || {});
const HC_BOOK = {
  open: [hcRow(), hcRow({ timeframe: "1W" }), hcRow({ timeframe: "1D", entry_type: "break" }), hcRow({ cycle: "w3-1" })],
  closed: [
    hcRow({ exit_reason: "stop", realized_r: -1.1 }), hcRow({ exit_reason: "trail", realized_r: 0.05 }),
    hcRow({ exit_reason: "manual", realized_r: 0.3 }), hcRow({ timeframe: "1W", exit_reason: "time", realized_r: -0.2 }),
    hcRow({ cycle: "w3-1", exit_reason: "stop", realized_r: -1 }),
  ],
};
const CELLS4 = [["1W", "reclaim"], ["1W", "break"], ["3D", "reclaim"], ["1D", "break"]];
// The page's own offline fallback (hc4-3's three cells), captured before any test moves it.
const CELLS_FALLBACK = JSON.parse(JSON.stringify(hcctx.cells()));

test("each cell counts its own opens, closes, rules R and hand closes", () => {
  const c = hcctx.cycleCells(HC_BOOK, "hc4-1", CELLS4);
  const by = Object.fromEntries(c.map((x) => [x.tf + " " + x.et, x]));
  assert.equal(c.length, 4, "no 'other' bucket when every row fits a cell");
  assert.deepEqual([by["3D reclaim"].open, by["3D reclaim"].closed, by["3D reclaim"].rules, by["3D reclaim"].hand], [1, 3, 2, 1]);
  assert.ok(Math.abs(by["3D reclaim"].rulesR - -1.05) < 1e-9, "rules R is the stop + the trail only");
  assert.ok(Math.abs(by["3D reclaim"].handR - 0.3) < 1e-9, "the hand close is kept apart");
  assert.deepEqual([by["1W reclaim"].open, by["1W reclaim"].rules], [1, 1]);
  assert.equal(by["1D break"].open, 1);
  assert.deepEqual([by["1W break"].open, by["1W break"].closed], [0, 0]);
});

test("only rows stamped with the CURRENT tag are counted", () => {
  const c = hcctx.cycleCells(HC_BOOK, "hc4-1", CELLS4);
  assert.equal(c.reduce((n, x) => n + x.open + x.closed, 0), 7, "a w3-1 row leaked into the hc4-1 board");
});

test("a stamped row outside every cell lands in 'other', never vanishes", () => {
  const c = hcctx.cycleCells({ open: [hcRow({ timeframe: "4H" })], closed: [] }, "hc4-1", CELLS4);
  assert.equal(c.length, 5);
  assert.equal(c[4].et, "other");
  assert.equal(c[4].open, 1);
});

test("the board renders per cell with avg R, and is INERT", () => {
  // The fixture is an hc4-1 book; the offline fallback names the live cycle
  // (hc4-3 since 2026-12-22), so the board is pointed at hc4-1 and its four
  // cells explicitly.
  hcctx.setLive("hc4-1", CELLS4);
  const h = hcctx.cycleLine(HC_BOOK);
  assert.ok(/The 21 Sep rules so far, by kind of trade <span class="pr-frozen">3 open, 3 closed by the bot, 1 by hand<\/span>/.test(h), h);
  // open, closed by the bot, their average and total, and the hand close on its own
  assert.ok(/3-Day reclaim<\/td><td class="num">1<\/td><td class="num">2<\/td><td class="num"><span class="r-neg">-0\.53R<\/span><\/td><td class="num"><span class="r-neg">-1\.05R<\/span><\/td><td class="num">1 · \+0\.30R<\/td>/.test(h), h);
  assert.ok(/Weekly break<\/td><td class="num">0<\/td><td class="num">0<\/td><td class="num">—<\/td>/.test(h),
    "an empty cell must read as a dash, never a fake +0.00R");
  assert.ok(!/<button|<a\s|<form|onclick=|<details[^>]*\bopen\b/i.test(h), "the scoreboard grew a control");
});

test("silent until a row carries the current tag", () => {
  assert.equal(hcctx.cycleLine({ open: [hcRow({ cycle: "w3-1" })], closed: [] }), "");
  assert.equal(hcctx.cycleLine({ open: [], closed: [] }), "");
});

test("the tag and the cells come from bot_rules.json when published", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(hcctx.cellsOf({ "1W": ["reclaim", "break"], "3D": ["reclaim"], "1D": ["break"] }))),
    CELLS4, "entry_cells must flatten in the order the bot walks them");
  assert.equal(hcctx.cellsOf(null), null);
  assert.equal(hcctx.cellsOf({ "1W": "reclaim" }), null, "a malformed table keeps the fallback");
  hcctx.setLive("hc5-1", [["3D", "reclaim"]]);
  try {
    const h = hcctx.cycleLine({ open: [hcRow({ cycle: "hc5-1" })], closed: [] });
    assert.ok(/The hc5-1 rules so far, by kind of trade/.test(h), h);
    assert.equal((h.match(/<tr><td>/g) || []).length, 1, "the board must follow the published cells");
  } finally { hcctx.setLive("hc4-1", CELLS4); }
});

test("the fallback cells equal config's VIVEK_BOT_ENTRY_CELLS (order included)", () => {
  const cfg = fs.readFileSync(path.resolve(__dirname, "../scanner/config.py"), "utf8");
  const m = /VIVEK_BOT_ENTRY_CELLS\s*=\s*\{([\s\S]*?)\}/.exec(cfg);
  assert.ok(m, "config.VIVEK_BOT_ENTRY_CELLS moved — this pin needs re-pointing");
  const pairs = [];
  for (const mm of m[1].matchAll(/"(\w+)"\s*:\s*\(([^)]*)\)/g))
    for (const et of mm[2].matchAll(/"(\w+)"/g)) pairs.push([mm[1], et[1]]);
  assert.deepEqual(CELLS_FALLBACK, pairs);
  assert.equal(CELLS_FALLBACK.length, 3, "hc4-3 trades three cells");
});


// ── closes carry a DATE, not a time (REFINE200 #187) ────────────────────────
// No closed row records when in the day it closed. exitMs used to parse
// `${exit_date}T16:00`, so every closed trade read "04:00 PM" — for crypto and
// NASDAQ closes alike — and the hold column was measured to that invented time.
suite("close time — the date only, holds counted in days from dates");

const tctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, VivekUtil: globalThis.VivekUtil });
vm.runInContext(
  WORDS + slice("function exitMs(t) {", "\n  }") + "\n"
  + slice("const ymd = (d) =>", ";\n") + "\n"
  + slice("function exitDay(t) {", "\n  }") + "\n"
  + slice("function holdText(t) {", "\n  }") + "\n"
  + slice("function stamp(ms) {", "\n  }") + "\n"
  + slice("function closeStamp(t) {", "\n  }") + "\n"
  + slice("function weekBounds(off) {", "\n  }") + "\n"
  + "this.exitMs = exitMs; this.exitDay = exitDay; this.holdText = holdText;"
  + "this.closeStamp = closeStamp; this.weekBounds = weekBounds;", tctx);

test("a date-only close is ordered at its local midnight — never at an invented 16:00", () => {
  const ms = tctx.exitMs({ exit_date: "2026-09-17" });
  const d = new Date(ms);
  assert.deepEqual([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes()], [2026, 8, 17, 0, 0]);
  assert.equal(tctx.exitMs({ exit_date: "" }), null);
  assert.equal(tctx.exitMs({}), null);
});

test("the Closed cell prints the DATE alone for a date-only row", () => {
  assert.equal(tctx.closeStamp({ exit_date: "2026-09-17" }), "17 Sep", "the date alone: no invented time, and one way of writing it in every browser");
  assert.equal(tctx.closeStamp({}), "—");
});

test("a row that DOES carry closed_at keeps its real time", () => {
  const at = "2026-09-17T05:30:00Z";
  assert.equal(tctx.exitMs({ closed_at: at, exit_date: "2026-09-17" }), Date.parse(at));
  assert.equal(tctx.closeStamp({ closed_at: at }), "17 Sep, 3:30 pm", "a real close time must still be shown, in Melbourne time");
});

test("hold is whole days from the dates — the engine's hold_days first", () => {
  assert.equal(tctx.holdText({ hold_days: 15, entry_date: "2026-01-01", exit_date: "2026-01-02" }), "15d");
  assert.equal(tctx.holdText({ entry_date: "2026-09-01", exit_date: "2026-09-17" }), "16d");
  assert.equal(tctx.holdText({ entry_date: "2026-09-17", exit_date: "2026-09-17" }), "0d");
  assert.equal(tctx.holdText({ entry_date: "2026-09-17" }), "—");
});

test("the week review buckets closes by DATE against the week's seven local dates", () => {
  const wb = tctx.weekBounds(0);
  assert.equal(wb.days.length, 7);
  const mon = wb.mon;
  assert.equal(wb.days[0], `${mon.getFullYear()}-${String(mon.getMonth() + 1).padStart(2, "0")}-${String(mon.getDate()).padStart(2, "0")}`);
  assert.equal(tctx.exitDay({ exit_date: wb.days[6] }), wb.days[6], "Sunday's date-only close lands on Sunday");
  assert.ok(/weekDays\.includes\(exitDay\(t\)\)/.test(CODE), "the week filter went back to millisecond windows");
  assert.ok(/weekDays\.indexOf\(exitDay\(t\)\)/.test(CODE), "the day dots went back to millisecond arithmetic");
});

test("no render path measures a close against an invented time any more", () => {
  assert.ok(!/T\$\{t\.exit_time \|\| "16:00"\}/.test(CODE), "the 16:00 default is back");
  assert.ok(!/durText\(openedMs\(t\), exitMs\(t\)\)/.test(CODE), "a hold is measured to exitMs again");
  assert.ok(/\$\{closeStamp\(t\)\}<span class="num-sub"> · \$\{holdText\(t\)\}/.test(CODE), "the Closed cell lost its date/hold");
});

// ── the Performance fold: exit quality, R distribution, the week review ─────
// REFINE200 #186 counted the hand closes in these cards and named them. Since
// NEXT100 #55 (22 Dec 2026) they are not in them: the tiles had gone
// rules-only, and one page said -0.17R a trade over 241 closes and -0.28R over
// 169. So the #186 tests below run on rules closes, and every sentence that
// used to say how many were by hand is held to one line at the top.
suite("the Performance fold — exit quality and the R-distribution caption");

// In the tiles' own context (recx), painted by the page's own renderAll: one
// exit list, one viewRecord and one repaint feed the fold and the tiles, as on
// the page. The clock stands at Wednesday 4 Nov 2026, noon.
vm.runInContext(
  "{ const D = Date, now = new D(2026, 10, 4, 12).getTime();\n"
  + "  globalThis.Date = class extends D { constructor(...a) { if (a.length) super(...a); else super(now); } static now() { return now; } }; }\n"
  + "let els = {}, state = { bot: { open: [], closed: [] } }, botLoadErr = null, cycleView = 'all';\n"
  + slice("const inView = ", ";\n") + "\n"
  + "const $ = (sel) => (els[sel] = els[sel] || { innerHTML: '', textContent: '', hidden: true, style: {} });\n"
  + slice("const up  = (s) =>", ";\n") + "\n"
  + slice("const SLIP_EPS =", ";") + "\n"
  + slice("let wkOffset = 0;", "\n") + "\n"
  + slice("function weekBounds(off) {", "\n  }") + "\n"
  + slice("const foldCloses = ", ";\n") + "\n"
  + slice("function renderFoldHand() {", "\n  }") + "\n"
  + slice("function renderWeeklyDigest() {", "\n  }") + "\n"
  + slice("function renderExitQuality() {", "\n  }") + "\n"
  + slice("function renderRDist() {", "\n  }") + "\n"
  + slice("function rdistNote(counts, n, avg) {", "\n  }") + "\n"
  + "const renderSide = () => {}, renderPnlHeadline = renderSide, renderEdgeCard = renderSide, renderAccountSum = renderSide, paintLoadFailure = renderSide,\n"
  + "  fxNoteText = () => '', marksAge = () => ({ text: '', late: false });\n"
  + slice("function renderAll() {", "\n  }") + "\n"
  + "this.rdistNote = rdistNote;\n"
  + "this.pickView = (v) => { cycleView = v; };\n"
  + "this.paint = (closed, week) => { els = {}; state = { bot: { open: [], closed } }; wkOffset = week || 0; renderAll(); return $; };", recx);

// The painted fold as a reader has it: null for a card that is hidden.
function fold(closed, week) {
  const $ = recx.paint(closed, week);
  const strip = (h) => h.replace(/<[^>]*>/g, "|").replace(/\|+/g, "|").replace(/^\||\|$/g, "");
  const cells = (h) => Object.fromEntries(h.split('<div class="jr-dg-cell"').slice(1).map((c) => strip("<" + c).split("|")));
  return {
    hand: $("#jr-perf-hand").textContent,
    week: $("#jr-digest").hidden ? null : { range: $("#jr-digest-range").textContent, html: $("#jr-digest-grid").innerHTML,
      cells: cells($("#jr-digest-grid").innerHTML), text: strip($("#jr-digest-grid").innerHTML),
      dots: $("#jr-wk-days").innerHTML.split("jr-wk-day\"").slice(1).map((d) => (d.match(/dot-(win|loss|flat)/g) || []).length) },
    rdist: $("#jr-rdist").hidden ? null : { sub: $("#jr-rdist-sub").textContent, note: $("#jr-rdist-note").textContent,
      bars: [...$("#jr-rdist-bars").innerHTML.matchAll(/title="(\d+) trades?: /g)].map((m) => +m[1]) },
    xq: $("#jr-xq").hidden ? null : { sub: $("#jr-xq-sub").textContent, grid: $("#jr-xq-grid").innerHTML,
      cells: cells($("#jr-xq-grid").innerHTML), verdict: $("#jr-xq-verdict").textContent },
  };
}
const xq = (closed) => fold(closed).xq;
const xc = (reason, r, o) => Object.assign({ symbol: "S", market: "nasdaq", status: "closed", exit_reason: reason, realized_r: r,
  risk_usd: 100, exit_date: "2026-11-03", mfe_r: 0.1, mae_r: Math.min(r, 0) }, o || {});
// The live shape that bit: 4 stops past -1R, and many small losers that are not stops.
const XQ = [xc("stop", -1.2), xc("stop", -1.25), xc("stop", -1.15), xc("stop", -1.2, { symbol: "WHC" }),
  ...Array.from({ length: 13 }, () => xc("time", -0.2)), xc("target", 2.1)];

test("losing past the stop reads off the trades that hit one — not 'hardly any' beside a column of breaches", () => {
  const { grid, cells, verdict } = xq(XQ);
  assert.equal(cells["Lost past the stop price"], "0.20R more on average", "the stop exits average -1.20R; that is not 'hardly any'");
  assert.ok(/These 4 lost -1\.20R on average/.test(grid), "the cell must say what it averaged");
  assert.ok(/4 of 17 losing trades lost more than 1\.05R \(the worst, S, -1\.25R\)\./.test(verdict), verdict);
  assert.ok(/ The 4 that hit their stop lost -1\.20R on average, 0\.20R more than planned\./.test(verdict), verdict);
  assert.ok(!/× the planned 1R/.test(verdict), "the all-losers risk multiple is back");
  // how far, never why: "gap/slippage rather than a rule problem" stood here
  // while the decision pack put about half of it down to waiting for the scan
  assert.ok(!/gap|slippage|rule problem/.test(verdict), "nothing on this card measures why a stop filled late: " + verdict);
});

test("stops that land AT the plan read 'hardly any', and the sentence agrees", () => {
  // A time stop past -1R is a breach, but it is not slippage: the stop exits
  // themselves average -1.02R, inside the 0.05R noise band.
  const { cells, verdict } = xq([xc("stop", -1.0), xc("stop", -1.02), xc("stop", -1.03),
    xc("time", -1.3), xc("target", 2)]);
  assert.equal(cells["Lost past the stop price"], "hardly any");
  assert.ok(/ The 3 that hit their stop lost -1\.02R on average, as planned\./.test(verdict), verdict);
  assert.ok(!/more than planned/.test(verdict), "the sentence contradicts the cell");
});

test("no stop exit yet says so instead of inventing a slippage figure", () => {
  const { cells } = xq([xc("trail", -0.3), xc("time", -0.2), xc("time", -0.1), xc("target", 1.5)]);
  assert.equal(cells["Lost past the stop price"], "no stop hit yet");
});

test("losers that had been up are counted by what closed them, and argue for nothing", () => {
  // 22 Dec 2026: "12 losers were up >= +0.5R before stopping - evidence for an
  // earlier break-even move". 5 had stopped; 7 had run out of time.
  const was = (reason, r) => xc(reason, r, { mfe_r: 0.8 });
  const run = (rows) => xq(rows.concat([xc("target", 2)])).verdict;
  const live = [...Array.from({ length: 5 }, () => was("stop", -1)), ...Array.from({ length: 7 }, () => was("time", -0.3))];
  assert.ok(run(live).endsWith(" 12 losing trades had been up +0.5R or more first: 5 hit the stop, 7 ran out of time."), run(live));
  assert.ok(!/before stopping|break-even|evidence/.test(run(live)), run(live));
  // in the rules' own order whatever order they closed in, and no hand close among them
  assert.ok(run([was("", -0.2), was("time", -0.3), was("Trail", -0.1), was("stop", -1), was("manual", -0.4)])
    .endsWith(" 3 losing trades had been up +0.5R or more first: 1 hit the stop, 1 ran out of time, 1 hit a raised stop."));
  assert.ok(run([was("time", -0.3), was("time", -0.2), xc("stop", -1)]).endsWith("2 losing trades had been up +0.5R or more first: 2 ran out of time."));
  // one is not a pattern: the sentence stays out, as it did
  assert.ok(!/had been up/.test(run([was("time", -0.3), xc("stop", -1), xc("stop", -1)])));
  // the tile beside it no longer says they stopped out
  const { grid } = xq(live);
  assert.ok(/title="Losing trades that had been up \+0\.5R or more at their best"><span class="jr-dg-label">Were ahead first</.test(grid), grid);
});

test("the 'lost more than planned' tile and its sentence name the allowance they count from", () => {
  // 22 Dec 2026: "29 losers closed past the −1R stop" stood under a caption
  // counting 40 at or past −1R. The 29 leaves out anything within SLIP_EPS.
  const eps = Number(/const SLIP_EPS = ([\d.]+);/.exec(SRC)[1]).toFixed(2), past = (1 + Number(eps)).toFixed(2);
  const book = [xc("stop", -1.04), xc("stop", -1.2), xc("stop", -1), xc("time", 0.1), xc("target", 2)];
  const f = fold(book);
  assert.ok(f.xq.grid.includes(`title="Trades that lost more than ${past}R. The plan is to lose 1R at most, give or take ${eps}R."`), f.xq.grid);
  assert.equal(f.xq.cells["Lost more than planned"], "1 of 3", "-1.04R is inside the allowance: " + f.xq.grid);
  assert.ok(f.rdist.note.includes("3 lost 1R or more"), f.rdist.note);
  assert.ok(f.xq.verdict.includes(`1 of 3 losing trades lost more than ${past}R (the worst, S, -1.20R).`), f.xq.verdict);
  // none past the allowance: -1.04R is still past -1R, so nothing says "inside" it
  const none = xq([xc("stop", -1.04), xc("stop", -1), xc("time", -0.2), xc("target", 2)]).verdict;
  assert.ok(none.includes(`No losing trade lost more than ${past}R.`), none);
  assert.ok(!/at or inside|where the plan says/.test(none), none);
});

test("the winners' sentence states the share kept, the tile's own figure, and pushes no rule change", () => {
  // It said the exits "are capturing most of the winners' move" at anything
  // under 0.8R given back, and past that "a wider trail past TP2 may pay".
  const run = (r, peak) => xq([xc("target", r, { mfe_r: peak }), xc("trail", r, { mfe_r: peak }), xc("stop", -1), xc("time", -0.1)]);
  for (const [r, peak, say] of [[0.37, 0.74, "Winning trades were up +0.74R at their best and were sold for +0.37R, 50% of it."],
                                [0.1, 0.8, "Winning trades were up +0.80R at their best and were sold for +0.10R, 13% of it."],
                                [2, 3.2, "Winning trades were up +3.20R at their best and were sold for +2.00R, 63% of it."]]) {
    const x = run(r, peak);
    assert.ok(x.verdict.startsWith(say + " "), x.verdict);
    assert.equal(x.cells.Kept, /(\d+%) of it/.exec(say)[1], "the tile and the sentence must be one figure");
    assert.ok(!/most of|may pay|giving back|wider/.test(x.verdict), x.verdict);
  }
  // a winner with no peak on file: no share to state, and nothing divided by zero
  const flat = run(0.3, 0);
  assert.ok(flat.verdict.startsWith("Winning trades were up +0.00R at their best and were sold for +0.30R. "), flat.verdict);
  assert.ok(!("Kept" in flat.cells));
});

test("the R-distribution caption never approves a book that loses money on average", () => {
  // counts: <=-2, -2..-1, -1..0, 0..1, 1..2, 2..3, >3
  const counts = [0, 19, 49, 37, 3, 2, 1];
  const neg = recx.rdistNote(counts, 111, -0.13);
  assert.equal(neg, "-0.13R a trade on average. 19 lost 1R or more and 49 lost less than that. 6 made more than 1R. The big winners are too few to pay for the losses.");
  const OK = / The big winners are paying for the losses\.$/;
  const pos = recx.rdistNote(counts, 111, 0.21);
  assert.ok(/^\+0\.21R a trade on average\. /.test(pos) && OK.test(pos), "a book that makes money says what is paying for it: " + pos);
  assert.ok(!OK.test(recx.rdistNote(counts, 111, 0)), "breaking even is not that");
  const unknown = recx.rdistNote(counts, 111);
  assert.ok(!/big winners|a trade|undefined|NaN/.test(unknown), "no average, no verdict: " + unknown);
  // no winner at all, and none past 1R, each in its own words
  assert.equal(recx.rdistNote([1, 3, 4, 0, 0, 0, 0], 8, -0.4), "-0.40R a trade on average. None of the 8 made money: 4 lost 1R or more and 4 lost less than that.");
  assert.equal(recx.rdistNote([0, 3, 4, 5, 0, 0, 0], 12, -0.4), "-0.40R a trade on average. 5 of 12 made money, but none made more than 1R. 3 lost 1R or more and 4 lost less than that.");
  // whatever the shape, the average is there: the card's header no longer has it
  for (const shape of [[1, 3, 4, 0, 0, 0, 0], [0, 3, 4, 5, 0, 0, 0], [4, 1, 1, 5, 1, 0, 0]])
    assert.ok(recx.rdistNote(shape, shape.reduce((a, b) => a + b), -0.4).startsWith("-0.40R a trade on average. "), String(shape));
});

suite("the Performance fold — the rules' closes only, by the tiles' own count (NEXT100 #55)");

// Six rules closes (-0.60R, two wins) and four the rules did not make: two by
// hand, one with no reason on file, one with a word the exit list does not
// have. The hand closes hold the best, the worst and the greenest loser.
const FOLD_RULES = [xc("stop", -1.2, { symbol: "WHC", exit_date: "2026-11-02" }), xc("Stop ", -1), xc("time", -0.2, { mfe_r: 0.8 }),
  xc("time", -0.4, { mfe_r: 0.6 }), xc("trail", 0.4, { mfe_r: 0.9 }), xc("target", 1.8, { symbol: "AUE", mfe_r: 2.1, exit_date: "2026-11-04" })];
const FOLD_HAND = [xc("manual", 3.2, { symbol: "CAKE", mfe_r: 4 }), xc("manual", -0.9, { mfe_r: 1.9 }), xc(undefined, -2.6, { symbol: "AIA" }),
  xc("d14", 0.7, { exit_date: "2026-11-08" })];
const FOLD_BOOK = [...FOLD_HAND.slice(0, 2), ...FOLD_RULES, ...FOLD_HAND.slice(2)];

test("a hand close is in none of the three cards, and one line says what was left out", () => {
  const f = fold(FOLD_BOOK);
  assert.equal(f.hand, "Every set of rules, and only trades the bot closed. Left out: 4 trades closed by hand, +0.10R each.");
  // how the results spread
  assert.equal(f.rdist.sub, "6 trades closed by the bot, in R");
  assert.deepEqual(f.rdist.bars, [0, 2, 2, 1, 1, 0, 0]);
  assert.equal(f.rdist.note, "-0.10R a trade on average. 2 lost 1R or more and 2 lost less than that. 1 made more than 1R. The big winners are too few to pay for the losses.");
  // how the exits went
  assert.equal(f.xq.sub, "6 trades closed by the bot");
  assert.deepEqual(f.xq.cells, { "Made money": "2 · +1.10R each", "Best point, then sold": "+1.50R → +1.10R", Kept: "73%", "Lost money": "4 · -0.70R each",
    "Lost past the stop price": "0.10R more on average", "Worst loss": "WHC -1.20R", "Lost more than planned": "1 of 4", "Were ahead first": "2 of 4" });
  assert.equal(f.xq.verdict, "Winning trades were up +1.50R at their best and were sold for +1.10R, 73% of it. 1 of 4 losing trades lost more than 1.05R (the worst, WHC, -1.20R)."
    + " The 2 that hit their stop lost -1.10R on average, 0.10R more than planned."
    + " 2 losing trades had been up +0.5R or more first: 2 ran out of time.");
  assert.ok(!/hand/i.test(f.xq.grid + f.xq.verdict + f.rdist.note), "a card is still talking about hand closes");
  // the week they all closed in
  assert.deepEqual(f.week.cells, { "Closed by the bot": "6", "Total in R": "-0.60R", "Total in $": "-$60", "Made money": "2 of 6", Best: "AUE +1.80R", Worst: "WHC -1.20R" });
  assert.deepEqual(f.week.dots, [1, 4, 1, 0, 0, 0, 0], "Sunday's close was not the rules'");
});

test("the fold and the tiles above it give one answer, whatever is odd about the book", () => {
  // The whole-book view of the tiles (All), printed by statCards and
  // recordNote, against the fold's own printed words.
  const books = { mixed: FOLD_BOOK, "no hand close": FOLD_RULES,
    // a close with no R: the tiles count it, at 0R, and so must the fold
    "a rules close with no R": [...FOLD_BOOK, xc("time", null), xc("stop", undefined)],
    "a hand close with no R": [...FOLD_BOOK, xc("manual", null)],
    "a row that is not there": [null, ...FOLD_BOOK] };
  for (const [name, closed] of Object.entries(books)) {
    const book = { closed, open: [] }, t = recTiles(book), f = fold(closed);
    const n = t.by["Closed by the bot"].text.split("|")[0], [, wins] = /\|(\d+) of/.exec(t.by["Made money"].text);
    assert.equal(f.rdist.sub, `${n} trades closed by the bot, in R`, name);
    assert.equal(f.rdist.bars.reduce((a, b) => a + b), +n, `${name}: a close is in no bar`);
    assert.ok(f.rdist.note.startsWith(`${t.by["Their average"].text.split("|")[0]} a trade on average. `), `${name}: ${f.rdist.note}`);
    assert.equal(f.xq.sub, `${n} trades closed by the bot`, name);
    assert.ok(f.xq.cells["Made money"].startsWith(`${wins} · `), `${name}: ${f.xq.cells["Made money"]}`);
    assert.equal(f.week.cells["Closed by the bot"], n, name);
    assert.equal(f.week.cells["Total in R"], t.by["Their total"].text.split("|")[1].replace(" in all", ""), name);
    const under = REC.recordNote(t.rec).replace(/<[^>]+>/g, "");
    if (!t.rec.nHand) { assert.ok(f.hand === "" && !/by hand/.test(under), `${name}: ${f.hand}${under}`); continue; }
    const [, h, total] = /The owner closed (\d+) trades by hand: \S+ \((\S+)R\)\./.exec(under);
    const [, left, avg] = /^Every set of rules, and only trades the bot closed\. Left out: (\d+) trades closed by hand, (\S+)R each\.$/.exec(f.hand);
    assert.equal(left, h, name);
    assert.ok(Math.abs(avg * h - total) <= 0.005 * h + 0.005, `${name}: ${avg}R each over ${h}, and ${total}R in all`);
  }
});

test("exit quality counts the closes that carry both excursions, and says that is what it counts", () => {
  const f = fold([...FOLD_BOOK, xc("time", -0.1, { mfe_r: null }), xc("time", -0.1, { mae_r: undefined })]);
  assert.equal(f.rdist.sub, "8 trades closed by the bot, in R");
  assert.equal(f.xq.sub, "6 of 8 trades closed by the bot, the ones with a record of their best and worst");
  assert.equal(f.xq.cells["Lost money"], "4 · -0.70R each");
});

test("a reason the rules file adds is a rules close in the fold at the same moment", () => {
  // loadBotRules adopts rules_exits IN PLACE and repaints: no card keeps a list of its own.
  const before = fold(FOLD_BOOK);
  REC.MECHANICAL_EXITS.push("d14");
  try {
    const f = fold(FOLD_BOOK);
    assert.equal(before.rdist.sub, "6 trades closed by the bot, in R");
    assert.equal(f.rdist.sub, "7 trades closed by the bot, in R");
    assert.equal(f.xq.sub, "7 trades closed by the bot");
    assert.equal(f.week.cells["Closed by the bot"], "7");
    assert.equal(f.hand, "Every set of rules, and only trades the bot closed. Left out: 3 trades closed by hand, -0.10R each.");
  } finally { REC.MECHANICAL_EXITS.pop(); }
});

test("the fold reads every set of rules, whatever the switch shows", () => {
  // Its first line says "Every set of rules" over tiles that follow the switch,
  // and the rules on the switch can hold no closed trade at all.
  const tags = ["w3-1", "hc4-1", undefined];
  const book = FOLD_BOOK.map((t, i) => ({ ...t, cycle: tags[i % 3] }));
  try {
    for (const view of ["hc4-3", "w3-1", "all"]) {
      recx.pickView(view);
      assert.deepEqual(fold(book), fold(FOLD_BOOK), view);
      assert.equal(fold(book).rdist.sub, "6 trades closed by the bot, in R", view);
    }
  } finally { recx.pickView("all"); }
});

test("the line about the hand closes: one, none, and nothing but hand closes", () => {
  assert.equal(fold([...FOLD_RULES, xc("manual", 0.4)]).hand, "Every set of rules, and only trades the bot closed. Left out: one trade closed by hand, +0.40R.");
  assert.equal(fold(FOLD_RULES).hand, "", "a book closed by the rules alone has nothing to add");
  assert.deepEqual(fold([]), { hand: "", week: null, rdist: null, xq: null });
  // a book of hand closes only: no card pretends to a rules record, and the line still finds them
  assert.deepEqual(fold(FOLD_HAND), { hand: "Every set of rules, and only trades the bot closed. Left out: 4 trades closed by hand, +0.10R each.", week: null, rdist: null, xq: null });
  // one rules close is a week, not a distribution
  const one = fold([xc("time", 0.3)]);
  assert.deepEqual([one.week.text, one.rdist, one.xq], ["Closed by the bot|1|Total in R|+0.30R|Total in $|+$30|Made money|1 of 1|Best|S +0.30R", null, null]);
});

test("a week with nothing but hand closes says the bot closed nothing, and a mixed week counts the bot's alone", () => {
  const day = (d) => ({ exit_date: d });
  const closed = [xc("time", 0.2, day("2026-11-03")), xc("manual", 1, day("2026-10-28")), xc("manual", 1, day("2026-10-30")),
    xc("stop", -1, day("2026-10-22")), xc("manual", 2, day("2026-10-22"))];
  assert.equal(fold(closed).week.cells["Closed by the bot"], "1");
  assert.equal(fold(closed, 1).week.text, "The bot closed nothing this week. Press ‹ for earlier weeks.");
  assert.deepEqual(fold(closed, 2).week.cells, { "Closed by the bot": "1", "Total in R": "-1.00R", "Total in $": "-$100", "Made money": "0 of 1", Best: "S -1.00R" });
  assert.equal(fold([xc("time", 0.2, day("2026-10-22"))]).week.text, "The bot closed nothing this week yet. Press ‹ for earlier weeks.");
  // the weeks are named one way in every browser
  assert.deepEqual([fold(closed).week.range, fold(closed, 1).week.range], ["this week, from 2 Nov", "26 Oct to 1 Nov"]);
});

test("the line sits at the top of the fold, above the cards it speaks for", () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  const inside = html.slice(html.indexOf('id="jr-perf-fold"'), html.indexOf("</details>", html.indexOf('id="jr-perf-fold"')));
  const at = inside.indexOf('id="jr-perf-hand"');
  assert.ok(at > inside.indexOf("</summary>") && at < inside.indexOf('id="jr-digest"'), "the hand closes left the top of the fold");
  assert.ok(/id="jr-wk-days" title="One dot for each trade the bot closed that day/.test(inside), "the day dots are the bot's own closes");
});


// ── the edge card: the best setup the bot trades, by the rules (22 Dec 2026) ─
// It pooled the owner's hand closes with the rules', in every setup ever
// traded, from 4 closes: "What's working: Daily reclaim +0.08R" was a setup the
// rules had closed at -0.61R a trade and the bot had stopped taking.
suite("the edge card — rules closes, in the setups the bot trades, from the count the System page asks for");

const edgeBox = { innerHTML: "stale", hidden: false };
const ectx = vm.createContext({ console });
vm.runInContext(
  slice("const esc =", "[c]));") + "\n"
  + slice("const rcls = (r) =>", ";\n") + "\n"
  + slice("const rfmt = (r) =>", ";\n") + "\n"
  + slice("const MECHANICAL_EXITS =", "];") + "\n"
  + slice("const isMechanical = ", ";\n") + "\n"
  + slice("const entryTypeOf = (t) =>", ";\n") + "\n"
  + slice("const TF_NAME =", ";\n") + "\n"
  + slice("/* PREREG-BEGIN */", "/* PREREG-END */") + "\n"
  + slice("const CELL_MIN_N =", ";\n") + "\n"
  + slice("function edgeHTML(closed, cells) {", "\n  }") + "\n"
  + "let state = { bot: { closed: [] } }, ENTRY_CELLS = [], BOX = null; const $ = (sel) => (sel === '#jr-edge-card' ? BOX : null);\n"
  + slice("function renderEdgeCard() {", "\n  }") + "\n"
  + "this.CELL_MIN_N = CELL_MIN_N;\n"
  + "this.paint = (closed, cells, box) => { state = { bot: { closed } }; ENTRY_CELLS = cells; BOX = box; renderEdgeCard(); };", ectx);
const NOW_CELLS = [["1W", "reclaim"], ["1W", "break"], ["1D", "break"]];
const edge = (closed, cells) => {
  ectx.paint(closed, cells || NOW_CELLS, edgeBox);
  return { hidden: edgeBox.hidden, html: edgeBox.innerHTML,
           text: edgeBox.innerHTML.replace(/<[^>]*>/g, "|").replace(/\|+/g, "|").replace(/^\||\|$/g, "") };
};
// n closes of one setup averaging r, `wins` of them green
const setup = (timeframe, entry_type, n, r, exit_reason) => Array.from({ length: n }, (_, i) =>
  ({ status: "closed", timeframe, entry_type, exit_reason: exit_reason === undefined ? ["stop", "time", "trail", "target"][i % 4] : exit_reason, realized_r: r }));
// the live book on 22 Dec 2026, by setup
const BOOK_NOW = [...setup("1W", "reclaim", 58, -0.144), ...setup("1W", "break", 1, -0.238), ...setup("1D", "break", 4, 0.073),
  ...setup("3D", "reclaim", 94, -0.345), ...setup("1D", "reclaim", 12, -0.608),
  ...setup("1D", "reclaim", 12, 0.765, "manual"), ...setup("1W", "reclaim", 30, 1, "manual")];

test("the live book: nothing is 'working', the best readable setup is named with its loss, on one line", () => {
  const e = edge(BOOK_NOW);
  assert.equal(e.hidden, false);
  assert.equal(e.text, "No kind with enough trades to judge is making money yet. The best of them:|Weekly reclaim|-0.14R each|0% made money · 58 trades · too few to judge: Weekly break (1), Daily break (4)");
  assert.ok(!/📈|⚠|Daily reclaim|3-Day/.test(e.html), "a losing best, a dropped setup or a hand close is back: " + e.html);
  assert.ok(/class="jr-ec-r r-neg"/.test(e.html), "a loss is red");
});

test("a setup is called working only when the rules' own closes are above zero", () => {
  const e = edge([...setup("1W", "break", 20, 0.21), ...setup("1W", "reclaim", 25, -0.05), ...setup("1D", "break", 25, -0.31)]);
  assert.equal(e.text, "📈 Best kind of trade|Weekly break|+0.21R each|100% made money · 20 trades|⚠ losing: Daily break -0.31R each over 25");
  // the owner's winners cannot lift a losing setup over the line, nor to the count
  assert.ok(edge([...setup("1W", "break", 20, -0.2), ...setup("1W", "break", 40, 2, "manual")]).text.startsWith("No kind with enough trades to judge is making money yet. The best of them:|Weekly break|-0.20R each"));
  assert.ok(edge([...setup("1W", "break", 19, 0.5), ...setup("1W", "break", 40, 2, "")]).text.startsWith("No kind of trade has enough yet to judge"));
  // an average that prints as +0.00R is not ahead
  assert.ok(edge(setup("1W", "break", 20, 0.004)).text.startsWith("No kind with enough trades to judge is making money yet. The best of them:|Weekly break|+0.00R each"));
});

test("a setup short of the count is too few to read, however well it has done", () => {
  const e = edge([...setup("1W", "reclaim", 3, 2), ...setup("1D", "break", 19, 1.5)]);
  assert.equal(e.text, "No kind of trade has enough yet to judge|Weekly reclaim (3), Weekly break (0), Daily break (19) of 20 each");
  assert.ok(!/📈|R each/.test(e.text), e.text);
});

test("the count is the System page's own, and the register's first read of a cell", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/system.html"), "utf8");
  const m = /a kind\s+needs about (\d+) to mean anything/.exec(html);
  assert.ok(m, "the System page no longer says how many closes this card needs: re-point this pin");
  assert.equal(ectx.CELL_MIN_N, Number(m[1]));
});

test("the setups are the bot's own, live from the rules file, and no rules close in them hides the card", () => {
  assert.equal(edge([...BOOK_NOW, ...setup("3D", "retest", 21, 0.4)], [["1D", "reclaim"], ["3D", "retest"]]).text,
    "📈 Best kind of trade|3-Day retest|+0.40R each|100% made money · 21 trades · too few to judge: Daily reclaim (12)");
  assert.ok(/box\.innerHTML = edgeHTML\(state\.bot\.closed, ENTRY_CELLS\);/.test(CODE), "the card no longer follows bot_rules.json's cells");
  for (const none of [[], setup("3D", "reclaim", 40, 1), setup("1W", "reclaim", 40, 1, "manual"), [null, { realized_r: null }]]) {
    const e = edge(none);
    assert.deepEqual([e.hidden, e.html], [true, ""]);
  }
});

// ── loadBotRules sets the off-scale gate (owner, 2026-09-27) ─────────────────
// The flag must follow the PUBLISHED key, not the drift loop: that loop only
// writes when live and fallback DIFFER, and from 2026-09-27 they agree (2500),
// so a flag set inside it would never switch on and the $5,000 closes would
// sit unmarked beside the $2,500 book. Async, so it runs last.
async function atest(name, fn) {
  try { await fn(); console.log(`  ✓  ${name}`); passed++; }
  catch (e) {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("journal_money.test.js"));
    console.error(`  ✗  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  }
}
const rctxWarns = [];
const rctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, VivekUtil: globalThis.VivekUtil, console: { warn: (...a) => { rctxWarns.push(a); }, log() {}, error() {} } });
vm.runInContext(
  "let EQUITY = 150000, POSITION_NOTIONAL = 2500, RISK_PCT = 0.35, NOTIONAL_LIVE = false, RULES_GEN = 1;\n"
  + "let LIVE_CYCLE = 'hc4-1', ENTRY_CELLS = [['1W', 'reclaim']];\n"
  + "const SCALE = { long: [0.25, 0.50, 0.15], short: [0.50, 0.25, 0.15] };\n"
  + "const LEVERAGE = { asx: 5, nasdaq: 5, crypto: 3 };\n"
  + "const COMMISSION_BPS = { asx: 2, nasdaq: 1, crypto: 6, default: 2 };\n"
  + "const SLIPPAGE_BPS   = { asx: 5, nasdaq: 4, crypto: 8, default: 5 };\n"
  + "let RULES = {};\n"
  + "const fetch = async () => ({ ok: true, json: async () => RULES });\n"
  + slice("const FETCH_TIMEOUT_MS =", "e.name === \"AbortError\");") + "\n"
  + slice("const sharedRead = (kind, fresh) =>", "\n  };") + "\n"
  + slice("const cellsOf = (ec) =>", "\n  };") + "\n"
  + slice("const MECHANICAL_EXITS =", "];\n") + "\n"
  + "const EXITS0 = MECHANICAL_EXITS.slice(); this.exitsRef = MECHANICAL_EXITS;\n"
  + "this.resetExits = () => { MECHANICAL_EXITS.splice(0, MECHANICAL_EXITS.length, ...EXITS0); };\n"
  + slice("let HOLIDAYS =", ";") + "\n"
  + slice("function adoptHolidays(j) {", "\n  }") + "\n"
  + slice("async function loadBotRules(fresh) {", "\n  }") + "\n"
  + "this.load = async (rules) => { RULES = rules; NOTIONAL_LIVE = false; POSITION_NOTIONAL = 2500;"
  + " await loadBotRules(); return { live: NOTIONAL_LIVE, notional: POSITION_NOTIONAL,"
  + " cycle: LIVE_CYCLE, cells: JSON.stringify(ENTRY_CELLS), exits: MECHANICAL_EXITS.slice(),"
  + " holidays: JSON.stringify(HOLIDAYS) }; };",
  rctx);

// init lifts .jr-loading (UI100 review, 2026-10-20): after the repaint that
// follows the first book load, on failure too, and even if that repaint throws.
// One paint, not two (22 Dec 2026): the page used to wait for the rules, draw
// itself with no book behind the loading state, where none of it shows, and
// only then ask for the prices files. A paint costs ~11 ms on a PC, and the
// wait was a whole round trip.
function initCtx({ fault = false, rules = Promise.resolve() } = {}) {
  const classes = new Set(["jr-loading"]);
  const log = { paints: [], wired: 0, asked: [] };
  const ictx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF,
    setTimeout, Promise, paintDetail() {}, VivekUtil: { keepPlace: () => null },   // a first visit: nothing to put back
    document: { body: { classList: { remove: (c) => classes.delete(c), contains: (c) => classes.has(c) } } },
    loadBotRules: () => { log.asked.push("rules"); return rules.then(() => { log.ruled = true; }); },
    loadScanMeta: async () => { log.asked.push("prices"); }, loadFx: async () => { log.asked.push("fx"); }, loadLabels: async () => { log.asked.push("labels"); },
    loadBot: async () => { log.asked.push("book"); log.loaded = true; },
    renderAll: () => {
      log.paints.push({ loading: classes.has("jr-loading"), loaded: !!log.loaded, ruled: !!log.ruled });
      if (fault) throw new Error("render fault");
    },
    wire: () => { log.wired++; },
  });
  vm.runInContext(slice("async function init() {", "\n  }") + "\nthis.init = init;", ictx);
  return { init: ictx.init, classes, log };
}

(async () => {
  suite("first load — init lifts the loading state");
  await atest("the class goes only after the repaint that follows the book load", async () => {
    const { init, classes, log } = initCtx();
    await init();
    assert.deepEqual(log.paints, [{ loading: true, loaded: true, ruled: true }],
      "one paint, with the book AND the rules in hand (#40), while the page is still held — then it is revealed");
    assert.ok(!classes.has("jr-loading"), "the page is stuck on Loading after the first load");
    assert.equal(log.wired, 1);
  });
  await atest("a render fault still reveals the page (and still surfaces)", async () => {
    const { init, classes } = initCtx({ fault: true });
    await assert.rejects(init(), /render fault/);
    assert.ok(!classes.has("jr-loading"), "a renderer fault left the page hidden behind Loading");
  });
  await atest("nothing waits for the rules file: the book, the prices and the FX rate are asked for beside it", async () => {
    let land;
    const { init, classes, log } = initCtx({ rules: new Promise((r) => { land = r; }) });
    const done = init();
    assert.deepEqual([...log.asked].sort(), ["book", "fx", "labels", "prices", "rules"]);
    await new Promise((r) => setTimeout(r, 0));
    assert.deepEqual([log.paints.length, classes.has("jr-loading")], [0, true], "but no $ figure is drawn before the rules are in");
    land(); await done;
    assert.equal(log.paints.length, 1);
  });

  suite("loadBotRules — the off-scale gate");
  await atest("a published notional EQUAL to the fallback still switches the gate on", async () => {
    const r = await rctx.load({ position_notional: 2500 });
    assert.equal(r.live, true, "live === fallback must still count as published");
    assert.equal(r.notional, 2500);
  });
  await atest("a published notional that differs is adopted AND switches the gate on", async () => {
    const r = await rctx.load({ position_notional: 5000 });
    assert.deepEqual([r.live, r.notional], [true, 5000]);
  });
  await atest("no published notional (a pre-2026-07-28 file, the e2e fixture) leaves it off", async () => {
    const r = await rctx.load({ max_open_total: 30 });
    assert.deepEqual([r.live, r.notional], [false, 2500]);
    const s = await rctx.load({ position_notional: "2500" });
    assert.equal(s.live, false, "only a NUMBER is a published notional");
  });
  await atest("the published cycle_tag and entry_cells are adopted (REFINE200 #37/#125)", async () => {
    const r = await rctx.load({ cycle_tag: "hc5-1", entry_cells: { "3D": ["reclaim"], "1D": ["break"] } });
    assert.equal(r.cycle, "hc5-1");
    assert.equal(r.cells, JSON.stringify([["3D", "reclaim"], ["1D", "break"]]));
    const k = await rctx.load({ cycle_tag: "  ", entry_cells: "nope" });
    assert.equal(k.cycle, "hc5-1", "a blank tag must not replace a good one");
    assert.equal(k.cells, JSON.stringify([["3D", "reclaim"], ["1D", "break"]]), "a malformed table keeps the last good one");
  });
  await atest("the published market_holidays table is adopted, and nothing after it is skipped (2026-12-22)", async () => {
    // The days the exchange is shut all day (config.MARKET_HOLIDAYS as
    // bot_rules.json publishes it): the time-stop countdown rolls past them.
    // Read through the SHIPPED loader, with the keys it adopts after the
    // table in the same file, so a fault in the adoption cannot cost them.
    const table = { asx: { "2026-12-25": "Christmas Day" }, nasdaq: { "2026-12-25": "Christmas Day" } };
    const r = await rctx.load({ market_holidays: table, cycle_tag: "hc5-2" });
    assert.equal(r.holidays, JSON.stringify(table), "the published closure table is not the one in force");
    assert.equal(r.cycle, "hc5-2", "the keys read after the table were skipped");
    for (const bad of [null, "2026-12-25", ["2026-12-25"], 7]) {
      const k = await rctx.load({ market_holidays: bad, cycle_tag: "hc5-3" });
      assert.equal(k.holidays, JSON.stringify(table), `a malformed table (${JSON.stringify(bad)}) must keep the last good one`);
      assert.equal(k.cycle, "hc5-3");
    }
    const none = await rctx.load({ max_open_total: 60 });
    assert.equal(none.holidays, JSON.stringify(table), "an older rules file without the key keeps the last good table");
  });
  await atest("the published rules_exits are adopted IN PLACE and drift-logged (NEXT100 #9)", async () => {
    // (the context's arrays are another realm's: compare copies made here)
    const ref = rctx.exitsRef, fallback = [...ref];
    try {
      rctxWarns.length = 0;
      const same = await rctx.load({ rules_exits: fallback.slice() });
      assert.deepEqual([...same.exits], fallback);
      assert.equal(rctxWarns.length, 0, "a list equal to the fallback is not drift");
      const r = await rctx.load({ rules_exits: [...fallback, " D14 "] });
      assert.deepEqual([...r.exits], [...fallback, "d14"], "the published list is not the list in force");
      assert.strictEqual(rctx.exitsRef, ref, "adopted IN PLACE: every reader keeps the same array");
      assert.deepEqual([...ref], [...fallback, "d14"]);
      assert.ok(rctxWarns.some((w) => w[1] && w[1].rules_exits), "a drifted fallback must say so");
      for (const bad of [[], "stop", [1], [" "], null]) {
        rctx.resetExits();
        const k = await rctx.load({ rules_exits: bad });
        assert.deepEqual([...k.exits], fallback, `a malformed list (${JSON.stringify(bad)}) must keep the fallback`);
      }
      const none = await rctx.load({ max_open_total: 60 });
      assert.deepEqual([...none.exits], fallback, "an older rules file without the key keeps the fallback");
    } finally { rctx.resetExits(); }
  });

  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();

