#!/usr/bin/env node
/* THE TIME STOP's day-29 boundary, on the journal's countdown (NEXT100 #3).

   tests/fixtures/time_stop_cases.json is ONE case table. Its readers:
   scanner/time_stop.py time_stop_due and the engine itself
   (scanner/broker/vivek_run.run_market, which really closes the row) in
   tests/test_time_stop_cases.py; the shipped public/js/journal.js
   timeStopOf here; the STALLED strip's row in test/stalled.test.js; and the
   check-in script's own copy of the roll (time_stop_day) in
   tests/test_vivek5_checkin.py. For every case the countdown must name the table's due
   day; for every run it must count the engine's days held, read the market's
   own calendar date, and say "due" (left <= 0) on exactly the in-session runs
   the engine closes on. So the journal cannot promise a close on a day the
   engine holds, or the reverse, without one of the two suites going red.

   SHUT DAYS (owner, 2026-12-22: "stop the bot trading on days the market's
   shut"). The bot books nothing on a full-day exchange closure, so the
   countdown rolls past one exactly as it rolls past a weekend. The closure
   table is config.MARKET_HOLIDAYS, published as bot_rules.market_holidays;
   journal.js types no date of its own. The table's `holidays` block (every
   entry checked against config, under the same name, by
   tests/test_time_stop_cases.py; it may list fewer days than config) is
   handed to the shipped adoptHolidays the way loadBotRules hands it the
   rules file.

   Every function is sliced out of public/js/journal.js -- re-typing them here
   would test a copy.

   Run with: node test/time_stop_cases.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");
const TABLE = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../tests/fixtures/time_stop_cases.json"), "utf8"));

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); console.log(`  ✓  ${name}`); passed++; }
  catch (e) { console.error(`  ✗  ${name}\n     ${e.message}`); failed++; }
}
function slice(startMarker, endMarker) {
  const a = SRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — was it renamed?`);
  const b = SRC.indexOf(endMarker, a + startMarker.length);
  assert.ok(b > a, `could not find the end of "${startMarker}"`);
  return SRC.slice(a, b + endMarker.length);
}

const ctx = vm.createContext({ console, Intl, Date, Math, Number, String, Set, isFinite, VivekUtil: require("./_vivek_util.js").loadUtil() });
vm.runInContext(
  // the shipped formatter memo (DTF / NF), which the sliced functions call
  slice("const _fmtMemo = new Map();", "const NF = (loc, o) => _memoFmt(Intl.NumberFormat, \"n\", loc, o);") + "\n"
  + slice("const px   = (v) => {", "\n  };") + "\n"
  + slice("const MARKET_TZ =", ";\n") + "\n"
  + slice("let MAX_HOLD_DAYS =", ";\n") + "\n"
  + slice("let HOLIDAYS =", ";\n") + "\n"
  + slice("const STOCK_TYPES =", ";\n") + "\n"
  + slice("const NONCRYPTO =", ";\n") + "\n"
  + slice("function isCryptoTrade(t) {", "\n  }") + "\n"
  + slice("function marketOf(t) {", "\n  }") + "\n"
  + slice("function marketDay(mkt, ms) {", "\n  }") + "\n"
  + slice("function adoptHolidays(j) {", "\n  }") + "\n"
  + slice("function holidayOf(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
  + slice("function noSession(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
  + slice("function timeStopOf(t, ms, hold = MAX_HOLD_DAYS, table = HOLIDAYS) {", "\n  }") + "\n"
  // the stale badge's shut-day allowance (a scan that ran on a closure)
  + "const scanAge = new Map(), scanDay = new Map(), scanMiss = new Set();\n"
  + slice("const ageOf = (key)", ";\n") + "\n"
  + slice("function shutAge(mkt, day = scanDay.get(mkt), table = HOLIDAYS) {", "\n  }") + "\n"
  + slice("function staleAge(mkt, sym) {", "\n  }") + "\n"
  + slice("function shutScanNote(rows) {", "\n  }") + "\n"
  // the open table's cells (the time-stop tooltip), with what they read
  + slice("const esc = (s) =>", ";\n") + "\n"
  + slice("const finiteOr = ", ";\n") + "\n"
  + slice("function markOf(t) {", "\n  }") + "\n"
  + slice("function roomOf(t) {", "\n  }") + "\n"
  + slice("const fmtRoom = ", ";\n") + "\n"
  + slice("const { MONTHS, dayMonth: prDate", ";\n") + "\n"
  + slice("const fmtDue = (iso)", "\n  };") + "\n"
  + slice("function d14Sub(t) {", "\n  }") + "\n"
  + slice("function roomCells(t, nowMs) {", "\n  }") + "\n"
  + "this.api = { timeStopOf, marketDay, marketOf, adoptHolidays, noSession, holidayOf, roomCells, fmtDue,"
  + " scanAge, scanDay, scanMiss, shutAge, staleAge, shutScanNote,"
  + " hold: () => MAX_HOLD_DAYS, setHold: (n) => { MAX_HOLD_DAYS = n; },"
  + " holidays: () => HOLIDAYS, setHolidays: (h) => { HOLIDAYS = h; } };",
  ctx);
const J = ctx.api;
const SHIPPED_HOLD = J.hold();

// A bot row as the book stores it: market + entry_date + tp1_hit are all the
// countdown reads; the rest is the shape every open row carries.
const row = (c) => ({ symbol: "TSC", market: c.market, direction: "long", entry: 100, stop: 96,
  risk: 4, tp1: 106, tp2: 112, tp3: 120, entry_date: c.entry_date, tp1_hit: c.tp1_hit });
const withHold = (n, fn) => { J.setHold(n); try { return fn(); } finally { J.setHold(SHIPPED_HOLD); } };

const dayMs = (iso) => Date.parse(iso + "T00:00:00Z");
const NOON = "T12:00:00Z";
// The four rows the book really holds across Christmas 2026 (opened on
// Thanksgiving, before the gate): day 29 is Fri 25 Dec.
const XMAS = { market: "nasdaq", entry_date: "2026-11-26", tp1_hit: false, max_hold: 28 };

console.log("\n── shut days: the closure table is adopted, never typed here ──");

test("journal.js ships no closure table of its own: without the rules file only weekends roll", () => {
  assert.equal(JSON.stringify(J.holidays()), "{}", "journal.js carries a holiday literal (a date typed twice)");
  assert.ok(!/\b20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b.{0,40}(Christmas|Boxing|Thanksgiving|Good Friday)/.test(SRC),
    "a dated holiday is typed into journal.js");
  withHold(28, () => {
    const ts = J.timeStopOf(row(XMAS), Date.parse("2026-12-22" + NOON));
    assert.equal(ts.due, "2026-12-25", "with no table the day is the raw day 29 (the weekend-only roll)");
    assert.deepEqual(Array.from(ts.shut), []);
  });
  assert.equal(J.noSession("nasdaq", dayMs("2026-12-25")), false);
  assert.equal(J.noSession("nasdaq", dayMs("2026-12-26")), true);          // a Saturday still is
});

test("loadBotRules hands bot_rules.json to adoptHolidays", () => {
  const body = slice("async function loadBotRules(fresh) {", "\n  }");
  assert.ok(/\n\s*adoptHolidays\(j\);\n/.test(body), "loadBotRules no longer adopts market_holidays");
  assert.ok(body.indexOf("adoptHolidays(j)") > body.indexOf('sharedRead("rules", fresh)'),
    "adoptHolidays runs before the rules file has been read");
});

test("a malformed table changes nothing; a good one is adopted whole", () => {
  for (const bad of [undefined, null, {}, { market_holidays: null }, { market_holidays: [] },
                     { market_holidays: "2026-12-25" }, { market_holidays: 7 }]) {
    J.adoptHolidays(bad);
    assert.equal(JSON.stringify(J.holidays()), "{}", `adopted ${JSON.stringify(bad)}`);
  }
  // a table whose inner shape is wrong is harmless: no day reads as shut
  J.adoptHolidays({ market_holidays: { nasdaq: "2026-12-25", asx: ["2026-12-25"], crypto: { "2026-12-25": 1 } } });
  for (const m of ["nasdaq", "asx", "crypto"]) assert.equal(J.noSession(m, dayMs("2026-12-25")), false, m);
  J.adoptHolidays({ market_holidays: TABLE.holidays });
  assert.equal(JSON.stringify(J.holidays()), JSON.stringify(TABLE.holidays));
  J.adoptHolidays({});                                 // a later rules file without the key
  assert.equal(JSON.stringify(J.holidays()), JSON.stringify(TABLE.holidays), "the last good table was dropped");
});

// From here on the countdown runs with the table adopted, as it does on the
// page. Adopted here, outside any test, so a failure above cannot cascade into
// every test below.
J.adoptHolidays({ market_holidays: TABLE.holidays });
test("the table adopted is a checked subset of config's (every closure reads as shut, in its own market only)", () => {
  const H = TABLE.holidays;
  assert.deepEqual(Object.keys(H).sort(), ["asx", "nasdaq"]);
  let n = 0;
  for (const [m, days] of Object.entries(H)) for (const [day, name] of Object.entries(days)) {
    assert.equal(J.noSession(m, dayMs(day)), true, `${m} ${day}`);
    assert.equal(J.holidayOf(m, dayMs(day)), name);
    assert.equal(J.noSession("crypto", dayMs(day)), false, `crypto has no shut day (${day})`);
    n++;
  }
  assert.ok(n >= 20, "the closure table shrank");
  assert.equal(J.noSession("asx", dayMs("2026-11-26")), false, "Thanksgiving is an ordinary ASX session");
  assert.equal(J.noSession("nasdaq", dayMs("2026-12-28")), false, "Boxing Day (observed) is an ordinary NASDAQ session");
  assert.equal(J.noSession("nasdaq", dayMs("2026-12-24")), false, "Christmas Eve is a half day, a session");
  assert.equal(J.holidayOf("nasdaq", dayMs("2026-12-26")), null, "a weekend is shut but is no holiday");
});

test("the countdown names the first session after a closure, and says which closure moved it", () => {
  withHold(28, () => {
    const at = Date.parse("2026-12-22" + NOON);
    const us = J.timeStopOf(row(XMAS), at);
    assert.equal(us.due, "2026-12-28");
    assert.deepEqual(Array.from(us.shut, (x) => Array.from(x)), [["2026-12-25", "Christmas Day"]]);
    const asx = J.timeStopOf(row(Object.assign({}, XMAS, { market: "asx" })), at);
    assert.equal(asx.due, "2026-12-29");               // Christmas, the weekend, Boxing Day (observed)
    assert.deepEqual(Array.from(asx.shut, (x) => x[0]), ["2026-12-25", "2026-12-28"]);
    const coin = J.timeStopOf(row(Object.assign({}, XMAS, { market: "crypto" })), at);
    assert.equal(coin.due, "2026-12-25");
    assert.deepEqual(Array.from(coin.shut), []);
    // an ordinary weekend roll lists no closure
    assert.deepEqual(Array.from(J.timeStopOf(row({ market: "asx", entry_date: "2026-10-09", tp1_hit: false }), at).shut), []);
  });
});

test("the open table's tooltip names the closure, and only when one moved the day", () => {
  // the "Days left" cell of the shipped roomCells ("Time stop" until 25 Dec
  // 2026), as the page paints it
  const tip = (c, at) => {
    const html = J.roomCells(Object.assign(row(c), { last_mark: 104 }), Date.parse(at + NOON));
    const m = /data-label="Days left" title="([^"]*)">(?:<span class="jr-dl">)?([^<]*)/.exec(html);
    assert.ok(m, "no Days left cell");
    return { title: m[1], text: m[2] };
  };
  withHold(28, () => {
    const us = tip(XMAS, "2026-12-22");
    assert.equal(us.text, "6d");                        // Tue 22 Dec -> Mon 28 Dec, not Fri 25 (3d)
    assert.equal(us.title, "Sold on or after Mon 28 Dec, unless its stop or first target comes first. Held 26 days so far (28 is the limit). "
      + "No trading on Fri 25 Dec (Christmas Day)");
    // WHICH day is shut is the fact the sentence exists for: each closure carries
    // its own date, never the day the stop fires on
    assert.ok(us.title.startsWith(`Sold on or after ${J.fmtDue("2026-12-28")}, `), us.title);
    assert.ok(us.title.includes(`No trading on ${J.fmtDue("2026-12-25")} (Christmas Day)`), us.title);
    const asx = tip(Object.assign({}, XMAS, { market: "asx" }), "2026-12-22");
    assert.equal(asx.text, "7d");
    // both closures; the table's "(observed; 26 Dec is a Saturday)" note is cut to
    // the one word that matters, so Mon 28 Dec is not passed off as Boxing Day itself
    assert.ok(/\. No trading on [^()]+ \(Christmas Day\) and [^()]+ \(Boxing Day observed\)$/.test(asx.title), asx.title);
    assert.ok(!/Saturday|;/.test(asx.title), asx.title);
    assert.ok(asx.title.startsWith(`Sold on or after ${J.fmtDue("2026-12-29")}, `), asx.title);
    assert.ok(asx.title.includes(
      `No trading on ${J.fmtDue("2026-12-25")} (Christmas Day) and ${J.fmtDue("2026-12-28")} (Boxing Day observed)`), asx.title);
    // tenseless: it is still read after the closure has passed
    assert.ok(!/ is shut | will be /.test(asx.title), asx.title);
    // short enough for a tapped tooltip (tipPop shows one for four seconds). The
    // longest sentence the table can produce is two observed days in a row
    // (Christmas 2027 on the ASX): that one is the bound, not this year's row.
    const obs = tip({ market: "asx", entry_date: "2027-11-26", tp1_hit: false, max_hold: 28 }, "2027-12-22");
    assert.ok(obs.title.includes(`No trading on ${J.fmtDue("2027-12-27")} (Christmas Day observed) and `
      + `${J.fmtDue("2027-12-28")} (Boxing Day observed)`), obs.title);
    assert.ok(asx.title.length <= obs.title.length && obs.title.length <= 200,
      `${asx.title.length} and ${obs.title.length} characters: ${obs.title}`);
    // ... and that bound is read off every listed closure, not typed from two
    // rows: a row whose day 29 is the closure, looked at a week before it.
    let longest = 0;
    for (const [mkt, days] of Object.entries(TABLE.holidays)) {
      for (const day of Object.keys(days)) {
        const entry = new Date(Date.parse(day + "T00:00:00Z") - 29 * 864e5).toISOString().slice(0, 10);
        const seen = new Date(Date.parse(day + "T00:00:00Z") - 7 * 864e5).toISOString().slice(0, 10);
        const t = tip({ market: mkt, entry_date: entry, tp1_hit: false, max_hold: 28 }, seen);
        assert.ok(t.title.includes("No trading on ") && t.title.length <= 200, `${mkt} ${day}: ${t.title.length} characters: ${t.title}`);
        longest = Math.max(longest, t.title.length);
      }
    }
    assert.equal(longest, obs.title.length, "the two observed days of Christmas 2027 are the longest sentence in the table");
    // on the closure itself the row still counts down (before the gate it read "due")
    assert.equal(tip(XMAS, "2026-12-25").text, "3d");
    assert.equal(tip(XMAS, "2026-12-28").text, "due now");
    // a weekend roll and an ordinary weekday say nothing about a shut market
    for (const c of [{ market: "asx", entry_date: "2026-10-09", tp1_hit: false },
                     { market: "nasdaq", entry_date: "2026-10-13", tp1_hit: false },
                     Object.assign({}, XMAS, { market: "crypto" })]) {
      const t = tip(c, "2026-10-20");
      assert.ok(!/shut|No trading/.test(t.title), t.title);
    }
  });
});

test("a caller can hand in its own rules: the same day with nothing adopted (the STALLED strip does)", () => {
  // stalled.js can render before loadBotRules has adopted anything, so it
  // passes the max_hold_days and market_holidays IT read. The answer must not
  // depend on what this page has adopted, in either direction.
  const adopted = J.holidays();
  const at = Date.parse("2026-12-22" + NOON), asxRow = row(Object.assign({}, XMAS, { market: "asx" }));
  try {
    J.setHolidays({});
    withHold(0, () => {                                  // nothing adopted AND the fallback hold off
      assert.equal(J.timeStopOf(asxRow, at), null);
      const ts = J.timeStopOf(asxRow, at, 28, TABLE.holidays);
      assert.deepEqual([ts.due, ts.left, ts.held], ["2026-12-29", 7, 26]);
      assert.deepEqual(Array.from(ts.shut, (x) => x[0]), ["2026-12-25", "2026-12-28"]);
      assert.equal(J.timeStopOf(asxRow, at, 28, {}).due, "2026-12-25", "an empty table rolls weekends only");
      assert.equal(J.timeStopOf(asxRow, at, 28, null).due, "2026-12-25", "a null table must not throw");
      assert.equal(J.timeStopOf(asxRow, at, 0, TABLE.holidays), null, "the caller's hold of 0 switches the rule off");
    });
    // ... and an omitted argument is this page's adopted value, not a blank
    J.setHolidays(TABLE.holidays);
    withHold(28, () => {
      assert.equal(J.timeStopOf(asxRow, at, undefined, undefined).due, "2026-12-29");
      assert.equal(J.timeStopOf(asxRow, at, 30).due, "2026-12-29");          // day 31 is Sun 27 Dec, then Boxing Day (observed)
      assert.equal(J.noSession("asx", dayMs("2026-12-28"), {}), false);
      assert.equal(J.holidayOf("asx", dayMs("2026-12-28"), { asx: { "2026-12-28": "X" } }), "X");
    });
  } finally { J.setHolidays(adopted); }
});

test("a listed day is shut whatever its name holds (the engine tests the date key, not the name)", () => {
  // scanner/time_stop.py no_session is `day.isoformat() in table`: a closure
  // whose name is empty, null or not text is still a day the bot books
  // nothing on, so the countdown must roll past it too (and the tooltip
  // falls back to a plain name instead of calling the day open).
  const day = dayMs("2026-12-25"), at = Date.parse("2026-12-22" + NOON);
  for (const name of ["", null, true, 1, { a: 1 }]) {
    const table = { asx: { "2026-12-25": name } };
    assert.equal(J.noSession("asx", day, table), true, JSON.stringify(name));
    assert.equal(J.holidayOf("asx", day, table), "exchange holiday", JSON.stringify(name));
    const ts = J.timeStopOf(row(Object.assign({}, XMAS, { market: "asx" })), at, 28, table);
    assert.equal(ts.due, "2026-12-28");
    assert.equal(JSON.stringify(ts.shut), '[["2026-12-25","exchange holiday"]]');
  }
  // an unlisted day, an inherited property name and another market's closure are not closures
  assert.equal(J.holidayOf("asx", dayMs("2026-12-24"), { asx: { "2026-12-25": "" } }), null);
  assert.equal(J.noSession("asx", dayMs("2026-12-24"), { asx: { "2026-12-25": "" } }), false);
  assert.equal(J.holidayOf("asx", day, { nasdaq: { "2026-12-25": "Christmas Day" } }), null);
  assert.equal(J.holidayOf("asx", day, { asx: ["2026-12-25"] }), null, "a list is not a table");
});

// A scan still runs on a day the exchange is shut, and on it every name's
// newest close is the last session's: the scan's price_age is 1+ across the
// market. That is not a name dropped from the scan, so the stale badge and
// the headline's count leave the last session's close alone, and the headline
// says once that the exchange was shut.
test("a scan on a shut exchange: the last session's close is not a stale mark", () => {
  const adopted = J.holidays();
  try {
    J.setHolidays(TABLE.holidays);
    const age = (mkt, day) => J.shutAge(mkt, day);
    assert.equal(age("asx", "2026-12-25"), 1);            // Fri: Thursday's close is the newest there is
    assert.equal(age("nasdaq", "2026-12-25"), 1);
    assert.equal(age("asx", "2026-12-28"), 4);            // Mon (Boxing Day observed): Sun, Sat, Christmas Day, then Thu 24
    assert.equal(age("nasdaq", "2026-12-28"), 0);         // New York trades that Monday
    assert.equal(age("asx", "2027-03-29"), 4);            // Easter Monday: back past the weekend and Good Friday
    assert.equal(age("nasdaq", "2026-11-26"), 1);         // Thanksgiving
    assert.equal(age("asx", "2026-11-26"), 0);            // ... an ordinary ASX session
    assert.equal(age("asx", "2026-12-24"), 0);            // a half day is a session
    // a plain weekend gets no allowance (unchanged): scheduled scans do not run
    // then, and one started by hand still badges every stock row
    assert.equal(age("asx", "2026-12-26"), 0);
    assert.equal(age("crypto", "2026-12-25"), 0);
    assert.equal(age("asx", undefined), 0);
    assert.equal(age("asx", "garbage"), 0);
    assert.equal(J.shutAge("asx", "2026-12-25", {}), 0, "no table, no allowance");

    J.scanDay.set("asx", "2026-12-25"); J.scanDay.set("nasdaq", "2026-12-28");
    J.scanAge.set("asx:LFG", 1); J.scanAge.set("asx:OLD", 2); J.scanAge.set("nasdaq:HSTM", 1);
    assert.equal(J.staleAge("asx", "lfg"), 0, "Thursday's close on Christmas Day is the last session's");
    assert.equal(J.staleAge("asx", "OLD"), 2, "a close older than the last session's is still stale");
    assert.equal(J.staleAge("asx", "old"), 2, "... whatever case the symbol is typed in");
    assert.equal(J.staleAge("asx", "FRESH"), 0);
    assert.equal(J.staleAge("nasdaq", "HSTM"), 1, "New York had a session that day: a day-old close is stale");
    J.scanDay.set("asx", "2026-12-24");
    assert.equal(J.staleAge("asx", "LFG"), 1, "the day before the closure nothing is waived");
    J.scanDay.delete("asx");
    assert.equal(J.staleAge("asx", "LFG"), 1, "no scan day known: nothing is waived");
  } finally {
    J.setHolidays(adopted); J.scanDay.clear(); J.scanAge.clear();
  }
});

test("the headline says once that the exchange was shut for the latest scan", () => {
  const adopted = J.holidays();
  const rows = [{ market: "asx" }, { market: "asx" }, { market: "nasdaq" }, { market: "crypto" }];
  try {
    J.setHolidays(TABLE.holidays);
    assert.equal(J.shutScanNote(rows), "", "no scan day known");
    J.scanDay.set("asx", "2026-12-25"); J.scanDay.set("nasdaq", "2026-12-25"); J.scanDay.set("crypto", "2026-12-25");
    // whole strings: the closure's OWN day, in the short form the tooltip uses
    const xmas = J.fmtDue("2026-12-25"), boxing = J.fmtDue("2026-12-28");
    assert.ok(/\bFri\b/.test(xmas) && /\b25\b/.test(xmas) && /\bMon\b/.test(boxing) && /\b28\b/.test(boxing), `${xmas} / ${boxing}`);
    assert.equal(J.shutScanNote(rows), `ASX + NASDAQ shut ${xmas} (Christmas Day): prices from the last trading day`);
    assert.equal(J.shutScanNote(rows.slice().reverse()), J.shutScanNote(rows), "one order, whatever order the book lists its rows in");
    assert.equal(J.shutScanNote(rows.slice(2)), `NASDAQ shut ${xmas} (Christmas Day): prices from the last trading day`);
    assert.equal(J.shutScanNote(rows.slice(3)), "", "crypto has no shut day");
    J.scanDay.set("asx", "2026-12-28"); J.scanDay.set("nasdaq", "2026-12-28");
    assert.equal(J.shutScanNote(rows), `ASX shut ${boxing} (Boxing Day observed): prices from the last trading day`);
    // Mon 28 Dec 2026 as the page sees it until New York opens: NASDAQ's last
    // scan ran on its Friday closure, the ASX's on its Monday one. Both are
    // named, oldest first, and the tail is said ONCE.
    J.scanDay.set("nasdaq", "2026-12-25");
    assert.equal(J.shutScanNote(rows),
      `NASDAQ shut ${xmas} (Christmas Day) \u00b7 ASX shut ${boxing} (Boxing Day observed): prices from the last trading day`);
    assert.equal(J.shutScanNote(rows).split("prices from the last trading day").length, 2);
    // a book already marked off a bar dated AFTER the closure has moved on: the note is left out
    // for that market whatever the prices file says (the service worker can hand back an old one)
    const marked = (asx, nasdaq) => rows.map((r) => Object.assign({}, r,
      { last_mark_day: r.market === "asx" ? asx : r.market === "nasdaq" ? nasdaq : undefined }));
    assert.equal(J.shutScanNote(marked("2026-12-29", "2026-12-24")), `NASDAQ shut ${xmas} (Christmas Day): prices from the last trading day`);
    assert.equal(J.shutScanNote(marked("2026-12-24", "2026-12-28")), `ASX shut ${boxing} (Boxing Day observed): prices from the last trading day`);
    // marks off the last session's bar, off a bar dated the closure itself, or undated, are what the note describes
    for (const [a, n] of [["2026-12-24", "2026-12-24"], ["2026-12-28", "2026-12-25"], [undefined, undefined]]) {
      assert.equal(J.shutScanNote(marked(a, n)), J.shutScanNote(rows), `${a} ${n}`);
    }
    // a market whose prices file failed on the latest load is left out of the
    // note (its book may be newer than its last good scan day); the badge's
    // allowance is untouched
    J.scanAge.set("asx:LFG", 4);
    J.scanMiss.add("asx");
    assert.equal(J.shutScanNote(rows), `NASDAQ shut ${xmas} (Christmas Day): prices from the last trading day`);
    assert.equal(J.staleAge("asx", "LFG"), 0);
    J.scanMiss.add("nasdaq");
    assert.equal(J.shutScanNote(rows), "");
    J.scanMiss.clear();
    J.scanDay.set("asx", "2026-12-29"); J.scanDay.set("nasdaq", "2026-12-29");
    assert.equal(J.shutScanNote(rows), "", "an ordinary session says nothing");
    J.setHolidays({});
    J.scanDay.set("asx", "2026-12-25");
    assert.equal(J.shutScanNote(rows), "", "no table adopted: nothing claimed");
  } finally {
    J.setHolidays(adopted); J.scanDay.clear(); J.scanAge.clear(); J.scanMiss.clear();
  }
});

// The page is read in Melbourne and the suite runs in UTC (CI): a shut day is a
// date in the MARKET's calendar, so the browser's own zone must not move it.
// West of UTC a local-time getter reads the day before; far east, the day after.
test("a shut day is the same day in any browser time zone", () => {
  const was = process.env.TZ, adopted = J.holidays();
  try {
    J.setHolidays(TABLE.holidays);
    for (const tz of ["America/Los_Angeles", "Pacific/Kiritimati", "Australia/Melbourne"]) {
      process.env.TZ = tz;
      assert.notEqual(new Date(dayMs("2026-12-25")).getTimezoneOffset(), 0, `${tz}: the zone switch did not take`);
      assert.equal(J.noSession("nasdaq", dayMs("2026-12-25")), true, `${tz}: Christmas Day`);
      assert.equal(J.holidayOf("nasdaq", dayMs("2026-12-25")), "Christmas Day", tz);
      assert.equal(J.noSession("nasdaq", dayMs("2026-12-24")), false, `${tz}: Christmas Eve is a session`);
      assert.equal(J.noSession("nasdaq", dayMs("2026-12-26")), true, `${tz}: Saturday`);
      assert.equal(J.noSession("nasdaq", dayMs("2026-12-28")), false, `${tz}: Monday 28 Dec is a session`);
      assert.equal(J.noSession("asx", dayMs("2026-12-28")), true, `${tz}: Boxing Day (observed)`);
      withHold(28, () => assert.equal(J.timeStopOf(row(XMAS), Date.parse("2026-12-22" + NOON)).due, "2026-12-28", tz));
      assert.equal(J.shutAge("asx", "2026-12-28"), 4, tz);
      assert.equal(J.shutAge("nasdaq", "2026-12-28"), 0, tz);
    }
  } finally {
    if (was === undefined) delete process.env.TZ; else process.env.TZ = was;
    J.setHolidays(adopted);
  }
});

test("journal.js hands timeStopOf to the next script on the page (window.VivekJournal)", () => {
  assert.ok(/\n  window\.VivekJournal = \{ timeStopOf, marketDay \};\n/.test(SRC), "the export stalled.js reads is gone");
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const a = html.indexOf('src="js/journal.js?'), b = html.indexOf('src="js/stalled.js?');
  assert.ok(a > 0 && b > a, "stalled.js must load after journal.js (it reads window.VivekJournal when it renders)");
});

console.log("\n── the journal's time-stop countdown == the engine's close day ──");

test("the table is the one the Python suite reads, and it still has cases on every edge", () => {
  const cases = TABLE.cases;
  assert.ok(Array.isArray(cases) && cases.length >= 8, "the shared case table shrank");
  const runs = cases.flatMap((c) => c.runs.map((r) => [c, r]));
  assert.ok(runs.some(([c, r]) => r.closes && r.held === c.max_hold + 1), "no day-29 close in the table");
  assert.ok(runs.some(([c, r]) => !r.closes && r.session && c.due && r.held === c.max_hold), "no day-28 hold in the table");
  assert.ok(cases.some((c) => c.market === "crypto" && c.due), "no crypto case");
  assert.ok(runs.some(([, r]) => new Date(Date.parse(r.at)).toISOString().slice(0, 10) !== r.at.slice(0, 10)),
    "no run whose market date differs from the UTC date (a UTC-calendar countdown would pass)");
  assert.ok(cases.some((c) => c.tp1_hit && c.due === null) && cases.some((c) => c.max_hold === 0 && c.due === null),
    "the runner / rule-off cases are gone");
  // shut days: a stock case whose raw day max_hold + 1 is a listed closure, a
  // run ON a closure that holds, and a crypto case due on one
  const rawDay = (c) => new Date(Date.parse(c.entry_date) + (c.max_hold + 1) * 864e5).toISOString().slice(0, 10);
  const shut = (c, day) => !!(TABLE.holidays[c.market] || {})[day];
  for (const m of ["asx", "nasdaq"]) {
    assert.ok(cases.some((c) => c.market === m && c.due && shut(c, rawDay(c)) && c.due > rawDay(c)),
      `no ${m} case whose day lands on an exchange closure`);
    assert.ok(runs.some(([c, r]) => c.market === m && shut(c, r.at.slice(0, 10)) && !r.session && !r.closes),
      `no ${m} run on a closure`);
  }
  assert.ok(cases.some((c) => c.market === "crypto" && c.due && TABLE.holidays.nasdaq[c.due]),
    "no crypto case due on a stock-market closure");
});

// (The shipped MAX_HOLD_DAYS fallback is held to config by
// tests/test_js_config_mirrors.py; every case here sets its own max_hold.)
for (const c of TABLE.cases) {
  test(`case: ${c.name}`, () => withHold(c.max_hold, () => {
    const t = row(c);
    // a case with no runs (no entry date) is still read once
    const instants = c.runs.length ? c.runs.map((r) => r.at) : ["2026-11-11T12:00:00Z"];
    for (const at of instants) {
      const ms = Date.parse(at);
      assert.ok(isFinite(ms), `${at} does not parse`);
      const ts = J.timeStopOf(t, ms);
      if (c.due === null) {
        assert.equal(ts, null, `${at}: the countdown shows a time stop the engine never applies`);
        continue;
      }
      assert.ok(ts, `${at}: no countdown on a row the engine will time-stop`);
      assert.equal(ts.due, c.due, `${at}: the countdown names ${ts.due}, the engine's day is ${c.due}`);
    }
    for (const r of c.runs) {
      const ms = Date.parse(r.at), day = r.at.slice(0, 10);
      assert.equal(J.marketDay(c.market, ms), day, `${r.at}: not read in ${c.market}'s own calendar`);
      const ts = J.timeStopOf(t, ms);
      if (ts === null) {
        assert.equal(r.closes, false, `${r.at}: the engine closes here but the journal shows no time stop`);
        continue;
      }
      assert.equal(ts.held, r.held, `${r.at}: held ${ts.held} on the journal, ${r.held} in the engine`);
      assert.equal(ts.left <= 0, day >= c.due, `${r.at}: left ${ts.left} disagrees with the due day ${c.due}`);
      assert.equal(r.closes, r.session && ts.left <= 0,
        `${r.at}: the engine ${r.closes ? "closes" : "holds"} (session ${r.session}) but the countdown reads left ${ts.left}`);
    }
  }));
}

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
