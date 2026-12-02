/* Unit tests for the self-heal endpoint (functions/api/heartbeat.js).
 *
 * WHY THIS FILE EXISTS (2026-08-20): heartbeat.js accepted a `market` param
 * and even threaded it into the GitHub dispatch payload, but the STALENESS
 * CHECK that decides whether to heal always read the COMBINED bot book
 * (BOOK's updated_at) regardless of `market`. crypto_bot.yml re-stamps that
 * combined book hourly, 24/7, so a market=asx probe could never see an
 * ASX-only gap — the exact bug class health.js was fixed for on 2026-07-28
 * (see health.test.js), just not yet ported to this sibling endpoint. The
 * fix makes a scoped probe read /data/<market>_prices.json's generated_at
 * instead; market=all (or omitted, or invalid) keeps reading the combined
 * book exactly as before. These tests pin both halves.
 *
 * Runs under plain node with no dependencies. heartbeat.js is an ES module
 * and this suite is CommonJS (the repo has no package.json "type"), so the
 * source is read and its two `export`s stripped before evaluation — the REAL
 * handler body is exercised, not a reimplementation of it.
 *
 * Unlike health.js, this handler also reaches for AbortController/setTimeout
 * and a bare global `fetch` (to dispatch a workflow) and reads a KV binding
 * (for the cooldown/daily-cap), so the sandbox and fake `env` are larger than
 * health.test.js's, and — because the fetch mock is swapped per test via a
 * single shared variable — the cases below run SEQUENTIALLY, not as a
 * Promise.all fan-out: two tests racing each other's fetch mock would be a
 * self-inflicted flake, not a real bug.
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

// ---- load the real handler --------------------------------------------------
const SRC = path.join(__dirname, "..", "functions", "api", "heartbeat.js");
// The REAL shared helpers it imports (the dispatch transport, the access log,
// the secret trim) are prepended with exports stripped rather than stubbed —
// see api_guards.test.js for why.
// (_dispatch.js imports _token_expiry.js since NEXT100 #12, so that helper is
// prepended first and every helper's own import line comes off too.)
const helper = (f) => fs
  .readFileSync(path.join(__dirname, "..", "functions", "api", f), "utf8")
  .replace(/^import\s*\{[^}]*\}\s*from\s*"\.\/_[a-z_]+\.js";\s*$/gm, "")
  .replace(/export\s+async\s+function/g, "async function")
  .replace(/export\s+function/g, "function")
  .replace(/export\s+const/g, "const");
const HELPERS = ["_secrets.js", "_limits.js", "_access_log.js", "_token_expiry.js", "_dispatch.js"].map(helper).join("\n");
const source = HELPERS + "\n" + fs.readFileSync(SRC, "utf8")
  .replace(/^import\s*\{[^}]*\}\s*from\s*"\.\/_[a-z_]+\.js";\s*$/gm, "")
  .replace(/export\s+async\s+function\s+onRequestGet/, "async function onRequestGet")
  .replace(/export\s+const\s+onRequestHead/, "globalThis.onRequestHead");

let currentFetch = async () => new Response("fetch mock not set for this test", { status: 500 });
const sandbox = {
  Response, Request, URL, Date, Number, Math, Array, JSON, String, Set, Object,
  AbortController, setTimeout, clearTimeout, parseFloat, parseInt,
  fetch: (...args) => currentFetch(...args),
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source + "\n;globalThis.__handler = onRequestGet;", sandbox);
const onRequestGet = sandbox.__handler;

// ---- fakes --------------------------------------------------------------
function fakeKV(store = {}) {
  return {
    get: async (k) => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null),
    put: async (k, v) => { store[k] = v; },
    delete: async (k) => { delete store[k]; },
  };
}

// assets: { "/data/x.json": <object | number(status)> }
function ctx(url, { assets = {}, token = "tok", kv } = {}) {
  return {
    request: new Request(url),
    env: {
      ASSETS: {
        fetch: async (req) => {
          const p = new URL(req.url).pathname;
          const hit = assets[p];
          if (hit === undefined) return new Response("not found", { status: 404 });
          if (typeof hit === "number") return new Response("err", { status: hit });
          return new Response(JSON.stringify(hit), { status: 200 });
        },
      },
      GH_DISPATCH_TOKEN: token,
      JOURNAL_KV: kv,
    },
  };
}

const BASE = "https://example.test/api/heartbeat";
const minsAgo = (m) => new Date(Date.now() - m * 6e4).toISOString();
const call = async (qs, opts) => {
  const res = await onRequestGet(ctx(BASE + qs, opts));
  return { status: res.status, body: await res.json() };
};

// The scenario that actually bit: crypto keeps the combined book fresh while
// ASX has not scanned in hours (stale_min=90 in every case below). market=all
// cannot see it; market=asx must.
const MIXED = {
  "/data/vivek_bot_book.json": { updated_at: minsAgo(2) },
  "/data/asx_prices.json": { generated_at: minsAgo(200) },
  "/data/crypto_prices.json": { generated_at: minsAgo(2) },
};

const cases = [
  ["market=all reads the combined book, unchanged", async () => {
    const { status, body } = await call("?market=all&stale_min=90", { assets: MIXED });
    assert.equal(status, 200);
    assert.equal(body.action, "none");
    assert.equal(body.updated_at, MIXED["/data/vivek_bot_book.json"].updated_at);
  }],

  ["no market param defaults to all, unchanged", async () => {
    const { status, body } = await call("?stale_min=90", { assets: MIXED });
    assert.equal(status, 200);
    assert.equal(body.action, "none");
  }],

  ["the combined book hides a stale ASX behind crypto's hourly commit", async () => {
    // Same data, same probe time, two different answers — that is the bug.
    const all = await call("?market=all&stale_min=90", { assets: MIXED });
    const asx = await call("?market=asx&stale_min=90", { assets: MIXED, token: "" });
    assert.equal(all.body.action, "none", "market=all looks healthy...");
    assert.equal(asx.status, 503);
    assert.equal(asx.body.action, "cannot_heal", "...while ASX is 200min stale (would heal if armed)");
  }],

  ["a fresh market reports healthy off its OWN sidecar, not the combined book", async () => {
    const { status, body } = await call("?market=crypto&stale_min=90", { assets: MIXED });
    assert.equal(status, 200);
    assert.equal(body.action, "none");
    assert.equal(body.updated_at, MIXED["/data/crypto_prices.json"].generated_at);
  }],

  ["a stale market with no dispatch token reports cannot_heal, not silently healthy", async () => {
    const { status, body } = await call("?market=asx&stale_min=90", { assets: MIXED, token: "" });
    assert.equal(status, 503);
    assert.equal(body.action, "cannot_heal");
    assert.ok(body.age_min > 90, `age_min was ${body.age_min}`);
  }],

  ["a stale market dispatches a scan scoped to THAT market", async () => {
    let seenBody = null;
    currentFetch = async (_url, opts) => {
      seenBody = JSON.parse(opts.body);
      return new Response(null, { status: 204 });
    };
    const { status, body } = await call("?market=asx&stale_min=90", { assets: MIXED });
    assert.equal(status, 200);
    assert.equal(body.action, "dispatched");
    assert.equal(body.market, "asx");
    assert.equal(seenBody.inputs.market, "asx", "the dispatch is scoped to the stale market");
    assert.equal(seenBody.inputs.reason, "heartbeat",
      "the heal marks itself so funnel_history rows carry trigger=heartbeat");
  }],

  // REFINE200 #170: it used to fall back to "all", whose combined book crypto
  // keeps fresh, so a typo'd per-market cron-job.org job answered 200 "none"
  // for ever and its market was never healed. Now a 400, as health.js does.
  ["an unknown market is a 400 that names it, not a silent fall-back to all", async () => {
    let hits = 0;
    currentFetch = async () => { hits++; return new Response(null, { status: 204 }); };
    for (const m of ["bogus", "asx2", "us"]) {
      const { status, body } = await call(`?market=${m}&stale_min=90`, { assets: MIXED });
      assert.equal(status, 400, m);
      assert.equal(body.ok, false);
      assert.ok(body.error.includes(`'${m}'`), body.error);
    }
    assert.equal(hits, 0, "a refused probe dispatches nothing");
  }],

  ["a market with stray spaces or capitals is still that market; an empty one is all", async () => {
    const asx = await call("?market=%20ASX%20&stale_min=90", { assets: MIXED, token: "" });
    assert.equal(asx.status, 503, "ASX (200 min stale, no token) must be read as ASX");
    assert.equal(asx.body.action, "cannot_heal");
    const empty = await call("?market=&stale_min=90", { assets: MIXED });
    assert.equal(empty.status, 200);
    assert.equal(empty.body.updated_at, MIXED["/data/vivek_bot_book.json"].updated_at);
  }],

  ["a dispatched heal leaves an access-log entry; an ordinary probe writes nothing", async () => {
    const store = {};
    const kv = fakeKV(store);
    currentFetch = async () => new Response(null, { status: 204 });
    await call("?market=crypto&stale_min=90", { assets: MIXED, kv });     // fresh: action none
    assert.deepEqual(Object.keys(store).filter((k) => k.startsWith("alog:")), [],
      "a probe is a poll and must never cost a KV write");
    const { body } = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(body.action, "dispatched");
    const logs = Object.keys(store).filter((k) => k.startsWith("alog:/api/heartbeat:"));
    assert.equal(logs.length, 1, "a forced heal must leave a trace");
    assert.equal(JSON.parse(store[logs[0]]).s, 200);
  }],

  ["a missing per-market sidecar is not silently healthy", async () => {
    const { status, body } = await call("?market=nasdaq&stale_min=90", { assets: MIXED });
    assert.equal(status, 503);
    assert.ok(/HTTP 404/.test(body.error), body.error);
  }],

  ["an unparseable generated_at is not silently healthy", async () => {
    const { status, body } = await call("?market=asx&stale_min=90", {
      assets: { "/data/asx_prices.json": { generated_at: "not a date" } },
    });
    assert.equal(status, 503);
    assert.ok(/generated_at/.test(body.error), body.error);
  }],

  ["a cooling-down market stays green without re-dispatching", async () => {
    const kv = fakeKV({ "ratelimit:scan:asx": "1" });
    const { status, body } = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(status, 200);
    assert.equal(body.action, "cooling_down");
  }],

  // ---- the heal-only window (2026-08-28) ----------------------------------
  // Measured live: a dispatched scan takes ~13-18 min to become a fresh
  // asset, the shared cooldown is 5 min (the SCAN button's number), so the
  // monitor's +5/+10 min probes each spent ANOTHER unit of the 24/day cap on
  // the same stale episode. Eight episodes burned the whole budget and the
  // owner was paged with heal_cap_reached on a day every heal had SUCCEEDED.
  // One episode must cost one heal.

  ["one stale episode costs ONE heal: the next probe is green and does not re-dispatch", async () => {
    const store = {};
    const kv = fakeKV(store);
    let dispatches = 0;
    currentFetch = async () => { dispatches++; return new Response(null, { status: 204 }); };
    const first = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(first.body.action, "dispatched");
    assert.equal(dispatches, 1);
    // The probe 5 minutes later: the shared 5-min key may or may not have
    // expired by then, so the HEAL key is what must hold the line. Simulate
    // the shared key expiring while the heal window stands.
    delete store["ratelimit:scan:asx"];
    const second = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(second.status, 200, "still green — the system already acted");
    assert.equal(second.body.action, "heal_in_flight");
    assert.equal(dispatches, 1, "the same episode must not spend a second heal");
    assert.equal(store["ratelimit:heal:day:asx:" + new Date().toISOString().slice(0, 10)], "1",
      "exactly one unit of the daily cap spent");
  }],

  ["a failed dispatch refunds the heal window so the next probe can retry", async () => {
    const store = {};
    const kv = fakeKV(store);
    let calls = 0;
    currentFetch = async () => { calls++; return new Response(null, { status: calls === 1 ? 500 : 204 }); };
    const first = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(first.status, 503);
    assert.equal(first.body.action, "dispatch_failed");
    assert.equal(store["ratelimit:heal:cool:asx"], undefined,
      "nothing was dispatched — the window must not stand in the retry's way");
    const second = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(second.body.action, "dispatched");
    assert.equal(calls, 2, "the retry really re-dispatched");
  }],

  ["a dispatch timeout KEEPS the heal window — the scan may still have landed", async () => {
    const store = {};
    const kv = fakeKV(store);
    let calls = 0;
    currentFetch = async () => { calls++; const e = new Error("aborted"); e.name = "AbortError"; throw e; };
    const first = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(first.status, 503);
    assert.equal(first.body.action, "dispatch_timeout");
    assert.equal(store["ratelimit:heal:cool:asx"], "1",
      "a maybe-landed dispatch must hold its window — a duplicate scan costs more than a wait");
    const second = await call("?market=asx&stale_min=90", { assets: MIXED, kv });
    assert.equal(second.body.action, "heal_in_flight");
    assert.equal(calls, 1, "no second dispatch behind a maybe-landed one");
  }],

  ["the heal window is per market — an ASX heal must not block a crypto heal", async () => {
    const store = { "ratelimit:heal:cool:asx": "1" };
    const kv = fakeKV(store);
    let seenBody = null;
    currentFetch = async (_url, opts) => { seenBody = JSON.parse(opts.body); return new Response(null, { status: 204 }); };
    const staleCrypto = {
      ...MIXED,
      "/data/crypto_prices.json": { generated_at: minsAgo(200) },
    };
    const { body } = await call("?market=crypto&stale_min=90", { assets: staleCrypto, kv });
    assert.equal(body.action, "dispatched");
    assert.equal(seenBody.inputs.market, "crypto");
  }],

  ["the DAILY budget is per market too — hourly crypto pings cannot starve ASX", async () => {
    // cron-job.org pings each market hourly (2026-10-06); crypto alone spends
    // up to 24 a day, which used to exhaust the one shared budget.
    const day = new Date().toISOString().slice(0, 10);
    const store = { ["ratelimit:heal:day:crypto:" + day]: "30" };
    const kv = fakeKV(store);
    currentFetch = async () => new Response(null, { status: 204 });
    const staleBoth = {
      ...MIXED,
      "/data/crypto_prices.json": { generated_at: minsAgo(200) },
      "/data/asx_prices.json": { generated_at: minsAgo(200) },
    };
    const crypto = await call("?market=crypto&stale_min=45", { assets: staleBoth, kv });
    assert.equal(crypto.body.action, "heal_cap_reached");
    const asx = await call("?market=asx&stale_min=15", { assets: staleBoth, kv });
    assert.equal(asx.body.action, "dispatched", "crypto's spent budget must not block ASX");
    assert.equal(store["ratelimit:heal:day:asx:" + day], "1");
  }],
];

async function main() {
  let passed = 0;
  for (const [name, fn] of cases) {
    try {
      await fn();
      passed++;
    } catch (e) {
      console.error(`FAIL: ${name}\n  ${e && e.stack}`);
      process.exitCode = 1;
    }
  }
  console.log(`heartbeat.test.js: ${passed}/${cases.length} passed`);
}
main();
