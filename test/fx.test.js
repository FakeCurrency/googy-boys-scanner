#!/usr/bin/env node
/* Tests for public/js/fx.js -- the site's ONE AUD/USD reader (audit S5, owner
 * ruling 2026-12-02) -- and the journal's caption that reads it.
 *
 * What is pinned:
 *   1. The rate: published fx.json, else this browser's last good rate, else
 *      the config fallback; the NEWER of published / last-good wins; a rate
 *      outside the config sanity band is never used; an old rate is still used
 *      and flagged stale.
 *   2. The caption names the rate AND its date (Melbourne calendar), or says
 *      "stale" / "fallback" -- never a bare number.
 *   3. Nothing blocks: current() answers synchronously, load() never rejects
 *      (a failed fetch, a throwing storage), and only a PUBLISHED rate is
 *      remembered as last-good.
 *   4. A$ amounts are converted only on a US$ row; the row's currency label.
 *   5. journal.js captions its combined US$ figures with the same text.
 *
 * Runs the SHIPPED file in a fresh realm per case (house pattern: no re-typed
 * mirror). The config numbers are pinned by tests/test_js_config_mirrors.py.
 * Run with: node test/fx.test.js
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
const queue = [];
function test(name, fn) { queue.push([name, fn]); }

const FXSRC = fs.readFileSync(path.join(__dirname, "..", "public", "js", "fx.js"), "utf8");
const JOURNAL = fs.readFileSync(path.join(__dirname, "..", "public", "js", "journal.js"), "utf8");

/* A fresh VivekFx: `ls` is a plain object store (or "throw" for blocked
 * storage), `fetchImpl` answers data/fx.json. */
function mk({ ls = {}, fetchImpl = async () => ({ ok: false }) } = {}) {
  const store = ls === "throw"
    ? { getItem() { throw new Error("SecurityError"); }, setItem() { throw new Error("SecurityError"); } }
    : { getItem: (k) => (Object.prototype.hasOwnProperty.call(ls, k) ? ls[k] : null), setItem: (k, v) => { ls[k] = String(v); } };
  const win = {};
  const calls = [];
  const f = async (u, o) => { calls.push([u, o]); return fetchImpl(u, o); };
  new Function("window", "localStorage", "fetch", FXSRC)(win, store, f);
  return { FX: win.VivekFx, ls, calls };
}
const ok = (body) => async () => ({ ok: true, json: async () => body });

const NOW = Date.parse("2026-12-02T20:00:00Z");
const PUB = { audusd: 0.6637, generated_at: "2026-12-02T16:25:30Z" };

// ── 1. the pick ─────────────────────────────────────────────────────────────
test("a sane published rate is used, dated, not stale", () => {
  const { FX } = mk();
  const p = FX.fxPick(PUB, null, NOW);
  assert.deepEqual(p, { rate: 0.6637, asOf: PUB.generated_at, source: "published", stale: false });
});

test("no published rate: the last good one; neither: the config fallback", () => {
  const { FX } = mk();
  const lg = FX.fxPick(null, { rate: 0.65, asOf: "2026-12-01T10:00:00Z" }, NOW);
  assert.equal(lg.source, "last-good");
  assert.equal(lg.rate, 0.65);
  assert.equal(lg.stale, false);
  const fb = FX.fxPick(null, null, NOW);
  assert.deepEqual(fb, { rate: FX.FX_AUDUSD_FALLBACK, asOf: null, source: "fallback", stale: false });
});

test("the NEWER of published and last-good wins (a stale file never beats a newer rate held here)", () => {
  const { FX } = mk();
  const p = FX.fxPick({ audusd: 0.7, generated_at: "2026-11-01T00:00:00Z" },
    { rate: 0.66, asOf: "2026-12-02T00:00:00Z" }, NOW);
  assert.equal(p.source, "last-good");
  assert.equal(p.rate, 0.66);
  const q = FX.fxPick(PUB, { rate: 0.6, asOf: "2026-11-30T00:00:00Z" }, NOW);
  assert.equal(q.source, "published");
});

test("a rate outside the sanity band (or junk) is never used", () => {
  const { FX } = mk();
  for (const bad of [6969, 0.3, 1.2, 0.4, 0, -1, NaN, "x", null, undefined]) {
    assert.equal(FX.fxPick({ audusd: bad, generated_at: PUB.generated_at }, null, NOW).source, "fallback", String(bad));
  }
  assert.equal(FX.fxPick({ audusd: "0.65", generated_at: PUB.generated_at }, null, NOW).rate, 0.65,
    "a numeric string is still the number");
});

test("an old rate is STILL used (last-known-good) and flagged stale past FX_AUDUSD_STALE_DAYS", () => {
  const { FX } = mk();
  const days = FX.FX_AUDUSD_STALE_DAYS;
  const edge = new Date(NOW - days * 864e5).toISOString();
  assert.equal(FX.fxPick({ audusd: 0.66, generated_at: edge }, null, NOW).stale, false, "exactly at the line is not stale");
  const old = FX.fxPick({ audusd: 0.66, generated_at: new Date(NOW - days * 864e5 - 6e4).toISOString() }, null, NOW);
  assert.equal(old.stale, true);
  assert.equal(old.rate, 0.66, "stale is a caption, never a refusal");
  assert.equal(FX.fxPick({ audusd: 0.66 }, null, NOW).stale, true, "an undated rate cannot vouch for itself");
});

// ── 2. the caption ──────────────────────────────────────────────────────────
test("the caption names the rate and its Melbourne date; stale and fallback say so", () => {
  const { FX } = mk();
  assert.equal(FX.fxCaption(FX.fxPick(PUB, null, NOW)), "AUDUSD 0.6637 (3 Dec)",
    "16:25 UTC on 2 Dec is 3 Dec in Melbourne");
  assert.equal(FX.fxCaption(FX.fxPick({ audusd: 0.7, generated_at: "2026-11-20T00:00:00Z" }, null, NOW)),
    "AUDUSD 0.7000 (20 Nov, stale)");
  assert.equal(FX.fxCaption(FX.fxPick(null, null, NOW)), "AUDUSD 0.6600 (fallback, no published rate)");
  assert.equal(FX.fxCaption(FX.fxPick({ audusd: 0.66 }, null, NOW)), "AUDUSD 0.6600 (date unknown, stale)");
});

// ── 3. never blocks ─────────────────────────────────────────────────────────
test("current() answers synchronously before any load: last-good if held, else the fallback", () => {
  assert.equal(mk().FX.current().source, "fallback");
  const held = mk({ ls: { "gbs:fx-last": JSON.stringify({ rate: 0.65, asOf: new Date().toISOString() }) } });
  assert.equal(held.FX.current().rate, 0.65);
  assert.equal(mk({ ls: "throw" }).FX.current().source, "fallback", "blocked storage is not an error");
  assert.equal(mk({ ls: { "gbs:fx-last": "{not json" } }).FX.current().source, "fallback");
});

test("load() fetches data/fx.json once, remembers a PUBLISHED rate, and current() follows it", async () => {
  const h = mk({ fetchImpl: ok({ audusd: 0.6637, generated_at: new Date().toISOString() }) });
  const a = h.FX.load();
  const b = h.FX.load();
  assert.equal(a, b, "one fetch per page");
  const fx = await a;
  assert.equal(fx.source, "published");
  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0][0], "data/fx.json");
  assert.equal(h.FX.current().rate, 0.6637);
  assert.equal(JSON.parse(h.ls["gbs:fx-last"]).rate, 0.6637);
});

test("load() never rejects: a network error, a 404, junk JSON or blocked storage all resolve", async () => {
  for (const fetchImpl of [async () => { throw new TypeError("offline"); }, async () => ({ ok: false, status: 404 }),
    async () => ({ ok: true, json: async () => { throw new SyntaxError("bad"); } })]) {
    const h = mk({ fetchImpl });
    const fx = await h.FX.load();
    assert.equal(fx.source, "fallback");
    assert.equal(h.ls["gbs:fx-last"], undefined, "a fallback is never remembered as last-good");
  }
  const blocked = mk({ ls: "throw", fetchImpl: ok(PUB) });
  assert.equal((await blocked.FX.load()).rate, 0.6637);
});

test("a held last-good rate survives a failed fetch", async () => {
  const asOf = new Date().toISOString();
  const h = mk({ ls: { "gbs:fx-last": JSON.stringify({ rate: 0.651, asOf }) },
    fetchImpl: async () => { throw new TypeError("offline"); } });
  const fx = await h.FX.load();
  assert.deepEqual([fx.source, fx.rate, fx.stale], ["last-good", 0.651, false]);
});

// ── 4. conversion and labels ────────────────────────────────────────────────
test("an A$ amount converts on a US$ row only; the row's currency label", () => {
  const { FX } = mk();
  const fx = FX.fxPick(PUB, null, NOW);
  assert.deepEqual(FX.audIn(10000, true, fx), { amount: 10000, converted: false });
  const us = FX.audIn(10000, false, fx);
  assert.equal(us.converted, true);
  assert.ok(Math.abs(us.amount - 6637) < 1e-9, String(us.amount));
  assert.equal(FX.curLabel("A$"), "A$");
  assert.equal(FX.curLabel("$"), "US$");
  assert.equal(FX.curLabel(""), "US$");
});

// ── 5. the journal reads it ─────────────────────────────────────────────────
test("journal.js captions its combined US$ figures with VivekFx's caption (rate + date)", () => {
  const sliceFn = (name) => {
    const at = JOURNAL.indexOf(`  function ${name}(`);
    assert.ok(at >= 0, name);
    for (let i = JOURNAL.indexOf("}", at); i > 0; i = JOURNAL.indexOf("}", i + 1)) {
      const c = JOURNAL.slice(at, i + 1);
      try { new Function(`return (${c.trim()});`); return c; } catch (_) { /* keep walking */ }
    }
    throw new Error("could not slice " + name);
  };
  const { FX } = mk();
  const run = (info, win) => new Function("window", "FX_INFO", "FX_AUDUSD",
    sliceFn("fxNoteText") + "return fxNoteText();")(win, info, 0.66);
  assert.equal(run(FX.fxPick(PUB, null, NOW), { VivekFx: FX }),
    " Dollar results are in US dollars; ASX ones are converted from Australian dollars at AUDUSD 0.6637 (3 Dec).");
  assert.equal(run(null, {}), " Dollar results are in US dollars; ASX ones are converted from Australian dollars at AUD/USD 0.6600.",
    "without fx.js the old caption stands");
  assert.match(JOURNAL, /if \(fxn\) fxn\.textContent = fxNoteText\(\);/);
  // The pages that convert load fx.js BEFORE the script that reads it.
  for (const [page, reader] of [["index.html", "app.js"], ["chart.html", "chart.js"], ["journal.html", "journal.js"],
                                ["journal.html", "stalled.js"]]) {
    const html = fs.readFileSync(path.join(__dirname, "..", "public", page), "utf8");
    const a = html.indexOf('src="js/fx.js?v='), b = html.indexOf(`src="js/${reader}?v=`);
    assert.ok(a > 0 && b > a, `${page} must load fx.js before ${reader}`);
  }
});

// ── 6. no second AUD/USD reader ─────────────────────────────────────────────
test("fx.js is the ONE reader: no other public/js file fetches data/fx.json itself", () => {
  // (stalled.js did, with no sanity band, no last-good and no dated caption.)
  const dir = path.join(__dirname, "..", "public", "js");
  const code = (src) => src.split("\n").filter((l) => { const t = l.trim(); return t && !t.startsWith("//") && !t.startsWith("*") && !t.startsWith("/*"); }).join("\n");
  for (const f of fs.readdirSync(dir).filter((n) => n.endsWith(".js") && n !== "fx.js")) {
    const src = code(fs.readFileSync(path.join(dir, f), "utf8"));
    assert.ok(!/["'`]data\/fx\.json/.test(src), `${f} reads data/fx.json directly -- go through window.VivekFx`);
  }
  assert.match(fs.readFileSync(path.join(dir, "stalled.js"), "utf8"), /window\.VivekFx\.fxCaption\(f\)/);
});

(async () => {
  console.log("fx.test.js");
  for (const [name, fn] of queue) {
    try { await fn(); passed++; console.log(`  ✓  ${name}`); }
    catch (e) { failed++; console.error(`  ✗  ${name}\n     ${e && e.message}`); }
  }
  console.log(`\nfx.test.js: ${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
