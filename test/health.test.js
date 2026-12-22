/* Unit tests for the freshness heartbeat (functions/api/health.js).
 *
 * WHY THIS FILE EXISTS (2026-07-28): the endpoint's default answer reads the
 * COMBINED bot book, which crypto_bot.yml re-stamps hourly 24/7. scan.yml's
 * :47 ASX backstop asked that default question ("did a scan land this hour?"),
 * always got "yes" from crypto's commit, and skipped itself every single time —
 * so the ghosted :07 ASX runs it exists to rescue were never rescued. The
 * per-market mode is the fix, and these tests pin it. (That backstop was
 * replaced by scripts/scan_gate.py on 2026-10-05; the per-market mode is now a
 * manual / diagnostic probe, and its answers are still pinned here.)
 *
 * Runs under plain node with no dependencies. health.js is an ES module and
 * this suite is CommonJS (the repo has no package.json "type"), so the source
 * is read and its single `export` stripped before evaluation — the REAL handler
 * body is exercised, not a reimplementation of it.
 */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

// ---- load the real handler --------------------------------------------------
const SRC = path.join(__dirname, "..", "functions", "api", "health.js");
// BOTH exports have to come off. onRequestHead was added 2026-08-07 (a HEAD
// probe was falling through to the static assets and 404ing — see the note in
// heartbeat.js); it is a `const`, so the vm keeps it in a lexical environment
// this suite cannot reach, hence the globalThis form. api_guards.test.js owns
// the behavioural pin for it; this replace only keeps the file evaluable here.
// Since NEXT100 #12 health.js imports _token_expiry.js (the KV read of the
// dispatch token's expiry): the REAL helper is prepended, exports stripped,
// and the import line comes off, as the other Function suites do.
const TOKEN_HELPER = fs.readFileSync(path.join(__dirname, "..", "functions", "api", "_token_expiry.js"), "utf8")
  .replace(/export\s+async\s+function/g, "async function")
  .replace(/export\s+function/g, "function")
  .replace(/export\s+const/g, "const");
const HEALTH_SRC = fs.readFileSync(SRC, "utf8");
const source = TOKEN_HELPER + "\n" + HEALTH_SRC
  .replace(/^import\s*\{[^}]*\}\s*from\s*"\.\/_[a-z_]+\.js";\s*$/gm, "")
  .replace(/export\s+async\s+function\s+onRequestGet/, "async function onRequestGet")
  .replace(/export\s+const\s+onRequestHead/, "globalThis.onRequestHead");

// A FROZEN CLOCK (NEXT100 #13). The pipeline answer now judges each stock
// market in its own session hours, so "9 hours ago" means a different thing
// at 3am and at 3pm Sydney -- every case below runs at one fixed instant:
// Mon 2 Nov 2026 23:00 UTC = Tue 10:00 AEDT (before the ASX window) = Mon
// 18:00 EST (after the NASDAQ one). The sandbox shares this Date.
const FROZEN_MS = Date.parse("2026-11-02T23:00:00Z");
Date.now = () => FROZEN_MS;

const sandbox = { Response, Request, URL, Date, Number, Math, Array, JSON, String, Set };
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source + "\n;globalThis.__handler = onRequestGet;" +
  "globalThis.__sessionHours = sessionHours; globalThis.__WIN = SCAN_WINDOWS;", sandbox);
const onRequestGet = sandbox.__handler;
const sessionHours = sandbox.__sessionHours;
const SCAN_WINDOWS = sandbox.__WIN;

// ---- a fake Cloudflare ASSETS binding ---------------------------------------
// assets: { "/data/x.json": <object | number(status) > }; kv: a JOURNAL_KV fake.
function ctx(url, assets, kv) {
  return {
    request: new Request(url),
    env: {
      JOURNAL_KV: kv,
      ASSETS: {
        fetch: async (req) => {
          const p = new URL(req.url).pathname;
          const hit = assets[p];
          if (hit === undefined) return new Response("not found", { status: 404 });
          if (typeof hit === "number") return new Response("err", { status: hit });
          return new Response(JSON.stringify(hit), { status: 200 });
        },
      },
    },
  };
}

const BASE = "https://example.test/api/health";
const hoursAgo = (h) => new Date(Date.now() - h * 3.6e6).toISOString();
const call = async (qs, assets, kv) => {
  const res = await onRequestGet(ctx(BASE + qs, assets, kv));
  return { status: res.status, body: await res.json() };
};
// A read-only KV fake that records every operation (health must only read).
function fakeKV(store = {}, { throws = false } = {}) {
  const ops = [];
  return {
    ops,
    get: async (k) => { ops.push(["get", k]); if (throws) throw new Error("KV down");
                        return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
    put: async (k) => { ops.push(["put", k]); },
    delete: async (k) => { ops.push(["delete", k]); },
  };
}
const daysFromNow = (d) => new Date(FROZEN_MS + d * 864e5).toISOString().replace(/\.000Z$/, "Z");

let passed = 0;
function test(name, fn) {
  return fn().then(
    () => { passed++; },
    (e) => { console.error(`FAIL: ${name}\n  ${e && e.message}`); process.exitCode = 1; },
  );
}

// The scenario that actually bit: crypto keeps the combined book fresh while
// ASX has not scanned for hours. The default probe cannot see the problem;
// the per-market probe must.
const MIXED = {
  "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [1, 2, 3] },
  "/data/asx_prices.json": { generated_at: hoursAgo(9), market: "asx" },
  "/data/crypto_prices.json": { generated_at: hoursAgo(0.2), market: "crypto" },
};

// The scenario ?strict=1 exists for, at the frozen clock (Tue 10:00 AEDT / Mon
// 18:00 EST): the combined book is fresh, the ASX last scanned Mon 12:00 AEDT
// (4.75 session hours ago), NASDAQ Mon 15:00 EST (1.75), and NASDAQ's loss
// guard has halted entries.
const QUIET_ASX = {
  "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [1, 2, 3],
    guard: { nasdaq: { breached: true, breach_kind: "daily" } } },
  "/data/asx_prices.json": { generated_at: "2026-11-02T12:00:00+11:00" },
  "/data/nasdaq_prices.json": { generated_at: "2026-11-02T15:00:00-05:00" },
};
const OLD_BOOK = {
  "/data/vivek_bot_book.json": { updated_at: hoursAgo(5), open: [] },
  "/data/asx_prices.json": { generated_at: "2026-11-02T12:00:00+11:00" },
};

const tests = [
  test("default probe answers for the whole pipeline, unchanged", async () => {
    const { status, body } = await call("?max_h=1", MIXED);
    assert.equal(status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.open, 3, "book position count still reported");
    assert.ok(!("market" in body), "no market key on the pipeline answer");
  }),

  test("the pipeline answer names the breached loss guards (REFINE200 #68)", async () => {
    // status.js lights the lamp off this field, so a page that has no other use
    // for the ~370 KB book does not download it just to learn about a breach.
    const book = {
      updated_at: hoursAgo(0.2), open: [],
      guard: { asx: { breached: false }, nasdaq: { breached: true, breach_kind: "weekly" },
               crypto: { breached: true } },
    };
    const { body } = await call("", { "/data/vivek_bot_book.json": book });
    assert.deepEqual(body.breached, [
      { market: "nasdaq", kind: "weekly" }, { market: "crypto", kind: "loss limit" }]);
    const clean = await call("", MIXED);
    assert.deepEqual(clean.body.breached, [], "no guard block = nothing breached, not undefined");
    const asx = await call("?market=asx&max_h=24", MIXED);
    assert.ok(!("breached" in asx.body), "the per-market answer reads a sidecar with no book");
  }),

  test("the combined book hides a stale ASX behind crypto's hourly commit", async () => {
    // This is the bug, pinned: same data, same hour, two different answers.
    const pipeline = await call("?max_h=1", MIXED);
    const asx = await call("?market=asx&max_h=1", MIXED);
    assert.equal(pipeline.body.ok, true, "pipeline looks healthy...");
    assert.equal(asx.body.ok, false, "...while ASX has not scanned in 9h");
  }),

  test("a stale market answers 503 (a manual probe sees the gap; scan_gate.py owns the catch-up now)", async () => {
    const { status, body } = await call("?market=asx&max_h=1", MIXED);
    assert.equal(status, 503);
    assert.equal(body.market, "asx");
    assert.ok(body.age_h >= 8.9 && body.age_h <= 9.1, `age_h was ${body.age_h}`);
  }),

  test("a market that did scan this hour answers ok", async () => {
    const { status, body } = await call("?market=crypto&max_h=1", MIXED);
    assert.equal(status, 200);
    assert.equal(body.ok, true);
    assert.equal(body.market, "crypto");
  }),

  test("an unknown market is rejected, never path-interpolated", async () => {
    const { status, body } = await call("?market=../../etc/passwd", MIXED);
    assert.equal(status, 400);
    assert.equal(body.ok, false);
    assert.ok(/unknown market/.test(body.error), body.error);
  }),

  test("market names are case- and space-insensitive", async () => {
    const { body } = await call("?market=%20ASX%20&max_h=24", MIXED);
    assert.equal(body.ok, true);
    assert.equal(body.market, "asx");
  }),

  test("a missing sidecar is not silently healthy", async () => {
    const { status, body } = await call("?market=nasdaq&max_h=1", MIXED);
    assert.equal(status, 503);
    assert.ok(/HTTP 404/.test(body.error), body.error);
  }),

  test("an unparseable timestamp is not silently healthy", async () => {
    const { status, body } = await call("?market=asx&max_h=1", {
      "/data/asx_prices.json": { generated_at: "not a date" },
    });
    assert.equal(status, 503);
    assert.ok(/generated_at/.test(body.error), body.error);
  }),

  test("max_h outside 1..48 falls back to the 4h default", async () => {
    const fresh = { "/data/asx_prices.json": { generated_at: hoursAgo(3) } };
    assert.equal((await call("?market=asx", fresh)).body.max_h, 4);
    assert.equal((await call("?market=asx&max_h=0.1", fresh)).body.max_h, 4);
    assert.equal((await call("?market=asx&max_h=999", fresh)).body.max_h, 4);
    assert.equal((await call("?market=asx&max_h=2", fresh)).body.max_h, 2);
  }),

  // ---- NEXT100 #13: each stock market on its own session clock ------------
  test("a stock market past 3 session hours is listed as stale; the status stays the book's", async () => {
    // Frozen at Tue 10:00 AEDT / Mon 18:00 EST. ASX last scanned Mon 12:00
    // AEDT -> 4.75 session hours; NASDAQ Mon 15:00 EST -> 1.75. The combined
    // book is fresh (crypto), which is exactly what used to hide the ASX.
    const assets = {
      "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [],
        guard: { nasdaq: { breached: true, breach_kind: "daily" } } },
      "/data/asx_prices.json": { generated_at: "2026-11-02T12:00:00+11:00" },
      "/data/nasdaq_prices.json": { generated_at: "2026-11-02T15:00:00-05:00" },
    };
    const { status, body } = await call("", assets);
    assert.equal(status, 200, "a stale stock market is amber on the lamp, never a 503 from the alarm");
    assert.equal(body.ok, true);
    assert.deepEqual(body.breached, [
      { market: "nasdaq", kind: "daily" },
      { market: "asx", kind: "stale", session_h: 4.75, updated_at: "2026-11-02T12:00:00+11:00" }]);
  }),

  test("the night and the weekend never count; fresh markets list nothing", async () => {
    const assets = {
      "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [] },
      // ASX: Mon 16:45 AEDT, 17h15m of wall clock ago but no session since.
      "/data/asx_prices.json": { generated_at: "2026-11-02T16:45:00+11:00" },
      // NASDAQ: Mon 13:45 EST = exactly 3.0 session hours -> not past the line.
      "/data/nasdaq_prices.json": { generated_at: "2026-11-02T13:45:00-05:00" },
    };
    assert.deepEqual((await call("", assets)).body.breached, []);
  }),

  test("an unreadable sidecar is not invented into a stale market", async () => {
    for (const side of [404, { generated_at: "garbage" }, { nope: 1 }]) {
      const { status, body } = await call("", {
        "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [] },
        "/data/asx_prices.json": side,
        "/data/nasdaq_prices.json": { generated_at: "2026-11-02T15:00:00-05:00" },
      });
      assert.equal(status, 200);
      assert.deepEqual(body.breached, [], JSON.stringify(side));
    }
  }),

  test("a stale BOOK is still the 503, whatever the sidecars say", async () => {
    const { status, body } = await call("?max_h=4", {
      "/data/vivek_bot_book.json": { updated_at: hoursAgo(5), open: [] },
      "/data/asx_prices.json": { generated_at: "2026-11-02T12:00:00+11:00" },
    });
    assert.equal(status, 503);
    assert.equal(body.breached[0].market, "asx");
  }),

  test("sessionHours matches the watchdog on every shared case (tests/fixtures/session_hours_cases.json)", async () => {
    const cases = JSON.parse(fs.readFileSync(
      path.join(__dirname, "..", "tests", "fixtures", "session_hours_cases.json"), "utf8")).cases;
    assert.ok(cases.length >= 10, "the shared fixture lost its cases");
    for (const c of cases) {
      const got = sessionHours(Date.parse(c.start), Date.parse(c.end), SCAN_WINDOWS[c.market]);
      assert.ok(Math.abs(got - c.hours) < 1e-9, `${c.name}: got ${got}, want ${c.hours} (${c.why})`);
    }
  }),

  // ---- NEXT100 #12: the dispatch token's expiry, from KV only --------------
  test("the token's expiry comes back from KV with whole days left and the warning flag", async () => {
    const kv = fakeKV({ gh_token_expiry: daysFromNow(10.5) });
    const { status, body } = await call("", MIXED, kv);
    assert.equal(status, 200);
    assert.equal(body.token_expires, daysFromNow(10.5));
    assert.equal(body.token_days_left, 10, "floored: 10.5 days left reads 10");
    assert.equal(body.token_expiring, true, "inside the 14-day line");
    assert.equal(body.token_warn_days, 14);
    assert.deepEqual(kv.ops, [["get", "gh_token_expiry"]], "health READS the key once and writes nothing");
  }),

  test("outside the line, expired, absent or broken: never a status change", async () => {
    const far = await call("", MIXED, fakeKV({ gh_token_expiry: daysFromNow(14) }));
    assert.equal(far.body.token_days_left, 14);
    assert.equal(far.body.token_expiring, false, "14 whole days left is not inside 14 days");
    const gone = await call("", MIXED, fakeKV({ gh_token_expiry: daysFromNow(-1.5) }));
    assert.equal(gone.body.token_days_left, -2);
    assert.equal(gone.body.token_expiring, true, "an expired key is the loudest case, not a quiet one");
    for (const kv of [undefined, fakeKV({}), fakeKV({}, { throws: true }), fakeKV({ gh_token_expiry: "soon" })]) {
      const { status, body } = await call("", MIXED, kv);
      assert.equal(status, 200, "the token can never move health's 200/503");
      assert.equal(body.ok, true);
      assert.equal(body.token_expires, null);
      assert.equal(body.token_days_left, null);
      assert.equal(body.token_expiring, false);
    }
    const stale = await call("?max_h=1", { "/data/vivek_bot_book.json": { updated_at: hoursAgo(3) } },
      fakeKV({ gh_token_expiry: daysFromNow(300) }));
    assert.equal(stale.status, 503, "a healthy token cannot rescue a stale book either");
  }),

  // ---- audit A11 ruling: read-only viewing FAILS OPEN with a visible flag ---
  test("an unreadable KV: health still answers on the book's age and says kv_read_ok:false", async () => {
    const down = await call("", MIXED, fakeKV({ gh_token_expiry: daysFromNow(3) }, { throws: true }));
    assert.equal(down.status, 200, "an unreadable KV must never move health's 200/503");
    assert.equal(down.body.ok, true);
    assert.equal(down.body.kv_read_ok, false, "the lamp needs to know KV is down");
    assert.equal(down.body.token_expiring, false, "a broken read is not a token date");
    const up = await call("", MIXED, fakeKV({}));
    assert.equal(up.body.kv_read_ok, true, "a read that answered (even with nothing stored) is KV up");
    const none = await call("", MIXED, undefined);
    assert.equal(none.body.kv_read_ok, null, "no binding is unknown, not down");
    const stale = await call("?max_h=1", { "/data/vivek_bot_book.json": { updated_at: hoursAgo(3) } },
      fakeKV({}, { throws: true }));
    assert.equal(stale.status, 503, "KV state cannot rescue a stale book either");
  }),

  test("a spent KV WRITE quota (reads answer, puts throw): health claims reads only, never a combined kv_ok", async () => {
    const kv = fakeKV({});
    kv.put = async () => { throw new Error("KV put() limit exceeded for the day."); };
    const r = await call("", MIXED, kv);
    assert.equal(r.status, 200);
    assert.equal(r.body.kv_read_ok, true, "the read answered");
    assert.ok(!("kv_ok" in r.body), "a read probe must not be published as KV ok (writes were never probed)");
    assert.ok(!kv.ops.some((o) => o[0] === "put"), "health spends no canary write");
  }),

  test("the per-market answer is unchanged: no token, no stale list", async () => {
    const { body } = await call("?market=asx&max_h=24", MIXED, fakeKV({ gh_token_expiry: daysFromNow(3) }));
    assert.ok(!("token_expires" in body) && !("breached" in body), JSON.stringify(body));
  }),

  // ---- ?strict=1: the same answer, 503 on a quiet stock market (2026-12-22) --
  //
  // For a SECOND uptime monitor. The default answer's status is the combined
  // book's age and nothing else, and crypto's hourly commit keeps that fresh,
  // so a monitor on the default URL never hears that the ASX stopped scanning.
  test("the DEFAULT answer is byte for byte what it was before strict existed", async () => {
    // Golden bytes, produced by the handler as committed before the mode was
    // added (same fixtures, same frozen clock). The lamp, the deck, the
    // watchdog and the first uptime monitor all read this answer.
    const raw = async (qs, assets, kv) => {
      const res = await onRequestGet(ctx(BASE + qs, assets, kv));
      return [res.status, await res.text()];
    };
    assert.deepEqual(await raw("", QUIET_ASX, fakeKV({ gh_token_expiry: daysFromNow(10.5) })), [200,
      '{"ok":true,"age_h":0.2,"max_h":4,"updated_at":"2026-11-02T22:48:00.000Z","open":3,"breached":[{"market":"nasdaq",' +
      '"kind":"daily"},{"market":"asx","kind":"stale","session_h":4.75,"updated_at":"2026-11-02T12:00:00+11:00"}],' +
      '"token_expires":"2026-11-13T11:00:00Z","token_days_left":10,"kv_read_ok":true,"token_expiring":true,' +
      '"token_warn_days":14}']);
    assert.deepEqual(await raw("?max_h=1", MIXED), [200,
      '{"ok":true,"age_h":0.2,"max_h":1,"updated_at":"2026-11-02T22:48:00.000Z","open":3,"breached":[],' +
      '"token_expires":null,"token_days_left":null,"kv_read_ok":null,"token_expiring":false,"token_warn_days":14}']);
    assert.deepEqual(await raw("?max_h=4", OLD_BOOK, fakeKV({})), [503,
      '{"ok":false,"age_h":5,"max_h":4,"updated_at":"2026-11-02T18:00:00.000Z","open":0,"breached":[{"market":"asx",' +
      '"kind":"stale","session_h":4.75,"updated_at":"2026-11-02T12:00:00+11:00"}],"token_expires":null,' +
      '"token_days_left":null,"kv_read_ok":true,"token_expiring":false,"token_warn_days":14}']);
    assert.deepEqual(await raw("?market=asx&max_h=1", MIXED), [503,
      '{"ok":false,"age_h":9,"max_h":1,"updated_at":"2026-11-02T14:00:00.000Z","market":"asx"}']);
    assert.deepEqual(await raw("", {}), [503, '{"ok":false,"error":"asset /data/vivek_bot_book.json HTTP 404"}']);
    assert.deepEqual(await raw("?market=nope", MIXED), [400, '{"ok":false,"error":"unknown market \'nope\'"}']);
    // strict switched OFF by value is the default answer too, to the byte
    for (const off of ["?strict=0", "?strict=false", "?strict=%20FALSE%20"]) {
      assert.deepEqual(await raw(off, QUIET_ASX), await raw("", QUIET_ASX), off);
    }
  }),

  test("strict=1: a stock market gone quiet in its session is a 503, and the body says which", async () => {
    const kv = () => fakeKV({ gh_token_expiry: daysFromNow(10.5) });
    const plain = await call("", QUIET_ASX, kv());
    const strict = await call("?strict=1", QUIET_ASX, kv());
    assert.equal(plain.status, 200, "the default answer: a 200 with the market listed");
    assert.equal(strict.status, 503);
    assert.equal(strict.body.ok, false, "ok follows the status, so a keyword monitor agrees with a status monitor");
    assert.deepEqual([strict.body.strict, strict.body.book_ok, strict.body.stale_markets, strict.body.unjudged_markets],
      [true, true, ["asx"], []]);
    // otherwise identical: every default key, same value, same order, then the four strict keys
    const { strict: _s, book_ok: _b, stale_markets: _m, unjudged_markets: _u, ...rest } = strict.body;
    assert.deepEqual({ ...rest, ok: true }, plain.body);
    assert.deepEqual(Object.keys(strict.body), Object.keys(plain.body).concat(
      ["book_ok", "strict", "stale_markets", "unjudged_markets"]));
    // NASDAQ quiet too: both are named, in the order the answer lists them
    const both = await call("?strict=1", { ...QUIET_ASX, "/data/nasdaq_prices.json": { generated_at: "2026-11-02T11:00:00-05:00" } });
    assert.deepEqual([both.status, both.body.stale_markets], [503, ["asx", "nasdaq"]]);
  }),

  test("strict=1 with every market scanning is a 200 that differs from the default only by its read-back", async () => {
    const fresh = {
      "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [1] },
      "/data/asx_prices.json": { generated_at: "2026-11-02T16:45:00+11:00" },    // the close: no session since
      "/data/nasdaq_prices.json": { generated_at: "2026-11-02T13:45:00-05:00" }, // exactly 3.0h: on the line, not past it
    };
    const plain = await call("", fresh);
    for (const on of ["?strict=1", "?strict=true", "?strict=%20TRUE", "?max_h=6&strict=1"]) {
      const strict = await call(on, fresh);
      assert.equal(strict.status, 200, on);
      assert.deepEqual(strict.body, { ...plain.body, max_h: strict.body.max_h, book_ok: true, strict: true,
                                      stale_markets: [], unjudged_markets: [] }, on);
    }
    assert.ok(!("strict" in plain.body), "the default answer carries no trace of the mode");
  }),

  test("strict=1: an old book is still the 503, and a loss-guard halt alone never is", async () => {
    const old = await call("?strict=1&max_h=4", { ...OLD_BOOK, "/data/nasdaq_prices.json": { generated_at: hoursAgo(1) },
                                                 "/data/asx_prices.json": { generated_at: "2026-11-02T16:45:00+11:00" } });
    assert.deepEqual([old.status, old.body.ok, old.body.book_ok, old.body.stale_markets], [503, false, false, []]);
    // the guard halting entries is the machine working: the lamp is amber, the watchdog raises it itself
    const halted = await call("?strict=1", {
      "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [],
        guard: { asx: { breached: true, breach_kind: "weekly" }, crypto: { breached: true } } },
      "/data/asx_prices.json": { generated_at: "2026-11-02T16:45:00+11:00" },
      "/data/nasdaq_prices.json": { generated_at: "2026-11-02T15:00:00-05:00" },
    });
    assert.deepEqual([halted.status, halted.body.ok, halted.body.breached.length], [200, true, 2]);
    // a missing or unreadable book answers exactly as the default mode does
    for (const book of [undefined, 500, { updated_at: "garbage" }]) {
      const assets = book === undefined ? {} : { "/data/vivek_bot_book.json": book };
      const [a, b] = [await call("?strict=1", assets), await call("", assets)];
      assert.equal(a.status, 503);
      assert.deepEqual(a.body, b.body);
    }
  }),

  test("strict=1: a market that cannot be judged fails closed (the default leaves it silent)", async () => {
    for (const side of [404, 500, { generated_at: "garbage" }, { nope: 1 }]) {
      const assets = {
        "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [] },
        "/data/asx_prices.json": side,
        "/data/nasdaq_prices.json": { generated_at: "2026-11-02T15:00:00-05:00" },
      };
      const plain = await call("", assets);
      const strict = await call("?strict=1", assets);
      assert.deepEqual([plain.status, plain.body.breached], [200, []], "default: not invented into a finding");
      assert.equal(strict.status, 503, JSON.stringify(side));
      assert.deepEqual([strict.body.ok, strict.body.book_ok, strict.body.stale_markets, strict.body.unjudged_markets],
        [false, true, [], ["asx"]], JSON.stringify(side));
      assert.deepEqual(strict.body.breached, [], "still not invented into a stale entry");
    }
    // crypto has no session window: its sidecar is never part of the strict question
    const noCrypto = await call("?strict=1", {
      "/data/vivek_bot_book.json": { updated_at: hoursAgo(0.2), open: [] },
      "/data/asx_prices.json": { generated_at: "2026-11-02T16:45:00+11:00" },
      "/data/nasdaq_prices.json": { generated_at: "2026-11-02T15:00:00-05:00" },
    });
    assert.deepEqual([noCrypto.status, noCrypto.body.unjudged_markets], [200, []]);
  }),

  test("a mistyped strict fails at set-up: any other value is a 400, and so is strict with market", async () => {
    for (const bad of ["?strict", "?strict=", "?strict=yes", "?strict=2", "?strict=on", "?strict=1%201"]) {
      const { status, body } = await call(bad, QUIET_ASX);
      assert.equal(status, 400, bad);
      assert.deepEqual(body, { ok: false, error: "strict takes 1 (on) or 0 (off)" }, bad);
    }
    const mixed = await call("?market=asx&strict=1&max_h=24", MIXED);
    assert.equal(mixed.status, 400);
    assert.ok(/cannot be combined with market/.test(mixed.body.error), mixed.body.error);
    // an unknown market is still the first complaint, and strict=0 leaves the per-market probe alone
    assert.ok(/unknown market/.test((await call("?market=nope&strict=1", MIXED)).body.error));
    assert.deepEqual((await call("?market=asx&strict=0&max_h=24", MIXED)).body,
                     (await call("?market=asx&max_h=24", MIXED)).body);
    // a parameter the endpoint does not know (a cache-buster) is still ignored
    assert.equal((await call("?t=1766000000&strick=1", QUIET_ASX)).status, 200);
  }),

  test("nothing in the repo asks for strict: the lamp, the deck and the watchdog read the default answer", async () => {
    // A quiet stock market is AMBER on the lamp, read off `breached` on a 200.
    // A page or the watchdog calling ?strict=1 would get a 503 for it: the
    // lamp would go red ("can't reach") and the token probe would lose its read.
    const root = path.join(__dirname, "..");
    const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");
    const pub = path.join(root, "public");
    const shipped = fs.readdirSync(path.join(pub, "js")).filter((f) => f.endsWith(".js")).map((f) => "public/js/" + f)
      .concat(fs.readdirSync(pub).filter((f) => /\.(html|js)$/.test(f)).map((f) => "public/" + f));
    assert.ok(shipped.includes("public/js/status.js") && shipped.includes("public/js/app.js"), "the readers moved");
    let calls = 0;
    for (const rel of shipped) {
      const src = read(rel);
      assert.ok(!/api\/health[^\s"'`<)]*strict/i.test(src), `${rel} calls /api/health with strict`);
      calls += (src.match(/["'`]\/api\/health["'`]/g) || []).length;
    }
    assert.ok(calls >= 3, `expected the lamp and the deck to name "/api/health" exactly (found ${calls})`);
    assert.ok(/getJSON\("\/api\/health"\)/.test(read("public/js/status.js")), "the lamp's read");
    assert.ok(/fetchT\("\/api\/health",/.test(read("public/js/app.js")), "the deck's read");
    assert.ok(/^WATCHDOG_HEALTH_PATH = "\/api\/health"\s/m.test(read("scanner/config.py")), "the watchdog's read");
    for (const f of fs.readdirSync(path.join(root, "functions", "api")).filter((x) => x !== "health.js")) {
      assert.ok(!/strict=/.test(read("functions/api/" + f)), `functions/api/${f} asks for strict`);
    }
  }),

  test("health stays GitHub-independent: it never fetches, never writes KV", async () => {
    const code = HEALTH_SRC.split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
    assert.ok(!/github\.com/i.test(code), "health.js names a GitHub host in code");
    assert.ok(!/(^|[^.\w])fetch\(/.test(code), "health.js calls a bare fetch (only ASSETS.fetch is allowed)");
    assert.ok(!/\.(put|delete)\(/.test(code), "health.js writes KV");
    assert.ok(!/dispatchWorkflow|_dispatch\.js/.test(code), "health.js reaches the dispatch transport");
  }),

  test("responses are never cached", async () => {
    const res = await onRequestGet(ctx(BASE + "?market=asx", MIXED));
    assert.equal(res.headers.get("Cache-Control"), "no-store");
  }),
];

Promise.all(tests).then(() => {
  console.log(`health.test.js: ${passed}/${tests.length} passed`);
});
