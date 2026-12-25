#!/usr/bin/env node
/* Stale-mark tests for public/js/journal.js  (TOP100 #24).

   A scan back-fills any ticker Yahoo dropped this run from the last-good frame
   cache, and that cached close is published into `prices` looking exactly like
   a live one. The bot's server-side marks come off the same merged frames, so
   they inherit the risk (only the AGE reaches the page, via the published
   price_age map) — a name Yahoo had not returned in a week was drawing a
   week-old close as its current price, computing an unrealised R off it, and showing nothing at
   all to say so. The number was not so much wrong as not what it claimed to be.

   scanner/data.py refuses a frame past FRAME_CACHE_MAX_AGE_DAYS outright
   (tests/test_data_download.py); everything INSIDE that ceiling is still a past
   close being presented as a live mark, and this file covers the last hop —
   whether the owner can see that when he reads the number.

   Like test/journal_review.test.js, it runs the REAL functions sliced out of
   the shipped file rather than re-typed here. A mirrored copy of a badge
   renderer drifts silently, and a badge that has silently stopped rendering is
   indistinguishable from a mark that was fresh.

   Run with: node test/journal_stale.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let passed = 0, failed = 0;
const pending = [];                       // async tests (the loader): the summary waits for them
function test(name, fn) {
  const ok = () => { console.log(`  ✓  ${name}`); passed++; };
  const bad = (e) => {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("journal_stale.test.js"));
    console.error(`  ✗  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  };
  try {
    const r = fn();
    if (r && typeof r.then === "function") { pending.push(r.then(ok, bad)); return; }
    ok();
  } catch (e) { bad(e); }
}
function suite(name) { console.log(`\n── ${name} ──`); }

// ── pull the real helpers out of the shipped file ────────────────────────────
const SRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");
function slice(startMarker, endMarker) {
  const a = SRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — was it renamed?`);
  const b = SRC.indexOf(endMarker, a);
  assert.ok(b > a, `could not find the end of "${startMarker}"`);
  return SRC.slice(a, b + endMarker.length);
}

const ctx = vm.createContext({});
vm.runInContext(
  "const scanAge = new Map();\n"
  + slice("const ageOf = (key)", ";\n") + "\n"
  + slice("const staleWord = (d)", ";\n") + "\n"
  + "this.scanAge = scanAge; this.ageOf = ageOf; this.staleWord = staleWord;",
  ctx);
const { scanAge, ageOf, staleWord } = ctx;

// ── the sparse convention ────────────────────────────────────────────────────
suite("absent means fresh");

test("an unknown symbol reads as fresh, not as unknown", () => {
  // `price_age` is published SPARSE — a healthy ASX run has ~2,200 marks and
  // every one of them is 0, so writing the zeros would roughly double the slim
  // prices file to say nothing. Absent therefore has to mean fresh, which is
  // also what every reader assumed before this existed: an old cached page
  // that has never heard of price_age keeps working unchanged.
  assert.equal(ageOf("asx:NEVER-SEEN"), 0);
});

test("a recorded age comes back as itself", () => {
  scanAge.set("asx:BGA", 4);
  assert.equal(ageOf("asx:BGA"), 4);
  scanAge.delete("asx:BGA");
});

// ── the badge ────────────────────────────────────────────────────────────────
// markStale (a helper that toggled the badge on a live DOM cell) had no caller
// since the live-quote chain went, 2026-09-21, and was deleted with its pins
// (REFINE200 #94). The bot Now cell re-derives its class from ageOf() on every
// render, and loadScanMeta's scanAge.delete clears an age that went fresh —
// both pinned in "wiring" below, which is where the clearing now lives.
suite("what the owner sees");

test("one day is a day, not days, and it is never called a trading day", () => {
  // price_age is today less the last bar's date (scanner/data.py): on a Monday
  // Friday's price is 3 days old and one trading day old
  assert.equal(staleWord(1), "1 day");
  assert.equal(staleWord(2), "2 days");
});

// ── the wiring, pinned against the source ────────────────────────────────────
// These are source assertions rather than behavioural ones because the code
// they cover lives inside fetch/DOM paths that would cost more to fake than
// they would prove. Each pins a decision that is easy to undo by accident.
suite("wiring");

test("the loader DELETES an age that has gone fresh", () => {
  // The half that makes the clearing test above reachable in real life. Without
  // it, scanAge keeps yesterday's entry for a symbol that is fresh today —
  // because a sparse map cannot express "no longer stale" by omission alone
  // when the map persists across loads.
  assert.ok(SRC.includes("if (a > 0) scanAge.set(k, a); else scanAge.delete(k);"),
            "loadScanMeta no longer clears a stale age when the mark goes fresh");
});

test("there is no live-quote path left to mis-badge", () => {
  // Until 2026-09-21 refreshLive fetched a live quote for the MANUAL side when
  // the scan had no price, and had to pass age 0 for it by construction —
  // reading scanAge for a quote fetched seconds ago badges a genuinely live
  // price. The manual side went with the journal's Me half, and so did that
  // fetch: every mark the page renders now comes from the committed scan, so
  // every mark legitimately carries a scan age. If a live-quote path ever comes
  // back it must pass 0 rather than ageOf(), which is why this pin survives the
  // code it was written for.
  assert.ok(!/function refreshLive/.test(SRC),
            "refreshLive is back — a live quote must pass age 0, never ageOf()");
  assert.ok(!/\bpriceFor\s*\(/.test(SRC),
            "a live per-symbol quote fetch is back on the journal page");
});

test("the P&L headline counts them", () => {
  // The row badge is only seen by someone already looking at that row. The
  // headline is the one number on the page that gets read every time, and a
  // total summed partly from week-old closes should not present itself as
  // today's P&L in silence. ("priced off a stale close" until 25 Dec 2026.)
  // With one, it names it: "1 with an old price" sent all three test readers looking.
  assert.ok(SRC.includes("${fossil.length} with an old price"),
            "the P&L headline no longer reports stale marks");
});

test("the badge and the headline count leave the last session's close alone on a shut exchange", () => {
  // A scan still runs on a day the exchange is shut, and every name's newest
  // close is then the last session's (price_age 1+ for the whole market).
  // staleAge waives exactly that much; test/time_stop_cases.test.js runs the
  // arithmetic on the shared closure table, and "what the badge says" below
  // runs the cell and the headline that read it. Here: the loader that stamps
  // the scan's day, and the note beside the total.
  assert.ok(SRC.includes("(shutNote ? ` \u00b7 ${shutNote}` : \"\") +"),
            "the headline no longer says the exchange was shut");
  assert.ok(SRC.includes("if (isFinite(at)) scanDay.set(mkt, marketDay(mkt, at)); else scanDay.delete(mkt);"),
            "loadScanMeta no longer records the day its ages were measured on");
  assert.ok(SRC.includes("return d > shutAge(mkt) ? d : 0;"), "staleAge no longer waives only the shut days");
});

// The pins above only say the three call sites and the loader's line are still
// spelled that way. These RUN them: the real loader and the real headline
// painter, sliced from the shipped file, with the page's fetch and elements
// stubbed. One realm per call, so each gets its own formatter memo (a
// memoised formatter keeps the zone it was built in).
// VivekUtil (public/js/util.js), which the page loads before journal.js.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();
const HOLIDAY_TABLE = JSON.parse(fs.readFileSync(
  path.resolve(__dirname, "../tests/fixtures/time_stop_cases.json"), "utf8")).holidays;
function journalPage(env) {
  return new Function("env",
    slice("const _fmtMemo = new Map();", "const NF = (loc, o) => _memoFmt(Intl.NumberFormat, \"n\", loc, o);") + "\n"
    + slice("const pcls = (v)", ";\n") + "\n" + slice("const d2   = (v)", ";\n") + "\n"
    + slice("const MARKET_TZ =", ";\n") + "\n" + slice("let MAX_HOLD_DAYS =", ";\n") + "\n" + slice("let HOLIDAYS =", ";\n") + "\n"
    + slice("const STOCK_TYPES =", ";\n") + "\n" + slice("const NONCRYPTO =", ";\n") + "\n"
    + slice("function isCryptoTrade(t) {", "\n  }") + "\n" + slice("function marketOf(t) {", "\n  }") + "\n"
    + slice("function marketDay(mkt, ms) {", "\n  }") + "\n"
    + slice("function holidayOf(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
    + slice("function noSession(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
    + "const scanMeta = new Map(), scanPrice = new Map(), scanAge = new Map(), scanDay = new Map(), scanAt = new Map(), scanMiss = new Set();\n"
    + slice("const ageOf = (key)", ";\n") + "\n"
    + slice("function shutAge(mkt, day = scanDay.get(mkt), table = HOLIDAYS) {", "\n  }") + "\n"
    + slice("function staleAge(mkt, sym) {", "\n  }") + "\n" + slice("function shutScanNote(rows) {", "\n  }") + "\n"
    + slice("const staleWord = (d)", ";\n") + "\n" + slice("function staleNote(t) {", "\n  }") + "\n"
    + slice("const { MONTHS, dayMonth: prDate", ";\n") + "\n" + slice("const nameOf = (t) =>", "\n") + "\n" + slice("const LEGAL_END = ", "\n") + "\n" + slice("const shortName = (t) => {", "\n  };") + "\n"
    + slice("const fmtDue = (iso)", "\n  };") + "\n"
    // the Now cell, with only the figures it does not decide on stubbed
    + "const esc = String, numAttr = String, px = String, rfmt = (r) => r.toFixed(2) + 'R', rcls = () => '', zeroCls = () => '', legacyCell = () => ({ cls: '', tip: '' });\n"
    + slice("const finiteOr = ", ";\n") + "\n"
    + slice("function markOf(t) {", "\n  }") + "\n" + slice("function partSold(t) {", "\n  }") + "\n" + slice("function liveCellParts(t, side) {", "\n  }") + "\n"
    + "Object.assign(env.cell || {}, { prDate, liveCellParts });\n"
    + "const { $, state, fetchT } = env; let botTried = true, botLoadErr = null; const fxOf = () => 1;\n"
    + slice("const MARK_LATE_MIN =", ";\n") + "\n" + slice("function marksAge(open, now) {", "\n  }") + "\n"
    + slice("function renderPnlHeadline() {", "\n  }") + "\n"
    + slice("async function loadScanMeta() {", "\n  }") + "\n"
    // the two readers of a name's scan reading: the "chart short" tag and the grade fallback
    + slice("const flipChip = (t) => {", "\n  };") + "\n" + slice("const symKey = (t)", ";\n") + "\n" + slice("const gradeOf = (t)", ";\n") + "\n"
    // the page's repaint, with every other block it paints stubbed out
    + "const renderSide = () => {}, renderWeeklyDigest = renderSide, renderRDist = renderSide, renderExitQuality = renderSide,\n"
    + "  renderEdgeCard = renderSide, renderFoldHand = renderSide, renderAccountSum = renderSide, paintLoadFailure = renderSide, fxNoteText = () => '';\n"
    + slice("function renderAll() {", "\n  }") + "\n"
    + "HOLIDAYS = env.holidays;\n"
    + "return { staleAge, shutScanNote, fmtDue, renderPnlHeadline, renderAll, marksAge, loadScanMeta, scanAge, scanDay, scanAt, scanMiss, flipChip, gradeOf };")(
    Object.assign({ holidays: HOLIDAY_TABLE }, env || {}));
}

// ── what the badge says (22 Dec 2026) ────────────────────────────────────────
// It read "stale: close 1 session old", and "this name was missing from the
// latest scan and is being filled from the last-good cache", over a share that
// had not traded for four sessions and that no scan had missed.
const cellPage = () => { const cell = {}; return Object.assign(journalPage({ cell }), cell); };
const nowCell = (J, t) => {
  const td = J.liveCellParts(Object.assign({ stop: 1.35, last_mark: 1.85, unreal_r: 0.19 }, t), "bot").now;
  const at = (k) => (new RegExp(`${k}="([^"]*)"`).exec(td) || [])[1];
  return { stale: /\bjr-stale\b/.test(at("class")), title: at("title"), note: at("data-note") };
};
const headline = (els, state, set) => {
  Object.assign(els, { "#jr-pnl": { hidden: true, style: {} }, "#jr-pnl-total": {}, "#jr-pnl-sub": {} });
  const J = journalPage({ $: (s) => els[s], state });
  set(J); J.renderPnlHeadline();
  return els["#jr-pnl-sub"].textContent;
};

test("a share that has stopped trading says since when, and blames no scan", () => {
  const J = cellPage(), ppc = { market: "asx", symbol: "PPC", last_mark_day: "2026-12-21", last_trade_day: "2026-12-16" };
  J.scanDay.set("asx", "2026-12-22"); J.scanAge.set("asx:PPC", 1);
  const since = J.prDate("2026-12-16");
  assert.ok(/\b16\b/.test(since) && /Dec/.test(since), since);
  assert.deepEqual(nowCell(J, ppc), { stale: true, note: `no trade since ${since}`,
    title: `No trade since ${since}: there was no newer one at the last check.` });
  // the stamp speaks whatever age the scan gives the name: a flat bar for the scan's own day reads as fresh
  J.scanAge.delete("asx:PPC");
  assert.equal(nowCell(J, ppc).note, `no trade since ${since}`);
  // it trades again: the run takes the stamp off and the cell is an ordinary one
  const back = { market: "asx", symbol: "PPC", last_mark_day: "2026-12-22" };
  assert.deepEqual(nowCell(J, back), { stale: false, note: "stop 27.0% away", title: "It would have to fall 27.0% to hit its stop" });
});

test("the best a trade has been: printed for a whole trade, explained for one part sold", () => {
  // ADP, 25 Dec 2026: +0.35R on the 10% still held, under it "best +3.87R", which
  // is the price's own best. Read together it had lost nearly all of a big gain;
  // the price stood at +3.47R.
  const J = cellPage(), ur = (t) => J.liveCellParts(Object.assign({ market: "nasdaq", symbol: "ADP", direction: "long", entry: 100, risk: 10, stop: 100,
    last_mark: 134.7, unreal_r: 0.35, mfe_r: 3.87 }, t), "bot").ur;
  assert.ok(ur({}).includes(' title="The best it has been: 3.87R" data-note="best 3.87R">'), ur({}));
  const part = ur({ booked_pct: 0.9 });
  assert.ok(part.includes('title="This is only the 10% still held. The price stands at 3.47R, and its best was 3.87R."') && !/data-note/.test(part), part);
  assert.ok(ur({ booked_pct: 0.9, last_mark: null, unreal_r: null }).includes("At its best the price was at 3.87R."), "no price: nothing is worked out from one");
  assert.ok(!/title|data-note/.test(ur({ mfe_r: null })), ur({ mfe_r: null }));
});

test("any other old price says the day it is from, never why", () => {
  const J = cellPage();
  J.scanDay.set("asx", "2026-12-22"); J.scanAge.set("asx:LFG", 1);
  const lfg = { market: "asx", symbol: "LFG", last_mark_day: "2026-12-21" };
  assert.deepEqual(nowCell(J, lfg), { stale: true, note: `price from ${J.prDate("2026-12-21")}`,
    title: `Price from ${J.prDate("2026-12-21")}: there was no newer one at the last check.` });
  // the run fetched the name again by itself and has the scan day's own price: not old
  assert.equal(nowCell(J, Object.assign({}, lfg, { last_mark_day: "2026-12-22" })).stale, false);
  // a row with no day on it (or a junk one) keeps the scan's own count
  for (const day of [undefined, null, "", "soon", "2026-13-45", 20261221]) {
    assert.equal(nowCell(J, Object.assign({}, lfg, { last_mark_day: day, last_trade_day: day })).note, "price 1 day old", String(day));
  }
  // the last session's close on a shut exchange is still nobody's fault
  J.scanDay.set("asx", "2026-12-25");
  assert.equal(nowCell(J, Object.assign({}, lfg, { last_mark_day: "2026-12-24" })).stale, false);
  for (const said of ["last-good cache.", "this name was missing"]) assert.ok(!SRC.includes(said), `the badge blames the scan again: ${said}`);
});

test("the headline counts the same rows the badge marks", () => {
  const row = (sym, more) => Object.assign({ market: "asx", symbol: sym, unreal_usd: 1, last_mark_day: "2026-12-22" }, more);
  const open = [row("PPC", { last_mark_day: "2026-12-21", last_trade_day: "2026-12-16" }), row("LFG", { last_mark_day: "2026-12-21" }),
                row("PMT"), row("TNE")];
  const text = headline({}, { bot: { open, closed: [], updated_at: null } }, (J) => {
    J.scanDay.set("asx", "2026-12-22");
    // PPC has a stamp and no age; the run got its own fresh price for PMT and TNE
    J.scanAge.set("asx:LFG", 1); J.scanAge.set("asx:PMT", 2); J.scanAge.set("asx:TNE", 1);
  });
  assert.equal(text, "Totals in US dollars \u00b7 2 with an old price");
});

test("the painted headline carries the shut note, built from the OPEN rows", () => {
  const els = { "#jr-pnl": { hidden: true, style: {} }, "#jr-pnl-total": {}, "#jr-pnl-sub": {} };
  const state = { bot: { open: [{ market: "asx", symbol: "LFG", unreal_usd: 5 }],
                         closed: [{ market: "nasdaq", symbol: "HSTM" }], updated_at: null } };
  const J = journalPage({ $: (s) => els[s], state });
  J.scanDay.set("asx", "2026-12-25"); J.scanDay.set("nasdaq", "2026-12-25");
  J.scanAge.set("asx:LFG", 1);
  J.renderPnlHeadline();
  assert.equal(els["#jr-pnl-sub"].textContent,
    `Totals in US dollars \u00b7 ASX shut ${J.fmtDue("2026-12-25")} (Christmas Day): prices from the last trading day`);
  J.scanAge.set("asx:LFG", 2);                       // older than the last session's close: counted, after the note
  J.renderPnlHeadline();
  assert.ok(els["#jr-pnl-sub"].textContent.endsWith(
    "(Christmas Day): prices from the last trading day \u00b7 one old price: LFG (price 2 days old)"), els["#jr-pnl-sub"].textContent);
  state.bot.open[0].name = "Liberty Financial Group"; state.bot.open[0].last_trade_day = "2026-12-16";
  J.renderPnlHeadline();
  assert.ok(els["#jr-pnl-sub"].textContent.endsWith(" \u00b7 one old price: Liberty Financial Group (no trade since 16 Dec)"), els["#jr-pnl-sub"].textContent);
  delete state.bot.open[0].last_trade_day;
  J.scanDay.set("asx", "2026-12-24"); J.scanAge.delete("asx:LFG");
  J.renderPnlHeadline();
  assert.equal(els["#jr-pnl-sub"].textContent, "Totals in US dollars",
    "a scan on a session day says nothing about a shut exchange");
});

test("the headline carries no filing code, whatever rules took the open rows", () => {
  // It listed them until 25 Dec 2026: "3 open positions (2 hc4-2 \u00b7 1 hc4-1 \u00b7
  // none hc4-3)". The codes meant nothing to anybody but their author, so how
  // many each set of rules still holds is a column of the "How each set of rules
  // did" table now (test/journal_checkpoints.test.js), by the day it started.
  const els = { "#jr-pnl": { hidden: true, style: {} }, "#jr-pnl-total": {}, "#jr-pnl-sub": {} };
  const row = (sym, cycle, day) => ({ market: "nasdaq", symbol: sym, unreal_usd: 1, cycle, entry_date: day });
  const state = { bot: { open: [row("A", "hc4-2", "2026-11-10"), row("B", "hc4-1", "2026-10-01"), row("C", "hc4-2", "2026-11-12")],
                         closed: [], updated_at: null } };
  const J = journalPage({ $: (s) => els[s], state });
  J.renderPnlHeadline();
  assert.equal(els["#jr-pnl-sub"].textContent, "Totals in US dollars");
});

// ── how old the marks are (22 Dec 2026) ─────────────────────────────────────
// Both lines printed the combined book's updated_at, which the hourly crypto
// run rewrites: "marked 26m ago" over 22 ASX rows marked 7 hours earlier and
// 37 NASDAQ rows marked 16 hours earlier. Run through the real loader and the
// real painters; every stamp is an offset from the instant the test runs at.
// The headline carries the newest and the oldest of the ages, and names each
// market in its title: journal.css reserves that line's height to the pixel,
// and the three names put one more line under it on every phone.
const HELD = (...mkts) => mkts.map((market, i) => ({ market, symbol: "S" + i, unreal_usd: 1 }));
const back = (min) => new Date(Date.now() - min * 60000).toISOString();
function agePage(open, bookMin, filesMin) {
  const els = { "#jr-pnl": { hidden: true, style: {} }, "#jr-pnl-total": {}, "#jr-pnl-sub": {}, "#bot-note": { style: {} } };
  const FILES = {};
  const file = (mkt, min) => { FILES[`data/${mkt}_prices.json`] = { generated_at: back(min), prices: {}, rows: {} }; };
  for (const [mkt, min] of Object.entries(filesMin || {})) file(mkt, min);
  const state = { bot: { open, closed: [], updated_at: bookMin == null ? null : back(bookMin) } };
  // no holiday table: the stamps follow the real clock, and on a day the
  // exchange is shut the headline would add its "shut ..." note (tested above)
  const J = journalPage({ $: (s) => els[s] || null, state, holidays: {},
    fetchT: async (url) => (url in FILES ? { ok: true, json: async () => FILES[url] } : { ok: false }) });
  const paint = async () => {
    await J.loadScanMeta();
    J.renderAll();
    return { head: els["#jr-pnl-sub"].textContent, tip: els["#jr-pnl-sub"].title, note: els["#bot-note"].textContent, amber: els["#bot-note"].style.color !== "" };
  };
  return { J, FILES, paint };
}

test("each market that holds a position shows its OWN marks' age, never the hourly crypto run's stamp for all", async () => {
  // Tue 22 Dec 2026, 23:50 Melbourne: ASX 7h05m, NASDAQ 15h35m, crypto 26m
  const p = await agePage(HELD("asx", "nasdaq", "crypto"), 26, { asx: 425, nasdaq: 935, crypto: 26 }).paint();
  assert.equal(p.tip, "prices checked ASX 7h, NASDAQ 16h, crypto 26m ago");
  assert.equal(p.head, "Totals in US dollars \u00b7 prices checked 26m to 16h ago");
  // the results card is about closed trades: it says nothing of prices until
  // something with no closing bell to excuse it is late (25 Dec 2026)
  assert.equal(p.note, "", "the results card repeats the headline's ages");
  assert.equal(p.amber, false, "a shut stock market's old mark is normal");
});

test("only a market that holds a position is named", async () => {
  const p = await agePage(HELD("asx", "asx"), 26, { asx: 425, nasdaq: 935, crypto: 26 }).paint();
  assert.equal(p.tip, "prices checked ASX 7h ago");
  assert.equal(p.head, "Totals in US dollars \u00b7 prices checked 7h ago", "one market has one age, not a spread");
});

test("a weekend's stock marks are days old and still not amber", async () => {
  const p = await agePage(HELD("asx", "nasdaq", "crypto"), 30, { asx: 3100, nasdaq: 2900, crypto: 30 }).paint();
  assert.equal(p.tip, "prices checked ASX 2d, NASDAQ 2d, crypto 30m ago");
  assert.deepEqual([p.note, p.amber], ["", false]);
});

test("amber is kept for what has no closing bell: a book, or crypto marks, past two hours", async () => {
  // crypto's own scan stopped while an ASX session keeps rewriting the book
  let p = await agePage(HELD("asx", "crypto"), 5, { asx: 5, crypto: 121 }).paint();
  assert.equal(p.note, "prices checked ASX 5m, crypto 2h ago");
  assert.equal(p.amber, true, "a crypto mark over 2h old went unremarked");
  // the hourly writer stopped: the book has not been rewritten for 3 hours
  p = await agePage(HELD("asx", "nasdaq"), 180, { asx: 425, nasdaq: 935, crypto: 180 }).paint();
  assert.equal(p.amber, true, "a book nobody has written for 3h went unremarked");
  // exactly two hours is not past it, and crypto that is not held is not judged
  assert.equal((await agePage(HELD("asx", "crypto"), 120, { asx: 425, crypto: 120 }).paint()).amber, false);
  assert.equal((await agePage(HELD("asx"), 26, { asx: 425, crypto: 600 }).paint()).amber, false);
});

test("the book's stamp caps every market: a book that has not refreshed holds no newer mark", async () => {
  const p = await agePage(HELD("asx", "crypto"), 300, { asx: 5, crypto: 4 }).paint();
  assert.equal(p.note, "prices checked ASX 5h, crypto 5h ago");
  assert.ok(p.head.endsWith(" \u00b7 prices checked 5h ago"), p.head);
  assert.equal(p.amber, true);
});

test("a prices file that has not loaded is named as unknown; with none, the line says it is the BOOK's stamp", async () => {
  const page = agePage(HELD("asx", "nasdaq", "crypto"), 26, { asx: 425, crypto: 26 });
  const p = await page.paint();
  assert.equal(p.tip, "prices checked ASX 7h, crypto 26m ago (NASDAQ not known)");
  assert.ok(p.head.endsWith(" \u00b7 prices checked 26m to 7h ago (NASDAQ not known)"), p.head);
  // a later failure keeps the last good file's stamp, which only ages
  delete page.FILES["data/asx_prices.json"];
  assert.equal((await page.paint()).tip, "prices checked ASX 7h, crypto 26m ago (NASDAQ not known)");
  // a file with no stamp drops the market's: an age nobody published is not one
  page.FILES["data/asx_prices.json"] = { prices: {}, rows: {} };
  assert.equal((await page.paint()).tip, "prices checked crypto 26m ago (ASX, NASDAQ not known)");
  assert.equal((await agePage(HELD("asx", "nasdaq"), 26, {}).paint()).tip, "updated 26m ago");
  const none = await agePage(HELD("asx"), null, {}).paint();
  assert.deepEqual([none.note, none.tip, none.head], ["", "", "Totals in US dollars"], "no stamp at all: no claim");
});

test("minutes, hours and days switch where they always did, and a clock running ahead reads 0m", () => {
  const { J } = agePage(HELD("asx"), null, {});
  const now = Date.parse("2026-12-22T12:50:00Z"), rows = HELD("asx");
  const at = (min) => { J.scanAt.set("asx", now - min * 60000); return J.marksAge(rows, now).text; };
  assert.deepEqual([-5, 0, 59, 60, 89, 90, 2879, 2880].map(at),
    ["0m", "0m", "59m", "1h", "1h", "2h", "48h", "2d"].map((a) => `prices checked ASX ${a} ago`));
});

test("the loader files the scan on the market's own date, from generated_at read as an instant", async () => {
  const FILES = {};
  const J = journalPage({ fetchT: async (url) => (url in FILES ? { ok: true, json: async () => FILES[url] } : { ok: false }) });
  const file = (at, ages) => ({ generated_at: at, prices: { LFG: 1, HSTM: 1 }, price_age: ages || {}, rows: {} });
  FILES["data/asx_prices.json"] = file("2026-12-25T15:16:00+11:00", { LFG: 1 });
  FILES["data/nasdaq_prices.json"] = file("2026-12-25T16:14:04-05:00", { HSTM: 1 });
  await J.loadScanMeta();
  assert.equal(J.scanDay.get("asx"), "2026-12-25"); assert.equal(J.scanDay.get("nasdaq"), "2026-12-25");
  assert.equal(J.staleAge("asx", "LFG"), 0); assert.equal(J.staleAge("nasdaq", "HSTM"), 0);
  // the same instants written in UTC: Sydney's 25th is still the 24th in UTC, New York's 25th already the 26th
  FILES["data/asx_prices.json"] = file("2026-12-24T22:16:00Z", { LFG: 1 });
  FILES["data/nasdaq_prices.json"] = file("2026-12-26T01:10:00Z", { HSTM: 1 });
  await J.loadScanMeta();
  assert.equal(J.scanDay.get("asx"), "2026-12-25"); assert.equal(J.scanDay.get("nasdaq"), "2026-12-25");
  // the session AFTER a closure must not read as the closure: New York, Tue 19 Jan 2027 (Mon 18 is MLK Day)
  FILES["data/nasdaq_prices.json"] = file("2027-01-19T16:14:04-05:00", { HSTM: 1 });
  await J.loadScanMeta();
  assert.equal(J.scanDay.get("nasdaq"), "2027-01-19");
  assert.equal(J.staleAge("nasdaq", "HSTM"), 1, "a day-old close on a session day is stale");
  assert.equal(J.shutScanNote([{ market: "nasdaq" }]), "");
  // no stamp: the day is dropped and nothing is waived
  FILES["data/asx_prices.json"] = file(undefined, { LFG: 1 });
  await J.loadScanMeta();
  assert.equal(J.scanDay.has("asx"), false); assert.equal(J.staleAge("asx", "LFG"), 1);
});

test("a prices file that fails to load keeps the last good day and ages, and drops only the headline note", async () => {
  const FILES = {};
  let mode = "ok";
  const J = journalPage({ fetchT: async (url) => {
    if (!(url in FILES)) return { ok: false };
    if (mode === "throw" && url.includes("asx")) throw new Error("network");
    if (mode === "badjson" && url.includes("asx")) return { ok: true, json: async () => { throw new SyntaxError("bad json"); } };
    return { ok: true, json: async () => FILES[url] };
  } });
  const asxRow = [{ market: "asx", symbol: "LFG" }];
  FILES["data/asx_prices.json"] = { generated_at: "2026-12-28T15:16:00+11:00", prices: { LFG: 1 }, price_age: { LFG: 4 }, rows: {} };
  await J.loadScanMeta();
  assert.equal(J.staleAge("asx", "LFG"), 0);
  assert.equal(J.shutScanNote(asxRow), `ASX shut ${J.fmtDue("2026-12-28")} (Boxing Day observed): prices from the last trading day`);
  // Tuesday: the book has been re-marked by the session's first scan, and the
  // prices file fails once. The note would then sit beside fresh marks.
  for (const how of ["gone", "throw", "badjson"]) {
    mode = how;
    const kept = FILES["data/asx_prices.json"];
    if (how === "gone") delete FILES["data/asx_prices.json"];
    await J.loadScanMeta();
    assert.equal(J.scanDay.get("asx"), "2026-12-28", how);
    assert.equal(J.staleAge("asx", "LFG"), 0, `${how}: the day and its ages stay together`);
    assert.equal(J.shutScanNote(asxRow), "", `${how}: no note off a file that did not load`);
    FILES["data/asx_prices.json"] = kept; mode = "ok";
    await J.loadScanMeta();                                           // the next good load says it again
    assert.ok(J.shutScanNote(asxRow).startsWith("ASX shut "), how);
  }
  assert.equal(J.scanMiss.size, 2, "crypto and nasdaq have no file in this test: they are misses too");
});

test("one market's failed load costs only ITS note, whenever it lands, and keeps its ages", async () => {
  const FILES = {};
  let failing = null, how = "refused";
  const J = journalPage({ fetchT: async (url) => {
    const mkt = /data\/(\w+)_prices/.exec(url)[1];
    if (mkt === failing) {
      for (let i = 0; i < 12; i++) await null;          // the failure lands AFTER the other market's good load
      if (how === "throw") throw new Error("network");
      return { ok: false };
    }
    return url in FILES ? { ok: true, json: async () => FILES[url] } : { ok: false };
  } });
  const both = [{ market: "asx", symbol: "LFG" }, { market: "nasdaq", symbol: "HSTM" }];
  FILES["data/asx_prices.json"] = { generated_at: "2026-12-25T15:16:00+11:00", prices: { LFG: 1, OLD: 1 }, price_age: { LFG: 1, OLD: 3 }, rows: {} };
  FILES["data/nasdaq_prices.json"] = { generated_at: "2026-12-25T16:14:04-05:00", prices: { HSTM: 1, OLDN: 1 }, price_age: { HSTM: 1, OLDN: 3 }, rows: {} };
  const label = J.fmtDue("2026-12-25");
  await J.loadScanMeta();
  assert.equal(J.shutScanNote(both), `ASX + NASDAQ shut ${label} (Christmas Day): prices from the last trading day`);
  for (const [mkt, other] of [["nasdaq", "ASX"], ["asx", "NASDAQ"]]) for (const h of ["refused", "throw"]) {
    failing = mkt; how = h;
    await J.loadScanMeta();
    assert.equal(J.shutScanNote(both), `${other} shut ${label} (Christmas Day): prices from the last trading day`, `${mkt} ${h}: only the failed market's note goes`);
    assert.deepEqual(Array.from(J.scanMiss).sort(), ["crypto", mkt].sort(), `${mkt} ${h}`);
    const old = mkt === "asx" ? "OLD" : "OLDN", fresh = mkt === "asx" ? "LFG" : "HSTM";
    assert.equal(J.scanAge.get(`${mkt}:${old}`), 3, `${mkt} ${h}: the failed market's ages are kept`);
    assert.equal(J.staleAge(mkt, old), 3, `${mkt} ${h}: a mark older than the last session still reads stale`);
    assert.equal(J.staleAge(mkt, fresh), 0, `${mkt} ${h}: the last session's close is still waived`);
    failing = null;
    await J.loadScanMeta();
    assert.equal(J.shutScanNote(both), `ASX + NASDAQ shut ${label} (Christmas Day): prices from the last trading day`, `${mkt} ${h}: back after a good load`);
  }
});

// ── whose reading a row wears (22 Dec 2026) ─────────────────────────────────
// Peet (PPC, ASX) wore "chart short" ("chart turned down" today), the reading of Pilgrim's Pride (PPC,
// NASDAQ): the lookup was filled by ticker alone, first market in, and never
// written again, so a page left open also kept a flip that had flipped back.
// The real loader feeds the real tag and the real grade fallback here.
function readingPage(rowsBy) {
  const FILES = {}, down = new Map();
  const file = (mkt, rows) => { FILES[`data/${mkt}_prices.json`] = { generated_at: "2026-12-22T05:44:43Z", prices: {}, rows }; };
  for (const [mkt, rows] of Object.entries(rowsBy)) file(mkt, rows);
  const J = journalPage({ fetchT: async (url) => {
    const how = down.get(/data\/(\w+)_prices/.exec(url)[1]);
    if (how === "throw") throw new Error("network");
    if (how === "badjson") return { ok: true, json: async () => { throw new SyntaxError("bad json"); } };
    if (how === "null") return { ok: true, json: async () => null };
    return how === "refused" || !(url in FILES) ? { ok: false } : { ok: true, json: async () => FILES[url] };
  } });
  // what a held LONG row of that name shows: [the tag's words, the grade it falls back to]
  const wears = (market, symbol) => {
    const t = { market, symbol, direction: "long", status: "open" };
    return [J.flipChip(t).replace(/<[^>]*>/g, ""), J.gradeOf(t)];
  };
  return { J, file, down, wears };
}
const SHORT = { grade: "B+", dir: "SHORT" }, LONG = { grade: "A", dir: "LONG" };
const FLIPPED = "\u26a0 chart turned down";

test("a ticker two markets share wears its OWN market's reading, and none when that scan does not list it", async () => {
  const p = readingPage({ asx: { NHF: LONG }, nasdaq: { PPC: SHORT }, crypto: {} });
  await p.J.loadScanMeta();
  assert.deepEqual(p.wears("asx", "PPC"), ["", null], "Peet wears Pilgrim's Pride's reading");
  assert.deepEqual(p.wears("nasdaq", "PPC"), [FLIPPED, "B+"], "the NASDAQ row lost its own");
  assert.deepEqual(p.wears("asx", "ppc"), ["", null]);
  // both listed, opposite sides: neither load order nor the first file in decides
  p.file("asx", { PPC: LONG });
  await p.J.loadScanMeta();
  assert.deepEqual([p.wears("asx", "PPC"), p.wears("nasdaq", "PPC")], [["", "A"], [FLIPPED, "B+"]]);
  p.file("asx", { PPC: { grade: "A+", dir: "SHORT" } }); p.file("nasdaq", { PPC: LONG });
  await p.J.loadScanMeta();
  assert.deepEqual([p.wears("asx", "PPC"), p.wears("nasdaq", "PPC")], [[FLIPPED, "A+"], ["", "A"]]);
  // the row's own grade still comes first, and a closed row is never tagged
  assert.equal(p.J.gradeOf({ market: "asx", symbol: "PPC", grade: "A" }), "A");
  assert.equal(p.J.flipChip({ market: "asx", symbol: "PPC", direction: "long", status: "closed" }), "");
});

test("every load replaces a market's readings: a flip that flipped back goes, and so does a name that left the scan", async () => {
  const p = readingPage({ asx: {}, nasdaq: { BCPC: SHORT, GO: SHORT }, crypto: { XMR: SHORT } });
  await p.J.loadScanMeta();
  assert.deepEqual(["BCPC", "GO"].map((s) => p.wears("nasdaq", s)[0]), [FLIPPED, FLIPPED]);
  p.file("nasdaq", { BCPC: LONG });
  await p.J.loadScanMeta();
  assert.deepEqual(p.wears("nasdaq", "BCPC"), ["", "A"], "the page kept the reading it loaded first");
  assert.deepEqual(p.wears("nasdaq", "GO"), ["", null], "a name off the scan kept its old reading");
  assert.deepEqual(p.wears("crypto", "XMR"), [FLIPPED, "B+"], "one market's load emptied another's");
  p.file("nasdaq", { BCPC: SHORT, GO: LONG });
  await p.J.loadScanMeta();
  assert.deepEqual(["BCPC", "GO"].map((s) => p.wears("nasdaq", s)[0]), [FLIPPED, ""]);
});

test("a market whose file did not load keeps the readings it had, and the others still move on", async () => {
  const p = readingPage({ asx: { LFG: SHORT }, nasdaq: { BCPC: SHORT }, crypto: {} });
  await p.J.loadScanMeta();
  for (const how of ["refused", "throw", "badjson", "null"]) {
    p.down.set("asx", how);
    p.file("asx", { LFG: LONG }); p.file("nasdaq", { BCPC: LONG });
    await p.J.loadScanMeta();
    assert.deepEqual(p.wears("asx", "LFG"), [FLIPPED, "B+"], `${how}: the last good reading went`);
    assert.deepEqual(p.wears("nasdaq", "BCPC"), ["", "A"], `${how}: the market that did load stood still`);
    p.down.delete("asx");
    await p.J.loadScanMeta();
    assert.deepEqual(p.wears("asx", "LFG"), ["", "A"], `${how}: the next good load did not take`);
    p.file("asx", { LFG: SHORT }); p.file("nasdaq", { BCPC: SHORT });
    await p.J.loadScanMeta();
  }
  // a first load that failed knows nothing: no tag, and none borrowed from the market that did load
  const cold = readingPage({ asx: { PPC: SHORT }, nasdaq: { PPC: SHORT } });
  cold.down.set("asx", "throw");
  await cold.J.loadScanMeta();
  assert.deepEqual(cold.wears("asx", "PPC"), ["", null]);
});

test("a closure's day label is the same day west of UTC", () => {
  const was = process.env.TZ;
  try {
    process.env.TZ = "America/Los_Angeles";
    if (new Date(Date.parse("2026-12-25T00:00:00Z")).getTimezoneOffset() === 0) return;   // no zone switch on this platform
    const J = journalPage({});                          // a fresh realm: its formatters are built in this zone
    assert.equal(J.fmtDue("2026-12-25"), "Fri 25 Dec");
  } finally { if (was === undefined) delete process.env.TZ; else process.env.TZ = was; }
});

test("the badge has a style to render", () => {
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  // A RULE, not the name: journal.css:340 names .jr-stale in a comment, which
  // kept the old includes() green with the rule itself deleted.
  assert.ok(/^\.jr-stale\s*\{/m.test(css), "journal.css has no .jr-stale rule");
});

test("both assets were version-bumped on the page that loads them", () => {
  // House rule: any edit to a public/js or public/css asset bumps its ?v= in
  // every referencing page, or the service worker serves the old one from
  // cache-first storage and the change never reaches a returning visitor.
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const js = /js\/journal\.js\?v=(\d+)/.exec(html);
  const css = /css\/journal\.css\?v=(\d+)/.exec(html);
  assert.ok(js && css, "journal.html no longer versions its journal assets");
  assert.ok(+js[1] >= 62, `journal.js is still at ?v=${js[1]}`);
  assert.ok(+css[1] >= 32, `journal.css is still at ?v=${css[1]}`);
});

// ─────────────────────────────── summary ─────────────────────────────────────
// An async test that never settles leaves Node with nothing to do: it would
// exit 0 with no summary, and every failure counted above would go with it.
let summarised = false;
process.on("exit", (code) => {
  if (!summarised && code === 0) {
    console.error(`FAILED  an async test never settled: ${pending.length} started, summary not reached`);
    process.exitCode = 1;
  }
});
Promise.all(pending).then(() => {
  summarised = true;
  console.log(`\n${"─".repeat(48)}`);
  if (failed) {
    console.error(`FAILED  ${failed} test(s) failed, ${passed} passed`);
    process.exit(1);
  } else {
    console.log(`ALL ${passed} tests passed`);
  }
});
