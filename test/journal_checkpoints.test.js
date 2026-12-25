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
         re-derives it in Python).
   #102  the sector fold's line counting NASDAQ fills with no earnings date
         known.
   What the tiles PRINT is pinned in test/journal_money.test.js.

   25 Dec 2026 (owner: "These terms don't make sense to me. What is Hc4 ...
   easier for a random to look at and comprehend"): the page prints dates, not
   codes, and the checkpoints in a reader's words. The verdicts, the figures and
   the register are what they were; the pins below moved to the new words and
   hold them to the same books. The switch opens on every round until the newest
   one has enough closed trades to judge.

   Every function is sliced out of public/js/journal.js -- re-typing them here
   would test a copy.

   Run with: node test/journal_checkpoints.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { loadUtil } = require("./_vivek_util.js");
const VivekUtil = loadUtil();          // the shipped helper: what each set of rules is called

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

const ctx = vm.createContext({ console, Intl, Date, Math, Number, String, JSON, BigInt, VivekUtil });
// Everything a date or a set of rules is written with, for every context below.
const WORDS = slice("const rulesName = ", ";\n") + "\n" + slice("const cap1 = ", ";\n") + "\n" + slice("const { MONTHS, dayMonth: prDate", ";\n") + "\n"
  + slice("const TF_NAME = ", ";\n") + "\n";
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
  + WORDS
  + slice("const rfmt = (r) =>", ";\n") + "\n" + slice("const PREREG_FROZEN = ", ";\n") + "\n"
  + slice("const cohortOf = ", "; };\n") + "\n"
  + slice("const cellName = ", "; };\n") + "\n"
  + slice("function prPlain(p) {", "\n  }") + "\n"
  + slice("function prWord(p, v, out) {", "\n  }") + "\n"
  + slice("const prOnBook = ", ";\n") + "\n"
  + slice("const prJudged = ", "\n  });") + "\n"
  + slice("const tallyText = ", "\n  };") + "\n"
  + slice("function checkpointLine(d) {", "\n  }") + "\n"
  + slice("function checkpointFold(d, tag, day) {", "\n  }") + "\n"
  + slice("const W3_TAG =", ";\n") + "\n" + slice("const W3_TARGET =", ";\n") + "\n" + slice("const W3_BAND =", ";\n") + "\n"
  + slice("function w3Readout(d) {", "\n  }") + "\n" + slice("const w3Verdict = (x) => {", "\n  };") + "\n"
  + slice("function checksTally(d) {", "\n  }") + "\n"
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
  + "this.api = { PREREG, PREREG_COHORT, pyRound, prEvaluate, prEvaluateShadow, prEvaluateGo, prIsoWeek, prClusteredSe, prPlain, prWord, prOnBook, checkpointLine, checkpointFold, checksTally, tallyText, markOf, roomOf, timeStopOf, marketDay, ageText,"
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
  // the one fold they sit in is in the page's markup, shut, and named in words
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(/<details class="jr-fold jr-fold-quiet jr-checks" id="bot-checks" hidden>\s*<summary>How the rules were tested: /.test(html), "the fold must ship shut");
});

test("the strip hands the open rows to prEvaluate: an entry-cohort line counts a runner's horizon stamp", () => {
  // NEXT100 #5 (3 Nov): hc4-2's lines read the first n entries at their
  // horizon, and a runner still open there is valued from its stamp -- a
  // strip that passed only the closed rows would wait on it forever.
  const body = slice("const prJudged = ", "\n  });");
  assert.ok(/prEvaluate\(p, d\.closed, d\.open, day\)/.test(body) && /prEvaluateGo\(p, d\.closed, d\.open\)/.test(body),
    "prJudged no longer passes the open rows");
  const live = J.PREREG.filter((p) => p.kind === "live");
  // compared as JSON: arrays built inside the vm carry its realm's prototype
  assert.equal(JSON.stringify(live.filter((p) => p.read === "entry").map((p) => p.id)),
    JSON.stringify(["PR-9", "PR-10", "PR-11", "PR-12", "PR-13", "PR-14", "PR-15", "PR-17", "PR-18", "PR-19", "PR-20"]));
  const runner = { symbol: "R", cycle: "hc4-2", timeframe: "1W", entry_type: "reclaim", market: "asx",
    entry_date: "2026-11-02", horizon: { day: "2026-12-02", held: 30, r: 2, booked: 0.4, tp1_hit: true } };
  assert.equal(J.prEvaluate(J.PREREG[10], [], [runner]).n, 1, "an open runner's stamp did not count");
  assert.equal(J.prEvaluate(J.PREREG[10], [], []).n, 0);
});

// What one checkpoint says on its line: [the verdict's word, what it read].
const linesOf = (html) => html.match(/<li data-pr=.*?<\/li>/g) || [], idOf = (li) => /^<li data-pr="([^"]*)"/.exec(li)[1];
const lineOf = (html, id) => linesOf(html).find((li) => idOf(li) === id) || "";
const words = (html, id) => {
  const li = lineOf(html, id), text = (re) => ((li.match(re) || [])[1] || "").replace(/<[^>]+>/g, "").trim();
  return [text(/<b class="pr-v [^"]*">(.*?)<\/b>/), text(/<span class="pr-read">(.*?)<\/span>/)];
};
const wordsOf = (li, cls) => ((li.match(new RegExp(`<span class="${cls}">(.*?)</span>`)) || [])[1] || "");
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
  const [word, text] = words(J.checkpointFold(book, "hc4-2"), "PR-9");
  assert.equal(text, "Judged on its first 40 trades, once each has closed or reached day 29: 29 so far.");
  assert.equal(word, "Too early");
});

test("a line whose cycle ended short of its next read says so instead of waiting", () => {
  // PR-3 on 21 Dec: held at 15 A closes, its second read needs 30; 25 are
  // closed and 2 still open, and hc4-1 takes no more entries
  const a = (i, o) => Object.assign(h2(i), { cycle: "hc4-1", grade: "A", entry_date: "2026-10-12" }, o);
  const shut = (n) => Array.from({ length: n }, (_, i) => a(i, { exit_reason: "time", realized_r: -0.1, exit_date: "2026-11-16" }));
  const book = { closed: shut(25), open: [a(98), a(99)] };
  const [word, text] = words(J.checkpointFold(book, "hc4-1"), "PR-3");
  assert.equal(word, "Undecided");
  assert.ok(text.endsWith(" A second check needed 30 trades, and the rules were changed after 27, so it stays undecided."), text);
  // three more open rows could still make it: it goes on waiting
  const near = words(J.checkpointFold({ closed: shut(25), open: [a(95), a(96), a(97), a(98), a(99)] }, "hc4-1"), "PR-3");
  assert.equal(near[0], "Undecided");
  assert.ok(near[1].endsWith(" It did not fail. A second check comes at 30 trades: 25 so far."), near[1]);
  // one that never got its first read says that instead, and is not "too early"
  const never = words(J.checkpointFold({ closed: [], open: [Object.assign(h2(0), { cycle: "hc4-1" })] }, "hc4-1"), "PR-1");
  assert.deepEqual(never, ["Not tested", "This needed 20 trades, and the rules were changed after 0, so it cannot be tested."]);
  // and the rules in force are never called ended
  assert.deepEqual(words(J.checkpointFold({ closed: [], open: [h2(0)] }, "hc4-2"), "PR-11"),
    ["Too early", "Judged on its first 20 trades, once each has closed or reached day 29: 0 bought, 0 there so far."]);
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
  const [word, text] = words(J.checkpointFold(book, "hc4-2"), "PR-12");
  assert.equal(word, "Undecided", "HOLD is a trader's word for keeping the shares: it is not printed");
  // the second mark is the stricter one, and is said: -0.20R is safe by the first and fails it
  assert.ok(text.endsWith(" Too close to call: a second check comes at 40 trades, once each has closed or reached day 29, and fails at -0.15R or worse: 22 so far."), text);
  assert.ok(!/51/.test(text), "the entries taken are back in the count: " + text);
  // fewer than 40 in: still the ones that got there, out of the 40 it needs
  const early = { closed: book.closed.slice(0, 21), open: [] };
  assert.ok(words(J.checkpointFold(early, "hc4-2"), "PR-12")[1].endsWith("reached day 29, and fails at -0.15R or worse: 21 so far."));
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
  assert.equal(at(book)[1], "Judged on its first 15 trades, once each has closed or reached day 29: 15 so far. "
    + "It also waits for the NASDAQ trades bought over the same days: 11 of 14 so far.");
  // the last of them there, it is read; and the second read waits the same way
  assert.equal(J.prEvaluate(pr14, two(15, 0).closed, two(15, 0).open).verdict, "HOLD");
  const [word, text] = at(two(30, 5));
  assert.equal(word, "Undecided");
  // no mark to pass on this line: it gets its second check however good the first
  // was, so it is never "too close to call" (+0.10R against -0.30R read so)
  assert.ok(text.endsWith(" It did not fail. A second check comes at 30 trades, once each has closed or reached day 29: 30 so far. "
    + "It also waits for the NASDAQ trades bought over the same days: 24 of 29 so far."), text);
  // short of its first n entries there is no last day to count the other side up to
  assert.ok(!/NASDAQ trades/.test(at({ closed: [], open: book.open })[1]));
});

test("a line whose response the published rules already carry says so, and no other line does", () => {
  // 22 Dec 2026: hc4-3 dropped the 3D reclaim, and the strip went on telling
  // him to drop it: PR-1 TRIPPED, PR-12 waiting for its second read. The note
  // comes off bot_rules.json entry_cells, so it follows the next cell change.
  const book = { closed: [], open: [h2(0), h2(1, { cycle: "hc4-1" }), h2(2, { cycle: "hc4-4" })] };
  const NOTE = " Done: the bot no longer buys these.";
  const asks = (entry_cells) => {
    J.adopt({ entry_cells });
    const out = {};
    for (const tag of ["hc4-1", "hc4-2", "hc4-4"]) {
      for (const li of linesOf(J.checkpointFold(book, tag, CASES.today))) out[idOf(li)] = wordsOf(li, "pr-act");
    }
    return out;
  };
  const noted = (cells) => Object.entries(asks(cells)).filter(([, t]) => t.endsWith(NOTE)).map(([id]) => id).join(",");
  const hc43 = { "1W": ["reclaim", "break"], "1D": ["break"] };
  try {
    const got = asks(hc43), want = "If it fails: stop buying 3-Day reclaims." + NOTE;
    assert.equal(got["PR-1"], want);
    assert.equal(got["PR-12"], want);
    assert.equal(noted(hc43), "PR-1,PR-12");
    assert.equal(Object.keys(got).join(), J.PREREG.filter(J.prOnBook).map((p) => p.id).join(), "a checkpoint is no longer drawn");
    // the cell still traded, or back in the rules: the line asks as it was frozen
    const back = { "1W": ["reclaim", "break"], "3D": ["reclaim"], "1D": ["break"] };
    assert.equal(noted(back), "");
    assert.equal(asks(back)["PR-1"], "If it fails: stop buying 3-Day reclaims.");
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
  assert.ok(html.includes('The 24 Dec rules <span class="pr-frozen">pass marks set 24 Dec · none of 5 failed, none has passed</span>'), html.slice(0, 200));
  const WAIT = (n, bought) => `Judged on its first ${n} trades, once each has closed or reached day 29: ${bought} bought, 0 there so far.`;
  assert.deepEqual(words(html, "PR-17"), ["Too early", WAIT(40, 1)]);
  assert.deepEqual(words(html, "PR-19"), ["Too early", WAIT(15, 0) + " If they are not in by 31 Mar, it is judged on the trades bought by then; "
    + "under 10, past prices decide instead."]);
  assert.deepEqual(words(html, "PR-20"), ["Too early", WAIT(15, 1)]);
  assert.deepEqual(words(html, "PR-21"), ["Too early", "Judged at 150 trades, and once more at 300. So far 1 bought over 1 week, 0 closed or at day 29. "
    + "To pass, the average has to be too high to be luck (above zero after taking off 2.5 standard errors), over 20 or more weeks of buying, "
    + "with no market of 40 trades or more under -0.10R."]);
  assert.equal(wordsOf(lineOf(html, "PR-21"), "pr-act"), "If not passed by 300 trades: the rules are replaced, not adjusted.");
}));

test("PR-19's deadline is judged on the day it is handed, never on the clock", () => live4(() => {
  const c = caseOf("PR-19 a hand close before its horizon is not one of the 10");
  const pr = J.PREREG.find((p) => p.id === "PR-19");
  const at = (day) => J.prEvaluate(pr, c.closed, [], day).verdict;
  assert.equal(at("2027-03-31"), "NOT DUE", "on 31 Mar itself the deadline has not passed");
  assert.equal(at("2027-04-01"), "NO READ");
  assert.deepEqual(words(foldOf("PR-19 past its deadline with 9 entries cannot be read live"), "PR-19"),
    ["Can’t tell", "Only 9 trades by 31 Mar, under the 10 it needs, so past prices decide instead."]);
  assert.equal(words(foldOf("PR-19 past its deadline reads the 12 entries taken by 31 Mar, later ones left out"), "PR-19")[0], "Failed");
}));

test("PR-20 trips on the gap alone and says so; the GO line prints its read", () => live4(() => {
  const [word, text] = words(foldOf("PR-20 trips on the gap alone: ASX above -0.30R and 0.30R behind NASDAQ of the same weeks"), "PR-20");
  assert.equal(word, "Failed");
  assert.ok(/: -0\.10R a trade over 15 trades, against \+0\.20R for NASDAQ\. It fails if it is 0\.30R or more behind NASDAQ\.$/.test(text), text);
  assert.ok(!/or worse/.test(text), "a gap-only line printed a line it does not have");
  const pass = words(foldOf("PR-21 passes at 150 entries over 22 entry weeks"), "PR-21");
  assert.equal(pass[0], "Passed");
  assert.ok(/: \+0\.49R a trade over 150 trades and 22 weeks, \+0\.46R after the standard errors\. To pass, /.test(pass[1]), pass[1]);
  const hold = words(foldOf("PR-21 a market with 40 entries under -0.10R stops a pass"), "PR-21");
  assert.equal(hold[0], "Not yet");
  assert.ok(hold[1].includes(" Under -0.10R: ASX. ") && hold[1].endsWith(" Last check at 300 trades: 150 so far."), hold[1]);
  assert.equal(words(foldOf("PR-21 not passed at 300 entries"), "PR-21")[0], "Not passed");
}));

// ── in a reader's words (owner, 25 Dec 2026) ────────────────────────────────
test("every line of the register has plain words that say what its own frozen words say", () => {
  // [what is tested, what a miss means], against decision_pack's `action`.
  const MEANS = {
    "PR-0": [/^All trades$/, /review every rule/, /owner review of the whole rule set/],
    "PR-1": [/^3-Day reclaims$/, /^stop buying 3-Day reclaims$/, /drop 3D reclaim .* for new entries/],
    "PR-2": [/^ASX against NASDAQ$/, /^stop buying on the ASX, and let its open trades run$/, /stop NEW ASX entries; open ASX positions run/],
    "PR-3": [/^A grades against A\+$/, /^buy A\+ only$/, /bot back to A\+ only/],
    "PR-16": [/^Selling weak trades on day 14$/, /next rules: sell any trade that has not reached \+0\.5R by day 14/, /day-14 cut for the next cycle .* under \+0\.5R/],
    "PR-19": [/^Weekly breaks and Daily breaks$/, /^stop buying Weekly breaks and Daily breaks$/, /drop 1W break and 1D break/],
    "PR-21": [/^Proof that it works$/, /not passed by 300 trades: the rules are replaced, not adjusted/, /not passed by 300 entries: the rule set is replaced, not tuned/],
  };
  Object.assign(MEANS, { "PR-9": MEANS["PR-0"], "PR-17": MEANS["PR-0"], "PR-12": MEANS["PR-1"], "PR-14": MEANS["PR-2"], "PR-20": MEANS["PR-2"], "PR-15": MEANS["PR-3"] });
  for (const [id, cell] of [["PR-10", "Weekly reclaims:1W reclaim"], ["PR-18", "Weekly reclaims:1W reclaim"], ["PR-11", "Weekly breaks:1W break"], ["PR-13", "Daily breaks:1D break"]]) {
    const [say, code] = cell.split(":");
    MEANS[id] = [new RegExp(`^${say}$`), new RegExp(`^stop buying ${say}$`), new RegExp(`drop ${code} from the entry cells`)];
  }
  for (const p of J.PREREG.filter(J.prOnBook)) {
    const [what, act] = J.prPlain(p), [w, a, frozen] = MEANS[p.id] || [];
    assert.ok(w, `${p.id} is new: say here what its plain words must mean`);
    assert.ok(frozen.test(p.action), `${p.id}: the register says "${p.action}"`);
    assert.ok(w.test(what) && a.test(act), `${p.id}: "${what}" / "${act}"`);
  }
});

test("no filing code, no shorthand: the id is in a line's tooltip, for the decision document, and never printed", () => {
  const all = CASES.cases.flatMap((c) => ["hc4-1", "hc4-2", "hc4-4"].map((t) => J.checkpointFold({ closed: c.closed, open: c.open || [] }, t, c.today || CASES.today)));
  const text = all.join("\n").replace(/<[^>]+>/g, " ");
  assert.ok(text.length > 50000, "nothing was drawn");
  const bad = text.match(/hc\d-\d|\bw3-1\b|PR-\d+|TRIPPED|HOLD|NOT DUE|\bcohort|\bhorizon|\bentr(?:y|ies)\b|\bcloses\b|\breplay|\bcells?\b|\bTP[123]\b|\b[13]D\b|\b1W\b/g);
  assert.equal(bad, null, `a reader meets ${[...new Set(bad || [])].join(", ")}`);
  assert.ok(all[0].includes('<li data-pr="PR-0" title="PR-0 in the decision document">'), all[0].slice(0, 400));
  // the five questions these trades do not answer are one line with no verdict
  const off = all[0].match(/<li class="pr-off".*?<\/li>/g);
  assert.deepEqual(off, ['<li class="pr-off" title="PR-4, PR-5, PR-6, PR-7, PR-8 in the decision document">5 more questions are judged on past prices and other records, not on the trades on this page.</li>']);
});

test("a verdict is one of a few words, and a yes-or-no question is answered yes or no", () => {
  const seen = new Set(CASES.cases.flatMap((c) => ["hc4-1", "hc4-2", "hc4-4"].flatMap((t) =>
    (J.checkpointFold({ closed: c.closed, open: c.open || [] }, t, c.today || CASES.today).match(/<b class="pr-v [^"]*">.*?<\/b>/g) || []))).map((m) => m.replace(/<[^>]+>/g, "")));
  for (const w of seen) assert.ok(["Failed", "Did not fail", "Passed", "Undecided", "Too early", "Not tested", "Can’t tell", "Not yet", "Not passed", "Yes", "No"].includes(w), w);
  // a line that was not crossed is no success: "Passed" stood over -0.23R a trade (PR-2)
  assert.equal(J.prWord(J.PREREG[2], { verdict: "CLEAR" }, null)[0], "Did not fail");
  assert.equal(J.prWord(J.PREREG.find((p) => p.kind === "go"), { verdict: "PASS" }, null)[0], "Passed", "the one line that asks for proof");
  const day14 = J.PREREG.find((p) => p.kind === "shadow");
  assert.equal(J.prWord(day14, { verdict: "TRIPPED" }, null)[0], "Yes", "selling early won: that is not a failure of the rules");
  assert.equal(J.prWord(day14, { verdict: "CLEAR" }, null)[0], "No");
});

test("the fold's own line says how many marks were missed, every set of rules counted, with the fold shut", () => {
  assert.equal(J.tallyText(["Failed", "Passed", "Undecided", "Not passed", "Too early", "Can’t tell"]), "2 of 6 failed, 1 passed");
  // a line that was not crossed is no pass: it had lost 0.23R a trade (PR-2), and
  // "1 passed" read as the one thing here that works
  assert.equal(J.tallyText(["Failed", "Did not fail", "Undecided"]), "1 of 3 failed, none has passed");
  assert.equal(J.tallyText(["Yes", "Too early"]), "none of 2 failed, none has passed");
  const live = CASES.cases.find((c) => c.name.startsWith("live book"));
  const d = { closed: live.closed, open: live.open || [] };
  // PR-0 failed; the other three of the 21 Sep rules were not settled on 2 Nov
  assert.equal(J.checksTally({ closed: d.closed.filter((r) => r.cycle === "hc4-1"), open: [] }), "1 of 4 failed, none has passed");
  // the 2 Aug rules' own test counts too: their first 30 closed trades, against the marks fixed at sign-off
  const w3 = (r) => Array.from({ length: 30 }, (_, i) => ({ cycle: "w3-1", symbol: "W" + i, exit_reason: "stop", exit_date: "2026-09-16", realized_r: r }));
  assert.equal(J.checksTally({ closed: w3(-0.19), open: [] }), "1 of 1 failed, none has passed");
  assert.equal(J.checksTally({ closed: w3(0.06), open: [] }), "none of 1 failed, 1 passed");
  assert.equal(J.checksTally({ closed: w3(-0.19).slice(1), open: [] }), "", "29 closed trades are no result yet");
  assert.equal(J.checksTally({ closed: [], open: [] }), "");
});

test("the rule about past prices is said once, over every list, and with the register's own figure", () => {
  const html = J.checkpointLine({ closed: [], open: [h2(0), h2(1, { cycle: "hc4-1" })] });
  assert.equal((html.match(/did well on past prices/g) || []).length, 1);
  assert.ok(html.includes("did well on past prices (+0.05R each or better), it gets one last check before anything changes."), html.slice(0, 600));
  assert.ok(/<section class="jr-check" data-cycle="hc4-2">.*<section class="jr-check" data-cycle="hc4-1">/.test(html), "newest rules first");
  assert.equal(J.checkpointLine({ closed: [], open: [{ cycle: "w3-1" }] }), "", "no rules with a register have a trade: no list and no paragraph");
});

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
  const body = slice("function checkpointFold(d, tag, day) {", "\n  }") + slice("/* PREREG-BEGIN */", "/* PREREG-END */") + slice("function prPlain(p) {", "\n  }");
  const strings = body.match(/(["'`])(?:\\.|(?!\1).)*\1/g) || [];
  assert.ok(strings.length > 50 && !strings.some((t) => /\btoday\b/i.test(t)), "a checkpoint string says today");
});

test("renderSide draws them in the one fold at the end of the card, over the whole book, and never opens or shuts it", () => {
  const body = slice("function renderSide(side, viewOnly) {", "\n  }");
  // d0 = the whole book: the round switch (2 Nov) narrows the tiles, the
  // running total and the closed table, never the checkpoints.
  assert.ok(/body\.innerHTML = cycleLine\(d0\) \+ checkpointLine\(d0\) \+ w3Line\(d0\);/.test(body), "renderSide no longer draws the tests");
  assert.ok(/box\.hidden = !body\.innerHTML;/.test(body), "an empty fold is left on the page");
  assert.ok(/tally\.textContent = checksTally\(d0\);/.test(body), "the shut fold no longer says how many marks were missed");
  assert.ok(!/box\.open\s*=/.test(body), "a repaint must leave the fold as the reader left it");
  // it writes the whole body each time, so a refresh cannot stack a second copy
  assert.ok(!/insertAdjacentHTML\("beforebegin"/.test(body), "a block is inserted beside the last one again");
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

test("a set of rules starts on its own day; one nobody has dated yet, on its first trade's", () => {
  // The line on the chart carries the day the rules are named by (25 Dec 2026),
  // so it stands on that day: hc4-2's first trade came two days after 2 Nov.
  const s = J.cycleStarts({ open: [{ cycle: "hc4-1", entry_date: "2026-09-22" }, { cycle: "hc4-2", entry_date: "2026-11-04" }, { cycle: "hc9-1", entry_date: "2027-03-02" }],
    closed: [cl("A", 0, "stop", "2026-09-30", "hc4-1", "2026-09-21"), cl("B", 0, "stop", "2026-08-20", "w3-1", "2026-08-03"),
             cl("C", 0, "stop", "2026-07-20", null, "2026-07-01")] });
  assert.equal(JSON.stringify(s.map((x) => [x.tag, x.day])), JSON.stringify([["w3-1", "2026-08-02"], ["hc4-1", "2026-09-21"], ["hc4-2", "2026-11-02"], ["hc9-1", "2027-03-02"]]));
});

test("the table view totals each cycle (untagged rows = before the cycles)", () => {
  const t = J.rulesHandByCycle([cl("A", -1, "stop", "2026-09-01", "w3-1"), cl("B", 2, "manual", "2026-09-02", "w3-1"),
                                cl("C", 0.5, "time", "2026-07-02", null)]);
  const w3 = t.find((x) => x.cycle === "w3-1"), pre = t.find((x) => x.cycle === "");
  assert.deepEqual([w3.rn, w3.rr, w3.hn, w3.hr], [1, -1, 1, 2]);
  assert.deepEqual([pre.rn, pre.rr], [1, 0.5]);
});

test("a marker's date is dropped before it runs into the next one's, and turned inward at the edge", () => {
  // Rules began on 22 and 24 Dec 2026: side by side on a phone the two dates
  // printed over each other, and the last ran off the plot.
  const { markerLabels, markerLabelPx } = new Function("RH_W", "VivekUtil", slice("const { MONTHS, dayMonth: prDate", ";\n") + "\n"
    + slice("const markerLabelPx = ", ";\n") + slice("function markerLabels(marks, xOf, px, wOf = markerLabelPx) {", "\n  }") + "\nreturn { markerLabels, markerLabelPx };")(1000, VivekUtil);
  const at = (xs, px) => markerLabels(xs.map((x, i) => ({ tag: "R" + (i + 1), day: x })), (x) => x, px, () => 46).map((m) => m.side);
  assert.deepEqual(at([100, 400, 700], 1200), ["right", "right", "right"], "room for all");
  assert.deepEqual(at([100, 400, 985], 300), ["right", "right", "left"], "the last one turns to the left of its line at the edge");
  assert.deepEqual(at([100, 400, 978, 985], 300), ["right", "right", "", "left"], "two days apart: the newer date is kept");
  assert.deepEqual(at([100, 160], 300), ["", "right"], "too close: the newer date again, and every line is still drawn");
  assert.equal(at([5], 300).length, 1);
  // each date is as wide as its own letters: taken as one width for all, "2 Nov" went
  // missing beside "22 Dec" on a 390px phone with 10px to spare (25 Dec 2026)
  assert.ok(markerLabelPx({ day: "2026-11-02" }) < markerLabelPx({ day: "2026-12-22" }));
  const phone = { "2026-08-02": 162, "2026-09-21": 443, "2026-11-02": 679, "2026-12-22": 960 };   // where they stood that day, of 1000
  assert.deepEqual(markerLabels(Object.keys(phone).map((day) => ({ day })), (day) => phone[day], 294).map((m) => m.side), ["right", "right", "right", "left"]);
  const body = slice("function drawRulesHand(elId, d) {", "\n  }");
  assert.ok(/marks\.map\(\(s\) => `<line class="rh-cyc"/.test(body) && /marks\.filter\(\(s\) => s\.side\)\.map/.test(body), "a line went with its date");
  // what the upright lines are is said in the legend, and only when there is one
  assert.ok(/\(marks\.length \? `<span class="rh-item"><i class="rh-key rh-key-cyc"><\/i>the bot’s rules changed<\/span>` : ""\)/.test(body));
});

test("one R axis: the chart draws no $ and no second scale", () => {
  const body = slice("function drawRulesHand(elId, d) {", "\n  }");
  assert.ok(!/dollarsOf|risk_usd|unreal_usd/.test(body), "a $ series crept into the R chart");
  assert.equal((body.match(/const Y = /g) || []).length, 1, "a second y-scale appeared");
});

test("the hover layer reads both lines, and builds its text with textContent", () => {
  const body = slice("function rhShow(i) {", "\n  }");
  assert.ok(/\["rules", "by the bot"/.test(body) && /\["hand", "by hand"/.test(body));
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
  // ... and names the rules as the journal does, never by their filing code
  const note = new Function("state", "VivekUtil", sliceFrom(APP, "function cellRecordNote(cell, short) {", "\n  }") + "\nreturn cellRecordNote;");
  const say = (cells) => note({ cellRec: { tag: "hc4-4", cells } }, VivekUtil);
  assert.equal(say({})("1W reclaim"), "1W reclaim · none closed yet under the 24 Dec rules");
  assert.equal(say({ "1W reclaim": { n: 30, r: -10.8 } })("1W reclaim"), "1W reclaim · -0.36R avg over 30 trades under the 24 Dec rules");
  assert.equal(say({ "1W reclaim": { n: 1, r: 0.5 } })("1W reclaim", true), "1W reclaim · 24 Dec rules +0.50R · 1 trade");
  assert.equal(note({ cellRec: null }, VivekUtil)("1W reclaim"), null, "no rules file: no rules are guessed");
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
  const cx = vm.createContext({ console, Intl, Date, Math, Number, String, JSON, Object, Array, isFinite, VivekUtil });
  vm.runInContext(
    slice("const esc = (s) =>", ";\n") + "\n" + slice("const rfmt = (r) =>", ";\n") + "\n" + slice("const rcls = (r) =>", ";\n") + "\n"
    + WORDS + slice("/* PREREG-BEGIN */", "/* PREREG-END */") + "\n" + slice("const CELL_MIN_N =", ";\n") + "\n"
    + "var POSITION_NOTIONAL = 2500, NF = VivekUtil.NF || ((l, o) => Intl.NumberFormat(l, o));\n" + slice("const money0 = (v) =>", ";\n") + "\n"
    // the page with the detail asked for; its plain face is tested beside it
    + "var detail = true, FX_AUDUSD = 0.5;\n" + ["const isAudRow = (t) =>", "const fxOf = (t) =>", "const dollarsOf = (t) =>", "const dfmt = (v) =>", "const zeroCls = ", "const signOf = "].map((m) => slice(m, ";\n")).join("\n")
    + "\n" + slice("const centsOf = (avg) =>", "; };\n") + "\n"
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
    + "var state = { bot: { open: [], closed: [] } };\n"
    + slice("const liveClosed = ", ";\n") + "\n" + slice("const defaultView = ", ";\n") + "\n"
    + slice("function cyclePick(d) {", "\n  }") + "\n"
    + slice("const inView = ", ";\n") + "\n"
    + slice("function pickCycle(pick) {", "\n  }") + "\n"
    + slice("function whichText(d) {", "\n  }") + "\n"
    + slice("const isMechanical = ", ";\n") + "\n" + slice("function rulesHandByCycle(closed) {", "\n  }") + "\n"
    + slice("function setsTable(d) {", "\n  }") + "\n"
    // the record: decision_pack's mirrors, then the page's own reading of them
    + slice("const MECHANICAL_EXITS =", ";\n") + "\n"
    + slice("function pyRound(x, nd) {", "\n  }") + "\n"
    + slice("const prR = ", ";\n") + "\n"
    + slice("const prIsRules = ", ";\n") + "\n"
    + slice("const openRowR = ", ";\n") + "\n"
    + slice("function viewRecord(d) {", "\n  }") + "\n"
    // the earnings line in the sector fold
    + slice("const STOCK_TYPES = ", ";\n") + "\n"
    + slice("const NONCRYPTO = ", ";\n") + "\n"
    + slice("function isCryptoTrade(t) {", "\n  }") + "\n"
    + slice("function marketOf(t) {", "\n  }") + "\n"
    + slice("function earningsSeen(rows) {", "\n  }") + "\n"
    + slice("function earningsLineHTML(open, closed) {", "\n  }") + "\n"
    + "this.J2 = { capacityText, sectorLoadHTML, d14Sub, cyclesIn, cycleTags, cyclePick, inView, pickCycle, whichText, setsTable, CELL_MIN_N,"
    + " pyRound, viewRecord, openRowR, earningsSeen, earningsLineHTML,"
    + " view: () => cycleView, saved: () => cycleSaved, store: () => ({ ...store }), paints: () => paints.slice(),"
    + " set: (k, v) => { eval(k + ' = v'); } };", cx);
  const J2 = cx.J2;
  const DUE = [["2026-11-11", 2], ["2026-11-12", 1], ["2026-11-16", 9], ["2026-11-18", 3], ["2026-11-19", 5], ["2026-11-25", 7]];

  test("a full book says when slots free, on the engine's days, and what takes the first one", () => {
    J2.set("CAPACITY", { time_stops_due: DUE });
    const t = J2.capacityText(60);
    assert.equal(t, "Full: 60 trades open, and 60 is the most it holds at once. Trades that run out of time make room on "
      + "Wed 11 Nov (2) · Thu 12 Nov (1) · Mon 16 Nov (9) · Wed 18 Nov (3) · 12 more by Wed 25 Nov. A stop can make room sooner. "
      + "The 2 Nov rules buy their first trade when there is room.");
    assert.equal(J2.capacityText(60, true), t.replace(" The 2 Nov rules buy their first trade when there is room.", ""),
      "once the rules in force have a trade there is no first one to come");
    assert.equal(J2.capacityText(57), "Each new trade is $2,500 (A$2,500 on the ASX). Room for 3 more: 60 is the most it holds at once.");
    J2.set("POSITION_NOTIONAL", 0);
    assert.equal(J2.capacityText(59), "Room for 1 more: 60 is the most it holds at once.", "sized by risk: no one amount to name");
    J2.set("POSITION_NOTIONAL", 2500);
    J2.set("CAPACITY", null);
    assert.equal(J2.capacityText(60, true), "Full: 60 trades open, and 60 is the most it holds at once.", "no capacity block: no guessed day");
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

  test("the day-14 sub-line reads the engine's stamp, names the day it was read on, and says what the tested rule would have done", () => {
    assert.equal(J2.d14Sub({}), "");
    const kept = J2.d14Sub({ d14: { day: "2026-11-02", held: 15, mfe_r: 0.624, r: 0.596, tp1_hit: false } });
    assert.match(kept, /^<span class="num-sub jr-d14" title="[^"]*That rule would have kept this one\. For the record only: the bot does not use that rule\.">day 15: \+0\.60R<\/span>$/);
    assert.match(kept, /title="On day 15 \(2 Nov\) this trade stood at \+0\.60R, counted on the whole of it, and the best it had been was \+0\.62R\./);
    const cut = J2.d14Sub({ d14: { day: "2026-11-02", held: 14, mfe_r: 0.31, r: -0.2, tp1_hit: false } });
    assert.match(cut, /jr-d14 jr-d14-cut/);
    assert.match(cut, /have not reached \+0\.5R by day 14\. That rule would have sold this one\./);
    assert.match(cut, />day 14: -0\.20R ✂<\/span>$/);
    // a trade already past day 14 when the stamp began was read late: "d14 +3.28R" was day 35's reading
    const late = J2.d14Sub({ d14: { day: "2026-11-03", held: 35, mfe_r: 3.67, r: 3.28, tp1_hit: true } });
    assert.match(late, />day 35: \+3\.28R<\/span>$/);
    // ... and a reading weeks late cannot say where the trade stood by day 14: never "would have kept"
    assert.ok(!/would have/.test(late), late);
    assert.match(J2.d14Sub({ d14: { day: "2026-11-03", held: 35, mfe_r: 0.2, r: -0.3, tp1_hit: false } }), /That rule would have sold this one\./,
      "a best that is still short on day 35 was short on day 14");
    assert.match(J2.d14Sub({ d14: { day: "2026-12-29", held: 18, mfe_r: 0.9, r: 0.8, tp1_hit: false } }), /would have kept this one\./,
      "day 14 on a long weekend's Friday is read on day 18, the first day it can be");
    assert.ok(!/jr-d14-cut/.test(J2.d14Sub({ d14: { day: "2026-11-02", held: 14, mfe_r: 0.2, r: 1.1, tp1_hit: true } })),
      "past the first target the rule never applies");
  });

  // WHAT THE SWITCH OPENS ON (25 Dec 2026, owner: "What is no rules closes yet
  // in HC4-4"). Finding #38 (22 Dec) opened it on the newest rules whatever they
  // held; rules a day old were three empty boxes over 250 closed trades. Now:
  // the newest rules once they have enough closed trades to judge, until then
  // every trade -- and the table of the sets keeps each one's record apart.
  const BOOK = { closed: [{ cycle: "hc4-1", entry_date: "2026-09-22" }, { cycle: "w3-1", entry_date: "2026-08-02" }, { entry_date: "2026-07-01" }],
                 open: [{ cycle: "hc4-2", entry_date: "2026-11-03" }] };
  const MIN = J2.CELL_MIN_N;
  const byBot = (cycle, n, r) => Array.from({ length: n }, () => ({ cycle, entry_date: "2026-11-05", exit_reason: "stop", realized_r: r == null ? -1 : r }));
  const pressed = (html) => (html.match(/data-cyc="([^"]*)" aria-pressed="true"/g) || []).map((m) => m.split('"')[1]);
  const pills = (html) => (html.match(/aria-pressed="(?:true|false)">([^<]*)</g) || []).map((m) => m.replace(/^[^>]*>|<$/g, ""));
  const fresh = (live, saved, book) => { J2.set("LIVE_CYCLE", live); J2.set("cycleSaved", saved || ""); J2.set("cycleView", "all"); J2.set("state", { bot: book || BOOK }); };
  // values built inside the vm realm carry its prototypes: compare plain copies
  const plain = (v) => JSON.parse(JSON.stringify(v));

  test("the pills are the days the rules started, oldest first, and the newest is marked: no code is printed", () => {
    fresh("hc4-3");
    const pick = J2.cyclePick(BOOK);
    assert.deepEqual(pills(pick), ["All trades", "2 Aug", "21 Sep", "2 Nov", "22 Dec (now)"], "the newest rules have a pill before their first trade");
    // a date on a pill reads as that day's trades without the words before it
    assert.ok(/>All trades<\/button><span class="jr-cyc-lbl">or only the rules from<\/span><button/.test(pick), pick);
    assert.ok(!/hc4|w3-1|\blive\b/.test(pick.replace(/data-cyc="[^"]*"/g, "")), "a code, or 'live' (it reads as real money), is on a pill: " + pick);
    assert.deepEqual(plain(J2.cycleTags(BOOK)), ["w3-1", "hc4-1", "hc4-2", "hc4-3"]);
    assert.deepEqual(plain(J2.cyclesIn(BOOK)), ["w3-1", "hc4-1", "hc4-2"], "cyclesIn stays the book's own sets");
  });

  test("with nothing saved it opens on every trade while the newest rules are too new to judge, and says so", () => {
    fresh("hc4-3");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["all"]);
    assert.equal(J2.view(), "all");
    assert.equal(J2.inView(BOOK.closed).length, 3, "every closed trade, the ones from before the first set too");
    assert.equal(J2.whichText(BOOK), "The bot’s rules change from time to time, and each trade counts under the rules it was bought with. "
      + "The newest rules, from 22 Dec, have no closed trades yet, so this shows every trade it has closed.");
    const few = { closed: byBot("hc4-3", MIN - 1), open: [] };
    fresh("hc4-3", "", few);
    assert.deepEqual(pressed(J2.cyclePick(few)), ["all"]);
    assert.ok(J2.whichText(few).endsWith(` The newest rules, from 22 Dec, have only ${MIN - 1} closed trades so far, so this shows every trade it has closed.`), J2.whichText(few));
    assert.ok(J2.whichText({ closed: byBot("hc4-3", 1), open: [] }).includes(" have only 1 closed trade so far, so "));
  });

  test("... and on the newest rules from the count at which a group of trades is first judged; a hand close is not one of them", () => {
    const hand = { cycle: "hc4-3", entry_date: "2026-12-23", exit_reason: "manual", realized_r: 5 };
    const almost = { closed: [...byBot("hc4-3", MIN - 1), hand, hand], open: [] };
    fresh("hc4-3", "", almost);
    assert.deepEqual(pressed(J2.cyclePick(almost)), ["all"], "trades closed by hand say nothing about the rules");
    const enough = { closed: byBot("hc4-3", MIN).concat(BOOK.closed), open: [] };
    fresh("hc4-3", "", enough);
    assert.deepEqual(pressed(J2.cyclePick(enough)), ["hc4-3"]);
    assert.equal(J2.inView(enough.closed).length, MIN);
    assert.equal(J2.whichText(enough), "The bot’s rules change from time to time, and each trade counts under the rules it was bought with. "
      + "This shows only what was bought under the 22 Dec rules, the ones it uses now.");
  });

  test("the line under the pills says which trades the numbers are for, and when those rules ran", () => {
    fresh("hc4-3", "hc4-1");
    J2.cyclePick(BOOK);
    // "ran until", never "bought from .. to ..": a trade bought earlier on the day of
    // a change is the older rules' (AMC, SKYW and CHRD, 24 Dec 2026)
    assert.ok(J2.whichText(BOOK).endsWith(" This shows only what was bought under the 21 Sep rules, which ran until 2 Nov."), J2.whichText(BOOK));
    const enough = { closed: byBot("hc4-3", MIN).concat(BOOK.closed), open: [] };
    fresh("hc4-3", "all", enough);
    J2.cyclePick(enough);
    assert.ok(J2.whichText(enough).endsWith(" it was bought with. This shows every trade it has closed."), J2.whichText(enough));
    assert.equal(J2.whichText({ closed: [], open: [] }), "", "an empty book has nothing to explain");
  });

  test("a saved choice still wins: All, or a set the switch offers", () => {
    const enough = { closed: byBot("hc4-3", MIN).concat(BOOK.closed), open: [] };
    fresh("hc4-3", "all", enough);
    assert.deepEqual(pressed(J2.cyclePick(enough)), ["all"]);
    fresh("hc4-3", "hc4-1");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-1"]);
    assert.equal(J2.inView(BOOK.closed).length, 1);
  });

  test("a saved set the switch no longer offers falls back to what the page would open on", () => {
    fresh("hc4-3", "gone");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["all"]);
    assert.equal(J2.saved(), "gone", "the stored choice itself is left alone: only a tap rewrites it");
  });

  test("an empty book has no switch and nothing narrowed", () => {
    fresh("hc4-3", "hc4-1");
    assert.equal(J2.cyclePick({ closed: [], open: [] }), "");
    assert.equal(J2.view(), "all");
    assert.equal(J2.cyclePick({}), "", "a book with no lists at all");
  });

  test("a tap is remembered; the newest rules are remembered as the newest, never by their code, so the page follows the next ones", () => {
    fresh("hc4-3");
    J2.set("store", {}); J2.set("paints", []);
    J2.pickCycle("hc4-1");
    assert.deepEqual(plain(J2.store()), { "gbs:jr-cycle": "hc4-1" });
    J2.pickCycle("all");
    assert.deepEqual(plain(J2.store()), {}, "All is what the page opens on today: nothing to remember");
    J2.pickCycle("hc4-3");
    assert.deepEqual(plain(J2.store()), { "gbs:jr-cycle": "live" });
    assert.equal(J2.saved(), "live");
    assert.deepEqual(plain(J2.paints()), ["bot", "bot", "bot"], "every tap repaints what follows the switch, once");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-3"]);
    // ... so when the next rules start, a viewer who last tapped the newest pill is on it
    J2.set("LIVE_CYCLE", "hc4-4");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-4"]);
    // once the newest rules are what the page opens on, All is a choice and is kept, and they are not
    const enough = { closed: byBot("hc4-3", MIN).concat(BOOK.closed), open: [] };
    fresh("hc4-3", "", enough); J2.set("store", {});
    J2.pickCycle("all");
    assert.deepEqual(plain(J2.store()), { "gbs:jr-cycle": "all" });
    J2.pickCycle("hc4-3");
    assert.deepEqual(plain(J2.store()), {});
    // storage refused (a private window): the tap still takes effect for this page
    fresh("hc4-3");
    J2.set("storeThrows", true);
    J2.pickCycle("hc4-2");
    assert.equal(J2.saved(), "hc4-2");
    assert.deepEqual(pressed(J2.cyclePick(BOOK)), ["hc4-2"]);
    J2.set("storeThrows", false);
  });

  // ── the sets of rules side by side (25 Dec 2026) ──
  const tableRows = (d) => (J2.setsTable(d).match(/<tr data-set.*?<\/tr>/g) || []).map((tr) =>
    [/data-set="([^"]*)"/.exec(tr)[1], ...(tr.match(/<td.*?<\/td>/g) || []).map((td) => td.replace(/<small>/g, " | ").replace(/<[^>]+>/g, ""))]);
  const what = (tag) => VivekUtil.rulesWhat(tag).replace(/'/g, "&#39;");

  test("the table of the sets: what changed, open now, closed by the bot, their average and total, and the hand closes apart", () => {
    fresh("hc4-3");
    const c = (cycle, reason, r, day) => ({ cycle, exit_reason: reason, realized_r: r, entry_date: day });
    const d = { closed: [c(undefined, "stop", -1, "2026-06-28"), c(undefined, "manual", 2, "2026-07-01"), c("w3-1", "manual", 0.5, "2026-08-03"),
        ...byBot("hc4-1", MIN, -0.2), c("hc4-2", "time", 0.3, "2026-11-04"), null],
      open: [{ cycle: "hc4-1", entry_date: "2026-10-01" }, { cycle: "hc4-2", entry_date: "2026-11-04" }, { cycle: "hc4-2", entry_date: "2026-11-05" }] };
    assert.deepEqual(tableRows(d), [
      ["", "Before 2 Aug | from 28 Jun", "The first rules.", "0", "1", "-1.00R", "-1.00R", "+2.00R | 1 trade"],
      ["w3-1", "2 Aug | to 21 Sep", what("w3-1"), "0", "0", "—", "—", "+0.50R | 1 trade"],
      ["hc4-1", "21 Sep | to 2 Nov", what("hc4-1"), "1", String(MIN), "-0.20R", "-4.00R", "—"],
      ["hc4-2", "2 Nov | to 22 Dec", what("hc4-2"), "2", "1", "+0.30R", "+0.30R", "—"],
      ["hc4-3", "22 Dec | now", what("hc4-3"), "0", "0", "—", "—", "—"]]);
    // an average over too few trades is grey and says why; one that can be judged has its colour
    const html = J2.setsTable(d);
    assert.equal((html.match(/is-few" title="Fewer than 20 trades: too few to judge"/g) || []).length, 2);
    assert.ok(/<td class="num r-neg">-0\.20R<\/td>/.test(html));
    assert.ok(!/hc4|w3-1|\bcycle\b/.test(html.replace(/data-set="[^"]*"/g, "")), "a filing code is printed: " + html);
  });

  test("the table in dollars and cents, with no R in it: its columns add up to the tiles above it", () => {
    fresh("hc4-3");
    const c = (cycle, reason, r, usd, more) => Object.assign({ cycle, exit_reason: reason, realized_r: r, risk_usd: usd, market: "nasdaq", entry_date: "2026-10-01" }, more);
    const d = { closed: [c("hc4-1", "stop", -1, 300), c("hc4-1", "time", 0.5, 100), c("hc4-1", "manual", 2, 50), c("hc4-2", "stop", -1.2, 200, { market: "asx" }), c("hc4-2", "trail", 0.001, 100)], open: [] };
    J2.set("detail", false);
    try {
      const rows = tableRows(d).filter((r) => r[4] !== "0").map((r) => [r[0], ...r.slice(4)]);
      assert.deepEqual(rows, [
        ["hc4-1", "2", "-25c", "-$250", "+$100 | 1 trade"],      // -300 + 50, and 2R of $50 by hand
        ["hc4-2", "2", "-60c", "-$120", "—"]]);                  // A$240 at 0.50, and 10 cents
      const html = J2.setsTable(d);
      assert.ok(html.includes('<th class="num">For each $1 at risk</th><th class="num">Total</th>') && !/\dR\b/.test(html), html);
      assert.ok(J2.setsTable({ closed: [c("hc4-1", "stop", -1.2, 300)], open: [] }).includes(">-$1.20</td>"), "past a dollar it is said in dollars");
    } finally { J2.set("detail", true); }
  });

  test("rules nobody has written a line for yet still get their row, named by their code", () => {
    // only a tab opened before the next rules' pages were published can meet one
    fresh("hc9-1", "", { closed: [], open: [{ cycle: "hc9-1", entry_date: "2027-03-02" }] });
    const row = tableRows({ closed: [], open: [{ cycle: "hc9-1", entry_date: "2027-03-02" }] });
    assert.deepEqual(row, [["hc9-1", "hc9-1 | now", "", "1", "0", "—", "—", "—"]]);
  });

  test("the table counts every trade once, whatever is odd about it, and is only a table", () => {
    fresh("hc4-3");
    const d = { closed: [...byBot("hc4-1", 3), { cycle: "hc4-1", exit_reason: "stop", realized_r: null, entry_date: "2026-10-01" }], open: [{ cycle: "hc4-1", entry_date: "2026-10-01" }, null] };
    const r2 = tableRows(d).find((r) => r[0] === "hc4-1");
    assert.deepEqual(r2.slice(3, 5), ["1", "3"], "a closed trade with no R on file is not an open one");
    assert.equal(tableRows(d)[0][0], "hc4-1", "no trade from before the first set: no line for it");
    assert.equal(J2.setsTable({ closed: [], open: [] }), "");
    assert.ok(!/<button|<a |<input|onclick|data-cyc/.test(J2.setsTable(BOOK)), "the switch is the control: the table is a record");
    fresh('"><img src=x>', "", BOOK);
    assert.ok(!/<img/.test(J2.setsTable(BOOK)) && !/<img/.test(J2.cyclePick(BOOK)), "a hostile code reached the page as markup");
    // (the line under the pills is written as text)
    assert.ok(/if \(say\) say\.textContent = whichText\(d0\);/.test(SRC));
  });

  test("the table and the rules-against-hand chart give one answer, and it is every trade's whatever the switch shows", () => {
    const live = CASES.cases.find((c) => c.name.startsWith("live book"));
    fresh("hc4-2", "hc4-1", live);
    J2.cyclePick(live);
    const rows = tableRows(live), pts = J.rulesHandSeries(live.closed), last = pts[pts.length - 1];
    assert.equal(rows.reduce((n, r) => n + Number(r[4]), 0), last.rn);
    assert.ok(Math.abs(rows.reduce((n, r) => n + (parseFloat(r[6]) || 0), 0) - last.rules) < 0.02);
  });

  test("renderSide settles the switch before it narrows the rows, and the tiles and the curve read the rules closes alone", () => {
    const body = slice("function renderSide(side, viewOnly) {", "\n  }");
    const iPick = body.indexOf('const pickHTML = side === "bot" ? cyclePick(d0) : "";');
    const iView = body.indexOf("closed: inView(d0.closed || [])");
    assert.ok(iPick >= 0 && iView > iPick, "cyclePick must run before inView reads cycleView, or the first paint shows the last view");
    assert.ok(body.includes("const rec = viewRecord(d);"), "the record must be worked out on the narrowed rows");
    assert.ok(body.includes("const s = stats(rec.rules, d.open.length);"), "the tiles' drawdown and $ must read the rules closes");
    assert.ok(/drawEquity\(pre \+ "-equity", series\(rec\.rules\),/.test(body), "the curve must read the same rules closes as the tiles");
    assert.ok(body.includes("statCards(tiles, s, rec, acct)") && body.includes("recordEmpty(cycleView)"),
      "rules with no trade are said in words, any other view gets the tiles");
    assert.ok(body.includes('noteEl.innerHTML = recordNote(rec, acct)') && /const acct = cycleView === "all" && [^\n]* \? accountNow\(d0\) : null;/.test(body), "the reasons, the hand closes and the way to the whole account print under the tiles");
    assert.ok(body.includes("whichText(d0)") && body.indexOf("whichText(d0)") > iPick, "the line under the pills must be written after the switch is settled");
    // one set's running total is drawn for a set that has something to draw,
    // never a second copy of the chart under it, and never an empty box
    assert.ok(/querySelectorAll\("#sec-bot \.jr-one-set"\)\.forEach\(\(el\) => \{ el\.hidden = cycleView === "all" \|\| !rec\.nRules; \}\)/.test(body));
    // and the boot reads the saved choice without assuming storage works
    assert.ok(/let cycleSaved = "";\n  try \{ cycleSaved = localStorage\.getItem\(CYC_KEY\) \|\| ""; \} catch \(_\) \{/.test(SRC));
    assert.ok(/if \(cyc\) \{ pickCycle\(cyc\.getAttribute\("data-cyc"\) \|\| "all"\); refocus\(/.test(SRC), "the pills are not wired to pickCycle");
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
      state: { bot: book }, $: el, document: doc, cycleView: "hc4-2", detail: true,
      cyclePick: () => "", inView: (rows) => rows.filter((r) => r.cycle === "hc4-2"),
      viewRecord: (d) => ({ rules: d.closed, nRules: d.closed.length, nHand: 0, nOpen: d.open.length }), rulesName: (t) => t,
      whichText: () => "", setsTable: () => "", checksTally: () => "",
      stats: () => ({}), statCards: () => { drew.push("#bot-stats"); }, recordEmpty: () => "", recordNote: () => "",
      cycleLine: block("#bot-hc"), checkpointLine: block("#bot-pr"), w3Line: block("#bot-w3"), renderTide: said("#bot-fall"),
      series: () => [], drawEquity: (id) => { drew.push("#" + id); }, drawRulesHand: (id) => { drew.push("#" + id); },
      paintOpen: said("#bot-open"), deciderHTML: () => "", closedRows: () => "" };
    const renderSide = new Function(...Object.keys(args),
      slice("function renderSide(side, viewOnly) {", "\n  }") + "\nreturn renderSide;")(...Object.values(args));
    const FOLLOWS = ["#bot-cycle-pick", "#bot-which", "#bot-stats", "#bot-rec", "#bot-equity", "#bot-equity-of", "#bot-closed", "#bot-closed-n"];
    const WHOLE_BOOK = ["#bot-sets", "#bot-checks-body", "#bot-checks-n", "#bot-fall", "#bot-rchart", "#bot-open"];
    renderSide("bot", true);
    assert.deepEqual([...new Set(drew)].filter((x) => x !== "#bot-open-n").sort(), [...FOLLOWS].sort());
    drew.length = 0;
    renderSide("bot");
    assert.deepEqual([...new Set(drew)].filter((x) => x !== "#bot-open-n").sort(), [...FOLLOWS, ...WHOLE_BOOK].sort(),
      "the load and the 3-minute refresh still draw every block");
    // and none of the blocks a tap leaves standing reads the chosen cycle
    for (const fn of ["cycleLine", "checkpointLine", "w3Line", "checksTally", "setsTable", "renderTide", "drawRulesHand", "paintOpen"]) {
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
    const plainEl = { set innerHTML(v) { if (/W3/.test(v)) w3 = { open: false }; }, set textContent(v) {} };
    const box = { set innerHTML(v) { list = mkList(v); },
      querySelector: (s) => (s === "[data-more]" ? list.btn : list.wrap && list.wrap.classList.contains("is-open") ? list.wrap : null) };
    const doc = { querySelector: (s) => (s === "#bot-w3 details[open]" && w3.open ? w3 : null),
      querySelectorAll: (s) => (s === "#bot-w3 details" ? [w3] : []) };
    const nil = () => "";
    const closes = (n) => Array.from({ length: n }, (_, i) => ({ symbol: "S" + i, realized_r: 0.1 }));
    const args = {
      state: { bot: { closed: closes(241), open: [] } }, $: (s) => (s === "#bot-closed" ? box : plainEl), document: doc, cycleView: "all",
      cyclePick: nil, inView: (rows) => rows, viewRecord: () => ({ rules: [], nRules: 1, nHand: 0, nOpen: 0 }), stats: () => ({}), statCards: nil,
      rulesName: nil, whichText: nil, setsTable: nil, checksTally: nil, accountNow: nil,
      recordEmpty: nil, recordNote: nil, cycleLine: nil, checkpointLine: nil, w3Line: () => "W3", renderTide: nil,
      series: () => [], drawEquity: nil, drawRulesHand: nil, paintOpen: nil, deciderHTML: nil,
      CLOSED_PREVIEW: 10, cardReg: {}, esc: String, exitMs: () => 0, dollarsOf: () => null, legacyCell: () => ({ cls: "", tip: "" }),
      zeroCls: nil, reasonWord: nil, symCell: nil, gradeChip: nil, gradeOf: nil, excursionTip: nil, rChip: nil, pcls: nil, d2: nil, stamp: nil, openedMs: nil, closeStamp: nil,
      holdText: nil, reasonTip: nil, wfeMark: nil };
    // `detail` as it is on a page where the full columns were asked for; the
    // plain list of the same trades folds through the same function
    for (const detail of [true, false]) {
    list = { wrap: null, btn: null }; w3 = { open: false }; args.state.bot.closed = closes(241);
    const fns = new Function(...Object.keys(args), `let detail = ${detail}, openAll = false;\n` + slice("function closedRows(list, side) {", "\n  }") + "\n" +
      slice("function plainClosed(sorted, side) {", "\n  }") + "\n" + slice("const moreButton = ", "</button>`);") + "\n" + slice("const dayOnly = ", ";\n") + "\n" +
      slice("function foldList(btn, open) {", "\n  }") + "\n" + slice("function renderSide(side, viewOnly) {", "\n  }") +
      "\nreturn { renderSide, foldList };")(...Object.values(args));
    const isOpen = () => !!(list.wrap && list.wrap.classList.contains("is-open"));
    fns.renderSide("bot");
    assert.ok(list.btn && !isOpen(), "the list starts shut");
    fns.renderSide("bot");
    assert.ok(!isOpen() && !w3.open, "a repaint opens nothing by itself");
    fns.foldList(list.btn, true); w3.open = true;
    const before = list.btn;
    fns.renderSide("bot");
    assert.notEqual(list.btn, before, "the repaint draws a new list");
    assert.ok(isOpen(), "the refresh folded the list he was reading");
    assert.equal(list.btn.getAttribute("aria-expanded"), "true");
    assert.equal(list.btn.firstChild.nodeValue, "Show fewer ");
    assert.ok(w3.open, "the refresh folded the old cycle's exits");
    fns.foldList(list.btn, false);
    assert.equal(list.btn.firstChild.nodeValue, "Show all 241 closed trades ", "shut again, the button says how many there are");
    fns.renderSide("bot");
    assert.ok(!isOpen(), "a list he shut stays shut");
    fns.foldList(list.btn, true);
    fns.renderSide("bot", true);
    assert.ok(!isOpen(), "another cycle is another list");
    args.state.bot.closed.length = 3;          // ten or fewer: no button, and nothing to open
    list = mkList(">Show all 241 closed trades <button aria-expanded=\"true\" data-all=\"x\"");
    list.wrap.classList.toggle("is-open", true);
    fns.renderSide("bot");
    assert.equal(list.btn, null);
    }
    // the tap goes through the same fold
    assert.ok(/if \(more\.getAttribute\("aria-expanded"\) === "true"\) stayPut\(more, \(\) => foldList\(more, false\)\); else foldList\(more, true\);/.test(SRC));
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
    assert.equal(html, `<div class="jr-sec-line jr-earn-line" title="The date was not known for 18 of 48 NASDAQ trades bought since this was recorded ` +
      `(the look-up failed on 2, no date was listed for 16). 6 older open trades were bought before that."><b>NASDAQ</b> ` +
      `The bot tries not to buy a share just before the company reports its results. For 8 of the ones it holds it could not find that date, so it bought without knowing.</div>`,
      "one number a reader can use in the sentence, the rest in the tooltip");
  });

  test("the line shrinks to what is true: no cause list at zero, no stamp note at none, nothing before the first stamp", () => {
    const LEAD = (tip) => `<div class="jr-sec-line jr-earn-line" title="${tip}"><b>NASDAQ</b> The bot tries not to buy a share just before the company reports its results.`;
    assert.equal(J2.earningsLineHTML(many(OK, 4), []),
      `${LEAD("The date was known for all 4 NASDAQ trades bought since this was recorded.")} It knew that date for all 4 checked so far.</div>`, "nothing unknown: no count of nothing");
    assert.equal(J2.earningsLineHTML([...many(FAILED, 1), ...many(nas(), 1)], undefined),
      `${LEAD("The date was not known for 1 of 1 NASDAQ trade bought since this was recorded (the look-up failed on 1). 1 older open trade was bought before that.")} ` +
      `For 1 of the ones it holds it could not find that date, so it bought without knowing.</div>`);
    assert.equal(J2.earningsLineHTML(many(nas(), 9), many(nas(), 3)), "", "no fill stamped yet: no line");
    assert.equal(J2.earningsLineHTML([{ market: "asx" }, { market: "crypto" }], []), "", "no NASDAQ row: no line");
    assert.equal(J2.earningsLineHTML(undefined, undefined), "");
    // unknown on closed trades alone: nothing is claimed of the open ones
    assert.equal(J2.earningsLineHTML([], many(NODATE, 2)),
      `${LEAD("The date was not known for 2 of 2 NASDAQ trades bought since this was recorded (no date was listed for 2).")}</div>`);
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
      // 22 Dec: the earnings line, the record tiles and their notes; 25 Dec: the table of the sets
      + slice("function earningsSeen(rows) {", "\n  }") + slice("function earningsLineHTML(open, closed) {", "\n  }")
      + slice("function statCards(host, s, rec, acct) {", "\n  }") + slice("function recordNote(rec, acct) {", "\n  }")
      + slice("function recordEmpty(view) {", "\n  }") + slice("function viewRecord(d) {", "\n  }")
      + slice("function setsTable(d) {", "\n  }") + slice("function whichText(d) {", "\n  }");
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
