#!/usr/bin/env node
/* Review-chip tests for public/js/journal.js.

   Owner instruction, 2026-07-28: "Flag this in the future so i can verify
   whether claude or I should take the position or not." The server computes the
   flag (scanner/broker/vivek_bot.review_flags, tests/test_review_flags.py) and
   writes it onto the book row; this file covers the last hop, the one where the
   owner actually reads it.

   It runs the REAL function, sliced out of the shipped file at load time rather
   than re-typed here. journal.js is one big IIFE with no export surface, and the
   old house pattern (test/unit.test.js, deleted 2026-09-21) mirrored the maths — which
   is fine for arithmetic that would fail loudly, and wrong for this: a mirrored
   copy of a chip renderer drifts silently, and a chip that silently stops
   rendering is indistinguishable from a position that was never flagged. So the
   extraction is deliberately brittle. If someone renames or removes reviewChip,
   this file fails to load and says so, which is the alarm we want.

   Run with: node test/journal_review.test.js
*/
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let passed = 0, failed = 0;
function test(name, fn) {
  try { fn(); console.log(`  ✓  ${name}`); passed++; }
  catch (e) {
    const loc = (e.stack || "").split("\n").slice(1).find((l) => l.includes("journal_review.test.js"));
    console.error(`  ✗  ${name}\n     ${e.message}${loc ? "\n     " + loc.trim() : ""}`);
    failed++;
  }
}
function suite(name) { console.log(`\n── ${name} ──`); }

// ── pull the real reviewChip out of the shipped file ─────────────────────────
const SRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");

function slice(startMarker, endMarker) {
  const a = SRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — was it renamed?`);
  const b = SRC.indexOf(endMarker, a);
  assert.ok(b > a, `could not find the end of "${startMarker}"`);
  return SRC.slice(a, b + endMarker.length);
}

// esc comes along for the ride — the chip's escaping is part of what is tested,
// so mocking it would test the mock. So do the money helpers (25 Dec 2026): the
// chip prints a dollar figure in the row's own currency.
const escSrc = slice("const esc = (s) =>", ";\n");
const moneySrc = slice("const _fmtMemo = new Map();", "const NF = (loc, o) => _memoFmt(Intl.NumberFormat, \"n\", loc, o);") + "\n"
  + slice("const money0 = (v)", ";\n") + "\n" + slice("const isAudRow = (t)", ";\n") + "\n"
  + slice("const faceMoney0 = (t, v)", ";\n");
const chipSrc = slice("const reviewChip = (t) => {", "\n  };");

const ctx = vm.createContext({});
vm.runInContext(`${escSrc}\n${moneySrc}\n${chipSrc}\nthis.reviewChip = reviewChip; this.esc = esc;`, ctx);
const { reviewChip } = ctx;

const flagged = (over) => Object.assign({
  symbol: "MDB", direction: "long", status: "open",
  review: [{ code: "heavy_risk", share_pct: 26.7, stop_pct: 24.0, risk_usd: 1200,
             limit_usd: 4500,
             note: "a 1R loss here is $1,200 - 27% of the $4,500 daily loss guard, on a 24% stop" }],
}, over || {});

// ── what renders and what does not ───────────────────────────────────────────
suite("review chip — presence");

test("a flagged position renders a chip", () => {
  const html = reviewChip(flagged());
  assert.ok(html.includes("jr-review"), html);
  // What it stands to lose, never "27% of the day" (until 25 Dec 2026): four
  // test readers in four took that for a price move.
  assert.ok(html.includes("\u2691 risks $1,200<"), html);
  assert.ok(!/% of the day/.test(html), html);
});

test("a clean position renders nothing", () => {
  assert.equal(reviewChip({ symbol: "BHP", review: [] }), "");
});

test("a row written before flags existed renders nothing", () => {
  // Absent key, not an empty array. Both are silent, but the book keeps them
  // apart on purpose and neither may throw here.
  assert.equal(reviewChip({ symbol: "BHP" }), "");
  assert.equal(reviewChip({ symbol: "BHP", review: null }), "");
});

test("a closed position still shows its flag", () => {
  // Deliberate. The flag records what was known at ENTRY, and the flagged
  // trades' outcomes are the only evidence that ever tells us whether the
  // threshold is set sensibly. Hiding it on close deletes that evidence.
  const html = reviewChip(flagged({ status: "closed", exit: 88.2 }));
  assert.ok(html.includes("\u2691 risked $1,200<"), html);
});

test("an ASX row's figure says it is Australian dollars", () => {
  // risk_usd is booked at face value in the market's own currency.
  assert.ok(reviewChip(flagged({ market: "asx" })).includes("\u2691 risks A$1,200<"));
});

// ── the numbers it shows ─────────────────────────────────────────────────────
suite("review chip — content");

test("the tooltip says what it stood to lose, against what, and that the flag changes nothing", () => {
  // The server's own sentence ("a 1R loss here is $1,200 - 27% of the $4,500
  // daily loss guard, on a 24% stop") was the tooltip until 25 Dec 2026. Its
  // facts stay; its words were the engine's.
  const title = /title="([^"]*)"/.exec(reviewChip(flagged()))[1];
  assert.equal(title, "Flagged for its size of risk: it stood to lose $1,200 at its first stop. " +
    "That is 27% of the loss in a day at which the bot stops buying on that market. Noted when it was bought. The flag changes nothing.");
  // a breach stops the buying; nothing caps what the open trades can lose
  assert.ok(!/may lose/.test(title), title);
  assert.ok(!/\b1R\b|loss guard/.test(title), title);
});

test("a flag with no figures says what it can, never blank and never a zero", () => {
  // Defensive: a future flag code need not carry risk_usd or share_pct, and the
  // chip must degrade to "there is something here" rather than to "$0" or "0%",
  // which would read as reassurance.
  for (const f of [{ code: "some_future_code", note: "x" }, { code: "heavy_risk", risk_usd: 0 }, { code: "heavy_risk", risk_usd: "369" }]) {
    const html = reviewChip(flagged({ review: [f] }));
    assert.ok(html.includes("\u2691 bigger risk<"), html);
    assert.ok(/title="[^"]{20,}"/.test(html), `expected a real title: ${html}`);
    assert.ok(!/\$0|\b0%|NaN|undefined/.test(html), html);
  }
  // the dollars without the share: the share is left out, not guessed
  const html = reviewChip(flagged({ review: [{ code: "heavy_risk", risk_usd: 400 }] }));
  assert.ok(html.includes("\u2691 risks $400<") && !html.includes("%"), html);
});

test("only the first flag is rendered", () => {
  const html = reviewChip(flagged({
    review: [{ code: "heavy_risk", share_pct: 26.7, risk_usd: 1200, note: "first" },
             { code: "other", share_pct: 99, risk_usd: 4444, note: "second" }],
  }));
  assert.ok(html.includes("27%") && html.includes("$1,200"), html);
  assert.ok(!html.includes("99%") && !html.includes("4,444"), html);
});

// ── it is markup, built from a row the server wrote ──────────────────────────
suite("review chip — escaping");

test("nothing on the row can break out of the title attribute or add markup", () => {
  // The note is no longer printed, but the row is still server data: treat every
  // field the chip reads as untrusted on principle.
  const evil = `"><img src=x onerror=alert(1)>`;
  for (const over of [{ note: evil }, { risk_usd: evil }, { share_pct: evil }, { risk_usd: 1200, share_pct: evil }]) {
    const html = reviewChip(flagged({ review: [Object.assign({ code: "heavy_risk", share_pct: 20 }, over)] }));
    assert.ok(!html.includes("<img") && !html.includes("onerror"), html);
    assert.equal((html.match(/"/g) || []).length, 4, `an attribute was broken open: ${html}`);
  }
});

// ─────────────────────────────── summary ─────────────────────────────────────
console.log(`\n${"─".repeat(48)}`);
if (failed) {
  console.error(`FAILED  ${failed} test(s) failed, ${passed} passed`);
  process.exit(1);
} else {
  console.log(`ALL ${passed} tests passed`);
}
