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
  + "this.sortState = () => ({ ...openSort });"
  + "this.resetSort = () => { openSort = { key: 'opened', dir: -1 }; painted = []; };"
  + "this.painted = () => painted.slice();",
  ctx);
const { stats, byExit, openedMs, cmpNullLast, rfmt } = ctx;
const { openMetric, sortedOpen, setOpenSort, scanPrice, sortState, resetSort, painted } = ctx;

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
  assert.ok(/Max drawdown \(R\)/.test(SRC), "the card no longer labels the drawdown as R");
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
    + slice("let openSort = {", "the default order */ }") + "\n"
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
  assert.ok(!/openSort[\s\S]{0,200}localStorage|localStorage[^\n]*sort/i.test(CODE),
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
  const i = SRC.indexOf("setInterval(async () => {");
  assert.ok(i >= 0, "the refresh interval is gone");
  const body = SRC.slice(i, SRC.indexOf("}, 180000);", i));
  // `true` = a FRESH read through the shared loader (REFINE200 #68): without
  // it the refresh would be handed the page's first, memoised copy for ever.
  assert.ok(/loadBotRules\(true\)/.test(body), "the refresh no longer re-reads the rules fresh");
  assert.ok(/loadBot\(true\)/.test(body), "the refresh no longer re-reads the book fresh");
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
  const cctx = vm.createContext({ console, ELS: els, MK: el });
  vm.runInContext(
    `let botTried = ${tried}, botLoadErr = ${JSON.stringify(err)};\n`
    + `const state = { bot: { open: ${JSON.stringify(open)}, closed: ${JSON.stringify(closed)} } };\n`
    + "const $ = (s) => ELS[s] || null;\n"
    + "const document = { createElement: (t) => MK(t) };\n"
    + "let MAX_OPEN = 60, SECTOR_CAP = 6, LIVE_CYCLE = 'hc4-3';\n"
    + "let CAPACITY = { time_stops_due: [['2026-12-23', 1], ['2026-12-24', 6]],"
    + " sector_load: { nasdaq: { 'health care': 6, financials: 4 }, asx: { financials: 5 } } };\n"
    + slice("const esc = (s) =>", ";\n") + "\n"
    + slice("const STOCK_TYPES = ", ";\n") + "\n" + slice("const NONCRYPTO = ", ";\n") + "\n"
    + slice("function isCryptoTrade(t) {", "\n  }") + "\n" + slice("function marketOf(t) {", "\n  }") + "\n"
    + slice("const fmtDue = (iso) => {", "\n  };") + "\n"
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
  assert.ok(!/slots|free|full|Sector load/.test(all()), all());
  // an older journal.html without the line: paintCapacity makes it, blank too
  const old = capacityCtx({ tried: false, shipped: false });
  assert.equal(old.line.textContent, "\u00a0");
  assert.equal(old.line.id, "bot-capacity");
});

test("once the book is read the line and the fold say what the book holds", () => {
  const full = capacityCtx({ tried: true, open: sixty });
  assert.ok(full.line.textContent.startsWith("60 of 60 slots · full. Slots free as time stops fall due (each market's own date): Wed 23 Dec (1) · Thu 24 Dec (6)"), full.line.textContent);
  assert.equal(full.line.hidden, false);
  // hc4-3's first trade was bought on 23 Dec 2026 (OPRA) and the line went on promising it, one row above
  const promise = /hc4-3 takes its first trade in the first free slot\.$/;
  assert.ok(promise.test(full.line.textContent), "no trade of the live cycle yet: the next free slot is its first");
  for (const has of [{ open: [...sixty.slice(1), { symbol: "OPRA", market: "nasdaq", cycle: "hc4-3" }] },
    { open: sixty, closed: [{ symbol: "OPRA", market: "nasdaq", cycle: "hc4-3" }] }]) {
    const { line } = capacityCtx({ tried: true, ...has });
    assert.ok(/60 of 60 slots · full\..* unless a stop or TP1 comes first\.$/.test(line.textContent), line.textContent);
  }
  assert.ok(full.fold && full.fold.hidden === false, "no sector fold over a book that loaded");
  assert.equal(full.fold.querySelector("summary").textContent, "Sector load (GICS, 6 per sector per market) · 1 full");
  assert.ok(/health care 6\/6/.test(full.fold.querySelector(".jr-sec-body").innerHTML));
  // a book that loaded and is EMPTY really has every slot free
  const empty = capacityCtx({ tried: true });
  assert.equal(empty.line.textContent, "60 of 60 slots free.");
  assert.ok(empty.fold && empty.fold.hidden === false);
});

test("a first load that failed states no slot count and no sector load beside the error", () => {
  const { line, fold, all } = capacityCtx({ tried: true, err: "HTTP 500" });
  assert.equal(line.textContent, "", `a count was printed over a book that never loaded: "${line.textContent}"`);
  assert.equal(line.hidden, true, "the blank placeholder outlived the load");
  assert.equal(fold, null);
  assert.ok(!/slots|Sector load/.test(all()), all());
  // the same test paintLoadFailure applies: the error AND nothing in hand
  assert.ok(slice("function paintLoadFailure() {", "\n  }").includes("const failed = !!botLoadErr && !state.bot.open.length && !state.bot.closed.length;"));
  assert.ok(slice("function paintCapacity(open) {", "\n  }").includes("const failed = !!botLoadErr && !open.length && !((state.bot || {}).closed || []).length;"),
    "paintCapacity no longer reads a failed first load the way paintLoadFailure does");
});

test("a failed REFRESH keeps the last good book, and with it the line and the fold (TOP100 #29)", () => {
  const { line, fold } = capacityCtx({ tried: true, err: "timed out", open: sixty });
  assert.ok(line.textContent.startsWith("60 of 60 slots · full."), line.textContent);
  assert.ok(fold && fold.hidden === false);
  // ... and a book with only closed trades in hand is still a book that loaded
  const closedOnly = capacityCtx({ tried: true, err: "timed out", closed: [{ symbol: "A" }] });
  assert.equal(closedOnly.line.textContent, "60 of 60 slots free.");
});

test("journal.html ships the slots line as a blank, between the title and the table", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(/<div class="jr-cap-line" id="bot-capacity">&nbsp;<\/div>\s*<div class="jr-table-wrap" id="bot-open">/.test(html),
    "the line is no longer in the page from the first byte: made at the first paint, it pushes 'Loading…' down a line");
  assert.equal(html.split('id="bot-capacity"').length - 1, 1);
  // where paintCapacity would have put it: straight after the section's title
  assert.ok(/<div class="jr-section-title">Open positions[^\n]*<\/div>\s*(?:<!--[\s\S]*?-->\s*)?<div class="jr-cap-line" id="bot-capacity">/.test(html));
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
  const m = /\.jr-closed-wrap \.jr-symlink::before\s*\{([^}]*)\}/.exec(phone);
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
  assert.equal(rules[1][0], ".jr-closed-wrap", "the second rule must name the closed list, never .jr-cardable (the open table is one too)");
  const top = (body) => -Number((/(?:^|;|\s)top:\s*(-?\d+)px/.exec(body) || [0, 0])[1]);
  assert.ok(top(rules[0][1]) <= 11, `the open card has 10px over its ticker: ${top(rules[0][1])}px above reaches into the card above`);
  // ... and the classes mean what the rule assumes: the closed table sits in
  // .jr-closed-wrap, the open table does not.
  assert.ok(SRC.includes('`<div class="jr-closed-wrap">` +\n      `<table class="jr-table jr-cardable">'), "closedRows no longer wraps its table in .jr-closed-wrap");
  assert.ok(SRC.includes('`<table class="jr-table jr-cardable jr-open-tbl">'), "the open table lost its own class");
  assert.equal(SRC.split('class="jr-closed-wrap"').length - 1, 1, "another list now sits in .jr-closed-wrap: re-measure its chart link");
});

test("the P&L headline reserves its filled height at every width up to 1023px (review, 22 Dec)", () => {
  // The headline is on screen before the book lands, so any height it gains
  // when filled shoves the page down. With the cycle mix in its sub-line
  // (finding #38) that line is ~430px long and wraps at far more widths than
  // the two old reserves (<=420, 421-680) covered: measured that day, the page
  // jumped 42px on a 430px phone and 31px on a 768px tablet. Each band below
  // was measured filled in a browser (the figures are in journal.css); this
  // pins that the bands are still there, still meet, and still hold their
  // layout from the first paint.
  const band = (q) => mediaBodies(new RegExp(`^@media ${q.replace(/[()]/g, "\\$&")}\\s*$`));
  const minH = (body) => Number((/\.jr-pnl\s*\{[^}]*min-height:\s*(\d+)px/.exec(body) || [0, 0])[1]);
  const ownRow = (body, sel) => new RegExp(`${sel.replace(/[.]/g, "\\.")}\\s*\\{[^}]*flex-basis:\\s*100%`).test(body);
  const phone = band("(max-width: 500px)"), mid = band("(min-width: 501px) and (max-width: 600px)"),
    wide = band("(min-width: 601px) and (max-width: 1023px)");
  assert.ok(phone && mid && wide, "a reserve band is gone, or its edges moved: re-measure the headline at every width");
  assert.deepEqual([minH(phone), minH(mid), minH(wide)], [129, 87, 101]);
  for (const [name, body] of [["phone", phone], ["mid", mid], ["wide", wide]])
    assert.ok(/\.jr-pnl\s*\{[^}]*align-content:\s*flex-start/.test(body), `${name}: the reserve would centre the placeholder, and it would move when filled`);
  // the stacked phone layout and the wide band's second row exist before the book lands
  assert.ok(/\.jr-pnl-label,\s*\.jr-pnl-sub\s*\{[^}]*flex-basis:\s*100%/.test(phone), "the phone headline no longer stacks label / total / sub from the first paint");
  assert.ok(ownRow(wide, ".jr-pnl-sub"), "from 601 to 1023px the sub-line must take the second row from the first paint");
  assert.ok(!ownRow(mid, ".jr-pnl-sub") && !ownRow(mid, ".jr-pnl-label"), "501-600px keeps the label and the total on one line");
  // no other block still sets a reserve for the headline (the old 421-680 one is gone)
  const reserves = [...JCSS.matchAll(/@media ([^{]*)\{\s*\.jr-pnl\s*\{[^}]*min-height/g)].map((x) => x[1].trim());
  assert.deepEqual(reserves, ["(max-width: 500px)", "(min-width: 501px) and (max-width: 600px)", "(min-width: 601px) and (max-width: 1023px)"]);
  // the empty sub-line still holds its line, or the placeholder is 17px short
  assert.ok(/\.jr-pnl-sub:empty::before\s*\{\s*content:\s*"\\00a0"/.test(JCSS), "the empty sub-line lost its no-break space");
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
  // muted, never an accent: these are notes, not alarms (finding #89)
  const tone = (sel) => (new RegExp(`${sel.replace(/[.>]/g, "\\$&")}\\s*\\{[^}]*?(?:^|;|\\s)color:\\s*var\\((--[a-z0-9-]+)\\)`).exec(JCSS) || [])[1];
  assert.equal(tone(".stat-note"), "--muted");
  assert.equal(tone(".jr-rec-line"), "--muted-2");
  assert.equal(tone(".stats > .jr-rec-empty"), "--muted-2");
});

test("a touch phone prints the open row's high-water under its R", () => {
  // A touch screen has no tooltip; the high-water is a fact about the position
  // (an open +0.1R that has been +1.2R is a different trade).
  const touch = mediaBodies(/max-width: 680px\) and \(hover: none\)/);
  assert.ok(/\.jr-open-tbl td\.jr-ur\[data-note\]::after\s*\{[^}]*content:\s*attr\(data-note\)/.test(touch),
    "the high-water note is hidden on touch phones again");
  assert.ok(/data-label="R"\$\{hw\}/.test(SRC) && /data-note="high-water /.test(SRC),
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

const dctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console });
vm.runInContext(
  "const esc = (s) => String(s);\n"
  + slice("const MECHANICAL_EXITS =", "];\n") + "\n"
  + slice("function deciderSplit(list) {", "\n  }") + "\n"
  + slice("function deciderHTML(list) {", "\n  }") + "\n"
  + slice("function exitMechSplit(list) {", "\n  }") + "\n"
  + slice("function exitMechHTML(list) {", "\n  }") + "\n"
  + slice("function tfSplit(list) {", "\n  }") + "\n"
  + slice("function tfLineHTML(list) {", "\n  }") + "\n"
  + slice("const excursionTip = (t)", "\n  };") + "\n"
  + slice("const wrongFromEntry = (t)", ";\n") + "\n"
  + slice("const wfeMark = (t)", ";\n") + "\n"
  + slice("const REASON_TIP = {", "};\n") + "\n"
  + slice("const reasonTip = (r)", ";\n") + "\n"
  + slice("let TIDE = null", ";\n") + "\n"
  + slice("function stamp(ms) {", "\n  }") + "\n"
  + slice("function tideHTML(t, open) {", "\n  }") + "\n"
  + "this.deciderSplit = deciderSplit; this.deciderHTML = deciderHTML;\n"
  + "this.exitMechSplit = exitMechSplit; this.exitMechHTML = exitMechHTML;\n"
  + "this.tfSplit = tfSplit; this.tfLineHTML = tfLineHTML;\n"
  + "this.wrongFromEntry = wrongFromEntry; this.excursionTip = excursionTip;\n"
  + "this.reasonTip = reasonTip; this.tideHTML = tideHTML;\n"
  + "this.MECHANICAL_EXITS = MECHANICAL_EXITS;\n", dctx);
const { deciderSplit, deciderHTML, exitMechSplit, exitMechHTML, MECHANICAL_EXITS } = dctx;
const { tfSplit, tfLineHTML, wrongFromEntry, excursionTip, reasonTip, tideHTML } = dctx;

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
  // 22 Dec (finding #38, NEXT100 #55): the tiles, the curve and then the
  // Performance fold stopped pooling, so the line and its title say so.
  assert.ok(/the tiles and curve above: rules closes only<\/span>/.test(h), "must say what the tiles and the curve read");
  assert.ok(!/pools? both/.test(h), "nothing on the page pools the two any more: " + h);
  assert.ok(/title="[^"]*rules' closes only[^"]*so does the Performance fold, over every cycle; this list shows every close\./.test(h),
    "the title no longer says what the fold reads and that the closed list shows every close: " + h);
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

const recx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console, Intl, BigInt });
vm.runInContext(
  "let EQUITY = 150000, FX_AUDUSD = 0.66;\n"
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
  + slice("function statCards(host, s, rec) {", "\n  }") + "\n"
  + slice("function recordNote(rec, book, view) {", "\n  }") + "\n"
  + slice("function recordEmpty(view, mix) {", "\n  }") + "\n"
  + "this.REC = { stats, series, viewRecord, statCards, recordNote, recordEmpty, money0, MECHANICAL_EXITS };\n", recx);
const REC = recx.REC;

// What renderSide does with a view, minus the DOM: the tiles' HTML and text.
function recTiles(view) {
  const rec = REC.viewRecord(view);
  const host = { innerHTML: "" };
  REC.statCards(host, REC.stats(rec.rules, view.open.length), rec);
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
    ["Rules closes", "R a trade", "With open rows", "Total R", "Win rate", "Max drawdown (R)"]);
  assert.equal(t.by["Rules closes"].text, "3| · 2 open");
  assert.equal(t.by["R a trade"].text, "-0.17R");
  assert.equal(t.by["Total R"].text, "-0.50R|-$50");
  assert.equal(t.by["Win rate"].text, "33%|1 of 3");
  assert.equal(t.by["Max drawdown (R)"].text, "-2.50R");
});

test("the hand closes are in none of them", () => {
  // Pooled, this book reads +3.00R over 5, +0.60R a trade, 60% wins.
  const t = recTiles(REC_MIXED), all = t.cards.map((c) => c.text).join(" ");
  assert.ok(!/\+3\.00R|\+0\.60R|60%|\+\$300/.test(all), `a pooled figure is on a tile: ${all}`);
  const handOnly = recTiles({ closed: [recClose("d", "manual", 3, "2026-11-15")], open: [] });
  assert.deepEqual(handOnly.cards.map((c) => c.text), ["0| yet · 0 open", "—", "—", "—", "—", "—"],
    "a view with hand closes alone has no rules record to print");
});

test("beside the rules figure: the same closes plus the open rows at their marks, labelled plainly", () => {
  const t = recTiles(REC_MIXED), w = t.by["With open rows"];
  assert.equal(w.text, "+0.16R|at their marks, over 5");
  assert.equal(w.cls, "r-pos");
  assert.equal(t.by["R a trade"].cls, "r-neg", "the two figures can sit on opposite sides of zero, and say so");
  // the title carries the pack's own three decimals, for checking against its printout
  assert.match(w.title, /\+0\.80R over 5 \(3 closes \+ 2 open\) = \+0\.160R a trade\.$/);
  assert.match(w.title, /booked \+ open R/);
  assert.match(t.by["R a trade"].title, /-0\.50R over 3 = -0\.167R a trade\.$/);
  assert.match(t.by["R a trade"].title, /Hand closes are not in it\./);
});

test("the tiles follow the rules-exit list in force, the way loadBotRules adopts it (in place)", () => {
  // config VIVEK_BOT_RULES_EXITS is APPEND-ONLY and arrives through
  // bot_rules.json; a new reason must move the tiles and their title with no
  // edit here (NEXT100 #9).
  const book = { closed: [recClose("a", "stop", -1, "2026-11-10"), recClose("b", "d14", 0.5, "2026-11-12")], open: [] };
  assert.match(recTiles(book).by["R a trade"].title, /closes the rules made \(stop, time, trail, target\) in this view\./);
  assert.equal(recTiles(book).by["Rules closes"].text, "1| · 0 open");
  REC.MECHANICAL_EXITS.push("d14");
  try {
    assert.match(recTiles(book).by["R a trade"].title, /\(stop, time, trail, target, d14\) in this view\./);
    assert.equal(recTiles(book).by["Rules closes"].text, "2| · 0 open");
    assert.equal(recTiles(book).by["R a trade"].text, "-0.25R");
  } finally { REC.MECHANICAL_EXITS.pop(); }
});

test("an ended cycle with no open row says so instead of repeating itself silently", () => {
  const t = recTiles({ closed: REC_MIXED.closed, open: [] });
  assert.equal(t.by["With open rows"].text, "-0.17R|no open rows left");
  assert.equal(t.by["Rules closes"].text, "3| · 0 open");
});

test("open rows and no rules close yet: dashes, never a fake +0.00R, and the open figure still reads", () => {
  const t = recTiles({ closed: [], open: REC_MIXED.open });
  assert.equal(t.by["Rules closes"].text, "0| yet · 2 open");
  assert.deepEqual(["R a trade", "Total R", "Win rate", "Max drawdown (R)"].map((k) => t.by[k].text), ["—", "—", "—", "—"]);
  assert.deepEqual(["R a trade", "Total R", "Win rate", "Max drawdown (R)"].map((k) => t.by[k].cls), ["", "", "", ""],
    "a dash carries no green or red");
  assert.equal(t.by["With open rows"].text, "+0.65R|at their marks, over 2");
  assert.ok(!/\+0\.00R/.test(t.html));
});

test("the win rate rounds as the decision pack's does (half to even), and the tiles are text only", () => {
  // 1 of 8 = 12.5%: Python's round() gives 12, toFixed(0) would print 13.
  const eight = Array.from({ length: 8 }, (_, i) => recClose("w" + i, "stop", i ? -1 : 1, "2026-11-1" + i));
  assert.equal(recTiles({ closed: eight, open: [] }).by["Win rate"].text, "12%|1 of 8");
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

test("under the tiles: the hand closes kept apart, then the whole book's account value", () => {
  const rec = REC.viewRecord(REC_MIXED);
  const note = REC.recordNote(rec, REC_MIXED, "all").replace(/<\/?b>/g, "").replace(/<[^>]+>/g, "|").replace(/\|+/g, "|");
  // every close in the book: (+2 -1 -1.5 +3 +0.5) x $100 = +$300
  assert.equal(note, "|By hand: 2 closes · +3.50R (+$350) · +1.75R a trade, kept apart from the tiles and the curve.|" +
    `Account value ${REC.money0(150300)} from ${REC.money0(150000)}: every close in the book, rules and by hand.|`);
  // ... and the three $ figures reconcile: the curve's close (the rules'
  // -$50) plus the hand closes' +$350 is the account value's +$300.
  const pts = REC.series(rec.rules);
  assert.equal(pts[pts.length - 1].d + REC.stats(rec.hand, 0).totalD, 300);
  const one = REC.recordNote(REC.viewRecord({ closed: [recClose("d", "manual", 3, "2026-11-15", { cycle: "hc4-2" })], open: [] }), REC_MIXED, "hc4-2");
  assert.match(one, /By hand in hc4-2: <b>1<\/b> close · <b>\+3\.00R<\/b> \(\+\$300\) · \+3\.00R a trade,/);
  const none = REC.recordNote(REC.viewRecord({ closed: [recClose("a", "stop", -1, "2026-11-10")], open: [] }), REC_MIXED, "hc4-2");
  assert.match(none, /^<div class="jr-rec-line">By hand in hc4-2: none\.<\/div>/);
});

test("the account value is the WHOLE book whatever the switch shows, and an empty view adds no hand line", () => {
  const empty = REC.recordNote(REC.viewRecord({ closed: [], open: [] }), REC_MIXED, "hc4-3");
  assert.ok(!/By hand/.test(empty), "recordEmpty has already said the view is empty");
  assert.ok(empty.includes(`Account value <b>${REC.money0(150300)}</b> from ${REC.money0(150000)}`), empty);
  assert.ok(!/<button|<a |onclick|data-cyc/.test(empty));
  // a hostile cycle tag cannot reach the page as markup
  assert.ok(!/<img/.test(REC.recordNote(REC.viewRecord(REC_MIXED), REC_MIXED, '<img src=x onerror=1>')));
});

test("a cycle with no row yet says so in words, names what the open rows are, and points at the switch", () => {
  assert.equal(REC.recordEmpty("hc4-3", "50 hc4-2 · 10 hc4-1"),
    `<div class="jr-rec-empty"><b>hc4-3</b> · 0 closes yet, 0 open. The open rows are 50 hc4-2 · 10 hc4-1. ` +
    `Each earlier cycle, and All, is on the switch above.</div>`);
  assert.equal(REC.recordEmpty("hc4-3", ""),
    `<div class="jr-rec-empty"><b>hc4-3</b> · 0 closes yet, 0 open. Each earlier cycle, and All, is on the switch above.</div>`);
  assert.ok(!/<img/.test(REC.recordEmpty("<img src=x>", "<img src=y>")), "the tag and the mix are escaped");
  assert.ok(!/<button|<a |onclick|data-cyc/.test(REC.recordEmpty("hc4-3", "x")), "words only: the switch is the control");
});

test("the page has the note's host under the tiles, and the curve's title says what it draws", () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  const iTiles = html.indexOf('<section class="stats" id="bot-stats"></section>');
  const iNote = html.indexOf('<div class="jr-rec-note" id="bot-rec"></div>');
  const iCurve = html.indexOf('id="bot-equity"');
  assert.ok(iTiles >= 0 && iNote > iTiles && iCurve > iNote, "the record note must sit between the tiles and the curve");
  assert.ok(/Equity curve <span class="muted">\(rules closes · cumulative R · \$\)<\/span>/.test(html),
    "the curve's title no longer says it draws the rules closes");
  // an empty curve names the set it would draw, and an empty closed list its cycle
  assert.ok(SRC.includes("`<div class=\"jr-empty\">No rules closes yet${label ? ` in ${esc(label)}` : \"\"} — the curve appears here.</div>`"));
  assert.ok(SRC.includes("`<div class=\"jr-empty\">No closed trades yet${cycleView === \"all\" ? \"\" : ` in ${esc(cycleView)}`}.</div>`"));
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
  assert.ok(h.includes("stop <b>2</b> (0W–2L)") && h.includes("-4.00R"), `stop bucket: ${h}`);
  assert.ok(h.includes("time <b>1</b> (1W–0L)") && h.includes("+0.50R"), `time bucket: ${h}`);
  assert.ok(h.includes("target <b>1</b>") && h.includes("+2.00R"), `target bucket: ${h}`);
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

test("the excursion tooltip carries high-water and worst, and vanishes without data", () => {
  const tip = excursionTip({ mfe_r: 0.683, mae_r: -0.21 });
  assert.ok(tip.includes("+0.68R") && tip.includes("-0.21R"));
  assert.equal(excursionTip({}), "");
});

test("every mechanism chip has a static definition and none names a live number", () => {
  for (const r of [...MECHANICAL_EXITS, "manual"]) {
    const tip = reasonTip(r);
    assert.ok(tip.length > 10, `${r} needs a definition`);
    assert.ok(!/\d+\.\d+R|[+-]\d+R/.test(tip), `${r} tip must not embed a live figure that can stale: ${tip}`);
  }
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
  assert.ok(h.includes("rules by timeframe:"), h);
  assert.ok(h.includes("1W") && h.includes("1D"));
  assert.ok(h.indexOf("1W") < h.indexOf("1D"), "canonical 1W/3D/1D order");
  assert.ok(h.includes("-1.00R") && h.includes("+0.50R"));
});

test("the timeframe line counts the rules' closes only, and says so", () => {
  // Under All on 22 Dec 2026 it read 1D +2.18R over 28: the owner's 12 hand
  // closes made +9.19R of that, and the rules' own 16 had lost 7.00R.
  const t = (timeframe, exit_reason, realized_r) => ({ status: "closed", timeframe, exit_reason, realized_r });
  const h = tfLineHTML([t("1D", "stop", -1), t("1D", "time", -0.5), t("1D", "manual", 3), t("1D", undefined, 2),
    t("1W", "trail", 0.4), t("1W", "Manual", 5), null]);
  assert.ok(/1W <b>1<\/b> \(1W–0L\) · <b>\+0\.40R<\/b>/.test(h), h);
  assert.ok(/1D <b>2<\/b> \(0W–2L\) · <b>-1\.50R<\/b>/.test(h), h);
  assert.ok(/title="The RULES' closes by ENTRY timeframe[^"]*Hand closes are not in it\."/.test(h), h);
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
  assert.ok(h.includes("~22d") || h.includes("~9d"), `stop bucket median hold missing: ${h}`);
  assert.ok(h.includes("~29d"), `time bucket hold missing: ${h}`);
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

test("the tide line states base, W/L split, the first two shocks, and unpriced rows", () => {
  const open = [{ unreal_r: 1 }, { unreal_r: -0.2 }, { unreal_r: 0.4 }];
  const h = tideHTML(TIDE_FIXTURE, open);
  assert.ok(h.includes("tide check:"), h);
  assert.ok(h.includes("+8.7R") && h.includes("30 longs"));
  assert.ok(h.includes("(2W/1L)"), "the winners/losers split of the same total");
  assert.ok(h.includes("+3.7R") && h.includes("(0 stops)"));
  assert.ok(h.includes("−0.9R") || h.includes("-0.9R"));
  assert.ok(h.includes("2 unpriced rows uncounted"), "skipped rows are named, never hidden");
  assert.ok(h.includes("-8%:"), "the full table rides the tooltip");
});

test("the tide line ends with when its file was made: the counts around it are live", () => {
  // The daily file of 22 Dec 2026 was written at 03:24Z (2:24 pm Melbourne)
  // and read, undated, beside marks nine hours newer.
  const h = tideHTML(Object.assign({ generated_at: "2026-12-22T03:24:29+00:00", book_updated_at: "2026-12-22T03:15:42+00:00" },
    TIDE_FIXTURE), []);
  // \u202f: the narrow space some ICU builds put before am/pm
  assert.ok(/uncounted<\/span> · as of 22 Dec,? 2:24[ \u202f]pm<\/div>$/.test(h), h);
  // no stamp, or one that does not parse: nothing, never "Invalid Date" or a dash
  for (const bad of [undefined, null, "", "soon"]) {
    const g = tideHTML(Object.assign({ generated_at: bad }, TIDE_FIXTURE), []);
    assert.ok(!/as of|Invalid|NaN|—/.test(g.replace(/title="[^"]*"/, "")), `${bad}: ${g}`);
  }
});

test("the tide line is INERT and hides without the artefact", () => {
  const h = tideHTML(TIDE_FIXTURE, []);
  assert.ok(!/<button|<a |href=/.test(h), "no control, no link - reporting, not advice");
  assert.equal(tideHTML(null, []), "");
  assert.equal(tideHTML({ shocks: [], n_long: 0 }, []), "");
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

test("the off-scale tip names BOTH figures and is not the pre-2026-07-28 wording", () => {
  const m = lctx.legacyCell({ sizing_mode: "fixed_notional", notional: 5000 }, "bot");
  assert.ok(m.cls.includes("jr-oldsize"), "same quiet class as the pre-resize cohort");
  assert.ok(m.tip.includes("$5,000") && m.tip.includes("$2,500"), m.tip);
  assert.ok(m.tip.includes("Compare R"), "the tip must say what IS comparable");
  assert.ok(!m.tip.includes("pre-2026-07-28"), "a $5,000 row was not sized under the risk-% rules");
  // ...while a risk-% row keeps the old explanation, which must not claim the
  // current rows are $5,000 any more.
  const old = lctx.legacyCell({ sizing_mode: "risk_pct" }, "bot");
  assert.ok(old.tip.includes("pre-2026-07-28"), old.tip);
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
    assert.ok(m.tip.includes("Held at A$5,000 notional"), m.tip);
    assert.ok(m.tip.includes("position at A$2,500,"), `the PUBLISHED size is A$ on an ASX row too: ${m.tip}`);
    assert.ok(!/[^A]\$\d/.test(m.tip), `a bare $ figure survived on an ASX row: ${m.tip}`);
  }
});

test("a NASDAQ (or crypto) row's off-scale tip keeps a bare $ - its figures ARE US$", () => {
  for (const market of ["nasdaq", "crypto"]) {
    const m = lctx.legacyCell({ market, sizing_mode: "fixed_notional", notional: 5000 }, "bot");
    assert.ok(m.tip.includes("Held at $5,000 notional"), m.tip);
    assert.ok(m.tip.includes("position at $2,500,"), m.tip);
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
  assert.ok(m.tip.includes("not") && m.tip.includes("like-for-like"));
  assert.ok(m.tip.includes("Compare R"), "the tip must say what IS comparable");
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
const w3ctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console });
vm.runInContext(
  slice("const MECHANICAL_EXITS =", "];")
  + "\n" + slice("const W3_TAG =", ";")
  + "\n" + slice("const W3_TARGET =", ";")
  + "\n" + slice("const W3_ENDED =", ";")
  + "\n" + slice("const W3_BAND =", ";")
  + "\nlet LIVE_CYCLE = 'hc4-1';"
  + "\n" + slice("const esc =", "[c]));")
  + "\n" + slice("function w3Readout(d) {", "\n  }")
  + "\n" + slice("const w3Verdict = (x) =>", ");\n")
  + "\n" + slice("function w3Rows(d) {", "\n  }")
  + "\n" + slice("function w3Line(d) {", "\n  }")
  + "\nthis.w3Line = w3Line; this.w3Rows = w3Rows; this.w3Readout = w3Readout;"
  + "\nthis.setCycle = (t) => { LIVE_CYCLE = t; };", w3ctx);
const { w3Line, w3Rows, w3Readout } = w3ctx;
const w3row = (cycle) => (cycle ? { cycle } : {});
const w3close = (o) => Object.assign(
  { cycle: "w3-1", symbol: "SGP", market: "asx", exit_reason: "manual",
    realized_r: -0.077, hold_days: 15, exit_date: "2026-08-18" }, o || {});

test("counts stamped open and stamped closes, and states the /30 target", () => {
  const h = w3Line({ open: [w3row("w3-1"), w3row("w3-1"), w3row()], closed: [w3row("w3-1"), w3row()] });
  assert.ok(h.includes("<b>2</b>"), "stamped-open count wrong");
  assert.ok(h.includes("<b>1/30</b>"), "gated-close count must be stated against the 30-close readout");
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

test("renderSide injects it above the bot stats, and re-render does not duplicate", () => {
  assert.ok(/document\.querySelectorAll\("#bot-w3, #bot-hc"\)\.forEach\(\(el\) => el\.remove\(\)\);/.test(SRC),
    "the remove-before-insert guard is gone - every refresh would stack another line");
  // d0 = the whole book (the cycle switch narrows the stats, never the board)
  assert.ok(/host\.insertAdjacentHTML\("beforebegin", cycleLine\(d0\)\)/.test(SRC),
    "renderSide no longer renders the current-cycle scoreboard");
  assert.ok(/host\.insertAdjacentHTML\("beforebegin", w3Line\(d0\)\)/.test(SRC),
    "renderSide no longer renders the w3 line");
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
  assert.ok(/host\.insertAdjacentHTML\("beforebegin", checkpointLine\(d0\)\)/.test(code),
    "renderSide no longer draws the checkpoint strip");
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
  assert.ok(/Show all \$\{sorted\.length\} closed trades/.test(src),
    "the button must say how many are behind it");
});

test("the reveal toggles in place and never re-renders the table", () => {
  // The tap moves a class and draws nothing. (The 3-minute repaint does draw the
  // list again: that it comes back open is tested on the shipped renderSide in
  // test/journal_checkpoints.test.js.)
  const code = SRC.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  assert.ok(/btn\.closest\("\.jr-closed-wrap"\)\.classList\.toggle\("is-open", open\)/.test(code), "must toggle, not re-render");
  assert.ok(/btn\.setAttribute\("aria-expanded"/.test(code), "state must reach assistive tech");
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
  assert.ok(/class="st-tag" title="/.test(st), "the explainer did not land in the tooltip");
  assert.ok(/stale probe/.test(st), "the words themselves must survive somewhere");
});


// ── w3-1 EXIT EVIDENCE (Session B, 2026-08-19) ──────────────────────────────
// The cycle counts to 30 closes and the count implies the 30 will measure the
// RULESET. At head every gated close is the owner's, so the number is measuring
// hand-timing instead. These pins hold the three properties that make the strip
// worth having: it states the split, it says the zero case in words, and it
// stays inert — a surface that nudged more manual closes would manufacture the
// very confound it exists to report.
suite("w3-1 exit evidence");

test("the headline states WHO closed, not just how many", () => {
  const h = w3Line({
    open: [w3row("w3-1"), w3row("w3-1")],
    closed: [w3close({ symbol: "SGP" }), w3close({ symbol: "XYZ", exit_reason: "stop" })],
  });
  assert.ok(h.includes("<b>2</b> gated open"), "open count missing");
  assert.ok(h.includes("<b>2/30</b>"), "close count missing");
  assert.ok(/<b>1<\/b> by the rules/.test(h), "rules-side count missing");
  assert.ok(/<b>1<\/b> by you/.test(h), "owner-side count missing");
});

test("no closes yet -> the split clause is OMITTED, not printed as two zeros", () => {
  // "0 by the rules · 0 by you" before anything has closed is noise that
  // teaches the eye to skip the line it will later need to read.
  const h = w3Line({ open: [w3row("w3-1")], closed: [] });
  assert.ok(h.includes("<b>0/30</b>"), "the progress must still show");
  assert.ok(!/by the rules/.test(h), "the split clause must not render at zero closes");
});

test("ZERO RULES-SIDE CLOSES IS SAID IN WORDS — the whole reason this exists", () => {
  const h = w3Line({ open: [], closed: [w3close(), w3close({ symbol: "AIA" })] });
  assert.ok(/jr-w3-flag/.test(h), "the zero-rules callout is missing");
  assert.ok(/measures your timing, not the ruleset/.test(h),
    "the callout must name what the sample can and cannot support");
});

test("one rules-side close and the callout goes away", () => {
  const h = w3Line({ open: [], closed: [w3close(), w3close({ exit_reason: "trail" })] });
  assert.ok(!/jr-w3-flag/.test(h), "the callout must not survive a real rules exit");
});

test("an ABSENT exit_reason counts as yours, exactly as deciderSplit reads it", () => {
  // Two readers of the same field must not disagree about a row: a close with
  // no recorded mechanism was not closed by one.
  const rows = w3Rows({ closed: [w3close({ exit_reason: undefined }), w3close({ exit_reason: "" })] });
  assert.deepEqual(rows.map((r) => r.who), ["you", "you"]);
  assert.deepEqual(rows.map((r) => r.path), ["unrecorded", "unrecorded"]);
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

test("the strip says the cycle ENDED and names the current one", () => {
  const h = w3Line({ open: [w3row("w3-1")], closed: [w3close()] });
  assert.ok(/ended 2026-09-21/.test(h), "the strip still reads like a live cycle");
  assert.ok(/hc4-1 is current/.test(h), "the current cycle is not named");
  w3ctx.setCycle("hc5-1");
  try { assert.ok(/hc5-1 is current/.test(w3Line({ open: [w3row("w3-1")], closed: [] })),
    "the current cycle must follow the published tag, not a literal"); }
  finally { w3ctx.setCycle("hc4-1"); }
});

test("below 30 closes there is no readout, only the counter", () => {
  const h = w3Line(w3book(29, () => -0.2));
  assert.equal(w3Readout(w3book(29, () => -0.2)), null);
  assert.ok(/<b>29\/30<\/b>/.test(h) && !/jr-w3-readout/.test(h));
});

test("past 30 closes the counter becomes the readout, measured on the FIRST 30 in exit order", () => {
  // First 30 average -0.20R; the 10 later closes are +1R each, so the all-close
  // average (+0.10R) differs and a readout computed on everything would show.
  const book = w3book(40, (i) => (i < 30 ? -0.2 : 1));
  const shuffled = { open: book.open, closed: book.closed.slice().reverse() };
  const ro = w3Readout(shuffled);
  assert.ok(Math.abs(ro.readout - -0.2) < 1e-9, `readout ${ro.readout} is not the first 30's average`);
  assert.ok(Math.abs(ro.all - ((30 * -0.2 + 10) / 40)) < 1e-9, String(ro.all));
  assert.equal(ro.at, "2026-09-10", "the readout date is the 30th close's exit date");
  const h = w3Line(shuffled);
  assert.ok(!/\/30<\/b> closes/.test(h), "the strip still counts toward a target it passed");
  assert.ok(/<b>40<\/b> closes/.test(h));
  assert.ok(/Readout at 30 closes \(2026-09-10\): <b>-0\.20R<\/b> a trade/.test(h), h);
  assert.ok(/at or past the -0\.05 kill line/.test(h), "the band verdict is missing");
  assert.ok(/All 40 closes to date: \+0\.10R/.test(h), h);
  assert.ok(/the rules' own 10 exits/.test(h), "the rules-only figure is missing");
});

test("the readout is placed against the band in plain words, at every level", () => {
  const at = (r) => w3Line(w3book(30, () => r));
  assert.ok(/below the band \(pess \+0\.056\)\./.test(at(0.0)), at(0.0));
  assert.ok(/inside the band/.test(at(0.08)));
  assert.ok(/at or above the band's mid/.test(at(0.2)));
});

test("the readout is still inert — a result, not an instruction", () => {
  const h = w3Line(w3book(35, () => -0.5));
  assert.ok(!/<button|<a\s|<form|onclick=/i.test(h));
  assert.ok(!/\b(kill it|stop the|you should|switch off)\b/i.test(h), "the readout tells the owner what to do");
});

// ── the current cycle's per-cell scoreboard (REFINE200 #37) ─────────────────
suite("current-cycle scoreboard — per entry cell");

const hcctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console });
vm.runInContext(
  slice("const MECHANICAL_EXITS =", "];")
  + "\n" + slice("const esc =", "[c]));")
  + "\n" + slice("const rcls = (r) =>", ";\n")
  + "\n" + slice("const TF_NAME =", ";\n")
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
  assert.ok(/hc4-1 · current cycle · <b>3<\/b> open · <b>4<\/b> closed · <b>3<\/b> by the rules · <b>1<\/b> by hand/.test(h), h);
  assert.ok(/3-Day reclaim<\/td><td class="num">1<\/td><td class="num">3<\/td>/.test(h), h);
  assert.ok(/-0\.53R/.test(h), "the 3D reclaim rules average (-1.05 / 2) is missing");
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
    assert.ok(/hc5-1 · current cycle/.test(h), h);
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

const tctx = vm.createContext({ DTF: globalThis.DTF, NF: globalThis.NF, console });
vm.runInContext(
  slice("function exitMs(t) {", "\n  }") + "\n"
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
  const txt = tctx.closeStamp({ exit_date: "2026-09-17" });
  assert.ok(/17/.test(txt), txt);
  assert.ok(!/:|AM|PM|04/.test(txt), `an invented time is back on the close: "${txt}"`);
  assert.equal(tctx.closeStamp({}), "—");
});

test("a row that DOES carry closed_at keeps its real time", () => {
  const at = "2026-09-17T05:30:00Z";
  assert.equal(tctx.exitMs({ closed_at: at, exit_date: "2026-09-17" }), Date.parse(at));
  assert.ok(/:/.test(tctx.closeStamp({ closed_at: at })), "a real close time must still be shown");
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
  + "const renderSide = () => {}, renderPnlHeadline = renderSide, renderEdgeCard = renderSide, paintLoadFailure = renderSide,\n"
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
      bars: [...$("#jr-rdist-bars").innerHTML.matchAll(/title="(\d+) trades? closed/g)].map((m) => +m[1]) },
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

test("slippage reads off the stop exits — not '≈none' beside a column of stop breaches", () => {
  const { grid, verdict } = xq(XQ);
  assert.ok(!/≈none/.test(grid), "the stop exits average -1.20R; slippage is not 'none'");
  assert.ok(/Stop slippage<\/span><span class="jr-dg-val neg">-0\.20R avg past plan/.test(grid), grid);
  assert.ok(/Stop exits only \(4, average -1\.20R\)/.test(grid), "the cell must say what it averaged");
  assert.ok(/4 of 17 losers closed more than 0\.05R past −1R \(worst S at -1\.25R\)/.test(verdict), verdict);
  assert.ok(/Stop exits average -1\.20R over 4 — about 0\.20R past plan\. /.test(verdict), verdict);
  assert.ok(!/× the planned 1R/.test(verdict), "the all-losers risk multiple is back");
  // how far, never why: "gap/slippage rather than a rule problem" stood here
  // while the decision pack put about half of it down to waiting for the scan
  assert.ok(!/gap|slippage|rule problem/.test(verdict), "nothing on this card measures why a stop filled late: " + verdict);
});

test("stops that land AT the plan read ≈none, and the verdict agrees", () => {
  // A time stop past -1R is a breach, but it is not slippage: the stop exits
  // themselves average -1.02R, inside the 0.05R noise band.
  const { grid, verdict } = xq([xc("stop", -1.0), xc("stop", -1.02), xc("stop", -1.03),
    xc("time", -1.3), xc("target", 2)]);
  assert.ok(/Stop slippage<\/span><span class="jr-dg-val ">≈none/.test(grid), grid);
  assert.ok(/Stop exits average -1\.02R over 3 — at the plan\./.test(verdict), verdict);
  assert.ok(!/past plan/.test(verdict), "the verdict contradicts the ≈none cell");
});

test("no stop exit yet says so instead of inventing a slippage figure", () => {
  const { grid } = xq([xc("trail", -0.3), xc("time", -0.2), xc("time", -0.1), xc("target", 1.5)]);
  assert.ok(/no stop exits yet/.test(grid), grid);
});

test("losers that had been up are counted by what closed them, and argue for nothing", () => {
  // 22 Dec 2026: "12 losers were up >= +0.5R before stopping - evidence for an
  // earlier break-even move". 5 had stopped; 7 had run out of time.
  const was = (reason, r) => xc(reason, r, { mfe_r: 0.8 });
  const run = (rows) => xq(rows.concat([xc("target", 2)])).verdict;
  const live = [...Array.from({ length: 5 }, () => was("stop", -1)), ...Array.from({ length: 7 }, () => was("time", -0.3))];
  assert.ok(run(live).endsWith(" 12 losers were up +0.5R or more first: 5 closed at the stop, 7 on the time stop."), run(live));
  assert.ok(!/before stopping|break-even|evidence/.test(run(live)), run(live));
  // in the rules' own order whatever order they closed in, and no hand close among them
  assert.ok(run([was("", -0.2), was("time", -0.3), was("Trail", -0.1), was("stop", -1), was("manual", -0.4)])
    .endsWith(" 3 losers were up +0.5R or more first: 1 closed at the stop, 1 on the time stop, 1 on the trailing stop."));
  assert.ok(run([was("time", -0.3), was("time", -0.2), xc("stop", -1)]).endsWith("2 losers were up +0.5R or more first: 2 closed on the time stop."));
  // one is not a pattern: the sentence stays out, as it did
  assert.ok(!/were up/.test(run([was("time", -0.3), xc("stop", -1), xc("stop", -1)])));
  // the tile beside it no longer says they stopped out
  const { grid } = xq(live);
  assert.ok(/title="Losers that had been up \+0\.5R or more at their best"><span class="jr-dg-label">Were green first</.test(grid), grid);
});

test("the Past the stop tile and its sentence name the allowance they count from", () => {
  // 22 Dec 2026: "29 losers closed past the −1R stop" stood under a caption
  // counting 40 at or past −1R. The 29 leaves out anything within SLIP_EPS.
  const eps = Number(/const SLIP_EPS = ([\d.]+);/.exec(SRC)[1]).toFixed(2);
  const book = [xc("stop", -1.04), xc("stop", -1.2), xc("stop", -1), xc("time", 0.1), xc("target", 2)];
  const f = fold(book);
  assert.ok(f.xq.grid.includes(`title="Losers that closed more than ${eps}R past -1R. Anything nearer than that counts as at the stop."`), f.xq.grid);
  assert.ok(/Past the stop<\/span><span class="jr-dg-val neg">1\/3</.test(f.xq.grid), "-1.04R is inside the allowance: " + f.xq.grid);
  assert.ok(f.rdist.note.includes("3 closed at or past −1R"), f.rdist.note);
  assert.ok(f.xq.verdict.includes(`1 of 3 losers closed more than ${eps}R past −1R (worst S at -1.20R).`), f.xq.verdict);
  // none past the allowance: -1.04R is still past -1R, so nothing says "inside" it
  const none = xq([xc("stop", -1.04), xc("stop", -1), xc("time", -0.2), xc("target", 2)]).verdict;
  assert.ok(none.includes(`No loser closed more than ${eps}R past −1R (average -0.75R).`), none);
  assert.ok(!/at or inside|where the plan says/.test(none), none);
});

test("the winners' sentence states the share kept, the tile's own figure, and pushes no rule change", () => {
  // It said the exits "are capturing most of the winners' move" at anything
  // under 0.8R given back, and past that "a wider trail past TP2 may pay".
  const run = (r, peak) => xq([xc("target", r, { mfe_r: peak }), xc("trail", r, { mfe_r: peak }), xc("stop", -1), xc("time", -0.1)]);
  for (const [r, peak, say] of [[0.37, 0.74, "Winners peaked at +0.74R on average and booked +0.37R, 50% of it."],
                                [0.1, 0.8, "Winners peaked at +0.80R on average and booked +0.10R, 13% of it."],
                                [2, 3.2, "Winners peaked at +3.20R on average and booked +2.00R, 63% of it."]]) {
    const x = run(r, peak);
    assert.ok(x.verdict.startsWith(say + " "), x.verdict);
    assert.equal(x.cells.Capture, /(\d+%) of it/.exec(say)[1], "the tile and the sentence must be one figure");
    assert.ok(!/most of|may pay|giving back|wider/.test(x.verdict), x.verdict);
  }
  // a winner with no peak on file: no share to state, and nothing divided by zero
  const flat = run(0.3, 0);
  assert.ok(flat.verdict.startsWith("Winners peaked at +0.00R on average and booked +0.30R. "), flat.verdict);
  assert.ok(!("Capture" in flat.cells));
});

test("the R-distribution caption never approves a book that loses money on average", () => {
  // counts: <=-2, -2..-1, -1..0, 0..1, 1..2, 2..3, >3
  const counts = [0, 19, 49, 37, 3, 2, 1];
  const neg = recx.rdistNote(counts, 111, -0.13);
  assert.equal(neg, "-0.13R a trade on average. 19 closed at or past −1R and 49 between −1R and 0, against 6 winners past +1R: the right tail is not yet paying for the losses.");
  const pos = recx.rdistNote(counts, 111, 0.21);
  assert.ok(/^\+0\.21R a trade on average\. .* — that is the shape the rules are built to produce\.$/.test(pos), "a positive book keeps the approving sentence: " + pos);
  assert.ok(!/built to produce/.test(recx.rdistNote(counts, 111, 0)), "breaking even is not the shape either");
  const unknown = recx.rdistNote(counts, 111);
  assert.ok(!/built to produce|a trade|undefined|NaN/.test(unknown), "no average, no approval: " + unknown);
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
  assert.equal(f.hand, "4 closed by hand are not in here: +0.10R a trade.");
  // R distribution
  assert.equal(f.rdist.sub, "6 rules closes, every cycle");
  assert.deepEqual(f.rdist.bars, [0, 2, 2, 1, 1, 0, 0]);
  assert.equal(f.rdist.note, "-0.10R a trade on average. 2 closed at or past −1R and 2 between −1R and 0, against 1 winner past +1R: the right tail is not yet paying for the losses.");
  // Exit quality
  assert.equal(f.xq.sub, "6 rules closes with excursion marks");
  assert.deepEqual(f.xq.cells, { Winners: "2 · avg +1.10R", "Peak vs booked": "+1.50R → +1.10R", Capture: "73%", Losers: "4 · avg -0.70R",
    "Stop slippage": "-0.10R avg past plan", "Worst loss": "WHC -1.20R", "Past the stop": "1/4", "Were green first": "2/4 ≥ +0.5R" });
  assert.equal(f.xq.verdict, "Winners peaked at +1.50R on average and booked +1.10R, 73% of it. 1 of 4 losers closed more than 0.05R past −1R (worst WHC at -1.20R)."
    + " Stop exits average -1.10R over 2 — about 0.10R past plan. The average loser is -0.70R."
    + " 2 losers were up +0.5R or more first: 2 closed on the time stop.");
  assert.ok(!/hand/i.test(f.xq.grid + f.xq.verdict + f.rdist.note), "a card is still talking about hand closes");
  // the week they all closed in
  assert.deepEqual(f.week.cells, { "Rules closes": "6", "Net R": "-0.60R", "Net $": "-$60", "Win rate": "33%", Best: "AUE +1.80R", Worst: "WHC -1.20R" });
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
    const n = t.by["Rules closes"].text.split("|")[0], [, wins] = /\|(\d+) of/.exec(t.by["Win rate"].text);
    assert.equal(f.rdist.sub, `${n} rules closes, every cycle`, name);
    assert.equal(f.rdist.bars.reduce((a, b) => a + b), +n, `${name}: a close is in no bar`);
    assert.ok(f.rdist.note.startsWith(`${t.by["R a trade"].text} a trade on average. `), `${name}: ${f.rdist.note}`);
    assert.equal(f.xq.sub, `${n} rules closes with excursion marks`, name);
    assert.ok(f.xq.cells.Winners.startsWith(`${wins} · `), `${name}: ${f.xq.cells.Winners}`);
    assert.equal(f.week.cells["Rules closes"], n, name);
    assert.equal(f.week.cells["Net R"], t.by["Total R"].text.split("|")[0], name);
    const under = REC.recordNote(t.rec, book, "all").replace(/<[^>]+>/g, "");
    if (!t.rec.nHand) { assert.equal(f.hand, "", name); assert.ok(under.startsWith("By hand: none."), under); continue; }
    const [, h, avg] = /^By hand: (\d+) closes · .* · (\S+R) a trade/.exec(under);
    assert.equal(f.hand, `${h} closed by hand are not in here: ${avg} a trade.`, name);
  }
});

test("exit quality counts the closes that carry both excursions, and says that is what it counts", () => {
  const f = fold([...FOLD_BOOK, xc("time", -0.1, { mfe_r: null }), xc("time", -0.1, { mae_r: undefined })]);
  assert.equal(f.rdist.sub, "8 rules closes, every cycle");
  assert.equal(f.xq.sub, "6 rules closes with excursion marks");
  assert.equal(f.xq.cells.Losers, "4 · avg -0.70R");
});

test("a reason the rules file adds is a rules close in the fold at the same moment", () => {
  // loadBotRules adopts rules_exits IN PLACE and repaints: no card keeps a list of its own.
  const before = fold(FOLD_BOOK);
  REC.MECHANICAL_EXITS.push("d14");
  try {
    const f = fold(FOLD_BOOK);
    assert.equal(before.rdist.sub, "6 rules closes, every cycle");
    assert.equal(f.rdist.sub, "7 rules closes, every cycle");
    assert.equal(f.xq.sub, "7 rules closes with excursion marks");
    assert.equal(f.week.cells["Rules closes"], "7");
    assert.equal(f.hand, "3 closed by hand are not in here: -0.10R a trade.");
  } finally { REC.MECHANICAL_EXITS.pop(); }
});

test("the fold reads every cycle, whatever the cycle switch shows", () => {
  // Its header says "every cycle" over tiles that follow the switch, and the
  // page opens on the live cycle, which can hold no close at all.
  const tags = ["w3-1", "hc4-1", undefined];
  const book = FOLD_BOOK.map((t, i) => ({ ...t, cycle: tags[i % 3] }));
  try {
    for (const view of ["hc4-3", "w3-1", "all"]) {
      recx.pickView(view);
      assert.deepEqual(fold(book), fold(FOLD_BOOK), view);
      assert.equal(fold(book).rdist.sub, "6 rules closes, every cycle", view);
    }
  } finally { recx.pickView("all"); }
});

test("the line about the hand closes: one, none, and nothing but hand closes", () => {
  assert.equal(fold([...FOLD_RULES, xc("manual", 0.4)]).hand, "1 closed by hand is not in here: +0.40R.");
  assert.equal(fold(FOLD_RULES).hand, "", "a book closed by the rules alone has nothing to add");
  assert.deepEqual(fold([]), { hand: "", week: null, rdist: null, xq: null });
  // a book of hand closes only: no card pretends to a rules record, and the line still finds them
  assert.deepEqual(fold(FOLD_HAND), { hand: "4 closed by hand are not in here: +0.10R a trade.", week: null, rdist: null, xq: null });
  // one rules close is a week, not a distribution
  const one = fold([xc("time", 0.3)]);
  assert.deepEqual([one.week.text, one.rdist, one.xq], ["Rules closes|1|Net R|+0.30R|Net $|+$30|Win rate|100%|Best|S +0.30R", null, null]);
});

test("a week with nothing but hand closes says it had no rules closes, and a mixed week counts the rules' alone", () => {
  const day = (d) => ({ exit_date: d });
  const closed = [xc("time", 0.2, day("2026-11-03")), xc("manual", 1, day("2026-10-28")), xc("manual", 1, day("2026-10-30")),
    xc("stop", -1, day("2026-10-22")), xc("manual", 2, day("2026-10-22"))];
  assert.equal(fold(closed).week.cells["Rules closes"], "1");
  assert.equal(fold(closed, 1).week.text, "No rules closes this week — ‹ pages back through past weeks.");
  assert.deepEqual(fold(closed, 2).week.cells, { "Rules closes": "1", "Net R": "-1.00R", "Net $": "-$100", "Win rate": "0%", Best: "S -1.00R" });
  assert.equal(fold([xc("time", 0.2, day("2026-10-22"))]).week.text, "No rules closes this week yet — ‹ pages back through past weeks.");
});

test("the line sits at the top of the fold, above the cards it speaks for", () => {
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "journal.html"), "utf8");
  const inside = html.slice(html.indexOf('id="jr-perf-fold"'), html.indexOf("</details>", html.indexOf('id="jr-perf-fold"')));
  const at = inside.indexOf('id="jr-perf-hand"');
  assert.ok(at > inside.indexOf("</summary>") && at < inside.indexOf('id="jr-digest"'), "the hand closes left the top of the fold");
  assert.ok(/id="jr-wk-days" title="Rules closes per day/.test(inside), "the day dots are the rules' closes");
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
  assert.equal(e.text, "No setup is ahead yet|Weekly reclaim|-0.14R avg|0% win · 58 rules closes · too few to read: Weekly break (1), Daily break (4)");
  assert.ok(!/working|leaking|Daily reclaim|3-Day/.test(e.html), "a losing best, a dropped setup or a hand close is back: " + e.html);
  assert.ok(/class="jr-ec-r r-neg"/.test(e.html), "a loss is red");
});

test("a setup is called working only when the rules' own closes are above zero", () => {
  const e = edge([...setup("1W", "break", 20, 0.21), ...setup("1W", "reclaim", 25, -0.05), ...setup("1D", "break", 25, -0.31)]);
  assert.equal(e.text, "📈 What's working|Weekly break|+0.21R avg|100% win · 20 rules closes|⚠ leaking: Daily break -0.31R over 25");
  // the owner's winners cannot lift a losing setup over the line, nor to the count
  assert.ok(edge([...setup("1W", "break", 20, -0.2), ...setup("1W", "break", 40, 2, "manual")]).text.startsWith("No setup is ahead yet|Weekly break|-0.20R avg"));
  assert.ok(edge([...setup("1W", "break", 19, 0.5), ...setup("1W", "break", 40, 2, "")]).text.startsWith("Too few closes to read a setup"));
  // an average that prints as +0.00R is not ahead
  assert.ok(edge(setup("1W", "break", 20, 0.004)).text.startsWith("No setup is ahead yet|Weekly break|+0.00R avg"));
});

test("a setup short of the count is too few to read, however well it has done", () => {
  const e = edge([...setup("1W", "reclaim", 3, 2), ...setup("1D", "break", 19, 1.5)]);
  assert.equal(e.text, "Too few closes to read a setup|Weekly reclaim (3), Weekly break (0), Daily break (19) of 20 each");
  assert.ok(!/working|avg/.test(e.text), e.text);
});

test("the count is the System page's own, and the register's first read of a cell", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/system.html"), "utf8");
  const m = /it needs ~(\d+)\s+per cell to mean anything/.exec(html);
  assert.ok(m, "the System page no longer says how many closes this card needs: re-point this pin");
  assert.equal(ectx.CELL_MIN_N, Number(m[1]));
});

test("the setups are the bot's own, live from the rules file, and no rules close in them hides the card", () => {
  assert.equal(edge([...BOOK_NOW, ...setup("3D", "retest", 21, 0.4)], [["1D", "reclaim"], ["3D", "retest"]]).text,
    "📈 What's working|3-Day retest|+0.40R avg|100% win · 21 rules closes · too few to read: Daily reclaim (12)");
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
    setTimeout, Promise, VivekUtil: { keepPlace: () => null },   // a first visit: nothing to put back
    document: { body: { classList: { remove: (c) => classes.delete(c), contains: (c) => classes.has(c) } } },
    loadBotRules: () => { log.asked.push("rules"); return rules.then(() => { log.ruled = true; }); },
    loadScanMeta: async () => { log.asked.push("prices"); }, loadFx: async () => { log.asked.push("fx"); },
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
    assert.deepEqual([...log.asked].sort(), ["book", "fx", "prices", "rules"]);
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

