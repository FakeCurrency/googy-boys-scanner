#!/usr/bin/env node
/* Guard-rail tests for the three state-touching Pages Functions —
 * functions/api/scan.js, close.js, heartbeat.js (plus health.js's HEAD answer).
 * journal.js and tick.js were the other two until they went, 2026-09-21.
 * REFINE200 (2026-10-14) added the request guards: same-origin JSON only (#52),
 * an exit-price band and a daily cap on CLOSES (#53), no default-to-all scan
 * (#54), limiters that fail closed (#158), heal floors (#159), clean secrets
 * (#164), a 400 for an unknown heal market (#170), one close shape (#172).
 *
 * WHY THIS FILE EXISTS (2026-07-29): three of these guards were verified wrong
 * the same day, and none of them had a single test.
 *
 *   1. journal.js counted GET+PUT against 30/hr — UNDER the journal page's own
 *      poll cadence (silentPull every 60s = 60 GET/hr), so a tab left open
 *      rate-limited ITSELF out of cloud sync within ~30 minutes of every UTC
 *      hour. And the limiter wrote KV on every ALLOWED request, against the
 *      miss-counter's own stated goal ("the write quota stays protected").
 *      Now: GETs uncapped (the miss counter is the enumeration guard), PUTs
 *      capped, counter writes stop at the cap.
 *   2. scan.js/close.js wrote their cooldown + daily counter BEFORE the GitHub
 *      dispatch, and kept them when it failed — five minutes of "it's still
 *      running" about a run that never existed, plus a burned daily slot per
 *      failed attempt. Now: refunded on definite failure, kept on timeout
 *      (the dispatch MAY have landed; a duplicate run costs more than a wait).
 *   3. tick.js's crypto price fell back to Yahoo with the BARE base symbol.
 *      _prices.js's own header names the hazard: a bare base resolves to a
 *      same-named EQUITY (BDX → Becton Dickinson, ~$230) — and this is the one
 *      call site that AUTO-CLOSES positions off the price it fetches.
 *
 * Pattern follows test/health.test.js: read the REAL source, strip the ESM
 * surface, run it in a vm sandbox — no re-typed mirror to drift.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const vm = require("vm");

let passed = 0, failed = 0;
function test(name, fn) {
  return Promise.resolve()
    .then(fn)
    .then(() => { console.log(`  ✓  ${name}`); passed++; })
    .catch((e) => { console.error(`  ✗  ${name}\n     ${e.message}`); failed++; });
}
const suite = (name) => console.log(`\n── ${name} ──`);

const SRC = (f) => fs.readFileSync(path.join(__dirname, "..", "functions", "api", f), "utf8");

// The two dispatch endpoints (close.js, scan.js) import the REAL access-log helper
// (2026-08-20). Its source is prepended, exports stripped, so the wrapped
// handlers run with the shipped logging code rather than a stub — the
// logging path is part of what these guards now exercise.
const STRIP_EXPORTS = (src) => src
  .replace(/export\s+async\s+function/g, "async function")
  .replace(/export\s+function/g, "function")
  .replace(/export\s+const/g, "const");
const ACCESS_LOG_HELPER = STRIP_EXPORTS(SRC("_access_log.js"));

// Same treatment for the shared GitHub workflow_dispatch transport (2026-09-17):
// the REAL _dispatch.js source is prepended, so the headers, the 10s abort and
// the cooldown refund rule these guards assert on are the shipped ones rather
// than a stub that could drift away from them. And for the two request guards
// added 2026-10-14 (_secrets.js, _same_origin.js).
// Every `import {...} from "./_x.js"` line: the helpers are prepended instead.
const LOCAL_IMPORTS = /^import\s*\{[^}]*\}\s*from\s*"\.\/_[a-z_]+\.js";\s*$/gm;
// _dispatch.js imports _token_expiry.js (NEXT100 #12): that helper goes first
// and the import line comes off, as for the endpoints. health.js reads it too.
const DISPATCH_HELPER = STRIP_EXPORTS(SRC("_token_expiry.js")) + "\n" +
  STRIP_EXPORTS(SRC("_dispatch.js")).replace(LOCAL_IMPORTS, "");
const GUARD_HELPERS = STRIP_EXPORTS(SRC("_secrets.js")) + "\n" + STRIP_EXPORTS(SRC("_same_origin.js")) +
  "\n" + STRIP_EXPORTS(SRC("_limits.js"));   // the shared limiter constants (audit H2)

function loadModule(file, { strip = [], sandboxExtra = {} } = {}) {
  let source = SRC(file);
  source = source.replace(LOCAL_IMPORTS, "");
  // The one-line GET of scan.js / close.js is a constant page and nothing here
  // calls it: test/login_link.test.js runs both files whole, as real modules.
  source = source.replace(/^export const onRequestGet = \(\) => loginPage\(.*\);$/m, "");
  source = GUARD_HELPERS + "\n" + ACCESS_LOG_HELPER + "\n" + DISPATCH_HELPER + "\n" + source;
  for (const [re, sub] of strip) source = source.replace(re, sub);
  const sandbox = {
    Response, Request, URL, TextEncoder, JSON, Math, Date, String, Number,
    Array, Object, Promise, Set, Map, parseInt, parseFloat, isFinite,
    setTimeout, clearTimeout, AbortController, console,
    crypto: globalThis.crypto,
    ...sandboxExtra,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return sandbox;
}

/* A Map-backed KV fake that records every operation — the tests assert on the
 * op log as much as the state, because "how many writes" IS the defect. */
function fakeKV(initial = {}) {
  const store = new Map(Object.entries(initial));
  const ops = [];
  return {
    store, ops,
    async get(k) { ops.push(["get", k]); return store.has(k) ? store.get(k) : null; },
    async put(k, v, opts) { ops.push(["put", k, v]); store.set(k, String(v)); void opts; },
    async delete(k) { ops.push(["delete", k]); store.delete(k); },
    async list({ prefix = "", cursor } = {}) {
      void cursor;
      const keys = [...store.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name }));
      return { keys, list_complete: true, cursor: null };
    },
    writes(pfx = "") { return ops.filter(([op, k]) => op === "put" && k.startsWith(pfx)).length; },
  };
}

// (1. journal.js — the sync rate limiter — went with the KV journal store on
//  2026-09-21 when the manual journal was removed.)

// ═══════════════ 2. scan.js / close.js — the cooldown refund ════════════════

function ghFetchStub(status) {
  return async (url, opts) => {
    if (opts && opts.signal && opts.signal.aborted) throw Object.assign(new Error("aborted"), { name: "AbortError" });
    if (status === "abort") throw Object.assign(new Error("The operation was aborted"), { name: "AbortError" });
    if (status === "network") throw new TypeError("fetch failed");
    return { status, ok: status < 300, json: async () => ({}) };
  };
}

// What the site's own pages send (app.js SCAN button, journal.js close-all,
// stalled.js): a same-origin JSON POST. Every call below starts from this.
const SITE = "https://googy-boys-scanner.pages.dev";   // closing answers at no other address
const browserPost = (path, body, headers = {}) => new Request(SITE + path, {
  method: "POST",
  headers: { "Content-Type": "application/json", Origin: SITE, "Sec-Fetch-Site": "same-origin", ...headers },
  body: typeof body === "string" ? body : JSON.stringify(body),
});

// The password /api/close asks for (owner, 2026-12-25). Any word does here: the
// real one is a Cloudflare secret, and no example below is a guess at it.
const PASS = "open sesame";

/* A KV whose writes all throw: what Cloudflare does once the free daily write
 * quota (1,000) is spent. Reads still work. */
function quotaSpentKV(initial = {}) {
  const kv = fakeKV(initial);
  kv.put = async (k) => { kv.ops.push(["put-refused", k]); throw new Error("KV put() limit exceeded for the day."); };
  return kv;
}

const scanTests = async () => {
  suite("scan.js — a failed dispatch must not poison the cooldown");

  const load = (fetchImpl) => loadModule("scan.js", {
    strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
    sandboxExtra: { fetch: fetchImpl },
  });
  const call = (S, env, body = { market: "asx" }, headers) =>
    S.onRequestPost({ env, request: browserPost("/api/scan", body, headers) });

  await test("204 keeps the cooldown (the run IS running)", async () => {
    const kv = fakeKV();
    const S = load(ghFetchStub(204));
    const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 202);
    assert.ok(kv.store.has("ratelimit:scan:asx"), "cooldown must persist on success");
  });

  await test("a 401 (dead token) refunds the cooldown AND the daily slot", async () => {
    const kv = fakeKV();
    const S = load(ghFetchStub(401));
    const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 502);
    assert.ok(!kv.store.has("ratelimit:scan:asx"),
      "cooldown stuck after a failed dispatch — five minutes of 'it's still running' about nothing");
    const day = [...kv.store].find(([k]) => k.startsWith("ratelimit:scan:day:"));
    assert.equal(day && day[1], "0", "daily slot must be restored");
  });

  await test("after a failed dispatch the user can retry immediately", async () => {
    const kv = fakeKV();
    let status = 401;
    const S = load(async (u, o) => ghFetchStub(status)(u, o));
    await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    status = 204;                                        // token fixed / GitHub back
    const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 202, "retry after refund must dispatch, not 429");
  });

  await test("a network error refunds; nothing was dispatched", async () => {
    const kv = fakeKV();
    const S = load(ghFetchStub("network"));
    const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 502);
    assert.ok(!kv.store.has("ratelimit:scan:asx"));
  });

  await test("a TIMEOUT keeps the cooldown — the dispatch may have landed", async () => {
    const kv = fakeKV();
    const S = load(ghFetchStub("abort"));
    const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 504);
    assert.ok(kv.store.has("ratelimit:scan:asx"),
      "refunding a timeout invites a duplicate Actions run");
  });

  suite("scan.js — what it will not dispatch (REFINE200 #52 / #54 / #158)");

  await test("a missing, unparseable or unknown market is a 400, never a FULL scan", async () => {
    // It used to default to market=all: the cheapest junk POST bought the most
    // expensive run.
    for (const body of [{}, "not json", { market: "" }, { market: "bogus" }, { market: ["asx"] }]) {
      let hits = 0;
      const S = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
      const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }, body);
      assert.equal(r.status, 400, "accepted body " + JSON.stringify(body));
      assert.equal(hits, 0, "nothing may be dispatched for " + JSON.stringify(body));
    }
    const S = load(ghFetchStub(204));
    for (const m of ["asx", "nasdaq", "crypto", "all", " ASX "]) {
      const r = await call(S, { GH_DISPATCH_TOKEN: "t" }, { market: m });
      assert.equal(r.status, 202, m);
    }
  });

  await test("the deck's real request shape is accepted (app.js SCAN button)", async () => {
    // app.js posts {market: state.market} with Content-Type application/json,
    // same-origin; the browser adds Origin and Sec-Fetch-Site itself.
    const app = fs.readFileSync(path.join(__dirname, "..", "public", "js", "app.js"), "utf8");
    const i = app.indexOf('fetchT("/api/scan"');
    assert.ok(i > 0, "app.js no longer posts to /api/scan the way this test assumes");
    const call_ = app.slice(i, i + 300);
    assert.match(call_, /"Content-Type": "application\/json"/, "the SCAN button must send JSON");
    assert.match(call_, /JSON\.stringify\(\{ market: mkt \}\)/);
    const r = await call(load(ghFetchStub(204)), { GH_DISPATCH_TOKEN: "t" }, { market: "nasdaq" });
    assert.equal(r.status, 202);
  });

  await test("a cross-site browser POST is refused before anything else happens", async () => {
    for (const headers of [
      { Origin: "https://evil.example", "Sec-Fetch-Site": "cross-site" },
      { Origin: "https://evil.example", "Sec-Fetch-Site": "" },
      { "Sec-Fetch-Site": "cross-site", Origin: SITE },
      { "Sec-Fetch-Site": "same-site", Origin: "https://preview.x" },
      { Origin: "null", "Sec-Fetch-Site": "" },
    ]) {
      const kv = fakeKV();
      let hits = 0;
      const S = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
      const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv }, { market: "asx" }, headers);
      assert.equal(r.status, 403, JSON.stringify(headers));
      assert.equal(hits, 0);
      assert.equal(kv.writes("ratelimit:"), 0, "a refused request must not touch the limiter");
    }
  });

  await test("only JSON is accepted: a form post cannot reach the dispatcher", async () => {
    // An HTML form on another site can send only urlencoded, multipart or
    // text/plain, and no CORS preflight is needed for those -- so refusing
    // them is what stops a form-based forgery even if Origin were missing.
    const S = load(ghFetchStub(204));
    for (const ct of ["text/plain;charset=UTF-8", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", ""]) {
      const r = await call(S, { GH_DISPATCH_TOKEN: "t" }, { market: "asx" }, { "Content-Type": ct });
      assert.equal(r.status, 415, "content-type " + ct);
    }
    const ok = await call(S, { GH_DISPATCH_TOKEN: "t" }, { market: "asx" },
      { "Content-Type": "application/json; charset=utf-8" });
    assert.equal(ok.status, 202, "a charset parameter is still JSON");
  });

  await test("a request with no provenance headers is not a browser forgery and goes on to the limits", async () => {
    // Every current browser sends Origin on a POST; a request with neither
    // header comes from curl or a script, which can forge both anyway. That is
    // Cloudflare Access's job (REFINE200 #55), not this guard's.
    const r = await load(ghFetchStub(204)).onRequestPost({
      env: { GH_DISPATCH_TOKEN: "t" },
      request: new Request(SITE + "/api/scan", { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ market: "asx" }) }),
    });
    assert.equal(r.status, 202);
  });

  await test("a spent KV write quota FAILS CLOSED — 503, no dispatch (it used to switch both limits off)", async () => {
    // Measured before the fix: ten back-to-back POSTs, ten dispatched runs.
    let hits = 0;
    const S = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const kv = quotaSpentKV();
    for (let i = 0; i < 5; i++) {
      const r = await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
      assert.equal(r.status, 503);
      assert.match((await r.json()).message, /rate limiter is unavailable/);
    }
    assert.equal(hits, 0, "no scan may be dispatched while the limiter cannot record it");
  });

  await test("a KV READ failure also fails closed; an ABSENT binding still means no limiting", async () => {
    const S = load(ghFetchStub(204));
    const broken = { get: async () => { throw new Error("kv down"); }, put: async () => {}, delete: async () => {} };
    assert.equal((await call(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: broken })).status, 503);
    assert.equal((await call(S, { GH_DISPATCH_TOKEN: "t" })).status, 202,
      "no binding is a configuration choice, not something a caller can cause");
  });

  await test("a half-written limiter does not leave a stray cooldown behind", async () => {
    // The cooldown put lands, the daily-counter put is refused: the request is
    // refused, and the cooldown it wrote is taken back (best-effort) so it
    // does not block the owner's retry for five minutes about nothing.
    const kv = fakeKV();
    const put = kv.put.bind(kv);
    kv.put = async (k, v, o) => { if (k.startsWith("ratelimit:scan:day:")) throw new Error("quota"); return put(k, v, o); };
    const r = await call(load(ghFetchStub(204)), { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 503);
    assert.ok(!kv.store.has("ratelimit:scan:asx"));
  });

  await test("a token pasted with a BOM / newline dispatches, instead of 'Network error reaching GitHub'", async () => {
    // Headers refuses a BOM in `Bearer ${token}`; _dispatch.js read the throw
    // as a network failure, so the endpoint named the wrong cause (#164).
    let auth = null;
    const S = load(async (url, opts) => { auth = opts.headers.Authorization; return { status: 204, ok: true }; });
    const r = await call(S, { GH_DISPATCH_TOKEN: "\ufeffghp_abc\r\n" });
    assert.equal(r.status, 202);
    assert.equal(auth, "Bearer ghp_abc");
    const blank = await call(S, { GH_DISPATCH_TOKEN: " \ufeff\n" });
    assert.equal(blank.status, 503, "a whitespace-only secret is an unset one");
    assert.equal((await blank.json()).configured, false);
  });

  suite("close.js — same refund contract");

  // close.js logs every close the price band could not check; collected here
  // rather than printed, and asserted on below.
  const closeLogs = [];
  const loadC = (fetchImpl) => loadModule("close.js", {
    strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
    sandboxExtra: { fetch: fetchImpl, console: { ...console, log: (m) => closeLogs.push(String(m)) } },
  });
  const good = (sym, price = 4.2) => ({ symbol: sym, market: "asx", direction: "long", price });
  const callBatch = (S, env, closes, jt = "bot", headers) =>
    S.onRequestPost({ env: { CLOSE_PASSWORD: PASS, ...env },
      request: browserPost("/api/close", { journal_type: jt, password: PASS, closes }, headers) });
  const callC = (S, env) => callBatch(S, env, [good("WES", 71.5)]);

  await test("close: failed dispatch refunds the cooldown and the closes it counted", async () => {
    const kv = fakeKV();
    const S = loadC(ghFetchStub(403));
    const r = await callC(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
    assert.equal(r.status, 502);
    assert.ok(!kv.store.has("ratelimit:pwclose:batch"));
    const day = [...kv.store].find(([k]) => k.startsWith("ratelimit:pwclose:day:"));
    assert.equal(day && day[1], "0");
  });

  await test("close: success keeps it; timeout keeps it", async () => {
    for (const [status, want] of [[204, 202], ["abort", 504]]) {
      const kv = fakeKV();
      const S = loadC(ghFetchStub(status));
      const r = await callC(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv });
      assert.equal(r.status, want);
      assert.ok(kv.store.has("ratelimit:pwclose:batch"), `cooldown must persist on ${status}`);
    }
  });

  // ── the batch shape (2026-08-13): N closes, ONE dispatch, one Actions run ──
  suite("close.js — batch: N closes ride ONE dispatch");

  await test("batch: one GitHub dispatch regardless of N, entries re-serialised clean", async () => {
    const calls = [];
    const S = loadC((url, opts) => { calls.push({ url, opts }); return Promise.resolve(new Response(null, { status: 204 })); });
    // The first entry carries a hostile extra field ON PURPOSE: the mutation
    // this pin exists to catch is `entries.push({ ...c, ... })` — forwarding
    // the raw client object — and entries with only clean keys cannot see it.
    const poisoned = { ...good("AAA"), exit_date: "2026-01-01; rm -rf /", extra: { nested: true } };
    const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t" }, [poisoned, good("BBB"), good("CCC")]);
    assert.equal(r.status, 202);
    assert.equal(calls.length, 1, "a batch must cost exactly one Actions dispatch");
    const sent = JSON.parse(calls[0].opts.body);
    const batch = JSON.parse(sent.inputs.batch);
    assert.equal(batch.length, 3);
    // Only the four validated fields may ride — the raw client JSON never
    // reaches the workflow input.
    for (const e of batch) {
      assert.deepEqual(Object.keys(e).sort(), ["direction", "market", "price", "symbol"]);
    }
    assert.equal(sent.inputs.journal_type, "bot");
    assert.match(sent.inputs.symbol, /^AAA\+2$/, "the display symbol should read AAA+2");
  });

  await test("batch: bot-book only, and one bad entry rejects the WHOLE batch", async () => {
    const S = loadC(ghFetchStub(204));
    assert.equal((await callBatch(S, { GH_DISPATCH_TOKEN: "t" }, [good("AAA")], "swing")).status, 400,
      "a non-bot batch must be refused");
    for (const bad of [
      [good("AAA"), { ...good("BBB"), price: 0 }],
      [good("AAA"), { ...good("BBB"), market: "scalp" }],
      [good("AAA"), { ...good("BBB"), symbol: "b;rm -rf" }],
      [good("AAA"), good("AAA")],                       // duplicate
    ]) {
      const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t" }, bad);
      assert.equal(r.status, 400, "accepted: " + JSON.stringify(bad[1]));
    }
  });

  await test("batch: capped at 60 (a full book, owner 2026-09-27) and never empty", async () => {
    const S = loadC(ghFetchStub(204));
    const full = Array.from({ length: 60 }, (_, i) => good("S" + i));
    assert.equal((await callBatch(S, { GH_DISPATCH_TOKEN: "t" }, full)).status, 202,
      "a full 60-slot book must close in ONE run");
    const many = Array.from({ length: 61 }, (_, i) => good("S" + i));
    assert.equal((await callBatch(S, { GH_DISPATCH_TOKEN: "t" }, many)).status, 400);
    assert.equal((await callBatch(S, { GH_DISPATCH_TOKEN: "t" }, [])).status, 400);
  });

  await test("batch: the daily cap counts CLOSES, not requests (#53); refunded on failure", async () => {
    const kv = fakeKV();
    const S = loadC(ghFetchStub(204));
    const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv }, [good("AAA"), good("BBB"), good("CCC")]);
    assert.equal(r.status, 202);
    const dayKey = [...kv.store.keys()].find((k) => k.startsWith("ratelimit:pwclose:day:"));
    assert.equal(kv.store.get(dayKey), "3", "a 3-close batch is three closes against the day's 60");
    assert.ok(kv.store.has("ratelimit:pwclose:batch"), "the batch cooldown key is missing");
    // 58 already today: a 3-close batch would make 61 -- refused whole, nothing dispatched.
    let hits = 0;
    const S58 = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const kv58 = fakeKV({ [dayKey]: "58" });
    const over = await callBatch(S58, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv58 }, [good("AAA"), good("BBB"), good("CCC")]);
    assert.equal(over.status, 429);
    assert.match((await over.json()).message, /58 of 60 closes/);
    assert.equal(hits, 0);
    const two = await callBatch(S58, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv58 }, [good("AAA"), good("BBB")]);
    assert.equal(two.status, 202, "exactly reaching 60 is allowed");
    assert.equal(kv58.store.get(dayKey), "60");
    // Failed dispatch refunds both, same contract as before.
    const kv2 = fakeKV();
    const S2 = loadC(ghFetchStub(500));
    await callBatch(S2, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv2 }, [good("AAA")]);
    assert.ok(!kv2.store.has("ratelimit:pwclose:batch"), "failed dispatch must refund the batch cooldown");
  });

  suite("close.js — one shape, same-origin JSON, a sane exit price (REFINE200 #52 / #53 / #172)");

  await test("the retired single-close shape is refused — no route to the legacy journals is left", async () => {
    // Its callers (the manual journal's close modal, swing/scalp pages) went
    // 2026-09-21; it still routed to the swing/scalp journals.
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    for (const body of [
      { symbol: "WES", market: "asx", price: 71.5, journal_type: "bot" },
      { symbol: "WES", market: "", price: 71.5, journal_type: "swing" },
      { symbol: "BTC", market: "scalp", price: 1, journal_type: "scalp" },
    ]) {
      const r = await S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", CLOSE_PASSWORD: PASS },
        request: browserPost("/api/close", { ...body, password: PASS }) });
      assert.equal(r.status, 400, JSON.stringify(body));
    }
    assert.equal(hits, 0);
    const src = SRC("close.js");
    assert.ok(!/journal_type === "scalp"|"swing"/.test(src), "close.js still knows the legacy journal types");
  });

  await test("both browser callers post exactly the shape close.js accepts", async () => {
    for (const f of ["journal.js", "stalled.js"]) {
      const js = fs.readFileSync(path.join(__dirname, "..", "public", "js", f), "utf8");
      const i = js.indexOf('fetch("/api/close"');
      assert.ok(i > 0, f + " no longer posts to /api/close");
      const c = js.slice(i, i + 400);
      assert.match(c, /"Content-Type": "application\/json"/, f + " must send JSON");
      assert.match(c, /journal_type: "bot"/, f);
      assert.match(c, /password: pass/, f + " must send what was typed in the password box");
      assert.match(c, /closes:/, f + " must post the batch shape");
    }
  });

  await test("a cross-site or non-JSON close is refused and closes nothing", async () => {
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const env = { GH_DISPATCH_TOKEN: "t" };
    assert.equal((await callBatch(S, env, [good("AAA")], "bot",
      { Origin: "https://evil.example", "Sec-Fetch-Site": "cross-site" })).status, 403);
    assert.equal((await callBatch(S, env, [good("AAA")], "bot",
      { "Content-Type": "text/plain" })).status, 415);
    assert.equal(hits, 0);
  });

  // The published book the band reads: one open row per (market, symbol).
  const BOOK = { open: [
    { symbol: "AAA", market: "asx", direction: "long", last_mark: 4.0 },
    { symbol: "BBB", market: "asx", direction: "long", last_mark: 10 },
    { symbol: "NOMARK", market: "asx", direction: "long", last_mark: null },
  ] };
  const assets = (book) => ({
    fetch: async (req) => {
      assert.equal(new URL(req.url).pathname, "/data/vivek_bot_book.json");
      return typeof book === "number" ? new Response("x", { status: book }) : new Response(JSON.stringify(book));
    },
  });

  await test("an exit price far from the published last mark is refused (#53)", async () => {
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const env = { GH_DISPATCH_TOKEN: "t", ASSETS: assets(BOOK) };
    for (const px of [42, 1.9, 6.01]) {          // a stray digit, -52%, +50.25%
      const r = await callBatch(S, env, [good("AAA", px)]);
      assert.equal(r.status, 400, "accepted " + px + " against a mark of 4.0");
      assert.match((await r.json()).message, /AAA: exit price/);
    }
    assert.equal(hits, 0, "an off-band batch closes nothing at all");
    for (const px of [4.0, 2.0, 6.0, 4.37]) {     // the mark itself, and the band's edges
      assert.equal((await callBatch(S, env, [good("AAA", px), good("BBB", 10)])).status, 202, String(px));
    }
  });

  await test("every close is booked at the book's price AT THAT MOMENT, not at the one the page was painted with", async () => {
    // The quiet trades' strip was painted once, when the journal opened: in a tab
    // left open its buttons sent the prices of that hour, and they were booked.
    // (an earlier trade of the same share, closed, and what was paid, are not it)
    const book = { open: [...BOOK.open.map((p) => ({ ...p, entry: 3 })), { symbol: "AAA", market: "nasdaq", entry: 60, last_mark: 77.125 }, { symbol: "TINY", market: "crypto", last_mark: 4.1e-7 }],
      closed: [{ symbol: "AAA", market: "asx", last_mark: 2.2, exit_price: 2.2 }, { symbol: "NEWSYM", market: "asx", last_mark: 8 }] };
    const batch = [good("AAA", 5.5), good("BBB", 14.9), { ...good("AAA", 70), market: "nasdaq" }, { ...good("TINY", 5e-7), market: "crypto" }];
    const booked = async (assetsOf, list) => {
      const sent = [];
      const S = loadC(async (url, opts) => { sent.push(JSON.parse(opts.body)); return ghFetchStub(204)(url, opts); });
      const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t", ASSETS: assetsOf }, list);
      assert.equal(r.status, 202);
      assert.equal(sent[0].inputs.price, JSON.parse(sent[0].inputs.batch)[0].price, "the form's own price box shows the same");
      return JSON.parse(sent[0].inputs.batch).map((e) => `${e.market}:${e.symbol} ${Number(e.price)}`);
    };
    assert.deepEqual(await booked(assets(book), batch), ["asx:AAA 4", "asx:BBB 10", "nasdaq:AAA 77.125", "crypto:TINY 4.1e-7"]);
    // ... and as sent where the book has no price to give, or cannot be read
    assert.deepEqual(await booked(assets(book), [good("NOMARK", 5), good("NEWSYM", 999), good("BBB", 9)]), ["asx:NOMARK 5", "asx:NEWSYM 999", "asx:BBB 10"]);
    for (const a of [assets(404), undefined]) assert.deepEqual(await booked(a, [good("AAA", 5.5)]), ["asx:AAA 5.5"]);
  });

  await test("one off-band entry refuses the whole batch", async () => {
    const S = loadC(ghFetchStub(204));
    const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t", ASSETS: assets(BOOK) },
      [good("AAA", 4.0), good("BBB", 100)]);
    assert.equal(r.status, 400);
    assert.match((await r.json()).message, /^BBB:/);
  });

  await test("what the book cannot vouch for passes: no row, no mark, or no readable book", async () => {
    // The workflow's own --close refuses a position that is not open; blocking
    // a real close because a static asset hiccuped would be the worse failure.
    const S = loadC(ghFetchStub(204));
    for (const a of [assets(BOOK), assets(404), assets({ nope: 1 }), undefined]) {
      closeLogs.length = 0;
      const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t", ASSETS: a },
        [good("NEWSYM", 999), good("NOMARK", 5)]);
      assert.equal(r.status, 202);
      assert.ok(closeLogs.some((m) => /NOT taken from the book/.test(m)), "a close at an unchecked price must leave a log line");
    }
  });

  await test("close: a spent KV write quota FAILS CLOSED", async () => {
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const r = await callBatch(S, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: quotaSpentKV() }, [good("AAA")]);
    assert.equal(r.status, 503);
    assert.match((await r.json()).message, /close_position\.yml/, "the refusal names the way round it");
    assert.equal(hits, 0);
  });
};

// ═════════ the password on every close (owner, 2026-12-25) ═══════════════════
const passwordTests = async () => {
  suite("close.js — the password: no word, no close, and it goes nowhere");

  const said = [];                                   // whatever the endpoint logs
  /* One POST. `typed` is what the box held (NONE = the page sent none, as every
   * page loaded before the password did); `sent` collects the dispatches; `at`
   * is the address it was posted to, `kv` the store it finds. */
  const NONE = Symbol("no password in the body");
  async function post(typed, { env = {}, body, headers, github = 204, at = SITE, kv = fakeKV() } = {}) {
    const sent = [];
    const S = loadModule("close.js", {
      strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
      sandboxExtra: { console: { ...console, log: (m) => said.push(String(m)) },
        fetch: async (url, opts) => { sent.push(JSON.parse(opts.body)); return ghFetchStub(github)(url, opts); } },
    });
    const send = body !== undefined ? body : { journal_type: "bot", closes: [{ symbol: "WES", market: "asx", direction: "long", price: 71.5 }] };
    if (typed !== NONE && send && typeof send === "object") send.password = typed;
    const res = await S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv, CLOSE_PASSWORD: PASS, ...env },
      request: new Request(at + "/api/close", { method: "POST", body: typeof send === "string" ? send : JSON.stringify(send),
        headers: { "Content-Type": "application/json", Origin: at, "Sec-Fetch-Site": "same-origin", ...headers } }) });
    return { status: res.status, body: await res.json(), sent, kv };
  }
  const limiter = (kv) => kv.ops.filter(([, k]) => k.startsWith("ratelimit:"));

  await test("the right word closes; blanks around it, typed or pasted into Cloudflare, do not matter", async () => {
    for (const [typed, stored] of [[PASS, PASS], [` ${PASS} `, PASS], [PASS, `\ufeff${PASS}\r\n`]]) {
      const r = await post(typed, { env: { CLOSE_PASSWORD: stored } });
      assert.equal(r.status, 202, JSON.stringify([typed, stored]));
      assert.equal(r.sent.length, 1);
    }
  });

  await test("a wrong word is refused with nothing sent, nothing counted, and says so", async () => {
    for (const typed of ["not it", PASS.slice(0, -1), PASS + "x", PASS.toUpperCase(), PASS.split("").reverse().join("")]) {
      const r = await post(typed);
      assert.equal(r.status, 403, typed);
      assert.deepEqual(r.body, { ok: false, wrong_password: true, message: "That is not the password, so nothing was closed. Type it again, or ask Claude for a new one if it is forgotten." });
      assert.equal(r.sent.length, 0);
      assert.deepEqual(limiter(r.kv), [], "a wrong word may not touch the cooldown or the day's count");
      assert.equal(r.kv.writes(), 1, "the access log's one marker an hour, and no more");
    }
  });

  await test("no word at all (a page loaded before the password) says what to do; anything but text is no word", async () => {
    for (const typed of [NONE, "", "   ", "\ufeff", null, true, 0, 7, [PASS], { 0: PASS }]) {
      const r = await post(typed);
      assert.equal(r.status, 403, String(typed && typed.toString()));
      assert.match(r.body.message, /^Closing trades needs the password, so nothing was closed\. Reload this page .* private window\.$/);
      assert.equal(r.sent.length, 0);
    }
  });

  await test("with NO password set on Cloudflare nobody closes anything, whatever they type", async () => {
    for (const stored of [undefined, "", "  \ufeff\n"]) for (const typed of [NONE, "", "undefined", "null", PASS, " "]) {
      const r = await post(typed, { env: { CLOSE_PASSWORD: stored } });
      assert.equal(r.status, 503, JSON.stringify([String(stored), String(typed && typed.toString())]));
      assert.match(r.body.message, /^No password has been set .* nothing was closed\. Ask Claude .* GitHub: Actions, Close position \(manual\)\.$/);
      assert.equal(r.sent.length, 0);
      assert.deepEqual(limiter(r.kv), []);
    }
  });

  await test("it is asked before what to close is looked at: a guesser learns nothing from the rest of the request", async () => {
    for (const body of [{ journal_type: "swing", closes: [] }, { closes: "x" }, {}, [], '"text"', 5, null]) {
      const r = await post("wrong", { body, env: { GH_DISPATCH_TOKEN: "" } });
      assert.equal(r.status, 403, JSON.stringify(body));
    }
    // ... and the right word is told exactly what is wrong with the request, as before
    assert.equal((await post(PASS, { body: { journal_type: "bot", closes: [] } })).status, 400);
    assert.equal((await post(PASS, { env: { GH_DISPATCH_TOKEN: "" } })).status, 503);
  });

  await test("the right word does not open the door to another site, or to a form", async () => {
    assert.equal((await post(PASS, { headers: { Origin: "https://evil.example", "Sec-Fetch-Site": "cross-site" } })).status, 403);
    assert.equal((await post(PASS, { headers: { "Content-Type": "text/plain" } })).status, 415);
  });

  await test("an old copy of the site closes nothing, whatever word it was built with: this answers at one address", async () => {
    // Cloudflare keeps every past deploy, with the settings of its day: after he
    // has changed the word, a copy made before that would still take the old one.
    for (const at of ["https://0a1b2c3d.googy-boys-scanner.pages.dev", "https://claude-some-branch.googy-boys-scanner.pages.dev", "https://evil.example"]) {
      for (const typed of [PASS, "not it", NONE]) {
        const r = await post(typed, { at });
        assert.deepEqual([r.status, r.sent.length, limiter(r.kv).length], [403, 0, 0], at);
        assert.equal(r.body.message, "This is an old copy of the site, so nothing was closed. Open https://googy-boys-scanner.pages.dev/journal instead.");
        assert.ok(!r.body.wrong_password, "it must not say whether the word was right");
      }
    }
  });

  await test("a stranger at an older copy's button cannot take the owner's minute, his day, or make his close a repeat", async () => {
    // Those copies share this KV and write the old key names.
    const day = new Date().toISOString().slice(0, 10);
    const kv = fakeKV({ "ratelimit:close:batch": "x", "ratelimit:close:last": "asx:WES",
      [`ratelimit:close:day:asx:${day}`]: "60", [`ratelimit:close:day:nasdaq:${day}`]: "60" });
    assert.equal((await post(PASS, { kv })).status, 202);
    const code = SRC("close.js").split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
    assert.ok(!/ratelimit:close:/.test(code), "close.js went back to a key the old copies write");
  });

  await test("neither the word typed nor the word stored reaches GitHub, the access log, an answer or a console line", async () => {
    said.length = 0;
    for (const [typed, want] of [[PASS, 202], ["my other secret", 403], [PASS, 502]]) {
      const r = await post(typed, { github: want === 502 ? 500 : 204 });
      assert.equal(r.status, want);
      const all = JSON.stringify([r.body, r.sent, [...r.kv.store], r.kv.ops, said]);
      for (const word of [PASS, "my other secret"]) assert.ok(!all.includes(word), `${want}: the password leaked: ${all}`);
    }
  });

  await test("the close it sends carries the word close_position.yml insists on, which the site's old copies cannot send", async () => {
    const { sent } = await post(PASS);
    assert.equal(sent[0].inputs.confirm, "CLOSE");
    // held to the workflow itself by tests/test_close_password.py
    assert.deepEqual(Object.keys(sent[0].inputs).sort(),
      ["batch", "confirm", "direction", "exit_date", "journal_type", "market", "price", "symbol"]);
  });

  await test("the word is compared in constant time, and this file never types one", () => {
    const code = SRC("close.js").split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
    assert.match(code, /if \(secretEquals\(said, password\)\) return null;/);
    assert.ok(!/password\s*(===|!==|==|!=)|(===|!==|==|!=)\s*password\b/.test(code), "a plain comparison of the password");
    assert.ok(!/CLOSE_PASSWORD\s*(\|\||\?\?)/.test(code), "a fallback password: the word would stand in a public file");
  });
};

// ═════════════ secrets: every Cloudflare secret is read clean (#164) ═════════
const secretTests = async () => {
  suite("_secrets.js — the trim is config.clean_secret's, and nothing reads a secret raw");

  const S = (() => {
    const sandbox = { String };
    vm.createContext(sandbox);
    vm.runInContext(STRIP_EXPORTS(SRC("_secrets.js")) + "\n;this.cleanSecret = cleanSecret;", sandbox);
    return sandbox;
  })();
  await test("ends are trimmed of whitespace, BOM and zero-width marks; the interior never", () => {
    assert.equal(S.cleanSecret("\ufeff ghp_a b\u200b\r\n"), "ghp_a b");
    assert.equal(S.cleanSecret("\u200e\u200f\u200c\u200dx\t"), "x");
    assert.equal(S.cleanSecret(undefined), "");
    assert.equal(S.cleanSecret(null), "");
    assert.equal(S.cleanSecret("a\ufeffb"), "a\ufeffb", "interior characters are never touched");
  });

  await test("the trim set is scanner/config.py clean_secret's, character for character", () => {
    const py = fs.readFileSync(path.join(__dirname, "..", "scanner", "config.py"), "utf8");
    const m = /def clean_secret[\s\S]*?\.strip\(\s*"([^"]*)"\)/.exec(py);
    assert.ok(m, "config.clean_secret no longer ends in .strip(\"...\")");
    const js = /export const SECRET_TRIM = "([^"]*)";/.exec(SRC("_secrets.js"));
    assert.ok(js, "_secrets.js no longer declares SECRET_TRIM as one string literal");
    assert.equal(js[1], m[1], "the Python and JS trim sets differ");
  });

  await test("no endpoint reads a Cloudflare secret raw", () => {
    const SECRET = /env\.(GH_DISPATCH_TOKEN|MORNING_PLAYS_TRIGGER_SECRET|EODHD_API_TOKEN|CLOSE_PASSWORD)\b/;
    let reads = 0;
    for (const f of fs.readdirSync(path.join(__dirname, "..", "functions", "api"))) {
      if (!f.endsWith(".js")) continue;
      for (const line of SRC(f).split("\n")) {
        if (/^\s*(\*|\/\*|\/\/)/.test(line)) continue;              // comment lines
        let code = line.replace(/\/\/.*$/, "");
        if (!SECRET.test(code)) continue;
        reads++;
        // Allowed: the argument of cleanSecret(...), and a presence test on
        // the way to one (price.js: `ctx.env && ctx.env.X ? cleanSecret(...)`).
        code = code.replace(/(?:ctx\.)?env && (?:ctx\.)?env\.[A-Z_]+ \? (?=cleanSecret)/g, "")
                   .replace(/cleanSecret\((?:ctx\.)?env\.[A-Z_]+\)/g, "");
        assert.ok(!SECRET.test(code), `${f}: a secret is read without cleanSecret: ${line.trim()}`);
      }
    }
    assert.ok(reads >= 6, "the scan found too few secret reads to mean anything: " + reads);
  });
};

// (3. tick.js — the cloud stop/target watcher — went the same day, with the
//  manual positions it was the only reader of.)

// ═════════ 4. heartbeat.js — the self-heal leg, and what it must NOT do ══════
//
// Added 2026-08-04, the day GitHub's cron scheduler dropped fires across three
// workflows at once and the ASX session went 3h39m unscanned during a live
// pre-registered cycle. Every backstop in this repo is itself a cron, so all of
// them were dropped by the same outage — adding a fourth cron could not have
// helped. /api/heartbeat is the uncorrelated leg: an EXTERNAL monitor pings it
// and it dispatches a scan when one is overdue.
//
// It lives in this file rather than its own because it is a
// state-touching Pages Function and it inherits scan.js's refund contract
// verbatim — the two belong where they can be read against each other.

const hbTests = async () => {
  suite("heartbeat.js — heal when overdue, and never page on success");

  // Both exports must be stripped. `onRequestGet` is a function DECLARATION, so
  // the vm puts it on the sandbox by itself; `onRequestHead` is a `const`, which
  // lives in a lexical environment the test can never reach — hence the
  // globalThis form (same reason the scan.js / close.js loaders above use it).
  const load = (fetchImpl) => loadModule("heartbeat.js", {
    strip: [[/export async function onRequestGet/, "async function onRequestGet"],
            [/export const onRequestHead/, "globalThis.onRequestHead"]],
    sandboxExtra: { fetch: fetchImpl },
  });
  const minsAgo = (m) => new Date(Date.now() - m * 6e4).toISOString();
  // book: an object to serve as vivek_bot_book.json, or a number = HTTP status.
  const envFor = (book, extra) => ({
    ASSETS: {
      fetch: async () => (typeof book === "number"
        ? new Response("err", { status: book })
        : new Response(JSON.stringify(book), { status: 200 })),
    },
    ...extra,
  });
  const call = (H, env, qs) => H.onRequestGet({
    env, request: new Request("https://x/api/heartbeat" + (qs || "")),
  });
  const FRESH = { updated_at: minsAgo(10) };
  const STALE = { updated_at: minsAgo(200) };

  await test("a SUCCESSFUL HEAL returns 200 — an alarm that fires on success gets muted", async () => {
    const H = load(ghFetchStub(204));
    const r = await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }));
    const b = await r.json();
    assert.equal(r.status, 200, "stale is the condition this exists to FIX, not a fault to report");
    assert.equal(b.action, "dispatched");
    assert.equal(b.healthy, false, "it still records that the book WAS stale");
  });

  await test("a fresh book dispatches NOTHING", async () => {
    let hits = 0;
    const H = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const r = await call(H, envFor(FRESH, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }));
    assert.equal(r.status, 200);
    assert.equal((await r.json()).action, "none");
    assert.equal(hits, 0, "a healthy pipeline must never be dispatched at");
  });

  await test("an unreadable stamp FAILS LOUD — 503, and no dispatch", async () => {
    // Reading it as stale would dispatch a scan on every probe, for ever, off
    // one corrupt file; reading it as fresh hides the outage. Neither.
    let hits = 0;
    const H = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const r = await call(H, envFor({ updated_at: "not-a-date" },
      { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }));
    assert.equal(r.status, 503);
    assert.ok(/updated_at/.test((await r.json()).error));
    assert.equal(hits, 0);
  });

  await test("an unreadable asset is 503, not a heal", async () => {
    const H = load(ghFetchStub(204));
    const r = await call(H, envFor(404, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }));
    assert.equal(r.status, 503);
  });

  await test("stale with no token is 503 — a disarmed healer nothing else can see", async () => {
    const H = load(ghFetchStub(204));
    const r = await call(H, envFor(STALE, { JOURNAL_KV: fakeKV() }));
    assert.equal(r.status, 503);
    assert.equal((await r.json()).action, "cannot_heal");
  });

  await test("a FRESH book with no token stays green — an unarmed healer only matters once needed", async () => {
    const H = load(ghFetchStub(204));
    const r = await call(H, envFor(FRESH, { JOURNAL_KV: fakeKV() }));
    assert.equal(r.status, 200);
  });

  await test("the 5-minute cooldown key is SHARED with /api/scan", async () => {
    // Load-bearing: a manual SCAN and a heal must never dispatch the same run
    // twice. The key below is exactly what scan.js writes.
    let hits = 0;
    const H = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const kv = fakeKV({ "ratelimit:scan:all": "1" });
    const r = await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv }));
    assert.equal(r.status, 200, "a heal already in flight is the system working");
    assert.equal((await r.json()).action, "cooling_down");
    assert.equal(hits, 0);
  });

  await test("the DAILY cap key is NOT shared — the healer cannot eat the SCAN button", async () => {
    const H = load(ghFetchStub(204));
    const kv = fakeKV();
    await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv }));
    const keys = [...kv.store.keys()];
    assert.ok(keys.some((k) => k.startsWith("ratelimit:heal:day:")), JSON.stringify(keys));
    assert.ok(!keys.some((k) => k.startsWith("ratelimit:scan:day:")),
      "a shared daily budget lets an automated healer starve the owner's manual SCAN on exactly the day he reaches for it");
  });

  await test("hitting the heal cap while STILL stale is 503 — a runaway healer is worse than a stopped one", async () => {
    let hits = 0;
    const H = load(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const day = new Date().toISOString().slice(0, 10);
    const kv = fakeKV({ ["ratelimit:heal:day:all:" + day]: "30" });
    const r = await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv }));
    assert.equal(r.status, 503);
    assert.equal((await r.json()).action, "heal_cap_reached");
    assert.equal(hits, 0);
  });

  await test("a 401 refunds the cooldown and never echoes GitHub's body", async () => {
    const H = load(ghFetchStub(401));
    const kv = fakeKV();
    const r = await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t0ken", JOURNAL_KV: kv }));
    const b = await r.json();
    assert.equal(r.status, 503);
    assert.equal(b.action, "dispatch_failed");
    assert.ok(/GH_DISPATCH_TOKEN/.test(b.error), b.error);
    assert.ok(!/t0ken/.test(JSON.stringify(b)), "the token must never reach the caller");
    assert.ok(!kv.store.has("ratelimit:scan:all"),
      "nothing was dispatched — the retry must not be blocked for five minutes");
  });

  await test("a network error refunds; a TIMEOUT deliberately does not", async () => {
    const kvNet = fakeKV();
    let r = await call(load(ghFetchStub("network")),
      envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kvNet }));
    assert.equal((await r.json()).action, "dispatch_error");
    assert.ok(!kvNet.store.has("ratelimit:scan:all"), "a clean failure dispatched nothing");

    const kvAbort = fakeKV();
    r = await call(load(ghFetchStub("abort")),
      envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kvAbort }));
    assert.equal((await r.json()).action, "dispatch_timeout");
    assert.ok(kvAbort.store.has("ratelimit:scan:all"),
      "on timeout the dispatch MAY have landed — a duplicate scan costs more than a five-minute wait");
  });

  await test("the cooldown is written BEFORE the dispatch, closing the double-fire race", async () => {
    const kv = fakeKV();
    let seen = null;
    const H = load(async () => {
      seen = kv.store.get("ratelimit:scan:all");
      return { status: 204, ok: true, json: async () => ({}) };
    });
    await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv }));
    assert.equal(seen, "1", "a concurrent probe mid-dispatch must already see the cooldown");
  });

  await test("stale_min: the 90-minute default, and never below the market's floor (#159)", async () => {
    // A caller could declare an hourly-refreshed market overdue every few
    // minutes and force ~30 scans a day on a healthy pipeline. The floors are
    // the smallest values the real cron-job.org jobs use.
    const H = load(ghFetchStub(204));
    // One fresh asset that answers for the combined book and every sidecar.
    const BOTH = { updated_at: minsAgo(10), generated_at: minsAgo(10) };
    const env = () => envFor(BOTH, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() });
    const at = async (qs) => (await (await call(H, env(), qs)).json()).stale_min;
    assert.equal(await at(""), 90);
    assert.equal(await at("?stale_min=junk"), 90);
    assert.equal(await at("?stale_min=9999"), 90);
    assert.equal(await at("?stale_min=1"), 90, "market=all reads the combined book; its floor is the default");
    assert.equal(await at("?stale_min=45"), 90);
    assert.equal(await at("?stale_min=120"), 120);
    // The values the live jobs send pass through untouched.
    assert.equal(await at("?market=asx&stale_min=15"), 15, "the 16:40 ASX close job");
    assert.equal(await at("?market=asx&stale_min=40"), 40, "the 17:20 close probe");
    assert.equal(await at("?market=nasdaq&stale_min=15"), 15);
    assert.equal(await at("?market=crypto&stale_min=45"), 45, "the hourly crypto job");
    // Anything lower is raised to the floor, never obeyed.
    assert.equal(await at("?market=asx&stale_min=1"), 15);
    assert.equal(await at("?market=crypto&stale_min=15"), 45);
  });

  await test("a 24h prober on a healthy hourly market forces at most one heal an hour", async () => {
    // The finding, replayed: crypto's sidecar is re-stamped at :22 every hour,
    // on time, and a caller probes ?market=crypto&stale_min=15 every 5 minutes
    // for a day. Before the floor that was 34 dispatches (about two an hour,
    // spaced only by the 25-minute heal window). With the floor a heal needs
    // the data 45+ minutes old -- the hourly job's own threshold -- so the
    // prober can only get in ahead of a heal the job would make anyway.
    const H = load(ghFetchStub(204));
    const t0 = Date.UTC(2026, 9, 14, 0, 0, 0);
    let now = t0;
    const store = new Map();                      // key -> [value, expiresAt]
    const kv = {
      async get(k) { const e = store.get(k); return e && e[1] > now ? e[0] : null; },
      async put(k, v, o) { store.set(k, [String(v), now + ((o && o.expirationTtl) || 1e9) * 1000]); },
      async delete(k) { store.delete(k); },
    };
    const realNow = Date.now;
    Date.now = () => now;
    const healsByHour = new Map();
    try {
      for (let m = 0; m < 24 * 60; m += 5) {
        now = t0 + m * 6e4;
        const lastCommit = t0 + (Math.floor((m - 22) / 60) * 60 + 22) * 6e4;
        const r = await H.onRequestGet({
          env: { ASSETS: { fetch: async () => new Response(JSON.stringify({ generated_at: new Date(lastCommit).toISOString() })) },
                 GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv },
          request: new Request("https://x/api/heartbeat?market=crypto&stale_min=15"),
        });
        const b = await r.json();
        if (b.action === "dispatched") {
          assert.ok(b.age_min > 45, `healed a ${b.age_min}-minute-old market`);
          healsByHour.set(Math.floor(m / 60), (healsByHour.get(Math.floor(m / 60)) || 0) + 1);
        }
      }
    } finally { Date.now = realNow; }
    const total = [...healsByHour.values()].reduce((a, b) => a + b, 0);
    assert.ok(total <= 24, `${total} forced heals in a day`);
    assert.ok(Math.max(...healsByHour.values()) <= 1, "more than one forced heal in an hour");
  });

  await test("answers are never cached and always carry the age they decided on", async () => {
    const H = load(ghFetchStub(204));
    const r = await call(H, envFor(STALE, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }));
    assert.equal(r.headers.get("Cache-Control"), "no-store");
    assert.ok((await r.json()).age_min > 90);
  });

  await test("HEAD is answered, not 404'd — the trap that silently disarmed the whole loop", async () => {
    // Cloudflare Pages sends a method with NO handler onward to the static
    // assets; nothing is served at /api/heartbeat, so an unhandled HEAD is a
    // 404 and the handler never runs. UptimeRobot's current dashboard defaults
    // NEW monitors to HEAD, so the first armed heartbeat monitor reported DOWN
    // for its entire life against a healthy endpoint while the healer executed
    // zero times (2026-08-07). Both dashboards looked armed; nothing was
    // connected. Verified live: HEAD -> 404, GET -> 200, same URL, same minute.
    const H = load(ghFetchStub(204));
    assert.equal(typeof H.onRequestHead, "function",
      "no onRequestHead export — every HEAD probe 404s before reaching the healer");
    assert.equal(H.onRequestHead, H.onRequestGet,
      "HEAD must do the same work and return the same status; the runtime drops the body");
    const r = await H.onRequestHead({
      env: envFor(FRESH, { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: fakeKV() }),
      request: new Request("https://x/api/heartbeat"),
    });
    assert.equal(r.status, 200);
  });

  await test("the ALARM answers HEAD too — same trap, worse blast radius", async () => {
    // /api/health was not broken (its monitor predates the HEAD default and
    // sends GET) and is fixed anyway: it is the last thing still speaking when
    // GitHub's scheduler dies. Recreate that monitor, or let UptimeRobot
    // migrate its default, and the alarm goes permanently red against a healthy
    // pipeline until somebody reads a 404 carefully.
    const HL = loadModule("health.js", {
      strip: [[/export async function onRequestGet/, "async function onRequestGet"],
              [/export const onRequestHead/, "globalThis.onRequestHead"]],
    });
    assert.equal(typeof HL.onRequestHead, "function", "health.js must answer HEAD");
    assert.equal(HL.onRequestHead, HL.onRequestGet);
  });

  await test("the two decisions most likely to be 'tidied away' keep their reasoning in the source", async () => {
    // The tempting future edits are "surely stale should be RED" and "surely
    // this should need a secret". Both are wrong here for reasons that only
    // exist in the comments, so the comments are load-bearing.
    const src = SRC("heartbeat.js");
    assert.ok(/RETURNS 200 WHEN IT HEALS/.test(src), "the 200-on-heal rationale was deleted");
    assert.ok(/alarm that fires on success/.test(src));
    assert.ok(/UNAUTHENTICATED BY CONSTRUCTION/.test(src),
      "if this ever grows a secret it must be a decision, not a drift");
  });
};

// ═══════ the dispatch token's expiry, noted off GitHub's answer (NEXT100 #12) ═════
const tokenTests = async () => {
  suite("_token_expiry.js — GH_DISPATCH_TOKEN's expiry, read off each dispatch, written only on change");

  // The helper alone, and the transport with it (exactly as _dispatch.js
  // imports it), each in its own realm.
  const T = (() => {
    const sandbox = { String, Number, Date, Math };
    vm.createContext(sandbox);
    vm.runInContext(STRIP_EXPORTS(SRC("_token_expiry.js")) +
      "\n;this.parse = parseTokenExpiry; this.note = noteTokenExpiry; this.of = tokenExpiryOf;" +
      " this.KEY = TOKEN_EXPIRY_KEY; this.HEADER = TOKEN_EXPIRY_HEADER;", sandbox);
    return sandbox;
  })();
  const transport = (fetchImpl) => {
    const sandbox = { String, Number, Date, Math, JSON, AbortController, setTimeout, clearTimeout, fetch: fetchImpl };
    vm.createContext(sandbox);
    vm.runInContext(DISPATCH_HELPER + "\n;this.dispatch = dispatchWorkflow;", sandbox);
    return sandbox.dispatch;
  };
  const ghAnswer = (status, expiry) => async () => new Response(status === 204 ? null : "{}", {
    status, headers: expiry === undefined ? {} : { "github-authentication-token-expiration": expiry },
  });
  const brokenKV = () => {
    const kv = fakeKV();
    kv.get = async () => { throw new Error("KV down"); };
    kv.put = async () => { throw new Error("KV put() limit exceeded for the day."); };
    kv.delete = async () => { throw new Error("KV down"); };
    return kv;
  };

  await test("GitHub's header parses robustly to one ISO instant; anything else is null", () => {
    const Z = "2027-01-31T00:00:00Z";
    for (const raw of ["2027-01-31 00:00:00 UTC", "2027-01-31T00:00:00Z", "2027-01-31 00:00:00 +0000",
                       "2027-01-31 10:00:00 +1000", "2027-01-31 10:00:00 +10:00", "2027-01-30 19:00:00 -0500",
                       "2027-01-31", "  2027-01-31 00:00:00 utc ", "2027-01-31 00:00:00", "2027-01-31T00:00:00.000Z"]) {
      assert.equal(T.parse(raw), Z, raw);
    }
    assert.equal(T.parse("2026-12-05 13:45:09 UTC"), "2026-12-05T13:45:09Z");
    for (const bad of [null, undefined, "", "soon", "2027-02-31 00:00:00 UTC", "2027-13-01", "2027-01-31 25:00:00 UTC",
                       "2027-01-31 00:00:00 +1500", "31/01/2027", "2027-01-31 00:00:00 PST"]) {
      assert.equal(T.parse(bad), null, String(bad));
    }
    assert.equal(T.KEY, "gh_token_expiry");
    assert.equal(T.HEADER, "github-authentication-token-expiration", "Headers.get is case-insensitive; the name is GitHub's");
  });

  await test("read first, write only when the date CHANGES — a steady token costs no writes", async () => {
    const kv = fakeKV();
    const h = new Headers({ "github-authentication-token-expiration": "2027-01-31 00:00:00 UTC" });
    await T.note(kv, h, 204);
    await T.note(kv, h, 204);
    await T.note(kv, h, 422);                 // a refusal still carries the header
    assert.equal(kv.store.get("gh_token_expiry"), "2027-01-31T00:00:00Z");
    assert.equal(kv.writes("gh_token_expiry"), 1, "three answers, one date, ONE write");
    await T.note(kv, new Headers({ "github-authentication-token-expiration": "2027-07-31 00:00:00 UTC" }), 204);
    assert.equal(kv.store.get("gh_token_expiry"), "2027-07-31T00:00:00Z", "a renewed token's date replaces the old");
    assert.equal(kv.writes("gh_token_expiry"), 2);
  });

  await test("an accepted dispatch with NO header forgets the old date; a refusal or a bad header keeps it", async () => {
    const kv = fakeKV({ gh_token_expiry: "2027-01-31T00:00:00Z" });
    await T.note(kv, new Headers({ "github-authentication-token-expiration": "whenever" }), 204);
    await T.note(kv, new Headers(), 401);     // a dead token says nothing about its date
    assert.equal(kv.store.get("gh_token_expiry"), "2027-01-31T00:00:00Z");
    await T.note(kv, new Headers(), 204);     // the token in use does not expire
    assert.ok(!kv.store.has("gh_token_expiry"), "a replaced, non-expiring token must not keep warning");
    const empty = fakeKV();
    await T.note(empty, new Headers(), 204);
    assert.equal(empty.ops.filter(([op]) => op !== "get").length, 0, "nothing stored, nothing to forget: no write");
  });

  await test("no KV, no headers, or a KV that throws on everything: it resolves, silently", async () => {
    const h = new Headers({ "github-authentication-token-expiration": "2027-01-31 00:00:00 UTC" });
    await T.note(undefined, h, 204);
    await T.note(fakeKV(), undefined, 204);
    await T.note(fakeKV(), {}, 204);
    await T.note(brokenKV(), h, 204);
    // (JSON round trip: the answer is built in the helper's own realm.)
    assert.deepEqual(JSON.parse(JSON.stringify(await T.of(brokenKV(), Date.now()))),
      { token_expires: null, token_days_left: null, kv_read_ok: false },
      "a KV that throws reads as kv_read_ok:false (audit A11), never as a token date");
  });

  await test("a spent WRITE quota (get answers, put throws) is reported as a READ probe, never as KV ok (A11)", async () => {
    const kv = fakeKV();
    kv.put = async () => { throw new Error("KV put() limit exceeded for the day."); };
    const got = JSON.parse(JSON.stringify(await T.of(kv, Date.now())));
    assert.deepEqual(got, { token_expires: null, token_days_left: null, kv_read_ok: true },
      "the read answered, so reads are ok -- and that is ALL it may claim");
    assert.ok(!("kv_ok" in got), "health must not carry a combined kv_ok it never probed (writes)");
    assert.ok(!kv.ops.some((o) => o[0] === "put"), "health spends no canary write");
  });

  await test("the transport notes it off every answer and the dispatch result is untouched", async () => {
    const kv = fakeKV();
    const D = transport(ghAnswer(204, "2027-01-31 00:00:00 UTC"));
    const r = await D({ token: "ghp_SECRET_TOKEN", repo: "o/r", workflow: "scan.yml", ref: "main", inputs: {}, kv });
    assert.deepEqual(JSON.parse(JSON.stringify(r)), { ok: true });
    assert.equal(kv.store.get("gh_token_expiry"), "2027-01-31T00:00:00Z");
    assert.ok(![...kv.store.values()].some((v) => String(v).includes("ghp_SECRET_TOKEN")), "the token reached KV");
    let refunded = 0;
    const r401 = await transport(ghAnswer(401))({ token: "t", repo: "o/r", workflow: "w", ref: "main", inputs: {},
      kv, refund: async () => { refunded++; } });
    assert.equal(r401.status, 401);
    assert.equal(refunded, 1, "a refusal still refunds");
    assert.equal(kv.store.get("gh_token_expiry"), "2027-01-31T00:00:00Z", "a 401 without a header keeps the date");
  });

  await test("a broken KV can never turn a landed dispatch into a refunded 'network error'", async () => {
    let refunded = 0;
    const r = await transport(ghAnswer(204, "2027-01-31 00:00:00 UTC"))({
      token: "t", repo: "o/r", workflow: "w", ref: "main", inputs: {}, kv: brokenKV(),
      refund: async () => { refunded++; } });
    assert.equal(r.ok, true);
    assert.equal(refunded, 0, "the cooldown of a dispatch that landed was refunded");
  });

  await test("a real endpoint records it end to end (scan.js, the SCAN button)", async () => {
    const kv = fakeKV();
    const S = loadModule("scan.js", {
      strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
      sandboxExtra: { fetch: ghAnswer(204, "2027-03-01 12:00:00 UTC"), Headers },
    });
    const r = await S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv },
                                      request: browserPost("/api/scan", { market: "asx" }) });
    assert.equal(r.status, 202);
    assert.equal(kv.store.get("gh_token_expiry"), "2027-03-01T12:00:00Z");
  });

  await test("EVERY Function that dispatches hands the transport its KV, so none can miss the date", () => {
    let calls = 0;
    for (const f of fs.readdirSync(path.join(__dirname, "..", "functions", "api"))) {
      if (!f.endsWith(".js") || f === "_dispatch.js") continue;
      for (const m of SRC(f).matchAll(/dispatchWorkflow\(\{[\s\S]*?\}\);/g)) {
        calls++;
        assert.ok(/\bkv:\s*env\.JOURNAL_KV\b/.test(m[0]), `${f}: dispatchWorkflow without kv: ${m[0].slice(0, 80)}`);
      }
    }
    assert.ok(calls >= 4, "scan, close, heartbeat and morning_plays all dispatch; found " + calls);
    const D = SRC("_dispatch.js");
    assert.ok(/await noteTokenExpiry\(kv, res\.headers, res\.status\);/.test(D),
      "_dispatch.js no longer notes the expiry off the response (and only the response)");
    const code = SRC("_token_expiry.js").split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
    assert.ok(!/console\.|logAccess|fetch\(|GH_DISPATCH_TOKEN/.test(code),
      "_token_expiry.js logs, fetches or reads the token: it only ever sees response headers");
    assert.ok(!/onRequest/.test(code), "a helper file must never become a routable endpoint");
  });
};

// ═══════ audit 2026-12-02: A3 A4 A8 A10 A12 A13 H2 R13 ═══════════════════════
const auditTests = async () => {
  suite("audit A3 — the scan/heal cooldown is read across markets");

  const loadS = (fetchImpl) => loadModule("scan.js", {
    strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
    sandboxExtra: { fetch: fetchImpl },
  });
  const scan = (S, kv, market) => S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv },
                                                    request: browserPost("/api/scan", { market }) });

  await test("a pending ALL scan holds a single-market scan, and a pending market holds ALL", async () => {
    let hits = 0;
    const S = loadS(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    assert.equal((await scan(S, fakeKV({ "ratelimit:scan:all": "1" }), "asx")).status, 429);
    assert.equal((await scan(S, fakeKV({ "ratelimit:scan:nasdaq": "1" }), "all")).status, 429);
    assert.equal(hits, 0, "nothing may be dispatched while a covering scan is pending");
    // An unrelated market is NOT held: NASDAQ cooling never blocks ASX.
    const kv = fakeKV({ "ratelimit:scan:nasdaq": "1" });
    assert.equal((await scan(S, kv, "asx")).status, 202);
    assert.ok(kv.store.has("ratelimit:scan:asx") && !kv.store.has("ratelimit:scan:all"),
      "only the caller's own key is written");
  });

  const loadH = (fetchImpl) => loadModule("heartbeat.js", {
    strip: [[/export async function onRequestGet/, "async function onRequestGet"],
            [/export const onRequestHead/, "globalThis.onRequestHead"]],
    sandboxExtra: { fetch: fetchImpl },
  });
  const staleEnv = (kv) => ({
    GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv,
    ASSETS: { fetch: async () => new Response(JSON.stringify({
      generated_at: new Date(Date.now() - 300 * 6e4).toISOString() }), { status: 200 }) },
  });
  const heal = (H, kv) => H.onRequestGet({ env: staleEnv(kv), request: new Request("https://x/api/heartbeat?market=asx") });

  await test("an ASX heal waits behind a pending ALL scan or ALL heal", async () => {
    let hits = 0;
    const H = loadH(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    assert.equal((await (await heal(H, fakeKV({ "ratelimit:scan:all": "1" }))).json()).action, "cooling_down");
    assert.equal((await (await heal(H, fakeKV({ "ratelimit:heal:cool:all": "1" }))).json()).action, "heal_in_flight");
    assert.equal(hits, 0);
  });

  suite("audit A4 — a half-written heal limiter is refunded when the dispatch fails");

  await test("the day-counter put throws, GitHub refuses: no stray cooldown is left behind", async () => {
    const kv = fakeKV();
    const put = kv.put.bind(kv);
    kv.put = async (k, v, o) => { if (k.startsWith("ratelimit:heal:day:")) throw new Error("KV put limit"); return put(k, v, o); };
    const H = loadH(ghFetchStub(500));
    const r = await heal(H, kv);
    assert.equal(r.status, 503);
    assert.ok(!kv.store.has("ratelimit:scan:asx"), "the 5-minute cooldown stuck about a heal that never ran");
    assert.ok(!kv.store.has("ratelimit:heal:cool:asx"), "the 25-minute heal window stuck");
  });

  await test("...and a heal that DID dispatch keeps what it wrote", async () => {
    const kv = fakeKV();
    const put = kv.put.bind(kv);
    kv.put = async (k, v, o) => { if (k.startsWith("ratelimit:heal:day:")) throw new Error("KV put limit"); return put(k, v, o); };
    const r = await heal(loadH(ghFetchStub(204)), kv);
    assert.equal((await r.json()).action, "dispatched");
    assert.ok(kv.store.has("ratelimit:scan:asx") && kv.store.has("ratelimit:heal:cool:asx"));
  });

  suite("audit A12 — /api/close reads the exit price strictly");

  const loadC = (fetchImpl) => loadModule("close.js", {
    strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
    sandboxExtra: { fetch: fetchImpl, console: { ...console, log: () => {} } },
  });
  const close = (S, kv, closes) => S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv, CLOSE_PASSWORD: PASS },
    request: browserPost("/api/close", { journal_type: "bot", password: PASS, closes }) });
  const row = (symbol, price, market = "asx") => ({ symbol, market, direction: "long", price });

  await test("junk, arrays, exponents-in-strings, signs and blanks are refused before any dispatch", async () => {
    for (const price of ["12.3abc", ["12", "99"], "1e2", "-5", "+5", "", " ", "0", 0, -1, "Infinity", null, true, {}]) {
      let hits = 0;
      const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
      const r = await close(S, fakeKV(), [row("BHP", price)]);
      assert.equal(r.status, 400, JSON.stringify(price));
      assert.equal(hits, 0, JSON.stringify(price));
    }
  });

  await test("a JSON number (exponent form included) and a plain decimal string pass", async () => {
    for (const price of [41.25, "41.25", "41", ".5", 4.1e-7, "0.00000041"]) {
      const S = loadC(ghFetchStub(204));
      const r = await close(S, fakeKV(), [row("BHP", price)]);
      assert.equal(r.status, 202, JSON.stringify(price));
    }
  });

  suite("audit R13 — the close cooldown is claimed and confirmed; a repeat batch is refused");

  await test("losing the claim (another request's nonce reads back) is a 429 with no dispatch", async () => {
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const kv = fakeKV();
    const put = kv.put.bind(kv);
    // A racing request writes its own nonce right after ours.
    kv.put = async (k, v, o) => { await put(k, v, o); if (k === "ratelimit:pwclose:batch") await put(k, "someone-else", o); };
    const r = await close(S, kv, [row("BHP", 41)]);
    assert.equal(r.status, 429);
    assert.equal(hits, 0, "the loser must not dispatch");
  });

  await test("a lagging read-back (null right after our put) is KV lag, not a rival: the close dispatches", async () => {
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const kv = fakeKV();
    const get = kv.get.bind(kv);
    // Eventual consistency: the cooldown key reads null even after our own put.
    kv.get = async (k) => (k === "ratelimit:pwclose:batch" ? null : get(k));
    const r = await close(S, kv, [row("BHP", 41)]);
    assert.equal(r.status, 202, "an uncontended close was refused on a stale null read-back");
    assert.equal(hits, 1);
  });

  await test("the same rows a second time after the cooldown lapsed are refused; other rows are not", async () => {
    let hits = 0;
    const S = loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); });
    const kv = fakeKV();
    assert.equal((await close(S, kv, [row("BHP", 41), row("CBA", 120)])).status, 202);
    kv.store.delete("ratelimit:pwclose:batch");                        // the 60 s cooldown expired
    const again = await close(S, kv, [row("CBA", 121), row("BHP", 40)]);   // same set, re-marked
    assert.equal(again.status, 429);
    assert.match((await again.json()).message, /exact closes/);
    kv.store.delete("ratelimit:pwclose:batch");
    assert.equal((await close(S, kv, [row("WES", 70)])).status, 202, "a different batch is not a repeat");
    assert.equal(hits, 2);
  });

  await test("a refused dispatch refunds the repeat guard too, so the retry goes through", async () => {
    let status = 401;
    const S = loadC(async (...a) => ghFetchStub(status)(...a));
    const kv = fakeKV();
    assert.equal((await close(S, kv, [row("BHP", 41)])).status, 502);
    assert.ok(!kv.store.has("ratelimit:pwclose:last"));
    status = 204;
    assert.equal((await close(S, kv, [row("BHP", 41)])).status, 202);
  });

  suite("audit H2 — one home for the limiter numbers and the repo default");

  await test("no endpoint hand-types a cap, a cooldown TTL or the repo default", () => {
    for (const f of ["scan.js", "close.js", "heartbeat.js", "morning_plays.js"]) {
      const code = SRC(f).split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
      assert.ok(!/FakeCurrency\/googy-boys-scanner/.test(code), `${f} retypes the repo default`);
      assert.ok(!/expirationTtl:\s*(60|300|1500)\b/.test(code), `${f} retypes a cooldown TTL`);
      assert.ok(!/const\s+(DAILY_CAP|CLOSE_DAILY_CAP|PRICE_BAND|HEAL_DAILY_CAP|HEAL_COOL_SEC)\s*=/.test(code),
        `${f} re-declares a limiter constant`);
      assert.ok(/from "\.\/_limits\.js"/.test(SRC(f)), `${f} no longer imports _limits.js`);
    }
    const L = SRC("_limits.js");
    for (const [name, v] of [["SCAN_DAILY_CAP", 40], ["SCAN_COOLDOWN_SEC", 300], ["CLOSE_PRICE_BAND", 0.5],
                             ["CLOSE_COOLDOWN_SEC", 60], ["HEAL_DAILY_CAP", 30], ["HEAL_COOL_SEC", 1500],
                             ["MORNING_PLAYS_COOLDOWN_SEC", 300]]) {
      assert.ok(new RegExp(`export const ${name} = ${String(v).replace(".", "\\.")};`).test(L), `${name} moved off ${v}`);
    }
    assert.ok(!/onRequest/.test(L), "a helper file must never become a routable endpoint");
  });

  suite("audit A8 — a refused dispatch's body is cancelled, never left open");

  await test("non-204: body.cancel() is called; a body that cannot cancel does not break the refund", async () => {
    let cancelled = 0;
    const mk = (body) => loadModule("scan.js", { strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
      sandboxExtra: { fetch: async () => ({ status: 403, ok: false, headers: new Headers(), body }) } });
    let refunded = 0;
    const out = await mk({ cancel: async () => { cancelled++; } }).dispatchWorkflow({ token: "t", repo: "o/r",
      workflow: "w.yml", ref: "main", inputs: {}, refund: async () => { refunded++; } });
    assert.equal(out.status, 403);
    assert.equal(cancelled, 1, "the refusal's body was left unread and open");
    assert.equal(refunded, 1);
    const out2 = await mk({ cancel: () => { throw new Error("locked"); } }).dispatchWorkflow({ token: "t",
      repo: "o/r", workflow: "w.yml", ref: "main", inputs: {}, refund: async () => { refunded++; } });
    assert.equal(out2.status, 403);
    assert.equal(refunded, 2, "a body that cannot cancel must not turn into a network error");
  });

  suite("audit A10 — the trigger secret is compared in constant time");

  await test("secretEquals: equal only when equal; empty never matches; no early exit on a prefix", () => {
    const S = loadModule("scan.js", { strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]] });
    assert.equal(S.secretEquals("abc+/=", "abc+/="), true);
    for (const [a, b] of [["abc", "abd"], ["abc", "ab"], ["ab", "abc"], ["", ""], [null, ""], ["x", ""], ["", "x"]]) {
      assert.equal(S.secretEquals(a, b), false, JSON.stringify([a, b]));
    }
    const code = /export function secretEquals[\s\S]*?\n\}/.exec(SRC("_secrets.js"))[0];
    assert.ok(!/return false|break;/.test(code), "an early exit leaks the length of a correct prefix");
    assert.ok(!/console\./.test(SRC("_secrets.js")) && !/console\./.test(SRC("morning_plays.js")),
      "nothing may log a secret or a presented key");
  });

  suite("audit A13 — every /api/* answer carries the transport-security headers");

  const loadMw = () => {
    const sandbox = { Response, Headers, Object, console };
    sandbox.globalThis = sandbox;
    vm.createContext(sandbox);
    vm.runInContext(STRIP_EXPORTS(SRC("_middleware.js")).replace(/const onRequest\s*=/, "globalThis.onRequest ="), sandbox);
    return sandbox;
  };

  await test("nosniff, Referrer-Policy and HSTS are added; the Function's own headers and body survive", async () => {
    const M = loadMw();
    const res = await M.onRequest({ next: async () => new Response('{"ok":true}', { status: 429,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" } }) });
    assert.equal(res.status, 429);
    assert.equal(res.headers.get("x-content-type-options"), "nosniff");
    assert.equal(res.headers.get("strict-transport-security"), "max-age=31536000; includeSubDomains");
    assert.equal(res.headers.get("referrer-policy"), "no-referrer", "a header the Function set is left alone");
    assert.equal(res.headers.get("cache-control"), "no-store");
    assert.deepEqual(await res.json(), { ok: true });
  });

  await test("an immutable-headers answer (a cache hit) is re-wrapped, not thrown on", async () => {
    const M = loadMw();
    const frozen = new Response("x", { status: 200 });
    Object.defineProperty(frozen, "headers", { value: new Proxy(frozen.headers, {
      get: (t, k) => (k === "set" ? () => { throw new TypeError("immutable"); } : (typeof t[k] === "function" ? t[k].bind(t) : t[k])),
    }) });
    const res = await M.onRequest({ next: async () => frozen });
    assert.equal(res.headers.get("x-content-type-options"), "nosniff");
    assert.equal(await res.text(), "x");
  });

  await test("no script-src / default-src CSP rides on the API (it could break the site); same HSTS as _headers", () => {
    const mw = SRC("_middleware.js").split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
    assert.ok(!/Content-Security-Policy/i.test(mw));
    const hdr = fs.readFileSync(path.join(__dirname, "..", "public", "_headers"), "utf8");
    assert.ok(hdr.includes("Strict-Transport-Security: max-age=31536000; includeSubDomains"));
  });
};

// ═══════ owner rulings 2026-12-02: A2 per-market counters, A3 "all" takes ═══
const rulingTests = async () => {
  suite("A3 ruling — an ALL scan or heal TAKES every market's cooldown");

  const loadS = (fetchImpl) => loadModule("scan.js", {
    strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
    sandboxExtra: { fetch: fetchImpl },
  });
  const scan = (S, kv, market) => S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv },
                                                    request: browserPost("/api/scan", { market }) });
  const today = () => new Date().toISOString().slice(0, 10);

  await test("a dispatched ALL scan writes asx, nasdaq, crypto and all; a refused one refunds every key", async () => {
    const kv = fakeKV();
    assert.equal((await scan(loadS(ghFetchStub(204)), kv, "all")).status, 202);
    for (const m of ["asx", "nasdaq", "crypto", "all"]) assert.ok(kv.store.has(`ratelimit:scan:${m}`), m);
    const kv2 = fakeKV();
    assert.equal((await scan(loadS(ghFetchStub(401)), kv2, "all")).status, 502);
    assert.deepEqual([...kv2.store.keys()].filter((k) => k.startsWith("ratelimit:") && !k.includes(":day:")), [],
      "a failed ALL dispatch left a market cooldown behind");
  });

  await test("a single-market reader that only checks its OWN key still sees a pending ALL", async () => {
    const kv = fakeKV();
    await scan(loadS(ghFetchStub(204)), kv, "all");
    kv.store.delete("ratelimit:scan:all");               // the old reader's view
    let hits = 0;
    const r = await scan(loadS(async (...a) => { hits++; return ghFetchStub(204)(...a); }), kv, "asx");
    assert.equal(r.status, 429);
    assert.equal(hits, 0);
  });

  await test("an ALL heal takes every market's scan AND heal window; a failed one refunds them all", async () => {
    const loadH = (fetchImpl) => loadModule("heartbeat.js", {
      strip: [[/export async function onRequestGet/, "async function onRequestGet"],
              [/export const onRequestHead/, "globalThis.onRequestHead"]],
      sandboxExtra: { fetch: fetchImpl },
    });
    const env = (kv) => ({ GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv,
      ASSETS: { fetch: async () => new Response(JSON.stringify({
        updated_at: new Date(Date.now() - 300 * 6e4).toISOString() }), { status: 200 }) } });
    const heal = (H, kv) => H.onRequestGet({ env: env(kv), request: new Request("https://x/api/heartbeat?market=all") });
    const kv = fakeKV();
    assert.equal((await (await heal(loadH(ghFetchStub(204)), kv)).json()).action, "dispatched");
    for (const m of ["asx", "nasdaq", "crypto", "all"]) {
      assert.ok(kv.store.has(`ratelimit:scan:${m}`) && kv.store.has(`ratelimit:heal:cool:${m}`), m);
    }
    const kv2 = fakeKV();
    assert.equal((await heal(loadH(ghFetchStub(500)), kv2)).status, 503);
    assert.deepEqual([...kv2.store.keys()].filter((k) => k.startsWith("ratelimit:") && !k.includes(":day:")), []);
  });

  suite("A2 ruling — day counters are per market; the global caps read the sum");

  await test("scan: each market counts in its own key; the 40/day cap reads all four", async () => {
    const kv = fakeKV();
    await scan(loadS(ghFetchStub(204)), kv, "asx");
    assert.equal(kv.store.get(`ratelimit:scan:day:asx:${today()}`), "1");
    assert.ok(!kv.store.has(`ratelimit:scan:day:${today()}`), "the shared blob is still written");
    // 39 spread over the other scopes: one more passes, then the cap holds.
    const kv2 = fakeKV({ [`ratelimit:scan:day:nasdaq:${today()}`]: "20",
                         [`ratelimit:scan:day:all:${today()}`]: "19" });
    assert.equal((await scan(loadS(ghFetchStub(204)), kv2, "crypto")).status, 202);
    assert.equal(kv2.store.get(`ratelimit:scan:day:crypto:${today()}`), "1");
    assert.equal(kv2.store.get(`ratelimit:scan:day:nasdaq:${today()}`), "20", "another market's count was rewritten");
    assert.equal((await scan(loadS(ghFetchStub(204)), kv2, "asx")).status, 429, "the sum is past 40");
  });

  await test("scan: a refund restores ONLY its own market's counter", async () => {
    const kv = fakeKV({ [`ratelimit:scan:day:nasdaq:${today()}`]: "5" });
    assert.equal((await scan(loadS(ghFetchStub(401)), kv, "asx")).status, 502);
    assert.equal(kv.store.get(`ratelimit:scan:day:asx:${today()}`), "0");
    assert.equal(kv.store.get(`ratelimit:scan:day:nasdaq:${today()}`), "5");
  });

  const loadC = (fetchImpl) => loadModule("close.js", {
    strip: [[/export const onRequestPost/, "globalThis.onRequestPost"]],
    sandboxExtra: { fetch: fetchImpl, console: { ...console, log: () => {} } },
  });
  const close = (S, kv, closes) => S.onRequestPost({ env: { GH_DISPATCH_TOKEN: "t", JOURNAL_KV: kv, CLOSE_PASSWORD: PASS },
    request: browserPost("/api/close", { journal_type: "bot", password: PASS, closes }) });
  const row = (symbol, market) => ({ symbol, market, direction: "long", price: 4.2 });

  await test("close: a mixed batch adds each market's share to that market's key; the 60 reads the sum", async () => {
    const kv = fakeKV({ [`ratelimit:pwclose:day:crypto:${today()}`]: "4" });
    const r = await close(loadC(ghFetchStub(204)), kv, [row("BHP", "asx"), row("CBA", "asx"), row("AAPL", "nasdaq")]);
    assert.equal(r.status, 202);
    assert.equal(kv.store.get(`ratelimit:pwclose:day:asx:${today()}`), "2");
    assert.equal(kv.store.get(`ratelimit:pwclose:day:nasdaq:${today()}`), "1");
    assert.equal(kv.store.get(`ratelimit:pwclose:day:crypto:${today()}`), "4", "an untouched market was rewritten");
    assert.ok(!kv.store.has(`ratelimit:pwclose:day:${today()}`), "the shared blob is still written");
    const kv2 = fakeKV({ [`ratelimit:pwclose:day:asx:${today()}`]: "30", [`ratelimit:pwclose:day:nasdaq:${today()}`]: "29" });
    assert.equal((await close(loadC(ghFetchStub(204)), kv2, [row("A", "crypto"), row("B", "crypto")])).status, 429,
      "59 + 2 is past the global 60");
  });

  await test("close: a failed dispatch restores each market's counter to what it read", async () => {
    const kv = fakeKV({ [`ratelimit:pwclose:day:nasdaq:${today()}`]: "7" });
    const r = await close(loadC(ghFetchStub(401)), kv, [row("BHP", "asx"), row("AAPL", "nasdaq")]);
    assert.equal(r.status, 502);
    assert.equal(kv.store.get(`ratelimit:pwclose:day:asx:${today()}`), "0");
    assert.equal(kv.store.get(`ratelimit:pwclose:day:nasdaq:${today()}`), "7");
    assert.ok(!kv.store.has("ratelimit:pwclose:batch"));
  });

  await test("close: a day-counter put that throws fails closed and undoes what it took", async () => {
    const kv = fakeKV({ [`ratelimit:pwclose:day:nasdaq:${today()}`]: "7" });
    const put = kv.put.bind(kv);
    kv.put = async (k, v, o) => { if (k === `ratelimit:pwclose:day:nasdaq:${today()}`) throw new Error("quota"); return put(k, v, o); };
    let hits = 0;
    const r = await close(loadC(async (...a) => { hits++; return ghFetchStub(204)(...a); }), kv,
      [row("BHP", "asx"), row("AAPL", "nasdaq")]);
    assert.equal(r.status, 503);
    assert.equal((await r.json()).kv_ok, false);
    assert.equal(hits, 0);
    assert.equal(kv.store.get(`ratelimit:pwclose:day:asx:${today()}`), "0", "the asx share was not undone");
    assert.ok(!kv.store.has("ratelimit:pwclose:batch") && !kv.store.has("ratelimit:pwclose:last"));
  });

  await test("no endpoint writes a shared (market-less) day counter any more", () => {
    for (const f of ["scan.js", "close.js", "heartbeat.js", "morning_plays.js"]) {
      const code = SRC(f).split("\n").filter((l) => !/^\s*(\*|\/\*|\/\/)/.test(l)).join("\n");
      assert.ok(!/ratelimit:(scan|close):day:\$\{new Date/.test(code), `${f} builds a market-less day key`);
    }
  });
};

// ── summary (sequential so the suite headers stay attached to their tests) ───
(async () => {
  await scanTests();
  await passwordTests();
  await secretTests();
  await tokenTests();
  await hbTests();
  await auditTests();
  await rulingTests();
  console.log(`\napi_guards.test.js: ${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
