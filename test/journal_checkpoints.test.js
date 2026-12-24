#!/usr/bin/env node
/* The journal's owner items 6-9 (2026-11-02), run on the SHIPPED code.

   6  the pre-registered checkpoint strip: journal.js prEvaluate is a mirror of
      scripts/decision_pack.py evaluate(). Both are held to ONE file of shared
      cases, tests/fixtures/checkpoint_cases.json (expected verdicts produced
      by decision_pack; tests/test_checkpoint_mirror.py re-derives them in
      Python, this suite runs the JS over the same file).
   7  the cumulative-R chart, rules vs by hand, with cycle-start markers.
   8  the open table's time-stop countdown, counted the way the engine counts
      (vivek_run: a pre-TP1 row closes once it has been held MORE than
      max_hold_days in its market's calendar -- day 29, never day 28).
   9  the room to the stop and to the next target, in R of the entry risk, and
      the Now price read from the row's own mark.

   22 Dec 2026, in the "20 more" block at the foot:
   #38   the cycle switch opens on the live cycle (a saved choice still wins),
         and the record the tiles print (viewRecord: rules closes, hand closes
         apart, rules closes plus open rows at booked + open R) is held to
         scripts/decision_pack.py by a second shared file,
         tests/fixtures/record_cases.json (tests/test_journal_record_mirror.py
         re-derives it in Python); the open rows' cycle mix in the header.
   #102  the sector fold's line counting NASDAQ fills with no earnings date
         known.
   What the tiles PRINT is pinned in test/journal_money.test.js.

   Every function is sliced out of public/js/journal.js -- re-typing them here
   would test a copy.

   Run with: node test/journal_checkpoints.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");
const CASES = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../tests/fixtures/checkpoint_cases.json"), "utf8"));

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); console.log(`  ✓  ${name}`); passed++; }
  catch (e) { console.error(`  ✗  ${name}\n     ${e.message}`); failed++; }
}
function suite(name) { console.log(`\n── ${name} ──`); }
function slice(startMarker, endMarker) {
  const a = SRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — was it renamed?`);
  const b = SRC.indexOf(endMarker, a + startMarker.length);
  assert.ok(b > a, `could not find the end of "${startMarker}"`);
  return SRC.slice(a, b + endMarker.length);
}

const ctx = vm.createContext({ console, Intl, Date, Math, Number, String, JSON, BigInt });
vm.runInContext(
  // the shipped formatter memo (DTF / NF), which the sliced functions call
  slice("const _fmtMemo = new Map();", "const NF = (loc, o) => _memoFmt(Intl.NumberFormat, \"n\", loc, o);") + "\n"
  + slice("/* PREREG-BEGIN */", "/* PREREG-END */") + "\n"
  + slice("const PREREG_COHORT =", ";\n") + "\n"
  + slice("const MECHANICAL_EXITS =", ";\n") + "\n"
  + slice("function pyRound(x, nd) {", "\n  }") + "\n"
  + slice("const prR = ", ";\n") + "\n"
  + slice("const prIsRules = ", ";\n") + "\n"
  + slice("const prStr = ", ";\n") + "\n"
  + slice("const prDay = ", ";\n") + "\n"
  + slice("function prStats(rows) {", "\n  }") + "\n"
  + slice("function prSelect(rows, spec) {", "\n  }") + "\n"
  + slice("function prRead(rows, n) {", "\n  }") + "\n"
  + slice("function prTrips(pr, pool, rows, cutoff, line) {", "\n  }") + "\n"
  + slice("const prCycle = ", ";\n") + "\n"
  + slice("const prMode = ", ";\n") + "\n"
  + slice("const prEntryDay = ", ";\n") + "\n"
  + slice("const PR_HAND = ", ";\n") + "\n"
  + slice("function prHorizon(r, isOpen) {", "\n  }") + "\n"
  + slice("function prEntries(tag, closed, open) {", "\n  }") + "\n"
  + slice("function prIsoWeek(day) {", "\n  }") + "\n"
  + slice("function prCloseReader(pr, closed) {", "\n  }") + "\n"
  + slice("function prEntryReader(pr, closed, open) {", "\n  }") + "\n"
  + slice("const prVetoes = ", ";\n") + "\n"
  + slice("const prSigned = ", ";\n") + "\n"
  + slice("function prVetoReason(pr, unit, final) {", "\n  }") + "\n"
  + slice("const prUtcDay = ", ";\n") + "\n"
  + slice("const PR_NO_READ = ", ";\n") + "\n"
  + slice("function prDeadlineN(pr, rows, day) {", "\n  }") + "\n"
  + slice("function prEvaluate(pr, closed, open, day) {", "\n  }") + "\n"
  + slice("function prFsum(xs) {", "\n  }") + "\n"
  + slice("function prClusteredSe(groups) {", "\n  }") + "\n"
  + slice("const PR_MARKETS = ", ";\n") + "\n"
  + slice("function prEvaluateGo(pr, closed, open) {", "\n  }") + "\n"
  + slice("const SHADOW_MARKETS = ", ";\n") + "\n"
  + slice("function prWhatifD14(r, floor) {", "\n  }") + "\n"
  + slice("function prEvaluateShadow(pr, closed) {", "\n  }") + "\n"
  // the strip's own words
  + "var LIVE_CYCLE = 'hc4-2';\n"
  + slice("let ENTRY_CELLS =", ";\n") + "\n"
  + slice("const cellsOf = (ec) => {", "\n  };") + "\n"
  + slice("const esc = (s) =>", ";\n") + "\n"
  + slice("function prOutOfReach(pr, verdict, closed, open) {", "\n  }") + "\n"
  + slice("const OFF_BOOK = ", ";\n") + "\n"
  + slice("const prDate = ", ";\n") + "\n"
  + slice("const PREREG_FROZEN = ", ";\n") + "\n"
  + slice("function checkpointFold(d, tag, day) {", "\n  }") + "\n"
  // items 8/9 + the chart's series
  + "let MAX_HOLD_DAYS = 28;\n"
  + slice("let HOLIDAYS =", ";\n") + "\n"
  + slice("const MARKET_TZ =", ";\n") + "\n"
  + "const STOCK_TYPES = new Set(['asx', 'nasdaq']); const NONCRYPTO = new Set();\n"
  + slice("function isCryptoTrade(t) {", "\n  }") + "\n"
  + slice("function marketOf(t) {", "\n  }") + "\n"
  + slice("const finiteOr = ", ";\n") + "\n"
  + slice("function markOf(t) {", "\n  }") + "\n"
  + slice("function roomOf(t) {", "\n  }") + "\n"
  + slice("function marketDay(mkt, ms) {", "\n  }") + "\n"
  + slice("function holidayOf(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
  + slice("function noSession(mkt, dayMs, table = HOLIDAYS) {", "\n  }") + "\n"
  + slice("function timeStopOf(t, ms, hold = MAX_HOLD_DAYS, table = HOLIDAYS) {", "\n  }") + "\n"
  + slice("const round = (v, n)", ";\n") + "\n"
  + slice("const ymd = (d) =>", ";\n") + "\n"
  + slice("function exitMs(t) {", "\n  }") + "\n"
  + slice("function exitDay(t) {", "\n  }") + "\n"
  + slice("const byExit = (closed) =>", ";\n") + "\n"
  + slice("const isMechanical = ", ";\n") + "\n"
  + slice("function openedMs(t) {", "\n  }") + "\n"
  + slice("function ageText(t, nowMs) {", "\n  }") + "\n"
  + slice("function rulesHandSeries(closed) {", "\n  }") + "\n"
  + slice("function cycleStarts(d) {", "\n  }") + "\n"
  + slice("function rulesHandByCycle(closed) {", "\n  }") + "\n"
  + "this.api = { PREREG, PREREG_COHORT, pyRound, prEvaluate, prEvaluateShadow, prEvaluateGo, prIsoWeek, prClusteredSe, checkpointFold, markOf, roomOf, timeStopOf, marketDay, ageText,"
  + " rulesHandSeries, cycleStarts, rulesHandByCycle, setHold: (n) => { MAX_HOLD_DAYS = n; }, setLive: (t) => { LIVE_CYCLE = t; },"
  // the published cells, taken in the way loadBotRules takes them
  + " adopt: (j) => { ENTRY_CELLS = cellsOf(j.entry_cells); } };",
  ctx);
const J = ctx.api;

// Every key decision_pack returns must match; the mirror may add `second`
// (which read it was) for the strip's wording, nothing else.
const same = (a, b) => (a === b) || (a == null && b == null);   // 0 === -0 on purpose
const deepSame = (a, b) => (a && typeof a === "object" && b && typeof b === "object")
  ? Object.keys(b).every((k) => deepSame(a[k], b[k])) && Object.keys(a).every((k) => k in b)
  : same(a, b);
const judgedEntries = () => J.PREREG.filter((p) => p.kind === "live" || p.kind === "shadow" || p.kind === "go");
// `day` is the date a case is judged on (the file's own, or the case's): the
// one line with a deadline (PR-19) is never handed the real clock here.
const runJs = (pr, closed, open, day) => (pr.kind === "shadow" ? J.prEvaluateShadow(pr, closed)
  : pr.kind === "go" ? J.prEvaluateGo(pr, closed, open) : J.prEvaluate(pr, closed, open, day));

// ── 6. the checkpoints ───────────────────────────────────────────────────────
suite("6 · prEvaluate == decision_pack.evaluate on every shared case");

test("pyRound is Python's round() on every rounding case", () => {
  for (const [x, nd, want] of CASES.round_cases) {
    assert.ok(same(J.pyRound(x, nd), want), `round(${x}, ${nd}): JS ${J.pyRound(x, nd)} vs Python ${want}`);
  }
});

test("the shared cases are all present and every judged checkpoint is covered", () => {
  assert.ok(CASES.cases.length >= 20, "the shared case file shrank");
  const ids = judgedEntries().map((p) => p.id);
  assert.equal(ids.join(","), "PR-0,PR-1,PR-2,PR-3,PR-9,PR-10,PR-11,PR-12,PR-13,PR-14,PR-15,PR-16,PR-17,PR-18,PR-19,PR-20,PR-21");
  assert.ok(/^\d{4}-\d{2}-\d{2}$/.test(CASES.today), "the case file lost the date its cases are judged on");
  for (const c of CASES.cases) for (const id of ids) assert.ok(c.expect[id], `${c.name}: no ${id}`);
  assert.ok(CASES.cases.some((c) => c.expect["PR-16"].verdict === "TRIPPED"), "no case trips the day-14 shadow");
});

for (const c of CASES.cases) {
  test(`case: ${c.name}`, () => {
    for (const pr of judgedEntries()) {
      const got = runJs(pr, c.closed, c.open || [], c.today || CASES.today);
      const want = c.expect[pr.id];
      for (const k of Object.keys(want)) {
        assert.ok(deepSame(got[k], want[k]), `${pr.id}.${k}: JS ${JSON.stringify(got[k])} vs decision_pack ${JSON.stringify(want[k])}`);
      }
      for (const k of Object.keys(got)) {
        assert.ok(k in want || k === "second", `${pr.id}: the mirror grew a key decision_pack does not have: ${k}`);
      }
    }
  });
}

test("the checkpoints judge hc4-1 whatever cycle is current", () => {
  assert.equal(J.PREREG_COHORT.tag, "hc4-1");
  const rows = Array.from({ length: 25 }, (_, i) => ({ symbol: "S" + i, cycle: "hc4-2", timeframe: "3D",
    entry_type: "reclaim", exit_reason: "stop", realized_r: -1, exit_date: "2026-12-01", market: "asx" }));
  assert.equal(J.prEvaluate(J.PREREG[1], rows).verdict, "NOT DUE", "an hc4-2 close leaked into an hc4-1 checkpoint");
});

test("the strip is inert: no button, link or handler in checkpointLine", () => {
  const body = slice("function checkpointLine(d) {", "\n  }") + slice("function checkpointFold(d, tag, day) {", "\n  }");
  assert.ok(!/<button|<a\s|onclick|data-osort|data-closeall|addEventListener/.test(body),
    "a control appeared in the checkpoint strip — it must stay a record, never a prompt");
  assert.ok(/<details class="jr-pr-fold" data-cycle=/.test(body) && !/<details[^>]*\bopen\b/.test(body), "the fold must ship shut");
});

test("the strip hands the open rows to prEvaluate: an entry-cohort line counts a runner's horizon stamp", () => {
  // NEXT100 #5 (3 Nov): hc4-2's lines read the first n entries at their
  // horizon, and a runner still open there is valued from its stamp -- a
  // strip that passed only the closed rows would wait on it forever.
  const body = slice("function checkpointFold(d, tag, day) {", "\n  }");
  assert.ok(/prEvaluate\(p, d\.closed, d\.open, day\)/.test(body) && /prEvaluateGo\(p, d\.closed, d\.open\)/.test(body),
    "checkpointFold no longer passes the open rows");
  const live = J.PREREG.filter((p) => p.kind === "live");
  // compared as JSON: arrays built inside the vm carry its realm's prototype
  assert.equal(JSON.stringify(live.filter((p) => p.read === "entry").map((p) => p.id)),
    JSON.stringify(["PR-9", "PR-10", "PR-11", "PR-12", "PR-13", "PR-14", "PR-15", "PR-17", "PR-18", "PR-19", "PR-20"]));
  const runner = { symbol: "R", cycle: "hc4-2", timeframe: "1W", entry_type: "reclaim", market: "asx",
    entry_date: "2026-11-02", horizon: { day: "2026-12-02", held: 30, r: 2, booked: 0.4, tp1_hit: true } };
  assert.equal(J.prEvaluate(J.PREREG[10], [], [runner]).n, 1, "an open runner's stamp did not count");
  assert.equal(J.prEvaluate(J.PREREG[10], [], []).n, 0);
});

// What one checkpoint says in its fold: [the summary cell, the line's own text].
const words = (html, id) => {
  const text = (re) => ((html.match(re) || [])[1] || "").replace(/<[^>]+>/g, "").trim();
  return [text(new RegExp(`<span class="pr-cell">(${id} .*?)</span>(?=<span class="pr-cell|</summary>)`)),
    text(new RegExp(`<span class="pr-id">${id}</span>.*?<span class="pr-read">(.*?)</span>`))];
};
const h2 = (i, o) => Object.assign({ symbol: "E" + String(i).padStart(2, "0"), cycle: "hc4-2", timeframe: "1W",
  entry_type: "reclaim", market: "asx", grade: "A+", entry_date: i < 40 ? "2026-11-03" : "2026-12-01" }, o || {});

test("a waiting line counts its own first entries at the horizon, not every entry that has finished", () => {
  // 76 entries: 29 of the first 40 have finished, and so have 2 later ones
  // that stopped out early (the live book on 21 Dec)
  const done = (i) => i < 29 || i === 50 || i === 51;
  const all = Array.from({ length: 76 }, (_, i) => h2(i));
  const book = { closed: all.filter((_, i) => done(i)).map((r) => Object.assign({}, r,
                   { exit_reason: "stop", realized_r: -1, exit_date: "2026-12-10" })),
                 open: all.filter((_, i) => !done(i)) };
  assert.equal(J.prEvaluate(J.PREREG[9], book.closed, book.open).n, 31);
  const [cell, text] = words(J.checkpointFold(book, "hc4-2"), "PR-9");
  assert.equal(text, "40 of the first 40 entries in, 29 at their day-29 horizon · read once the first 40 all are");
  assert.equal(cell, "PR-9 NOT DUE 40/40 in");
});

test("a line whose cycle ended short of its next read says so instead of waiting", () => {
  // PR-3 on 21 Dec: held at 15 A closes, its second read needs 30; 25 are
  // closed and 2 still open, and hc4-1 takes no more entries
  const a = (i, o) => Object.assign(h2(i), { cycle: "hc4-1", grade: "A", entry_date: "2026-10-12" }, o);
  const shut = (n) => Array.from({ length: n }, (_, i) => a(i, { exit_reason: "time", realized_r: -0.1, exit_date: "2026-11-16" }));
  const book = { closed: shut(25), open: [a(98), a(99)] };
  const [cell, text] = words(J.checkpointFold(book, "hc4-1"), "PR-3");
  assert.equal(cell, "PR-3 HOLD cycle ended");
  assert.ok(text.endsWith(" · at most 27 of the 30 closes its next read needs: hc4-1 has ended, so the verdict stays HOLD"), text);
  // three more open rows could still make it: it goes on waiting
  const near = words(J.checkpointFold({ closed: shut(25), open: [a(95), a(96), a(97), a(98), a(99)] }, "hc4-1"), "PR-3");
  assert.equal(near[0], "PR-3 HOLD 2nd read 25/30");
  assert.ok(near[1].endsWith(" · second read at 30 closes (25 now)"), near[1]);
  // and the cycle that is running is never called ended
  assert.equal(words(J.checkpointFold({ closed: [], open: [h2(0)] }, "hc4-2"), "PR-11")[0], "PR-11 NOT DUE 0/20 in");
});

test("an entry line on HOLD counts its first n entries at day 29, not every entry taken", () => {
  // PR-12 on 22 Dec 2026: held at its first read (20 entries), 51 taken, and
  // it read "2nd read 51/40" -- overdue -- with 22 of the first 40 at day 29.
  // decision_pack: "40 of the first 40 entries in, 22 at their day-29 horizon".
  const c = (i) => h2(i, { timeframe: "3D" });
  const all = Array.from({ length: 51 }, (_, i) => c(i));
  // the first 22 finished, and so did two of the entries past the 40th, which
  // the second read never looks at
  const done = (i) => i < 22 || i === 44 || i === 45;
  const book = { closed: all.filter((_, i) => done(i)).map((r) => Object.assign({}, r,
                   { exit_reason: "time", realized_r: -0.2, exit_date: "2026-12-02" })),
                 open: all.filter((_, i) => !done(i)) };
  const pr12 = J.PREREG.find((p) => p.id === "PR-12");
  const v = J.prEvaluate(pr12, book.closed, book.open);
  assert.equal(v.verdict, "HOLD");
  assert.equal(v.entries, 51);
  const [cell, text] = words(J.checkpointFold(book, "hc4-2"), "PR-12");
  assert.equal(cell, "PR-12 HOLD 2nd read 22/40 at day 29");
  assert.ok(text.endsWith(" · second read once the first 40 entries are at day 29 (22 now)"), text);
  assert.ok(!/51/.test(cell + text), "the entries taken are back in the count: " + cell + " / " + text);
  // fewer than 40 in: still the ones that got there, out of the 40 it needs
  const early = { closed: book.closed.slice(0, 21), open: [] };
  assert.equal(words(J.checkpointFold(early, "hc4-2"), "PR-12")[0], "PR-12 HOLD 2nd read 21/40 at day 29");
});

test("a two-sided entry line says how the other side stands too: it is read only once both are there", () => {
  // PR-14 on Thu 24 Dec 2026: the 15th ASX row gets to day 29 in the ASX
  // session, the NASDAQ rows of the same days that night. "15 of the first 15
  // ... read once the first 15 all are" would read as overdue in between.
  // decision_pack: "(and 18 of the 25 nasdaq entries over the same days)".
  const shut = (r) => Object.assign({}, r, { exit_reason: "time", realized_r: -0.2, exit_date: "2026-12-02" });
  // one entry a day, ASX first, NASDAQ next: n ASX rows there, and the last
  // `waiting` of the n - 1 NASDAQ rows between them still short of it
  const day = (i) => new Date(Date.UTC(2026, 10, 3 + i)).toISOString().slice(0, 10);
  const two = (n, waiting) => {
    const rows = Array.from({ length: 2 * n + 4 }, (_, i) => h2(i, { market: i % 2 ? "nasdaq" : "asx", entry_date: day(i) }));
    const open = (i) => i > 2 * n - 2 || (i % 2 === 1 && i > 2 * (n - 1 - waiting));
    return { closed: rows.filter((_, i) => !open(i)).map(shut), open: rows.filter((_, i) => open(i)) };
  };
  const at = (book) => words(J.checkpointFold(book, "hc4-2"), "PR-14");
  const book = two(15, 3), pr14 = J.PREREG.find((p) => p.id === "PR-14");
  assert.equal(J.prEvaluate(pr14, book.closed, book.open).verdict, "NOT DUE");
  assert.equal(at(book)[1], "15 of the first 15 entries in, 15 at their day-29 horizon "
    + "(and 11 of the 14 NASDAQ entries over the same days) \u00b7 read once all are");
  // the last of them there, it is read; and the second read waits the same way
  assert.equal(J.prEvaluate(pr14, two(15, 0).closed, two(15, 0).open).verdict, "HOLD");
  const [cell, text] = at(two(30, 5));
  assert.equal(cell, "PR-14 HOLD 2nd read 30/30 at day 29");
  assert.ok(text.endsWith(" \u00b7 second read once the first 30 entries are at day 29 "
    + "(30 now, and 24 of the 29 NASDAQ entries over the same days)"), text);
  // short of its first n entries there is no last day to count the other side up to
  assert.ok(!/NASDAQ entries/.test(at({ closed: [], open: book.open })[1]));
});

test("a line whose response the published rules already carry says so, and no other line does", () => {
  // 22 Dec 2026: hc4-3 dropped the 3D reclaim, and the strip went on telling
  // him to drop it: PR-1 TRIPPED, PR-12 waiting for its second read. The note
  // comes off bot_rules.json entry_cells, so it follows the next cell change.
  const book = { closed: [], open: [h2(0), h2(1, { cycle: "hc4-1" }), h2(2, { cycle: "hc4-4" })] };
  const NOTE = " \u00b7 already done: the live cycle no longer trades this setup";
  const asks = (entry_cells) => {
    J.adopt({ entry_cells });
    const out = {};
    for (const tag of ["hc4-1", "hc4-2", "hc4-4"]) {
      for (const m of J.checkpointFold(book, tag, CASES.today).matchAll(/<span class="pr-id">([^<]+)<\/span>.*?<span class="pr-act">(.*?)<\/span>/g)) out[m[1]] = m[2];
    }
    return out;
  };
  const noted = (cells) => Object.entries(asks(cells)).filter(([, t]) => t.endsWith(NOTE)).map(([id]) => id).join(",");
  const hc43 = { "1W": ["reclaim", "break"], "1D": ["break"] };
  try {
    const got = asks(hc43), want = "Pre-registered response: drop 3D reclaim from the entry cells for new entries" + NOTE;
    assert.equal(got["PR-1"], want);
    assert.equal(got["PR-12"], want);
    assert.equal(noted(hc43), "PR-1,PR-12");
    assert.equal(Object.keys(got).length, J.PREREG.length, "a checkpoint is no longer drawn");
    // the cell still traded, or back in the rules: the line asks as it was frozen
    const back = { "1W": ["reclaim", "break"], "3D": ["reclaim"], "1D": ["break"] };
    assert.equal(noted(back), "");
    assert.equal(asks(back)["PR-1"], "Pre-registered response: drop 3D reclaim from the entry cells for new entries");
    // the next change: another cell goes, and its own line says so
    assert.equal(noted({ "1W": ["reclaim", "break"], "3D": ["reclaim"] }), "PR-13");
    // a line about anything else (the ASX, the A grade, the whole cycle) never carries it
    // (PR-19 pools two setups and is never marked: dropping one of them does not answer it)
    assert.equal(noted({ "4H": ["retest"] }), "PR-1,PR-10,PR-11,PR-12,PR-13,PR-18");
  } finally { J.adopt({ entry_cells: hc43 }); }
  // display only: the register's words are as frozen, and the evaluator reads no cells
  assert.equal(J.PREREG.find((p) => p.id === "PR-1").action, "drop 3D reclaim from the entry cells for new entries");
  assert.ok(!/ENTRY_CELLS|already done/.test(slice("/* PREREG-BEGIN */", "/* PREREG-END */") + slice("function prEvaluate(pr, closed, open, day) {", "\n  }")));
  assert.ok(/const cells = cellsOf\(j\.entry_cells\);\s*if \(cells\) ENTRY_CELLS = cells;/.test(SRC), "loadBotRules no longer adopts the published cells");
});

// ── hc4-4's lines, frozen 24 Dec 2026 (PR-17..PR-21) ─────────────────────────
const caseOf = (name) => {
  const c = CASES.cases.find((x) => x.name === "hc4-4: " + name);
  assert.ok(c, `the shared case "${name}" is gone`);
  return c;
};
const foldOf = (name) => {
  const c = caseOf(name);
  return J.checkpointFold({ closed: c.closed, open: c.open || [] }, "hc4-4", c.today || CASES.today);
};
const live4 = (fn) => { J.setLive("hc4-4"); try { fn(); } finally { J.setLive("hc4-2"); } };

test("hc4-4's five lines are the register's, read by entry, and their fold waits for the cycle's first row", () => {
  const mine = J.PREREG.filter((p) => p.cycle === "hc4-4");
  assert.equal(mine.map((p) => `${p.id}:${p.kind}`).join(","), "PR-17:live,PR-18:live,PR-19:live,PR-20:live,PR-21:go");
  assert.ok(mine.every((p) => p.read === "entry" && p.se === "week"));
  const go = mine[4];
  assert.equal(go.se_mult, 2.5, "the GO line clears 2.5 standard errors, not 1.645");
  assert.equal([go.min_n, go.min_weeks, go.market_min_n, go.market_floor, go.max_n].join(","), "150,20,40,-0.1,300");
  assert.equal(J.PREREG.filter((p) => p.cycle === "hc4-3").length, 0, "nothing is registered against hc4-3");
  // while the live tag is still hc4-3 (or anything else) and no row is tagged hc4-4: no fold at all
  const hc43 = { closed: [], open: [h2(0, { cycle: "hc4-3" })] };
  assert.equal(J.checkpointFold(hc43, "hc4-4", CASES.today), "");
  // and an hc4-3 row is never one of their entries
  for (const p of mine) {
    const v = p.kind === "go" ? J.prEvaluateGo(p, [], hc43.open) : J.prEvaluate(p, [], hc43.open, CASES.today);
    assert.equal(`${v.verdict} ${v.entries}`, "NOT DUE 0", p.id);
  }
});

test("the hc4-4 fold says what each waiting line waits for, in its own words", () => live4(() => {
  const html = J.checkpointFold({ closed: [], open: [h2(0, { cycle: "hc4-4", entry_date: "2026-12-28" })] }, "hc4-4", CASES.today);
  assert.ok(html.includes('hc4-4 checkpoints <span class="pr-frozen">frozen 24 Dec</span>'), "the fold lost its frozen date");
  assert.equal(words(html, "PR-17")[0], "PR-17 NOT DUE 1/40 in");
  // (the date is printed in the reader's own locale: "31 Mar" or "Mar 31")
  assert.ok(/^0 of the first 15 entries in, 0 at their day-29 horizon \u00b7 read once the first 15 all are, or on the entries taken by (31 Mar|Mar 31) if that comes first \(under 10 by then: cannot be read live, decide from the replay\)$/.test(words(html, "PR-19")[1]), words(html, "PR-19")[1]);
  assert.equal(words(html, "PR-20")[0], "PR-20 NOT DUE 1/15 in");
  const [cell, text] = words(html, "PR-21");
  assert.equal(cell, "PR-21 NOT DUE 1/150 in");
  assert.equal(text, "1 of the first 150 entries in, 0 at their day-29 horizon, over 1 entry week \u00b7 PASS needs the average R, "
    + "less 2.5 standard errors taken from entry weeks, above 0, over 20 or more entry weeks, and no market with 40 or more entries "
    + "under -0.10R \u00b7 read once at 150 entries over 20 or more entry weeks, and once more at 300");
  assert.ok(html.includes("Written down: not passed by 300 entries: the rule set is replaced, not tuned"));
}));

test("PR-19's deadline is judged on the day it is handed, never on the clock", () => live4(() => {
  const c = caseOf("PR-19 a hand close before its horizon is not one of the 10");
  const pr = J.PREREG.find((p) => p.id === "PR-19");
  const at = (day) => J.prEvaluate(pr, c.closed, [], day).verdict;
  assert.equal(at("2027-03-31"), "NOT DUE", "on 31 Mar itself the deadline has not passed");
  assert.equal(at("2027-04-01"), "NO READ");
  const [cell, text] = words(foldOf("PR-19 past its deadline with 9 entries cannot be read live"), "PR-19");
  assert.equal(cell, "PR-19 NO READ");
  assert.ok(/^9 entries by (31 Mar|Mar 31), under the 10 a read needs \u00b7 cannot be read live, decide from the replay$/.test(text), text);
  assert.equal(words(foldOf("PR-19 past its deadline reads the 12 entries taken by 31 Mar, later ones left out"), "PR-19")[0], "PR-19 TRIPPED");
}));

test("PR-20 trips on the gap alone and says so; the GO line prints its read", () => live4(() => {
  const [cell, text] = words(foldOf("PR-20 trips on the gap alone: ASX above -0.30R and 0.30R behind NASDAQ of the same weeks"), "PR-20");
  assert.equal(cell, "PR-20 TRIPPED");
  assert.ok(/: -0\.10R over 15 entries at their horizon vs NASDAQ \+0\.20R \u00b7 trips 0\.30R or more below NASDAQ$/.test(text), text);
  assert.ok(!/line/.test(text), "a gap-only line printed a line it does not have");
  const pass = words(foldOf("PR-21 passes at 150 entries over 22 entry weeks"), "PR-21");
  assert.equal(pass[0], "PR-21 PASS");
  assert.ok(/: \+0\.49R over 150 entries at their horizon, 22 entry weeks, standard error 0\.01R, average less 2\.5 errors \+0\.46R/.test(pass[1]), pass[1]);
  const hold = words(foldOf("PR-21 a market with 40 entries under -0.10R stops a pass"), "PR-21");
  assert.equal(hold[0], "PR-21 HOLD final read 150/300 at day 29");
  assert.ok(hold[1].includes(" \u00b7 under -0.10R: ASX \u00b7 ") && hold[1].endsWith("final read once the first 300 entries are at day 29 (150 now)"), hold[1]);
  assert.equal(words(foldOf("PR-21 not passed at 300 entries"), "PR-21")[0], "PR-21 NOT PASSED");
}));

test("the week helpers are Python's: ISO weeks over a year end, and the week-clustered error", () => {
  const wk = { "2026-12-28": "2026-W53", "2027-01-03": "2026-W53", "2027-01-04": "2027-W01", "2024-12-30": "2025-W01",
               "2027-02-30": null, "": null, "2027-3-1": null };
  for (const [d, want] of Object.entries(wk)) assert.equal(J.prIsoWeek(d), want, d);
  // tests/test_alert_edge_report.py's hand-worked figure for clustered_se
  const se = J.prClusteredSe([[0.10, 0.06], [-0.02], [-0.06]]);
  const mean = 0.02, dev = [0.12, -0.04, -0.08];
  assert.ok(Math.abs(se - Math.sqrt(3 / 2 * dev.reduce((a, d) => a + d * d, 0)) / 4) < 1e-12, String(se) + " " + mean);
  assert.ok(Number.isNaN(J.prClusteredSe([[0.1, 0.2]])), "one week is one draw: no error");
});

test("no hc4-4 string says 'today', and the strip stays a record", () => {
  const body = slice("function checkpointFold(d, tag, day) {", "\n  }") + slice("/* PREREG-BEGIN */", "/* PREREG-END */");
  const strings = body.match(/(["'`])(?:\\.|(?!\1).)*\1/g) || [];
  assert.ok(strings.length > 50 && !strings.some((t) => /\btoday\b/i.test(t)), "a checkpoint string says today");
});

test("renderSide draws it beside the cycle board and keeps the fold's state over a repaint", () => {
  const body = slice("function renderSide(side, viewOnly) {", "\n  }");
  // d0 = the whole book: the cycle switch (2 Nov) narrows the stats, the
  // curve and the closed table, never the checkpoints.
  assert.ok(/host\.insertAdjacentHTML\("beforebegin", checkpointLine\(d0\)\)/.test(body), "renderSide no longer draws the strip");
  assert.ok(/document\.querySelectorAll\("#bot-pr"\)\.forEach\(\(el\) => el\.remove\(\)\)/.test(body),
    "no remove-before-insert for #bot-pr — every 3-minute refresh would stack another strip");
  assert.ok(/const prOpen = \[\.\.\.document\.querySelectorAll\("#bot-pr details\[open\]"\)\]\.map\(\(f\) => f\.dataset\.cycle\)/.test(body),
    "an open fold would snap shut on every repaint");
});

test("the dead n/30 review line is gone, host and all", () => {
  const code = SRC.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  assert.ok(!/review-checkpoint/.test(code), "the #review-checkpoint writer is back");
  assert.ok(!/Strategy review checkpoint:/.test(code), "the n/30 wording is back");
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(!/review-checkpoint/.test(html));
});

// ── 8. the time stop ─────────────────────────────────────────────────────────
suite("8 · the time-stop countdown counts the way the engine does");

// 2026-11-02 12:00 UTC: 23:00 Sydney (Nov 2), 07:00 New York (Nov 2).
const NOW = Date.parse("2026-11-02T12:00:00Z");
const pos = (o) => Object.assign({ symbol: "X", market: "nasdaq", direction: "long", entry: 10, stop: 9,
  risk: 1, tp1: 11, tp2: 12, tp3: 13, last_mark: 10.5, entry_date: "2026-10-13" }, o || {});

test("day 29 is the time-stop day, not day 28", () => {
  // entered Tue 13 Oct: day 28 is Tue 10 Nov (held, not closed), day 29 Wed 11 Nov
  const t = J.timeStopOf(pos(), NOW);
  assert.equal(t.due, "2026-11-11");
  assert.equal(t.left, 9);
  assert.equal(t.held, 20);
});

test("a stock whose day 29 is a weekend goes at the next session", () => {
  // entered Fri 2 Oct: day 29 is Sat 31 Oct -> Mon 2 Nov
  assert.equal(J.timeStopOf(pos({ entry_date: "2026-10-02" }), NOW).due, "2026-11-02");
  // crypto has no weekend
  assert.equal(J.timeStopOf(pos({ market: "crypto", entry_date: "2026-10-02" }), NOW).due, "2026-10-31");
});

test("past the day it reads due (left <= 0)", () => {
  assert.ok(J.timeStopOf(pos({ entry_date: "2026-10-02" }), NOW).left <= 0);
});

test("a runner past TP1 has no time stop, and 0 switches it off", () => {
  assert.equal(J.timeStopOf(pos({ tp1_hit: true }), NOW), null);
  J.setHold(0);
  try { assert.equal(J.timeStopOf(pos(), NOW), null); } finally { J.setHold(28); }
});

test("the age under Opened is the time stop's own day count, so the table and the strip show one number", () => {
  // The live book at 23:50 Melbourne on Tue 22 Dec 2026. Hours since the fill,
  // rounded, read NHF 48d beside "47d held" in the stalled strip and TNE 28d
  // beside a time-stop tooltip saying 27; rounded DOWN, GO would read 26d
  // beside 27 (its fill was 26 days and 21 hours earlier).
  const at = Date.parse("2026-12-22T12:50:00Z");
  const nhf = { market: "asx", entry_date: "2026-11-05", opened_at: "2026-11-05T00:18:31+00:00", tp1_hit: true };
  const tne = { market: "asx", entry_date: "2026-11-25", opened_at: "2026-11-25T00:17:26+00:00" };
  const go = { market: "nasdaq", entry_date: "2026-11-25", opened_at: "2026-11-25T15:44:10+00:00" };
  const coin = { market: "crypto", entry_date: "2026-12-01", opened_at: "2026-12-01T00:01:04+00:00" };
  assert.deepEqual([nhf, tne, go, coin].map((t) => J.ageText(t, at)), ["47d", "27d", "27d", "21d"]);
  for (const t of [tne, go, coin]) assert.equal(J.ageText(t, at), `${J.timeStopOf(t, at).held}d`, t.market);
});

test("the first day is hours, rounded down; no fill time or one still ahead is a dash", () => {
  const t = { market: "nasdaq", entry_date: "2026-12-21", opened_at: "2026-12-21T15:45:00Z" };
  const fill = Date.parse(t.opened_at), h = 3.6e6;
  assert.deepEqual([0, 0.9, 23.9, 24].map((x) => J.ageText(t, fill + x * h)), ["0h", "0h", "23h", "1d"]);
  assert.equal(J.ageText(t, fill - h), "\u2014");
  assert.equal(J.ageText({ market: "nasdaq" }, fill), "\u2014");
  // no usable entry date: whole days since the fill
  assert.equal(J.ageText({ market: "nasdaq", entry_date: "soon", opened_at: t.opened_at }, fill + 47.9 * h), "1d");
});

test("the Opened cell prints that age, and the rounded one is gone", () => {
  assert.ok(SRC.includes('<span class="num-sub jr-age">${ageText(t, nowMs)}</span>'), "the Opened cell lost its age");
  assert.ok(!/durText/.test(SRC), "durText is back: hours since the fill, rounded, disagree with the strip");
});

test("days are counted in the MARKET's calendar, not the viewer's", () => {
  // 2026-11-02T14:00Z is already 3 Nov in Sydney but still 2 Nov in New York
  const at = Date.parse("2026-11-02T14:00:00Z");
  assert.equal(J.marketDay("asx", at), "2026-11-03");
  assert.equal(J.marketDay("nasdaq", at), "2026-11-02");
  const asx = J.timeStopOf(pos({ market: "asx" }), at), us = J.timeStopOf(pos(), at);
  assert.equal(asx.left, us.left - 1);
});

test("the time sort and the stalled strip agree on the day (held > max, not >=)", () => {
  const st = fs.readFileSync(path.resolve(__dirname, "../public/js/stalled.js"), "utf8");
  assert.ok(/maxHold \+ 1 - held/.test(st), "stalled.js counts to day 28 again — the two surfaces would disagree");
});

// ── 9. room to the stop and the target ───────────────────────────────────────
suite("9 · room to the stop / next target, in R of the entry risk");

test("a fresh long: price room to the stop and to TP1", () => {
  const r = J.roomOf(pos());
  assert.equal(r.stop, 1.5);
  assert.equal(r.target, 0.5);
  assert.equal(r.tp, "TP1");
});

test("past TP1 the target is TP2 and the stop distance is to the moved stop", () => {
  const r = J.roomOf(pos({ tp1_hit: true, stop: 10, last_mark: 11.5 }));
  assert.equal(r.tp, "TP2");
  assert.equal(r.target, 0.5);
  assert.equal(r.stop, 1.5);
});

test("past TP3 there is no target left", () => {
  const r = J.roomOf(pos({ tp1_hit: true, tp2_hit: true, tp3_hit: true, last_mark: 14 }));
  assert.equal(r.target, null);
  assert.equal(r.tp, null);
});

test("no mark or no risk is UNKNOWN (null), never zero", () => {
  const r = J.roomOf(pos({ last_mark: null, unreal_r: null }));
  assert.equal(r.stop, null);
  assert.equal(J.roomOf(pos({ risk: 0 })).stop, null);
});

test("Now is the row's own mark — not entry + unreal_r x risk, which shrinks a part-booked runner", () => {
  // booked 25% at TP1: unreal_r is scaled to the 75% still open
  const t = pos({ last_mark: 12, unreal_r: 1.5, booked_pct: 0.25, tp1_hit: true });
  assert.equal(J.markOf(t), 12);
  // without a mark, the fallback undoes the scaling instead of reading 11.5
  assert.equal(J.markOf(Object.assign({}, t, { last_mark: null })), 12);
});

// ── 7. the chart's series ────────────────────────────────────────────────────
suite("7 · cumulative R, rules vs by hand");

const cl = (sym, r, reason, exit, cycle, entry) => ({ symbol: sym, realized_r: r, exit_reason: reason,
  exit_date: exit, cycle, entry_date: entry || exit, status: "closed" });

test("one point per exit day, both running totals, the journal's own rules/hand split", () => {
  const pts = J.rulesHandSeries([
    cl("A", -1, "stop", "2026-09-01"), cl("B", 0.5, "manual", "2026-09-01"),
    cl("C", 0.25, "time", "2026-09-03"), cl("D", 1, undefined, "2026-09-04"),
  ]);
  // compared as JSON: arrays built inside the vm carry its realm's prototype
  assert.equal(JSON.stringify(pts.map((p) => [p.day, p.rules, p.hand, p.rn, p.hn])), JSON.stringify([
    ["2026-09-01", -1, 0.5, 1, 1], ["2026-09-03", -0.75, 0.5, 2, 1], ["2026-09-04", -0.75, 1.5, 2, 2]]));
});

test("cycle starts are each tag's first entry date, read off the rows", () => {
  const s = J.cycleStarts({ open: [{ cycle: "hc4-1", entry_date: "2026-09-22" }],
    closed: [cl("A", 0, "stop", "2026-09-30", "hc4-1", "2026-09-21"), cl("B", 0, "stop", "2026-08-20", "w3-1", "2026-08-03"),
             cl("C", 0, "stop", "2026-07-20", null, "2026-07-01")] });
  assert.equal(JSON.stringify(s.map((x) => [x.tag, x.day])), JSON.stringify([["w3-1", "2026-08-03"], ["hc4-1", "2026-09-21"]]));
});

test("the table view totals each cycle (untagged rows = before the cycles)", () => {
  const t = J.rulesHandByCycle([cl("A", -1, "stop", "2026-09-01", "w3-1"), cl("B", 2, "manual", "2026-09-02", "w3-1"),
                                cl("C", 0.5, "time", "2026-07-02", null)]);
  const w3 = t.find((x) => x.cycle === "w3-1"), pre = t.find((x) => x.cycle === "");
  assert.deepEqual([w3.rn, w3.rr, w3.hn, w3.hr], [1, -1, 1, 2]);
  assert.deepEqual([pre.rn, pre.rr], [1, 0.5]);
});

test("one R axis: the chart draws no $ and no second scale", () => {
  const body = slice("function drawRulesHand(elId, d) {", "\n  }");
  assert.ok(!/dollarsOf|risk_usd|unreal_usd/.test(body), "a $ series crept into the R chart");
  assert.equal((body.match(/const Y = /g) || []).length, 1, "a second y-scale appeared");
});

test("the hover layer reads both lines, and builds its text with textContent", () => {
  const body = slice("function rhShow(i) {", "\n  }");
  assert.ok(/\["rules", "rules"/.test(body) && /\["hand", "by hand"/.test(body));
  assert.ok(!/innerHTML/.test(body), "the tooltip must not build markup from strings");
});

// ── 10. the deck's per-cell record ───────────────────────────────────────────
suite("10 · the deck's live per-cell record == the journal's cycle board");

const APP = fs.readFileSync(path.resolve(__dirname, "../public/js/app.js"), "utf8");
function sliceFrom(src, startMarker, endMarker) {
  const a = src.indexOf(startMarker);
  assert.ok(a >= 0, `missing "${startMarker}"`);
  const b = src.indexOf(endMarker, a + startMarker.length);
  return src.slice(a, b + endMarker.length);
}

test("app.js cellRecord counts exactly what journal.js cycleCells counts, cell by cell", () => {
  const cellRecord = new Function("return (" + sliceFrom(APP, "const cellRecord = (b, tag, rules) => {", "\n  };")
    .replace("const cellRecord = ", "").slice(0, -1) + ");")();
  const board = new Function(
    sliceFrom(SRC, "const MECHANICAL_EXITS =", ";\n") + "\n"
    + sliceFrom(SRC, "function cycleCells(d, tag, cells) {", "\n  }") + "\nreturn cycleCells;")();
  const live = CASES.cases.find((c) => c.name.startsWith("live book")).closed;
  const extra = [   // what the board must ignore too: other cycles, hand closes, no reason
    { cycle: "hc4-1", timeframe: "3D", entry_type: "reclaim", exit_reason: "manual", realized_r: 5 },
    { cycle: "hc4-1", timeframe: "1W", entry_type: "reclaim", realized_r: 3 },
    { cycle: "w3-1", timeframe: "3D", entry_type: "reclaim", exit_reason: "stop", realized_r: -1 },
  ];
  const book = { open: [], closed: live.concat(extra) };
  const cells = [["1W", "reclaim"], ["1W", "break"], ["3D", "reclaim"], ["1D", "break"]];
  const rec = cellRecord(book, "hc4-1");
  const rows = board(book, "hc4-1", cells);
  for (const c of rows.filter((x) => x.tf)) {
    const k = `${c.tf} ${c.et}`;
    const mine = rec[k] || { n: 0, r: 0 };
    assert.equal(mine.n, c.rules, `${k}: deck n=${mine.n} vs board ${c.rules}`);
    assert.ok(Math.abs(mine.r - c.rulesR) < 1e-9, `${k}: deck ${mine.r} vs board ${c.rulesR}`);
  }
  // and the live numbers the owner was given: 3D reclaim 30 rules closes, -10.78R
  assert.equal(rec["3D reclaim"].n, 30);
  assert.ok(Math.abs(rec["3D reclaim"].r - -10.78) < 0.01, String(rec["3D reclaim"].r));
});

test("the record rides the High-conviction badge's title and the expanded panel, not the chip strip", () => {
  const badge = sliceFrom(APP, "function hiconvBadge(r) {", "\n  }");
  assert.ok(/cellRecordNote\(cell\)/.test(badge), "the badge title no longer carries the live record");
  // PR-6 (owner, 2026-11-02): the badge is a plain "Bot cell" tag -- no gold,
  // no stacked marks -- and it is SHORTER than the old label, so the phone's
  // two-whole-chip fit (UI100 #32) only gets easier.
  assert.ok(/`Bot cell\$\{cells\.length > 1 \? ` ×\$\{cells\.length\}` : ""\}\$\{nt \? ` · \$\{esc\(nt\.short\)\}` : ""\}<\/span>`;/.test(badge),
    "the bot-cell tag's visible label changed");
  // 2 Nov: the "not taken" reason rides INSIDE the tag (no new chip), so its
  // words stay short enough for the phone's two whole chips.
  const nt = sliceFrom(APP, "const NOT_TAKEN = {", "\n  };");
  const shorts = [...nt.matchAll(/^\s+\w+: \["([^"]+)",/gm)].map((m) => m[1]);
  assert.ok(shorts.length >= 10 && shorts.every((w) => w.length <= 12), JSON.stringify(shorts));
  assert.ok(!/🎯|High conviction<\/span>/.test(badge.replace(/\/\/[^\n]*/g, "")),
    "the demoted badge is gold again");
  const detail = sliceFrom(APP, "function detailHtmlVivek(r) {", "\n  }");
  assert.ok(/cellRecordNote\(cell, true\)/.test(detail) && /vk-cellrec/.test(detail),
    "the expanded panel lost its per-cell record chip");
});

test("no rules file, no note: the cycle is never guessed", () => {
  assert.ok(/const tag = rules && typeof rules\.cycle_tag === "string" \? rules\.cycle_tag\.trim\(\) : "";/.test(APP));
  assert.ok(/const rec = tag \? \{ tag, cells: cellRecord\(b, tag, rules\) \} : null;/.test(APP));
});

test("the deck's cell record counts the PUBLISHED rules exits (NEXT100 #9)", () => {
  const cellRecord = new Function("return (" + sliceFrom(APP, "const cellRecord = (b, tag, rules) => {", "\n  };")
    .replace("const cellRecord = ", "").slice(0, -1) + ");")();
  const row = (exit_reason, realized_r) => ({ cycle: "hc4-3", timeframe: "3D", entry_type: "reclaim",
    exit_reason, realized_r });
  const book = { closed: [row("stop", -1), row("d14", 0.25), row("manual", 2)] };
  // no rules file: the fallback list -- a new reason is not yet a rules exit
  assert.deepEqual(cellRecord(book, "hc4-3")["3D reclaim"], { n: 1, r: -1 });
  // a published list that names it: counted, and "manual" still never is
  const pub = { rules_exits: ["stop", "time", "trail", "target", "d14"] };
  assert.deepEqual(cellRecord(book, "hc4-3", pub)["3D reclaim"], { n: 2, r: -0.75 });
  // empty, malformed or blank lists keep the fallback rather than count nothing
  for (const bad of [[], "stop", [1, 2], [" "], null]) {
    assert.deepEqual(cellRecord(book, "hc4-3", { rules_exits: bad })["3D reclaim"], { n: 1, r: -1 },
      JSON.stringify(bad));
  }
});

// ── the owner's "20 more" (2 Nov): slots, sectors, day 14, the cycle switch ──
suite("20 more · the slots line, the sector-load fold, the day-14 sub-line, the cycle switch");
{
  const cx = vm.createContext({ console, Intl, Date, Math, Number, String, JSON, Object, Array, isFinite });
  vm.runInContext(
    slice("const esc = (s) =>", ";\n") + "\n" + slice("const rfmt = (r) =>", ";\n") + "\n"
    + slice("/* PREREG-BEGIN */", "/* PREREG-END */") + "\n"
    + "var MAX_OPEN = 60, CAPACITY = null, SECTOR_CAP = 6, LIVE_CYCLE = 'hc4-2', cycleView = 'all', cycleSaved = '';\n"
    // the switch's memory and its repaint, stubbed: a plain object for
    // localStorage (throwing on demand, as a private window does) and a
    // renderSide that only records it was asked
    + "var CYC_KEY = 'gbs:jr-cycle', store = {}, storeThrows = false, paints = [];\n"
    + "var localStorage = { setItem: (k, v) => { if (storeThrows) throw new Error('denied'); store[k] = String(v); },"
    + " removeItem: (k) => { if (storeThrows) throw new Error('denied'); delete store[k]; } };\n"
    + "function renderSide(side, viewOnly) { paints.push(viewOnly ? side : side + ' (whole page)'); }\n"
    + slice("const fmtDue = (iso) => {", "\n  };") + "\n"
    + slice("function capacityText(nOpen, begun) {", "\n  }") + "\n"
    + slice("function sectorLoadHTML() {", "\n  }") + "\n"
    + slice("function d14Sub(t) {", "\n  }") + "\n"
    + slice("function cyclesIn(d) {", "\n  }") + "\n"
    + slice("function cycleTags(d) {", "\n  }") + "\n"
    + slice("function cyclePick(d) {", "\n  }") + "\n"
    + slice("const inView = ", ";\n") + "\n"
    + slice("function pickCycle(pick) {", "\n  }") + "\n"
    // the record: decision_pack's mirrors, then the page's own reading of them
    + slice("const MECHANICAL_EXITS =", ";\n") + "\n"
    + slice("function pyRound(x, nd) {", "\n  }") + "\n"
    + slice("const prR = ", ";\n") + "\n"
    + slice("const prIsRules = ", ";\n") + "\n"
    + slice("const openRowR = ", ";\n") + "\n"
    + slice("function viewRecord(d) {", "\n  }") + "\n"
    + slice("function openMix(open, tail) {", "\n  }") + "\n"
    // the earnings line in the sector fold
    + slice("const STOCK_TYPES = ", ";\n") + "\n"
    + slice("const NONCRYPTO = ", ";\n") + "\n"
    + slice("function isCryptoTrade(t) {", "\n  }") + "\n"
    + slice("function marketOf(t) {", "\n  }") + "\n"
    + slice("function earningsSeen(rows) {", "\n  }") + "\n"
    + slice("function earningsLineHTML(open, closed) {", "\n  }") + "\n"
    + "this.J2 = { capacityText, sectorLoadHTML, d14Sub, cyclesIn, cycleTags, cyclePick, inView, pickCycle,"
    + " pyRound, viewRecord, openRowR, openMix, earningsSeen, earningsLineHTML,"
    + " view: () => cycleView, saved: () => cycleSaved, store: () => ({ ...store }), paints: () => paints.slice(),"
    + " set: (k, v) => { eval(k + ' = v'); } };", cx);
  const J2 = cx.J2;
  const DUE = [["2026-11-11", 2], ["2026-11-12", 1], ["2026-11-16", 9], ["2026-11-18", 3], ["2026-11-19", 5], ["2026-11-25", 7]];

  test("a full book says when slots free, on the engine's days, and what takes the first one", () => {
    J2.set("CAPACITY", { time_stops_due: DUE });
    const t = J2.capacityText(60);
    assert.ok(t.startsWith("60 of 60 slots · full. Slots free as time stops fall due (each market's own date): Wed 11 Nov (2) · Thu 12 Nov (1) · Mon 16 Nov (9) · Wed 18 Nov (3) · 12 more by Wed 25 Nov"), t);
    assert.ok(/unless a stop or TP1 comes first\. hc4-2 takes its first trade in the first free slot\.$/.test(t), t);
    assert.equal(J2.capacityText(60, true), t.replace(" hc4-2 takes its first trade in the first free slot.", ""),
      "once the cycle has a trade there is no first one to come");
    assert.equal(J2.capacityText(57), "3 of 60 slots free.");
    J2.set("CAPACITY", null);
    assert.equal(J2.capacityText(60), "60 of 60 slots · full.", "no capacity block: no guessed day");
    J2.set("MAX_OPEN", null);
    assert.equal(J2.capacityText(60), "", "no cap known: nothing at all");
    J2.set("MAX_OPEN", 60);
  });

  test("the sector fold marks every GICS sector at the cap, per market", () => {
    J2.set("CAPACITY", { sector_load: { nasdaq: { "health care": 6, financials: 6, industrials: 5 }, asx: { materials: 5 } } });
    const { html, full } = J2.sectorLoadHTML();
    assert.equal(full, 2);
    assert.ok(html.indexOf("<b>ASX</b>") < html.indexOf("<b>NASDAQ</b>"));
    assert.match(html, /<span class="jr-sec jr-sec-full">financials 6\/6<\/span> · <span class="jr-sec jr-sec-full">health care 6\/6<\/span> · <span class="jr-sec">industrials 5\/6<\/span>/);
    J2.set("SECTOR_CAP", 0);
    assert.equal(J2.sectorLoadHTML().html, "", "no cap published: no fold");
    J2.set("SECTOR_CAP", 6);
  });

  test("the day-14 sub-line reads the engine's stamp and says whether PR-16's cut would have closed it", () => {
    assert.equal(J2.d14Sub({}), "");
    const kept = J2.d14Sub({ d14: { day: "2026-11-02", held: 15, mfe_r: 0.624, r: 0.596, tp1_hit: false } });
    assert.match(kept, /^<span class="num-sub jr-d14" title="[^"]*would have kept it\.">d14 \+0\.60R<\/span>$/);
    const cut = J2.d14Sub({ d14: { day: "2026-11-02", held: 14, mfe_r: 0.31, r: -0.2, tp1_hit: false } });
    assert.match(cut, /jr-d14 jr-d14-cut/);
    assert.match(cut, /best under \+0\.5R/);
    assert.ok(!/jr-d14-cut/.test(J2.d14Sub({ d14: { day: "x", held: 14, mfe_r: 0.2, r: 1.1, tp1_hit: true } })),
      "past TP1 the cut never applies");
  });

  // Finding #38 (22 Dec): with nothing saved the page opens on the LIVE cycle.
  const BOOK = { closed: [{ cycle: "hc4-1", entry_date: "2026-09-22" }, { cycle: "w3-1", entry_date: "2026-08-02" }, { entry_date: "2026-07-01" }],
                 open: [{ cycle: "hc4-2", entry_date: "2026-11-03" }] };
  const pressed = (html) => (html.match(/data-cyc="([^"]*)" aria-pressed="true"/g) || []).map((m) => m.split('"')[1]);
  const pills = (html) => (html.match(/aria-pressed="(?:true|false)">([^<]*)</g) || []).map((m) => m.replace(/^[^>]*>|<$/g, ""));
  const fresh = (live, saved) => { J2.set("LIVE_CYCLE", live); J2.set("cycleSaved", saved || ""); J2.set("cycleView", "all"); };
  // values built inside the vm realm carry its prototypes: compare plain copies
  const plain = (v) => JSON.parse(JSON.stringify(v));

  test("with nothing saved the switch opens on the live cycle, and filters to it", () => {
    fresh("hc4-2");
    assert.deepEqual(plain(J2.cyclesIn(BOOK)), ["w3-1", "hc4-1", "hc4-2"]);
    const pick = J2.cyclePick(BOOK);
    assert.deepEqual(pills(pick), ["All", "w3-1", "hc4-1", "hc4-2 · live"], "oldest first, the live one named");
    assert.deepEqual(pressed(pick), ["hc4-2"], "exactly one pill pressed: the live cycle");
    assert.equal(J2.view(), "hc4-2");
    assert.equal(J2.inView(BOOK.closed).length, 0);
    assert.equal(J2.inView(BOOK.open).length, 1);
  });

  test("the live cycle has a pill, and is the default, before its first row", () => {
    fresh("hc4-3");
    assert.deepEqual(plain(J2.cycleTags(BOOK)), ["w3-1", "hc4-1", "hc4-2", "hc4-3"]);
    assert.deepEqual(plain(J2.cyclesIn(BOOK)), ["w3-1", "hc4-1", "hc4-2"], "cyclesIn stays the book's own cycles");
    const pick = J2.cyclePick(BOOK);
    assert.deepEqual(pills(pick), ["All", "w3-1", "hc4-1", "hc4-2", "hc4-3 · live"]);
    assert.deepEqual(pressed(pick), ["hc4-3"]);
    assert.equal(J2.inView(BOOK.closed).length + J2.inView(BOOK.open).length, 0, "an empty view, said in words by recordEmpty");
    // one cycle in the book and it is the live one: still a switch, All beside it
    fresh("hc4-1");
    assert.deepEqual(pills(J2.cyclePick({ closed: [{ cycle: "hc4-1" }], open: [] })), ["All", "hc4-1 · live"]);
  });

  test("a saved choice still wins: All, or a cycle the switch offers", () => {
    fresh("hc4-3", "all");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["all"]);
    assert.equal(J2.inView(BOOK.closed).length, 3, "All shows every row, the untagged ones too");
    fresh("hc4-3", "hc4-1");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-1"]);
    assert.equal(J2.inView(BOOK.closed).length, 1);
  });

  test("a saved cycle the switch no longer offers falls back to the live cycle, not to All", () => {
    fresh("hc4-3", "gone");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-3"]);
    assert.equal(J2.view(), "hc4-3");
    assert.equal(J2.saved(), "gone", "the stored choice itself is left alone: only a tap rewrites it");
  });

  test("an empty book has no switch and nothing narrowed", () => {
    fresh("hc4-3", "hc4-1");
    assert.equal(J2.cyclePick({ closed: [], open: [] }), "");
    assert.equal(J2.view(), "all");
    assert.equal(J2.cyclePick({}), "", "a book with no lists at all");
  });

  test("a tap is remembered, except the live cycle: that clears the memory so the page follows the next cycle", () => {
    fresh("hc4-3");
    J2.set("store", {}); J2.set("paints", []);
    J2.pickCycle("hc4-1");
    assert.deepEqual(plain(J2.store()), { "gbs:jr-cycle": "hc4-1" });
    assert.equal(J2.saved(), "hc4-1");
    J2.pickCycle("all");
    assert.deepEqual(plain(J2.store()), { "gbs:jr-cycle": "all" });
    J2.pickCycle("hc4-3");
    assert.deepEqual(plain(J2.store()), {}, "the live cycle is the default, so nothing is stored for it");
    assert.equal(J2.saved(), "");
    assert.deepEqual(plain(J2.paints()), ["bot", "bot", "bot"], "every tap repaints what follows the cycle, once");
    // ... so when hc4-4 starts, a viewer who last tapped the live pill is on hc4-4
    J2.set("LIVE_CYCLE", "hc4-4");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-4"]);
    // storage refused (a private window): the tap still takes effect for this page
    fresh("hc4-3");
    J2.set("storeThrows", true);
    J2.pickCycle("hc4-2");
    assert.equal(J2.saved(), "hc4-2");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-2"]);
    J2.set("storeThrows", false);
  });

  test("renderSide settles the switch before it narrows the rows, and the tiles and the curve read the rules closes alone", () => {
    const body = slice("function renderSide(side, viewOnly) {", "\n  }");
    const iPick = body.indexOf('const pickHTML = side === "bot" ? cyclePick(d0) : "";');
    const iView = body.indexOf("closed: inView(d0.closed || [])");
    assert.ok(iPick >= 0 && iView > iPick, "cyclePick must run before inView reads cycleView, or the first paint shows the last view");
    assert.ok(body.includes("const rec = viewRecord(d);"), "the record must be worked out on the narrowed rows");
    assert.ok(body.includes("const s = stats(rec.rules, d.open.length);"), "the tiles' drawdown and $ must read the rules closes");
    assert.ok(/drawEquity\(pre \+ "-equity", series\(rec\.rules\),/.test(body), "the curve must read the same rules closes as the tiles");
    assert.ok(body.includes("statCards(tiles, s, rec)") && body.includes("recordEmpty(cycleView, openMix(d0.open, false))"),
      "an empty cycle is said in words, any other view gets the tiles");
    assert.ok(body.includes("recordNote(rec, d0, cycleView)"), "the hand closes and the account value print under the tiles");
    // and the boot reads the saved choice without assuming storage works
    assert.ok(/let cycleSaved = "";\n  try \{ cycleSaved = localStorage\.getItem\(CYC_KEY\) \|\| ""; \} catch \(_\) \{/.test(SRC));
    assert.ok(/if \(cyc\) \{ pickCycle\(cyc\.getAttribute\("data-cyc"\) \|\| "all"\); return; \}/.test(SRC), "the pills are not wired to pickCycle");
  });

  // The SHIPPED renderSide on a stub page: which blocks one paint draws. A tap
  // on a cycle used to redraw the whole page (73 ms with no phone slowdown,
  // 22 Dec 2026), the 60-row open table included.
  test("a tap on a cycle redraws what follows the cycle and nothing else; a full paint draws the lot", () => {
    const drew = [], els = {};
    const el = (sel) => (els[sel] = els[sel] || {
      querySelector: () => null,
      set innerHTML(v) { drew.push(sel); }, set textContent(v) { drew.push(sel); },
      insertAdjacentHTML(where, html) { drew.push(html); } });
    const doc = { querySelector: () => null, querySelectorAll: () => [] };
    const said = (name) => () => { drew.push(name); return ""; };
    const block = (name) => () => name;
    const book = { closed: [{ cycle: "hc4-2" }, { cycle: "hc4-3" }], open: [{ cycle: "hc4-3" }] };
    const args = {
      state: { bot: book }, $: el, document: doc, cycleView: "hc4-2",
      cyclePick: () => "", inView: (rows) => rows.filter((r) => r.cycle === "hc4-2"),
      viewRecord: (d) => ({ rules: d.closed, nRules: d.closed.length, nHand: 0, nOpen: d.open.length }),
      stats: () => ({}), statCards: () => { drew.push("#bot-stats"); }, recordEmpty: () => "", openMix: () => "", recordNote: () => "",
      cycleLine: block("#bot-hc"), checkpointLine: block("#bot-pr"), w3Line: block("#bot-w3"), renderTide: said("#bot-tide"),
      series: () => [], drawEquity: (id) => { drew.push("#" + id); }, drawRulesHand: (id) => { drew.push("#" + id); },
      paintOpen: said("#bot-open"), deciderHTML: () => "", closedRows: () => "" };
    const renderSide = new Function(...Object.keys(args),
      slice("function renderSide(side, viewOnly) {", "\n  }") + "\nreturn renderSide;")(...Object.values(args));
    const FOLLOWS = ["#bot-cycle-pick", "#bot-stats", "#bot-rec", "#bot-equity", "#bot-closed", "#bot-closed-n"];
    const WHOLE_BOOK = ["#bot-hc", "#bot-pr", "#bot-w3", "#bot-tide", "#bot-rchart", "#bot-open"];
    renderSide("bot", true);
    assert.deepEqual([...new Set(drew)].filter((x) => x !== "#bot-open-n").sort(), [...FOLLOWS].sort());
    drew.length = 0;
    renderSide("bot");
    assert.deepEqual([...new Set(drew)].filter((x) => x !== "#bot-open-n").sort(), [...FOLLOWS, ...WHOLE_BOOK].sort(),
      "the load and the 3-minute refresh still draw every block");
    // and none of the blocks a tap leaves standing reads the chosen cycle
    for (const fn of ["cycleLine", "checkpointLine", "w3Line", "renderTide", "drawRulesHand", "paintOpen"]) {
      assert.ok(!/\b(cycleView|inView)\b/.test(slice(`function ${fn}(`, "\n  }")), `${fn} reads the chosen cycle: a tap must redraw it`);
    }
  });

  // The 3-minute repaint used to fold an opened closed list and throw whoever
  // was reading it 64,000px up the page (22 Dec 2026). The SHIPPED renderSide,
  // foldClosed and closedRows on a small stub page.
  test("the 3-minute repaint keeps an opened closed list and the old cycle's exits open; another cycle starts shut", () => {
    const mkList = (html) => {               // what the page's box holds after `html` was written into it
      const label = (/>(Show all [^<]*)</.exec(html) || [])[1];
      if (!label) return { wrap: null, btn: null };
      const cls = new Set(["jr-closed-wrap"]);
      const wrap = { classList: { toggle: (c, on) => { if (on) cls.add(c); else cls.delete(c); }, contains: (c) => cls.has(c) } };
      const attrs = { "aria-expanded": /aria-expanded="([^"]*)"/.exec(html)[1] };
      return { wrap, btn: { closest: () => wrap, dataset: { all: /data-all="([^"]*)"/.exec(html)[1] }, firstChild: { nodeValue: label },
        setAttribute: (k, v) => { attrs[k] = v; }, getAttribute: (k) => attrs[k] } };
    };
    let list = { wrap: null, btn: null }, w3 = { open: false };
    const plainEl = { insertAdjacentHTML(where, html) { if (html === "W3") w3 = { open: false }; }, set innerHTML(v) {}, set textContent(v) {} };
    const box = { set innerHTML(v) { list = mkList(v); },
      querySelector: (s) => (s === "[data-more]" ? list.btn : list.wrap && list.wrap.classList.contains("is-open") ? list.wrap : null) };
    const doc = { querySelector: (s) => (s === "#bot-w3 details[open]" && w3.open ? w3 : null),
      querySelectorAll: (s) => (s === "#bot-w3 details" ? [w3] : []) };
    const nil = () => "";
    const closes = (n) => Array.from({ length: n }, (_, i) => ({ symbol: "S" + i, realized_r: 0.1 }));
    const args = {
      state: { bot: { closed: closes(241), open: [] } }, $: (s) => (s === "#bot-closed" ? box : plainEl), document: doc, cycleView: "all",
      cyclePick: nil, inView: (rows) => rows, viewRecord: () => ({ rules: [], nRules: 1, nHand: 0, nOpen: 0 }), stats: () => ({}), statCards: nil,
      recordEmpty: nil, openMix: nil, recordNote: nil, cycleLine: nil, checkpointLine: nil, w3Line: () => "W3", renderTide: nil,
      series: () => [], drawEquity: nil, drawRulesHand: nil, paintOpen: nil, deciderHTML: nil,
      CLOSED_PREVIEW: 10, cardReg: {}, esc: String, exitMs: () => 0, dollarsOf: () => null, legacyCell: () => ({ cls: "", tip: "" }),
      symCell: nil, gradeChip: nil, gradeOf: nil, excursionTip: nil, rChip: nil, pcls: nil, d2: nil, stamp: nil, openedMs: nil, closeStamp: nil,
      holdText: nil, reasonTip: nil, wfeMark: nil };
    const fns = new Function(...Object.keys(args), slice("function closedRows(list, side) {", "\n  }") + "\n" +
      slice("function foldClosed(btn, open) {", "\n  }") + "\n" + slice("function renderSide(side, viewOnly) {", "\n  }") +
      "\nreturn { renderSide, foldClosed };")(...Object.values(args));
    const isOpen = () => !!(list.wrap && list.wrap.classList.contains("is-open"));
    fns.renderSide("bot");
    assert.ok(list.btn && !isOpen(), "the list starts shut");
    fns.renderSide("bot");
    assert.ok(!isOpen() && !w3.open, "a repaint opens nothing by itself");
    fns.foldClosed(list.btn, true); w3.open = true;
    const before = list.btn;
    fns.renderSide("bot");
    assert.notEqual(list.btn, before, "the repaint draws a new list");
    assert.ok(isOpen(), "the refresh folded the list he was reading");
    assert.equal(list.btn.getAttribute("aria-expanded"), "true");
    assert.equal(list.btn.firstChild.nodeValue, "Show fewer ");
    assert.ok(w3.open, "the refresh folded the old cycle's exits");
    fns.foldClosed(list.btn, false);
    assert.equal(list.btn.firstChild.nodeValue, "Show all 241 closed trades ", "shut again, the button says how many there are");
    fns.renderSide("bot");
    assert.ok(!isOpen(), "a list he shut stays shut");
    fns.foldClosed(list.btn, true);
    fns.renderSide("bot", true);
    assert.ok(!isOpen(), "another cycle is another list");
    args.state.bot.closed.length = 3;          // ten or fewer: no button, and nothing to open
    list = mkList(">Show all 241 closed trades <button aria-expanded=\"true\" data-all=\"x\"");
    list.wrap.classList.toggle("is-open", true);
    fns.renderSide("bot");
    assert.equal(list.btn, null);
    // the tap goes through the same fold
    assert.ok(SRC.includes('if (more) { foldClosed(more, more.getAttribute("aria-expanded") !== "true"); return; }'));
  });

  // ── finding #38: the record the tiles print is the decision pack's maths ──
  // ONE file of shared cases. tests/test_journal_record_mirror.py re-derives
  // every `expect` with scripts/decision_pack.py's own helpers; this runs the
  // SHIPPED viewRecord (through the shipped inView) over the same cases.
  suite("finding #38 · the record tiles == scripts/decision_pack.py (tests/fixtures/record_cases.json)");
  const RECORD = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../tests/fixtures/record_cases.json"), "utf8"));
  const r2 = (v) => J2.pyRound(v, 2), r3 = (v) => (v == null ? null : J2.pyRound(v, 3));
  const seen = (c) => {
    J2.set("cycleView", c.view);
    return J2.viewRecord({ closed: J2.inView(c.closed), open: J2.inView(c.open) });
  };

  test("the shared file is wide enough to mean something", () => {
    assert.ok(RECORD.cases.length >= 10, `${RECORD.cases.length} cases`);
    assert.ok(RECORD.cases.some((c) => c.view !== "all") && RECORD.cases.some((c) => c.view === "all"));
  });

  for (const c of RECORD.cases) {
    test(`record · ${c.name}`, () => {
      const rec = seen(c), e = c.expect;
      assert.deepEqual(
        { n: rec.nRules, total: r2(rec.rulesR), avg: r3(rec.rulesAvg), wins: rec.wins,
          win_pct: rec.nRules ? J2.pyRound(100 * rec.wins / rec.nRules, 0) : null },
        e.rules, "the rules closes");
      assert.deepEqual({ n: rec.nHand, total: r2(rec.handR), avg: r3(rec.handAvg) },
        { n: e.hand.n, total: e.hand.total, avg: e.hand.avg }, "the hand closes, kept apart");
      assert.equal(rec.nOpen, e.open, "the open rows in view");
      assert.deepEqual({ n: rec.withOpenN, total: r2(rec.withOpenR), avg: r3(rec.withOpenAvg) },
        { n: e.with_open.n, total: e.with_open.total, avg: e.with_open.avg }, "rules closes plus open rows at booked + open R");
      assert.equal(rec.rules.length, rec.nRules, "the rows the curve draws are the rows the tiles count");
    });
  }

  test("an open row is worth its booked R plus its open R; a non-number is nothing", () => {
    assert.equal(J2.openRowR({ realized_r: 1.35, unreal_r: 0.4 }), 1.35 + 0.4);
    assert.equal(J2.openRowR({ realized_r: 0.6, unreal_r: null }), 0.6);
    assert.equal(J2.openRowR({ realized_r: "0.9", unreal_r: "1.5" }), 0, "a string is not a number, as isinstance says");
    assert.equal(J2.openRowR({ realized_r: 0.2, unreal_r: NaN }), 0.2);
    assert.equal(J2.openRowR({}), 0);
  });

  test("the hand closes never reach the rules figure, and a null row never throws", () => {
    J2.set("cycleView", "all");
    const rec = J2.viewRecord({ closed: [null, { exit_reason: "manual", realized_r: 9 }, { realized_r: 5 }, { exit_reason: "stop", realized_r: -1 }], open: [null] });
    assert.deepEqual([rec.nRules, rec.rulesR, rec.nHand, rec.handR, rec.nOpen, rec.withOpenN, rec.withOpenR], [1, -1, 2, 14, 0, 1, -1]);
    const none = J2.viewRecord(undefined);
    assert.deepEqual([none.nRules, none.rulesAvg, none.nHand, none.handAvg, none.withOpenN, none.withOpenAvg], [0, null, 0, null, 0, null]);
  });

  // ── finding #38: the open rows' cycle mix in the header ──
  suite("finding #38 · the open rows' cycle mix");
  const rowsOf = (spec) => Object.entries(spec).flatMap(([tag, [n, day]]) =>
    Array.from({ length: n }, () => (tag === "-" ? { entry_date: day } : { cycle: tag, entry_date: day })));

  test("newest cycle first, and the live cycle is named even at none", () => {
    J2.set("LIVE_CYCLE", "hc4-3");
    const open = rowsOf({ "hc4-1": [10, "2026-10-01"], "hc4-2": [50, "2026-11-10"] });
    assert.equal(J2.openMix(open), "50 hc4-2 · 10 hc4-1 · none hc4-3");
    assert.equal(J2.openMix(open, false), "50 hc4-2 · 10 hc4-1", "the empty view's own sentence drops the tail it already said");
  });

  test("once the live cycle holds rows it leads and the 'none' goes", () => {
    J2.set("LIVE_CYCLE", "hc4-3");
    const open = rowsOf({ "hc4-2": [41, "2026-11-10"], "hc4-3": [7, "2026-12-23"], "hc4-1": [2, "2026-10-01"] });
    assert.equal(J2.openMix(open), "7 hc4-3 · 41 hc4-2 · 2 hc4-1");
  });

  test("untagged rows are counted last, and a book with no cycle at all states no mix", () => {
    J2.set("LIVE_CYCLE", "hc4-1");
    assert.equal(J2.openMix(rowsOf({ "w3-1": [8, "2026-08-10"], "-": [16, "2026-07-01"] })), "8 w3-1 · 16 untagged · none hc4-1");
    assert.equal(J2.openMix(rowsOf({ "-": [3, "2026-07-01"] })), "", "nothing to state: the headline keeps its old words");
    assert.equal(J2.openMix([]), "");
    assert.equal(J2.openMix(undefined), "");
    assert.equal(J2.openMix([null, { cycle: "hc4-2", entry_date: "2026-11-10" }]), "1 hc4-2 · none hc4-1", "a null row is skipped");
  });

  // ── finding #102: the earnings date known at the fill ──
  suite("finding #102 · NASDAQ fills with no earnings date known");
  const nas = (earnings) => (earnings === undefined ? { market: "nasdaq" } : { market: "nasdaq", earnings });
  const OK = nas({ next: "2027-01-28", lookup: "ok" }), NODATE = nas({ next: null, lookup: "ok" }), FAILED = nas({ next: null, lookup: "failed" });
  const many = (row, n) => Array.from({ length: n }, () => ({ ...row }));

  test("unknown = the lookup failed, or it answered with no date; rows with no stamp sit outside both counts", () => {
    const open = [...many(OK, 23), ...many(NODATE, 6), ...many(FAILED, 2), ...many(nas(), 6),
      { market: "asx", earnings: { next: null, lookup: "failed" } }, { market: "crypto" }];
    assert.deepEqual(plain(J2.earningsSeen(open)), { stamped: 31, unstamped: 6, failed: 2, noDate: 6, unknown: 8 });
    assert.deepEqual(plain(J2.earningsSeen([])), { stamped: 0, unstamped: 0, failed: 0, noDate: 0, unknown: 0 });
    assert.deepEqual(plain(J2.earningsSeen(undefined)), { stamped: 0, unstamped: 0, failed: 0, noDate: 0, unknown: 0 });
    // a failed lookup that still carries a date is unknown once, never twice
    assert.deepEqual(plain(J2.earningsSeen([nas({ next: "2027-02-01", lookup: "failed" })])),
      { stamped: 1, unstamped: 0, failed: 1, noDate: 0, unknown: 1 });
    // a stamp that is not an object is no stamp
    assert.equal(J2.earningsSeen([nas("ok"), nas(null)]).stamped, 0);
  });

  test("the line: open positions first, then every stamped fill, the two causes named", () => {
    const open = [...many(OK, 23), ...many(NODATE, 6), ...many(FAILED, 2), ...many(nas(), 6), { market: "asx" }];
    const closed = [...many(OK, 7), ...many(NODATE, 10), ...many(nas(), 40), { market: "asx" }];
    const html = J2.earningsLineHTML(open, closed);
    assert.equal(html, `<div class="jr-sec-line jr-earn-line"><b>NASDAQ</b> earnings date unknown at the fill on ` +
      `8 of 31 open positions, 18 of 48 stamped fills in all (lookup failed 2, no date listed 16). ` +
      `The earnings buffer had nothing to check on those. 6 older open positions carry no stamp.</div>`);
  });

  test("the line shrinks to what is true: no cause list at zero, no stamp note at none, nothing before the first stamp", () => {
    assert.equal(J2.earningsLineHTML(many(OK, 4), []), `<div class="jr-sec-line jr-earn-line"><b>NASDAQ</b> earnings date unknown at the fill on ` +
      `0 of 4 open positions, 0 of 4 stamped fills in all.</div>`, "nothing unknown: no sentence about 'those'");
    assert.match(J2.earningsLineHTML([...many(FAILED, 1), ...many(nas(), 1)], undefined),
      /on 1 of 1 open position, 1 of 1 stamped fill in all \(lookup failed 1\)\. The earnings buffer had nothing to check on those\. 1 older open position carries no stamp\.<\/div>$/);
    assert.equal(J2.earningsLineHTML(many(nas(), 9), many(nas(), 3)), "", "no fill stamped yet: no line");
    assert.equal(J2.earningsLineHTML([{ market: "asx" }, { market: "crypto" }], []), "", "no NASDAQ row: no line");
    assert.equal(J2.earningsLineHTML(undefined, undefined), "");
    // closed fills stamped, none open: no "0 of 0", the total alone
    assert.match(J2.earningsLineHTML([], many(NODATE, 2)), /at the fill on 2 of 2 stamped fills in all \(no date listed 2\)\. The earnings buffer had nothing to check on those\.<\/div>$/);
  });

  test("the line rides in the sector fold that already exists: no new box, no badge", () => {
    const body = slice("function paintCapacity(open) {", "\n  }");
    assert.ok(body.includes('fold.querySelector(".jr-sec-body").innerHTML = html + earningsLineHTML(open, (state.bot || {}).closed);'),
      "the earnings line is no longer painted into the sector fold's body");
    const line = slice("function earningsLineHTML(open, closed) {", "\n  }");
    assert.ok(!/badge|chip|pill|⚠|warn/i.test(line), "finding #89: a muted line, never another badge");
    assert.ok(/class="jr-sec-line jr-earn-line"/.test(line));
  });

  test("the four displays are inert: no call, no fetch, no storage beyond the switch's own memory", () => {
    const body = slice("function capacityText(nOpen, begun) {", "\n  }") + slice("function sectorLoadHTML() {", "\n  }")
      + slice("function paintCapacity(open) {", "\n  }") + slice("function d14Sub(t) {", "\n  }")
      // 22 Dec: the earnings line, the record tiles and their notes, the cycle mix
      + slice("function earningsSeen(rows) {", "\n  }") + slice("function earningsLineHTML(open, closed) {", "\n  }")
      + slice("function statCards(host, s, rec) {", "\n  }") + slice("function recordNote(rec, book, view) {", "\n  }")
      + slice("function recordEmpty(view, mix) {", "\n  }") + slice("function viewRecord(d) {", "\n  }")
      + slice("function openMix(open, tail) {", "\n  }");
    assert.ok(!/fetch\(|\/api\/|localStorage|<button|<a |<input|<select|onclick|data-cyc/.test(body), body.slice(0, 200));
  });
}

suite("20 more · the deck's \"not taken\" reason and next free slot (app.js)");
{
  const APP2 = fs.readFileSync(path.resolve(__dirname, "../public/js/app.js"), "utf8");
  const cut = (a, b) => { const i = APP2.indexOf(a); assert.ok(i >= 0, a); return APP2.slice(i, APP2.indexOf(b, i + a.length) + b.length); };
  const cx = vm.createContext({ console, Intl, Date, Math, Number, String, JSON, Object, Array, isFinite });
  vm.runInContext("var state = {}, PM = { fmtMelb: (iso) => 'Tue 3 Nov, 11:10 am AEDT' };\n"
    + cut("const NOT_TAKEN = {", "\n  };") + "\n" + cut("function notTaken(r) {", "\n  }") + "\n"
    + cut("function nextSlots(rules) {", "\n  }") + "\nthis.A = { notTaken, nextSlots, state };", cx);
  const A = cx.A;

  test("a row the bot refused carries the bot's own reason; a held one, or one it never saw, carries none", () => {
    A.state.market = "nasdaq";
    A.state.heldSyms = { nasdaq: new Set(["HELD"]) };
    A.state.skips = { nasdaq: { at: "2026-11-02T15:41:00Z", reasons: { AAPL: "sector_cap", HELD: "dup_symbol", X: "mystery" } } };
    const nt = A.notTaken({ symbol: "aapl" });
    assert.equal(nt.short, "sector full");
    assert.match(nt.long, /GICS sector/);
    assert.equal(nt.at, "Tue 3 Nov, 11:10 am AEDT");
    assert.equal(A.notTaken({ symbol: "HELD" }), null);
    assert.equal(A.notTaken({ symbol: "NEW" }), null);
    assert.equal(A.notTaken({ symbol: "X" }).short, "not taken", "an unknown code says so, never a guess");
    // the refusals decide() makes before its capacity checks (2026-12)
    A.state.skips = { nasdaq: { at: "2026-11-02T15:41:00Z", reasons: { AXON: "wide_stop", MU: "level_gate", LFCR: "illiquid", GBDC: "fund_reit" } } };
    assert.equal(A.notTaken({ symbol: "AXON" }).short, "wide stop");
    assert.match(A.notTaken({ symbol: "MU" }).long, /weekly and 3-day levels only$/);
    assert.equal(A.notTaken({ symbol: "LFCR" }).short, "thin");
    assert.equal(A.notTaken({ symbol: "GBDC" }).short, "fund",
      "a fund row wears FUND / REIT already: a longer word folds this tag away on a phone");
    A.state.market = "asx";
    assert.equal(A.notTaken({ symbol: "AAPL" }), null, "another market's record never leaks");
  });

  test("the book fold's next free slot is the first day with any, or nothing", () => {
    assert.equal(A.nextSlots({ capacity: { time_stops_due: [["2026-11-11", 2], ["2026-11-12", 1]] } }), "Wed 11 Nov (2)");
    assert.equal(A.nextSlots({ capacity: { time_stops_due: [] } }), "");
    assert.equal(A.nextSlots(null), "");
  });
}

// ─────────────────────────────── summary ─────────────────────────────────────
console.log(`\n${"─".repeat(48)}`);
if (failed) {
  console.error(`FAILED  ${failed} test(s) failed, ${passed} passed`);
  process.exit(1);
} else {
  console.log(`ALL ${passed} tests passed`);
}
