#!/usr/bin/env node
/* "Close all" tests for public/js/journal.js.

   Owner ask, 2026-09-17: "I want the ability to Close all trades i've taken and
   also all trades Claude has taken — i want a button for each."

   This is the most destructive control on the journal page: one click can close a
   whole book. So this file is mostly about what the handler REFUSES to do —
   the same emphasis as tests/test_resize_book_notional.py, for the same reason.

   It runs the REAL handlers, sliced out of the shipped file at load time rather
   than re-typed here (the house pattern from journal_review / journal_stale /
   journal_money). journal.js is one big IIFE with no export surface, so the whole
   CLOSE ALL block is lifted between two markers and executed against injected
   stubs. If someone renames the block's first or last symbol this file fails to
   load and says so, which is the alarm we want: a re-typed copy of a close path
   would drift silently, and a close path that silently sends the wrong body is
   exactly the 2026-08-07 "six closes went missing" failure.

   THE "ME" SIDE WENT WITH THE MANUAL JOURNAL (2026-09-21, owner: "rip the guts
   out of the entire journal MY section"). closeAllMine, its store writes and its
   host are gone; what is left is ONE destructive control, Claude's book, and the
   refusals below are the whole point of the file.

   Run with: node test/close_all.test.js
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

/* Tests are QUEUED and run strictly in order. The first draft ran them
 * concurrently, which raced the summary line ahead of the async cases: it
 * printed a green count while three tests were still failing behind it. A
 * harness that can report green mid-run is worse than no harness. */
let passed = 0, failed = 0;
const QUEUE = [];
function test(name, fn) { QUEUE.push({ name, fn }); }
const suite = (name) => QUEUE.push({ suite: name });
async function runQueue() {
  for (const item of QUEUE) {
    if (item.suite) { console.log(`\n── ${item.suite} ──`); continue; }
    try { await item.fn(); console.log(`  ✓  ${item.name}`); passed++; }
    catch (e) { console.error(`  ✗  ${item.name}\n     ${e.message}`); failed++; }
  }
}

// ── lift the real CLOSE ALL block out of the shipped file ────────────────────
const SRC = fs.readFileSync(path.resolve(__dirname, "../public/js/journal.js"), "utf8");
function between(startMarker, endMarker) {
  const a = SRC.indexOf(startMarker);
  assert.ok(a >= 0, `journal.js no longer contains "${startMarker}" — renamed?`);
  const b = SRC.indexOf(endMarker, a);
  assert.ok(b > a, `could not find "${endMarker}" after "${startMarker}"`);
  return SRC.slice(a, b);
}
const BLOCK = between("const CLOSE_ALL_MAX =", "\n  // \u2500\u2500 wire-up");

/* A fresh sandbox per test: every handler mutates module state (closeAllBusy)
 * and the stubs record calls, so sharing one would let tests leak into each
 * other in exactly the direction that hides a double-send. */
// The shipped fetch-timeout helpers, lifted whole: closeAllBot posts through
// fetchT and classifies a timeout with isTimeoutErr (audit 2026-12-02).
const FETCH_HELPERS = between("const FETCH_TIMEOUT_MS =", "\n  // The same cap on a promise")
  + between("const isTimeoutErr = (e) =>", ";\n") + ";\n";

/* `typed` is what stands in the password box; null = the page has no such box. */
function load({ botOpen = [], confirmAnswer = true, fetchImpl, loadBotImpl, typed = "open sesame" } = {}) {
  const log = { alerts: [], confirms: [], posts: [], painted: [], loads: 0, focused: 0, strip: 0 };
  const box = typed == null ? null : { value: typed, focus: () => { log.focused++; } };
  // Timers are QUEUED, never run on their own: a test steps the landing watch
  // one poll at a time with flushTimer().
  const timers = [];
  const state = { bot: { open: botOpen, closed: [] } };
  const ctx = vm.createContext({
    console,
    JSON, Date, Number, String, Object, Array, Promise, Set, isFinite, parseFloat, Error,
    AbortSignal, AbortController, VivekUtil: globalThis.VivekUtil,
    state,
    $: (sel) => (sel === "#bot-close-pass" ? box : null),
    alert: (m) => log.alerts.push(String(m)),
    confirm: (m) => { log.confirms.push(String(m)); return confirmAnswer; },
    paintOpen: (side) => log.painted.push(side),
    renderAll: () => {},
    window: { VivekStalled: { refresh: () => { log.strip++; } } },
    loadBot: (fresh) => { log.loads++; return loadBotImpl ? loadBotImpl(state, fresh) : Promise.resolve(); },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
    fetch: fetchImpl || ((url, opts) => {
      log.posts.push({ url, body: JSON.parse(opts.body), method: opts.method });
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true }) });
    }),
  });
  vm.runInContext(
    FETCH_HELPERS + BLOCK + "\nthis.botMark = botMark; this.closeAllControl = closeAllControl;" +
    "\nthis.closeAllBot = closeAllBot; this.busy = () => closeAllBusy;" +
    "\nthis.CLOSE_ALL_MAX = CLOSE_ALL_MAX; this.POLL_TRIES = CLOSE_ALL_POLL_TRIES;", ctx);
  const settle = () => new Promise((r) => setImmediate(r));
  const flushTimer = async () => {
    const t = timers.shift();
    assert.ok(t, "no timer was scheduled");
    t.fn();
    for (let i = 0; i < 5; i++) await settle();
  };
  return { ctx, log, timers, flushTimer, state, box };
}

const botRow = (over) => Object.assign(
  { symbol: "FPH", market: "asx", direction: "long", last_mark: 33.5 }, over || {});
// ═══════════════════════════ the price rule ═══════════════════════════════════
suite("botMark — fail-closed, no honest price means no close");

test("a finite positive mark is the close price", () => {
  assert.equal(load().ctx.botMark({ last_mark: 12.5 }), 12.5);
});

test("absent, zero, negative, NaN, Infinity and string marks all refuse", () => {
  const { ctx } = load();
  for (const v of [undefined, null, 0, -1, NaN, Infinity, "12.5", {}]) {
    assert.equal(ctx.botMark({ last_mark: v }), null, `last_mark ${String(v)} must refuse`);
  }
  assert.equal(ctx.botMark(null), null);
});

// ═══════════════════════════ the button ═══════════════════════════════════════
suite("closeAllControl — nothing to close, nothing to click");

test("an empty book renders NO button at all", () => {
  assert.equal(load().ctx.closeAllControl("bot", []), "");
});

test("the button states the exact count and carries its side", () => {
  const html = load().ctx.closeAllControl("bot", [botRow(), botRow()]);
  assert.ok(html.includes("Close all 2"), html);
  assert.ok(html.includes('data-closeall="bot"'), html);
  assert.ok(html.includes("jr-close-all"), html);
});

test("the button names WHOSE positions it closes", () => {
  // There is only one book left to close (the manual side went 2026-09-21), and
  // the label still says whose it is: this button writes the real track record.
  assert.ok(/Claude's/.test(load().ctx.closeAllControl("bot", [botRow()])));
});

// ═══════════════════════════ Claude's side ════════════════════════════════════
suite("closeAllBot — the bot book is the real track record");

test("declining the confirm sends NOTHING", async () => {
  const { ctx, log } = load({ botOpen: [botRow()], confirmAnswer: false });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 0);
  assert.equal(log.confirms.length, 1);
});

test("the confirm names the exact count before anything is sent", async () => {
  const { ctx, log } = load({ botOpen: [botRow(), botRow({ symbol: "BHP" })], confirmAnswer: false });
  await ctx.closeAllBot();
  assert.match(log.confirms[0], /^Close ALL 2 open trades now\?\n\nEach closes at its last price, all in one go\.\n\nThis changes the bot's record for good\. It cannot be undone from this page\.$/);
});

test("it posts ONE batch to /api/close, journal_type bot, each at its own last_mark", async () => {
  const { ctx, log } = load({ botOpen: [
    botRow({ symbol: "FPH", last_mark: 33.5 }),
    botRow({ symbol: "MDB", market: "nasdaq", last_mark: 210.25 }),
  ] });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 1, "exactly one request, however many closes");
  const { url, method, body } = log.posts[0];
  assert.equal(url, "/api/close");
  assert.equal(method, "POST");
  assert.equal(body.journal_type, "bot");
  assert.deepEqual(body.closes, [
    { symbol: "FPH", market: "asx", direction: "long", price: 33.5 },
    { symbol: "MDB", market: "nasdaq", direction: "long", price: 210.25 },
  ]);
});

test("a row with no usable mark is NAMED in the confirm, and left open", async () => {
  const { ctx, log } = load({ botOpen: [
    botRow({ symbol: "FPH", last_mark: 33.5 }),
    botRow({ symbol: "GHOST", last_mark: null }),
  ] });
  await ctx.closeAllBot();
  assert.match(log.confirms[0], /^Close the one open trade \(FPH\) now, at its last price\?\n\nThis changes/);
  assert.match(log.confirms[0], /\n\nLeft open, because they have no usable price: GHOST$/);
  assert.deepEqual(log.posts[0].body.closes.map((c) => c.symbol), ["FPH"]);
});

test("when NOTHING is closable it says so and sends nothing", async () => {
  const { ctx, log } = load({ botOpen: [botRow({ last_mark: 0 })] });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 0);
  assert.equal(log.confirms.length, 0, "never ask about a close it cannot make");
  assert.match(log.alerts[0], /^No open trade has a usable last price \([A-Z]+\), so nothing was sent\./);
});

test("an empty book says nothing is open, and sends nothing", async () => {
  const { ctx, log } = load({ botOpen: [] });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 0);
  assert.equal(log.alerts[0], "Nothing is open.");
});

test("over the batch ceiling it REFUSES rather than truncating", async () => {
  // Silently sending the first 60 of 61 is the 2026-08-07 failure: closes that
  // nobody was told went missing. Refusing is loud and loses nothing.
  const many = Array.from({ length: 61 }, (_, i) => botRow({ symbol: "S" + i }));
  const { ctx, log } = load({ botOpen: many });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 0, "nothing may be sent");
  assert.equal(log.confirms.length, 0);
  assert.match(log.alerts[0], /^61 trades is more than the 60 that can be closed at once\./);
  assert.match(log.alerts[0], /Nothing was sent/);
});

test("exactly the ceiling is allowed — a full 60-slot book closes in one run (owner, 2026-09-27)", async () => {
  const many = Array.from({ length: 60 }, (_, i) => botRow({ symbol: "S" + i }));
  const { ctx, log } = load({ botOpen: many });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 1);
  assert.equal(log.posts[0].body.closes.length, 60);
});

test("a rejected dispatch is reported as NOT queued and never claimed as closed", async () => {
  const { ctx, log } = load({
    botOpen: [botRow()],
    fetchImpl: () => Promise.resolve({ ok: false, json: () => Promise.resolve({ message: "token dead" }) }),
  });
  await ctx.closeAllBot();
  assert.match(log.alerts[0], /NOT queued/);
  assert.match(log.alerts[0], /token dead/);
});

test("a network failure is reported, not swallowed", async () => {
  const { ctx, log } = load({ botOpen: [botRow()], fetchImpl: () => Promise.reject(new Error("offline")) });
  await ctx.closeAllBot();
  assert.match(log.alerts[0], /NOT queued/);
});

test("success says QUEUED, not closed — a 202 is a dispatch, not a landed close", async () => {
  const { ctx, log } = load({ botOpen: [botRow()] });
  await ctx.closeAllBot();
  assert.match(log.alerts[0], /queued/i);
  assert.ok(!/\bclosed\b/.test(log.alerts[0]), log.alerts[0]);
});

// ═══════════════════════════ the password (owner, 2026-12-25) ═════════════════
suite("the password — typed every time, checked by the server, never kept");

test("an empty box sends NOTHING, asks nothing else, and says which box", async () => {
  for (const typed of ["", "   "]) {
    const { ctx, log } = load({ botOpen: [botRow()], typed });
    await ctx.closeAllBot();
    assert.deepEqual([log.posts.length, log.confirms.length, log.focused], [0, 0, 1], JSON.stringify(typed));
    assert.deepEqual(log.alerts, ["Type the password first, in the box beside the button. Nothing was sent."]);
    assert.equal(ctx.busy(), false);
  }
});

test("a page with no box yet (its script landed first) sends nothing either, and does not break", async () => {
  const { ctx, log } = load({ botOpen: [botRow()], typed: null });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 0);
  assert.deepEqual(log.alerts, ["Reload this page first: the box for the password is missing from it. Nothing was sent."]);
});

test("what was typed goes with the one POST, blanks off, and into no message on the page", async () => {
  const { ctx, log } = load({ botOpen: [botRow()], typed: " open sesame " });
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 1);
  assert.deepEqual(Object.keys(log.posts[0].body).sort(), ["closes", "journal_type", "password"]);
  assert.equal(log.posts[0].body.password, "open sesame");
  assert.ok(!/sesame/.test(log.alerts.concat(log.confirms).join("\n")));
});

test("typed for EVERY press: the box is empty after it, whatever came of it", async () => {
  const says = (status, body) => () => Promise.resolve({ ok: status === 202, status, json: () => Promise.resolve(body) });
  const ways = { gone: {}, "may have gone": { fetchImpl: () => Promise.reject(Object.assign(new Error("t"), { name: "TimeoutError" })) },
    "told to wait": { fetchImpl: says(429, { ok: false, message: "Give it a minute." }) }, "no words of ours": { fetchImpl: says(502, null) },
    "no network": { fetchImpl: () => Promise.reject(new TypeError("Failed to fetch")) }, "said no to the question": { confirmAnswer: false } };
  for (const [what, opts] of Object.entries(ways)) {
    const { ctx, box } = load({ botOpen: [botRow()], ...opts });
    await ctx.closeAllBot();
    assert.equal(box.value, "", what);
  }
});

test("a wrong word: the server's sentence, an empty box to try again in, and the button free", async () => {
  const { ctx, log, box, timers } = load({ botOpen: [botRow()], fetchImpl: () => Promise.resolve({ ok: false, status: 403,
    json: () => Promise.resolve({ ok: false, wrong_password: true, message: "That is not the password, so nothing was closed." }) }) });
  await ctx.closeAllBot();
  assert.deepEqual(log.alerts, ["The close was NOT queued.\n\nThat is not the password, so nothing was closed."]);
  assert.deepEqual([box.value, log.focused, ctx.busy(), timers.length], ["", 1, false, 0]);
});

test("Enter in the box is no way to close: twice, or held down, it answered the question before it could be read", () => {
  // Seen in a test run on 25 Dec 2026: the question opened with OK already lit,
  // and the second Enter sent all 55 trades 89 ms later. The browser test presses
  // the key for real.
  const wire = between("function wire() {", "\n  async function init()");
  assert.ok(!/bot-close-pass/.test(wire), "the password box is wired to a key again");
  assert.equal((SRC.match(/closeAllBot\(\)/g) || []).length, 2, "one definition, one caller: the button");
});

test("the page never keeps it: no storage, no address, no other request, in the whole CLOSE ALL block", () => {
  const code = BLOCK.split("\n").filter((l) => !/^\s*\/\//.test(l)).join("\n");
  assert.ok(!/localStorage|sessionStorage|indexedDB|document\.cookie|location|console\./.test(code));
  assert.equal((code.match(/(?<!-)\bpass\b/g) || []).length, 3, "read once, tested once, sent once");
});

// ═══════════════════════════ the landing lock (audit R13) ═════════════════════
suite("the lock holds until the book reflects the closes (audit R13, 2026-12-02)");

test("an accepted dispatch keeps the button LOCKED while the book still lists the rows", async () => {
  const { ctx, log, timers } = load({ botOpen: [botRow()] });
  await ctx.closeAllBot();
  assert.equal(ctx.busy(), "landing", "the lock lifted on the 202, before the run landed");
  assert.equal(timers.length, 1, "no landing watch was scheduled");
  // A second click while landing sends nothing.
  await ctx.closeAllBot();
  assert.equal(log.posts.length, 1, "a second Close-all raced the first");
});

test("it unlocks once the refreshed book no longer lists any row it sent", async () => {
  let landed = false;
  const { ctx, flushTimer, log } = load({
    botOpen: [botRow({ symbol: "FPH" }), botRow({ symbol: "MDB", market: "nasdaq" })],
    loadBotImpl: (st) => { if (landed) st.bot.open = []; return Promise.resolve(); },
  });
  await ctx.closeAllBot();
  await flushTimer();
  assert.equal(ctx.busy(), "landing", "unlocked while the rows were still open");
  landed = true;
  await flushTimer();
  assert.equal(ctx.busy(), false, "still locked after the book dropped every row");
  assert.ok(log.loads >= 2, "each poll must re-read the book fresh");
  assert.equal(log.strip, log.loads, "the quiet trades' strip is left listing trades that have closed");
});

test("a row closed under the same symbol on ANOTHER market does not count as still open", async () => {
  const { ctx, flushTimer } = load({
    botOpen: [botRow({ symbol: "FPH", market: "asx" })],
    loadBotImpl: (st) => { st.bot.open = [botRow({ symbol: "FPH", market: "nasdaq" })]; return Promise.resolve(); },
  });
  await ctx.closeAllBot();
  await flushTimer();
  assert.equal(ctx.busy(), false);
});

test("it unlocks after the window even if the run never lands, and a failed poll keeps watching", async () => {
  let n = 0;
  const { ctx, flushTimer } = load({
    botOpen: [botRow()],
    loadBotImpl: () => (++n % 2 ? Promise.reject(new Error("offline")) : Promise.resolve()),
  });
  await ctx.closeAllBot();
  for (let i = 1; i < ctx.POLL_TRIES; i++) {
    await flushTimer();
    assert.equal(ctx.busy(), "landing", "released early at poll " + i);
  }
  await flushTimer();
  assert.equal(ctx.busy(), false, "never released after the window");
});

test("a refused dispatch unlocks AT ONCE so the fix can be retried", async () => {
  const { ctx, timers } = load({
    botOpen: [botRow()],
    fetchImpl: () => Promise.resolve({ ok: false, json: () => Promise.resolve({ message: "cooldown" }) }),
  });
  await ctx.closeAllBot();
  assert.equal(ctx.busy(), false);
  assert.equal(timers.length, 0, "a refused close must not start a landing watch");
});

test("a timed-out POST MAY have landed: it says so and stays locked, never 'NOT queued'", async () => {
  const { ctx, log } = load({
    botOpen: [botRow()],
    fetchImpl: () => { const e = new Error("t"); e.name = "TimeoutError"; return Promise.reject(e); },
  });
  await ctx.closeAllBot();
  assert.match(log.alerts[0], /MAY have been queued/);
  assert.ok(!/NOT queued/.test(log.alerts[0]), log.alerts[0]);
  assert.equal(ctx.busy(), "landing");
});

test("the POST carries a timeout signal", async () => {
  let seen = null;
  const { ctx } = load({ botOpen: [botRow()], fetchImpl: (url, opts) => {
    seen = opts;
    return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
  } });
  await ctx.closeAllBot();
  assert.ok(seen && seen.signal, "the /api/close POST has no abort signal");
});

test("paintOpen says Landing while the run is in flight", () => {
  const paint = between("function paintOpen(side) {", "\n  function openRows(");
  assert.match(paint, /closeAllBusy === "landing"/);
  assert.match(paint, /Landing…/);
});

// ═══════════════════════════ wiring ══════════════════════════════════════════
suite("wiring — the shipped page can actually reach these");

test("the host exists in journal.html, and the removed one does not", () => {
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  assert.ok(html.includes('id="bot-close-all"'), "bot host missing");
  assert.ok(!html.includes('id="me-close-all"'),
    "the manual close-all host came back — the Me side was removed 2026-09-21");
});

test("the button sits in a folded 'Emergency close' section, not the section title (REFINE200 #89)", () => {
  // Owner, 2026-10-14: "I'm no longer going to close anything by hand." The
  // write path stays for a genuine emergency; the control moves one deliberate
  // tap away, under the open table, shut by default.
  const html = fs.readFileSync(path.resolve(__dirname, "../public/journal.html"), "utf8");
  const title = html.slice(html.indexOf('<div class="jr-section-title">Open positions'),
                           html.indexOf("</div>", html.indexOf('<div class="jr-section-title">Open positions')));
  assert.ok(!/bot-close-all/.test(title), "close-all is back on the Open positions header line");
  const m = /<details class="jr-emergency" id="bot-emergency" hidden>\s*<summary>Emergency close<\/summary>([\s\S]*?)<\/details>/.exec(html);
  assert.ok(m, "the Emergency close fold is missing, open by default, or no longer says what it is");
  assert.ok(/id="bot-close-all"/.test(m[1]), "the close-all host is not inside the fold");
  // The password box beside it: labelled, masked, and NOT in the host, which is
  // painted again every 3 minutes and would lose what he was typing.
  assert.match(m[1], /<label class="close-pass">Password <input type="password" id="bot-close-pass" autocomplete="off"><\/label>\s*<span id="bot-close-all"><\/span>/);
  assert.ok(!/<details[^>]*id="bot-emergency"[^>]*\bopen\b/.test(html), "the fold must ship shut");
});

test("paintOpen hides the fold when there is nothing to close", () => {
  const paint = between("function paintOpen(side) {", "\n  function openRows(");
  assert.match(paint, /const fold = \$\("#" \+ side \+ "-emergency"\)/);
  assert.match(paint, /fold\.hidden = !state\[side\]\.open\.length/);
});

test("the delegated click handler routes the one surviving button", () => {
  assert.match(SRC, /data-closeall/, "no delegated hook for the button");
  assert.match(SRC, /closeAllBot\(\)/);
  assert.ok(!/closeAllMine/.test(SRC),
    "closeAllMine came back — it wrote the manual store, which no longer exists");
});

test("paintOpen renders the control, so it survives every re-paint", () => {
  // The open table is re-rendered on a 3-minute timer; a button injected once
  // outside paintOpen would vanish on the next refresh.
  const paint = between("function paintOpen(side) {", "\n  function openRows(");
  assert.match(paint, /close-all/);
  assert.match(paint, /closeAllControl/);
});

test("the in-flight button is disabled, so a second click cannot race the first", () => {
  const paint = between("function paintOpen(side) {", "\n  function openRows(");
  assert.match(paint, /closeAllBusy/);
  assert.match(paint, /disabled/);
});

test("the CSS class the buttons use is actually styled", () => {
  const css = fs.readFileSync(path.resolve(__dirname, "../public/css/journal.css"), "utf8");
  assert.match(css, /\.jr-close-all\s*\{/);
  assert.match(css, /\.jr-close-all\[disabled\]/);
});

runQueue().then(() => {
  console.log(`\nclose_all.test.js: ${passed}/${passed + failed} passed`);
  if (failed) process.exit(1);
});
