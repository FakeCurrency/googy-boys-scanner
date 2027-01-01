#!/usr/bin/env node
/* Tests for public/js/stalled.js — the stalled-position decision surface.
 *
 * The surface exists to show, read-only, exactly the cohort the stale probe
 * (scanner/broker/vivek_run._stale_probe) has already stamped `stale_pinged`.
 * These tests pin the three things that matter:
 *
 *   1. The cohort is the ENGINE's, not this file's — a row is listed iff it is
 *      open and carries the stamp. No threshold lives here.
 *   2. The numbers are honest: day arithmetic in the book's own calendar,
 *      summary R/dollars/slots from the rows and rules as published.
 *   3. It has exactly ONE write path (POST /api/close, journal_type=bot),
 *      it takes two clicks, and nothing in the file can trigger it alone.
 *
 * Runs the REAL functions, sliced out of the shipped file at load time rather
 * than re-typed here (house pattern — a mirrored copy drifts in step with the
 * bug it is supposed to catch). Run with: node test/stalled.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); console.log(`  ✓  ${name}`); passed++; }
  catch (e) {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("stalled.test.js"));
    console.error(`  ✗  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  }
}
function suite(name) { console.log(`\n── ${name} ──`); }

// ── pull the real functions out of the shipped file ──────────────────────────
const SRC_PATH = path.resolve(__dirname, "../public/js/stalled.js");
const SRC = fs.readFileSync(SRC_PATH, "utf8");

// Ask the PARSER where each definition ends rather than matching an end
// marker: an arrow body full of `return {...};` has many plausible `;`
// terminators, and only the parser knows which one closes the expression
// (the house pattern from test/escaping.test.js's extractConst).
function sliceConst(name) {
  const at = SRC.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `stalled.js no longer defines "${name}" — was it renamed?`);
  const start = SRC.indexOf("=", at) + 1;
  for (let i = SRC.indexOf(";", start); i > 0 && i - start < 8000; i = SRC.indexOf(";", i + 1)) {
    const candidate = SRC.slice(start, i).trim();
    try {
      new Function(`return (${candidate});`); // parse-only
      return `const ${name} = ${candidate};`;
    } catch (_) { /* unbalanced — keep walking */ }
  }
  assert.fail(`could not slice "${name}" out of stalled.js`);
}

// Same-realm sandbox (new Function, not vm) per the Tier 5 note: a vm context
// is a separate realm and cross-realm deepStrictEqual fails on Array.prototype.
const NAMES = ["esc", "stalledRows", "daysBetween", "dayWord", "boughtDay", "bookDay", "journalStop", "journalDay", "framing", "isAsx",
               "summarize", "fmtR", "money", "MKT", "riskClause", "slotsClause", "closePrice",
               "fmtPx", "tipFor", "closeCell", "sectorTag", "rowHTML", "pickHTML"];
const body = NAMES.map(sliceConst).join("\n") +
  `\nreturn { ${NAMES.join(", ")} };`;
const { esc, stalledRows, daysBetween, bookDay, journalStop, journalDay, framing, summarize, fmtR, riskClause, slotsClause,
        closePrice, fmtPx, closeCell, rowHTML, pickHTML } = new Function(body)();

// CODE-only view of the shipped file. Every ban below asks whether stalled.js
// DOES something, and a plain substring cannot answer that here: the reasoning
// for each ban is written into the source beside it, so the header's promise
// "no localStorage" contains the string "localStorage", and the note explaining
// why journal_type must never be "swing" contains "swing". A naive `includes`
// reads the justification as the offence — the exact trap the workflow tests
// hit (CLAUDE.md, Tier 3). Ask about code, read code.
const CODE = SRC.split("\n")
  .filter((l) => { const t = l.trim(); return t && !t.startsWith("//") && !t.startsWith("*") && !t.startsWith("/*"); })
  .join("\n");

const row = (over) => Object.assign({
  symbol: "GLBE", market: "nasdaq", direction: "long", status: "open",
  entry_date: "2026-07-09", stale_pinged: "2026-07-28",
  unreal_r: 0.172, risk_usd: 1830.93, grade: "A+", tp1_hit: false,
}, over || {});

// ── 1. the cohort is the engine's ────────────────────────────────────────────
suite("cohort — the stamp is the whole definition");

test("only open rows carrying stale_pinged are listed", () => {
  const book = { open: [
    row(),
    row({ symbol: "MOVING", stale_pinged: undefined }),
    row({ symbol: "CLOSED", status: "closed" }),
    null,
  ] };
  assert.deepEqual(stalledRows(book).map((p) => p.symbol), ["GLBE"]);
});

test("no threshold lives in this file — a stamp is listed regardless of R or age", () => {
  // A row the probe stamped yesterday at +0.49R and one it stamped months ago
  // at -0.49R are both the engine's cohort. The surface must not re-filter.
  const book = { open: [
    row({ symbol: "FRESH", stale_pinged: "2026-08-01", unreal_r: 0.49 }),
    row({ symbol: "OLD", stale_pinged: "2026-05-01", unreal_r: -0.49 }),
  ] };
  assert.equal(stalledRows(book).length, 2);
});

test("an empty or absent book yields an empty cohort, never a throw", () => {
  assert.deepEqual(stalledRows({}), []);
  assert.deepEqual(stalledRows(null), []);
  assert.deepEqual(stalledRows({ open: null }), []);
});

// ── 2. the numbers ───────────────────────────────────────────────────────────
suite("day arithmetic — the book's calendar, not the browser's");

test("held and mark-age are whole days between ISO dates", () => {
  assert.equal(daysBetween("2026-07-09", "2026-08-01"), 23);
  assert.equal(daysBetween("2026-07-28", "2026-08-01"), 4);
  assert.equal(daysBetween("2026-08-01", "2026-08-01"), 0);
});

test("an unparseable date is null, not NaN", () => {
  // NaN propagates through comparisons as false and would sort rows
  // unpredictably; null renders as an em-dash.
  assert.equal(daysBetween(null, "2026-08-01"), null);
  assert.equal(daysBetween("garbage", "2026-08-01"), null);
});

test("the day is the book's own updated_day when it carries one", () => {
  assert.equal(bookDay({ summary: { updated_day: "2026-08-01" } }), "2026-08-01");
  // Fallback only when the book cannot say: shape must be an ISO date.
  assert.match(bookDay({}), /^\d{4}-\d{2}-\d{2}$/);
});

suite("summary — R, dollars, slots");

const BOOK = { open: [
  row(), row({ symbol: "AXON", unreal_r: -0.259, risk_usd: 1836.94 }),
  row({ symbol: "HELD", stale_pinged: undefined }),
] };
const RULES = { max_open_total: 30, max_hold_days: 28, account_equity: 150000 };

test("combined R and dollars-at-risk sum over the stalled rows only", () => {
  const s = summarize(stalledRows(BOOK), BOOK, RULES);
  assert.equal(s.n, 2);
  assert.ok(Math.abs(s.totalR - (0.172 - 0.259)) < 1e-9, String(s.totalR));
  assert.ok(Math.abs(s.riskUsd - (1830.93 + 1836.94)) < 1e-9, String(s.riskUsd));
  assert.ok(Math.abs(s.riskPct - 100 * s.riskUsd / 150000) < 1e-9, String(s.riskPct));
});

test("slots blocked are counted against the GLOBAL cap from bot_rules", () => {
  const s = summarize(stalledRows(BOOK), BOOK, RULES);
  assert.equal(s.maxOpen, 30);
  assert.equal(s.open, 3);
  assert.equal(s.free, 27);
  assert.equal(s.atCap, false);
});

test("a full book says so, and never that the quiet trades hold the only places", () => {
  const open = Array.from({ length: 30 }, (_, i) => row({ symbol: "S" + i, stale_pinged: i < 8 ? "2026-07-28" : undefined }));
  const s = summarize(stalledRows({ open }), { open }, RULES);
  assert.equal(s.atCap, true);
  assert.equal(s.free, 0);
  const clause = slotsClause(s);
  // "occupying 8 of 30 book slots — book FULL" until 25 Dec 2026
  assert.equal(clause.replace(/<[^>]*>/g, ""), "they take 8 of the 30 places, and the rest are full");
  assert.ok(!/A\+|slot/.test(clause), "the bot takes A and A+ since 2026-09-21 — the places are the book's");
  // 22 of the 30 rows here are not stalled, and any of them frees its slot
  // when the rules close it (29 of 81 rules closes since 2 Nov were never
  // stamped; five of the 17 time stops due by 29 Dec 2026 were not in the list).
  assert.ok(!/\bonly\b|can come from/.test(clause), "the strip claims these are the only slots again: " + clause);
  assert.ok(/<b>full<\/b>$/.test(clause), "the line ends at full: " + clause);
  // with room left it says how much
  const part = summarize(stalledRows(BOOK), BOOK, RULES);
  assert.equal(slotsClause(part).replace(/<[^>]*>/g, ""), "they take 2 of the 30 places, and 27 are free");
});

test("the dollars are named for what they add up: at risk WHEN THEY WERE BOUGHT, never now", () => {
  // 22 Dec 2026: the line said "US$6,966 at risk", which is risk_usd, what each
  // whole position stood to lose at its first stop. Eight of the 25 rows were
  // past TP1 with the stop at or above entry, and US$1,884 of it was theirs.
  const plain = (s) => riskClause(s).replace(/<[^>]*>/g, "");
  const fresh = row({ risk_usd: 200, entry: 10, stop: 9, units: 200, booked_pct: 0 });
  const runner = { risk_usd: 300, entry: 10, stop: 11, units: 300, booked_pct: 0.75, tp1_hit: true };
  const s = summarize([fresh, row(runner)], { open: [] }, RULES);
  assert.equal(s.riskUsd, 500, "the sum is each trade's opening risk, a runner's included");
  assert.equal(plain(s), "US$500 at risk at their first stops (0.3% of the starting account)");
  const mixed = [fresh, row(Object.assign({ market: "asx" }, runner))];
  assert.equal(plain(summarize(mixed, { open: [] }, RULES, { rate: 0.7, caption: "AUDUSD 0.7000 (22 Dec)" })),
    "US$410 at risk at their first stops (0.3% of the starting account) · ASX ones at AUDUSD 0.7000 (22 Dec)");
  assert.equal(plain(summarize(mixed, { open: [] }, RULES, null)), "US$200 + A$300 at risk at their first stops");
});

suite("currencies — A$ and US$ are never added at face value (REFINE200 #190)");

const MIXED = { open: [
  row({ symbol: "NIC", market: "asx", risk_usd: 300 }),
  row({ symbol: "AXON", market: "nasdaq", risk_usd: 200 }),
] };

test("ASX risk is converted at fx.js's AUD/USD before it is summed, with the rate + date caption ON SCREEN", () => {
  const fx = { rate: 0.7, caption: "AUDUSD 0.7000 (2 Dec)" };
  const s = summarize(stalledRows(MIXED), MIXED, RULES, fx);
  assert.ok(Math.abs(s.riskUsd - (200 + 300 * 0.7)) < 1e-9, String(s.riskUsd));
  assert.ok(Math.abs(s.riskPct - 100 * 410 / 150000) < 1e-9, String(s.riskPct));
  const c = riskClause(s);
  assert.ok(c.includes("US$410"), c);
  // Visible, not only a hover title: strip the tags and the caption is still there.
  const visible = c.replace(/<[^>]*>/g, "");
  assert.ok(visible.includes("ASX ones at AUDUSD 0.7000 (2 Dec)"), "the rate and its date must be on screen: " + visible);
  const stale = riskClause(summarize(stalledRows(MIXED), MIXED, RULES,
    { rate: 0.6637, caption: "AUDUSD 0.6637 (27 Nov, stale)" }));
  assert.ok(stale.replace(/<[^>]*>/g, "").includes("(27 Nov, stale)"), "a stale rate must say so: " + stale);
  const noAud = riskClause(summarize(stalledRows(BOOK), BOOK, RULES, fx));
  assert.ok(!/ASX ones at/.test(noAud), "no ASX row = nothing converted = no caption: " + noAud);
});

test("without a rate the two currencies are reported apart, and no equity share is claimed", () => {
  const s = summarize(stalledRows(MIXED), MIXED, RULES, null);
  assert.equal(s.riskUsd, null);
  assert.equal(s.riskPct, null);
  const c = riskClause(s);
  assert.ok(c.includes("US$200") && c.includes("A$300"), c);
  assert.ok(!c.includes("$500"), "the face-value sum is back: " + c);
});

test("a book with no ASX row needs no rate at all", () => {
  const s = summarize(stalledRows(BOOK), BOOK, RULES, null);
  assert.ok(s.riskUsd > 0 && s.riskPct != null);
});

test("the strip reads the rate through fx.js (window.VivekFx), the ONE reader the journal uses", () => {
  assert.ok(/window\.VivekFx\.load\(\)/.test(CODE), "stalled.js no longer reads the rate through VivekFx.load()");
  assert.ok(/window\.VivekFx\.fxCaption\(f\)/.test(CODE), "the caption is not fx.js's own");
  assert.ok(!/data\/fx\.json/.test(CODE), "stalled.js fetches fx.json itself again (no sanity band, no last-good)");
  assert.ok(/how\(host, got\[0\], got\[1\], got\[2\]\)/.test(CODE), "the rate never reaches the render");
});

test("an insane rate never reaches the strip: fx.js's band rejects it and the caption says fallback", () => {
  // The reviewer's case: fx.json {audusd: 5}. stalled.js used to convert A$
  // risk at 5x; through fx.js it gets the band-checked pick instead.
  const FXSRC = fs.readFileSync(path.join(__dirname, "..", "public", "js", "fx.js"), "utf8");
  const win = {};
  new Function("window", "localStorage", "fetch", FXSRC)(win, { getItem: () => null, setItem() {} }, () => Promise.reject(new Error("x")));
  const pick = win.VivekFx.fxPick({ audusd: 5, generated_at: new Date().toISOString() }, null, Date.now());
  const s = summarize(stalledRows(MIXED), MIXED, RULES, { rate: pick.rate, caption: win.VivekFx.fxCaption(pick) });
  assert.ok(Math.abs(s.riskUsd - (200 + 300 * win.VivekFx.FX_AUDUSD_FALLBACK)) < 1e-9, String(s.riskUsd));
  assert.ok(/fallback/.test(riskClause(s)), riskClause(s));
});

test("missing rules degrade the summary, never break it", () => {
  const s = summarize(stalledRows(BOOK), BOOK, null);
  assert.equal(s.maxOpen, null);
  assert.equal(s.riskPct, null);
  assert.ok(!slotsClause(s).includes("null"), slotsClause(s));
});

test("a NaN or missing unreal_r contributes zero, not NaN, to the totals", () => {
  // A NaN in a sum makes every later comparison false — the Tier 4 lesson.
  const b = { open: [row({ unreal_r: NaN, risk_usd: undefined })] };
  const s = summarize(stalledRows(b), b, RULES);
  assert.ok(isFinite(s.totalR) && s.totalR === 0, String(s.totalR));
  assert.ok(isFinite(s.riskUsd) && s.riskUsd === 0, String(s.riskUsd));
});

// ── 3. the framing ───────────────────────────────────────────────────────────
suite("time limit — what closes the row, by the rules (headed \"Your call\" until UI100 #55, then \"Status\")");

test("a trade before its first target names the days it has left", () => {
  // Day 29 is the first the engine closes on (vivek_run: held > max_hold),
  // so 23 days held is 6 days out, not 5 (2026-11-02).
  const f = framing(row(), 23, 28);
  assert.equal(f.kind, "timed");
  assert.equal(f.label, "6 days left");
  assert.equal(f.detail, "It has not reached its first target, so the bot sells it on the first trading day after day 28, which is in 6 days, unless its stop or first target comes first.");
});

test("day 28 is the last day held, not the time-stop day", () => {
  // held == max_hold does not close (the engine needs MORE than 28 days);
  // the strip used to say "due" here, a day early.
  const f = framing(row(), 28, 28);
  assert.equal(f.kind, "timed");
  assert.equal(f.label, "1 day left");
  assert.equal(framing(row(), 29, 28).kind, "due");
});

test("a trade past the hold limit is out of time, and goes at the next check in market hours", () => {
  const f = framing(row(), 30, 28);
  assert.equal(f.kind, "due");
  assert.equal(f.label, "out of time");
  assert.equal(f.detail, "It has not reached its first target and its 28 days are up, so the bot sells it at the next check while the market is open.");
});

test("a runner past TP1 has no time-stop, and says what does close it: its trailing stop, the targets only sell parts", () => {
  const f = framing(row({ tp1_hit: true }), 33, 28);
  assert.equal(f.kind, "runner");
  assert.equal(f.label, "no time limit");
  assert.equal(f.detail, "It has reached its first target, so it has no time limit. Any targets left sell more of it, and its raised stop closes the rest.");
});

test("no row points at a hand close: the owner ended those on 14 Oct 2026, and the rules close every one", () => {
  // The strip said "a manual close is the only thing that frees this slot" on
  // 8 rows and "or close it in the book now to free the slot" on the other 17.
  for (const f of [framing(row(), 23, 28), framing(row(), 28, 28), framing(row(), 30, 28), framing(row({ tp1_hit: true }), 33, 28)]) {
    assert.ok(!/manual|by hand|close it in the book|free(s)? (the|this) slot|keep it|no auto-exit/i.test(f.label + " " + f.detail),
      f.label + " / " + f.detail);
  }
  const tag = /class="st-tag" title="([^"]*)"/.exec(SRC);
  assert.ok(tag, "the quiet-trades tag lost its tooltip");
  assert.ok(/the bot closes these trades by its own rules, at the stop or when the time limit runs out \(\$\{maxHold\} days\)\./.test(tag[1]), tag[1]);
});

test("the framing never claims an action was or will be taken by this surface", () => {
  for (const f of [framing(row(), 23, 28), framing(row({ tp1_hit: true }), 33, 28)]) {
    assert.ok(!/\b(closed|closing now|will close|I will)\b/i.test(f.label + " " + f.detail),
      f.label + " / " + f.detail);
  }
});

// ── 3b. the time-stop day is the journal's ───────────────────────────────────
suite("the time-stop day is journal.js's: weekends and shut days roll (owner, 2026-12-22)");

// The strip counted plain calendar days to day 29 from the book's UTC day. On
// an exchange closure the engine books nothing (owner: "stop the bot trading
// on days the market's shut"), so the strip read "time-stop due ... (due now)"
// for rows the engine was holding to the next session, against the open table
// above it. It now asks journal.js (window.VivekJournal.timeStopOf, the
// browser's one definition) and hands in the rules it read itself. The REAL
// journal function is sliced out of the shipped file below, and the shared
// case table (tests/fixtures/time_stop_cases.json: time_stop_due, a real
// run_market and the journal's own countdown read it too) is run through the
// strip's row, so the strip cannot name a day the engine would not act on.
const JSRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");
const TABLE = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../tests/fixtures/time_stop_cases.json"), "utf8"));
function jslice(startMarker, endMarker) {
  const a = JSRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — was it renamed?`);
  const b = JSRC.indexOf(endMarker, a + startMarker.length);
  assert.ok(b > a, `could not find the end of "${startMarker}"`);
  return JSRC.slice(a, b + endMarker.length);
}
// journal.js as the page leaves it BEFORE loadBotRules has run: the shipped
// fallbacks, no closure table adopted. Everything the strip needs must
// therefore arrive through the arguments it passes.
const { timeStopOf: journalTimeStopOf, marketDay: journalMarketDay } = new Function(
  jslice("const _fmtMemo = new Map();", "const NF = (loc, o) => _memoFmt(Intl.NumberFormat, \"n\", loc, o);") + "\n"
  + jslice("const MARKET_TZ =", ";\n") + "\n"
  + jslice("let MAX_HOLD_DAYS =", ";\n") + "\n"
  + jslice("let HOLIDAYS =", ";\n") + "\n"
  + jslice("const STOCK_TYPES =", ";\n") + "\n"
  + jslice("const NONCRYPTO =", ";\n") + "\n"
  + jslice("function isCryptoTrade(t) {", "\n  }") + "\n"
  + jslice("function marketOf(t) {", "\n  }") + "\n"
  + jslice("function marketDay(mkt, ms) {", "\n  }") + "\n"
  + jslice("function holidayOf(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
  + jslice("function noSession(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
  + jslice("function timeStopOf(t, ms, hold = MAX_HOLD_DAYS, table = HOLIDAYS) {", "\n  }") + "\n"
  + "return { timeStopOf, marketDay };")();
// Run `fn` with the journal on the page (or, with null, without it).
function withJournal(api, fn) {
  const had = Object.prototype.hasOwnProperty.call(globalThis, "window"), old = globalThis.window;
  if (api === null) delete globalThis.window; else globalThis.window = { VivekJournal: api };
  try { return fn(); } finally { if (had) globalThis.window = old; else delete globalThis.window; }
}
const statusOf = (html) => {
  const m = /<span class="st-call" title="([^"]*)">([^<]*)<\/span>/.exec(html);
  assert.ok(m, "no time-limit cell in the row");
  return { detail: m[1], label: m[2] };
};
const heldOf = (html) => (/<span class="st-days"[^>]*>\s*<i class="st-held">held <\/i>(\d+) days?<\/span>/.exec(html) || [])[1];
// When the engine last flagged the row: in the tooltip only since 25 Dec 2026.
const flaggedOf = (html) => (/Last noted as quiet (\d+|\?) days? ago\./.exec(html) || [])[1];
const rulesFor = (c) => ({ max_hold_days: c.max_hold, market_holidays: TABLE.holidays });

test("the journal's count wins over the calendar count; without it the old count stands", () => {
  // 29 calendar days held would read "due"; the journal says 3 days (a closure and a weekend ahead)
  const f = framing(row(), 29, 28, 3);
  assert.equal(f.kind, "timed");
  assert.equal(f.label, "3 days left");
  assert.ok(f.detail.includes("which is in 3 days,"), f.detail);
  assert.equal(framing(row(), 26, 28, 0).kind, "due");                 // ... and "due" is the journal's too
  assert.equal(framing(row(), 26, 28, 1).label, "1 day left");
  assert.ok(framing(row(), 26, 28, 1).detail.includes("in 1 day,"));
  for (const none of [null, undefined]) assert.equal(framing(row(), 23, 28, none).label, "6 days left");
  assert.equal(framing(row({ tp1_hit: true }), 33, 28, 0).kind, "runner", "a runner has no time stop to be due");
});

test("the strip asks journal.js with the rules IT read, and copes when journal.js is not there", () => {
  const seen = [];
  const spy = { timeStopOf: (...a) => { seen.push(a); return { left: 4, held: 25 }; } };
  const rules = { max_hold_days: 28, market_holidays: { asx: { "2026-12-25": "Christmas Day" } } };
  withJournal(spy, () => {
    assert.deepEqual(journalStop(row(), rules, 123), { left: 4, held: 25 });
    assert.deepEqual(seen.pop(), [row(), 123, 28, rules.market_holidays]);
    journalStop(row(), null, 5);                                       // the rules file failed to load:
    assert.deepEqual(seen.pop(), [row(), 5, undefined, undefined]);    // journal.js's own adopted values
    journalStop(row(), { max_hold_days: "28", market_holidays: ["2026-12-25"] }, 5);
    assert.deepEqual(seen.pop(), [row(), 5, undefined, undefined], "a malformed rules file must not be handed on");
    journalStop(row(), { max_hold_days: 0, market_holidays: {} }, 5);
    assert.deepEqual(seen.pop(), [row(), 5, 0, {}], "a hold of 0 (the rule switched off) is a real value");
    for (const bad of [Infinity, -Infinity, NaN]) {
      journalStop(row(), { max_hold_days: bad }, 5);
      assert.equal(seen.pop()[2], undefined, `a hold of ${bad} is not a number of days`);
    }
  });
  withJournal(null, () => assert.equal(journalStop(row(), rules, 123), undefined));
  withJournal({}, () => assert.equal(journalStop(row(), rules, 123), undefined));
  withJournal({ timeStopOf: () => null }, () => assert.equal(journalStop(row({ tp1_hit: true }), rules, 1), null));
});

test("render hands every row the journal's answer; journal.js loads first and exports it", () => {
  assert.ok(CODE.includes("rowHTML(p, journalDay(p, now) || day, maxHold, journalStop(p, rules, now))"),
    "render no longer passes the journal's time-stop day and the market's own date to the row");
  assert.ok(/\n  window\.VivekJournal = \{ timeStopOf, marketDay \};\n/.test(JSRC), "journal.js no longer exports timeStopOf and marketDay");
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(html.indexOf('src="js/stalled.js?') > html.indexOf('src="js/journal.js?') && html.includes('src="js/journal.js?'),
    "stalled.js must load after journal.js");
});

test("every case in the shared time-stop table: the strip says due exactly when the engine closes", () => {
  let due = 0, counted = 0, shutHeld = 0;
  withJournal({ timeStopOf: journalTimeStopOf }, () => {
    for (const c of TABLE.cases) {
      const pos = row({ symbol: "TSC", market: c.market, entry_date: c.entry_date, tp1_hit: c.tp1_hit });
      for (const r of c.runs) {
        const ms = Date.parse(r.at), marketDate = r.at.slice(0, 10);
        const ts = journalStop(pos, rulesFor(c), ms);
        const html = rowHTML(pos, "2000-01-01", c.max_hold, ts);     // a book day that is plainly wrong: it must not be read
        const got = statusOf(html), where = `${c.name} @ ${r.at}`;
        if (c.tp1_hit) { assert.equal(got.label, "no time limit", where); continue; }
        if (c.due === null) continue;                                 // the rule switched off: no day to name
        assert.equal(heldOf(html), String(r.held), `${where}: days held`);
        const left = Math.round((Date.parse(c.due) - Date.parse(marketDate)) / 864e5);
        if (left <= 0) { assert.equal(got.label, "out of time", where); due++; }
        else { assert.equal(got.label, `${left} day${left === 1 ? "" : "s"} left`, where); counted++; }
        // the engine closes only on a due day, and the strip never says due on a day it cannot
        if (r.closes) assert.equal(got.label, "out of time", `${where}: the engine closes here`);
        if ((TABLE.holidays[c.market] || {})[marketDate]) {
          assert.notEqual(got.label, "out of time", `${where}: nothing is booked on a closure`);
          assert.ok(!/at the next check/.test(got.detail), where);
          shutHeld++;
        }
      }
    }
  });
  assert.ok(due >= 5 && counted >= 10 && shutHeld >= 2, `the table no longer exercises the strip (${due} due, ${counted} counted, ${shutHeld} on a closure)`);
});

test("days held and days flagged are counted to one day: the market's own, not the book's last update", () => {
  // 06:40 Melbourne on Tue 22 Dec: the book was last written on the 21st (its
  // updated_day), and in Sydney it is already the 22nd, day 29 of a row
  // entered on 23 Nov and flagged on the 21st.
  const pos = row({ symbol: "SHL", market: "asx", entry_date: "2026-11-23", stale_pinged: "2026-12-21" });
  const daysOf = (html) => /class="st-days" title="([^"]*)">\s*([^<]*)</.exec(html);
  withJournal({ timeStopOf: journalTimeStopOf }, () => {
    const ts = journalStop(pos, { max_hold_days: 28, market_holidays: TABLE.holidays }, Date.parse("2026-12-21T19:40:00Z"));
    const html = rowHTML(pos, "2026-12-21", 28, ts);
    assert.equal(statusOf(html).label, "out of time");
    const m = daysOf(html);
    assert.equal(m[1], "Bought 29 days ago, on 23 Nov. Last noted as quiet 1 day ago.");
    // the day as Melbourne had it, like the table over the strip: a New York
    // morning is the next day there (HSTM read 26 Nov under a 27 Nov)
    const hstm = Object.assign({}, pos, { symbol: "HSTM", market: "nasdaq", entry_date: "2026-11-26", opened_at: "2026-11-26T15:44:10+00:00" });
    assert.ok(/^Bought \d+ days ago, on 27 Nov\. /.test(daysOf(rowHTML(hstm, "2026-12-21", 28,
      journalStop(hstm, { max_hold_days: 28, market_holidays: TABLE.holidays }, Date.parse("2026-12-21T19:40:00Z"))))[1]));
  });
  // without journal.js both counts fall back to the book's day, together
  withJournal(null, () => {
    const html = rowHTML(pos, "2026-12-21", 28, journalStop(pos, null, 0));
    assert.equal(daysOf(html)[1], "Bought 28 days ago, on 23 Nov. Last noted as quiet 0 days ago.");
  });
  // a row with no flag date says it is not known, whoever counts
  withJournal({ timeStopOf: journalTimeStopOf }, () => {
    const bare = row({ market: "asx", entry_date: "2026-11-23", stale_pinged: "not a date" });
    const html = rowHTML(bare, "2026-12-21", 28, journalStop(bare, { max_hold_days: 28 }, Date.parse("2026-12-21T19:40:00Z")));
    assert.equal(flaggedOf(html), "?", html);
    assert.ok(!/NaN|null|undefined/.test(html), html);
  });
});

test("a runner's row counts its days on the market's own date, like the row beside it", () => {
  // 06:40 Melbourne on Tue 22 Dec: the book's updated_day is still the 21st
  // and in Sydney it is the 22nd. A runner has no time stop, so journal.js
  // hands back no count for it; its held and flagged days used to fall back
  // to the book's day and read a day short of the pre-TP1 row beside it.
  const now = Date.parse("2026-12-21T19:40:00Z");
  const pre = row({ symbol: "TNE", market: "asx", entry_date: "2026-11-25", stale_pinged: "2026-12-18" });
  const run = row({ symbol: "TNERUN", market: "asx", entry_date: "2026-11-25", stale_pinged: "2026-12-18", tp1_hit: true });
  const rules = { max_hold_days: 28, market_holidays: TABLE.holidays };
  const days = (html) => [Number(heldOf(html)), Number(flaggedOf(html))];
  const paint = (pos) => rowHTML(pos, journalDay(pos, now) || "2026-12-21", 28, journalStop(pos, rules, now));
  withJournal({ timeStopOf: journalTimeStopOf, marketDay: journalMarketDay }, () => {
    assert.equal(journalDay(pre, now), "2026-12-22");
    assert.equal(journalDay(row({ market: "ASX" }), now), "2026-12-22", "the book's market key in any case");
    assert.equal(journalDay(row({ market: "nasdaq" }), now), "2026-12-21");        // 14:40 on the 21st in New York
    assert.equal(journalDay(row({ market: "crypto" }), now), "2026-12-21");        // UTC
    assert.deepEqual(days(paint(pre)), [27, 4]);
    assert.deepEqual(days(paint(run)), [27, 4], "the runner read the book's day: a day short of its twin");
    assert.equal(statusOf(paint(run)).label, "no time limit");
  });
  // journal.js absent, an older one without marketDay, or a bad answer: the book's day, as before
  withJournal(null, () => assert.equal(journalDay(run, now), undefined));
  withJournal({ timeStopOf: journalTimeStopOf }, () => {
    assert.equal(journalDay(run, now), undefined);
    assert.deepEqual(days(paint(run)), [26, 3]);
  });
  for (const bad of ["garbage", null, 20261222]) {
    withJournal({ marketDay: () => bad }, () => assert.equal(journalDay(run, now), undefined, String(bad)));
  }
});

test("the four Thanksgiving rows over Christmas 2026: the strip and the engine agree day by day", () => {
  const rules = { max_hold_days: 28, market_holidays: TABLE.holidays };
  const label = (market, iso) => withJournal({ timeStopOf: journalTimeStopOf }, () => {
    const pos = row({ market, entry_date: "2026-11-26" });
    // midday on that date in the market's own zone (the count is the market's calendar, not UTC's)
    const noon = { asx: "T02:00:00Z", nasdaq: "T17:00:00Z", crypto: "T12:00:00Z" }[market];
    return statusOf(rowHTML(pos, iso, 28, journalStop(pos, rules, Date.parse(iso + noon)))).label;
  });
  assert.equal(label("nasdaq", "2026-12-22"), "6 days left");       // Mon 28 Dec, not Fri 25
  assert.equal(label("nasdaq", "2026-12-25"), "3 days left");       // Christmas Day: before, "time-stop due"
  assert.equal(label("nasdaq", "2026-12-28"), "out of time");
  assert.equal(label("asx", "2026-12-25"), "4 days left");          // ... and the ASX's Boxing Day (observed)
  assert.equal(label("asx", "2026-12-28"), "1 day left");
  assert.equal(label("asx", "2026-12-29"), "out of time");
  assert.equal(label("crypto", "2026-12-25"), "out of time");         // a coin has no shut day
  // without journal.js on the page the strip still renders, on calendar days
  withJournal(null, () => {
    const pos = row({ market: "nasdaq", entry_date: "2026-11-26" });
    assert.equal(statusOf(rowHTML(pos, "2026-12-25", 28, journalStop(pos, rules, 0))).label, "out of time");
  });
});

// ── audit 2026-12-02: H5 currency, F2 sub-cent precision, F3 no "-0.00R" ────
suite("audit 2026-12-02 — the close tooltip's currency and precision");

test("H5: an ASX mark is A$, every other market US$ (the riskClause split)", () => {
  assert.equal(fmtPx(19.335, "asx"), "A$19.34");
  assert.equal(fmtPx(19.335, "ASX"), "A$19.34");
  assert.equal(fmtPx(210.25, "nasdaq"), "US$210.25");
  assert.equal(fmtPx(0.5, "crypto"), "US$0.5000");
  const asx = closeCell(row({ symbol: "FPH", market: "asx", last_mark: 33.5 }));
  assert.ok(asx.includes("A$33.50"), asx);
  const us = closeCell(row({ last_mark: 33.5 }));
  assert.ok(us.includes("US$33.50") && !us.includes("A$"), us);
  // The re-armed title (releaseHolds) passes the row's own market too.
  assert.ok(/tipFor\(b\.dataset\.sym, parseFloat\(b\.dataset\.px\), b\.dataset\.mkt\)/.test(SRC),
    "releaseHolds rebuilds the tooltip without the row's market");
});

test("F2: a sub-cent crypto mark keeps four significant figures", () => {
  assert.equal(fmtPx(0.0000091, "crypto"), "US$0.000009100");
  assert.equal(fmtPx(0.0012345, "crypto"), "US$0.001234");
  assert.ok(!/e/i.test(fmtPx(3.2e-9, "crypto")));
});

test("F3: a value that rounds to zero is never printed -0.00R", () => {
  assert.equal(fmtR(-0.001), "+0.00R");
  assert.equal(fmtR(-0.004999), "+0.00R");
  assert.equal(fmtR(-0.005), "-0.01R");
  assert.equal(fmtR(0), "+0.00R");
  assert.equal(fmtR(1.236), "+1.24R");
});

test("every network call is timeout-capped (audit 2026-12-02)", () => {
  const code = CODE.replace(/const fetchT = .*\n/, "");
  // The one bare fetch( left is the POST, and it carries the timeout signal.
  const bare = code.match(/\bfetch\(/g) || [];
  assert.equal(bare.length, 1, "a bare fetch( outside the fetchT helper");
  assert.ok(/fetch\("\/api\/close", \{[\s\S]{0,400}?signal: timeoutSignal\(\)/.test(SRC),
    "the /api/close POST carries no timeout signal");
  // The deadline and its AbortController fallback live in js/util.js.
  assert.ok(/const fetchT = \(url, opts, ms\) => fetch\(url, VivekUtil\.timedInit\(opts, ms \|\| FETCH_TIMEOUT_MS\)\);/.test(SRC) &&
    /const timeoutSignal = \(ms\) => VivekUtil\.timeoutSignal\(ms \|\| FETCH_TIMEOUT_MS\);/.test(SRC),
    "fetchT lost its timeout or its fallback");
  assert.ok(/withTimeout\(VB\.get\(/.test(SRC) && /withTimeout\(VB\.rules\(\)\)/.test(SRC),
    "the shared book/rules reads are uncapped");
  // A timed-out POST may have landed: it is watched, never re-armed.
  assert.ok(/if \(isTimeoutErr\(err\)\) \{[\s\S]{0,400}?watchLanding\(host\)/.test(SRC),
    "a timed-out close no longer goes to the landing watch");
});

// ── 4. the ONE write path, and its guards ────────────────────────────────────
// This surface shipped read-only and no longer is (owner-ruled 2026-08-07): a
// Close button per row. What did NOT change is who decides — nothing in this
// file closes anything on a condition, a timer or a threshold. These tests
// pin that distinction, because it is the only thing standing between "a
// button the owner presses" and "a surface that started trading".
suite("write path — exactly one, owner-initiated, and nothing else");

test("the only endpoint it writes to is /api/close, exactly once", () => {
  const posts = [...SRC.matchAll(/fetch\(\s*"([^"]+)"[\s\S]{0,120}?method:\s*"POST"/g)]
    .map((m) => m[1]);
  assert.deepEqual(posts, ["/api/close"],
    "a second write endpoint appeared, or the close moved: " + JSON.stringify(posts));
  assert.equal((SRC.match(/method:\s*"POST"/g) || []).length, 1, "more than one POST in the file");
});

test("journal_type is hard-coded bot — swing and scalp never appear", () => {
  assert.ok(/journal_type:\s*"bot"/.test(SRC), "the close must name journal_type bot explicitly");
  // A wrong journal_type would silently write the RETIRED localStorage swing
  // or scalp journals instead of the one track record, return a cheerful 202,
  // and leave the row sitting here — the worst possible failure, because it
  // looks like it worked.
  for (const bad of ['"swing"', "'swing'", '"scalp"', "'scalp'"]) {
    assert.ok(!CODE.includes(bad), `stalled.js sends ${bad} — the bot book is the only target`);
  }
});

test("no store writes and no second transport were smuggled in", () => {
  for (const bad of ["localStorage", "sessionStorage", "indexedDB", "XMLHttpRequest",
                     "sendBeacon", "workflow_dispatch", "/api/scan", "/api/journal",
                     "/api/tick", "/api/heartbeat"]) {
    assert.ok(!CODE.includes(bad), `stalled.js contains "${bad}"`);
  }
});

test("it still READS only published artifacts: the book and the rules (the FX rate via fx.js)", () => {
  const urls = [...new Set([...CODE.matchAll(/"(data\/[^"?]+)/g)].map((m) => m[1]))].sort();
  assert.deepEqual(urls, ["data/bot_rules.json", "data/vivek_bot_book.json"]);
});

test("book and rules come from the page's ONE shared read (nav.js VivekBook, REFINE200 #68)", () => {
  assert.ok(/VB\.get\(/.test(CODE) && /VB\.rules\(\)/.test(CODE), "stalled.js no longer uses the shared loader");
  assert.ok(/readBook\(\)\.then\(isBook\),/.test(CODE), "the mount no longer reads the book through readBook()");
  // The landing watcher re-reads the SAME book, FRESH: a ?t= cache-buster
  // (no-store) so a close that landed is seen, not a cached copy.
  assert.ok(/readBook\(tries \+ "_" \+ inFlight\.pending\.size\)/.test(CODE),
    "the landing poll no longer cache-busts the book read");
  assert.ok(/\{ bust \}/.test(CODE) && /no-store/.test(CODE), "the bust path lost its cache bypass");
});

test("N picks become ONE request — the batch IS the concurrency fix", () => {
  // 2026-08-07: six of seven rapid closes were lost because each was its own
  // workflow run and the runs raced each other (mutex eviction + book rebase
  // conflicts). 2026-08-13: nine serial runs proved safe but unusably slow.
  // The batch removes the race by construction: the collision was only ever
  // between RUNS, so N closes ride in one run, one commit, one deploy.
  assert.ok(/closes:\s*entries\.map/.test(SRC), "the POST body no longer carries the closes array");
  assert.ok(/let inFlight = null;/.test(SRC), "the in-flight lock is gone");
  assert.ok(/if \(inFlight\) return;/.test(SRC), "the pick handler no longer refuses mid-flight");
  // While the ONE flight is up, every live button is held — a second batch
  // racing the first is exactly the two-runs collision the batch removed.
  assert.ok(/st-wait/.test(SRC), "the held state is gone");
  // Every terminal path must restore the strip: the two rejection paths
  // re-enable and RESTORE THE PICKS (one rate-limit minute must not cost the
  // whole selection), and the timeout path releases the holds.
  assert.equal((SRC.match(/picked\.set\(e\.mkt/g) || []).length, 2,
    "a rejected batch no longer restores the selection on every failure path");
  assert.ok(/releaseHolds\(host\)/.test(SRC), "nothing releases the held buttons");
});

test("'closed' is only claimed once the BOOK says so, never off the 202", () => {
  // A queued dispatch is not a landed close — that gap is exactly where the
  // six went missing, each one reporting success it never achieved. The batch
  // settles PER ROW: each symbol earns its ✓ by leaving the published book,
  // and a symbol the run did not close honestly times out to "check the book".
  assert.ok(/watchLanding\(host\)/.test(SRC));
  assert.ok(/landed \? "closed ✓"/.test(SRC));
  // In CODE (comments stripped), "closed ✓" may appear in three places, all
  // legitimate: the per-row settle ternary, the all-landed bar line that only
  // renders inside the pending.size === 0 branch (after the book confirmed
  // everything), and the st-foot explainer PROSE describing the rule itself.
  const allLanded = CODE.indexOf("pending.size === 0");
  assert.ok(allLanded > 0, "the all-landed branch is gone");
  // The explainer MOVED into the strip's own tooltip (UI pass 2026-08-18): it
  // was three permanent lines of teaching copy at full contrast in the block
  // that most needs to read as an action list. The words are unchanged, so the
  // phrase this test scrubs travelled with them - from the <p class="st-foot">
  // to the title= on the STALLED tag. The PROPERTY being tested is untouched:
  // nothing may claim "closed" without the book saying so.
  const foot = CODE.indexOf('class="st-tag" title="');
  assert.ok(foot > 0, "the explainer moved out of the tooltip too - where did it go?");
  const footEnd = CODE.indexOf('">', foot);
  const scrubbed = CODE.replace(/landed \? "closed ✓"/, "")
    .replace(CODE.slice(allLanded, CODE.indexOf("return;", allLanded)), "")
    .replace(CODE.slice(foot, footEnd), "");
  assert.ok(!/closed ✓/.test(scrubbed),
    "something claims 'closed' without consulting the book");
  // The poll window must survive the WORST honest case: close_position holds
  // the scan mutex and a scan takes ~13 min, so a healthy batch can sit
  // queued that long. The old 3-minute window read that as failure — the
  // all-waiting screenshot of 2026-08-13 — and flipped healthy closes to
  // "check the book" while they were still queued.
  const ms = SRC.match(/POLL_MS\s*=\s*(\d+)/), tries = SRC.match(/POLL_TRIES\s*=\s*(\d+)/);
  assert.ok(ms && tries, "the poll constants are gone");
  assert.ok(Number(ms[1]) * Number(tries[1]) >= 15 * 60 * 1000,
    "the landing watch gives up before a mutex-queued run can finish (needs >= 15 min)");
});

test("nothing is sent by picking — only the bar's confirm calls send()", () => {
  // The two-act property the old two-click design had, kept across the batch
  // redesign: a row click only toggles a pick (visible, reversible), and the
  // ONE control that sends states the count it is about to close. A single
  // mis-click beside a "time-stop due" chip can pick, never close.
  const rowHandler = SRC.slice(SRC.indexOf('closest("button.st-x")'), SRC.indexOf("paintPicks(host);"));
  assert.ok(!/send\(/.test(rowHandler),
    "the row-button handler can reach send() — a single click may now be closing positions");
  assert.ok(/closest\("button\.st-go"\)/.test(SRC), "the confirm control is gone");
  assert.equal((SRC.match(/send\(host\)/g) || []).length, 1,
    "send() must be reachable from exactly one place: the bar's confirm");
  assert.ok(/Close \$\{n\} now/.test(SRC), "the confirm no longer states the count it will close");
  assert.ok(/key === "Escape"/.test(SRC), "Escape must empty the basket");
});

test("the price is the row's own last_mark, and no mark means no close", () => {
  assert.equal(closePrice({ last_mark: 19.335 }), 19.335);
  // FAIL-CLOSED, every way a mark can be missing or nonsense. Guessing a price
  // here writes a wrong number into the only track record the system has.
  for (const bad of [undefined, null, 0, -1, NaN, Infinity, "19.33", {}]) {
    assert.equal(closePrice({ last_mark: bad }), null, "accepted a bad mark: " + String(bad));
  }
  assert.equal(closePrice(null), null);
  assert.equal(closePrice({}), null);
});

test("the numbers the owner reads before confirming come from the rows themselves", () => {
  // Sub-dollar names need the extra places or a crypto mark reads as $0.00.
  assert.equal(fmtPx(19.335), "US$19.34");
  assert.equal(fmtPx(0.33367), "US$0.3337");
  // The bar's combined R is read back from the RENDERED cells, so the confirm
  // can never disagree with the column sitting beside it.
  assert.ok(/\.st-r/.test(SRC) && /pickedR/.test(SRC),
    "the bar no longer derives its total from the rendered rows");
  // And what is SENT is each row's own data attributes — the same mark its
  // Open R was computed from.
  assert.ok(/px:\s*parseFloat\(btn\.dataset\.px\)/.test(SRC),
    "the pick no longer captures the row's own last mark");
  assert.ok(/price:\s*e\.px/.test(SRC),
    "the POST no longer sends the captured mark as the close price");
});

test("nothing in this file decides to close anything", () => {
  // The whole ruling in one assertion: send() may only be reached from a click
  // handler. No timer, no threshold, no auto-retry may call it.
  const autoSend = /set(Timeout|Interval)\([^)]*\bsend\(/.test(SRC);
  assert.ok(!autoSend, "send() is reachable from a timer — this surface must never close on its own");
  assert.ok(!/if\s*\([^)]*unreal_r[^)]*\)\s*send\(/.test(SRC), "a condition calls send()");
});

test("the ticker opens the chart with the house URL convention", () => {
  assert.ok(/chart\.html\?m=\$\{encodeURIComponent/.test(SRC),
    "the symbol link must follow chart.html?m=<market>&s=<SYM>&mode=vivek");
  assert.ok(/mode=vivek/.test(SRC));
  // Same escaping discipline as every other cell: the href is built from book
  // data, so it is encoded going in and escaped going into the attribute.
  assert.ok(/href="\$\{esc\(href\)\}"/.test(SRC), "the href must be attribute-escaped");
});

test("esc escapes all five breakout characters and is null-safe", () => {
  assert.equal(esc(`&<>"'`), "&amp;&lt;&gt;&quot;&#39;");
  assert.equal(esc(null), "");
});

// ── 5. the page actually loads it ────────────────────────────────────────────
suite("wiring — a surface nobody sees is not a surface");

test("journal.html hosts #stalled-strip and requests stalled.js and stalled.css", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(html.includes('id="stalled-strip"'), "host section missing from journal.html");
  assert.match(html, /js\/stalled\.js\?v=\d+/, "script tag missing or unversioned");
  assert.match(html, /css\/stalled\.css\?v=\d+/, "stylesheet missing or unversioned");
});

test("the Close buttons live ONLY inside a folded 'Emergency close' section (REFINE200 #89)", () => {
  // Owner, 2026-10-14: "I'm no longer going to close anything by hand." The
  // write path stays for emergencies, but the stall rows must read as
  // information, with the controls one deliberate tap away.
  const r = rowHTML(row({ last_mark: 19.3 }), "2026-08-01", 28);
  assert.ok(!/st-x/.test(r), "a Close button is back on the stall row itself");
  assert.ok(/st-x/.test(pickHTML(row({ last_mark: 19.3 }))), "the emergency list lost its Close control");
  assert.ok(/<details class="st-emerg">\s*<summary>Emergency close<\/summary>/.test(CODE),
    "the fold is missing or no longer says plainly what it is");
  assert.ok(!/<details class="st-emerg"[^>]*\bopen\b/.test(CODE), "the emergency fold must ship shut");
  const fold = CODE.slice(CODE.indexOf('<details class="st-emerg">'), CODE.indexOf("</details>"));
  assert.ok(/class="st-bar"/.test(fold), "the confirm bar must sit inside the fold with the picks");
  assert.ok(/ordered\.map\(pickHTML\)/.test(fold), "the picks must render inside the fold");
});

test("the strip folds to ONE line, in words, and ships shut (UI100 #54)", () => {
  // The journal used to open on a 23-row table. The summary is the line; the
  // totals, the rows and the Emergency close fold open on a tap.
  assert.ok(/<details class="st-fold">\s*<summary class="st-head">/.test(CODE),
    "the strip is no longer a fold whose summary is the head line");
  assert.ok(!/<details class="st-fold"[^>]*\bopen\b/.test(CODE), "the stalled fold must ship shut");
  const summary = CODE.slice(CODE.indexOf('<summary class="st-head">'), CODE.indexOf("</summary>", CODE.indexOf('<summary class="st-head">')));
  assert.ok(/\$\{s\.n\}<\/b> quiet trade/.test(summary), "the summary lost the count");
  // no R before anything has said what one is, and that nobody has to act: both
  // test readers of 25 Dec 2026 took the egg timer and the amber edge for a warning
  assert.ok(/open two weeks or more, and only a little up or down\. Nothing to do\./.test(summary) && !/fmtR/.test(summary), summary);
  // Everything else lives inside the fold, after the summary.
  const inner = CODE.slice(CODE.indexOf("</summary>", CODE.indexOf('<summary class="st-head">')));
  // the total is inside, and is what is still HELD: the parts already sold have banked more (+2.58R, +11.38R in all)
  assert.ok(/on what is still held: <b class="[^\n]*">\$\{fmtR\(s\.totalR\)\}<\/b> together\./.test(inner), "the fold lost the combined R");
  for (const part of ['class="st-sum"', 'class="st-rows"', '<details class="st-emerg">'])
    assert.ok(inner.includes(part), `${part} is no longer inside the fold`);
});

test("the column is headed for what it says, not Your call (no hand closes from 2026-10-14)", () => {
  const cols = (CODE.match(/<div class="st-row st-cols">[\s\S]*?<\/div>/) || [""])[0];
  assert.ok(/<span>Time limit<\/span><\/div>$/.test(cols), "the Time limit header is missing: " + cols);
  assert.ok(!/your call/i.test(cols), "'Your call' is back on the column header");
});

test("the host section starts hidden, so a missing file costs nothing", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.match(html, /id="stalled-strip"[^>]*hidden|hidden[^>]*id="stalled-strip"/,
    "the strip must ship hidden and only appear when the book carries a mark");
});

// Nothing else here RUNS render: the tests above call rowHTML with a clock of their own, so a render that
// handed every row the book's day (or any fixed instant) passed them all.
test("the SHIPPED render counts each row on its market's own date, off the wall clock", () => {
  const at = SRC.indexOf("  function render(host, book, rules, fx) {");
  assert.ok(at >= 0, "stalled.js no longer defines render(host, book, rules, fx)");
  const end = SRC.indexOf("\n  }\n", at);
  const render = new Function(NAMES.map(sliceConst).join("\n") + "\n" + SRC.slice(at, end + 4) + "\nreturn render;")();
  const book = { summary: { updated_day: "2026-12-21" }, open: [
    row({ symbol: "ARUN", market: "asx", entry_date: "2026-11-25", stale_pinged: "2026-12-18", tp1_hit: true }),
    row({ symbol: "APRE", market: "asx", entry_date: "2026-11-25", stale_pinged: "2026-12-18" }),
    row({ symbol: "NRUN", market: "nasdaq", entry_date: "2026-11-25", stale_pinged: "2026-12-18", tp1_hit: true }),
    row({ symbol: "CRUN", market: "crypto", entry_date: "2026-11-25", stale_pinged: "2026-12-18", tp1_hit: true })] };
  const rules = { max_hold_days: 28, market_holidays: TABLE.holidays };
  const realNow = Date.now;
  const paintAt = (iso) => {
    const host = { hidden: true, innerHTML: "" };
    Date.now = () => Date.parse(iso);
    try { withJournal({ timeStopOf: journalTimeStopOf, marketDay: journalMarketDay }, () => render(host, book, rules, null)); }
    finally { Date.now = realNow; }
    const out = {};
    for (const m of host.innerHTML.matchAll(/data-row="([^"]+)">([\s\S]*?)<\/div>/g)) {
      out[m[1].split(":").pop()] = [Number(heldOf(m[2])), Number(flaggedOf(m[2]))];
    }
    return out;
  };
  // 06:40 Melbourne, Tue 22 Dec: Sydney is on the 22nd, New York and UTC still on the 21st
  assert.deepEqual(paintAt("2026-12-21T19:40:00Z"), { ARUN: [27, 4], APRE: [27, 4], NRUN: [26, 3], CRUN: [26, 3] });
  // an hour after UTC midnight: crypto has rolled, New York (20:00 on the 21st) has not
  assert.deepEqual(paintAt("2026-12-22T01:00:00Z"), { ARUN: [27, 4], APRE: [27, 4], NRUN: [26, 3], CRUN: [27, 4] });
});

// ── 6. painted again with the page (2026-12-25) ─────────────────────────────
// It was painted once, when the page opened. In a tab left open the R's a person
// read, and the prices the Close buttons sent, were hours old. The browser test
// (section 10 of e2e/smoke) sees it happen with the real 3-minute refresh.
const later = [];
const testLater = (name, fn) => later.push({ name, fn });

test("in use = something picked, on its way, half typed, or the KEYBOARD on a control of its own", () => {
  const at = SRC.indexOf("  function inUse(host) {");
  assert.ok(at >= 0, "stalled.js no longer defines inUse(host)");
  const src = SRC.slice(at, SRC.indexOf("\n  }\n", at) + 4);
  const ask = ({ flight = null, picks = 0, typed = "", on = null, mouse = false } = {}) => {
    const matches = (q) => q === ":focus-visible" && !mouse;
    const box = { tagName: "INPUT", value: typed, matches }, inside = [box, ...["SUMMARY", "BUTTON", "A"].map((tagName) => ({ tagName, matches }))];
    const host = { querySelector: (q) => ({ "#st-close-pass": box }[q]), contains: (el) => inside.includes(el) };
    const el = on === null ? { tagName: "BODY" } : on === "elsewhere" ? { tagName: "INPUT" } : inside.find((x) => x.tagName === on);
    return new Function("inFlight", "picked", "document", src + "\nreturn inUse;")(flight, new Map(Array.from({ length: picks }, (_, i) => [i, 1])), { activeElement: el })(host);
  };
  assert.equal(ask(), false, "nobody is touching it");
  assert.equal(ask({ on: "SUMMARY" }), false, "a fold he opened keeps the focus for as long as the tab stays open");
  assert.equal(ask({ on: "elsewhere" }), false, "typing somewhere else on the page");
  // a mouse leaves the focus on the button it has just un-picked, and on a ticker
  // opened in a new tab: the strip stood still for as long as the tab was open
  for (const on of ["BUTTON", "A"]) assert.equal(ask({ on, mouse: true }), false, on);
  for (const busy of [{ flight: {} }, { picks: 1 }, { typed: "x" }, { on: "INPUT" }, { on: "BUTTON" }, { on: "A" }]) {
    assert.equal(ask(busy), true, JSON.stringify(busy));
  }
});

/* The shipped mount, run with the strip's own functions stubbed. */
async function mounted({ books, used, picks = [], flight = null }) {
  const at = SRC.indexOf('  const host = document.getElementById("stalled-strip");');
  const src = SRC.slice(at, SRC.lastIndexOf("})();"));
  const host = { hidden: false, addEventListener() {}, contains: () => false, querySelector: () => null }, log = [], win = {}, faults = [], picked = new Map(picks.map((k) => [k, 1]));
  let n = 0;
  const readBook = () => { const b = books[Math.min(n++, books.length - 1)]; return b instanceof Error ? Promise.reject(b) : Promise.resolve(b); };
  const draw = (how) => (h, book) => { if (book.breaks) throw new Error("renderer"); log.push(`${how} ${book.name}`); };
  const inUse = used || (() => picked.size > 0);
  new Function("document", "window", "readBook", "readRules", "render", "repaint", "inUse", "report", "inFlight", "picked", "paintPicks", src)(
    { getElementById: () => host, addEventListener() {} }, win, readBook, async () => null, draw("render"), draw("repaint"), inUse, (e) => faults.push(e.message), flight, picked, () => log.push("picks " + [...picked.keys()].join()));
  const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
  await settle();
  return { host, log, faults, picked, reads: () => n, refresh: async () => { await win.VivekStalled.refresh(); await settle(); } };
}
/* A book by name, with these trades open in it. */
const bk = (name, ...open) => ({ name, open: open.map((k) => ({ market: k.split(":")[0], symbol: k.split(":")[1], status: "open" })) });

testLater("a refresh paints the strip again off the newer book", async () => {
  const m = await mounted({ books: [bk("1"), bk("2"), bk("3")] });
  assert.deepEqual(m.log, ["render 1"]);
  await m.refresh(); await m.refresh();
  assert.deepEqual(m.log, ["render 1", "repaint 2", "repaint 3"]);
});

testLater("not while it is in use, a close on its way included, nor if he starts using it while the book is being read", async () => {
  const m = await mounted({ books: [bk("1"), bk("2", "asx:AAA")], picks: ["asx:AAA"] });
  await m.refresh();
  assert.deepEqual([m.log, [...m.picked.keys()]], [["render 1"], ["asx:AAA"]], "his pick stands, nothing is painted");
  const f = await mounted({ books: [bk("1"), bk("2")], flight: {} });
  await f.refresh();
  assert.deepEqual([f.log, f.reads()], [["render 1"], 1], "the landing watch has the strip to itself");
  let busy = false;
  const n = await mounted({ books: [bk("1"), bk("2")], used: () => busy });
  const going = n.refresh(); busy = true; await going;
  assert.deepEqual(n.log, ["render 1"], "read, but he has started since: left alone");
});

testLater("a trade that has closed meanwhile is nobody's pick any more", async () => {
  // Two picked, then "Close all" landed: the strip went on offering both.
  const all = await mounted({ books: [bk("1"), bk("2")], picks: ["asx:AAA", "nasdaq:BBB"] });
  await all.refresh();
  assert.deepEqual([all.log, all.picked.size], [["render 1", "repaint 2"], 0]);
  const one = await mounted({ books: [bk("1"), bk("2", "nasdaq:AAA", "nasdaq:BBB")], picks: ["asx:AAA", "nasdaq:BBB"] });
  await one.refresh();
  assert.deepEqual(one.log, ["render 1", "picks nasdaq:BBB"], "the same ticker on another market is another trade");
});

testLater("a read that fails keeps what is on screen; a strip that is not on screen is left to the next page load", async () => {
  const m = await mounted({ books: [bk("1"), new Error("offline"), bk("3")] });
  await m.refresh();
  assert.deepEqual([m.log, m.host.hidden], [["render 1"], false]);
  await m.refresh();
  assert.deepEqual(m.log, ["render 1", "repaint 3"]);
  const gone = await mounted({ books: [new Error("offline"), bk("2")] });
  assert.equal(gone.host.hidden, true);
  await gone.refresh();
  assert.deepEqual([gone.log, gone.host.hidden], [[], true]);
});

testLater("an answer that is not a book is a failed read, not a book with no quiet trades: strip and picks stay", async () => {
  for (const odd of [{}, null, [], { open: null }, "a page"]) {
    const m = await mounted({ books: [bk("1"), odd, bk("3", "asx:AAA")], picks: ["asx:AAA"], used: () => false });
    await m.refresh();
    assert.deepEqual([m.log, m.picked.size, m.host.hidden], [["render 1"], 1, false], JSON.stringify(odd));
    await m.refresh();
    assert.deepEqual(m.log, ["render 1", "repaint 3"]);
  }
});

testLater("a fault in the painting is reported, never swallowed by the refresh", async () => {
  const m = await mounted({ books: [bk("1"), { ...bk("2"), breaks: true }] });
  await m.refresh();
  assert.deepEqual([m.faults, m.host.hidden], [["renderer"], true]);
});

// ── 7. one ticker quiet on two markets (2026-12-25) ─────────────────────────
// CCP is a company on the ASX and another one on NASDAQ. The strip went by the
// ticker alone: with both quiet, picking the NASDAQ one showed the ASX one's R,
// the ASX one's button wore the mark, and the wait for the NASDAQ one went on for
// 16 minutes after it had closed. So the WHOLE shipped file runs here, on just
// enough of a page to press its buttons: the HTML it writes is read into elements,
// and whatever it looks for is looked for in them. The tests read what is on
// screen, never the names underneath it.
const plain = (s) => s.replace(/&(amp|lt|gt|quot|#39);/g, (_, c) => ({ amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'" }[c]));
class El {
  constructor(tag, attrs) {
    const at = Object.fromEntries([...attrs.matchAll(/([\w-]+)(?:="([^"]*)")?/g)].map((m) => [m[1], plain(m[2] || "")]));
    const cls = new Set((at.class || "").split(/\s+/).filter(Boolean));
    Object.assign(this, { tagName: tag.toUpperCase(), at, cls, up: null, kids: [], heard: {}, value: "", title: at.title || "",
      hidden: "hidden" in at, disabled: "disabled" in at, open: "open" in at,
      dataset: Object.fromEntries(Object.keys(at).filter((k) => k.startsWith("data-")).map((k) => [k.slice(5), at[k]])),
      classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)),
        contains: (c) => cls.has(c), toggle: (c, on) => { if (on) cls.add(c); else cls.delete(c); } } });
  }
  get textContent() { return this.kids.map((k) => (k instanceof El ? k.textContent : k)).join(""); }
  set textContent(v) { this.kids = [String(v)]; }
  set innerHTML(html) {
    let el = this;
    this.kids = [];
    for (const [, shut, tag, attrs, text] of html.matchAll(/<!--[\s\S]*?-->|<\/(\w+)>|<(\w+)((?:[^>"]|"[^"]*")*)>|([^<]+)/g)) {
      if (shut) { assert.equal(el.tagName, shut.toUpperCase(), "a tag is closed out of turn"); el = el.up; }
      else if (tag) { const kid = new El(tag, attrs); kid.up = el; el.kids.push(kid); if (tag !== "input") el = kid; }
      else if (text) el.kids.push(plain(text));
    }
    assert.equal(el, this, "a tag is left open");
  }
  /* tag, .class, #id and [name="value"], run together; a space = somewhere inside */
  matches(sel) {
    const parts = sel.trim().split(/\s+/);
    const is = (el, part) => part.match(/\[[^\]]+\]|[.#]?[\w-]+/g).every((t) => {
      const attr = /^\[([\w-]+)="([^"]*)"\]$/.exec(t);
      return attr ? el.at[attr[1]] === attr[2] : t[0] === "." ? el.cls.has(t.slice(1)) : t[0] === "#" ? el.at.id === t.slice(1) : el.tagName === t.toUpperCase();
    });
    if (!is(this, parts.pop())) return false;
    for (let el = this.up; parts.length; el = el.up) { if (!el) return false; if (is(el, parts[parts.length - 1])) parts.pop(); }
    return true;
  }
  querySelectorAll(sel) { return this.kids.flatMap((k) => (k instanceof El ? [...(k.matches(sel) ? [k] : []), ...k.querySelectorAll(sel)] : [])); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { for (let el = this; el; el = el.up) if (el.matches(sel)) return el; return null; }
  contains(el) { for (; el; el = el.up) if (el === this) return true; return false; }
  remove() { this.up.kids.splice(this.up.kids.indexOf(this), 1); }
  insertAdjacentHTML(where, html) {
    assert.equal(where, "afterbegin");
    const head = new El("div", ""); head.innerHTML = html;
    head.kids.forEach((k) => { if (k instanceof El) k.up = this; });
    this.kids.unshift(...head.kids);
  }
  focus() {}
  addEventListener(type, fn) { this.heard[type] = fn; }
}

/* The strip off a book with these trades open in it. A trade is called what the
 * screen calls it, "CCP NASDAQ"; time passes only when a test says so. */
async function strip(open) {
  const host = new El("section", "hidden"), win = {}, sent = [], timers = [];
  let now = 0, reply = 202;
  const answer = (status, body) => { const text = JSON.stringify(body); return Promise.resolve({ ok: status < 300, status, json: async () => JSON.parse(text) }); };
  const fetch = (url, init) => {
    if (url !== "/api/close") return answer(200, url.startsWith("data/vivek_bot_book.json") ? { open, closed: [], summary: { updated_day: "2026-08-01" } } : {});
    sent.push(JSON.parse(init.body).closes);
    return reply instanceof Error ? Promise.reject(reply) : answer(reply, reply < 300 ? { ok: true } : { ok: false, wrong_password: true, message: "That is not the password." });
  };
  new Function("document", "window", "fetch", "setTimeout", SRC)(
    { getElementById: () => host, addEventListener() {}, activeElement: null }, win, fetch, (fn, ms) => timers.push({ fn, at: now + ms }));
  const settle = async () => { for (let i = 0; i < 8; i++) await new Promise((r) => setImmediate(r)); };
  const words = (el) => el.textContent.replace(/\s+/g, " ").trim();
  const name = (el) => `${words(el.querySelector("b"))} ${words(el.querySelector("em"))}`;
  const click = (el) => host.heard.click({ target: el });
  await settle();
  return {
    sent,
    rows: () => host.querySelectorAll(".st-rows .st-row").filter((r) => !r.cls.has("st-cols")).map((r) => `${name(r)} ${words(r.querySelector(".st-r"))}`),
    buttons: () => Object.fromEntries(host.querySelectorAll(".st-pick-row").map((r) => [name(r), words(r.querySelector(".st-x"))])),
    live: () => host.querySelectorAll(".st-pick-row").filter((r) => !r.querySelector(".st-x").disabled).map(name),
    bar: () => words(host.querySelector(".st-bar")),
    press: (who) => click(host.querySelectorAll(".st-pick-row").find((r) => name(r) === who).querySelector(".st-x")),
    close: async () => { host.querySelector("#st-close-pass").value = "open sesame"; click(host.querySelector(".st-go")); await settle(); },
    reply: (r) => { reply = r; },
    book: (rows) => { open = rows; },
    refresh: async () => { await win.VivekStalled.refresh(); await settle(); },
    wait: async (ms) => {
      const end = now + ms;
      for (let t; (t = timers.filter((x) => x.at <= end).sort((a, b) => a.at - b.at)[0]);) { timers.splice(timers.indexOf(t), 1); now = t.at; t.fn(); await settle(); }
      now = end;
    },
  };
}
const ASX = row({ symbol: "CCP", market: "asx", unreal_r: 0.1, last_mark: 13.77 }), NASDAQ = row({ symbol: "CCP", market: "nasdaq", unreal_r: -0.4, last_mark: 21.5 });
const OTHER = row({ symbol: "PMV", market: "asx", unreal_r: 0.25, last_mark: 13.74 });
const LOOK = 10000;      // the strip looks at the book this often while a close is on its way

testLater("one ticker quiet on two markets: the bar adds up the ones picked, not the ones they share a ticker with", async () => {
  const p = await strip([ASX, NASDAQ, OTHER]);
  assert.deepEqual(p.rows(), ["CCP ASX +0.10R", "CCP NASDAQ -0.40R", "PMV ASX +0.25R"]);
  p.press("CCP NASDAQ");
  assert.match(p.bar(), /^1 picked, -0\.40R together\./);
  p.press("CCP ASX");
  assert.match(p.bar(), /^2 picked, -0\.30R together\./);
  p.press("CCP NASDAQ");
  assert.match(p.bar(), /^1 picked, \+0\.10R together\./);
  assert.deepEqual(p.buttons(), { "CCP ASX": "✓ picked", "CCP NASDAQ": "Close", "PMV ASX": "Close" });
});

testLater("... the one sent wears the mark, and is ticked off when IT has left the book, though the other one is still in it", async () => {
  const p = await strip([ASX, NASDAQ, OTHER]);
  p.press("CCP NASDAQ"); await p.close();
  assert.deepEqual(p.sent, [[{ symbol: "CCP", market: "nasdaq", direction: "long", price: 21.5 }]]);
  assert.deepEqual(p.buttons(), { "CCP ASX": "waiting…", "CCP NASDAQ": "queued…", "PMV ASX": "waiting…" });
  await p.wait(LOOK);
  assert.match(p.bar(), /\(0 of 1 so far\)/, "both are still open: nothing has closed yet");
  p.book([ASX, OTHER]); await p.wait(LOOK);
  assert.match(p.bar(), /^all 1 closed ✓/);
  assert.deepEqual(p.buttons(), { "CCP ASX": "Close", "CCP NASDAQ": "closed ✓", "PMV ASX": "Close" });
  await p.wait(1000);
  assert.deepEqual(p.rows(), ["CCP ASX +0.10R", "PMV ASX +0.25R"]);
  p.press("CCP ASX");
  assert.match(p.bar(), /^1 picked, \+0\.10R together\./, "the ASX one is as it was, and can still be picked");
});

testLater("... both on their way are two closes, each waited for and ticked off on its own", async () => {
  const p = await strip([ASX, NASDAQ, OTHER]);
  p.press("CCP ASX"); p.press("CCP NASDAQ"); await p.close();
  assert.deepEqual(p.sent[0].map((c) => c.market), ["asx", "nasdaq"]);
  assert.match(p.bar(), /\(0 of 2 so far\)/);
  assert.deepEqual(p.buttons(), { "CCP ASX": "queued…", "CCP NASDAQ": "queued…", "PMV ASX": "waiting…" });
  p.book([NASDAQ, OTHER]); await p.wait(LOOK);
  assert.match(p.bar(), /\(1 of 2 so far\)/);
  assert.deepEqual(p.buttons(), { "CCP ASX": "closed ✓", "CCP NASDAQ": "queued…", "PMV ASX": "waiting…" });
  p.book([OTHER]); await p.wait(LOOK);
  assert.match(p.bar(), /^all 2 closed ✓/);
  assert.deepEqual(p.buttons(), { "CCP ASX": "closed ✓", "CCP NASDAQ": "closed ✓", "PMV ASX": "Close" });
});

testLater("... one that never closes gets 'check the book' on its own button, and keeps it through a refresh for as long as it is open", async () => {
  const p = await strip([ASX, NASDAQ, OTHER]);
  p.press("CCP NASDAQ"); await p.close();
  await p.wait(17 * 60 * 1000);
  const left = { "CCP ASX": "Close", "CCP NASDAQ": "check the book", "PMV ASX": "Close" };
  assert.deepEqual(p.buttons(), left);
  p.book([{ ...ASX, unreal_r: 0.2 }, { ...NASDAQ, unreal_r: -0.3 }, OTHER]); await p.refresh();
  assert.deepEqual([p.rows(), p.buttons()], [["CCP ASX +0.20R", "CCP NASDAQ -0.30R", "PMV ASX +0.25R"], left]);
  p.book([ASX, OTHER]); await p.refresh();
  assert.deepEqual(p.buttons(), { "CCP ASX": "Close", "PMV ASX": "Close" }, "closed after all: its mark is not handed on");
});

// ── 8. a button that has its answer keeps it (2026-12-25) ───────────────────
// A close that never landed leaves its button off, reading "check the book", until
// the page is loaded again or the trade has left the book. Picking any other trade
// wrote "Close" over it, and a later close that was refused made it a live button.
const ANSWERED = { "CCP ASX": "closed ✓", "CCP NASDAQ": "check the book" };
/* Three quiet trades: one close has landed, one never did, and one is untouched. */
async function answered() {
  const p = await strip([ASX, NASDAQ, OTHER]);
  p.press("CCP ASX"); await p.close(); p.book([NASDAQ, OTHER]); await p.wait(LOOK);
  p.press("CCP NASDAQ"); await p.close(); await p.wait(17 * 60 * 1000);
  assert.deepEqual([p.buttons(), p.live()], [{ ...ANSWERED, "PMV ASX": "Close" }, ["PMV ASX"]]);
  return p;
}

testLater("'check the book' and 'closed ✓' stand whatever is done to another trade: picked, put back, closed", async () => {
  const p = await answered();
  for (const word of ["✓ picked", "Close", "✓ picked"]) {
    p.press("PMV ASX");
    assert.deepEqual([p.buttons(), p.live()], [{ ...ANSWERED, "PMV ASX": word }, ["PMV ASX"]]);
  }
  await p.close();
  assert.deepEqual([p.buttons(), p.live()], [{ ...ANSWERED, "PMV ASX": "queued…" }, []]);
  p.book([NASDAQ]); await p.wait(LOOK);
  assert.deepEqual([p.buttons(), p.live()], [{ ...ANSWERED, "PMV ASX": "closed ✓" }, []]);
});

testLater("... and another close that is refused, or never gets there, does not make them buttons to press again", async () => {
  for (const [reply, said] of [[403, "That is not the password."], [new TypeError("Failed to fetch"), "Could not reach /api/close. Check the connection and try again."]]) {
    const p = await answered();
    p.press("PMV ASX"); p.reply(reply); await p.close();
    assert.deepEqual([p.buttons(), p.live()], [{ ...ANSWERED, "PMV ASX": "✓ picked" }, ["PMV ASX"]], said);
    p.press("CCP NASDAQ"); p.press("CCP ASX");
    assert.ok(p.bar().startsWith(said + " 1 picked, +0.25R together."), p.bar());
  }
});

// ─────────────────────────────── summary ─────────────────────────────────────
(async () => {
  for (const { name, fn } of later) {
    try { await fn(); console.log(`  ✓  ${name}`); passed++; }
    catch (e) { console.error(`  ✗  ${name}\n     ${e.message}`); failed++; }
  }
  console.log(`\n${"─".repeat(48)}`);
  if (failed) {
    console.error(`FAILED  ${failed} test(s) failed, ${passed} passed`);
    process.exit(1);
  } else {
    console.log(`ALL ${passed} tests passed`);
  }
})();
