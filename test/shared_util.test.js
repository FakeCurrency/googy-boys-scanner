/* public/js/util.js: the ONE null-last comparator and the ONE fetch deadline
 * (2026-12-02). Seven comparators and eleven timed fetches were copied across
 * the page scripts, with three behaviours; chart.js's dropped the deadline
 * whenever its caller passed a signal. This suite runs the shipped file and
 * pins that no page grows a private copy back, and that every page loads
 * util.js before the first script that uses it.
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const { loadUtil, UTIL_SRC } = require("./_vivek_util.js");

const PUB = path.join(__dirname, "..", "public");
const JS_DIR = path.join(PUB, "js");
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

test("cmpNullLast: missing values last in BOTH directions; numbers numeric; text natural", () => {
  const { cmpNullLast } = loadUtil();
  const vals = [3, null, 10, NaN, "", undefined, 1];
  const asc = vals.slice().sort((a, b) => cmpNullLast(a, b, 1));
  const desc = vals.slice().sort((a, b) => cmpNullLast(a, b, -1));
  assert.deepEqual(asc.slice(0, 3), [1, 3, 10]);
  assert.deepEqual(desc.slice(0, 3), [10, 3, 1]);
  for (const tail of [asc.slice(3), desc.slice(3)]) {
    assert.ok(tail.every((v) => v == null || v === "" || Number.isNaN(v)));
  }
  assert.deepEqual(["b10", "B9", "a"].sort((a, b) => cmpNullLast(a, b, 1)), ["a", "B9", "b10"]);
  assert.equal(cmpNullLast(0, null, 1), -1, "0 is a value, not a missing one");
});

test("timedInit: a deadline alone when the caller passes no signal; opts are copied, not mutated", async () => {
  const U = loadUtil();
  const opts = { cache: "no-cache" };
  const o = U.timedInit(opts, 20);
  assert.ok(o !== opts && !("signal" in opts), "the caller's object is untouched");
  assert.equal(o.cache, "no-cache");
  assert.ok(o.signal instanceof AbortSignal && !o.signal.aborted);
  const hold = setTimeout(() => {}, 500);   // AbortSignal.timeout's timer is unref'd
  await sleep(60); clearTimeout(hold);
  assert.ok(o.signal.aborted, "the deadline fired");
  assert.ok(U.timedInit(undefined).signal instanceof AbortSignal, "no opts, default deadline");
});

// The bug this file fixed: a caller's signal used to REPLACE the deadline.
for (const [label, AS] of [
  ["AbortSignal.any", undefined],
  ["no AbortSignal.any (controller fallback)", { timeout: (ms) => AbortSignal.timeout(ms) }],
  ["no AbortSignal.timeout at all (older Safari)", {}],
]) {
  test(`a caller's signal AND the deadline both abort the request: ${label}`, async () => {
    const U = AS ? loadUtil({ AbortSignal: AS }) : loadUtil();
    const own = new AbortController();
    const a = U.timedInit({ signal: own.signal }, 5000).signal;
    assert.ok(a && a !== own.signal, "the composed signal is a new one");
    assert.equal(a.aborted, false);
    own.abort();
    assert.equal(a.aborted, true, "the caller's abort cancels the request");
    const quiet = new AbortController();
    const b = U.timedInit({ signal: quiet.signal }, 20).signal;
    const hold = setTimeout(() => {}, 500);
    await sleep(70); clearTimeout(hold);
    assert.equal(b.aborted, true, "the deadline still fires beside a caller's signal");
    assert.equal(quiet.signal.aborted, false, "and never aborts the caller's own controller");
    const dead = new AbortController(); dead.abort();
    assert.equal(U.timedInit({ signal: dead.signal }, 5000).signal.aborted, true, "an already-aborted caller signal");
  });
}

test("no AbortController either: the caller's signal passes through, nothing throws", () => {
  const U = loadUtil({ AbortSignal: undefined, AbortController: undefined });
  const s = {};
  assert.equal(U.timedInit({ signal: s }, 20).signal, s);
  assert.ok(!("signal" in U.timedInit({}, 20)));
});

test("withTimeout rejects a promise it does not own with a `timeout` error; a settled one passes", async () => {
  const U = loadUtil();
  assert.equal(await U.withTimeout(Promise.resolve(7), 50), 7);
  await assert.rejects(U.withTimeout(new Promise(() => {}), 20), (e) => e.timeout === true);
});

const PAGES = fs.readdirSync(JS_DIR).filter((f) => f.endsWith(".js") && f !== "util.js");
// Owner, 25 Dec 2026: "What is Hc4 ... I need this to be more easier to understand".
// A set of the bot's rules goes by the day it started; its filing code stays in the files.
test("rulesDay, rulesName, rulesFrom and rulesWhat: rules by their first day, a code nobody has dated by itself", () => {
  const { rulesDay, rulesName, rulesFrom, rulesWhat } = loadUtil();
  const tags = ["w3-1", "hc4-1", "hc4-2", "hc4-3", "hc4-4"];
  assert.deepEqual(tags.map(rulesFrom), ["2026-08-02", "2026-09-21", "2026-11-02", "2026-12-22", "2026-12-24"]);
  assert.deepEqual(tags.map(rulesDay), ["2 Aug", "21 Sep", "2 Nov", "22 Dec", "24 Dec"]);
  assert.equal(rulesName("hc4-4"), "the 24 Dec rules");
  assert.equal(rulesName(" hc4-4 "), "the 24 Dec rules", "the rules file's own spacing is not a new code");
  for (const t of tags) assert.ok(/^[A-Z].*\.$/.test(rulesWhat(t)), `${t}: ${rulesWhat(t)}`);
  // the next rules' code can only reach a tab opened before their pages were
  // published: never another set's day
  for (const tag of ["hc4-5", "HC4-4", "hc4", "constructor", "0", 0]) {
    assert.deepEqual([rulesFrom(tag), rulesDay(tag), rulesName(tag), rulesWhat(tag)], [null, String(tag), `the ${tag} rules`, ""], String(tag));
  }
  assert.deepEqual([rulesFrom(null), rulesFrom(undefined), rulesFrom("")], [null, null, null]);
});

test("ONE copy: no page script defines its own comparator or its own deadline", () => {
  assert.equal((UTIL_SRC.match(/function cmpNullLast\(/g) || []).length, 1);
  for (const f of PAGES) {
    const src = fs.readFileSync(path.join(JS_DIR, f), "utf8");
    assert.ok(!/function cmpNullLast\(|const isMissingSortVal/.test(src), `${f}: a private cmpNullLast is back`);
    // status.js is the READ-ONLY lamp: it stays self-contained on purpose (it
    // is pinned to load with nothing but its own file), so it keeps timedInit.
    if (f === "status.js") continue;
    assert.ok(!/AbortSignal\.timeout\(/.test(src), `${f}: builds its own deadline (use VivekUtil.timedInit)`);
    assert.ok(!/AbortSignal\.any\(/.test(src), `${f}: composes signals itself (use VivekUtil.timedInit)`);
  }
});

test("every page loads util.js, versioned, BEFORE the first script that uses VivekUtil", () => {
  const users = PAGES.filter((f) => /\bVivekUtil\b/.test(fs.readFileSync(path.join(JS_DIR, f), "utf8")));
  assert.ok(users.length >= 12, `only ${users.length} scripts use VivekUtil`);
  let checked = 0;
  for (const page of fs.readdirSync(PUB).filter((f) => f.endsWith(".html"))) {
    const html = fs.readFileSync(path.join(PUB, page), "utf8");
    const tags = [...html.matchAll(/<script[^>]*\bsrc="js\/([\w.-]+\.js)(\?v=\d+)?"([^>]*)>/g)]
      .map((m) => ({ file: m[1], v: m[2], defer: /\bdefer\b/.test(m[3]) }));
    const first = tags.findIndex((t) => users.includes(t.file));
    if (first < 0) continue;
    checked++;
    const at = tags.findIndex((t) => t.file === "util.js");
    assert.ok(at >= 0, `${page}: uses VivekUtil but never loads util.js`);
    assert.ok(tags[at].v, `${page}: util.js has no ?v=`);
    assert.ok(!tags[at].defer, `${page}: util.js must not be deferred (a blocking script below would run first)`);
    // Blocking scripts run in document order, before every deferred one.
    const blockingUsers = tags.map((t, i) => ({ t, i })).filter(({ t }) => users.includes(t.file) && !t.defer);
    for (const { t, i } of blockingUsers) assert.ok(at < i, `${page}: ${t.file} runs before util.js`);
  }
  assert.ok(checked >= 12, `only ${checked} pages checked`);
});

(async () => {
  let failed = 0;
  for (const [name, fn] of tests) {
    try { await fn(); console.log(`  ok  ${name}`); }
    catch (e) { failed++; console.log(`  FAIL  ${name}\n        ${e.message}`); }
  }
  console.log(`\nshared_util.test.js: ${tests.length - failed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
